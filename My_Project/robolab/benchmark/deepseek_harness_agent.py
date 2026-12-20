"""Persistent Harness sessions with isolated native tools and context management."""
from __future__ import annotations
from robolab.benchmark.model_policy import (model_request_policy, _json, delivery_baselines, delivery_artifact_paths, delivery_status)

import atexit
import fcntl
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import shutil
import signal
import subprocess
import threading
import time
import urllib.request
from typing import Any, Mapping

from robolab.benchmark.harness_native_tools import INSTRUCTIONS as SYSTEM_INSTRUCTIONS, NativeTools, BACKEND
from robolab.benchmark.model_defaults import (
    QWEN_LOW_MAX_TOKENS,
    QWEN_LOW_THINKING_BUDGET,
    QWEN_COMPACTION_MAX_TOKENS,
)

PINNED_VERSION = "0.1.5-rc.2"
DRIVER = Path(__file__).with_name("harness_runtime.mjs")
_CHILDREN: set[subprocess.Popen] = set()






def _reap_child(child: subprocess.Popen) -> None:
    # A killed process can remain in a kernel wait. Retain ownership until reaped.
    child.wait()
    _CHILDREN.discard(child)


def stop_child(child: subprocess.Popen) -> dict | None:
    if child.poll() is None:
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(child.pid, sig)
            except ProcessLookupError:
                pass  # The child may exit between poll and signal.
            try:
                child.wait(timeout=5)
                break
            except subprocess.TimeoutExpired:
                if sig == signal.SIGKILL:
                    threading.Thread(target=_reap_child, args=(child,), daemon=True).start()
                    return {"status": "reap_pending", "pid": child.pid,
                            "error": "Child has not exited after SIGKILL and bounded wait"}
    _CHILDREN.discard(child)
    return None


def _record_child_cleanup(child: subprocess.Popen, payload: dict) -> None:
    try:
        diagnostic = stop_child(child)
    except Exception as exc:
        diagnostic = {"status": "cleanup_error", "pid": child.pid,
                      "error": f"{type(exc).__name__}: {exc}"}
    if diagnostic:
        payload["child_cleanup"] = diagnostic
        payload['original_terminal_reason'] = payload.get('terminal_reason')
        payload.update(is_error=True, terminal_reason="adapter_error",
                       result=diagnostic["error"])


@atexit.register
def close_harness_children() -> None:
    for child in tuple(_CHILDREN):
        stop_child(child)


def runtime_paths(environment: Mapping[str, str]) -> tuple[Path, Path]:
    configured = environment.get("HARNESS_DSH_BIN") or environment.get("ASPIRE_DSH_BIN") or shutil.which("dsh")
    if not configured:
        raise RuntimeError("ASPIRE_DSH_BIN must name the isolated pinned dsh executable")
    binary = Path(configured).expanduser().resolve(strict=True)
    modules = binary.parents[3]  # node_modules/@deepseek-ai/dsh/lib/bin.js
    package = json.loads((modules / "@deepseek-ai/dsh/package.json").read_text())
    if package["version"] != PINNED_VERSION:
        raise RuntimeError(f"Expected dsh {PINNED_VERSION}, got {package['version']}")
    return binary, modules


