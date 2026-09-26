"""Opt-in DeepSeek Harness transport; ASPIRE still owns every protocol decision.

The pinned dsh agent loop owns conversation/history/compaction. Python retains
the existing workspace tool authority. No model-generated shell is executed.
"""
from __future__ import annotations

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

from robolab.benchmark.openai_workspace_agent import (
    SYSTEM_INSTRUCTIONS, WORKSPACE_TOOLS, execute_workspace_tool,
)

PINNED_VERSION = "0.1.5-rc.2"
DRIVER = Path(__file__).with_name("harness_runtime.mjs")
INLINE_CHARS = 16000
# Aspire's long fix/evidence turns can legitimately exceed two minutes.  Keep
# the per-request deadline explicit and auditable, while allowing the caller
# (CAP-X candidate calls, for example) to opt into its own 200-second limit.
REQUEST_TIMEOUT_MS = 400000
_CHILDREN: set[subprocess.Popen] = set()
SPILL_TOOL = {
    "name": "read_tool_output",
    "description": "Read an exact character range of this session's archived tool result. Continue at next_offset until complete; no content is summarized.",
    "parameters": {"type": "object", "properties": {
        "id": {"type": "string"}, "offset": {"type": "integer", "minimum": 0},
        "limit": {"type": "integer", "minimum": 1, "maximum": INLINE_CHARS}},
        "required": ["id", "offset", "limit"], "additionalProperties": False},
}


def _json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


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
        # Preserve an existing timeout/error so cleanup cannot mask its cause.
        if not payload.get("is_error"):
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


def probe_deepseek_harness(*, model: str, environment: Mapping[str, str]) -> dict:
    """Static runtime + endpoint discovery, not a generation/quality acceptance."""
    try:
        binary, _ = runtime_paths(environment)
        endpoint = environment.get("ASPIRE_OPENAI_BASE_URL") or environment.get("OPENAI_BASE_URL")
        if not endpoint:
            raise ValueError("missing model endpoint")
        key = environment.get("ASPIRE_OPENAI_API_KEY") or environment.get("OPENAI_API_KEY") or "local"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        request = urllib.request.Request(endpoint.rstrip('/') + '/models', headers={"Authorization": f"Bearer {key}"})
        with opener.open(request, timeout=5) as response:
            models = json.load(response)
        if model not in {item['id'] for item in models.get('data', [])}:
            raise ValueError("configured model not advertised by endpoint")
        return {"status": "passed", "provider": "deepseek_harness", "version": PINNED_VERSION,
                "binary": str(binary), "scope": "runtime and model discovery only"}
    except Exception as exc:
        return {"status": "failed", "error": str(exc), "provider": "deepseek_harness"}


def build_patch(*, home: Path, modules: Path, endpoint: str, model: str,
                max_tokens: int, reasoning_effort: str = "medium",
                thinking_budget: int | None = None,
                compaction: bool = True, system_prompt: str | None = None,
                request_timeout_ms: int = REQUEST_TIMEOUT_MS) -> list[dict]:
    # sdk-minimal has no coding persona/tool roster beyond the two shells we
    # explicitly disable. The SDK server is replaced by our narrow driver.
    disabled = ["sdk-jsonrpc-server", "llm-deepseek", "persistent-bash",
                "persistent-pwsh", "terminal-bash", "terminal-pwsh", "pty",
                "subprocess", "sandbox-policy", "sandbox", "jobs"]
    rows = [{"id": name, "disabled": True} for name in disabled]
    rows += [{"id": "system-prompt", "config": {
        "personaPrefix": system_prompt if system_prompt is not None else SYSTEM_INSTRUCTIONS + "\nLarge tool results are archived verbatim. Use read_tool_output for omitted ranges; do not treat a preview as the complete evidence.",
        "includeHarnessIdentity": False, "includeRuntimeContext": False}},
        {"id": "sessions", "config": {"root": str(home / "sessions"), "compression": "none"}}]
    rows.append({"insert": [
        {"id": "qwen-provider", "name": "@deepseek-ai/dsh-llm-pi-ai", "config": {"providers": {"qwen-local": {
            "api": "openai-completions", "baseURL": endpoint,
            "apiKeyEnv": "DSH_QWEN_API_KEY", "reasoning": reasoning_effort,
            "streamIdleTimeoutMs": request_timeout_ms + 900000,
            "retryPolicy": {"mode": "normal", "maxRetries": 0},
            "models": [{"id": model, "contextWindow": 131072,
                        "maxTokens": max_tokens, "input": ["text", "image"],
                        "reasoningEfforts": {"low": "low", "medium": "medium"}}],
            "compat": {"maxTokensField": "max_tokens", "supportsStore": False,
                       "supportsDeveloperRole": False, "supportsReasoningEffort": True,
                       "thinkingFormat": "openai", "requiresReasoningContentOnAssistantMessages": True,
            "chatTemplateKwargs": {
                "enable_thinking": True, "preserve_thinking": True,
                **({"thinking_budget": thinking_budget} if thinking_budget else {}),
            }},
        }}}},
        {"id": "attachment-local", "name": "@deepseek-ai/dsh-attachment-local", "config": {"dshHome": str(home)}},
        {"id": "token-meter", "name": "@deepseek-ai/dsh-token-meter"},
        {"id": "compaction", "name": "@deepseek-ai/dsh-compaction-basic", "config": {
            "auto": compaction, "thresholdRatio": 0.68, "retainTokens": 16000,
            "maxTokens": 8192, "compactionRetries": 1, "maxOverflowRetries": 1}},
        {"id": "benchmark-driver", "name": str(DRIVER)},
    ]})
    return rows


