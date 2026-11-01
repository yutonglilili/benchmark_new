// Pinned DeepSeek Harness driver. No model-controlled process or filesystem API.
import { createInterface } from 'node:readline';
import { createRequire } from 'node:module';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { installModelPoolTransport, tokenizeContext } from './harness_transport.mjs';

const require = createRequire(join(process.env.DSH_NODE_MODULES, '../package.json'));
// Admission has its own watchdog; inference deadlines begin after admission.
// Avoid undici's independent 300s headers timer ending an admitted request early.
const { Agent, setGlobalDispatcher } = require('undici');
setGlobalDispatcher(new Agent({ headersTimeout: 0, bodyTimeout: 0 }));
const { createUserMessage } = await import(pathToFileURL(require.resolve('@deepseek-ai/dsh-llm')));
export const name = 'benchmark-harness-driver';
export const inject = ['agents', 'tools', 'llm', 'sessions', 'attachments', 'tokenMeter', 'compaction', 'systemPrompt'];

// Native pressure checks precede committing pending user messages. Ours opts in
// to pricing those messages before entering the step; other clients keep their
// existing behavior. Use the pinned native plugin's 0.8 pressure threshold.
export async function compactPendingMessages(ctx, agent, decision, signal, enabled = false, endpoint = undefined) {
  if (!enabled || signal.aborted || decision.kind !== 'enter' || !decision.messages.length) return null;
  const route = agent.session.requestHeader()?.config;
  if (!route) return null;
  const context = (await ctx.llm.resolveModelInfo(route.provider, route.model, signal)).context;
  if (!context) return null;
  const before = ctx.tokenMeter.measure(agent.session).totalTokens;
  let pending = decision.messages.reduce((sum, message) => sum + ctx.tokenMeter.estimateMessage(message), 0);
  if (endpoint && decision.messages.every(message => message.content.every(block => block.type === 'text'))) {
    const text = decision.messages.flatMap(message => message.content.map(block => block.text)).join('\n');
    const key = process.env.DSH_QWEN_API_KEY;
    const measured = await tokenizeContext(endpoint, {
      model: route.model, prompt: text, add_special_tokens: false,
    }, { signal, headers: key ? { authorization: `Bearer ${key}` } : undefined });
    // Preserve native role framing while pricing dense pending text with the
    // real model tokenizer, before it joins any summarization range.
    pending = Math.max(pending, measured.count + decision.messages.length * 4);
  }
  const threshold = Math.floor(context.contextWindow * 0.8);
  // The native listener already owns pressure at/above the threshold. Cover
  // the gap where committing this step's pending messages would cross it.
  if (before >= threshold || before + pending < threshold) return null;
  const result = await ctx.compaction.compactIfNeeded(agent, 'context-overflow', signal);
  return result === null ? null : { before_tokens: before, pending_tokens: pending,
    after_tokens: ctx.tokenMeter.measure(agent.session).totalTokens, threshold_tokens: threshold };
}

export function installStageDeadline(deadlineAt, emit, cancel) {
  if (!Number.isFinite(deadlineAt)) return () => {};
  emit({ type: 'stage_deadline_armed', deadline_at: deadlineAt,
    guard: 'driver-wall-deadline-v1', time: Date.now() / 1000 });
  // The model transport must stop at its own deadline even while the host is
  // waiting for a tool executor to shut down. Cleanup grants no inference time.
  const timer = setTimeout(() => {
    emit({ type: 'stage_deadline_reached', deadline_at: deadlineAt,
      time: Date.now() / 1000 });
    cancel('stage_time_exhausted');
  }, Math.max(0, Math.ceil(deadlineAt * 1000 - Date.now())));
  timer.unref();
  return () => clearTimeout(timer);
}