def build_patch(*, home: Path, modules: Path, endpoint: str, model: str,
                max_tokens: int, reasoning_effort: str = "low",
                thinking_budget: int | None = None,
                compaction: bool = True, system_prompt: str | None = None,
                workspace_instructions: str | None = None,
                workspace_instruction_channel: str = 'user',
                preserve_thinking: bool = True,
                context_window: int = 131072, tool_result_pruning: bool = True) -> list[dict]:
    if type(preserve_thinking) is not bool:
        raise ValueError('preserve_thinking must be boolean')
    if type(tool_result_pruning) is not bool:
        raise ValueError('tool_result_pruning must be boolean')
    # sdk-minimal has no coding persona/tool roster beyond the two shells we
    # explicitly disable. The SDK server is replaced by our narrow driver.
    disabled = ["sdk-jsonrpc-server", "llm-deepseek", "persistent-bash",
                "persistent-pwsh", "terminal-bash", "terminal-pwsh", "pty",
                "subprocess", "sandbox-policy", "sandbox", "jobs"]
    rows = [{"id": name, "disabled": True} for name in disabled]
    rows += [{"id": "system-prompt", "config": {
        "personaPrefix": ((system_prompt if system_prompt is not None else SYSTEM_INSTRUCTIONS)
            + ('\n\n' + workspace_instructions if workspace_instructions
               and workspace_instruction_channel == 'system' else '')),
        "includeHarnessIdentity": False, "includeRuntimeContext": False}},
        {"id": "sessions", "config": {"root": str(home / "sessions"), "compression": "none"}}]
    rows.append({"insert": [
        {"id": "qwen-provider", "name": "@deepseek-ai/dsh-llm-pi-ai", "config": {"providers": {"qwen-local": {
            "api": "openai-completions", "baseURL": endpoint,
            # Research and compaction each supply explicit reasoning settings.
            # Unspecified auxiliary requests do not inherit research thinking.
            "apiKeyEnv": "DSH_QWEN_API_KEY", "reasoning": "off",
            **({"thinkingBudgets": {reasoning_effort: thinking_budget}} if thinking_budget is not None else {}),
            "streamIdleTimeoutMs": 0,
            "timeoutMs": 0,  # Admission-aware request timing is owned by the transport.
            "models": [{"id": model, "contextWindow": context_window,
                        "maxTokens": max_tokens, "input": ["text", "image"],
                        "reasoningEfforts": {"off": None, "low": "low", "medium": "medium"}}],
            "compat": {"maxTokensField": "max_tokens", "supportsStore": False,
                       "supportsDeveloperRole": False, "supportsReasoningEffort": True,
                       "thinkingFormat": "chat-template", "requiresReasoningContentOnAssistantMessages": True,
            "thinkingTokenBudgetField": "thinking_token_budget",
            "chatTemplateKwargs": {
                "enable_thinking": {"$var": "thinking.enabled"}, "preserve_thinking": preserve_thinking,
                "reasoning_effort": {"$var": "thinking.effort", "omitWhenOff": True},
            }},
        }}}},
        {"id": "attachment-local", "name": "@deepseek-ai/dsh-attachment-local", "config": {"dshHome": str(home)}},
        {"id": "token-meter", "name": "@deepseek-ai/dsh-token-meter"},
        *([{"id": "tool-result-pruner", "name": "@deepseek-ai/dsh-compaction-tool-result-pruner"}]
          if tool_result_pruning else []),
        {"id": "compaction", "name": "@deepseek-ai/dsh-compaction-basic", "config": {
            "auto": compaction, "maxTokens": QWEN_COMPACTION_MAX_TOKENS,
            "reasoningEffort": "low", "thinkingTokenBudget": QWEN_LOW_THINKING_BUDGET}},
        {"id": "benchmark-driver", "name": str(DRIVER)},
    ]})
    if workspace_instructions is not None and workspace_instruction_channel != 'system':
        # Native instruction reconciliation restores this user-role baseline
        # after compaction. Only the owned Harness home's AGENTS.md is loaded;
        # repository and user-home instruction discovery is disabled.
        rows[-1]["insert"].extend([
            {"id": "instruction-fs", "name": "@deepseek-ai/dsh-fs-local"},
            {"id": "agent-instructions", "name": "@deepseek-ai/dsh-agent-instructions", "config": {
                "dshHome": str(home),
                "maxBytes": len(workspace_instructions.encode("utf-8")) + 4096,
                "projectRootMarkers": [], "instructionFileCandidates": [],
                "localInstructionFileCandidates": []}},
        ])
    return rows









class _StageCancellation:
    def __init__(self, external, deadline):
        self.external, self.deadline = external, deadline

    def is_set(self):
        deadline = self.deadline() if callable(self.deadline) else self.deadline
        return (self.external is not None and self.external.is_set()) or time.time() >= deadline


