// Resource routing and request accounting; the provider owns the request body.
import { AsyncLocalStorage } from 'node:async_hooks';

export async function tokenizeContext(target, payload, { headers, signal, fetchImpl = globalThis.fetch } = {}) {
  const timeout = AbortSignal.timeout(10000);
  const requestHeaders = new Headers(headers);
  requestHeaders.set('content-type', 'application/json');
  const response = await fetchImpl(new URL('/tokenize', String(target)), {
    method: 'POST', headers: requestHeaders,
    body: JSON.stringify({ ...tokenizerPayload(payload), return_token_strs: false }),
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
  });
  if (!response.ok) throw new Error(`Context tokenizer unavailable: HTTP ${response.status}`);
  const { count, max_model_len: capacity } = await response.json();
  if (!Number.isSafeInteger(count) || count < 0 || !Number.isSafeInteger(capacity) || capacity <= 0) {
    throw new Error('Context tokenizer returned invalid capacity/count');
  }
  return { count, capacity };
}

// vLLM's chat-completion request normalizes this deprecated field, while its
// tokenize request does not. Opt in for new runs; existing frozen runs retain
// their original preflight behavior. Never modify the provider-owned payload.
export function tokenizerPayload(payload, enabled = process.env.DSH_NORMALIZE_TOKENIZER_REASONING === '1') {
  if (!enabled || !Array.isArray(payload.messages)) return payload;
  return { ...payload, messages: payload.messages.map(message => {
    if (message.role !== 'assistant' || message.reasoning_content == null) return message;
    const { reasoning_content, ...normalized } = message;
    if (normalized.reasoning == null) normalized.reasoning = reasoning_content;
    return normalized;
  }) };
}