export function apply(ctx) {
  const input = createInterface({ input: process.stdin });
  const pending = new Map();
  let owned;
  let started = false;
  let stopReason;
  const requestStop = reason => {
    if (stopReason) return;
    stopReason = reason || 'cancelled';
    emit({ type: 'shutdown_started', reason: stopReason, time: Date.now() / 1000 });
    owned?.agent.cancel({ kind: 'parent' });
  };
  process.on('SIGTERM', () => requestStop('cancelled'));
  process.on('SIGINT', () => requestStop('cancelled'));
  input.on('close', () => { if (started) requestStop('cancelled'); });
  const emit = value => process.stdout.write(JSON.stringify(value) + '\n');
  const scopedStream = installModelPoolTransport(emit);
  const exit = ctx.get('appExit');
  if (!exit) throw new Error('benchmark driver requires dsh launcher');
  input.on('line', line => {
    try {
      const value = JSON.parse(line);
      if (value.type === 'cancel') {
        requestStop(value.reason);
      } else if (value.type === 'tool_result') {
        const resolve = pending.get(value.id);
        if (!resolve && stopReason) return;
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
    const clearStageDeadline = installStageDeadline(spec.request_policy?.deadline_at, emit, requestStop);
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
          if (stopReason || exec.signal.aborted) throw new Error('stage stopped');
          const id = String(exec.callId ?? crypto.randomUUID());
          const raw = await new Promise((resolve, reject) => {
            const cancel = () => { pending.delete(id); reject(new Error('tool cancelled')); };
            exec.signal.addEventListener('abort', cancel, { once: true });
            pending.set(id, value => { exec.signal.removeEventListener('abort', cancel); resolve(value); });
            emit({ type: 'tool', id, name: tool.name, arguments: args });
          });
          const value = typeof raw === 'string' ? JSON.parse(raw) : raw;
          if (value.ok === false) throw new Error(value.error?.message ?? JSON.stringify(value.error ?? value));
          const content = [];
          for (const block of value.content) {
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
    // Shared model-call deadline; completion clients retain their output contract.
    const policy = spec.request_policy;
    const timeBudget = policy.time_budget;
    const progressive = policy.delivery_mode === 'progressive' && !spec.completion_contract;
    const timeRemaining = () => (policy.deadline_at * 1000 - Date.now()) / 1000;
    const shouldCloseout = () => policy.delivery_only || timeRemaining() <= timeBudget.closeout_seconds;
    for (const [index, section] of (spec.native_tool_sections ?? []).entries()) {
      ctx.systemPrompt.section({
        name: 'benchmark-native:' + section.name, order: 1000 + index,
        text: () => progressive || !shouldCloseout() || ['tool:read', 'tool:write', 'tool:edit'].includes(section.name)
          ? section.text : '',
      });
    }
    let announcedBudget = false;
    let announcedTimePhase;
    let announcedTimeCompactions = -1;
    let closeoutActive = false;
    let closeoutGuidanceCompactions = -1;
    let lastGuidanceAt = -Infinity;
    let lastDeliveryProblems;
    let progressNoticeKey;
    let progressCompactions = 0;
    const usedAgentRequests = () => (policy.used ?? 0) + calls.filter(c => c.purpose !== 'compaction').length;
    ctx.on('system-prompt/assemble', async (_assembly, _context, next) => {
      const assembly = await next();
      if (progressive || !shouldCloseout()) return assembly;
      const allowed = new Set(['read', 'write', 'edit']);
      return { ...assembly, tools: assembly.tools.filter(tool => allowed.has(tool.name)) };
    });
    async function enterCloseout() {
      // Progressive agents have one continuous stage, with no 30-minute
      // permission/behaviour transition. Deadline cancellation stays host-owned.
      if (progressive) return;
      if (!shouldCloseout() || closeoutActive) return;
      const id = crypto.randomUUID();
      const result = await new Promise(resolve => {
        pending.set(id, resolve);
        emit({type: 'closeout_start', id, used: usedAgentRequests(), remaining_seconds: timeRemaining()});
      });
      if (!result.ok) throw new Error('closeout transition failed');
      closeoutActive = true;
    }
    async function checkDelivery() {
      const id = crypto.randomUUID();
      return await new Promise(resolve => {
        pending.set(id, resolve);
        emit({type: 'delivery_check', id});
      });
    }
    function currentDeliveryGuidance(delivery) {
      if (!closeoutActive || !delivery) return '';
      if (delivery.complete) {
        return '\nCurrent mechanical file checks pass. Finish any remaining semantic requirements, then report only the saved result.';
      }
      return `\nCurrent unresolved required-file checks: ${JSON.stringify(delivery.problems)}. Resolve every listed path before any other work. First save a valid, substantive minimal implementation for each unresolved file using existing conclusions; then improve those files only if time remains. Do not postpone one missing or invalid required file while polishing another. An unchanged copy or comment-only change is not substantive unless the original task explicitly requires it.`;
    }
    function currentPromptInSurface() {
      return owned.agent.session.surface.nodes.some(seq => {
        const event = owned.agent.session.eventAt(seq);
        return event?.type === 'user/message' && event.data.content.some(
          block => block.type === 'text' && block.text.includes(spec.prompt));
      });
    }
    function progressiveGuidance(delivery, promptAlreadyPending = false) {
      const total = timeBudget.analysis_seconds + timeBudget.closeout_seconds;
      const remaining = Math.max(0, timeRemaining());
      const milestone = remaining <= total * .15 ? 1 : 0;
      const compacted = calls.filter(c => c.purpose === 'compaction').length;
      // Bounded notices, not a new countdown after every tool. Changed file
      // checks alone do not keep interrupting the model's current work.
      const key = `${milestone}:${compacted}`;
      if (key === progressNoticeKey) return '';
      progressNoticeKey = key;
      if (closeoutActive) closeoutGuidanceCompactions = compacted;
      const restored = compacted > progressCompactions;
      progressCompactions = compacted;
      const first = milestone === 0 && compacted === 0;
      const focus = milestone === 1
        ? 'Finish delivery now. Fix outstanding requirements and run the necessary checks; defer optional improvements. Report unresolved issues truthfully.'
        : first
            ? 'Read the essential inputs, then save a substantive version early and keep code and metadata current. When editing code, check the main changed computation with a small independently predictable example, including a nontrivial input size. Keep checks bounded; compilation and matching recorded cases alone do not establish the claimed algorithm.'
            : 'Checkpoint the current substantive work and its required metadata before optional exploration. Address the listed delivery gaps as soon as the necessary evidence is available.';
      const checks = delivery?.complete
        ? 'Current structural delivery checks pass. Verify the stage requirements and finish when satisfied; this does not prove runtime correctness or task success.'
        : `Current delivery gaps: ${JSON.stringify(delivery?.problems ?? [])}. These checks do not assess strategy quality.`;
      let text = `Controller stage deadline (Unix seconds): ${policy.deadline_at}. ${Math.floor(remaining)} seconds remain, including model responses, summaries and tools. ${focus} `
        + 'The original tool permissions remain available, including commands, evidence and scratch needed for verification. The stage ends at the original hard deadline; no extra time or attempts are granted. '
        + 'Submit only candidates that meet the original stage requirements, including any minimum count. Do not invent variants or use placeholders to satisfy file checks. '
        + checks;
      if (restored && !promptAlreadyPending && !currentPromptInSurface()) text += `\nCurrent stage requirements, restored verbatim after context compaction:\n${spec.prompt}\nContinue saved work; this restores context and grants no new budget.`;
      emit({type: 'delivery_checkpoint', milestone, remaining_seconds: remaining,
        complete: delivery?.complete ?? null, problems: delivery?.problems ?? []});
      return text;
    }
    function budgetGuidance(delivery = null, promptAlreadyPending = false) {
      if (progressive) return progressiveGuidance(delivery, promptAlreadyPending);
      let text;
      if (spec.completion_contract) {
        // Single-response clients keep the exact original prompt before closeout.
        // A later native retry uses the remaining budget, never a fresh allowance.
        return closeoutActive ? `Finish the originally requested response within the remaining ${Math.max(0, Math.floor(timeRemaining()))} seconds. Preserve its required format and content; do not add a progress report or file-tool instructions.` : '';
      }
      const compacted = calls.filter(c => c.purpose === 'compaction').length;
      const deliveryProblems = JSON.stringify(delivery?.problems ?? null);
      const now = Date.now() / 1000;
      const stageEvents = spec.budget_guidance_mode === 'stage_events';
      // Opt-in latency experiment: retain the initial notice, phase transitions,
      // restored context and changed delivery failures; avoid adding the same
      // countdown on every model step. Host deadline/permissions stay enforced.
      if (announcedBudget && announcedTimePhase === closeoutActive
          && announcedTimeCompactions === compacted
          && lastDeliveryProblems === deliveryProblems
          && (stageEvents || ((spec.guidance_refresh_seconds ?? 0) > 0
          && now - lastGuidanceAt < spec.guidance_refresh_seconds))) return '';
      lastGuidanceAt = now;
      lastDeliveryProblems = deliveryProblems;
      if (announcedBudget && announcedTimePhase === closeoutActive && announcedTimeCompactions === compacted) {
        if (stageEvents) return currentDeliveryGuidance(delivery);
        const remaining = Math.max(0, Math.floor(timeRemaining()));
        const untilCloseout = remaining - timeBudget.closeout_seconds;
        const phase = closeoutActive
          ? 'Closeout is enforced; finish delivery using permitted file tools and existing conclusions.'
          : untilCloseout <= 300
            ? `Closeout starts in ${Math.max(0, untilCloseout)} seconds. Tool calls are checked when they execute, so a Bash or scratch-file call generated now may be rejected. Save required deliverables with the permitted file tools now.`
            : 'Closeout is not yet active; save current work before the announced tool restrictions begin.';
        return `${remaining} seconds remain in this stage. ${phase} No additional time is granted.${currentDeliveryGuidance(delivery)}`;
      }
      const previousCompactions = announcedTimeCompactions;
      announcedTimePhase = closeoutActive;
      announcedTimeCompactions = compacted;
      text = `This ${policy.delivery_only ? 'delivery extension' : 'stage'} has a wall-time budget of ${timeBudget.analysis_seconds + timeBudget.closeout_seconds} seconds, including model responses, summaries and tools. ${Math.max(0, Math.floor(timeRemaining()))} seconds remain. No request-count limit applies. ${policy.delivery_only ? 'The entire extension is for delivery only.' : `The final ${timeBudget.closeout_seconds} seconds are for delivery only.`} Current closeout is ${closeoutActive ? 'enforced' : 'not yet active'}. Implement and save the current task requirements throughout the stage; do not postpone all implementation until closeout. Finish outstanding required changes before optional polishing. Creating files alone does not fulfill their required contents. Required files: ${JSON.stringify(policy.required_files ?? [])}. File checks cover presence, nonempty content, Python syntax, ${policy.distinct_files?.length ? 'duplicate candidate code, ' : ''}and supplied execution-context paths. They do not establish that the requested changes were implemented or assess strategy quality. The original stage requirements remain authoritative. Report only saved work. ${closeoutActive ? 'Only permitted read/write/edit calls remain; no Bash, searches, raw evidence or new exploration. Finish using existing conclusions.' : 'Before closeout, save work needed for delivery in the declared deliverable paths: at closeout Bash, searches, raw evidence, images, arrays and scratch access will be disabled, and background jobs will stop. A request already running can cross that boundary; do not depend on a later scratch read or command to publish your drafts. After the boundary only read/write/edit within the declared guidance and deliverables remain. Use the current stage guidance; a deadline is not permission to omit its requirements.'}`;
      if (stageEvents) {
        text = `Controller stage deadline (Unix seconds): ${policy.deadline_at}. `
          + `${Math.max(0, Math.floor(timeRemaining()))} seconds remain, including model responses, summaries and tools. `
          + `The final ${timeBudget.closeout_seconds} seconds allow only read/write/edit within the declared paths; commands, searches and background jobs stop. `
          + `Current closeout is ${closeoutActive ? 'enforced' : 'not yet active'}. `
          + `Required files: ${JSON.stringify(policy.required_files ?? [])}. `
          + 'Use the supplied workspace tools and save work throughout the stage. File checks do not establish task quality.';
      }
      text += `\nCloseout paths (trees include descendants): ${JSON.stringify({read_paths: policy.read_paths, read_trees: policy.read_trees, write_paths: policy.write_paths, write_trees: policy.write_trees})}`;
      announcedBudget = true;
      if (closeoutActive) {
      return `Structural delivery checks do not establish policy quality or task success. Use the native read/write/edit tools to finish the declared deliverables. Read exact current text before editing; do not reconstruct it from a summary. A saved file is not evidence of successful execution. Before restricted closeout, use Bash for necessary compilation or numerical checks and for copying or moving files; those commands are unavailable during restricted closeout. Keep independent writes small enough for the output budget and await each result before a dependent edit. Follow the current task requirements and report unresolved work truthfully.`;
      }
      if (closeoutActive) {
        const compacted = calls.filter(c => c.purpose === 'compaction').length;
        if (compacted !== closeoutGuidanceCompactions) {
          closeoutGuidanceCompactions = compacted;
          if (policy.project_pending_context !== true || compacted > 0) {
            text += `\nCurrent stage instructions, restored verbatim for delivery requirements:\n${spec.prompt}\nCloseout restrictions above take precedence over further research/tool exploration in these instructions. Finish from existing conclusions; do not repeat completed work. The deadline and permissions in this message are current runtime state; ignore deadlines and permissions recalled in summaries. Files remain authoritative: a checkpoint is not exact current file content.`;
          }
        }
      }
      if (stageEvents && !closeoutActive && compacted > 0 && compacted !== previousCompactions) {
        text += `\nCurrent stage requirements, restored verbatim after context compaction:\n${spec.prompt}\nContinue from saved files and completed tool results. This restores the current task; it does not start a new stage or grant more time.`;
      }
      return text + currentDeliveryGuidance(delivery);
    }
    ctx.on('agent/pre-step', async (_step, next) => {
      const decision = await next();
      if (decision.kind !== 'enter') return decision;
      const promptAlreadyPending = decision.messages.some(message => message.content.some(
        block => block.type === 'text' && block.text.includes(spec.prompt)));
      await enterCloseout();
      const delivery = (progressive || closeoutActive) && !spec.completion_contract ? await checkDelivery() : null;
      const text = budgetGuidance(delivery, promptAlreadyPending);
      const pendingDecision = text ? { ...decision, messages: [...decision.messages,
        createUserMessage({ source: { kind: 'user' }, content: [{ type: 'text', text }] })] } : decision;
      const compacted = await compactPendingMessages(ctx, owned.agent, pendingDecision,
        _step.signal, policy.project_pending_context === true, spec.context_tokenizer_endpoint);
      if (compacted) {
        emit({ type: 'pending_context_compaction', ...compacted });
        // Compaction shares the stage clock and can cross into closeout.
        // Append current host guidance after it, rather than the stale estimate.
        await enterCloseout();
        const currentDelivery = (progressive || closeoutActive) && !spec.completion_contract ? await checkDelivery() : null;
        const currentText = budgetGuidance(currentDelivery, promptAlreadyPending);
        return currentText ? { ...decision, messages: [...decision.messages,
          createUserMessage({ source: { kind: 'user' }, content: [{ type: 'text', text: currentText }] })] } : decision;
      }
      return pendingDecision;
    });

    ctx.on('agent/request', async (_step, next) => {
      const { toolChoice: previousToolChoice, thinkingTokenBudget: previousThinkingBudget, ...request } = await next();
      // Provider overflow recovery can retry without another pre-step. Restore
      // lost stage context once, but never duplicate an intact/pending prompt.
      if (progressive && calls.filter(c => c.purpose === 'compaction').length > progressCompactions) {
        const text = budgetGuidance(await checkDelivery());
        if (text) owned.agent.session.append('user/message', createUserMessage({ source: { kind: 'user' },
          content: [{ type: 'text', text }] }), { surfaceOp: 'append' });
      }
      // Native overflow recovery may bypass pre-step; restore current guidance.
      if (!progressive && shouldCloseout() && (!closeoutActive
          || calls.filter(c => c.purpose === 'compaction').length !== closeoutGuidanceCompactions)) {
        await enterCloseout();
        const delivery = !spec.completion_contract ? await checkDelivery() : null;
        owned.agent.session.append('user/message', createUserMessage({ source: { kind: 'user' },
          content: [{ type: 'text', text: budgetGuidance(delivery) }] }), { surfaceOp: 'append' });
      }
      return { ...request, maxTokens: spec.max_tokens,
        ...(closeoutActive && !progressive
          ? { thinkingTokenBudget: policy.closeout_thinking_token_budget } : {}),
        ...(!spec.completion_contract ? { toolChoice: 'auto' } : {}),
        ...(!spec.completion_contract && spec.research_temperature != null
          ? { temperature: spec.research_temperature } : {}),
        ...(spec.completion_contract ? { temperature: spec.completion_contract.temperature } : {}),
      };
    });
    ctx.on('llm/stream', async function* (options, next) {
      if (stopReason) throw new Error('stage stopped');
      // Summaries share the stage deadline and closeout thinking ceiling.
      // Mutate the native request object: next() dispatches this exact object.
      if (!progressive && options.purpose === 'compaction' && shouldCloseout()) {
        options.thinkingTokenBudget = Math.min(options.thinkingTokenBudget ?? Infinity,
          policy.closeout_thinking_token_budget);
      }
      if ((options.purpose ?? 'agent') !== 'compaction') await enterCloseout();
      if (stopReason) throw new Error('stage stopped');
      const began = Date.now();
      const call = { purpose: options.purpose ?? 'agent', seconds: 0,
        queue_seconds: 0, max_tokens: options.maxTokens,
        thinking_token_budget_override: options.thinkingTokenBudget ?? null,
        usage: {}, status: 'running' };
      if (owned) call.estimated_input_tokens = ctx.tokenMeter.measure(owned.agent.session).totalTokens;
      calls.push(call);
      if (call.purpose !== 'compaction') emit({ type: 'agent_request_start', used: usedAgentRequests() });
      options = { ...options,
        exactContextPreflight: policy.project_pending_context === true,
        onAdmitted: queueMs => { call.queue_seconds += queueMs / 1000; return spec.request_timeout_ms; },
        onWireUsage: value => { call.wire_usage = value; },
      };
      try {
        for await (const chunk of scopedStream(options, next)) {
          if (chunk.type === 'usage') call.usage = chunk.usage;
          if (chunk.type === 'finish') call.finish = chunk.reason;
          yield chunk;
        }
        call.status = call.finish?.kind === 'error' ? 'error'
          : call.finish?.kind === 'max-tokens' ? 'truncated' : 'completed';
      } catch (error) {
        call.status = 'error'; call.error = String(error); throw error;
      } finally {
        if (call.status === 'running') call.status = 'cancelled';
        call.seconds = (Date.now() - began) / 1000;
        call.active_seconds = Math.max(0, call.seconds - call.queue_seconds);
        const wireReasoning = call.wire_usage?.completion_tokens_details?.reasoning_tokens;
        if (Number.isFinite(wireReasoning)) call.usage = { ...call.usage, reasoningTokens: wireReasoning };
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
    if (stopReason) throw new Error('stage stopped before turn');
    agent.followup(createUserMessage({ content, source: { kind: 'user' } }));
    let turnStart = firstSeq;
    while (true) {
      await agent.whenIdle();
      let finish;
      for (let seq = turnStart; seq < agent.session.seq; seq++) {
        const event = agent.session.eventAt(seq);
        if (event?.type === 'turn/end') finish = event.data.reason.kind;
      }
      if (stopReason) break;
      if (!spec.completion_contract && finish === 'completed') {
        const delivery = await checkDelivery();
        emit({type: 'delivery_status', ...delivery});
        if (!delivery.complete && timeRemaining() > 0) {
          turnStart = agent.session.seq;
          agent.followup(createUserMessage({source: {kind: 'user'}, content: [{type: 'text',
            text: `The stage has not delivered its required files. ${JSON.stringify(delivery.problems)}. Fix these delivery issues within the remaining ${Math.floor(timeRemaining())} seconds; do not restart research. Existing files are authoritative. No additional time is granted.`}]}));
          continue;
        }
      }
      // Continue output truncation in the same session and budget.
      if (finish !== 'max-tokens' || spec.completion_contract) break;
      turnStart = agent.session.seq;
      agent.followup(createUserMessage({ source: { kind: 'user' }, content: [{
        type: 'text',
        text: 'Your previous response was cut off at the output token limit. Tool calls in that truncated response were not executed. Continue the same task within its existing budget and permissions. Do not resend the same oversized response: use smaller submissions, omit repeated analysis, and use native edit operations to reuse existing text instead of regenerating unchanged long files. Reissue only the still-needed unexecuted operations; successful results from earlier responses remain valid. Dependent edits must wait for their tool results. The original task requirements still apply; do not replace unfinished work with placeholders. Truncation alone is not a reason to repeat completed research.',
      }] }));
    }
    await ctx.sessions.flush(agent.session);
    let result = '', reasoning = '', reason = 'missing_terminal_event', terminalError;
    for (let seq = firstSeq; seq < agent.session.seq; seq++) {
      const event = agent.session.eventAt(seq);
      if (event?.type === 'assistant/message') {
        const text = event.data.message.content.filter(b => b.type === 'text').map(b => b.text).join('');
        if (text) result = text;
        reasoning += event.data.message.content.filter(b => b.type === 'reasoning').map(b => b.text ?? '').join('');
      }
      if (event?.type === 'turn/end') { reason = event.data.reason.kind; terminalError = event.data.reason.error; }
    }
    if (stopReason) reason = stopReason;
    else if (reason === 'error') reason = 'api_error';
    else if (reason === 'max-tokens') reason = 'incomplete_response';
    const agentCalls = calls; // Compaction is billable model work too.
    // Missing usage is missing telemetry, never a reason to redo research.
    const total = field => agentCalls.length && agentCalls.every(call =>
      Number.isFinite(call.wire_usage?.[field]))
      ? agentCalls.reduce((sum, call) => sum + call.wire_usage[field], 0) : null;
    usage.input_tokens = total('prompt_tokens');
    usage.output_tokens = total('completion_tokens');
    usage.cache_read_input_tokens = agentCalls.length && agentCalls.every(call =>
      Number.isFinite(call.wire_usage?.prompt_tokens_details?.cached_tokens))
      ? agentCalls.reduce((sum, call) => sum + call.wire_usage.prompt_tokens_details.cached_tokens, 0) : null;
    const thinkingReported = agentCalls.length > 0 && agentCalls.every(call =>
      Number.isFinite(call.wire_usage?.completion_tokens_details?.reasoning_tokens));
    usage.output_tokens_details.thinking_tokens = thinkingReported
      ? agentCalls.reduce((sum, call) => sum + call.wire_usage.completion_tokens_details.reasoning_tokens, 0) : null;
    if (terminalError) result = JSON.stringify(terminalError);
    clearStageDeadline();
    emit({ type: 'final', payload: { is_error: reason !== 'completed', result, reasoning, terminal_reason: reason,
      api_calls: calls, usage, num_turns: calls.filter(c => c.purpose !== 'compaction').length,
      thinking_tokens_reported: thinkingReported,
      request_usage: { used: usedAgentRequests(), closeout_active: closeoutActive },
      session_id: spec.session_id, tool_names: ctx.tools.schemas().map(t => t.name) } });
    input.close();
    exit(reason === 'completed' ? 0 : 1);
  }
}
