// Pinned DeepSeek Harness driver. No model-controlled process or filesystem API.
import { createInterface } from 'node:readline';
import { createRequire } from 'node:module';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { installExplicitBudgetTransport } from './harness_transport.mjs';

const require = createRequire(join(process.env.DSH_NODE_MODULES, '../package.json'));
// Admission has its own watchdog; inference deadlines begin after admission.
// Avoid undici's independent 300s headers timer ending an admitted request early.
const { Agent, setGlobalDispatcher } = require('undici');
setGlobalDispatcher(new Agent({ headersTimeout: 0, bodyTimeout: 0 }));
const { createUserMessage } = await import(pathToFileURL(require.resolve('@deepseek-ai/dsh-llm')));
export const name = 'benchmark-harness-driver';
export const inject = ['agents', 'tools', 'llm', 'sessions', 'attachments', 'tokenMeter', 'compaction'];

export function apply(ctx) {
  const input = createInterface({ input: process.stdin });
  const pending = new Map();
  let owned;
  let started = false;
  const emit = value => process.stdout.write(JSON.stringify(value) + '\n');
  const scopedStream = installExplicitBudgetTransport(emit);
  const exit = ctx.get('appExit');
  if (!exit) throw new Error('benchmark driver requires dsh launcher');
  input.on('line', line => {
    try {
      const value = JSON.parse(line);
      if (value.type === 'tool_result') {
        const resolve = pending.get(value.id);
        if (!resolve) throw new Error('unmatched tool result');
        pending.delete(value.id);
        resolve(value.result);
      } else if (value.type === 'run' && !started) {
        started = true;
        void run(value).catch(error => {
          emit({ type: 'final', payload: { is_error: true, terminal_reason: 'adapter_error', result: String(error.stack ?? error) } });
          input.close();
          exit(1);
        });
      } else throw new Error('unexpected driver message');
    } catch (error) {
      emit({ type: 'final', payload: { is_error: true, terminal_reason: 'protocol_error', result: String(error) } });
      input.close();
      exit(1);
    }
  });

  async function run(spec) {
    await ctx.get('loader').await();
    if (!ctx.get('compaction') || !ctx.get('tokenMeter')) throw new Error('context management services did not activate');
    const tools = spec.tools;
    // Fail closed if a future profile update reintroduces any builtin tool.
    if (ctx.tools.schemas().length) throw new Error('unexpected builtin tools in benchmark profile');
    for (const tool of tools) {
      ctx.tools.register({
        name: tool.name, description: tool.description, parameters: tool.parameters,
        output: { schema: {}, render: (_args, value) => value },
        async execute(args, exec) {
          const id = String(exec.callId ?? crypto.randomUUID());
          const raw = await new Promise((resolve, reject) => {
            const cancel = () => { pending.delete(id); reject(new Error('tool cancelled')); };
            exec.signal.addEventListener('abort', cancel, { once: true });
            pending.set(id, value => { exec.signal.removeEventListener('abort', cancel); resolve(value); });
            emit({ type: 'tool', id, name: tool.name, arguments: args });
          });
          if (typeof raw === 'string') return [{ type: 'text', text: raw }];
          const content = [];
          for (const block of raw) {
            if (block.type === 'input_text') content.push({ type: 'text', text: block.text });
            else if (block.type === 'input_image') {
              const match = /^data:(image\/[a-z]+);base64,(.*)$/s.exec(block.image_url);
              if (!match) throw new Error('unsupported workspace image');
              const attachment = await ctx.attachments.saveImage({ data: Buffer.from(match[2], 'base64'), mediaType: match[1] });
              content.push({ type: 'image', attachment });
            } else throw new Error('unsupported workspace result');
          }
          return content;
        },
      });
    }
    const usage = { input_tokens: 0, output_tokens: 0, cache_read_input_tokens: 0, output_tokens_details: { thinking_tokens: 0 } };
    const calls = [];
    let timeout = false;
    let mainOutput = 0;
    let budgetExceeded = false;
    let roundLimit = false;
    let mainCalls = 0;
    let firstAdmission = false;
    let softStop = false;
    let finalizing = false;
    let finalizationStarted = false;
    let finalSeq = null;
    const finalizeFraction = spec.finalize_fraction ?? 0.1;
    if (!(finalizeFraction > 0 && finalizeFraction < 0.5)) throw new Error('invalid finalize fraction');
    const finalizeWindow = (spec.stage_limit_ms ?? spec.active_timeout_ms) * finalizeFraction;
    let activeDeadline = null;
    const remainingTime = () => activeDeadline === null ? spec.active_timeout_ms : activeDeadline-Date.now();

    ctx.on('agent/request', async (_step, next) => {
      const config = await next();
      const remaining = spec.turn_budget - mainOutput;
      if (remaining <= 0) { budgetExceeded = true; throw new Error('Agent output token budget exhausted'); }
      if (mainCalls >= 64) { roundLimit = true; throw new Error('Agent tool round limit reached'); }
      return { ...config, maxTokens: Math.min(spec.max_tokens, remaining),
        ...(spec.completion_contract ? { temperature: spec.completion_contract.temperature } : {}) };
    });
    ctx.on('llm/stream', async function* (options, next) {
      if (options.purpose === 'compaction') {
        // Specialize only the auxiliary checkpoint request. The native
        // compactor still owns selection, retention, validation and commit.
        // Do not change any benchmark Agent prompt or inference budget.
        const last = options.messages.at(-1);
        if (last?.role !== 'user') throw new Error('unexpected native compaction instruction shape');
        options = { ...options, messages: [...options.messages.slice(0, -1), { ...last, content: [...last.content, {
          type: 'text', text: '\nCheckpoint size requirement: at most 900 English words total, keeping all eight headings. '
            + 'Preserve the active request, benchmark constraints, current artifact paths, exact seed/candidate identifiers, '
            + 'observed outcomes and failure codes, pending work, and next action. '
            + 'Do not reproduce complete code, tool schemas, raw traces, or every historical attempt. '
            + 'Instead retain exact workspace file paths and relevant function names or line ranges so the existing '
            + 'workspace tools can read original evidence and code again. Group repeated findings without losing '
            + 'which current policy and seed they concern. Never invent a result. Finish every section within this size.'
        }] }] };
        options = { ...options, compactionInstruction: options.messages.at(-1).content.at(-1).text };
      }
      const stageRemaining = remainingTime();
      if (stageRemaining !== null && stageRemaining <= 0) throw new Error('Report stage deadline reached');
      if (stageRemaining !== null && options.purpose !== 'compaction') {
        const closing = finalizing || stageRemaining <= finalizeWindow;
        if (closing) finalizing = true;
        options = { ...options, reportNotice: closing
            ? `FINALIZE NOW: ${Math.ceil(stageRemaining / 1000)} seconds remain. Stop new investigation. Write or finish all requested output files now, including complete executable code and manifests when requested, using known evidence only. Preserve uncertainty explicitly.`
            : `Stage time remaining: ${Math.ceil(stageRemaining / 1000)} seconds. Reserve the final 10% for complete delivery. Save a concise usable draft now before additional investigation.`
        };
      }
      const began = Date.now();
      const call = { purpose: options.purpose ?? 'agent', seconds: 0, queue_seconds: 0, max_tokens: options.maxTokens, usage: {}, status: 'running' };
      if (owned) call.estimated_input_tokens = ctx.tokenMeter.measure(owned.agent.session).totalTokens;
      calls.push(call);
      if (call.purpose !== 'compaction') mainCalls++;
      let timer;
      options = { ...options, onAdmitted: queueMs => {
        call.queue_seconds += queueMs / 1000;
        if (!firstAdmission) activeDeadline = Date.now() + spec.active_timeout_ms;
        else activeDeadline += queueMs;
        firstAdmission = true;
        const remaining = remainingTime();
        if (remaining <= finalizeWindow) finalizing = true;
        const untilClosing = remaining-finalizeWindow;
        const softBoundary = !finalizing && untilClosing <= spec.request_timeout_ms;
        const budget = Math.min(spec.request_timeout_ms, finalizing ? remaining : untilClosing);
        timer = setTimeout(() => {
          if (softBoundary) {
            softStop = true;
            call.finalization_interrupted = true;
            emit({ type: 'finalization_boundary', remaining_seconds: Math.max(0, remainingTime()/1000), fraction: finalizeFraction });
          } else timeout = true;
          owned?.agent.cancel({ kind: 'hook', reason: softBoundary ? 'enter final 10% delivery window' : 'model request deadline exceeded' });
        }, Math.max(1, budget));
        return budget;
      }};
      try {
        for await (const chunk of scopedStream(options, next)) {
          if (chunk.type === 'usage') call.usage = chunk.usage;
          if (chunk.type === 'finish') call.finish = chunk.reason;
          yield chunk;
        }
        call.status = timeout ? 'timeout' : call.finish?.kind === 'error' ? 'error'
          : call.finish?.kind === 'max-tokens' ? 'truncated' : 'completed';
      } catch (error) {
        call.status = 'error'; call.error = String(error); throw error;
      } finally {
        clearTimeout(timer);
        // Cancellation can close the async generator via return(), bypassing
        // both the post-loop assignment and catch. Never persist it as running.
        if (call.finalization_interrupted) call.status = 'finalization_interrupted';
        else if (call.status === 'running') call.status = timeout ? 'timeout' : 'cancelled';
        call.seconds = (Date.now() - began) / 1000;
        call.active_seconds = Math.max(0, call.seconds-call.queue_seconds);
        const u = call.usage;
        if (call.purpose !== 'compaction') {
          usage.input_tokens += (u.inputTokens ?? 0) + (u.cacheReadTokens ?? 0) + (u.cacheWriteTokens ?? 0);
          usage.output_tokens += (u.outputTokens ?? 0);
          usage.cache_read_input_tokens += u.cacheReadTokens ?? 0;
          usage.output_tokens_details.thinking_tokens += u.reasoningTokens ?? 0;
          // A cancelled stream may omit usage. Charge its full wire cap to
          // enforce the invocation token budget without inventing measurements.
          mainOutput += call.finalization_interrupted && !(u.outputTokens > 0)
            ? call.max_tokens : (u.outputTokens ?? 0);
        }
        emit({ type: 'api_call', call });
      }
    });
    ctx.on('session/event', (session, event) => {
      if (String(session.id) === spec.session_id) emit({ type: 'event', event });
    });
    const agentOptions = { provider: 'qwen-local', model: spec.model, reasoningEffort: spec.effort, maxTokens: spec.max_tokens };
    owned = spec.resume
      ? await ctx.agents.resume({ resumeSessionId: spec.session_id, agentOptions })
      : await ctx.agents.create({ sessionId: spec.session_id, meta: { cwd: spec.workspace }, agentOptions });
    const { agent } = owned;
    if (agent.session.header.cwd !== spec.workspace) throw new Error('session workspace mismatch');
    await agent.whenIdle();
    const firstSeq = agent.session.seq;
    const content = [];
    for (const block of spec.completion_contract?.content ?? [{ type: 'text', text: spec.prompt }]) {
      if (block.type === 'text') content.push({ type: 'text', text: block.text });
      else if (block.type === 'image_url') {
        const match = /^data:(image\/[a-z]+);base64,(.*)$/s.exec(block.image_url.url);
        if (!match) throw new Error('completion contract requires inline image data');
        const attachment = await ctx.attachments.saveImage({ data: Buffer.from(match[2], 'base64'), mediaType: match[1] });
        content.push({ type: 'image', attachment });
      } else throw new Error('unsupported completion content');
    }
    agent.followup(createUserMessage({ content, source: { kind: 'user' } }));
    await agent.whenIdle();
    if (softStop && !timeout && remainingTime() > 0 && mainOutput < spec.turn_budget) {
      finalizing = true;
      finalizationStarted = true;
      finalSeq = agent.session.seq;
      emit({ type: 'finalization_started', fraction: finalizeFraction, remaining_seconds: remainingTime()/1000 });
      agent.followup(createUserMessage({ content: [{type: 'text', text:
        'FINALIZE NOW. This is the single reserved finalization call within the original deadline, not a new attempt. '
        + 'Stop new investigation. Use the original task and already available evidence. '
        + (spec.completion_contract
          ? 'Return the complete final response in the exact originally requested format. Include complete executable code when required; never return a partial code block.'
          : 'Finish the originally requested workspace files now using write_file/edit_file. Preserve complete executable code and exact evidence references. Do not start new research or simulations.')
        + ' Keep explanation minimal. State unknowns honestly; never invent missing evidence.'}], source: {kind:'user'} }));
      await agent.whenIdle();
    }
    await ctx.sessions.flush(agent.session);
    let result = '', reasoning = '', reason = 'missing_terminal_event', terminalError;
    for (let seq = finalSeq ?? firstSeq; seq < agent.session.seq; seq++) {
      const event = agent.session.eventAt(seq);
      if (event?.type === 'assistant/message') {
        const text = event.data.message.content.filter(b => b.type === 'text').map(b => b.text).join('');
        if (text) result = text;
        reasoning += event.data.message.content.filter(b => b.type === 'reasoning').map(b => b.text ?? '').join('');
      }
      if (event?.type === 'turn/end') { reason = event.data.reason.kind; terminalError = event.data.reason.error; }
    }
    if (timeout) reason = 'timeout';
    else if (budgetExceeded) reason = 'budget_exceeded';
    else if (roundLimit) reason = 'tool_round_limit';
    else if (reason === 'error') reason = 'api_error';
    else if (reason === 'max-tokens') reason = 'incomplete_response';
    const agentCalls = calls.filter(call => call.purpose !== 'compaction');
    // pi-ai fills missing provider usage with zeros. A nonempty successful
    // completion cannot have zero output tokens; don't label that measured.
    const usageAvailable = agentCalls.length > 0 && agentCalls.every(call =>
      Number.isFinite(call.usage.outputTokens) && call.usage.outputTokens > 0);
    const boundedUsage = finalizationStarted && agentCalls.every(call =>
      (Number.isFinite(call.usage.outputTokens) && call.usage.outputTokens > 0)
      || (call.finalization_interrupted && Number.isInteger(call.max_tokens) && call.max_tokens > 0));
    const outputUpperBound = boundedUsage ? agentCalls.reduce((sum, call) => sum +
      (call.usage.outputTokens > 0 ? call.usage.outputTokens : call.max_tokens), 0) : null;
    if (!usageAvailable) {
      usage.output_tokens = null;
      if (reason === 'completed' && !boundedUsage) reason = 'usage_unavailable';
    }
    if (terminalError) result = JSON.stringify(terminalError);
    emit({ type: 'final', payload: { is_error: reason !== 'completed', result, reasoning, terminal_reason: reason,
      api_calls: calls, usage, output_tokens_upper_bound: outputUpperBound,
      finalization: {fraction: finalizeFraction, triggered: finalizationStarted}, num_turns: calls.filter(c => c.purpose !== 'compaction').length,
      thinking_tokens_reported: agentCalls.length > 0 && agentCalls.every(call => Number.isFinite(call.usage.reasoningTokens)),
      session_id: spec.session_id, tool_names: ctx.tools.schemas().map(t => t.name) } });
    input.close();
    exit(reason === 'completed' ? 0 : 1);
  }
}