def dispatch_tool(workspace: Path, archive: Path, name: str, arguments: Any) -> Any:
    """Keep the original permissions; spill presentation only, never the file."""
    if name == "read_tool_output":
        try:
            ident, offset, limit = arguments["id"], arguments["offset"], arguments["limit"]
            if not isinstance(ident, str) or not re.fullmatch(r"[0-9a-f]{64}", ident):
                raise ValueError("invalid archive identity")
            if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= INLINE_CHARS:
                raise ValueError("invalid archive range")
            text = (archive / f"{ident}.txt").read_text(encoding="utf-8")
            end = min(len(text), offset + limit)
            return json.dumps({"ok": True, "id": ident, "offset": offset, "content": text[offset:end],
                               "next_offset": end if end < len(text) else None, "total_chars": len(text)}, ensure_ascii=False)
        except (KeyError, TypeError, ValueError, OSError) as exc:
            return json.dumps({"ok": False, "error": str(exc)})
    if name not in {t["name"] for t in WORKSPACE_TOOLS}:
        return json.dumps({"ok": False, "error": "tool not authorized"})
    result = execute_workspace_tool(workspace, name, json.dumps(arguments))
    if isinstance(result, str) and len(result) > INLINE_CHARS:
        ident = hashlib.sha256(result.encode()).hexdigest()
        archive.mkdir(parents=True, exist_ok=True)
        (archive / f"{ident}.txt").write_text(result, encoding="utf-8")
        return json.dumps({"archived": True, "id": ident, "total_chars": len(result),
                           "preview": result[:INLINE_CHARS], "next_offset": INLINE_CHARS,
                           "instruction": "Use read_tool_output to read the remaining exact result."}, ensure_ascii=False)
    return result


