"""CAP-X completion contract executed by the selected shared model runtime.

CAP-X owns candidate selection and feedback. Each independent completion gets
an isolated official session: adding hidden memory or workspace tools here
would change that algorithm. Its original system/text/images are preserved.
"""
from __future__ import annotations

import os
import math
import json
from pathlib import Path
import time
import uuid

from robolab.benchmark.model_runtime import run_model_agent, configured_model
from robolab.benchmark.model_defaults import QWEN_LOW_THINKING_BUDGET
from robolab.benchmark.unified import capx_request_seconds


def query_model_completion(args, messages: list[dict]) -> dict:
    if len(messages) != 2 or [m.get('role') for m in messages] != ['system', 'user']:
        raise ValueError('Unsupported CAP-X message contract; refusing to flatten or drop history')
    system = messages[0]['content']
    if not isinstance(system, str):
        raise ValueError('CAP-X system prompt must be text')
    content = messages[1]['content']
    if isinstance(content, str):
        content = [{'type': 'text', 'text': content}]
    if not isinstance(content, list) or not content:
        raise ValueError('CAP-X content must be nonempty')
    for block in content:
        if block.get('type') == 'text' and isinstance(block.get('text'), str):
            continue
        if block.get('type') == 'image_url' and block.get('image_url', {}).get('url', '').startswith('data:image/'):
            continue
        raise ValueError('Unsupported CAP-X content; refusing lossy conversion')
    root = os.environ.get('CAPX_MODEL_ROOT')
    if not root:
        raise ValueError('CAPX_MODEL_ROOT is required for durable audit records')
    endpoint = args.server_url.rstrip('/')
    if endpoint.endswith('/chat/completions'):
        endpoint = endpoint[:-len('/chat/completions')]
    env = dict(os.environ, HARNESS_BASE_URL=endpoint, QWEN_MAX_TOKENS=str(args.max_tokens))
    # CAP-X's explicit per-run budget must reach the same transport as ASPIRE.
    env['DSH_QWEN_THINKING_BUDGET'] = env.get(
        'CAPX_QWEN_THINKING_BUDGET',
        env.get('DSH_QWEN_THINKING_BUDGET', str(QWEN_LOW_THINKING_BUDGET)))
    if args.api_key:
        env['ASPIRE_OPENAI_API_KEY'] = args.api_key
    began = time.monotonic()
    # Opt-in matched-serving experiments; native CAP-X temperatures remain the default.
    temperature = float(env.get('CAPX_HARNESS_TEMPERATURE', args.temperature))
    if not math.isfinite(temperature) or not 0 <= temperature <= 2:
        raise ValueError('CAPX_HARNESS_TEMPERATURE must be finite and within [0, 2]')
    idle_seconds = capx_request_seconds()
    trial_deadline = time.time() + float(env.get('CAPX_TRIAL_TIMEOUT_SECONDS', 1800))
    if env.get('CAPX_STAGE_STATUS'):
        status = json.loads(Path(env['CAPX_STAGE_STATUS']).read_text())
        if status.get('status') != 'running':
            raise TimeoutError('CAP-X trial is no longer running')
        trial_deadline = float(status['deadline'])
    deadline = float(env.get('CAPX_ROUND_DEADLINE_EPOCH', '0') or 0)
    if deadline or env.get('CAPX_ACTIVE_BUDGET_FILE'):
        if env.get('CAPX_ACTIVE_BUDGET_FILE'):
            from robolab.benchmark.active_budget import ActiveBudget
            phase_state = ActiveBudget(env['CAPX_ACTIVE_BUDGET_FILE']).snapshot()
            remaining = phase_state['remaining_seconds']
            env['HARNESS_STAGE_LIMIT_SECONDS'] = str(phase_state['limit_seconds'])
        else:
            remaining = deadline - time.time()
        if remaining <= 0:
            raise TimeoutError('CAP-X generation round deadline exhausted')
        if deadline:
            trial_deadline = min(trial_deadline, deadline)
    model_config = configured_model(env) if env.get('BENCHMARK_MODEL_CONFIG') else {'provider': 'deepseek_harness'}
    cancel = getattr(args, 'cancel_event', None)
    # Only reissue a silent completion. Keep the same input and the original
    # trial deadline, but never let a partial answer enter the new conversation.
    for attempt in (1, 2):
        if time.time() >= trial_deadline or (cancel is not None and cancel.is_set()):
            raise TimeoutError('CAP-X trial expired or generation cancelled')
        session = 'capx-' + uuid.uuid4().hex
        role_root = Path(root).resolve() / session
        role_root.mkdir(parents=True, exist_ok=False)
        rc, payload = run_model_agent(model_config=model_config,
            prompt='', model=args.model, reasoning_effort=args.reasoning_effort,
            workspace=role_root, role_root=role_root, turn=1, session_id=session,
            timeout_seconds=None, request_timeout_seconds=idle_seconds,
            response_path=role_root / 'response.json', cancel_event=cancel,
            phase_budget_path=env.get('CAPX_ACTIVE_BUDGET_FILE'),
            log_path=role_root / 'runtime.log', environment=env,
            completion_contract={'system_prompt': system, 'content': content, 'temperature': temperature,
                                 'trial_deadline': trial_deadline})
        if not rc or not payload.get('idle_timeout') or payload.get('capx_continuation') or attempt == 2:
            break
        if payload.get('cleanup_confirmed') is False:
            break
        print(f'CAP-X model idle for {idle_seconds}s, retrying completion once (audit: {role_root})', flush=True)
    # The transport reports its own request deadline as api_error/TIMEOUT.
    # Preserve the timeout type so bounded trials consume the current round
    # and continue the same scene, just as for the outer Harness deadline.
    api_timeout = False
    if rc and payload.get('terminal_reason') == 'api_error':
        detail = payload.get('result')
        if isinstance(detail, str):
            try:
                detail = json.loads(detail)
            except (ValueError, TypeError):
                detail = None
        api_timeout = isinstance(detail, dict) and detail.get('code') == 'TIMEOUT'
    if rc and (payload.get('terminal_reason') in {'timeout', 'stage_time_exhausted'} or api_timeout):
        raise TimeoutError(f"Model timeout: {payload.get('result')} (audit: {role_root})")
    if rc:
        raise RuntimeError(f"{model_config['provider']} {payload['terminal_reason']}: {payload['result']} (audit: {role_root})")
    elapsed = time.monotonic() - began
    print(f"Time taken to query model via {model_config['provider']}: {elapsed:.2f} seconds", flush=True)
    native_usage = payload['usage']
    input_tokens, output_tokens = native_usage.get('input_tokens'), native_usage.get('output_tokens')
    usage = {'prompt_tokens': input_tokens, 'completion_tokens': output_tokens,
             'total_tokens': input_tokens + output_tokens if input_tokens is not None and output_tokens is not None else None,
             'prompt_tokens_details': {'cached_tokens': native_usage.get('cache_read_input_tokens')}}
    if payload.get('thinking_tokens_reported'):
        usage['completion_tokens_details'] = {'reasoning_tokens': native_usage['output_tokens_details']['thinking_tokens']}
    return {'content': payload['result'], 'reasoning': payload.get('reasoning'),
            'usage': usage, 'elapsed_seconds': elapsed, 'finish_reason': 'stop',
            'model_session': payload.get('session_id', session), 'model_response': str(role_root / 'response.json')}