export function installModelPoolTransport(emit) {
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
    if (payload.model !== request.model) throw new Error('model request scope mismatch');
    let lease;
    const poolURL = process.env.DSH_MODEL_POOL_URL;
    const pool = process.env.DSH_MODEL_POOL_NAME;
    if (Boolean(poolURL) !== Boolean(pool)) throw new Error('incomplete Harness pool configuration');
    const requestId = crypto.randomUUID();
    const queuedAt = Date.now();
    const idleOnly = process.env.DSH_COMPLETION_IDLE === '1';
    emit({ type: 'model_wait_start', request_id: requestId, purpose: request.purpose, model: request.model });
    try {
      if (poolURL) {
        const queueSeconds = Number(process.env.DSH_QUEUE_TIMEOUT_SECONDS || 0);
        const queueSignal = queueSeconds > 0 ? AbortSignal.timeout(queueSeconds * 1000) : undefined;
        const admission = await originalFetch(poolURL + '/lease', {
          method: 'POST', headers: { 'content-type': 'application/json' },
          body: JSON.stringify({ pool, timeout_seconds: queueSeconds, request_seconds: idleOnly ? 0 : Number(process.env.DSH_REQUEST_TIMEOUT_SECONDS || 300),
            ...(process.env.DSH_POOL_AFFINITY_KEY ? { affinity_key: process.env.DSH_POOL_AFFINITY_KEY } : {}) }),
          signal: queueSignal && init.signal ? AbortSignal.any([init.signal, queueSignal]) : (init.signal ?? queueSignal),
        });
        if (!admission.ok) throw new Error('Harness model pool admission failed: ' + await admission.text());
        lease = await admission.json();
        emit({ type: 'pool_route', request_id: requestId, ...lease, requested_model: request.model, purpose: request.purpose });
      }
    } catch (error) {
      emit({ type: 'model_request_end', request_id: requestId, status: 'queue_error', queue_error: String(error) });
      throw error;
    }
    emit({ type: 'model_admitted', request_id: requestId, queue_seconds: (Date.now()-queuedAt)/1000 });
    let released = false;
    let renewalTimer;
    let requestTimer;
    const renewalAbort = new AbortController();
    const release = async status => {
      if (released) return;
      released = true;
      clearInterval(renewalTimer);
      clearTimeout(requestTimer);
      if (!lease) { emit({ type: 'model_request_end', request_id: requestId, status }); return; }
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
      emit({ type: 'model_request_end', request_id: requestId, status, lease_released: acknowledged });
    };
    try {
      if (lease && lease.model !== request.model) throw new Error("Model pool returned a different model");
      const timeoutMs = request.onAdmitted?.(Date.now()-queuedAt)
        ?? Number(process.env.DSH_REQUEST_TIMEOUT_SECONDS || 300)*1000;
      // Zero disables inference deadlines. Cancellation remains authoritative.
      const admittedAt = Date.now();
      if (timeoutMs > 0) {
        const deadline = new AbortController();
        requestTimer = setTimeout(() => {
          emit({ type: 'model_request_timeout', request_id: requestId,
            call: { purpose: request.purpose, status: 'timeout', seconds: (Date.now()-admittedAt)/1000,
              active_seconds: (Date.now()-admittedAt)/1000, queue_seconds: (admittedAt-queuedAt)/1000, usage: {} } });
          deadline.abort(new Error(idleOnly ? 'Model stream idle timeout' : 'Admitted model request deadline exceeded'));
        }, Math.max(1, Math.ceil(timeoutMs)));
        init = { ...init, signal: init?.signal ? AbortSignal.any([init.signal, deadline.signal]) : deadline.signal };
      }
      if (lease?.renew_after_seconds !== undefined) {
        if (!(lease.lease_seconds > 0 && lease.renew_after_seconds > 0 && lease.renew_after_seconds < lease.lease_seconds)) {
          throw new Error('Invalid renewable model lease');
        }
        init = { ...init, signal: init?.signal ? AbortSignal.any([init.signal, renewalAbort.signal]) : renewalAbort.signal };
        const intervalMs = Math.max(10, lease.renew_after_seconds * 1000);
        let expiresAt = Date.now() + lease.lease_seconds * 1000;
        let renewing = false;
        renewalTimer = setInterval(async () => {
          if (released || renewing) return;
          renewing = true;
          try {
            const response = await originalFetch(poolURL + '/renew', {
              method: 'POST', headers: { 'content-type': 'application/json' },
              body: JSON.stringify({ lease_id: lease.lease_id }), signal: AbortSignal.timeout(1500),
            });
            const reply = await response.json();
            if (released) return;
            if (!response.ok) throw new Error(`Lease renewal HTTP ${response.status}`);
            if (reply.ok !== true || !(reply.lease_seconds > 0)) {
              emit({ type: 'pool_lease_lost', request_id: requestId, lease_id: lease.lease_id,
                reason: reply.error ?? 'invalid_renewal_response' });
              renewalAbort.abort(new Error('Model pool lost the active inference lease'));
              clearInterval(renewalTimer);
              return;
            }
            expiresAt = Date.now() + reply.lease_seconds * 1000;
          } catch (error) {
            if (!released) {
              emit({ type: 'pool_renewal_error', lease_id: lease.lease_id, error: String(error) });
              if (Date.now() + intervalMs >= expiresAt) {
                renewalAbort.abort(new Error('Model pool lease renewal unavailable'));
                clearInterval(renewalTimer);
              }
            }
          } finally { renewing = false; }
        }, intervalMs);
        renewalTimer.unref?.();
      }
      const target = lease ? lease.base_url.replace(/\/$/, '') + '/chat/completions' : input;
      if (request.exactContextPreflight) {
        // Tokenize the provider-owned wire payload on the selected backend.
        // Phase/header changes and dense numeric text can invalidate the SDK's
        // character estimate. A measured overflow uses its native recovery.
        const began = Date.now();
        const { count, capacity } = await tokenizeContext(target, payload, {
          headers: init.headers, signal: init.signal, fetchImpl: originalFetch });
        const output = payload.max_completion_tokens ?? payload.max_tokens;
        if (!Number.isSafeInteger(output) || output <= 0) {
          throw new Error('Invalid context output reservation');
        }
        const withinBudget = count + output <= capacity;
        emit({ type: 'exact_context_preflight', request_id: requestId, purpose: request.purpose,
          input_tokens: count, max_output_tokens: output, context_window: capacity,
          within_budget: withinBudget, seconds: (Date.now() - began) / 1000 });
        if (!withinBudget) {
          await release('context_preflight_overflow');
          return new Response(JSON.stringify({ error: {
            message: `Local exact-token context preflight: maximum context length is ${capacity} tokens; ${count} input plus ${output} reserved output tokens exceeds it. Compact the conversation.`,
            type: 'BadRequestError', code: 'context_length_exceeded', param: 'messages',
          } }), { status: 400, headers: { 'content-type': 'application/json' } });
        }
      }
      const response = await originalFetch(target, init);
      if (!response.body) { await release('empty_body'); return response; }
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let pendingUsage = '';
      let providerResponseId;
      const inspectUsageLine = line => {
        if (!line.startsWith('data:') || line.slice(5).trim() === '[DONE]') return;
        let event;
        try { event = JSON.parse(line.slice(5).trim()); }
        catch { return; } // The provider still owns protocol validation.
        if (idleOnly && !released && event.choices?.some(({ delta }) =>
            delta?.content || delta?.reasoning_content || delta?.reasoning)) {
          requestTimer?.refresh();
        }
        if (event.id && event.id !== providerResponseId) {
          providerResponseId = event.id;
          emit({ type: 'model_response_identity', request_id: requestId,
            provider_response_id: event.id, provider_request_id: response.headers.get('x-request-id') });
        }
        if (event.usage) {
          emit({ type: 'model_wire_usage', request_id: requestId, usage: event.usage });
          request.onWireUsage?.(event.usage);
        }
      };
      const body = new ReadableStream({
        async pull(controller) {
          try {
            const next = await reader.read();
            if (next.done) {
              pendingUsage += decoder.decode();
              if (pendingUsage.trim()) inspectUsageLine(pendingUsage);
              await release(response.ok ? 'completed' : 'http_error'); controller.close();
            }
            else {
              if (idleOnly || request.onWireUsage) {
                pendingUsage += decoder.decode(next.value, { stream: true });
                const lines = pendingUsage.split('\n');
                pendingUsage = lines.pop();
                for (const line of lines) {
                  inspectUsageLine(line);
                }
              }
              controller.enqueue(next.value);
            }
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
    const request = { model: options.model, maxTokens: options.maxTokens, purpose: options.purpose ?? 'agent', onAdmitted: options.onAdmitted, onWireUsage: options.onWireUsage,
      exactContextPreflight: options.exactContextPreflight === true };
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
