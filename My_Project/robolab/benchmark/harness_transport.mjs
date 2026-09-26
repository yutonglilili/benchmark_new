// Preserve the native controller's explicit response cap on the wire.
// pi-ai streamSimple otherwise clamps it using a chars/4 context estimate,
// which can turn a valid 100K Qwen prompt into a one-token completion.
import { AsyncLocalStorage } from 'node:async_hooks';

export function installExplicitBudgetTransport(emit) {
  const scope = new AsyncLocalStorage();
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async (input, init) => {
    const request = scope.getStore();
    const url = input instanceof Request ? input.url : String(input);
    if (!request || !new URL(url).pathname.endsWith('/chat/completions')) {
      return originalFetch(input, init);
    }
    if (typeof init?.body !== 'string') throw new Error('unsupported LLM request body representation');
    const payload = JSON.parse(init.body);
    let changed = false;
    if (request.compactionInstruction) {
      const last = payload.messages.at(-1);
      if (last?.role !== 'user') throw new Error('unexpected compaction wire message');
      last.content = typeof last.content === 'string'
        ? last.content + request.compactionInstruction
        : [...last.content, { type: 'text', text: request.compactionInstruction }];
      changed = true;
    }
    if (request.reportNotice) {
      payload.messages.push({ role: 'user', content: request.reportNotice });
      changed = true;
    }
    if (process.env.DSH_QWEN_REPETITION_PENALTY) {
      const penalty = Number(process.env.DSH_QWEN_REPETITION_PENALTY);
      if (!(penalty >= 1 && penalty <= 1.2)) throw new Error('invalid diagnostic repetition penalty');
      payload.repetition_penalty = penalty;
      changed = true;
    }
    if (process.env.DSH_DIAGNOSTIC_REQUEST_TRACE === '1') {
      // Opt-in synthetic probes only; never include authorization headers.
      emit({ type: 'diagnostic_request', payload });
    }
    if (payload.model !== request.model) throw new Error('model request scope mismatch');
    if (process.env.DSH_QWEN_THINKING_BUDGET) {
      const budget = Number(process.env.DSH_QWEN_THINKING_BUDGET);
      if (!Number.isInteger(budget) || budget < 1) throw new Error('invalid Qwen thinking budget');
      payload.thinking_token_budget = budget;
      changed = true;
    }
    const key = Object.hasOwn(payload, 'max_tokens') ? 'max_tokens' : 'max_completion_tokens';
    if (!Number.isInteger(request.maxTokens) || request.maxTokens < 1) {
      throw new Error('missing explicit controller/compactor token budget');
    }
    if (payload[key] !== request.maxTokens) {
      emit({ type: 'output_budget_transport', purpose: request.purpose,
        model: request.model, heuristic_cap: payload[key], explicit_cap: request.maxTokens });
      payload[key] = request.maxTokens;
      changed = true;
    }
    let lease;
    const poolURL = process.env.DSH_MODEL_POOL_URL;
    const pool = process.env.DSH_MODEL_POOL_NAME;
    if (Boolean(poolURL) !== Boolean(pool)) throw new Error('incomplete Harness pool configuration');
    const requestId = crypto.randomUUID();
    const queuedAt = Date.now();
    emit({ type: 'model_wait_start', request_id: requestId });
    try {
      if (poolURL) {
        const queueSignal = AbortSignal.timeout(Number(process.env.DSH_QUEUE_TIMEOUT_SECONDS || 900) * 1000);
        const admission = await originalFetch(poolURL + '/lease', {
          method: 'POST', headers: { 'content-type': 'application/json' },
          body: JSON.stringify({ pool, timeout_seconds: Number(process.env.DSH_QUEUE_TIMEOUT_SECONDS || 900), request_seconds: Number(process.env.DSH_REQUEST_TIMEOUT_SECONDS || 300) }),
          signal: init.signal ? AbortSignal.any([init.signal, queueSignal]) : queueSignal,
        });
        if (!admission.ok) throw new Error('Harness model pool admission failed: ' + await admission.text());
        lease = await admission.json();
        payload.model = lease.model;
        changed = true;
        emit({ type: 'pool_route', request_id: requestId, ...lease, requested_model: request.model, purpose: request.purpose });
      }
    } catch (error) {
      emit({ type: 'model_request_end', request_id: requestId, queue_error: String(error) });
      throw error;
    }
    emit({ type: 'model_admitted', request_id: requestId, queue_seconds: (Date.now()-queuedAt)/1000 });
    let released = false;
    const release = async status => {
      if (released) return;
      released = true;
      if (!lease) { emit({ type: 'model_request_end', request_id: requestId }); return; }
      let acknowledged = false;
      // Release is idempotent on the coordinator. Retry lost acknowledgements,
      // using a fresh signal even when the inference request was cancelled.
      for (let attempt = 1; attempt <= 3; attempt++) {
        try {
          const response = await originalFetch(poolURL + '/release', {
            method: 'POST', headers: { 'content-type': 'application/json' },
            body: JSON.stringify({ lease_id: lease.lease_id, status }), signal: AbortSignal.timeout(1500),
          });
          const reply = await response.json();
          if (!response.ok || reply.ok !== true) throw new Error(`Release rejected: HTTP ${response.status}`);
          acknowledged = true;
          break;
        } catch (error) {
          emit({ type: 'pool_release_error', lease_id: lease.lease_id, attempt, error: String(error) });
        }
      }
      emit({ type: 'model_request_end', request_id: requestId, lease_released: acknowledged });
    };
    try {
      const timeoutMs = request.onAdmitted?.(Date.now()-queuedAt)
        ?? Number(process.env.DSH_REQUEST_TIMEOUT_SECONDS || 300)*1000;
      const deadlineSignal = AbortSignal.timeout(Math.max(1, Math.ceil(timeoutMs)));
      init = { ...init, signal: init?.signal ? AbortSignal.any([init.signal, deadlineSignal]) : deadlineSignal };
      const headers = new Headers(init.headers);
      if (changed) headers.delete('content-length');
      const target = lease ? lease.base_url.replace(/\/$/, '') + '/chat/completions' : input;
      const response = await originalFetch(target, changed ? { ...init, headers, body: JSON.stringify(payload) } : init);
      if (!response.body) { await release('empty_body'); return response; }
      const reader = response.body.getReader();
      const body = new ReadableStream({
        async pull(controller) {
          try {
            const next = await reader.read();
            if (next.done) { await release(response.ok ? 'completed' : 'http_error'); controller.close(); }
            else controller.enqueue(next.value);
          } catch (error) { await release('stream_error'); controller.error(error); }
        },
        async cancel(reason) {
          try { await reader.cancel(reason); } finally { await release('cancelled'); }
        },
      });
      return new Response(body, { status: response.status, statusText: response.statusText, headers: response.headers });
    } catch (error) { await release('request_error'); throw error; }
  };
  return async function* scopedStream(options, next) {
    const request = { model: options.model, maxTokens: options.maxTokens, purpose: options.purpose ?? 'agent', reportNotice: options.reportNotice, compactionInstruction: options.compactionInstruction, onAdmitted: options.onAdmitted };
    const iterator = next()[Symbol.asyncIterator]();
    let done = false;
    try {
      while (true) {
        const value = await scope.run(request, () => iterator.next());
        if (value.done) { done = true; break; }
        yield value.value;
      }
    } finally {
      if (!done && iterator.return) await scope.run(request, () => iterator.return());
    }
  };
}