def run_deepseek_harness_agent(*, prompt: str, model: str, reasoning_effort: str,
        workspace: Path, role_root: Path, turn: int, session_id: str,
        timeout_seconds: float | None, response_path: Path,
        log_path: Path, environment: Mapping[str, str] | None = None,
        completion_contract: Mapping[str, Any] | None = None,
        request_timeout_seconds: float | None = None,
        cancel_event=None, phase_budget_path: str | None = None,
        system_prompt: str | None = None,
        workspace_instructions: str | None = None,
        request_policy: dict | None = None, host_tools=None) -> tuple[int, dict]:
    started = time.monotonic()
    env = dict(os.environ if environment is None else environment)
    if request_policy is None:
        request_policy = model_request_policy(json.loads(env.get("HARNESS_MODEL_POLICY", "{}")))
    request_policy = model_request_policy(request_policy, request_policy)
    deadline = None
    stage_clock = None
    external_cancel = cancel_event
    if request_policy and request_policy.get('time_budget'):
        request_policy = dict(request_policy)
        budget = request_policy['time_budget']
        if completion_contract and completion_contract.get('trial_deadline'):
            request_policy['deadline_at'] = completion_contract['trial_deadline']
        deadline = request_policy.setdefault('deadline_at', time.time() + sum(budget.values()))
        from .stage_clock import StageClock
        stage_clock = StageClock(request_policy)
        cancel_event = _StageCancellation(external_cancel, lambda: stage_clock.deadline)
    def stage_deadline():
        return stage_clock.deadline if stage_clock else deadline
    home = role_root.resolve() / "harness"
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    workspace = workspace.resolve(strict=True)
    required_files = request_policy.get('required_files', []) if request_policy else []
    artifact_paths = delivery_artifact_paths(request_policy)
    initial_deliverables = delivery_baselines(workspace, artifact_paths) if deadline and artifact_paths else {}
    from robolab.benchmark.workspace_tools import CloseoutAccess
    closeout = CloseoutAccess(workspace, request_policy) if request_policy else None
    payload: dict[str, Any] = {"provider": "deepseek_harness", "session_id": session_id,
        "is_error": True, "result": "", "terminal_reason": "adapter_error", "api_calls": [],
        "usage": {"input_tokens": None, "output_tokens": None, "cache_read_input_tokens": None,
                  "output_tokens_details": {"thinking_tokens": None}}}
    if request_policy:
        payload['request_policy'] = request_policy
    from robolab.benchmark.active_budget import ActiveBudget
    clock = None
    if timeout_seconds is not None and timeout_seconds > 0:
        clock = ActiveBudget(response_path.with_suffix('.active-budget.json'))
        clock.initialize(timeout_seconds)
    phase_clock = ActiveBudget(phase_budget_path) if phase_budget_path else None
    request_ids = set()
    admitted_leases = {}
    admitted_requests = 0
    model_requests = {}
    tool_calls = []
    child = None
    native_tools = None
    log_path.parent.mkdir(parents=True, exist_ok=True)
    events_path = response_path.with_suffix(".events.jsonl")
    events_path.parent.mkdir(parents=True, exist_ok=True)
    env.setdefault("DSH_QWEN_THINKING_BUDGET", str(QWEN_LOW_THINKING_BUDGET))
    def record_message(message):
        nonlocal admitted_requests
        if not isinstance(message, dict) or 'type' not in message:
            return False
        if message['type'] == 'pool_route':
            admitted_leases[message['request_id']] = message['lease_id']
        elif message["type"] in {'model_wait_start', 'model_admitted', 'model_request_end'}:
            ident = message['request_id']
            measurement = model_requests.setdefault(ident, {'request_id': ident})
            measurement[message['type'] + '_at'] = time.time()
            if message['type'] == 'model_wait_start':
                measurement.update({key: message[key] for key in ('purpose', 'model') if key in message})
            if message['type'] == 'model_request_end':
                measurement['terminal_status'] = message.get('status', 'finished')
            status = {'model_wait_start': 'waiting', 'model_admitted': 'running', 'model_request_end': 'finished'}[message['type']]
            if status == 'waiting':
                request_ids.add(ident)
            if stage_clock:
                stage_clock.admission(ident, waiting=status == 'waiting',
                                      occurred_at=message.get('time'))
            if status == 'running': admitted_requests += 1
            if clock: clock.update(ident, status)
            if phase_clock: phase_clock.update(ident, status)
            if status == 'finished':
                request_ids.discard(ident)
                if message.get('lease_released', True):
                    admitted_leases.pop(ident, None)
        elif message['type'] == 'model_wire_usage':
            model_requests.setdefault(message['request_id'], {'request_id': message['request_id']})['wire_usage'] = message['usage']
        elif message['type'] == 'model_response_identity':
            model_requests.setdefault(message['request_id'], {'request_id': message['request_id']}).update(
                {key: message[key] for key in ('provider_response_id', 'provider_request_id') if key in message})
        elif message["type"] == "api_call":
            payload.setdefault("api_calls", []).append(message["call"])
        else:
            return False
        from robolab.benchmark.usage_accounting import harness_usage
        _json(response_path.with_suffix('.usage.json'),
              {'model_requests': list(model_requests.values()),
               'accounting': harness_usage(model_requests.values()), 'updated_at': time.time()})
        return True

    try:
        request_timeout_ms = int((request_timeout_seconds or 0) * 1000)
        binary, modules = runtime_paths(env)
        endpoint = env.get("HARNESS_BASE_URL") or env.get("ASPIRE_OPENAI_BASE_URL") or env.get("OPENAI_BASE_URL")
        if not endpoint:
            raise ValueError("ASPIRE_OPENAI_BASE_URL is required")
        per_request = int(env.get("QWEN_MAX_TOKENS", str(QWEN_LOW_MAX_TOKENS)))
        if per_request < 1:
            raise ValueError("max_tokens must be positive")
        guidance_refresh_seconds = float(env.get("DSH_BUDGET_GUIDANCE_REFRESH_SECONDS", "0"))
        budget_guidance_mode = env.get('DSH_BUDGET_GUIDANCE_MODE', 'per_request')
        if budget_guidance_mode not in {'per_request', 'stage_events'}:
            raise ValueError('DSH_BUDGET_GUIDANCE_MODE must be per_request or stage_events')
        workspace_instruction_channel = env.get('DSH_WORKSPACE_INSTRUCTION_CHANNEL', 'user')
        if workspace_instruction_channel not in {'user', 'system'}:
            raise ValueError('DSH_WORKSPACE_INSTRUCTION_CHANNEL must be user or system')
        preserve_thinking = env.get('DSH_QWEN_PRESERVE_THINKING', '1')
        if request_policy.get('delivery_mode') == 'progressive' and preserve_thinking == '0':
            raise ValueError('progressive delivery requires preserved thinking; remove DSH_QWEN_PRESERVE_THINKING=0')
        if preserve_thinking not in {'0', '1'}:
            raise ValueError('DSH_QWEN_PRESERVE_THINKING must be 0 or 1')
        if not 0 <= guidance_refresh_seconds <= 300:
            raise ValueError("DSH_BUDGET_GUIDANCE_REFRESH_SECONDS must be between 0 and 300")
        research_temperature = env.get('DSH_RESEARCH_TEMPERATURE')
        if research_temperature is not None:
            research_temperature = float(research_temperature)
            if not 0 <= research_temperature <= 2:
                raise ValueError('DSH_RESEARCH_TEMPERATURE must be between 0 and 2')
        lock = (home / "owner.lock").open("a")
        with lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            binding = {"workspace": env.get("BENCHMARK_CONVERSATION_ROOT", str(workspace)), "session_id": session_id, "model": model,
                       "endpoint": endpoint, "version": PINNED_VERSION, "tool_backend": BACKEND}
            if env.get("DSH_MODEL_POOL_NAME"):
                binding.update(pool=env["DSH_MODEL_POOL_NAME"], pool_coordinator=env.get("DSH_MODEL_POOL_URL"))
            binding_path = home / "binding.json"
            if binding_path.exists():
                if json.loads(binding_path.read_text()) != binding:
                    raise RuntimeError("Harness session identity/route/tool backend mismatch; use a new session for native tools")
                resume = True
            else:
                if turn != 1:
                    raise RuntimeError("Missing prior Harness session; refusing silent history reset")
                resume = False
                _json(binding_path, binding)
            raw_thinking_budget = env.get("DSH_QWEN_THINKING_BUDGET")
            thinking_budget = int(raw_thinking_budget) if raw_thinking_budget is not None else None
            if thinking_budget is not None and thinking_budget < 0:
                raise ValueError("Qwen thinking budget must be non-negative")
            if not completion_contract:
                native_tools = NativeTools(workspace, modules, model)
                from .stage_tools import StageTools
                stage_tools = StageTools(workspace, host_tools)
            payload["tool_backend"] = BACKEND
            patch_path = home / "benchmark.patch.json"
            if workspace_instructions is not None:
                (home / "AGENTS.md").write_text(workspace_instructions, encoding="utf-8")
            patch = build_patch(home=home, modules=modules, endpoint=endpoint,
                                        model=model, max_tokens=per_request,
                                        reasoning_effort=reasoning_effort,
                                        thinking_budget=thinking_budget,
                                        system_prompt=completion_contract["system_prompt"] if completion_contract else system_prompt,
                                        workspace_instructions=workspace_instructions,
                                        workspace_instruction_channel=workspace_instruction_channel,
                                        preserve_thinking=preserve_thinking == '1',
                                        context_window=int(env.get("QWEN_CONTEXT_WINDOW", "131072")),
                                        tool_result_pruning=request_policy.get('delivery_mode') != 'progressive')
            payload['runtime_policy'] = {'budget_guidance_mode': budget_guidance_mode,
                'workspace_instruction_channel': workspace_instruction_channel,
                'tokenizer_reasoning_normalization': env.get('DSH_NORMALIZE_TOKENIZER_REASONING') == '1',
                'preserve_thinking': preserve_thinking == '1',
                'tool_result_pruning': request_policy.get('delivery_mode') != 'progressive'}
            _json(patch_path, patch)
            child_env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL", "TZ") if k in os.environ}
            child_env.update({k: env[k] for k in ("PATH", "LANG", "LC_ALL", "TZ") if k in env})
            if completion_contract:
                child_env["DSH_COMPLETION_IDLE"] = "1"
            child_env.update({"DSH_HOME": str(home), "DSH_NODE_MODULES": str(modules),
                              "DSH_QUEUE_TIMEOUT_SECONDS": env.get('DSH_QUEUE_TIMEOUT_SECONDS', '0'),
                              "DSH_REQUEST_TIMEOUT_SECONDS": str(request_timeout_ms / 1000),
                              "DSH_QWEN_API_KEY": env.get("ASPIRE_OPENAI_API_KEY") or env.get("OPENAI_API_KEY") or "local"})
            for key in ("DSH_MODEL_POOL_URL", "DSH_MODEL_POOL_NAME", "DSH_NORMALIZE_TOKENIZER_REASONING"):
                if env.get(key):
                    child_env[key] = env[key]
            if env.get("DSH_POOL_AFFINITY") == "1":
                if not env.get("DSH_MODEL_POOL_URL"):
                    raise ValueError("Session affinity requires a model pool")
                child_env["DSH_POOL_AFFINITY_KEY"] = hashlib.sha256(
                    f"{home}\0{session_id}".encode()).hexdigest()
            with log_path.open("a", encoding="utf-8") as log, events_path.open("w", encoding="utf-8") as trace:
                child = subprocess.Popen([str(binary), "--profile", "sdk-minimal", "--patch", str(patch_path)],
                    cwd=home, env=child_env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=log, text=True, bufsize=1, start_new_session=True)
                _CHILDREN.add(child)
                inbox: queue.Queue = queue.Queue()
                def read_stdout():
                    try:
                        for line in child.stdout:
                            inbox.put(line)
                    finally:
                        inbox.put(None)
                threading.Thread(target=read_stdout, daemon=True).start()
                def send(value):
                    if cancel_event is not None and cancel_event.is_set():
                        raise InterruptedError("Caller cancelled the model invocation")
                    try:
                        child.stdin.write(json.dumps(value, ensure_ascii=False) + "\n")
                        child.stdin.flush()
                    except BrokenPipeError:
                        if cancel_event is not None and cancel_event.is_set():
                            raise InterruptedError("Caller cancelled the model invocation") from None
                        raise
                send({"type": "run", "prompt": prompt, "workspace": str(workspace),
                      "session_id": session_id, "resume": resume, "model": model,
                      "effort": reasoning_effort, "max_tokens": per_request,
                      "request_timeout_ms": request_timeout_ms,
                      "guidance_refresh_seconds": guidance_refresh_seconds,
                      "budget_guidance_mode": budget_guidance_mode,
                      "research_temperature": research_temperature,
                      "tools": (native_tools.tools + stage_tools.schemas) if native_tools is not None else [],
                      "native_tool_sections": native_tools.sections if native_tools is not None else [],
                      "tool_backend": BACKEND,
                      "request_policy": request_policy,
                      "context_tokenizer_endpoint": endpoint if request_policy.get('project_pending_context') else None,
                      "completion_contract": completion_contract})
                while True:
                    if deadline is not None and time.time() >= stage_deadline():
                        raise TimeoutError('Stage wall-time budget exhausted')
                    if cancel_event is not None and cancel_event.is_set():
                        raise InterruptedError("Caller cancelled the model invocation")
                    snapshot = clock.snapshot() if clock else None
                    remaining = snapshot['remaining_seconds'] if snapshot else None
                    if remaining is not None and remaining <= 0:
                        raise TimeoutError("Harness admitted-time invocation deadline exceeded")
                    if phase_clock and phase_clock.snapshot()['remaining_seconds'] <= 0:
                        raise TimeoutError("CAP-X admitted-time generation deadline exceeded")
                    try:
                        line = inbox.get(timeout=.2)
                    except queue.Empty:
                        continue
                    if line is None:
                        if cancel_event is not None and cancel_event.is_set():
                            raise InterruptedError("Caller cancelled the model invocation")
                        raise RuntimeError(f"Harness exited without final result; see {log_path}")
                    trace.write(line)
                    trace.flush()
                    message = json.loads(line)
                    if record_message(message):
                        pass
                    elif message["type"] == "model_request_timeout":
                        payload.setdefault("api_calls", []).append(message["call"])
                        if completion_contract:
                            payload['idle_timeout'] = True
                            raise TimeoutError("Model response idle timeout")
                        raise TimeoutError("Admitted model request deadline exceeded")
                    elif message["type"] == "closeout_start":
                        if closeout is None:
                            raise RuntimeError('Unexpected closeout transition')
                        if request_policy.get('delivery_mode') != 'progressive':
                            if native_tools is not None:
                                native_tools.stop_jobs(cancel_event=cancel_event)
                        closeout.active = True
                        send({"type": "tool_result", "id": message['id'], "result": {"ok": True}})
                    elif message["type"] == "delivery_check":
                        send({'type': 'tool_result', 'id': message['id'],
                              'result': delivery_status(workspace, request_policy.get('required_files', []),
                                  request_policy.get('required_file_baselines'),
                                  request_policy.get('distinct_files'),
                                  request_policy.get('optional_files'))})
                    elif message["type"] == "tool":
                        tool_started = time.monotonic()
                        try:
                            if closeout:
                                NativeTools.check_closeout(closeout, message['name'], message['arguments'])
                            if native_tools is None:
                                raise RuntimeError("Tools are unavailable in this stage")
                            result = (stage_tools.execute(message["name"], message["arguments"], cancel_event=cancel_event,
                                before_publish=lambda: native_tools.stop_jobs(cancel_event=cancel_event))
                                if stage_tools.handles(message["name"]) else
                                native_tools.execute(message["name"], message["arguments"], cancel_event=cancel_event))
                        except (OSError, ValueError, TypeError, RuntimeError) as exc:
                            result = (stage_tools.error_response(message['name'], exc)
                                      if stage_tools.handles(message['name']) else
                                      json.dumps({'ok': False, 'error': f'{type(exc).__name__}: {exc}'}))
                        tool_calls.append({'name': message['name'], 'seconds': time.monotonic() - tool_started,
                                           'is_error': isinstance(result, str) and json.loads(result).get('ok') is False})
                        outcome = json.loads(result) if isinstance(result, str) else result
                        trace.write(json.dumps({'type': 'tool_execution', 'time': time.time(),
                            'id': message['id'], 'name': message['name'], 'backend': BACKEND,
                            'seconds': tool_calls[-1]['seconds'], 'ok': outcome.get('ok'),
                            'error': outcome.get('error')}, ensure_ascii=False) + '\n')
                        trace.flush()
                        send({"type": "tool_result", "id": message["id"], "result": result})
                    elif message["type"] == "final":
                        if deadline is not None and time.time() >= stage_deadline():
                            raise TimeoutError("Stage wall-time budget exhausted")
                        payload.update(message["payload"])
                        break
                exit_code = child.wait(timeout=10)
                if exit_code != 0 and not payload['is_error']:
                    raise RuntimeError(f"Harness reported success but exited {exit_code}")
    except InterruptedError as exc:
        stage_expired = (deadline is not None and time.time() >= stage_deadline()
                         and not (external_cancel and external_cancel.is_set()))
        payload.update(is_error=True, result=f"{type(exc).__name__}: {exc}",
                       terminal_reason="stage_time_exhausted" if stage_expired else "cancelled")
    except Exception as exc:
        stage_expired = deadline is not None and time.time() >= stage_deadline()
        if isinstance(exc, TimeoutError):
            reason = "stage_time_exhausted" if stage_expired else "timeout"
        else:
            reason = "adapter_error"
        payload.update(is_error=True, result=f"{type(exc).__name__}: {exc}",
                       terminal_reason=reason)
    finally:
        execution_finished = time.monotonic()
        payload['stage_execution_finished_at'] = time.time()
        stopped_deliverables = delivery_baselines(workspace, artifact_paths) if artifact_paths else {}
        # Request native cancellation, then drain final telemetry before closing
        # tools or publishing a response. No model/tool work is admitted here.
        if child is not None and child.poll() is None:
            payload['model_driver_stop_requested_at'] = time.time()
            try:
                child.stdin.write(json.dumps({'type': 'cancel', 'reason': payload.get('terminal_reason')}) + '\n')
                child.stdin.flush()
            except (BrokenPipeError, OSError, ValueError):
                pass
        if child is not None:
            drain_deadline = time.monotonic() + 10
            drained_final = False
            try:
                with events_path.open('a', encoding='utf-8') as final_trace:
                    while time.monotonic() < drain_deadline:
                        try:
                            line = inbox.get(timeout=.1)
                        except queue.Empty:
                            continue
                        if line is None:
                            break
                        final_trace.write(line)
                        final_trace.flush()
                        try:
                            message = json.loads(line)
                        except ValueError:
                            continue
                        record_message(message)
                        if isinstance(message, dict) and message.get('type') == 'final':
                            drained_final = True
                            # Keep the host's original termination reason/deadline;
                            # late output cannot become a successful new delivery.
                            for key in ('usage', 'api_calls', 'usage_unknown'):
                                if isinstance(message.get('payload'), dict) and key in message['payload']:
                                    payload[key] = message['payload'][key]
                    os.fsync(final_trace.fileno())
            except Exception as exc:
                payload.setdefault('cleanup_errors', []).append(
                    f'Telemetry drain: {type(exc).__name__}: {exc}')
            payload['shutdown'] = {'telemetry_drained': drained_final or child.poll() is not None,
                                   'driver_alive_after_drain': child.poll() is None}
            # A non-cooperating producer must be stopped before tool cleanup,
            # never left running for the additional tool shutdown interval.
            _record_child_cleanup(child, payload)
        # A final response ends the Agent's ownership of the workspace.  Any
        # background Bash job which the Agent did not explicitly await or stop
        # must not delay publication or mutate files after delivery.
        if native_tools is not None:
            try:
                native_tools.close(cancel=True)
            except Exception as exc:
                payload.setdefault('cleanup_errors', []).append(f'{type(exc).__name__}: {exc}')
                payload['original_terminal_reason'] = payload.get('terminal_reason')
                payload.update(is_error=True, terminal_reason='adapter_error',
                               result='Native tool cleanup failed; see cleanup_errors')
            payload['tool_cleanup'] = native_tools.cleanup_history
            if any(row.get('exited') is False for row in native_tools.cleanup_history):
                payload.setdefault('cleanup_errors', []).append('Native tool process still pending kernel cleanup')
        # Parent cancellation must not strand admitted slots until lease expiry.
        for lease_id in admitted_leases.values():
            for attempt in range(3):
                try:
                    request = urllib.request.Request(env['DSH_MODEL_POOL_URL']+'/release',
                        data=json.dumps({'lease_id': lease_id, 'status': 'parent_cleanup'}).encode(),
                        headers={'Content-Type': 'application/json'}, method='POST')
                    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=2):
                        pass
                    break
                except Exception as exc:
                    if attempt == 2:
                        # Preserve the model result while making failed cleanup visible.
                        payload.setdefault('pool_cleanup_errors', []).append({
                            'lease_id': lease_id, 'attempts': 3,
                            'error': f'{type(exc).__name__}: {exc}'})
        if payload.get('cleanup_errors') or payload.get('pool_cleanup_errors'):
            payload.setdefault('original_terminal_reason', payload.get('terminal_reason'))
            payload.update(is_error=True, terminal_reason='adapter_error',
                           result='Model runtime cleanup incomplete; see cleanup error records')
        for ident in request_ids:
            if clock: clock.update(ident, 'finished')
            if phase_clock: phase_clock.update(ident, 'finished')
            if stage_clock: stage_clock.admission(ident, waiting=False)
    if deadline is not None:
        deadline = stage_deadline()
        stopped_at = payload['stage_execution_finished_at']
        expired = stopped_at >= deadline
        payload['time_budget'] = {**request_policy['time_budget'], 'deadline_at': deadline,
                                  'remaining_seconds': max(0., deadline-stopped_at), 'expired': expired}
        payload['delivery'] = delivery_status(workspace, required_files,
            request_policy.get('required_file_baselines'), request_policy.get('distinct_files'),
            request_policy.get('optional_files'))
        final_deliverables = delivery_baselines(workspace, artifact_paths)
        published = (bool(artifact_paths) and stopped_deliverables != initial_deliverables
                     and final_deliverables == stopped_deliverables)
        if (payload.get('terminal_reason') == 'stage_time_exhausted' and artifact_paths
                and published and payload['delivery']['complete']):
            # ASPIRE publishes these files, not the Actor's final prose. The
            # stage deadline may interrupt that final message after every
            # required file has already been written and validated.
            payload.update(is_error=False, terminal_reason='completed',
                           completion_basis='required_files_at_deadline',
                           deadline_detail=payload.get('result'), result='')
    snapshot = clock.snapshot() if clock else None
    elapsed = time.monotonic() - started
    queued = sum(call.get('queue_seconds', 0) for call in payload.get('api_calls', []))
    payload['active_seconds'] = snapshot['used_seconds'] if snapshot else max(0., execution_finished - started - queued)
    payload['cleanup_seconds'] = max(0., time.monotonic() - execution_finished)
    payload['admission_excluded_seconds'] = max(0., execution_finished - started - payload['active_seconds'])
    payload["duration_ms"] = round(elapsed * 1000)
    for request in model_requests.values():
        request['usage_status'] = 'reported' if request.get('wire_usage') else 'unknown'
        if 'terminal_status' not in request:
            request['terminal_status'] = payload.get('terminal_reason', 'unknown')
    from robolab.benchmark.usage_accounting import harness_usage
    accounting = harness_usage(model_requests.values())
    payload['usage_accounting'] = accounting
    payload['usage_known'] = accounting['known_usage']
    payload['usage_unknown'] = not accounting['complete']
    payload['usage'].update(accounting['known_usage'] if accounting['complete'] else
                            {k: None for k in accounting['known_usage']})
    payload['model_requests'] = list(model_requests.values())
    payload['admitted_requests'] = admitted_requests
    payload['tool_calls'] = tool_calls
    payload["events_path"] = str(events_path)
    payload["harness_home"] = str(home)
    _json(response_path, payload)
    return int(payload["is_error"]), payload