def run_deepseek_harness_agent(*, prompt: str, model: str, reasoning_effort: str,
        workspace: Path, role_root: Path, turn: int, session_id: str,
        timeout_seconds: int, max_output_tokens: int, response_path: Path,
        log_path: Path, environment: Mapping[str, str] | None = None,
        completion_contract: Mapping[str, Any] | None = None,
        request_timeout_seconds: int | None = None,
        cancel_event=None) -> tuple[int, dict]:
    started = time.monotonic()
    env = dict(os.environ if environment is None else environment)
    home = role_root.resolve() / "harness"
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    workspace = workspace.resolve(strict=True)
    payload: dict[str, Any] = {"provider": "deepseek_harness", "session_id": session_id,
        "is_error": True, "result": "", "terminal_reason": "adapter_error", "api_calls": [],
        "usage": {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0,
                  "output_tokens_details": {"thinking_tokens": 0}}}
    if env.get("ASPIRE_REPORT_DEADLINE_EPOCH"):
        timeout_seconds = min(timeout_seconds, float(env["ASPIRE_REPORT_DEADLINE_EPOCH"]) - time.time())
    from robolab.benchmark.active_budget import ActiveBudget
    clock = ActiveBudget(response_path.with_suffix('.active-budget.json'))
    clock.initialize(timeout_seconds if timeout_seconds > 0 else 1e12)
    phase_clock = ActiveBudget(env['CAPX_ACTIVE_BUDGET_FILE']) if env.get('CAPX_ACTIVE_BUDGET_FILE') else None
    request_ids = set()
    admitted_leases = {}
    queue_deadline = time.monotonic() + float(env.get('DSH_QUEUE_TIMEOUT_SECONDS', '900'))
    child = None
    log_path.parent.mkdir(parents=True, exist_ok=True)
    events_path = response_path.with_suffix(".events.jsonl")
    events_path.parent.mkdir(parents=True, exist_ok=True)
    env.setdefault("DSH_QWEN_THINKING_BUDGET", "8192")
    try:
        if env.get("ASPIRE_REPORT_DEADLINE_EPOCH") and timeout_seconds <= 0:
            raise TimeoutError("Report stage deadline already exhausted")
        if request_timeout_seconds is None:
            request_timeout_ms = (
                int(env["DSH_REQUEST_TIMEOUT_SECONDS"]) * 1000
                if "DSH_REQUEST_TIMEOUT_SECONDS" in env else REQUEST_TIMEOUT_MS
            )
        else:
            request_timeout_ms = request_timeout_seconds * 1000
        if not 0 < request_timeout_ms <= 900000:
            raise ValueError("Request deadline must be within (0, 900] seconds")
        if reasoning_effort not in {"low", "medium"}:
            raise ValueError("Harness reasoning effort must be low or medium")
        binary, modules = runtime_paths(env)
        endpoint = env.get("HARNESS_BASE_URL") or env.get("ASPIRE_OPENAI_BASE_URL") or env.get("OPENAI_BASE_URL")
        if not endpoint:
            raise ValueError("ASPIRE_OPENAI_BASE_URL is required")
        per_request = int(env.get("QWEN_MAX_TOKENS", "20480"))
        if not 1 <= per_request <= 20480 or max_output_tokens < 1:
            raise ValueError("invalid token budget")
        lock = (home / "owner.lock").open("a")
        with lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            binding = {"workspace": str(workspace), "session_id": session_id, "model": model,
                       "endpoint": endpoint, "version": PINNED_VERSION}
            if env.get("DSH_MODEL_POOL_NAME"):
                binding.update(pool=env["DSH_MODEL_POOL_NAME"], pool_coordinator=env.get("DSH_MODEL_POOL_URL"))
            binding_path = home / "binding.json"
            if binding_path.exists():
                if json.loads(binding_path.read_text()) != binding:
                    raise RuntimeError("Harness session identity/route mismatch; refusing history mix")
                resume = True
            else:
                if turn != 1:
                    raise RuntimeError("Missing prior Harness session; refusing silent history reset")
                resume = False
                _json(binding_path, binding)
            thinking_budget = int(env.get("DSH_QWEN_THINKING_BUDGET", "0") or 0)
            if thinking_budget < 0:
                raise ValueError("Qwen thinking budget must be non-negative")
            patch_path = home / "benchmark.patch.json"
            _json(patch_path, build_patch(home=home, modules=modules, endpoint=endpoint,
                                        model=model, max_tokens=per_request,
                                        reasoning_effort=reasoning_effort,
                                        thinking_budget=thinking_budget or None,
                                        system_prompt=completion_contract["system_prompt"] if completion_contract else None,
                                        request_timeout_ms=request_timeout_ms))
            child_env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL", "TZ") if k in os.environ}
            child_env.update({"DSH_HOME": str(home), "DSH_NODE_MODULES": str(modules),
                              "DSH_REQUEST_TIMEOUT_SECONDS": str(request_timeout_ms / 1000),
                              "DSH_QWEN_API_KEY": env.get("ASPIRE_OPENAI_API_KEY") or env.get("OPENAI_API_KEY") or "local"})
            if env.get("DSH_DIAGNOSTIC_REQUEST_TRACE") == "1":
                child_env["DSH_DIAGNOSTIC_REQUEST_TRACE"] = "1"
            for key in ("DSH_MODEL_POOL_URL", "DSH_MODEL_POOL_NAME", "DSH_QUEUE_TIMEOUT_SECONDS"):
                if env.get(key):
                    child_env[key] = env[key]
            if env.get("DSH_QWEN_REPETITION_PENALTY"):
                penalty = float(env["DSH_QWEN_REPETITION_PENALTY"])
                if not 1.0 <= penalty <= 1.2:
                    raise ValueError("Diagnostic repetition penalty must be within1.0..1.2")
                child_env["DSH_QWEN_REPETITION_PENALTY"] = str(penalty)
            if env.get("DSH_QWEN_THINKING_BUDGET"):
                budget = int(env["DSH_QWEN_THINKING_BUDGET"])
                if budget < 1:
                    raise ValueError("Qwen thinking budget must be positive")
                child_env["DSH_QWEN_THINKING_BUDGET"] = str(budget)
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
                    child.stdin.write(json.dumps(value, ensure_ascii=False) + "\n")
                    child.stdin.flush()
                send({"type": "run", "prompt": prompt, "workspace": str(workspace),
                      "session_id": session_id, "resume": resume, "model": model,
                      "effort": reasoning_effort, "max_tokens": per_request,
                      "turn_budget": max_output_tokens, "request_timeout_ms": request_timeout_ms,
                      "active_timeout_ms": timeout_seconds * 1000,
                      "stage_limit_ms": float(env.get("HARNESS_STAGE_LIMIT_SECONDS", timeout_seconds)) * 1000,
                      "finalize_fraction": float(env.get("DSH_FINALIZE_FRACTION", "0.1")),
                      "tools": [] if completion_contract else WORKSPACE_TOOLS + [SPILL_TOOL],
                      "completion_contract": completion_contract,
                      "report_deadline_ms": float(env["ASPIRE_REPORT_DEADLINE_EPOCH"]) * 1000 if env.get("ASPIRE_REPORT_DEADLINE_EPOCH") else None})
                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        raise TimeoutError("Candidate collection ended; reserve final 10% for synthesis")
                    snapshot = clock.snapshot()
                    remaining = snapshot['remaining_seconds']
                    if remaining <= 0:
                        raise TimeoutError("Harness admitted-time invocation deadline exceeded")
                    if snapshot['paused'] and time.monotonic() >= queue_deadline:
                        raise TimeoutError("Harness admission/startup watchdog exceeded")
                    if phase_clock and phase_clock.snapshot()['remaining_seconds'] <= 0:
                        raise TimeoutError("CAP-X admitted-time generation deadline exceeded")
                    try:
                        line = inbox.get(timeout=min(.2, remaining))
                    except queue.Empty:
                        continue
                    if line is None:
                        raise RuntimeError(f"Harness exited without final result; see {log_path}")
                    trace.write(line)
                    trace.flush()
                    message = json.loads(line)
                    if message['type'] == 'pool_route':
                        admitted_leases[message['request_id']] = message['lease_id']
                    elif message["type"] in {'model_wait_start', 'model_admitted', 'model_request_end'}:
                        ident = message['request_id']
                        status = {'model_wait_start': 'waiting', 'model_admitted': 'running', 'model_request_end': 'finished'}[message['type']]
                        if status == 'waiting':
                            request_ids.add(ident)
                            queue_deadline = time.monotonic() + float(env.get('DSH_QUEUE_TIMEOUT_SECONDS', '900'))
                        clock.update(ident, status)
                        if phase_clock: phase_clock.update(ident, status)
                        if status == 'finished':
                            request_ids.discard(ident)
                            if message.get('lease_released', True):
                                admitted_leases.pop(ident, None)
                    elif message["type"] == "tool":
                        if env.get("ASPIRE_REPORT_DEADLINE_EPOCH"):
                            remaining_stage = clock.snapshot()['remaining_seconds']
                            if remaining_stage <= 0:
                                raise TimeoutError("Report stage deadline exceeded")
                            if message["name"] == "bash":
                                message["arguments"]["timeout_seconds"] = min(
                                    int(message["arguments"].get("timeout_seconds", 60)),
                                    max(1, int(remaining_stage)),
                                )
                        result = dispatch_tool(workspace, home / "tool-results", message["name"], message["arguments"])
                        send({"type": "tool_result", "id": message["id"], "result": result})
                    elif message["type"] == "final":
                        payload.update(message["payload"])
                        break
                exit_code = child.wait(timeout=10)
                if exit_code != 0 and not payload['is_error']:
                    raise RuntimeError(f"Harness reported success but exited {exit_code}")
    except Exception as exc:
        payload.update(is_error=True, result=f"{type(exc).__name__}: {exc}",
                       terminal_reason="timeout" if isinstance(exc, TimeoutError) else "adapter_error")
    finally:
        if child is not None:
            _record_child_cleanup(child, payload)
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
        for ident in request_ids:
            clock.update(ident, 'finished')
            if phase_clock: phase_clock.update(ident, 'finished')
    snapshot = clock.snapshot()
    elapsed = time.monotonic() - started
    payload['active_seconds'] = snapshot['used_seconds']
    payload['admission_excluded_seconds'] = max(0., elapsed - snapshot['used_seconds'])
    payload["duration_ms"] = round(elapsed * 1000)
    payload["events_path"] = str(events_path)
    payload["harness_home"] = str(home)
    _json(response_path, payload)
    return int(payload["is_error"]), payload
