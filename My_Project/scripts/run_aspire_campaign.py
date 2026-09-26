#!/usr/bin/env python3
"""Manifest-driven ASPIRE campaign controller.

The controller owns campaign boundaries and phase transitions.  The task Actor
owns only the original ASPIRE development/search phase and writes findings;
native Lift2 evaluators own validation and held-out replay.
"""
from __future__ import annotations
import argparse, ast, atexit, concurrent.futures, copy, fcntl, hashlib, importlib.util, json, os, shutil, signal, subprocess, sys, time, uuid
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
from robolab.benchmark.campaign_manifest import CampaignManifest, CampaignTask, load_campaign_manifest
from robolab.benchmark.aspire_protocol import (
    development_protocol,
    heldout_protocol,
    validation_protocol,
)
from robolab.benchmark.aspire_workspace import (
    prepare_task_agent_workspace,
    publish_development_evidence,
)
from robolab.agent_tools import (
    create_default_registry,
    read_literal_agent_tools,
    read_literal_task_instruction,
)
from robolab.agent_tools.agent_evidence import validate_agent_evidence
from robolab.services import (
    load_service_specs,
    probe_service_health,
    service_health_url,
)
from robolab.benchmark.simulation_executor import (
    QueuedSimulationExecutor,
)
from robolab.benchmark.openai_workspace_agent import (
    WORKSPACE_TOOLS,
    execute_workspace_tool,
    probe_openai_responses,
    run_openai_workspace_agent,
)
from robolab.benchmark.codex_cli_agent import (
    inspect_codex_configuration,
    probe_codex_authentication,
    run_codex_cli_agent,
)
from robolab.benchmark.deepseek_harness_agent import (
    run_deepseek_harness_agent,
    probe_deepseek_harness,
)

LIFT2 = PROJECT_ROOT / "policies/ASPIRE/aspire/sim/scripts/lift2"
FINDINGS_CITATION_INSTRUCTIONS = (
    " Evidence citation requirements apply to the entire report, including tables, "
    "parentheses, examples, and repeated citations. Before citing a file, use the "
    "workspace tools to locate and read that existing development evidence file. "
    "Copy its complete workspace-relative path starting with evidence/ verbatim. "
    "Never abbreviate a cited path with ... or …, wildcard/glob characters, brace "
    "ranges, placeholders, or an omitted prefix; repeat the full path each time. "
    "A directory is not a file citation. Audit every citation before writing the "
    "final report, not only the first path named in a validation error. If evidence "
    "cannot be located, explicitly state the limitation instead of inventing a path "
    "or presenting an unsupported claim as established. Do not change policies or "
    "create evidence files to make citations pass. Use substantive level-2 Markdown sections "
    "covering every requested topic: Fix requires Root causes, Revisions, Cross-instance patterns, "
    "Limitations, Reusable public-API patterns, Skill promotion; EvoSearch requires Iteration "
    "leaderboards, Stopping reason, Winning hypothesis, Differences from Fix, Eliminated failures, "
    "Limitations, Reusable public-API patterns, Skill promotion. Combined headings are allowed. "
    "No draft titles, empty sections, TODO or placeholder sections. Where evidence is insufficient, "
    "state what is unknown and why in that section; do not invent findings."
)
TERMINAL_ARTIFACT_NAMES = frozenset({
    "benchmark_results.json", "trace.json", "result.json", "terminal_status.json",
})
POLICY_TERMINAL_STATUSES = frozenset({
    "policy_timeout",
    "policy_execution_error",
})

POLICY_RUNTIME_INSTRUCTIONS = (
    "Native ASPIRE executes the policy file with exec() and injects each allowed "
    "Tool API function directly into the global namespace. There is no tools "
    "object: call functions such as get_env_observation() directly, never "
    "tools.get_env_observation(). The file must invoke at least one allowed Tool "
    "API from its module execution path, either at top level or through a function "
    "that the module calls (an if __name__ == '__main__' entry point is valid). "
    "Never call exit(), quit(), sys.exit(), or os._exit(), and never raise "
    "SystemExit: ASPIRE catches process-exit exceptions as sandbox failures. The "
    "policy sandbox does not expose globals(), locals(), or vars(); do not call "
    "those builtins. Return "
    "from the policy function and optionally assign RESULT instead."
)


def _raise_on_termination(signum: int, _frame: Any) -> None:
    """Route SIGTERM through atexit so owned Isaac worker groups are reaped."""
    raise KeyboardInterrupt(f"received signal {signum}")


def _isaac_process_count(manifest: Any) -> int:
    execution = getattr(manifest, "execution", None)
    if not isinstance(execution, dict):
        return 1
    return max(1, int(execution.get("isaac_processes", 1)))


def _seed_timeout_seconds(manifest: Any) -> int:
    execution = getattr(manifest, "execution", {}) or {}
    return int(execution.get("seed_timeout_seconds", 600))

SEMANTIC_AGENT_ROLES = frozenset({
    "findings-analysis",
    "evosearch-analysis",
    "evosearch-findings",
    "promotion-review",
    "skill-curator",
    "zero-shot-report",
})


def _lexical_path(value: str | Path) -> Path:
    """Return an absolute path without resolving symlink components."""
    path = Path(value).expanduser()
    return (path if path.is_absolute() else Path.cwd() / path).absolute()


def _contains_symlink(path: str | Path) -> bool:
    current = _lexical_path(path)
    while True:
        if current.is_symlink():
            return True
        if current.parent == current:
            return False
        current = current.parent


def _responses_credentials(environment: dict[str, str]) -> bool:
    return bool(
        (environment.get("ASPIRE_OPENAI_API_KEY") or environment.get("OPENAI_API_KEY"))
        and (environment.get("ASPIRE_OPENAI_BASE_URL") or environment.get("OPENAI_BASE_URL"))
    )


def _agent_provider(environment: dict[str, str]) -> str:
    """Resolve the campaign Agent backend, with an explicit override."""

    provider = str(environment.get("ASPIRE_AGENT_PROVIDER") or "auto").strip().lower()
    if provider not in {"auto", "codex_cli", "openai_responses", "deepseek_harness"}:
        raise ValueError(
            "ASPIRE_AGENT_PROVIDER must be one of: auto, codex_cli, openai_responses, deepseek_harness"
        )
    return provider


def _use_codex_cli(role: str, environment: dict[str, str]) -> bool:
    """Select one backend consistently for task Actors and semantic roles."""
    provider = _agent_provider(environment)
    if provider == "codex_cli":
        return True
    if provider in {"openai_responses", "deepseek_harness"}:
        return False
    auth_source = inspect_codex_configuration(environment).get("auth_source")
    if (
        auth_source in {"access_token_env", "oauth_env", "auth.json_chatgpt"}
    ):
        return True
    if _responses_credentials(environment):
        return False
    return False


def _dynamic_workspace_tools() -> list[dict[str, Any]]:
    """Translate Responses function schemas to app-server dynamic tools."""
    return [
        {
            "type": "function",
            "name": str(tool["name"]),
            "description": str(tool.get("description", "")),
            "inputSchema": tool.get("parameters", {"type": "object"}),
        }
        for tool in WORKSPACE_TOOLS
    ]

# These defaults are deliberately conservative and are used only when a
# legacy manifest has no role map.  Campaign manifests should pin explicit
# values so a report can explain every invocation limit.
DEFAULT_AGENT_BUDGETS = {
    "fix-development": 32768,
    "findings-analysis": 16384,
    "evosearch-analysis": 16384,
    "evosearch-generation": 65536,
    "evosearch-findings": 16384,
    "promotion-review": 16384,
    "skill-curator": 16384,
    "final-report": 16384,
    "zero-shot-report": 16384,
}

# Original ASPIRE keeps one persistent task Actor through the complete Fix
# loop and one persistent task Actor through every EvoSearch iteration.  The
# controller still records the fine-grained invocation role for provenance,
# but roles in the same family resume one provider conversation.
_PERSISTENT_AGENT_SESSION = {
    "fix-development": "fix-actor",
    "findings-analysis": "fix-actor",
    "evosearch-analysis": "evosearch-actor",
    "evosearch-generation": "evosearch-actor",
    "evosearch-findings": "evosearch-actor",
}


def _agent_session_role(role: str) -> str:
    return _PERSISTENT_AGENT_SESSION.get(role, role)

_DEFAULT_AGENT_CONTINUATION_LIMIT = 2
_PROVIDER_TRANSPORT_CONTINUATION_LIMIT = 8
_PROVIDER_TRANSPORT_RETRY_DELAY_SECONDS = 30
_EVOSEARCH_POPULATION_TURN_LIMIT = 12
_EVOSEARCH_NO_PROGRESS_SESSION_ROTATION = 2


def _is_provider_transport_interruption(
    terminal_reason: str, provider_text: str
) -> bool:
    """Return whether a CLI failure is transient provider transport/rate-limit."""
    if terminal_reason != "cli_error":
        return False
    lowered = provider_text.lower()
    return any(
        marker in lowered
        for marker in (
            "stream disconnected before completion",
            "stream closed before response.completed",
            "connection reset",
            "connection refused",
            "connection closed",
            "bad gateway",
            "gateway timeout",
            "service unavailable",
            "status 502",
            "status 503",
            "status 504",
            "429 too many requests",
            "http 429",
        )
    )


def _is_recoverable_evosearch_generation_result(
    result_payload: dict[str, Any],
) -> bool:
    terminal_reason = result_payload.get("terminal_reason")
    if terminal_reason in {
        "budget_exceeded",
        "timeout",
        "tool_round_limit",
        "api_error",
        "incomplete_response",
        None,
    }:
        return True
    provider_failure_text = " ".join(
        str(result_payload.get(key) or "") for key in ("result", "stderr")
    )
    return _is_provider_transport_interruption(
        str(terminal_reason or ""), provider_failure_text
    )


def agent_budget(manifest: CampaignManifest | Any, role: str) -> int:
    protocol = getattr(manifest, "protocol", {}) or {}
    configured = protocol.get("agent_budgets")
    if isinstance(configured, dict) and isinstance(configured.get(role), int):
        return int(configured[role])
    # A manually constructed fixture often has only max_tokens. Preserve that
    # behavior; loaded campaign manifests use the explicit role defaults below.
    if "agent_budgets" not in protocol and "max_tokens" in protocol:
        return int(protocol["max_tokens"])
    return int(DEFAULT_AGENT_BUDGETS.get(role, protocol.get("max_tokens", 20480)))


def agent_timeout(manifest: CampaignManifest | Any, role: str) -> int:
    protocol = getattr(manifest, "protocol", {}) or {}
    configured = protocol.get("agent_timeouts")
    if role == "fix-development":
        return min(480, int(configured.get(role, 480))) if isinstance(configured, dict) else 480
    if role == "evosearch-generation":
        return min(600, int(configured.get(role, 600))) if isinstance(configured, dict) else 600
    if isinstance(configured, dict) and isinstance(configured.get(role), int):
        return int(configured[role])
    execution = getattr(manifest, "execution", {}) or {}
    return int(execution.get("timeout_seconds", 1800))


def agent_budgets(manifest: CampaignManifest | Any) -> dict[str, int]:
    roles = set(DEFAULT_AGENT_BUDGETS)
    protocol = getattr(manifest, "protocol", {}) or {}
    roles.update((protocol.get("agent_budgets") or {}).keys())
    return {role: agent_budget(manifest, role) for role in sorted(roles)}


def agent_timeouts(manifest: CampaignManifest | Any) -> dict[str, int]:
    roles = set(DEFAULT_AGENT_BUDGETS)
    protocol = getattr(manifest, "protocol", {}) or {}
    roles.update((protocol.get("agent_timeouts") or {}).keys())
    return {role: agent_timeout(manifest, role) for role in sorted(roles)}


def protocol_source_paths() -> dict[str, Path]:
    """Return the benchmark-owned sources that define campaign execution."""
    aspire_sim = PROJECT_ROOT / "policies/ASPIRE/aspire/sim"
    return {
        "campaign_controller": Path(__file__).resolve(),
        "cuda_mps_launcher": PROJECT_ROOT / "robolab/benchmark/cuda_mps.py",
        "protocol_labels": PROJECT_ROOT / "robolab/benchmark/aspire_protocol.py",
        "campaign_manifest_loader": PROJECT_ROOT / "robolab/benchmark/campaign_manifest.py",
        "campaign_preparer": PROJECT_ROOT / "scripts/prepare_aspire_campaign.py",
        "skill_snapshot_contract": PROJECT_ROOT / "robolab/benchmark/skill_snapshot.py",
        "workspace_builder": PROJECT_ROOT / "robolab/benchmark/aspire_workspace.py",
        "workspace_agent": PROJECT_ROOT / "robolab/benchmark/openai_workspace_agent.py",
        "semantic_cli_agent": PROJECT_ROOT / "robolab/benchmark/codex_cli_agent.py",
        "semantic_cli_sandbox": PROJECT_ROOT / "robolab/benchmark/landlock_exec.py",
        "native_evaluator": PROJECT_ROOT / "policies/aspire_family/evaluate.py",
        "aspire_tool_profile": PROJECT_ROOT / "policies/aspire_family/tool_profile.py",
        "candidate_evaluator": LIFT2 / "evaluate_candidates.py",
        "frozen_replay": LIFT2 / "run_frozen_program.py",
        "winner_selector": LIFT2 / "select_winner.py",
        "promotion_recorder": LIFT2 / "record_skill_promotion.py",
        "snapshot_freezer": LIFT2 / "freeze_snapshot.py",
        "lift2_api_adapter": aspire_sim / "cap/integrations/lift2/control.py",
        "cap_trace_logger": aspire_sim / "cap/integrations/trace_logger.py",
        "cap_runner": aspire_sim / "cap/envs/runner.py",
        "lift2_simulator_adapter": aspire_sim / "cap/envs/simulators/lift2_robolab.py",
        "agent_tool_registry": PROJECT_ROOT / "robolab/agent_tools/registry.py",
        "agent_tool_python_adapter": PROJECT_ROOT / "robolab/agent_tools/adapters/python_functions.py",
        "agent_tool_task_file": PROJECT_ROOT / "robolab/agent_tools/task_file.py",
        "agent_tool_contracts": PROJECT_ROOT / "robolab/agent_tools/contracts.py",
        "service_contracts": PROJECT_ROOT / "robolab/services/contracts.py",
        "service_supervisor": PROJECT_ROOT / "robolab/services/supervisor.py",
    }

TASK_STATUS_ORDER = (
    "development_running",
    "development_complete",
    "promotion_review",
    "promotion_recorded",
    "library_frozen",
    "validation_running",
    "validation_complete",
    "winner_selected",
    "winner_frozen",
    "evaluation_running",
    "evaluation_complete",
    "final_report_running",
    "final_report_ready",
    "complete",
)

def now() -> str:
    return datetime.now(timezone.utc).isoformat()

def digest(path: Path) -> str:
    h=hashlib.sha256()
    if path.is_file(): h.update(path.read_bytes())
    else:
        for f in sorted(x for x in path.rglob("*") if x.is_file()):
            h.update(f.relative_to(path).as_posix().encode()); h.update(b"\0"); h.update(f.read_bytes())
    return h.hexdigest()

def snapshot_content_digest(path: Path) -> str:
    h=hashlib.sha256()
    for item in sorted(candidate for candidate in path.rglob("*") if candidate.is_file()):
        if item.relative_to(path).as_posix()=="snapshot-manifest.json":
            continue
        h.update(item.relative_to(path).as_posix().encode())
        h.update(b"\0")
        h.update(item.read_bytes())
    return h.hexdigest()

def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp=path.with_suffix(path.suffix+'.tmp'); tmp.write_text(json.dumps(value,indent=2,sort_keys=True)+"\n"); tmp.replace(path)

def task_dir(root: Path, task: CampaignTask) -> Path: return root / "tasks" / task.task_id

def _accounted_output_tokens(payload):
    """Return measured usage or a verifiable conservative interrupted-stream cap."""
    if not isinstance(payload, dict):
        return None
    measured = (payload.get('usage') or {}).get('output_tokens')
    if type(measured) is int and measured >= 0:
        return measured
    upper = payload.get('output_tokens_upper_bound')
    calls = payload.get('api_calls') or []
    if type(upper) is not int or upper < 0 or not (payload.get('finalization') or {}).get('triggered'):
        return None
    total = 0
    main = [call for call in calls if call.get('purpose') != 'compaction']
    if not main:
        return None
    for call in main:
        used = (call.get('usage') or {}).get('outputTokens')
        if type(used) is int and used > 0:
            total += used
        elif call.get('finalization_interrupted') and type(call.get('max_tokens')) is int and call['max_tokens'] > 0:
            total += call['max_tokens']
        else:
            return None
    return upper if total == upper else None


def _agent_result_metadata(
    payload: dict[str, Any] | None, max_output_tokens: int
) -> dict[str, Any]:
    """Normalize GPT's machine-readable usage for one Controller invocation."""
    if payload is None:
        return {
            "usage_status":"unavailable",
            "budget_status":"unverifiable",
            "budget_scope":"controller_invocation_aggregate_output_tokens",
        }
    raw_usage=payload.get("usage")
    usage=raw_usage if isinstance(raw_usage,dict) else {}
    output_tokens=usage.get("output_tokens")
    measured=isinstance(output_tokens,int) and not isinstance(output_tokens,bool) and output_tokens>=0
    accounted = _accounted_output_tokens(payload)
    budget_status=(
        "within_budget" if accounted is not None and accounted<=max_output_tokens
        else "exceeded" if accounted is not None
        else "unverifiable"
    )
    return {
        "usage_status":"measured" if measured else "bounded" if accounted is not None else "unavailable",
        "budget_status":budget_status,
        "budget_scope":"controller_invocation_aggregate_output_tokens",
        "agent_result":{
            key:payload.get(key) for key in (
                "type","provider","subtype","is_error","stop_reason","terminal_reason",
                "duration_ms","duration_api_ms","num_turns","total_cost_usd",
                "session_id","provider_response_ids","usage","modelUsage",
                "output_tokens_upper_bound","finalization","api_calls",
            ) if key in payload
        },
    }


def _agent_invocation_paths(root: Path) -> list[Path]:
    return sorted(root.rglob("invocation.json")) if root.is_dir() else []


def _invocation_budget(
    invocation: dict[str, Any],
    max_output_tokens: int | None,
    role_budgets: dict[str, int] | None,
) -> int:
    role = str(invocation.get("role") or "")
    if role_budgets and role in role_budgets:
        return int(role_budgets[role])
    configured = invocation.get("max_output_tokens")
    if isinstance(configured, int) and not isinstance(configured, bool):
        return int(configured)
    return 20480 if max_output_tokens is None else int(max_output_tokens)


def agent_invocation_gate(
    root: Path,
    max_output_tokens: int | None = None,
    *,
    role_budgets: dict[str, int] | None = None,
) -> list[str]:
    """Reject explicit Agent failures or measured per-invocation budget violations."""
    issues=[]
    for path in _agent_invocation_paths(root):
        try:
            invocation=json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            issues.append(f"invalid Agent invocation record {path}: {exc}")
            continue
        status=invocation.get("status")
        if status in {"failed", "budget_exceeded"}:
            if not invocation.get("superseded_by"):
                issues.append(f"Agent invocation {path} has terminal status {status}")
        budget = _invocation_budget(invocation, max_output_tokens, role_budgets)
        budget_status=invocation.get("budget_status")
        output_tokens=_accounted_output_tokens(invocation.get("agent_result"))
        if not invocation.get("superseded_by") and (budget_status=="exceeded" or (
            isinstance(output_tokens,int)
            and not isinstance(output_tokens,bool)
            and output_tokens>budget
        )):
            issues.append(
                f"Agent invocation {path} used {output_tokens} output tokens, "
                f"exceeding {budget}"
            )
        response=path.with_name("response.json")
        if invocation.get("schema_version",1)>=2 and status=="running":
            issues.append(f"Agent invocation {path} is still running")
        if (
            invocation.get("schema_version",1)>=2
            and status in {"complete","recovered_from_output"}
            and not isinstance(output_tokens,int)
        ):
            issues.append(f"Agent invocation {path} has no measured or bounded output usage")
        if status=="running" and response.is_file():
            try:
                payload=json.loads(response.read_text(encoding="utf-8"))
                observed=((payload.get("usage") or {}).get("output_tokens"))
                if (
                    isinstance(observed,int)
                    and not isinstance(observed,bool)
                    and observed>budget
                ):
                    issues.append(
                        f"running Agent invocation {path} produced {observed} output "
                        f"tokens, exceeding {budget}"
                    )
            except Exception as exc:
                issues.append(f"invalid Agent response {response}: {exc}")
    return issues


def recover_finished_agent_invocations(
    root: Path,
    entry: dict[str, Any],
    max_output_tokens: int | None = None,
    *,
    role_budgets: dict[str, int] | None = None,
    allow_generation_recovery: bool = False,
) -> list[str]:
    """Finalize a schema-v3 invocation if GPT's atomic response survived a crash."""
    issues=[]
    for path in _agent_invocation_paths(root):
        try:
            invocation=json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            issues.append(f"invalid Agent invocation record {path}: {exc}")
            continue
        if invocation.get("schema_version",1)<2:
            continue
        status=invocation.get("status")
        role=str(invocation.get("role") or "")
        session=(entry.get("agent_sessions") or {}).get(
            _agent_session_role(role)
        ) or (entry.get("agent_sessions") or {}).get(role)
        if status in {"failed", "budget_exceeded"}:
            turn = int(invocation.get("turn", 0))
            accepted_successor: Path | None = None
            for successor in sorted(path.parent.parent.glob("turn_*/invocation.json")):
                try:
                    successor_payload = json.loads(
                        successor.read_text(encoding="utf-8")
                    )
                except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                    continue
                if int(successor_payload.get("turn", 0)) <= turn:
                    continue
                if successor_payload.get("status") in {
                    "complete", "recovered_from_artifacts", "recovered_from_output"
                }:
                    accepted_successor = successor
                    break
            if accepted_successor is not None:
                invocation.update({
                    "superseded_by": str(accepted_successor),
                    "recovery": "later invocation of this role was accepted",
                })
                write_json(path, invocation)
                continue
        # A prior controller version recorded a provider-side partial
        # Responses result as a terminal ``failed`` invocation.  Generation
        # resumes in the same session and later supersedes this record, so do
        # not let the pre-phase invocation gate prevent that continuation.
        # Keep the original response and error metadata intact for raw
        # accounting; only the Controller lifecycle status changes.
        terminal_reason = str(
            ((invocation.get("agent_result") or {}).get("terminal_reason")) or ""
        )
        agent_result = invocation.get("agent_result") or {}
        response_result: Any = ""
        response_path = path.with_name("response.json")
        if response_path.is_file():
            try:
                response_payload = json.loads(response_path.read_text(encoding="utf-8"))
                response_result = response_payload.get("result") or ""
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                # The normal invocation gate will report malformed response
                # artifacts; recovery classification must remain best-effort.
                response_result = ""
        provider_error_text = " ".join(
            [
                *(str(agent_result.get(key) or "") for key in ("result", "stderr")),
                str(response_result),
            ]
        ).lower()
        # Account-side 402/403 failures are not useful to retry immediately:
        # credentials or balance must first be fixed outside the Controller.
        # An explicit campaign resume is that recovery boundary, so allow the
        # failed invocation to be superseded then while retaining the original
        # provider response for accounting and diagnosis.
        provider_account_interruption = (
            terminal_reason == "cli_error"
            and (
                "402 payment required" in provider_error_text
                or "403 forbidden" in provider_error_text
                or "余额不足" in provider_error_text
                or "insufficient balance" in provider_error_text
                or "insufficient credit" in provider_error_text
            )
        )
        provider_session_interruption = (
            terminal_reason == "cli_error"
            and (
                "no rollout found" in provider_error_text
                or "thread not found" in provider_error_text
                or "unknown thread" in provider_error_text
            )
        )
        provider_transport_interruption = (
            _is_provider_transport_interruption(
                terminal_reason, provider_error_text
            )
        )
        local_session_interruption = (
            terminal_reason == "cli_error"
            and "codex_home points to" in provider_error_text
            and "does not exist" in provider_error_text
        )
        recoverable_generation_reasons = {
            "budget_exceeded", "timeout", "tool_round_limit", "api_error",
            "incomplete_response", "",
        }
        if (
            status in {"failed", "budget_exceeded"}
            and (
                terminal_reason in recoverable_generation_reasons
                or provider_account_interruption
                or provider_session_interruption
                or provider_transport_interruption
                or local_session_interruption
            )
            and role == "evosearch-generation"
            and (
                terminal_reason == "incomplete_response"
                or allow_generation_recovery
                or provider_account_interruption
                or provider_session_interruption
                or provider_transport_interruption
                or local_session_interruption
            )
        ):
            invocation.update({
                "status": "recoverable_interruption",
                "recovery": "validate generated population and resume the EvoSearch generation session if incomplete",
                "recovery_pending": True,
            })
            write_json(path, invocation)
            if isinstance(session, dict):
                session.update({"status": "recoverable_interruption"})
            continue
        # Older controllers treated the first provider truncation in a formal
        # phase as terminal.  On resume, convert it into the first consumed
        # recovery slot so the phase can continue the same session.  The
        # original invocation and response remain immutable evidence, while
        # ``superseded_by`` keeps the pre-phase gate from rejecting it before
        # the continuation can run.
        if (
            status in {"failed", "budget_exceeded"}
            and (
                terminal_reason in recoverable_generation_reasons
                or provider_account_interruption
                or provider_session_interruption
                or provider_transport_interruption
                or local_session_interruption
            )
            and role != "evosearch-generation"
            and isinstance(session, dict)
            and int(session.get("recovery_attempts", 0)) < (
                _PROVIDER_TRANSPORT_CONTINUATION_LIMIT
                if provider_transport_interruption
                else _DEFAULT_AGENT_CONTINUATION_LIMIT
            )
        ):
            recovery_attempts = int(session.get("recovery_attempts", 0)) + 1
            invocation.update({
                "status": "recoverable_interruption",
                "recovery": "resume will continue the same Agent session",
                "recovery_pending": True,
                "superseded_by": "continuation_pending",
            })
            write_json(path, invocation)
            session.update({
                "status": "recoverable_interruption",
                "recovery_attempts": recovery_attempts,
            })
            entry.setdefault("agent_recoveries", []).append({
                "type": "recoverable_agent_interruption",
                "role": role,
                "detail": terminal_reason or "provider interruption",
                "attempt": recovery_attempts,
                "recorded_at": now(),
                "recovered_during_resume": True,
            })
            continue
        if status in {"complete","recovered_from_output"}:
            output_tokens=_accounted_output_tokens(invocation.get("agent_result"))
            if not isinstance(output_tokens,int) or isinstance(output_tokens,bool):
                issues.append(f"Agent invocation {path} has no measured or bounded output usage")
                continue
            if isinstance(session,dict) and int(session.get("turns",0))<int(
                invocation.get("turn",0)
            ):
                session["turns"]=int(invocation["turn"])
                session.update({
                    "status":status,
                    "last_finished_at":invocation.get("finished_at"),
                })
            continue
        if status!="running":
            continue
        response=path.with_name("response.json")
        if not response.is_file():
            # The Controller may have been stopped while the provider request
            # was in flight, before the response could be atomically written.
            # This is a Controller lifecycle interruption, not an Agent or
            # experiment failure. Preserve the incomplete invocation as raw
            # provenance and advance the logical turn so the phase can issue a
            # fresh, self-contained request on resume.
            turn = int(invocation.get("turn", 0))
            successor = path.parent.parent / f"turn_{turn + 1:03d}" / "invocation.json"
            invocation.update({
                "status": "controller_interrupted",
                "finished_at": now(),
                "recovery": "no atomic response existed when the Controller resumed",
                "superseded_by": str(successor),
            })
            write_json(path, invocation)
            if isinstance(session, dict):
                session["turns"] = max(int(session.get("turns", 0)), turn)
                session.update({"status": "recoverable_interruption"})
            continue
        try:
            payload=json.loads(response.read_text(encoding="utf-8"))
            if not isinstance(payload,dict):
                raise ValueError("Agent JSON result is not an object")
        except Exception as exc:
            issues.append(f"invalid Agent response {response}: {exc}")
            continue
        budget = _invocation_budget(invocation, max_output_tokens, role_budgets)
        metadata=_agent_result_metadata(payload,budget)
        if metadata["usage_status"] not in {"measured", "bounded"}:
            issues.append(f"Agent response {response} has no measured or bounded output usage")
            continue
        status=(
            "budget_exceeded" if metadata["budget_status"]=="exceeded"
            else "failed" if payload.get("is_error")
            else "recovered_from_output"
        )
        invocation.update({
            "status":status,
            "returncode":0 if status=="recovered_from_output" else None,
            "finished_at":now(),
            "recovery":"completed GPT response adopted after Controller interruption",
            "response":_artifact_record(response),
            **metadata,
        })
        write_json(path,invocation)
        if isinstance(session,dict):
            session["turns"]=max(int(session.get("turns",0)),int(invocation.get("turn",0)))
            session.update({"status":status,"last_finished_at":now()})
        if status!="recovered_from_output":
            issues.append(f"recovered Agent invocation {path} has terminal status {status}")
    return issues


def summarize_agent_usage(
    root: Path,
    max_output_tokens: int | None = None,
    *,
    role_budgets: dict[str, int] | None = None,
) -> dict[str, Any]:
    totals={
        "input_tokens":0,
        "cache_creation_input_tokens":0,
        "cache_read_input_tokens":0,
        "output_tokens":0,
        "thinking_tokens":0,
    }
    total_cost=0.0
    measured_cost=0
    measured=0
    unavailable=[]
    unavailable_cost=[]
    exceeded=[]
    paths=_agent_invocation_paths(root)
    for path in paths:
        try:
            invocation=json.loads(path.read_text(encoding="utf-8"))
            result=invocation.get("agent_result") or {}
            usage=result.get("usage") or {}
            cost=result.get("total_cost_usd")
            if isinstance(cost,(int,float)) and not isinstance(cost,bool):
                total_cost+=float(cost)
                measured_cost+=1
            else:
                unavailable_cost.append(str(path))
            output_tokens=usage.get("output_tokens")
            if not isinstance(output_tokens,int) or isinstance(output_tokens,bool):
                unavailable.append(str(path))
                continue
            measured+=1
            for key in (
                "input_tokens","cache_creation_input_tokens",
                "cache_read_input_tokens","output_tokens",
            ):
                value=usage.get(key,0)
                if isinstance(value,int) and not isinstance(value,bool):
                    totals[key]+=value
            details=usage.get("output_tokens_details") or {}
            thinking=details.get("thinking_tokens",0)
            if isinstance(thinking,int) and not isinstance(thinking,bool):
                totals["thinking_tokens"]+=thinking
            budget = _invocation_budget(invocation, max_output_tokens, role_budgets)
            if output_tokens>budget and not invocation.get("superseded_by"):
                exceeded.append(str(path))
        except Exception:
            unavailable.append(str(path))
            unavailable_cost.append(str(path))
    return {
        "budget_scope":"controller_invocation_aggregate_output_tokens",
        "max_output_tokens_per_invocation":max_output_tokens,
        "max_output_tokens_by_role": role_budgets or {},
        "invocation_count":len(paths),
        "measured_invocation_count":measured,
        "unavailable_invocations":unavailable,
        "budget_exceeded_invocations":exceeded,
        **totals,
        "cost_status":(
            "measured" if measured_cost==len(paths)
            else "partial" if measured_cost
            else "unavailable"
        ),
        "cost_measured_invocation_count":measured_cost,
        "cost_unavailable_invocations":unavailable_cost,
        "total_cost_usd":round(total_cost,12) if measured_cost==len(paths) else None,
    }

def run_native(
    command: list[str],
    log: Path,
    env: dict[str, str],
    *,
    timeout_seconds: int | None = None,
) -> None:
    """Run a controller-owned native phase and fail closed on non-zero exit."""
    log.parent.mkdir(parents=True, exist_ok=True)
    child_env = dict(env)
    child_env.setdefault("PYTHONUNBUFFERED", "1")
    with log.open("a", encoding="utf-8", buffering=1) as fh:
        fh.write(f"\n[{now()}] native launch: {command}\n")
        proc = subprocess.Popen(
            command, cwd=PROJECT_ROOT, env=child_env, stdout=fh,
            stderr=subprocess.STDOUT, text=True, start_new_session=True,
        )
        try:
            returncode = proc.wait(timeout=timeout_seconds)
        except subprocess.TimeoutExpired as error:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
            fh.write(f"\n[{now()}] native timeout after {timeout_seconds}s\n")
            _write_native_terminal_status(
                log.parent,
                status="timeout",
                error=f"native command timed out after {timeout_seconds}s",
            )
            raise RuntimeError(
                f"native command timed out after {timeout_seconds}s; see {log}"
            ) from error
        except BaseException:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
            fh.write(f"\n[{now()}] native command interrupted by controller\n")
            _write_native_terminal_status(
                log.parent,
                status="interrupted",
                error="native command interrupted by controller",
            )
            raise
        fh.write(f"\n[{now()}] native exit: {returncode}\n")
    if returncode != 0:
        _write_native_terminal_status(
            log.parent,
            status="failed",
            error=f"native command exited with status {returncode}",
        )
        raise RuntimeError(f"native command failed ({returncode}); see {log}")
    # A later successful retry supersedes an earlier timeout/failure marker.
    (log.parent / "terminal_status.json").unlink(missing_ok=True)


def run_simulation_native(
    command: list[str],
    log: Path,
    env: dict[str, str],
    *,
    timeout_seconds: int | None = None,
) -> None:
    """Run an Isaac evaluation locally or through the durable single-consumer queue."""
    queue_path = env.get("ASPIRE_SIM_QUEUE")
    if not queue_path:
        run_native(command, log, env, timeout_seconds=timeout_seconds)
        return
    if timeout_seconds is None:
        raise ValueError("queued simulation requires a timeout")
    root = Path(env.get("ASPIRE_CAMPAIGN_ROOT", log.parents[1])).resolve()
    executor = QueuedSimulationExecutor(
        Path(queue_path),
        campaign_root=root,
        project_root=PROJECT_ROOT,
        poll_interval_seconds=float(env.get("ASPIRE_SIM_POLL_SECONDS", "0.25")),
        lease_seconds=float(env.get("ASPIRE_SIM_LEASE_SECONDS", "300")),
        campaign_id=env.get("ASPIRE_CAMPAIGN_ID", "default"),
        queue_namespace=env.get("ASPIRE_QUEUE_NAMESPACE"),
        wave_id=env.get("ASPIRE_WAVE_ID", "default"),
        controller_id=env.get("ASPIRE_CONTROLLER_ID", "default"),
        worker_pool_id=env.get("ASPIRE_WORKER_POOL_ID", "default"),
        worker_health_path=(
            Path(env["ASPIRE_SIM_WORKER_HEALTH"])
            if env.get("ASPIRE_SIM_WORKER_HEALTH")
            else None
        ),
        max_queue_depth=(
            int(env["ASPIRE_SIM_MAX_QUEUE_DEPTH"])
            if env.get("ASPIRE_SIM_MAX_QUEUE_DEPTH")
            else None
        ),
        submit_timeout_seconds=float(
            env.get("ASPIRE_SIM_SUBMIT_TIMEOUT_SECONDS", "300")
        ),
    )
    executor.execute(
        command,
        log,
        timeout_seconds=int(timeout_seconds),
        max_attempts=int(env.get("ASPIRE_MAX_TRIAL_ATTEMPTS", "1")),
        task_id=env.get("ASPIRE_TASK_ID"),
        phase=env.get("ASPIRE_SIM_PHASE"),
        scene_usd=(
            _lexical_path(env["ASPIRE_SCENE_USD"])
            if env.get("ASPIRE_SCENE_USD")
            else None
        ),
    )


def _retryable_lifecycle_error(value: Any) -> bool:
    """Return whether a failure represents a resumable controller/queue stop."""
    message = str(value or "").lower()
    return (
        "worker shutdown interrupted simulation" in message
        or "simulation worker reported stopped while job was queued" in message
        or "database is locked" in message
        or "database table is locked" in message
        or "resident isaac executor closed stdout before its result" in message
        or "resident isaac executor exited with status" in message
    )


def run_native_with_retries(
    command: list[str],
    log: Path,
    env: dict[str, str],
    *,
    timeout_seconds: int,
    retries: int,
    journal: Path | None = None,
    simulation: bool = False,
) -> None:
    """Retry an idempotent controller-owned native phase.

    The evaluator scripts use append-only candidate attempts and ``--resume``;
    retrying the wrapper therefore resumes missing candidates instead of
    replaying completed ones.  A small journal makes an interrupted wrapper
    observable without treating a partial summary as complete.
    """
    if retries < 0:
        raise ValueError("retries must be non-negative")

    journal_payload: dict[str, Any] = {"schema_version": 1, "attempts": []}
    if journal is not None and journal.is_file():
        try:
            prior = json.loads(journal.read_text(encoding="utf-8"))
            if (
                isinstance(prior, dict)
                and isinstance(prior.get("attempts"), list)
                and prior.get("command") == command
            ):
                journal_payload = prior
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            pass
    prior_attempts = journal_payload.get("attempts")
    if not isinstance(prior_attempts, list):
        prior_attempts = []
        journal_payload["attempts"] = prior_attempts
    if any(
        isinstance(item, dict) and item.get("status") == "complete"
        for item in prior_attempts
    ):
        return
    # A Controller/process interruption leaves the current attempt in
    # ``running`` state. It is neither a completed experiment nor an
    # infrastructure retry, so preserve it as raw provenance without charging
    # the retry budget. A resumed evaluator is idempotent and will reuse all
    # already-complete candidate/seed artifacts.
    for item in prior_attempts:
        lifecycle_interruption = isinstance(item, dict) and _retryable_lifecycle_error(
            item.get("error")
        )
        if isinstance(item, dict) and (
            item.get("status") == "running" or lifecycle_interruption
        ):
            item.update({
                "status": "interrupted",
                "error": (
                    str(item.get("error"))
                    if lifecycle_interruption
                    else "Controller stopped before the native phase returned"
                ),
                "finished_at": now(),
                "recovery": "resumed without consuming native retry budget",
            })
    failures = sum(
        1
        for item in prior_attempts
        if isinstance(item, dict) and item.get("status") == "infrastructure_failed"
    )
    if journal is not None:
        write_json(journal, journal_payload)
    if failures >= retries + 1:
        raise RuntimeError(
            "native retry budget exhausted without a complete result; "
            f"see {journal}"
        )
    retry_index = failures
    lifecycle_retries = 0
    while retry_index <= retries:
        record = {
            "schema_version": 1,
            "retry_index": retry_index,
            "attempts_allowed": retries + 1,
            "command": command,
            "timeout_seconds": timeout_seconds,
            "status": "running",
            "started_at": now(),
        }
        journal_payload.setdefault("command", command)
        journal_payload.setdefault("timeout_seconds", timeout_seconds)
        journal_payload["attempts"].append(record)
        if journal is not None:
            write_json(journal, journal_payload)
        try:
            runner = run_simulation_native if simulation else run_native
            runner(command, log, env, timeout_seconds=timeout_seconds)
        except Exception as exc:
            lifecycle_interruption = _retryable_lifecycle_error(exc)
            record.update({
                "status": (
                    "interrupted" if lifecycle_interruption
                    else "infrastructure_failed"
                ),
                "error": str(exc),
                "finished_at": now(),
            })
            if journal is not None:
                write_json(journal, journal_payload)
            if lifecycle_interruption:
                # The queue will requeue this same immutable job on the next
                # submission. Retry now without charging the native failure
                # budget; cap repetitions so a corrupt queue cannot spin.
                lifecycle_retries += 1
                if lifecycle_retries <= 3:
                    continue
                raise RuntimeError(
                    "repeated transient queue interruptions prevented native resume"
                ) from exc
            if retry_index >= retries:
                raise
            retry_index += 1
            continue
        except BaseException as exc:
            record.update({
                "status": "interrupted",
                "error": f"{type(exc).__name__}: {exc}",
                "finished_at": now(),
            })
            if journal is not None:
                write_json(journal, journal_payload)
            raise
        record.update({"status": "complete", "finished_at": now()})
        if journal is not None:
            write_json(journal, journal_payload)
        return

from robolab.benchmark.cuda_mps import MpsPool, gpu_environment


def env_for(args: argparse.Namespace, manifest: CampaignManifest, root: Path) -> dict[str,str]:
    e=os.environ.copy(); e["PYTHONPATH"]=f"{PROJECT_ROOT/'policies/ASPIRE'}:{PROJECT_ROOT}"+(f":{e['PYTHONPATH']}" if e.get('PYTHONPATH') else "")
    # These jobs are fully headless and may be started by a queue worker with
    # no controlling terminal.  Accepting the EULA here, before any Isaac
    # import, prevents Kit's interactive prompt from consuming a whole
    # code/seed watchdog window.
    e["OMNI_KIT_ACCEPT_EULA"] = "YES"
    e["ACCEPT_EULA"] = "Y"
    e["PRIVACY_CONSENT"] = "Y"
    e["ASPIRE_CAMPAIGN_ROOT"]=str(root); e["ASPIRE_MANIFEST"]=str(manifest.path); e["ASPIRE_SERVICE_CONFIG"]=str(Path(args.service_config).resolve())
    e["CUDA_VISIBLE_DEVICES"]=",".join(str(item) for item in manifest.execution["gpu_ids"])
    e["ASPIRE_TRIAL_TIMEOUT_SECONDS"]=str(manifest.execution["timeout_seconds"])
    e["ASPIRE_MAX_TRIAL_ATTEMPTS"]=str(manifest.execution["retries"]+1)
    scheduler = getattr(manifest, "scheduler", None) or {}
    if scheduler.get("backend") == "sqlite":
        queue_path = scheduler.get("queue_path")
        if not isinstance(queue_path, str) or not queue_path:
            raise ValueError("sqlite scheduler has no normalized queue_path")
        queue = _lexical_path(queue_path)
        if _contains_symlink(queue):
            raise ValueError("scheduler.queue_path must not contain symlinks")
        queue_resolved = queue.resolve(strict=False)
        try:
            queue_resolved.relative_to(PROJECT_ROOT.resolve())
        except ValueError as exc:
            raise ValueError(
                "scheduler.queue_path must be inside the project root"
            ) from exc
        e["ASPIRE_SIM_QUEUE"] = str(queue)
        e["ASPIRE_SIM_POLL_SECONDS"] = str(scheduler.get("poll_interval_seconds", 0.25))
        e["ASPIRE_SIM_LEASE_SECONDS"] = str(scheduler.get("lease_seconds", 300))
        if scheduler.get("max_queue_depth") is not None:
            e["ASPIRE_SIM_MAX_QUEUE_DEPTH"] = str(scheduler["max_queue_depth"])
        e["ASPIRE_SIM_SUBMIT_TIMEOUT_SECONDS"] = str(
            scheduler.get("submit_timeout_seconds", 300)
        )
        # Namespace IDs are part of queue provenance.  Explicit manifest
        # values are stable across resume; otherwise derive them from the
        # immutable source manifest and campaign root.
        identity = hashlib.sha256(
            f"{manifest.path}\0{root.resolve()}".encode("utf-8")
        ).hexdigest()[:24]
        campaign_id = str(scheduler.get("campaign_id") or f"campaign-{identity}")
        queue_namespace = str(scheduler.get("queue_namespace") or campaign_id)
        e["ASPIRE_CAMPAIGN_ID"] = campaign_id
        e["ASPIRE_QUEUE_NAMESPACE"] = queue_namespace
        e["ASPIRE_WAVE_ID"] = str(scheduler.get("wave_id") or "default")
        e["ASPIRE_CONTROLLER_ID"] = str(
            scheduler.get("controller_id") or f"controller-{identity}"
        )
        e["ASPIRE_WORKER_POOL_ID"] = str(
            scheduler.get("worker_pool_id") or f"pool-{identity}"
        )
        health_root = Path(
            e.get("ASPIRE_PARALLEL_PARENT_ROOT", str(root))
            if e.get("ASPIRE_SIM_WORKER_EXTERNAL") == "1"
            else str(root)
        )
        e["ASPIRE_SIM_WORKER_HEALTH"] = str(
            health_root / "simulation-worker-health.json"
        )
    return e


def _write_native_terminal_status(
    directory: Path, *, status: str, error: str
) -> None:
    """Persist controller-level failures when native code exits before a result."""
    write_json(
        directory / "terminal_status.json",
        {
            "schema_version": 1,
            "status": status,
            "error": error,
            "recorded_at": now(),
        },
    )


def _mark_controller_resumed(state: dict[str, Any]) -> bool:
    """Make live resume state truthful while retaining the prior terminal state."""
    previous_status = state.get("status")
    if previous_status == "complete":
        return False
    state.setdefault("resume_history", []).append({
        "previous_status": previous_status,
        "previous_finished_at": state.get("finished_at"),
        "resumed_at": now(),
    })
    state["status"] = "running"
    state["resumed_at"] = now()
    state.pop("finished_at", None)
    return True


def _preflight_resume_contract(report: dict[str, Any]) -> dict[str, Any]:
    """Return the immutable portion of a preflight report for resume checks.

    Authentication is deliberately runtime state.  A campaign may be resumed
    after a ChatGPT account switch (or after Codex refreshes its OAuth cache),
    so account-specific paths, providers and auth-source fields must not make
    an otherwise identical manifest unrecoverable.  The selected backend and
    all source/service/task contracts remain part of this projection and still
    have to match exactly.  The controller's own digest and its preparer's
    digest are excluded: a controller-only reliability repair must be able to
    resume an interrupted campaign, while the policy runner, evaluator, task,
    model, and service digests remain frozen.
    """
    contract = copy.deepcopy(report)
    contract.pop("resume_source_change", None)
    backend = contract.get("agent_backend")
    if isinstance(backend, dict):
        model_probe = backend.get("model_probe")
        if isinstance(model_probe, dict):
            model_probe.pop("auth_source", None)
            # Probe token accounting is provider/runtime telemetry and can
            # vary between identical availability checks.  Model identity,
            # endpoint, status, and the frozen manifest remain contractual.
            model_probe.pop("usage", None)
        semantic_cli = backend.get("semantic_agent_cli")
        if isinstance(semantic_cli, dict):
            # This nested configuration is composed of CODEX_HOME/auth-cache
            # details and therefore changes when the authenticated account or
            # provider cache changes.  The stable backend marker above is kept.
            semantic_cli.pop("configuration", None)
    source_hashes = contract.get("source_sha256")
    if isinstance(source_hashes, dict):
        source_hashes.pop("campaign_controller", None)
        source_hashes.pop("campaign_preparer", None)
    return contract


def _preflight_without_source_hashes(report: dict[str, Any]) -> dict[str, Any]:
    """Project a preflight report for explicitly audited repair resumes."""
    contract = _preflight_resume_contract(report)
    contract.pop("source_sha256", None)
    return contract


def _accept_resume_source_drift() -> bool:
    return os.environ.get("ASPIRE_RESUME_ACCEPT_SOURCE_DRIFT", "").strip().lower() in {
        "1", "true", "yes", "on",
    }

def build_preflight_report(
    args: argparse.Namespace, manifest: CampaignManifest
) -> dict[str, Any]:
    """Check static/runtime prerequisites without starting services or Isaac."""
    issues=[]
    configured_environment = dict(os.environ)
    try:
        use_cli_preflight = _use_codex_cli("preflight", configured_environment)
    except ValueError as exc:
        issues.append(str(exc))
        use_cli_preflight = False
    codex_path = shutil.which("codex") if use_cli_preflight else None
    codex_version = None
    codex_configuration = (
        inspect_codex_configuration(configured_environment)
        if use_cli_preflight
        else {"auth_source": "not_used"}
    )
    if use_cli_preflight and codex_path is None:
        issues.append("codex CLI is unavailable; semantic ASPIRE roles cannot run")
    elif use_cli_preflight:
        try:
            version_result = subprocess.run(
                [codex_path, "--version"], text=True, capture_output=True,
                timeout=10, check=False,
            )
            codex_version = (version_result.stdout or version_result.stderr).strip()
            if version_result.returncode != 0:
                raise RuntimeError(f"codex --version exited with {version_result.returncode}")
        except Exception as exc:
            issues.append(f"codex CLI preflight failed: {exc}")
        if codex_configuration.get("config_error"):
            issues.append(
                "Codex CLI configuration is invalid: "
                + str(codex_configuration["config_error"])
            )
        if codex_configuration.get("auth_source") in {"missing", "oauth_env_invalid"}:
            issues.append(
                "Codex CLI authentication is missing or incomplete: set the project .env "
                "CODEX_OAUTH_ACCESS_TOKEN, CODEX_OAUTH_REFRESH_TOKEN, and "
                "CODEX_OAUTH_ACCOUNT_ID, or set CODEX_ACCESS_TOKEN/provide CODEX_HOME/auth.json"
            )
    service_config=Path(args.service_config).expanduser().resolve()
    service_contracts=[]
    configured_service_ids=set()
    try:
        service_specs=load_service_specs(service_config)
        configured_service_ids={spec.service_id for spec in service_specs}
        for spec in service_specs:
            probe={"status":"deferred"}
            if spec.mode == "external":
                probe={
                    "status":"passed",
                    "timeout_seconds":min(2.0,spec.request_timeout_s),
                }
                try:
                    probe_service_health(spec,timeout_s=2.0)
                except Exception as exc:
                    probe["status"]="failed"
                    probe["error"]=f"{type(exc).__name__}: {exc}"
                    issues.append(
                        f"external service {spec.service_id!r} failed health check "
                        f"at {service_health_url(spec)}: {exc}"
                    )
            service_contracts.append({
                "service_id":spec.service_id,
                "mode":spec.mode,
                "base_url":spec.base_url,
                "health_url":service_health_url(spec),
                "protocol_version":spec.protocol_version,
                "model_revision":spec.model_revision,
                "probe":probe,
            })
    except Exception as exc:
        issues.append(f"invalid service config: {exc}")
    selected_model=getattr(args,"model",None) or manifest.protocol["model"]
    reasoning_effort=manifest.protocol.get("reasoning_effort","medium")
    if configured_environment.get("ASPIRE_AGENT_PROVIDER") == "deepseek_harness":
        model_probe = probe_deepseek_harness(model=selected_model, environment=configured_environment)
        if model_probe.get("status") != "passed":
            issues.append(f"DeepSeek Harness preflight failed: {model_probe.get('error')}")
    elif not use_cli_preflight:
        model_probe=probe_openai_responses(
            model=selected_model,
            reasoning_effort=reasoning_effort,
            timeout_seconds=min(120,manifest.execution["timeout_seconds"]),
        )
        if model_probe.get("status")!="passed":
            issues.append(
                f"OpenAI Responses model {selected_model!r} failed availability probe: "
                f"{model_probe.get('error','unknown error')}"
            )
    else:
        model_probe=probe_codex_authentication(
            environment=configured_environment,
            timeout_seconds=min(30,manifest.execution["timeout_seconds"]),
        )
        if model_probe.get("status")!="passed":
            issues.append(
                f"Codex CLI authentication failed for model {selected_model!r}: "
                f"{model_probe.get('error','unknown error')}"
            )
    gpu_inventory=[]
    try:
        output=subprocess.check_output(
            ["nvidia-smi","--query-gpu=index,name,memory.total","--format=csv,noheader,nounits"],
            text=True,stderr=subprocess.STDOUT,timeout=10,
        )
        for line in output.splitlines():
            index,name,memory=(part.strip() for part in line.split(",",2))
            gpu_inventory.append({"index":int(index),"name":name,"memory_mib":int(memory)})
        available={item["index"] for item in gpu_inventory}
        missing=set(manifest.execution["gpu_ids"])-available
        if missing: issues.append(f"requested GPUs are unavailable: {sorted(missing)}")
    except Exception as exc:
        issues.append(f"GPU preflight failed: {exc}")
    isaac_spec=importlib.util.find_spec("isaacsim")
    if isaac_spec is None:
        issues.append("Isaac Sim Python package is unavailable")
    registry=create_default_registry()
    task_contracts=[]
    required_service_ids=set()
    for task in manifest.tasks:
        try:
            instruction=read_literal_task_instruction(
                task.task_file,str(manifest.protocol.get("instruction_type","default"))
            )
            selected=read_literal_agent_tools(task.task_file)
            for tool_id in selected:
                required_service_ids.update(
                    registry.definition(tool_id).spec.required_services
                )
            task_contracts.append({
                "task_id":task.task_id,
                "task_file_sha256":digest(task.task_file),
                "scene_usd_sha256":digest(task.scene_usd) if task.scene_usd else None,
                "seed_file_sha256":digest(task.seed_file) if task.seed_file else None,
                "instruction_sha256":hashlib.sha256(instruction.encode("utf-8")).hexdigest(),
                "selected_tool_ids":list(selected),
                "tool_schema_sha256":registry.schema_hash(selected),
            })
        except Exception as exc:
            issues.append(f"task {task.task_id} public contract failed: {exc}")
    missing_service_ids=required_service_ids-configured_service_ids
    if missing_service_ids:
        issues.append(
            "service config is missing ToolSpec-required services: "
            f"{sorted(missing_service_ids)}"
        )
    source_paths=protocol_source_paths()
    for name,path in source_paths.items():
        if not path.is_file(): issues.append(f"missing required source {name}: {path}")
    harness_preflight = configured_environment.get("ASPIRE_AGENT_PROVIDER") == "deepseek_harness"
    selected_provider = "deepseek_harness" if harness_preflight else "codex_cli" if use_cli_preflight else "openai_responses"
    return {
        "schema_version":1,
        "status":"passed" if not issues else "failed",
        "issues":issues,
        "python":sys.version,
        "agent_backend":{
            # With a Codex access token the policy Actor also uses app-server
            # dynamic tools; an API key keeps the legacy direct Responses path
            # for compatibility.
            "provider":selected_provider,
            "provider_selection": _agent_provider(configured_environment),
            "task_actor_provider":"codex_cli_dynamic_tools" if use_cli_preflight else selected_provider,
            "task_actor_dynamic_tools": [str(tool["name"]) for tool in WORKSPACE_TOOLS],
            "task_actor_shell_tool": False,
            "semantic_agent_provider": selected_provider,
            "semantic_agent_roles":sorted(SEMANTIC_AGENT_ROLES),
            "semantic_agent_dynamic_tools": [str(tool["name"]) for tool in WORKSPACE_TOOLS],
            "semantic_agent_cli":{
                "path":codex_path,
                "version":codex_version,
                "configuration":codex_configuration,
                "filesystem_sandbox":"landlock",
                "codex_inner_sandbox":"danger-full-access",
                "codex_inner_sandbox_reason":(
                    "benchmark host disables unprivileged user namespaces; "
                    "outer Landlock remains enforced"
                ),
                "private_runtime_home":True,
                # All Codex roles use only the Controller-owned dynamic
                # workspace API. This avoids the CLI's user-home helper paths
                # and keeps the model-visible surface identical across roles.
                "dynamic_tools":[str(tool["name"]) for tool in WORKSPACE_TOOLS]
                if use_cli_preflight else [],
                "shell_tool":False if use_cli_preflight else None,
                "shell_tool_boundary":"controller_dynamic_tools_only" if use_cli_preflight else None,
                "shell_environment_inherit":"none",
                "network_access":"disabled",
            },
            "base_url":os.environ.get("ASPIRE_OPENAI_BASE_URL") or os.environ.get("OPENAI_BASE_URL"),
            "model_probe":model_probe,
            "agent_budgets": agent_budgets(manifest),
            "agent_timeouts": agent_timeouts(manifest),
            **({"harness": {
                "extra_context_tool": "read_tool_output",
                "builtin_shell": False, "builtin_network_tools": False,
                "subagents": False, "workspace_authority": "controller_owned_tools",
                "os_sandbox_claimed": False,
                "session_store": "isolated_by_workspace_and_actor",
            }} if harness_preflight else {}),
        },
        "agent_filesystem_boundary":{
            "cwd_only":True,
            "writes_below":"outputs/",
            "shell":False,
            "network_tool":False,
            "tools":[str(tool["name"]) for tool in WORKSPACE_TOOLS],
        },
        "gpus":gpu_inventory,
        "requested_gpu_ids":manifest.execution["gpu_ids"],
        "isaacsim_origin":str(isaac_spec.origin) if isaac_spec and isaac_spec.origin else None,
        "service_config":{"path":str(service_config),"sha256":digest(service_config) if service_config.is_file() else None},
        "service_contracts":service_contracts,
        "required_service_ids":sorted(required_service_ids),
        "task_contracts":task_contracts,
        "source_sha256":{
            name:digest(path) for name,path in source_paths.items() if path.is_file()
        },
    }

def schedule_stage_recovery(entry, stage, *, seconds, authorization):
    """Queue one explicitly authorized extension; preflight does not start its clock."""
    if type(seconds) is not int or not 0 < seconds <= 900 or not authorization.strip():
        raise ValueError("recovery requires 1..900 seconds and an authorization reference")
    record = entry.get("report_stage_deadlines", {}).get(stage)
    if record is None:
        raise RuntimeError("cannot extend a stage that has not started")
    request = {"seconds": seconds, "authorization": authorization}
    previous = record.get("recovery_extension")
    if previous:
        if any(previous.get(k) != v for k, v in request.items()):
            raise RuntimeError("stage already has an authorized recovery extension")
        return  # Repeating the same request cannot buy more time.
    if time.time() < min(record["deadline_epoch"], record.get("correction_deadline_epoch", float("inf"))):
        raise RuntimeError("cannot extend an unexhausted stage")
    record["recovery_extension"] = {**request, "status": "pending", "requested_at": now()}


def _generation_recovery_available(entry):
    for stage, record in entry.get("report_stage_deadlines", {}).items():
        if not stage.startswith("evosearch-generation:"):
            continue
        if record.get("recovery_extension", {}).get("status") == "pending":
            return True
        if time.time() < min(record["deadline_epoch"],
                             record.get("correction_deadline_epoch", float("inf"))):
            return True
    return False


def _load_stage_recovery_requests(entry, task_id, env):
    """Optional operator file, inherited by parallel child controllers."""
    source = env.get("ASPIRE_STAGE_RECOVERY_REQUEST_FILE")
    if not source:
        return
    payload = json.loads(Path(source).read_text(encoding="utf-8"))
    if payload.get("schema_version") != 1 or not isinstance(payload.get("requests"), list):
        raise ValueError("invalid stage recovery request file")
    for request in payload["requests"]:
        if request["task_id"] == task_id:
            schedule_stage_recovery(entry, request["stage"], seconds=request["seconds"],
                                    authorization=request["authorization"])


def _check_harness_session_binding(entry, env, role, log, workspace, model):
    if _agent_provider(env) != "deepseek_harness":
        return
    family = _agent_session_role(role)
    binding_path = log.parent / "agent-session-history" / family / "harness/binding.json"
    if not binding_path.is_file():
        return  # First turn; adapter owns creating the binding under its lock.
    binding = json.loads(binding_path.read_text(encoding="utf-8"))
    sessions = entry.get("agent_sessions", {})
    session = sessions.get(family) or sessions.get(role) or {}
    expected = {"workspace": str(workspace.resolve()), "session_id": session.get("session_id"),
                "model": model, "endpoint": env.get("HARNESS_BASE_URL") or
                env.get("ASPIRE_OPENAI_BASE_URL") or env.get("OPENAI_BASE_URL")}
    if env.get("DSH_MODEL_POOL_NAME"):
        expected.update(pool=env["DSH_MODEL_POOL_NAME"], pool_coordinator=env.get("DSH_MODEL_POOL_URL"))
    if any(binding.get(key) != value for key, value in expected.items()) or (
            not env.get("DSH_MODEL_POOL_NAME") and "pool" in binding):
        raise RuntimeError("Harness session identity/route mismatch before stage budget activation")


def _activate_stage_recovery(record):
    extension = record.get("recovery_extension", {})
    if extension.get("status") != "pending":
        return
    started = time.time()
    extension.update(status="active", started_at_epoch=started,
                     previous_deadline_epoch=record["deadline_epoch"],
                     previous_invocations=record.get("invocations", 0),
                     previous_correction_deadline_epoch=record.get("correction_deadline_epoch"))
    record.update(deadline_epoch=started + extension["seconds"], status="running", invocations=0)
    record.pop("correction_deadline_epoch", None)


def _handle_generation_no_progress(entry, env):
    """Only CLI conversations can be rotated without replacing durable history."""
    sessions = entry.setdefault("agent_sessions", {})
    role = _agent_session_role("evosearch-generation")
    session = sessions.get(role) or sessions.get("evosearch-generation") or {}
    sessions[role] = sessions["evosearch-generation"] = session
    if not _use_codex_cli("evosearch-generation", env) or _agent_provider(env) == "deepseek_harness":
        return "retained_persistent_session"
    session.pop("cli_session_id", None)
    session.update(session_id=str(uuid.uuid4()), started_once=False,
                   status="recoverable_interruption")
    return "rotated_cli_session"


def _report_stage_deadline(entry, env, stage, manifest=None):
    """Persist one wall-clock deadline across report continuations and resume."""
    limits = json.loads(env.get("ASPIRE_REPORT_STAGE_LIMITS", "{}"))
    limit = limits.get(stage, limits.get(stage.split(":", 1)[0]))
    # Frozen manifest budgets govern actual stage deadlines, not merely the
    # transport timeout (which is replaced below by the remaining stage time).
    configured = (getattr(manifest, "protocol", {}) or {}).get("agent_timeouts", {})
    family = stage.split(":", 1)[0]
    specific = ("evosearch-analysis:post-replay"
                if stage.startswith("evosearch-analysis:iter-") and stage.endswith(":post-replay")
                else stage)
    budget = configured.get(specific, configured.get(family))
    if budget is not None:
        if type(budget) is not int or budget <= 0:
            raise ValueError("manifest stage timeout must be a positive integer")
        limit = min(limit, budget) if type(limit) is int and limit > 0 else budget
    # Formal report budgets cannot be enlarged by stale launch environments.
    if stage in {"findings-analysis", "blocked-report"} or stage.startswith("evosearch-analysis"):
        limit = min(limit, 480) if type(limit) is int and limit > 0 else 480
    elif stage.split(":", 1)[0] == "evosearch-findings":
        limit = min(limit, 600) if type(limit) is int and limit > 0 else 600
    elif stage.split(":", 1)[0] in {"promotion-review", "skill-curator"}:
        limit = min(limit, 900) if type(limit) is int and limit > 0 else 900
    elif stage.startswith("fix-development"):
        cap = 300 if ":smoke-" in stage else 480
        limit = min(limit, cap) if type(limit) is int and limit > 0 else cap
    elif stage.startswith("evosearch-generation"):
        limit = min(limit, 600) if type(limit) is int and limit > 0 else 600
    if limit is None:
        return None
    if not isinstance(limit, int) or isinstance(limit, bool) or limit <= 0:
        raise ValueError("report stage limit must be a positive number of seconds")
    record = entry.setdefault("report_stage_deadlines", {}).setdefault(stage, {
        "started_at_epoch": time.time(), "limit_seconds": limit,
        "deadline_epoch": time.time() + limit,
    })
    if record["limit_seconds"] != limit:
        raise RuntimeError("report stage budget changed during resume")
    return record


def _agent_invocation_deadline(record):
    """All corrective calls share five minutes, within the parent stage budget."""
    if record.get("invocations", 0):
        record.setdefault("correction_deadline_epoch", min(
            record["deadline_epoch"], time.time() + 300))
    record["invocations"] = record.get("invocations", 0) + 1
    return min(record["deadline_epoch"], record.get("correction_deadline_epoch", record["deadline_epoch"]))


def _agent_turn(
    *,
    prompt: str,
    role: str,
    log: Path,
    workspace: Path,
    model: str,
    manifest: CampaignManifest,
    env: dict[str, str],
    entry: dict[str, Any],
    state: dict[str, Any],
    state_path: Path,
    _recovery_request: str | None = None,
    report_stage: str | None = None,
) -> None:
    stage = report_stage or role
    _check_harness_session_binding(entry, env, role, log, workspace, model)
    report_deadline = _report_stage_deadline(entry, env, stage, manifest)
    effective_timeout = agent_timeout(manifest, role)
    if report_deadline is not None:
        _activate_stage_recovery(report_deadline)
        invocation_deadline = _agent_invocation_deadline(report_deadline)
        remaining = invocation_deadline - time.time()
        write_json(state_path, state)
        if remaining <= 0:
            report_deadline["status"] = "deadline_reached"
            write_json(state_path, state)
            # Existing artifacts must still pass every downstream content/hash
            # gate. Exhaustion never manufactures a completed report.
            return
        effective_timeout = max(1, int(remaining))
        env = {**env, "ASPIRE_REPORT_DEADLINE_EPOCH": str(invocation_deadline),
               "HARNESS_STAGE_LIMIT_SECONDS": str(report_deadline["limit_seconds"])}
        prompt = (f"This stage invocation has {int(remaining)} seconds remaining, including its corrections. "
                  "Write a concise evidence-backed draft to the required output files immediately, "
                  "then improve it with local edits. Do not run simulations. "
                  + ("Save complete executable code and required manifests early; edit only the "
                     "requested policy/candidate files. " if role in {"fix-development", "evosearch-generation"}
                     and stage != "blocked-report" else "Do not change policy code. ") +
                  "During the final 10% of the stage budget stop new investigation and finish the files using "
                  "already-read evidence. State unresolved causes as unknown; never invent evidence.\n\n" + prompt)
    original_request = prompt if _recovery_request is None else _recovery_request
    evidence_catalogs = sorted(
        path.relative_to(workspace).as_posix()
        for path in (workspace / "evidence").rglob("agent-evidence-catalog.json")
        if path.is_file()
    ) if (workspace / "evidence").is_dir() else []
    if evidence_catalogs and _recovery_request is None:
        prompt = (
            "Agent-evidence protocol: the following catalog(s) index "
            "mode-invariant development evidence: "
            + ", ".join(evidence_catalogs)
            + ". Start with each relevant trial-summary.json and trace.json, then inspect "
            "the bounded keyframes named there. Read raw operation manifests, synchronized "
            "three-camera observations, or NPY/NPZ arrays only when the compact evidence "
            "leaves a concrete diagnostic question unresolved. Cite the workspace-relative "
            "compact or raw evidence paths supporting conclusions and never infer a missing "
            "observation.\n\n"
            + prompt
        )
    # Prefer Codex app-server whenever token authentication is configured. This
    # keeps the policy Actor's exact workspace-tool contract while avoiding a
    # Platform API key requirement; API-key environments retain the Responses
    # implementation for compatibility.
    use_codex_cli = _use_codex_cli(role, env)
    use_harness = _agent_provider(env) == "deepseek_harness"
    sessions = entry.setdefault("agent_sessions", {})
    session_role = _agent_session_role(role)
    session = sessions.get(session_role) or sessions.get(role)
    if session is None:
        session = {"session_id": str(uuid.uuid4()), "turns": 0}
    session["actor_role"] = session_role
    sessions[session_role] = session
    # Preserve legacy role keys in state/report consumers while every member
    # of the family points at the same persistent conversation record.
    sessions[role] = session
    turn_number=session["turns"]+1
    invocation_dir=log.parent/"agent-invocations"/role/f"turn_{turn_number:03d}"
    invocation_dir.mkdir(parents=True,exist_ok=True)
    prompt_path=invocation_dir/"prompt.txt"
    prompt_path.write_text(prompt+"\n",encoding="utf-8")
    resumed=bool(session.get("started_once"))
    session.update({"status": "running", "last_started_at": now(),"started_once":True})
    invocation={
        "schema_version":3,"role":role,"turn":turn_number,
        "session_id":session["session_id"],"resume":resumed,
        "provider":"deepseek_harness" if use_harness else "codex_cli" if use_codex_cli else "openai_responses",
        "model":model,"reasoning_effort":manifest.protocol["reasoning_effort"],
        "max_output_tokens":agent_budget(manifest, role),
        "timeout_seconds":effective_timeout, "report_stage": stage if report_deadline else None,
        "prompt":str(prompt_path),"prompt_sha256":digest(prompt_path),
        "workspace":str(workspace),"started_at":now(),"status":"running",
    }
    write_json(invocation_dir/"invocation.json",invocation)
    write_json(state_path, state)
    response_path=invocation_dir/"response.json"
    session_history_root = log.parent / "agent-session-history" / session_role
    if use_codex_cli:
        rc,payload = run_codex_cli_agent(
            prompt=prompt,
            model=model,
            reasoning_effort=manifest.protocol["reasoning_effort"],
            workspace=workspace,
            timeout_seconds=effective_timeout,
            max_output_tokens=agent_budget(manifest, role),
            session_id=session.get("cli_session_id"),
            response_path=response_path,
            log_path=log,
            environment=env,
            # Keep every Codex role on the Controller-owned workspace API. In
            # particular, semantic roles must not use Codex's built-in shell:
            # its helper process consults the user's home and defeats the
            # task-workspace boundary under Landlock.
            dynamic_tools=_dynamic_workspace_tools(),
            tool_handler=lambda name, raw_arguments: execute_workspace_tool(
                workspace, name, raw_arguments
            ),
        )
    else:
        workspace_agent = run_deepseek_harness_agent if use_harness else run_openai_workspace_agent
        rc,payload = workspace_agent(
            prompt=prompt,
            model=model,
            reasoning_effort=manifest.protocol["reasoning_effort"],
            workspace=workspace,
            role_root=session_history_root,
            turn=turn_number,
            session_id=session["session_id"],
            timeout_seconds=effective_timeout,
            max_output_tokens=agent_budget(manifest, role),
            response_path=response_path,
            log_path=log,
            environment=env,
        )
        if response_path.is_file():
            history_response = (
                session_history_root / f"turn_{turn_number:03d}" / "response.json"
            )
            history_response.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(response_path, history_response)
    if use_harness and report_deadline is not None and payload:
        excluded = max(0., float(payload.get('admission_excluded_seconds', 0.)))
        report_deadline['deadline_epoch'] += excluded
        report_deadline['admission_excluded_seconds'] = report_deadline.get('admission_excluded_seconds', 0.) + excluded
        if 'correction_deadline_epoch' in report_deadline:
            report_deadline['correction_deadline_epoch'] += excluded
        invocation_deadline += excluded
        invocation['admission_excluded_seconds'] = excluded
        invocation['active_seconds'] = payload.get('active_seconds')
        write_json(state_path, state)
    try:
        output_snapshot = _snapshot_agent_outputs(workspace, invocation_dir)
    except Exception as exc:
        # Metrics preservation must never turn an otherwise valid Agent turn
        # into an experiment failure. Keep the capture error in provenance.
        output_snapshot = {
            "status": "capture_failed",
            "error": f"{type(exc).__name__}: {exc}",
        }
    if payload and payload.get("session_id"):
        invocation["session_id"] = str(payload["session_id"])
        if use_codex_cli:
            session["cli_session_id"] = str(payload["session_id"])
    metadata=_agent_result_metadata(payload,agent_budget(manifest, role))
    agent_error=bool(payload and payload.get("is_error"))
    budget_exceeded=metadata["budget_status"]=="exceeded"
    usage_unavailable=metadata["usage_status"] not in {"measured", "bounded"}
    failed=rc!=0 or payload is None or agent_error or budget_exceeded or usage_unavailable
    status=(
        "budget_exceeded" if budget_exceeded
        else "failed" if failed
        else "complete"
    )
    session["turns"] += 1
    session.update({"status":status,"last_finished_at":now()})
    if not failed:
        session.pop("recovery_attempts", None)
    invocation.update({
        "status":status,"returncode":rc,"finished_at":now(),
        "workspace_output_snapshot": output_snapshot,
        **metadata,
    })
    if response_path.is_file():
        invocation["response"]=_artifact_record(response_path)
    write_json(invocation_dir/"invocation.json",invocation)
    write_json(state_path, state)
    if failed and report_deadline is not None and time.time() >= invocation_deadline - 1:
        invocation["status"] = "report_deadline_reached"
        report_deadline["status"] = "deadline_reached"
        invocation["report_artifacts_require_validation"] = True
        write_json(invocation_dir/"invocation.json", invocation)
        write_json(state_path, state)
        return
    if failed:
        reasons=[]
        if rc: reasons.append(f"exit {rc}")
        if payload is None: reasons.append("missing or invalid JSON result")
        elif usage_unavailable: reasons.append("Agent JSON result has no output token usage")
        if agent_error: reasons.append(f"GPT error: {payload.get('result')}")
        if budget_exceeded:
            used=((payload.get("usage") or {}).get("output_tokens"))
            reasons.append(
                f"used {used} output tokens, exceeding invocation budget "
                f"{agent_budget(manifest, role)}"
            )
        terminal_reason = str((payload or {}).get("terminal_reason") or "")
        provider_failure_text = " ".join(
            str((payload or {}).get(key) or "") for key in ("result", "stderr")
        ).lower()
        provider_transport_interruption = _is_provider_transport_interruption(
            terminal_reason, provider_failure_text
        )
        recoverable = budget_exceeded or provider_transport_interruption or terminal_reason in {
            "timeout", "budget_exceeded", "incomplete_response",
            "tool_round_limit", "api_error",
        }
        recovery_attempts = int(session.get("recovery_attempts", 0))
        # EvoSearch generation owns a population-level continuation loop below;
        # every other role gets a bounded same-session continuation here.  A
        # transient provider-side truncation is not an experiment result: the
        # first call plus two continuations must fail before the task blocks.
        # Keep each invocation intact so raw latency/token accounting remains
        # available after recovery.
        recovery_limit = (
            _PROVIDER_TRANSPORT_CONTINUATION_LIMIT
            if provider_transport_interruption
            else _DEFAULT_AGENT_CONTINUATION_LIMIT
        )
        if (
            recoverable
            and role != "evosearch-generation"
            and recovery_attempts < recovery_limit
        ):
            session["recovery_attempts"] = recovery_attempts + 1
            invocation["superseded_by"] = "continuation_pending"
            invocation["recovery"] = "controller will continue the same Agent session"
            entry.setdefault("agent_recoveries", []).append({
                "type": "recoverable_agent_interruption",
                "role": role,
                "detail": "; ".join(reasons),
                "attempt": recovery_attempts + 1,
                "recorded_at": now(),
            })
            write_json(invocation_dir / "invocation.json", invocation)
            write_json(state_path, state)
            if provider_transport_interruption:
                time.sleep(_PROVIDER_TRANSPORT_RETRY_DELAY_SECONDS)
            continuation_prompt = (
                f" Continue the same task now. The previous turn ended with {terminal_reason or 'a recoverable provider interruption'}; "
                "inspect existing outputs and complete the requested artifact. Preserve valid files and do not restart completed work."
            )
            _agent_turn(
                # The prior request and tool history remain in this task's
                # single Fix Loop session. Send only a short continuation
                # instruction; the full task prompt is not duplicated.
                prompt=continuation_prompt,
                role=role,
                log=log,
                workspace=workspace,
                model=model,
                manifest=manifest,
                env=env,
                entry=entry,
                state=state,
                state_path=state_path,
                _recovery_request=original_request,
                report_stage=report_stage,
            )
            continuation_turn = int(
                (entry.get("agent_sessions") or {}).get(
                    _agent_session_role(role), {}
                ).get("turns", turn_number)
            )
            invocation["superseded_by"] = str(
                log.parent / "agent-invocations" / role / f"turn_{continuation_turn:03d}" / "invocation.json"
            )
            write_json(invocation_dir / "invocation.json", invocation)
            return
        raise RuntimeError(f"{role} agent "+"; ".join(reasons))


def _snapshot_agent_outputs(workspace: Path, invocation_dir: Path) -> dict[str, Any]:
    """Preserve the exact workspace outputs visible after one Agent turn.

    Later continuation or validation-repair turns may overwrite the live
    workspace.  A per-invocation copy keeps those intermediate artifacts as
    raw evidence without assigning any comparison or aggregation semantics.
    """
    source_root = workspace / "outputs"
    snapshot_root = invocation_dir / "workspace-outputs"
    records: list[dict[str, Any]] = []
    if source_root.is_dir():
        for source in sorted(source_root.rglob("*")):
            if source.is_symlink():
                raise RuntimeError(
                    f"refusing to snapshot symlinked Agent output: {source}"
                )
            if not source.is_file():
                continue
            relative = source.relative_to(source_root)
            destination = snapshot_root / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
            records.append(
                {
                    "path": relative.as_posix(),
                    "bytes": destination.stat().st_size,
                    "sha256": digest(destination),
                }
            )
    manifest_path = invocation_dir / "workspace-output-manifest.json"
    write_json(
        manifest_path,
        {
            "schema_version": 1,
            "captured_at": now(),
            "workspace": str(workspace),
            "files": records,
        },
    )
    return {
        "manifest": str(manifest_path),
        "manifest_sha256": digest(manifest_path),
        "file_count": len(records),
        "total_bytes": sum(record["bytes"] for record in records),
    }

def _require_python(path: Path) -> None:
    if not path.is_file() or path.stat().st_size == 0:
        raise RuntimeError(f"agent did not produce {path.name}")
    compile(path.read_text(encoding="utf-8"), path.name, "exec")


class _PolicyCallCollector(ast.NodeVisitor):
    """Collect direct function calls without entering nested definitions."""

    def __init__(self) -> None:
        self.names: set[str] = set()
        self.references: set[str] = set()

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Load):
            self.references.add(node.id)

    def visit_Call(self, node: ast.Call) -> None:
        if isinstance(node.func, ast.Name):
            self.names.add(node.func.id)
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        return

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        return

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        return

    def visit_Lambda(self, node: ast.Lambda) -> None:
        return


def _task_tool_names(task: CampaignTask) -> frozenset[str]:
    registry = create_default_registry()
    return frozenset(
        registry.definition(tool_id).spec.public_name
        for tool_id in read_literal_agent_tools(task.task_file)
    )


def _require_executable_policy(
    path: Path, allowed_tool_names: frozenset[str] | set[str]
) -> None:
    """Require a policy whose module entry point reaches a selected Tool API."""
    _require_python(path)
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=path.name)
    forbidden_tools_object = any(
        (isinstance(node, ast.Name) and node.id == "tools")
        or (isinstance(node, ast.arg) and node.arg == "tools")
        for node in ast.walk(tree)
    )
    if forbidden_tools_object:
        raise RuntimeError(
            f"{path.name} depends on a nonexistent tools object; Tool API functions "
            "are injected as direct globals"
        )

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in {"exit", "quit"}:
                raise RuntimeError(
                    f"{path.name} calls {node.func.id}(), which raises SystemExit and "
                    "is recorded by ASPIRE as a sandbox failure"
                )
            if (
                isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and (node.func.value.id, node.func.attr)
                in {("sys", "exit"), ("os", "_exit")}
            ):
                raise RuntimeError(
                    f"{path.name} terminates the executor with "
                    f"{node.func.value.id}.{node.func.attr}(), which ASPIRE does not "
                    "treat as normal policy completion"
                )
        if isinstance(node, ast.Raise):
            exception = node.exc
            if isinstance(exception, ast.Name) and exception.id == "SystemExit":
                raise RuntimeError(
                    f"{path.name} raises SystemExit, which ASPIRE records as a "
                    "sandbox failure"
                )
            if (
                isinstance(exception, ast.Call)
                and isinstance(exception.func, ast.Name)
                and exception.func.id == "SystemExit"
            ):
                raise RuntimeError(
                    f"{path.name} raises SystemExit, which ASPIRE records as a "
                    "sandbox failure"
                )

    functions = {
        node.name: node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    module_collector = _PolicyCallCollector()
    for statement in tree.body:
        if not isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            module_collector.visit(statement)

    reachable_calls = set(module_collector.names)
    reachable_references = set(module_collector.references)
    pending = list(module_collector.names & functions.keys())
    visited_functions: set[str] = set()
    while pending:
        function_name = pending.pop()
        if function_name in visited_functions:
            continue
        visited_functions.add(function_name)
        collector = _PolicyCallCollector()
        for statement in functions[function_name].body:
            collector.visit(statement)
        new_calls = collector.names - reachable_calls
        reachable_calls.update(collector.names)
        reachable_references.update(collector.references)
        pending.extend(new_calls & functions.keys())

    # Policies commonly use a small exception wrapper such as
    # ``_safe("observe", get_env_observation)``.  The selected Tool API is still
    # injected as a direct global and invoked from the reachable module path, but
    # the final call expression inside the wrapper is ``fn(...)``.  Treat a Tool
    # API global loaded anywhere on that reachable path as executable evidence;
    # definitions that are never reached remain excluded.
    called_tools = (reachable_calls | reachable_references) & set(allowed_tool_names)
    if not called_tools:
        raise RuntimeError(
            f"{path.name} has no module execution path that invokes a selected Tool "
            "API; function definitions alone and '__main__: pass' do not execute "
            "the policy under ASPIRE exec()"
        )

def _copy_agent_file(source: Path, destination: Path, *, python: bool = False) -> None:
    if python:
        _require_python(source)
    elif not source.is_file() or source.stat().st_size == 0:
        raise RuntimeError(f"agent did not produce {source.name}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)

def _read_attempt_outcome(attempt_dir: Path, instance_id: int) -> dict[str, Any]:
    results = sorted(attempt_dir.rglob("benchmark_results.json"))
    if len(results) != 1:
        raise RuntimeError(
            f"expected one benchmark_results.json in {attempt_dir}, found {len(results)}"
        )
    payload = json.loads(results[0].read_text(encoding="utf-8"))
    if payload.get("run_status") != "complete":
        error = payload.get("error") or {}
        raise RuntimeError(
            "native replay did not complete: "
            f"{error.get('type', 'unknown')}: {error.get('message', 'no error detail')}"
        )
    trials = []
    for task_payload in (payload.get("tasks") or {}).values():
        trials.extend(task_payload.get("trials") or [])
    matches = [trial for trial in trials if trial.get("instance_id") == instance_id]
    if len(matches) != 1:
        raise RuntimeError(
            f"expected one result for development instance {instance_id}, found {len(matches)}"
        )
    trial = matches[0]
    if trial.get("missing_result"):
        raise RuntimeError(
            f"native replay is missing result for development instance {instance_id}"
        )
    return {
        "instance_id": instance_id,
        "task_completed": bool(trial.get("task_completed")),
        "execution_success": bool(trial.get("execution_success")),
        "reward": float(trial.get("reward", 0.0)),
        "missing_result": bool(trial.get("missing_result", False)),
        "benchmark_results": str(results[0]),
    }


def _read_policy_terminal_outcome(
    attempt_dir: Path, instance_id: int
) -> dict[str, Any] | None:
    """Return a terminal failed trial produced by the per-code/seed watchdog.

    A policy timeout is an experimental outcome, not an infrastructure failure.
    The raw terminal record remains authoritative even when the evaluator was
    killed before it could write a benchmark aggregate.
    """
    for terminal_path in sorted(attempt_dir.rglob("terminal_status.json")):
        try:
            payload = json.loads(terminal_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        status = payload.get("status")
        if status not in POLICY_TERMINAL_STATUSES:
            continue
        return {
            "instance_id": instance_id,
            "task_completed": False,
            "execution_success": False,
            "reward": 0.0,
            "missing_result": False,
            "terminal_status": status,
            "terminal_artifact": str(terminal_path),
            "error": str(payload.get("error") or ""),
        }
    return None


def _materialize_queued_policy_timeout(
    attempt_dir: Path, instance_id: int
) -> dict[str, Any] | None:
    """Translate a queue watchdog timeout into the common policy outcome."""
    worker_result = attempt_dir / "run" / "worker_result.json"
    if not worker_result.is_file():
        return None
    try:
        payload = json.loads(worker_result.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if payload.get("status") != "timed_out":
        return None
    error = str(payload.get("error") or "simulation policy timed out")
    _write_native_terminal_status(
        attempt_dir, status="policy_timeout", error=error
    )
    return _read_policy_terminal_outcome(attempt_dir, instance_id)

def _completed_replay(
    seed_dir: Path, *, purpose: str, policy_sha256: str
) -> tuple[Path, dict[str, Any]] | None:
    for manifest_path in sorted(seed_dir.glob("attempts/attempt_*/attempt-manifest.json")):
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if (
            payload.get("status") == "complete"
            and payload.get("purpose") == purpose
            and payload.get("policy_sha256") == policy_sha256
            and _has_terminal_artifact(manifest_path.parent)
        ):
            outcome = payload.get("outcome")
            if isinstance(outcome, dict):
                return manifest_path.parent, outcome
    return None


def _development_attempt_lifecycle_error(
    attempt_dir: Path, record: dict[str, Any]
) -> str | None:
    """Recover a replay interrupted by controller shutdown without charging it."""
    candidates = [record.get("error")]
    terminal = attempt_dir / "terminal_status.json"
    if terminal.is_file():
        try:
            payload = json.loads(terminal.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            payload = {}
        if payload.get("status") == "infrastructure_failed":
            candidates.append(payload.get("error"))
    worker_result = attempt_dir / "run" / "worker_result.json"
    if worker_result.is_file():
        try:
            payload = json.loads(worker_result.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            payload = {}
        if payload.get("status") == "interrupted":
            return str(payload.get("error") or "worker shutdown interrupted simulation")
        candidates.append(payload.get("error"))
    for candidate in candidates:
        if _retryable_lifecycle_error(candidate):
            return str(candidate)
    # A pre-fix resident worker could fail on its second episode because the
    # single-skill articulation predicate installed a reset closure that
    # referenced an undefined ``state`` name.  This is narrowly identified by
    # the benchmark stack frame so an identically worded NameError in Agent
    # policy code is never forgiven as infrastructure.
    runner_log = attempt_dir / "runner.log"
    try:
        runner_text = runner_log.read_text(encoding="utf-8", errors="replace")
    except OSError:
        runner_text = ""
    if (
        "NameError: name 'state' is not defined" in runner_text
        and "robolab/tasks/single_skill_tasks/common.py" in runner_text
        and "reset_predicate_state" in runner_text
    ):
        return "fixed benchmark predicate-state reset failure"
    return None

def run_development_replay(
    *,
    args: argparse.Namespace,
    manifest: CampaignManifest,
    task: CampaignTask,
    td: Path,
    env: dict[str, str],
    policy: Path,
    instance_id: int,
    purpose: str,
) -> tuple[Path, dict[str, Any]]:
    """Run or resume one policy/seed/purpose operation with hashed provenance."""
    policy_sha256 = digest(policy)
    seed_dir = td / "development" / f"seed_{instance_id:02d}"
    prior = _completed_replay(seed_dir, purpose=purpose, policy_sha256=policy_sha256)
    if prior is not None:
        prior_attempt, prior_outcome = prior
        if prior_outcome.get("terminal_status") in POLICY_TERMINAL_STATUSES:
            return prior_attempt, prior_outcome
        native_results = sorted(prior_attempt.rglob("benchmark_results.json"))
        native_issues: list[str] = []
        if len(native_results) != 1:
            native_issues.append(
                f"expected one benchmark_results.json, found {len(native_results)}"
            )
        else:
            native_issues, _ = _native_run_gate(
                native_results[0].parent,
                prior_attempt,
                (instance_id,),
                development_protocol(False),
                policy_sha256,
                f"development {purpose} instance {instance_id}",
            )
        if not native_issues:
            return prior_attempt, prior_outcome
        prior_manifest = prior_attempt / "attempt-manifest.json"
        if prior_manifest.is_file():
            record = json.loads(prior_manifest.read_text(encoding="utf-8"))
            record.update(
                {
                    "status": "abandoned",
                    "error": "; ".join(native_issues),
                    "abandoned_at": now(),
                }
            )
            write_json(prior_manifest, record)
    attempts = seed_dir / "attempts"
    attempts.mkdir(parents=True, exist_ok=True)
    matching_attempts = 0
    next_retry = 0
    for manifest_path in sorted(attempts.glob("attempt_*/attempt-manifest.json")):
        try:
            record=json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not (
            record.get("purpose")==purpose
            and record.get("instance_id")==instance_id
            and record.get("policy_sha256")==policy_sha256
            and record.get("protocol")==development_protocol(False)
        ):
            continue
        lifecycle_error = _development_attempt_lifecycle_error(
            manifest_path.parent, record
        )
        if lifecycle_error is not None:
            record.update(
                {
                    "status": "interrupted",
                    "error": lifecycle_error,
                    "finished_at": record.get("finished_at") or now(),
                    "recovery": "resumed without consuming replay retry budget",
                }
            )
            write_json(manifest_path, record)
            continue
        matching_attempts += 1
        retry_index = record.get("retry_index")
        if isinstance(retry_index, int) and retry_index >= 0:
            next_retry = max(next_retry, retry_index + 1)
        else:
            # Pre-schema manifests did not persist retry_index. They still
            # represent a consumed attempt and must not silently reset the
            # infrastructure retry budget on resume.
            next_retry = max(next_retry, matching_attempts)
        if record.get("status") == "abandoned":
            continue
        try:
            try:
                outcome = _read_attempt_outcome(manifest_path.parent, instance_id)
            except Exception:
                outcome = _read_policy_terminal_outcome(
                    manifest_path.parent, instance_id
                ) or _materialize_queued_policy_timeout(
                    manifest_path.parent, instance_id
                )
                if outcome is None:
                    raise
            record.update({"status":"complete","outcome":outcome,"recovered_at":now()})
            write_json(manifest_path,record)
            if outcome.get("terminal_status") in POLICY_TERMINAL_STATUSES:
                return manifest_path.parent, outcome
            native_results = sorted(manifest_path.parent.rglob("benchmark_results.json"))
            native_issues, _ = _native_run_gate(
                native_results[0].parent if len(native_results) == 1 else Path(),
                manifest_path.parent,
                (instance_id,),
                development_protocol(False),
                policy_sha256,
                f"development {purpose} instance {instance_id}",
            )
            if not native_issues:
                return manifest_path.parent,outcome
            record.update({"status":"abandoned","error":"; ".join(native_issues),"abandoned_at":now()})
            write_json(manifest_path,record)
        except Exception as exc:
            record.update({"status":"abandoned","error":str(exc),"abandoned_at":now()})
            write_json(manifest_path,record)
    max_retries = int(manifest.execution["retries"])
    if next_retry > max_retries:
        raise RuntimeError(
            f"development replay retry budget exhausted for instance {instance_id} "
            f"and purpose {purpose!r}; found {matching_attempts} prior attempts"
        )
    last_error: Exception | None = None
    retry = next_retry
    lifecycle_retries = 0
    while retry <= max_retries:
        number = len(list(attempts.glob("attempt_*"))) + 1
        attempt = attempts / f"attempt_{number:03d}"
        # Different candidates may replay the same seed concurrently. Reserve
        # the attempt directory atomically before publishing its manifest.
        while True:
            try:
                attempt.mkdir()
                break
            except FileExistsError:
                number += 1
                attempt = attempts / f"attempt_{number:03d}"
        output = attempt / "run"
        output.mkdir()
        command = [
            sys.executable, str(LIFT2/"run_frozen_program.py"),
            "--task-file", str(task.task_file),
            "--replay-code", str(policy),
            "--instance-ids", str(instance_id),
            "--output-dir", str(output),
            "--service-config", str(Path(args.service_config).resolve()),
            *( [] if task.seed_file is None else ["--seed-file",str(task.seed_file)] ),
            "--protocol", development_protocol(False),
            "--evaluation-mode", "fast",
            "--seed-timeout-seconds", str(min(_seed_timeout_seconds(manifest), int(env.get("ASPIRE_EXPLORATION_EXECUTION_SECONDS", "180"))) if purpose == "stage0-exploration" else _seed_timeout_seconds(manifest)),
            "--no-record-video",
            "--headless",
        ]
        record = {
            "schema_version": 1,
            "status": "running",
            "purpose": purpose,
            "instance_id": instance_id,
            "policy": str(policy),
            "policy_sha256": policy_sha256,
            "protocol": development_protocol(False),
            "retry_index": retry,
            "started_at": now(),
        }
        write_json(attempt/"attempt-manifest.json", record)
        try:
            run_simulation_native(
                command, attempt/"runner.log", env,
                # The inner runner enforces the configured code/seed deadline.  This
                # outer deadline includes Isaac startup/shutdown and exists
                # only as an infrastructure liveness guard.
                timeout_seconds=int(manifest.execution["timeout_seconds"]),
            )
            outcome = _read_attempt_outcome(attempt, instance_id)
            record.update({"status": "complete", "outcome": outcome, "finished_at": now()})
            write_json(attempt/"attempt-manifest.json", record)
            return attempt, outcome
        except Exception as exc:
            last_error = exc
            try:
                outcome = _read_attempt_outcome(attempt, instance_id)
            except Exception:
                outcome = _read_policy_terminal_outcome(
                    attempt, instance_id
                ) or _materialize_queued_policy_timeout(attempt, instance_id)
            if outcome is not None:
                record.update({
                    "status": "complete",
                    "outcome": outcome,
                    "finished_at": now(),
                    "recovered_from_runner_error": str(exc),
                })
                write_json(attempt/"attempt-manifest.json", record)
                return attempt, outcome
            if _retryable_lifecycle_error(exc):
                record.update(
                    {
                        "status": "interrupted",
                        "error": str(exc),
                        "finished_at": now(),
                        "recovery": "retrying without consuming replay retry budget",
                    }
                )
                write_json(attempt/"attempt-manifest.json", record)
                lifecycle_retries += 1
                if lifecycle_retries <= 3:
                    continue
                raise RuntimeError(
                    "repeated transient queue interruptions prevented development replay"
                ) from exc
            record.update({"status": "infrastructure_failed", "error": str(exc), "finished_at": now()})
            write_json(attempt/"attempt-manifest.json", record)
            write_json(attempt/"terminal_status.json", {
                "schema_version": 1, "status": "infrastructure_failed", "error": str(exc),
            })
            retry += 1
    assert last_error is not None
    raise last_error

def _publish_task_evidence(
    td: Path,
    workspace: Path,
    *,
    include_media: bool = True,
) -> None:
    destination = workspace / "evidence"
    if destination.exists():
        # Evidence roots are append-only during development.  Keep stable paths
        # across turns so a persistent Actor can revisit an earlier citation,
        # and only refresh files that the publisher observes in the native run.
        # Rebuilding the whole tree here used to duplicate large observation
        # payloads and invalidated the Actor's filesystem memory every turn.
        for path in destination.rglob("*"):
            if path.is_dir():
                path.chmod(0o755)
            elif path.suffix.lower() not in {".jpeg", ".jpg", ".png", ".npy", ".npz"}:
                path.chmod(0o644)
        destination.chmod(0o755)
    source_root = td / "development"
    publish_development_evidence(
        source_root, destination, include_media=False
    )
    # ``include_media`` is retained for call-site compatibility only.  Agent
    # observations now come exclusively from the mode-invariant
    # agent_evidence protocol; operator keyframes/videos are never mixed into
    # a reasoning workspace.
    _seal_agent_evidence(destination)


def _fix_evidence_hint(workspace: Path, instance_id: int, seed_state: dict[str, Any]) -> str:
    """Point to the scored replay, never Stage-0 exploration for the same seed."""
    outcome = seed_state.get("outcome") or {}
    result = outcome.get("benchmark_results")
    if not result and outcome.get("terminal_artifact"):
        parts = Path(outcome["terminal_artifact"]).parts
        marker = f"seed_{instance_id:02d}"
        if marker in parts:
            attempt = workspace/"evidence"/Path(*parts[parts.index(marker):-1])
            paths = [p.relative_to(workspace).as_posix() for p in
                     [attempt/"terminal_status.json", *sorted(attempt.rglob("trial-summary.json")),
                      *sorted(attempt.rglob("trace.json"))] if p.is_file()]
            if paths:
                return "Current timed-out replay evidence: " + ", ".join(paths) + "."
    if not result:
        return "Start with the current failed replay; Stage-0 exploration is not a policy trial."
    parts = Path(result).parts
    marker = f"seed_{instance_id:02d}"
    if marker not in parts:
        return ""
    relative = Path(*parts[parts.index(marker):-1]) / "agent_evidence"
    root = workspace / "evidence" / relative
    paths = [
        (root / name).relative_to(workspace).as_posix()
        for name in ("trial-summary.json", "trace.json", "keyframes")
        if (root / name).exists()
    ]
    return ("Current failed replay evidence: " + ", ".join(paths) +
            ". Read these first; older trials and Stage-0 exploration are background only.") if paths else ""


def _seal_agent_evidence(path: Path) -> None:
    """Make controller-published evidence read-only for CLI semantic roles."""
    if not path.exists():
        return
    for item in path.rglob("*"):
        item.chmod(0o555 if item.is_dir() else 0o444)
    path.chmod(0o555)

def _write_instance_summary(
    td: Path, instance_id: int, attempts: int, outcome: dict[str, Any]
) -> None:
    path = td/"development"/f"seed_{instance_id:02d}"/"instance-summary.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"# Development instance {instance_id}\n\n"
        f"Attempts: {attempts}\n"
        f"Task completed: {outcome['task_completed']}\n"
        f"Execution success: {outcome['execution_success']}\n"
        f"Reward: {outcome['reward']}\n",
        encoding="utf-8",
    )

SHARED_FIX_STRATEGY = "aspire-uniform-baseline-then-batched-shared-debug-v1"
PER_SEED_FIX_STRATEGY = "aspire-uniform-baseline-then-failed-seed-debug-v1"


def _fix_strategy(manifest: CampaignManifest) -> str:
    mode = manifest.experiment.get("fix_strategy", "per_seed")
    if mode not in {"per_seed", "shared_batch"}:
        raise ValueError("fix_strategy must be per_seed or shared_batch")
    return SHARED_FIX_STRATEGY if mode == "shared_batch" else PER_SEED_FIX_STRATEGY


def _run_shared_fix_rounds(*, progress, progress_path, development, seed_ids,
                          max_rounds, workers, repair, replay):
    """One immutable candidate per round, scored on the entire development split.

    Only the controller thread writes the journal. A timeout is a seed outcome;
    an infrastructure exception preserves other finished seeds and interrupts the
    round. Resume validates the candidate and retries only missing seed records.
    """
    if type(max_rounds) is not int or not 1 <= max_rounds <= 3:
        raise ValueError("shared Fix requires 1..3 task-level rounds")
    keys = {str(sid) for sid in seed_ids}

    def score(outcomes):
        if set(outcomes) != keys:
            raise RuntimeError("Shared Fix score requires every development seed")
        return (sum(bool(o.get("task_completed")) for o in outcomes.values()),
                sum(float(o.get("reward", 0.0)) for o in outcomes.values()),
                sum(bool(o.get("execution_success")) for o in outcomes.values()))

    if "best_outcomes" not in progress:
        progress["best_outcomes"] = {k: v["outcome"] for k, v in progress["baseline_seeds"].items()}
        progress["best_score"] = list(score(progress["best_outcomes"]))
        progress["best_replay_purpose"] = "p0-initial"
    rounds = progress.setdefault("shared_rounds", {})
    if progress.get("max_shared_rounds", max_rounds) != max_rounds:
        raise RuntimeError("Shared Fix round budget changed during resume")
    progress["max_shared_rounds"] = max_rounds
    write_json(progress_path, progress)
    for number in range(1, max_rounds + 1):
        key = f"round_{number:02d}"
        if rounds.get(key, {}).get("status") == "complete":
            continue
        if all(o.get("task_completed") for o in progress["best_outcomes"].values()):
            break
        row = rounds.setdefault(key, {
            "status": "planned", "parent_policy": progress["stable_policy"],
            "parent_policy_sha256": progress["stable_policy_sha256"],
            "archive": f"policies/shared_round_{number:02d}.py", "outcomes": {},
            "purpose": f"shared-round-{number:02d}",
        })
        write_json(progress_path, progress)
        parent = development / row["parent_policy"]
        candidate = development / row["archive"]
        for path in (parent, candidate):
            if not _is_within(path, development):
                raise RuntimeError("Shared Fix policy path escapes development directory")
        if digest(parent) != row["parent_policy_sha256"]:
            raise RuntimeError("Shared Fix parent policy changed during resume")
        if row["status"] == "planned":
            # The controller publishes this archive atomically only after a
            # completed, validated Agent turn. Recover that small commit window
            # without asking the Agent to produce the same revision again.
            if not candidate.is_file():
                repair(parent, candidate, number, progress["best_outcomes"])
            _require_python(candidate)
            row.update(status="generated", policy_sha256=digest(candidate))
            write_json(progress_path, progress)
        if digest(candidate) != row["policy_sha256"]:
            raise RuntimeError("Shared Fix candidate changed during resume")
        missing = [sid for sid in seed_ids if str(sid) not in row["outcomes"]]
        errors = []
        if missing:
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(workers, len(missing))) as executor:
                futures = {executor.submit(replay, candidate, sid, row["purpose"]): sid for sid in missing}
                for future in concurrent.futures.as_completed(futures):
                    sid = futures[future]
                    try:
                        outcome = future.result()
                    except Exception as exc:
                        errors.append(exc)
                        row.setdefault("infrastructure_errors", {})[str(sid)] = str(exc)
                    else:
                        row["outcomes"][str(sid)] = outcome
                        row.get("infrastructure_errors", {}).pop(str(sid), None)
                    write_json(progress_path, progress)
            if errors:
                raise RuntimeError("Shared Fix replay incomplete; resume missing seeds") from errors[0]
        if digest(candidate) != row["policy_sha256"]:
            raise RuntimeError("Shared Fix candidate changed during replay")
        current_score = score(row["outcomes"])
        # Never combine per-seed successes from different policy versions.
        # Equal scores prefer the newer repair so incremental edits can build.
        if current_score >= tuple(progress["best_score"]):
            progress.update(stable_policy=row["archive"], stable_policy_sha256=row["policy_sha256"],
                            best_outcomes=dict(row["outcomes"]), best_score=list(current_score),
                            best_replay_purpose=row["purpose"])
        row.update(status="complete", score=list(current_score), completed_at=now())
        write_json(progress_path, progress)
    progress["debug_seeds"] = {
        k: {"status": "resolved" if outcome.get("task_completed") else "blocked",
            "outcome": outcome, "policy": progress["stable_policy"],
            "policy_sha256": progress["stable_policy_sha256"]}
        for k, outcome in progress["best_outcomes"].items()
    }
    write_json(progress_path, progress)


def _write_shared_fix_summary(workspace, progress, *, seed_ids, max_rounds,
                              parent, outcomes, number, phase):
    def summarize(values):
        return [{"seed": sid, "task_completed": values[str(sid)].get("task_completed"),
                 "execution_success": values[str(sid)].get("execution_success"),
                 "reward": values[str(sid)].get("reward"), "error": values[str(sid)].get("error"),
                 "evidence": _fix_evidence_hint(workspace, sid, {"outcome": values[str(sid)]})}
                for sid in seed_ids if str(sid) in values]
    write_json(workspace / "outputs/shared_fix_summary.json", {
        "schema_version": 2, "phase": phase, "round": number, "max_rounds": max_rounds,
        "parent_policy_sha256": digest(parent), "seeds": summarize(outcomes),
        "baseline_seeds": summarize({sid: row["outcome"] for sid, row in progress["baseline_seeds"].items()
                                     if row.get("status") == "complete"}),
        "previous_rounds": {
            key: {"status": row["status"], "score": row.get("score"),
                  "seeds": {sid: {"success": result.get("task_completed"),
                                  "error": result.get("error"),
                                  "evidence": _fix_evidence_hint(workspace, int(sid), {"outcome": result})}
                            for sid, result in row.get("outcomes", {}).items()}}
            for key, row in progress.get("shared_rounds", {}).items()},
        "final_verification": progress.get("final_verification"),
        "selected_policy": progress.get("stable_policy"),
    })


def run_fix_development(
    args: argparse.Namespace,
    manifest: CampaignManifest,
    task: CampaignTask,
    td: Path,
    library: Path,
    env: dict[str, str],
    entry: dict[str, Any],
    state: dict[str, Any],
    state_path: Path,
) -> None:
    strategy = _fix_strategy(manifest)
    development = td/"development"
    existing_progress = development/"fix-loop-progress.json"
    if existing_progress.is_file():
        if json.loads(existing_progress.read_text()).get("strategy") != strategy:
            raise RuntimeError("Fix strategy changed; use a fresh campaign directory")
    allowed_tool_names = _task_tool_names(task)
    completed = development/"fix-loop-manifest.json"
    if completed.is_file():
        payload = json.loads(completed.read_text(encoding="utf-8"))
        if payload.get("strategy", PER_SEED_FIX_STRATEGY) != strategy:
            raise RuntimeError("Fix strategy changed; use a fresh campaign directory")
        initial = development/"initial_code.py"
        fix = development/"fix_code.py"
        completed_findings = (
            development/"fix-findings.md"
            if (development/"fix-findings.md").is_file()
            else development/"findings.md"
        )
        task_analysis_candidates = (
            development/"fix-task-analysis.md",
            td/"reasoning/development/outputs/task_analysis.md",
            development/"task_analysis.md",
        )
        task_analysis = next(
            (
                path for path in task_analysis_candidates
                if path.is_file()
                and payload.get("task_analysis_sha256") == digest(path)
            ),
            development/"task_analysis.md",
        )
        stage0_required = bool(payload.get("stage0_exploration"))
        if (
            initial.is_file()
            and fix.is_file()
            and _is_nonempty_file(completed_findings)
            and payload.get("initial_code_sha256") == digest(initial)
            and payload.get("fix_code_sha256") == digest(fix)
            and (
                not stage0_required
                or (
                    _is_nonempty_file(task_analysis)
                    and payload.get("task_analysis_sha256") == digest(task_analysis)
                )
            )
            and payload.get("findings_sha256") == digest(completed_findings)
            and not fix_loop_development_gate(
                td,
                task,
                findings_file=completed_findings,
                check_findings_provenance=(
                    completed_findings.name == "findings.md"
                ),
            )
        ):
            return
    if env.get("ASPIRE_REQUIRE_IMPORTED_FIX") == "1":
        raise RuntimeError("Imported Fix handoff failed validation; refusing to restart Fix")
    workspace = td/"reasoning"/"development"
    prepare_task_agent_workspace(
        task_file=task.task_file,
        skill_library=library,
        workspace=workspace,
        instruction_type=str(manifest.protocol.get("instruction_type", "default")),
    )
    outputs = workspace/"outputs"
    initial = development/"initial_code.py"
    task_analysis = development/"task_analysis.md"
    exploration = development/"stage0_exploration.py"
    stage0_required = (
        not initial.is_file() or task_analysis.is_file() or exploration.is_file()
    )
    model = args.model or manifest.protocol["model"]
    if not initial.is_file():
        output_initial=outputs/"initial_code.py"
        output_analysis=outputs/"task_analysis.md"
        if not exploration.is_file():
            exploration_source = "get_env_observation()\n"
            if "save_current_observation" in allowed_tool_names:
                exploration_source += "save_current_observation('stage0_scene')\n"
            exploration_source += "RESULT = False\n"
            exploration.parent.mkdir(parents=True, exist_ok=True)
            exploration.write_text(exploration_source, encoding="utf-8")
        _require_executable_policy(exploration, allowed_tool_names)
        _, exploration_outcome = run_development_replay(
            args=args, manifest=manifest, task=task, td=td, env=env,
            policy=exploration, instance_id=task.development[0],
            purpose="stage0-exploration",
        )
        if not exploration_outcome["execution_success"]:
            raise RuntimeError("original ASPIRE Stage-0 scene exploration crashed")
        _publish_task_evidence(td, workspace, include_media=True)
        try:
            _require_executable_policy(output_initial, allowed_tool_names)
            if not _is_nonempty_file(output_analysis):
                raise RuntimeError("agent did not produce task_analysis.md")
        except Exception as initial_error:
            _agent_turn(
                prompt=(
                    "Act as the original ASPIRE Lift2 Fix Loop development Actor. Read "
                    "inputs/task.md, inputs/api-reference.md, inputs/tool-spec.json, and "
                    "inputs/skills/, then inspect evidence/stage0/stage0-summary.json and "
                    "the fixed head/left-wrist/right-wrist scene snapshots it names. Write "
                    "your observation-driven task and scene analysis "
                    "to outputs/task_analysis.md and the complete initial executable policy to "
                    "outputs/initial_code.py. Use only documented direct tool functions; "
                    "do not use env, APIS, hidden state, filesystem/network access, or "
                    "fixed scene coordinates. This is P0 before any reward-driven replay evidence. "
                    f"{POLICY_RUNTIME_INSTRUCTIONS} The current output failed the "
                    f"pre-replay contract with: {initial_error}"
                ),
                role="fix-development", report_stage="fix-development:initial", log=td/"development-actor.log",
                workspace=workspace, model=model, manifest=manifest, env=env,
                entry=entry, state=state, state_path=state_path,
            )
        if not _is_nonempty_file(output_analysis):
            raise RuntimeError("agent did not produce Stage-0 task_analysis.md")
        try:
            _require_executable_policy(output_initial, allowed_tool_names)
        except Exception as initial_error:
            _agent_turn(
                prompt=(
                    "Your initial policy failed the mandatory pre-replay execution "
                    f"contract with: {initial_error}. Edit outputs/initial_code.py in "
                    "place and correct that exact problem without using any replay "
                    f"evidence. {POLICY_RUNTIME_INSTRUCTIONS}"
                ),
                role="fix-development", report_stage="fix-development:initial", log=td/"development-actor.log",
                workspace=workspace, model=model, manifest=manifest, env=env,
                entry=entry, state=state, state_path=state_path,
            )
            _require_executable_policy(output_initial, allowed_tool_names)
        _copy_agent_file(output_analysis, task_analysis)
        _copy_agent_file(outputs/"initial_code.py", initial, python=True)
    else:
        _require_executable_policy(initial, allowed_tool_names)
        shutil.copy2(initial, outputs/"initial_code.py")

    progress_path = development/"fix-loop-progress.json"
    revision_dir = development/"policies"
    revision_dir.mkdir(parents=True, exist_ok=True)

    # Match original ASPIRE Stage 0: execute the initial policy on the first
    # development seed once and repair only sandbox/runtime crashes before the
    # immutable all-seed baseline begins.  A reward failure is not repaired
    # here; it belongs to Stage 1 triage below.
    smoke_path = development/"fix-smoke-progress.json"
    if not progress_path.is_file():
        if smoke_path.is_file():
            smoke = json.loads(smoke_path.read_text(encoding="utf-8"))
        else:
            smoke = {
                "schema_version": 1,
                "status": "pending",
                "seed": task.development[0],
                "corrections": 0,
                "policy_sha256": digest(initial),
                "created_at": now(),
            }
            write_json(smoke_path, smoke)
        if smoke.get("seed") != task.development[0]:
            raise RuntimeError("Fix smoke seed changed during resume")
        if smoke.get("policy_sha256") != digest(initial):
            raise RuntimeError("Fix smoke policy changed outside the smoke journal")
        while smoke.get("status") != "complete":
            _, smoke_outcome = run_development_replay(
                args=args, manifest=manifest, task=task, td=td, env=env,
                policy=initial, instance_id=task.development[0], purpose="p0-smoke",
            )
            smoke["outcome"] = smoke_outcome
            if smoke_outcome["execution_success"]:
                smoke.update({"status": "complete", "completed_at": now()})
                write_json(smoke_path, smoke)
                break
            corrections = int(smoke.get("corrections", 0))
            if corrections >= 3:
                raise RuntimeError(
                    "initial policy still crashes after three Stage-0 smoke corrections"
                )
            _publish_task_evidence(td, workspace, include_media=True)
            shutil.copy2(initial, outputs/"initial_code.py")
            smoke["status"] = "correction-planned"
            write_json(smoke_path, smoke)
            _agent_turn(
                prompt=(
                    "The original ASPIRE Stage-0 smoke replay on the first development "
                    "seed crashed. Read its development evidence under evidence/ and edit "
                    "outputs/initial_code.py in place only to fix the concrete sandbox or "
                    "runtime crash. Do not optimize reward, specialize to this seed, or use "
                    "validation/evaluation evidence. Preserve the task strategy and use only "
                    f"inputs/api-reference.md. {POLICY_RUNTIME_INSTRUCTIONS}"
                ),
                role="fix-development", report_stage=f"fix-development:smoke-{corrections:02d}", log=td/"development-actor.log",
                workspace=workspace, model=model, manifest=manifest, env=env,
                entry=entry, state=state, state_path=state_path,
            )
            _require_executable_policy(outputs/"initial_code.py", allowed_tool_names)
            _copy_agent_file(outputs/"initial_code.py", initial, python=True)
            smoke.update({
                "status": "pending",
                "corrections": corrections + 1,
                "policy_sha256": digest(initial),
            })
            write_json(smoke_path, smoke)

    if progress_path.is_file():
        progress = json.loads(progress_path.read_text(encoding="utf-8"))
        if progress.get("initial_code_sha256") != digest(initial):
            raise RuntimeError("Fix progress initial policy hash mismatch")
        if progress.get("strategy") != strategy:
            raise RuntimeError(
                "unfinished Fix progress uses a different repair schedule; start a "
                "fresh campaign when changing Fix strategy"
            )
    else:
        if any(revision_dir.glob("revision_*.py")) or any(revision_dir.glob("shared_round_*.py")):
            raise RuntimeError("Fix revisions exist without a progress journal")
        progress = {
            "schema_version": 4,
            "strategy": strategy,
            "status": "baseline",
            "initial_code_sha256": digest(initial),
            "baseline_seeds": {},
            "debug_rounds": {},
            "debug_seeds": {},
            "stable_policy": "initial_code.py",
            "stable_policy_sha256": digest(initial),
            "pending_revision": None,
            "synthesis": {"status": "pending"},
            "created_at": now(),
        }
        write_json(progress_path, progress)

    def progress_policy(relative: str, expected_hash: str) -> Path:
        policy = (development/relative).resolve()
        if not _is_within(policy, development) or not policy.is_file():
            raise RuntimeError("Fix progress policy path is invalid")
        _require_executable_policy(policy, allowed_tool_names)
        if digest(policy) != expected_hash:
            raise RuntimeError("Fix progress policy hash mismatch")
        return policy

    # Original ASPIRE first evaluates one immutable initial policy on every
    # development seed.  These replays have no learning dependency and can use
    # the campaign's independent Isaac workers without changing the protocol.
    baseline_states = progress["baseline_seeds"]

    def run_initial_baseline(instance_id: int) -> tuple[int, dict[str, Any]]:
        _, outcome = run_development_replay(
            args=args, manifest=manifest, task=task, td=td, env=env,
            policy=initial, instance_id=instance_id, purpose="p0-initial",
        )
        return instance_id, outcome

    pending_baseline = [
        sid for sid in task.development
        if (baseline_states.get(str(sid)) or {}).get("status") != "complete"
    ]
    if pending_baseline:
        with concurrent.futures.ThreadPoolExecutor(
            max_workers=min(_isaac_process_count(manifest), len(pending_baseline))
        ) as executor:
            futures = [executor.submit(run_initial_baseline, sid) for sid in pending_baseline]
            for future in concurrent.futures.as_completed(futures):
                instance_id, outcome = future.result()
                baseline_states[str(instance_id)] = {
                    "status": "complete",
                    "policy": "initial_code.py",
                    "policy_sha256": digest(initial),
                    "outcome": outcome,
                }
                write_json(progress_path, progress)
    progress["status"] = "debugging"
    write_json(progress_path, progress)

    if strategy == SHARED_FIX_STRATEGY:
        max_rounds = manifest.experiment.get("fix_rounds", 3)

        def repair_shared(parent, candidate, number, outcomes):
            _publish_task_evidence(td, workspace, include_media=True)
            shutil.copy2(parent, outputs/"current_policy.py")
            relative = f"revisions/shared_round_{number:02d}.py"
            working = outputs/relative
            working.parent.mkdir(parents=True, exist_ok=True)
            if not working.exists():
                shutil.copy2(parent, working)
            _write_shared_fix_summary(workspace, progress, seed_ids=task.development,
                                      max_rounds=max_rounds, parent=parent, outcomes=outcomes,
                                      number=number, phase="revision")
            _agent_turn(
                prompt=(
                    f"Shared Fix round {number} of {max_rounds} for the entire task. "
                    "Read outputs/shared_fix_summary.json first. Diagnose the common failures "
                    "across ALL development seeds, preserving successful behavior. Read compact "
                    "trial summaries and relevant trace sections; inspect only the keyframes or "
                    "raw arrays needed for a concrete question. Do not load all raw evidence. "
                    f"Edit the existing single shared policy outputs/{relative} in place with "
                    "edit_file; do not regenerate unchanged code. outputs/current_policy.py is "
                    "the measured best parent. Never branch on seed IDs or fixed scene coordinates. "
                    "Use only inputs/api-reference.md. Do a syntax check, then return immediately; "
                    "the Controller freezes this policy and runs every development seed in parallel. "
                    "Do not run mock robot tests. Bash python3 provides real NumPy; use "
                    "numpy.load(..., allow_pickle=False) or read_array for NPY evidence. "
                    + POLICY_RUNTIME_INSTRUCTIONS
                ),
                role="fix-development", report_stage=f"fix-development:shared-round-{number:02d}", log=td/"development-actor.log",
                workspace=workspace, model=model, manifest=manifest, env=env,
                entry=entry, state=state, state_path=state_path,
            )
            _require_executable_policy(working, allowed_tool_names)
            candidate.parent.mkdir(parents=True, exist_ok=True)
            temporary = candidate.with_suffix(".tmp")
            shutil.copy2(working, temporary)
            temporary.replace(candidate)

        def replay_shared(policy, sid, purpose):
            return run_development_replay(
                args=args, manifest=manifest, task=task, td=td, env=env,
                policy=policy, instance_id=sid, purpose=purpose,
            )[1]

        _run_shared_fix_rounds(
            progress=progress, progress_path=progress_path, development=development,
            seed_ids=task.development, max_rounds=max_rounds,
            workers=_isaac_process_count(manifest), repair=repair_shared, replay=replay_shared,
        )
        debug_states = progress["debug_seeds"]
        for sid in task.development:
            _write_instance_summary(td, sid, 1 + len(progress.get("shared_rounds", {})),
                                    debug_states[str(sid)]["outcome"])
    else:
        max_debug_attempts = int(manifest.experiment.get("fix_attempts_per_seed", 3))
        debug_rounds = progress["debug_rounds"]

        def score_outcomes(outcomes: dict[str, dict[str, Any]]) -> tuple[int, float, int]:
            return (
                sum(bool(item.get("task_completed")) for item in outcomes.values()),
                sum(float(item.get("reward", 0.0)) for item in outcomes.values()),
                sum(bool(item.get("execution_success")) for item in outcomes.values()),
            )

        if "best_outcomes" not in progress:
            progress["best_outcomes"] = {
                str(sid): baseline_states[str(sid)]["outcome"]
                for sid in task.development
            }
            progress["best_score"] = list(score_outcomes(progress["best_outcomes"]))
            write_json(progress_path, progress)

        # Original ASPIRE now advances through failed development seeds with one
        # persistent Fix Actor.  Each repair is replayed only on the seed being
        # diagnosed, up to ``fix_attempts_per_seed`` times.  Successful repairs
        # become the shared policy carried into later failed seeds; no seed-specific
        # branch is permitted in policy code.
        debug_states = progress["debug_seeds"]
        # Planned revisions reserve an archive name even before generation finishes.
        # Include those reservations when resuming, so the next attempt cannot reuse
        # an archive and accidentally skip its own Agent repair.
        revision_names = [path.name for path in revision_dir.glob("revision_*.py")]
        revision_names.extend(Path(item["archive"]).name for item in debug_rounds.values()
                              if item.get("archive"))
        revision_number = max((int(match.group(1)) for name in revision_names
                               if (match := re.fullmatch(r"revision_(\d+)\.py", name))),
                              default=0)
        for instance_id in task.development:
            seed_key = str(instance_id)
            baseline_outcome = baseline_states[seed_key]["outcome"]
            seed_state = debug_states.setdefault(seed_key, {
                "status": "resolved" if baseline_outcome.get("task_completed") else "pending",
                "attempts": [],
                "outcome": baseline_outcome,
            })
            if seed_state.get("status") in {"resolved", "blocked"}:
                continue

            current = progress_policy(
                str(progress["stable_policy"]), str(progress["stable_policy_sha256"])
            )
            # A repair learned on an earlier seed may already solve this seed.
            # Check it once before asking the Actor for another revision.
            if current != initial and not seed_state.get("carry_forward_checked"):
                _, carry_outcome = run_development_replay(
                    args=args, manifest=manifest, task=task, td=td, env=env,
                    policy=current, instance_id=instance_id,
                    purpose=f"failed-seed-{instance_id:02d}-carry-forward",
                )
                seed_state.update({
                    "carry_forward_checked": True,
                    "carry_forward_policy": current.relative_to(development).as_posix(),
                    "carry_forward_policy_sha256": digest(current),
                    "outcome": carry_outcome,
                })
                if carry_outcome.get("task_completed"):
                    seed_state["status"] = "resolved"
                    progress["best_outcomes"][seed_key] = carry_outcome
                    write_json(progress_path, progress)
                    _write_instance_summary(td, instance_id, 1, carry_outcome)
                    continue
                write_json(progress_path, progress)

            attempts = seed_state.setdefault("attempts", [])
            for attempt_index in range(len(attempts) + 1, max_debug_attempts + 1):
                if seed_state.get("working_policy"):
                    current = progress_policy(
                        str(seed_state["working_policy"]),
                        str(seed_state["working_policy_sha256"]),
                    )
                else:
                    current = progress_policy(
                        str(progress["stable_policy"]),
                        str(progress["stable_policy_sha256"]),
                    )
                round_key = f"seed_{instance_id:02d}_attempt_{attempt_index:02d}"
                round_state = debug_rounds.setdefault(round_key, {})
                output_relative = (
                    f"revisions/seed_{instance_id:02d}_attempt_{attempt_index:02d}.py"
                )
                next_policy = outputs/output_relative
                if not round_state:
                    revision_number += 1
                    archive_relative = f"policies/revision_{revision_number:03d}.py"
                    round_state.update({
                        "status": "planned",
                        "seed": instance_id,
                        "attempt": attempt_index,
                        "parent_policy": current.relative_to(development).as_posix(),
                        "parent_policy_sha256": digest(current),
                        "output": output_relative,
                        "archive": archive_relative,
                    })
                    next_policy.parent.mkdir(parents=True, exist_ok=True)
                    next_policy.unlink(missing_ok=True)
                    write_json(progress_path, progress)
                archive_relative = str(round_state["archive"])
                archived = development/archive_relative

                _publish_task_evidence(td, workspace, include_media=True)
                shutil.copy2(current, outputs/"current_policy.py")
                if not archived.is_file():
                    last_revision_error: Exception | None = None
                    for artifact_attempt in range(3):
                        try:
                            _require_executable_policy(next_policy, allowed_tool_names)
                            if round_state.get("edit_pending"):
                                raise RuntimeError("working copy still requires the requested Agent edit")
                        except Exception as revision_error:
                            last_revision_error = revision_error
                        else:
                            last_revision_error = None
                            break
                        if artifact_attempt == 0:
                            # Seed only after the completion check above. A plain
                            # parent copy must never count as a completed repair.
                            # Preserve partial edits on recovery/resume.
                            if not next_policy.exists():
                                round_state["edit_pending"] = True
                                write_json(progress_path, progress)
                                shutil.copy2(current, next_policy)
                            evidence_hint = _fix_evidence_hint(workspace, instance_id, seed_state)
                            artifact_prompt = (
                                "Continue as the same original ASPIRE Fix Loop Actor. The immutable "
                                "initial policy has run on every development seed. Diagnose the "
                                f"current failed seed {instance_id} using its compact trial summary, "
                                f"trace, and keyframes under evidence/. {evidence_hint} Inspect raw operation evidence "
                                "only if those compact artifacts leave a concrete question unresolved. "
                                f"Edit the existing working copy outputs/{output_relative} in place. "
                                "Use read_file on relevant line ranges and edit_file for targeted changes; "
                                "do not regenerate unchanged code or overwrite existing partial edits. "
                                "outputs/current_policy.py is the unchanged parent reference. "
                                "Bash python3 now provides real NumPy. Do not reuse earlier "
                                "/tmp/shim, fake NumPy, manual NPY parsers, or mock robot tests. "
                                "After targeted edits and a syntax check, return immediately; "
                                "the Controller will run the real Isaac replay. "
                                f"This is repair attempt {attempt_index} of "
                                f"{max_debug_attempts} for this seed. Preserve behavior learned on prior "
                                "seeds; never branch on seed IDs or fixed scene coordinates. Use only "
                                f"inputs/api-reference.md. {POLICY_RUNTIME_INSTRUCTIONS}"
                            )
                        else:
                            artifact_prompt = (
                                "Your preceding Fix turn completed without producing the required "
                                f"executable artifact outputs/{output_relative}. Create or replace that "
                                "exact file now. Do not merely inspect evidence, narrate progress, or "
                                "return a plan. Preserve the evidence-supported repair and correct "
                                f"this artifact error: {last_revision_error}. "
                                f"{POLICY_RUNTIME_INSTRUCTIONS}"
                            )
                        round_state["edit_pending"] = True
                        write_json(progress_path, progress)
                        _agent_turn(
                            prompt=artifact_prompt,
                            role="fix-development", report_stage=f"fix-development:seed-{instance_id}:round-{attempt_index}", log=td/"development-actor.log",
                            workspace=workspace, model=model, manifest=manifest, env=env,
                            entry=entry, state=state, state_path=state_path,
                        )
                        round_state["edit_pending"] = False
                        write_json(progress_path, progress)
                        # Validate the final allowed turn too, without requiring
                        # an extra loop iteration to observe its output.
                        try:
                            _require_executable_policy(next_policy, allowed_tool_names)
                        except Exception as revision_error:
                            last_revision_error = revision_error
                        else:
                            last_revision_error = None
                            break
                    if last_revision_error is not None:
                        raise RuntimeError(
                            f"Fix Agent did not produce a valid outputs/{output_relative} "
                            f"after 3 artifact turns: {last_revision_error}"
                        )
                    _require_executable_policy(next_policy, allowed_tool_names)
                    archived.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(next_policy, archived)
                _require_executable_policy(archived, allowed_tool_names)
                if round_state.get("policy_sha256") not in {None, digest(archived)}:
                    raise RuntimeError("Fix failed-seed revision hash mismatch")
                round_state.update({
                    "status": "generated",
                    "policy_sha256": digest(archived),
                })
                write_json(progress_path, progress)

                if not isinstance(round_state.get("outcome"), dict):
                    _, outcome = run_development_replay(
                        args=args, manifest=manifest, task=task, td=td, env=env,
                        policy=archived, instance_id=instance_id,
                        purpose=(
                            f"failed-seed-{instance_id:02d}-attempt-{attempt_index:02d}"
                        ),
                    )
                    round_state["outcome"] = outcome
                outcome = round_state["outcome"]
                round_state.update({"status": "complete", "completed_at": now()})
                attempt_record = {
                    "attempt": attempt_index,
                    "policy": archive_relative,
                    "policy_sha256": digest(archived),
                    "outcome": outcome,
                }
                if len(attempts) < attempt_index:
                    attempts.append(attempt_record)
                elif attempts[attempt_index - 1] != attempt_record:
                    raise RuntimeError("Fix failed-seed attempt journal changed during resume")
                seed_state["outcome"] = outcome
                seed_state.update({
                    "working_policy": archive_relative,
                    "working_policy_sha256": digest(archived),
                })
                progress["best_outcomes"][seed_key] = outcome
                if outcome.get("task_completed"):
                    seed_state["status"] = "resolved"
                    progress.update({
                        "stable_policy": archive_relative,
                        "stable_policy_sha256": digest(archived),
                    })
                    write_json(progress_path, progress)
                    break
                write_json(progress_path, progress)

            if seed_state.get("status") != "resolved":
                seed_state["status"] = "blocked"
            seed_state["debug_attempts_used"] = len(seed_state.get("attempts", []))
            write_json(progress_path, progress)
            _write_instance_summary(
                td,
                instance_id,
                1 + len(seed_state.get("attempts", [])),
                seed_state["outcome"],
            )
    progress["status"] = "synthesis"
    write_json(progress_path, progress)

    fix = development/"fix_code.py"
    synthesis = progress["synthesis"]
    blocked_seed_ids = [
        sid for sid in task.development
        if (debug_states.get(str(sid)) or {}).get("status") == "blocked"
    ]
    blocked_outputs = {
        sid: outputs/"attempts"/f"seed_{sid}_BLOCKED.md"
        for sid in blocked_seed_ids
    }
    blocked_instruction = (
        "For each unresolved seed, also write "
        "outputs/attempts/seed_<N>_BLOCKED.md with exactly these sections: "
        "'## Root Cause: [Physical|Perception|Algorithmic]', "
        "'## Details:', and '## What Was Tried:'. The unresolved seed IDs "
        f"are {blocked_seed_ids}. "
        if blocked_seed_ids else ""
    )
    if synthesis.get("status") != "complete":
        _publish_task_evidence(td, workspace, include_media=True)
        stable = progress_policy(
            str(progress["stable_policy"]), str(progress["stable_policy_sha256"])
        )
        shutil.copy2(stable, outputs/"current_policy.py")
        output_fix = outputs/"fix_code.py"
        if synthesis.get("status") != "planned":
            output_fix.unlink(missing_ok=True)
            synthesis["status"] = "planned"
            write_json(progress_path, progress)
        # Batched repair already evaluates every shared revision on the full
        # development split.  Preserve the best measured policy byte-for-byte
        # instead of asking the Actor to synthesize an untested hybrid.
        if (
            strategy == "aspire-uniform-baseline-then-batched-shared-debug-v1"
            and not output_fix.is_file()
        ):
            shutil.copy2(stable, output_fix)
        # If the uniform baseline already solves every development seed there
        # is nothing to synthesize: the initial policy is already the strongest
        # evidence-backed general policy.
        if all(
            baseline_states[str(sid)]["outcome"]["task_completed"]
            for sid in task.development
        ) and not output_fix.is_file():
            shutil.copy2(initial, output_fix)
        try:
            _require_executable_policy(output_fix, allowed_tool_names)
        except Exception as synthesis_error:
            _agent_turn(
                prompt=(
                    "Complete the original ASPIRE Fix synthesis stage. The immutable "
                    "initial policy has been evaluated on every development seed, and "
                    "failed seeds have bounded debug attempts under evidence/. Read all "
                    "baseline and debug outcomes and the archived revisions. Write one "
                    "generalizable, non-seed-specific executable policy to "
                    "outputs/fix_code.py. Preserve mechanisms required by initially "
                    "successful seeds, incorporate only evidence-supported repairs, and "
                    "do not use validation/evaluation evidence or fixed scene coordinates. "
                    "If no repair succeeded, choose the most defensible executable policy "
                    "from development evidence. Use only inputs/api-reference.md. "
                    + blocked_instruction
                    +
                    f"{POLICY_RUNTIME_INSTRUCTIONS} The current synthesis output failed "
                    f"the execution contract with: {synthesis_error}"
                ),
                role="fix-development", report_stage="fix-development:synthesis", log=td/"development-actor.log",
                workspace=workspace, model=model, manifest=manifest, env=env,
                entry=entry, state=state, state_path=state_path,
            )
        _require_executable_policy(output_fix, allowed_tool_names)
        missing_blocked = [
            path for path in blocked_outputs.values() if not _is_nonempty_file(path)
        ]
        if missing_blocked:
            _agent_turn(
                prompt=(
                    "Complete the original ASPIRE blocked-seed records without changing "
                    "outputs/fix_code.py. Read development evidence under evidence/ and "
                    "write these missing files: "
                    + ", ".join(path.relative_to(workspace).as_posix() for path in missing_blocked)
                    + ". Each must contain '## Root Cause: [Physical|Perception|Algorithmic]', "
                    "'## Details:', and '## What Was Tried:'. Use only development evidence."
                ),
                role="fix-development", report_stage="blocked-report", log=td/"development-actor.log",
                workspace=workspace, model=model, manifest=manifest, env=env,
                entry=entry, state=state, state_path=state_path,
            )
        if strategy == SHARED_FIX_STRATEGY and digest(output_fix) != progress["stable_policy_sha256"]:
            raise RuntimeError("Shared Fix reporting changed the selected measured policy")
        blocked_hashes: dict[str, str] = {}
        for sid, source in blocked_outputs.items():
            if not _is_nonempty_file(source):
                raise RuntimeError(f"missing ASPIRE blocked report for development seed {sid}")
            destination = development/"attempts"/source.name
            _copy_agent_file(source, destination)
            blocked_hashes[str(sid)] = digest(destination)
        if fix.is_file() and fix.read_bytes() != output_fix.read_bytes():
            raise RuntimeError("existing fix_code.py differs from resumed synthesis")
        if not fix.is_file():
            shutil.copy2(output_fix, fix)
        synthesis.update({
            "status": "complete",
            "fix_code_sha256": digest(fix),
            "blocked_report_sha256": blocked_hashes,
        })
        progress["status"] = "findings"
        write_json(progress_path, progress)
    elif not fix.is_file() or synthesis.get("fix_code_sha256") != digest(fix):
        raise RuntimeError("Fix synthesis artifact changed during resume")
    fix_sha256 = digest(fix)
    verification_purpose = (progress["best_replay_purpose"] if strategy == SHARED_FIX_STRATEGY
                            else f"final-verification-{fix_sha256}")
    # Verify the exact frozen Fix policy on every development seed in one
    # parallel batch.  This makes the final handoff score authoritative even
    # when the best policy came from an earlier repair round.
    verification = progress.setdefault("final_verification", {
        "status": "pending",
        "policy_sha256": fix_sha256,
        "purpose": verification_purpose,
        "outcomes": {},
    })
    if verification.get("policy_sha256") != fix_sha256:
        raise RuntimeError("Fix final verification policy changed during resume")
    verification_outcomes = verification.setdefault("outcomes", {})

    def run_final_fix_replay(instance_id: int) -> tuple[int, dict[str, Any]]:
        _, outcome = run_development_replay(
            args=args, manifest=manifest, task=task, td=td, env=env,
            policy=fix, instance_id=instance_id,
            purpose=verification_purpose,
        )
        return instance_id, outcome

    pending_verification = [
        sid for sid in task.development if str(sid) not in verification_outcomes
    ]
    if pending_verification:
        with concurrent.futures.ThreadPoolExecutor(
            max_workers=min(
                _isaac_process_count(manifest), len(pending_verification)
            )
        ) as executor:
            futures = [
                executor.submit(run_final_fix_replay, sid)
                for sid in pending_verification
            ]
            for future in concurrent.futures.as_completed(futures):
                instance_id, outcome = future.result()
                verification_outcomes[str(instance_id)] = outcome
                write_json(progress_path, progress)
    verification.update({"status": "complete", "completed_at": now()})
    write_json(progress_path, progress)
    final_findings = development/"findings.md"
    _publish_task_evidence(td, workspace, include_media=True)
    if strategy == SHARED_FIX_STRATEGY:
        _write_shared_fix_summary(workspace, progress, seed_ids=task.development,
                                  max_rounds=max_rounds, parent=fix, outcomes=verification_outcomes,
                                  number=len(progress.get("shared_rounds", {})), phase="verified")
    if not _is_nonempty_file(final_findings):
        shutil.copy2(fix, outputs/"fix_code.py")
        findings = outputs/"findings.md"
        if progress.get("findings_status") != "planned":
            findings.unlink(missing_ok=True)
            progress["findings_status"] = "planned"
            write_json(progress_path, progress)
        if not _is_nonempty_file(findings):
            _agent_turn(
                prompt=(
                    "Finish the ASPIRE development handoff. Read outputs/initial_code.py, "
                    "outputs/fix_code.py, outputs/shared_fix_summary.json when present (the verified final "
                    "summary is authoritative), and all development evidence under evidence/. Write "
                    "outputs/findings.md with root causes, successful and failed revisions, "
                    "cross-instance patterns, limitations/counterexamples, public-API reusable "
                    "patterns, exact workspace-relative evidence/ paths (at least one), and "
                    "proposed skill targets or no promotion. Never cite validation/evaluation "
                    "paths or absolute controller paths. "
                    "Do not change either policy and do not infer facts absent from development evidence."
                    + FINDINGS_CITATION_INSTRUCTIONS
                ),
                role="findings-analysis", log=td/"findings-agent.log",
                workspace=workspace, model=model, manifest=manifest, env=env,
                entry=entry, state=state, state_path=state_path,
            )
        _copy_agent_file(findings, final_findings)
    try:
        _write_findings_provenance(
            td, workspace, final_findings, role="findings-analysis"
        )
    except RuntimeError as provenance_error:
        _agent_turn(
            prompt=(
                "Rewrite outputs/findings.md so it passes the development provenance "
                "contract. Cite one or more existing development-only files using exact "
                "workspace-relative paths beginning with evidence/. Do not cite any "
                "validation, evaluation, held-out, absolute, or controller path. The "
                f"previous output failed with: {provenance_error}"
                + FINDINGS_CITATION_INSTRUCTIONS
            ),
            role="findings-analysis", log=td/"findings-agent.log",
            workspace=workspace, model=model, manifest=manifest, env=env,
            entry=entry, state=state, state_path=state_path,
        )
        _copy_agent_file(workspace/"outputs/findings.md", final_findings)
        _write_findings_provenance(
            td, workspace, final_findings, role="findings-analysis"
        )
    progress.update({
        "status": "complete",
        "findings_status": "complete",
        "fix_code_sha256": fix_sha256,
        "findings_sha256": digest(final_findings),
        "completed_at": now(),
    })
    write_json(progress_path, progress)
    write_json(completed, {
        "schema_version": 1,
        "strategy": strategy,
        "verification_purpose": verification_purpose,
        "stage0_exploration": stage0_required,
        "status": "complete",
        "initial_code_sha256": digest(initial),
        "fix_code_sha256": digest(fix),
        "task_analysis_sha256": digest(task_analysis) if task_analysis.is_file() else None,
        "findings_sha256": digest(final_findings),
        "completed_at": now(),
    })

def _candidate_names(count: int) -> list[str]:
    if count > 26:
        raise ValueError("candidate count exceeds stable alphabetic naming")
    return [f"candidate_{chr(ord('A') + index)}" for index in range(count)]

def _validate_generated_iteration(
    iteration_dir: Path,
    *,
    iteration: int,
    expected_count: int,
    fix_policy: Path,
    allowed_tool_names: frozenset[str] | set[str] | None = None,
    allow_partial: bool = False,
) -> list[dict[str, Any]]:
    expected = _candidate_names(expected_count)
    actual = sorted(path.name for path in iteration_dir.glob("candidate_*") if path.is_dir())
    if allow_partial:
        unknown = sorted(set(actual) - set(expected))
        if unknown:
            raise RuntimeError(
                f"iteration {iteration}: unexpected candidate directories {unknown}"
            )
        if not actual:
            raise RuntimeError(f"iteration {iteration}: no candidate artifacts generated")
        names_to_validate = actual
    else:
        if actual != expected:
            raise RuntimeError(f"iteration {iteration}: expected {expected}, got {actual}")
        names_to_validate = expected
    records = []
    hashes = set()
    for name in names_to_validate:
        candidate = iteration_dir/name
        code = candidate/"code.py"
        metadata = candidate/"candidate-manifest.json"
        if allowed_tool_names is None:
            _require_python(code)
        else:
            _require_executable_policy(code, allowed_tool_names)
        if not metadata.is_file():
            raise RuntimeError(f"{name} is missing candidate-manifest.json")
        record = json.loads(metadata.read_text(encoding="utf-8"))
        if record.get("candidate") != name or record.get("iteration") != iteration:
            raise RuntimeError(f"{name} candidate identity/iteration mismatch")
        for key in ("parent", "hypothesis", "primary_change"):
            if not isinstance(record.get(key), str) or not record[key].strip():
                raise RuntimeError(f"{name} has invalid {key}")
        code_hash = digest(code)
        if code_hash in hashes:
            raise RuntimeError(f"iteration {iteration} contains duplicate candidate code")
        hashes.add(code_hash)
        record["code_sha256"] = code_hash
        record["schema_version"] = 1
        write_json(metadata, record)
        records.append(record)
    if iteration == 0 and "candidate_A" in names_to_validate:
        candidate_a = iteration_dir/"candidate_A"/"code.py"
        if candidate_a.read_bytes() != fix_policy.read_bytes():
            raise RuntimeError("iter_00 candidate_A is not a verbatim fix_code.py copy")
        candidate_a_record = next(item for item in records if item["candidate"] == "candidate_A")
        if candidate_a_record["parent"] != "fix_code.py":
            raise RuntimeError("iter_00 candidate_A parent must be fix_code.py")
    return records


def _candidate_artifact_error(
    iteration_dir: Path,
    name: str,
    *,
    iteration: int,
    fix_policy: Path,
    allowed_tool_names: frozenset[str] | set[str] | None,
) -> str | None:
    """Return the actual incomplete-artifact reason, or None when valid.

    Partial code or a missing manifest is intentionally treated as incomplete,
    not as a terminal generation failure. The strict population validator still
    runs once all eight artifacts are present.
    """
    candidate = iteration_dir / name
    code = candidate / "code.py"
    metadata = candidate / "candidate-manifest.json"
    if not code.is_file() or not metadata.is_file():
        return f"{name} missing code.py or candidate-manifest.json"
    try:
        if allowed_tool_names is None:
            _require_python(code)
        else:
            _require_executable_policy(code, allowed_tool_names)
        record = json.loads(metadata.read_text(encoding="utf-8"))
        if record.get("candidate") != name or record.get("iteration") != iteration:
            return f"{name} candidate identity/iteration mismatch"
        if any(
            not isinstance(record.get(key), str) or not record[key].strip()
            for key in ("parent", "hypothesis", "primary_change")
        ):
            return f"{name} missing nonempty parent, hypothesis, or primary_change"
        if iteration == 0 and name == "candidate_A":
            if code.read_bytes() != fix_policy.read_bytes() or record.get("parent") != "fix_code.py":
                return f"{name} must preserve the verbatim Fix baseline and fix_code.py parent"
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, SyntaxError, RuntimeError, ValueError) as exc:
        return f"{name} {type(exc).__name__}: {exc}"
    return None


def _candidate_artifact_complete(iteration_dir, name, *, iteration, fix_policy, allowed_tool_names):
    return _candidate_artifact_error(
        iteration_dir, name, iteration=iteration, fix_policy=fix_policy,
        allowed_tool_names=allowed_tool_names,
    ) is None


def _ensure_verbatim_fix_candidate(
    iteration_dir: Path, *, iteration: int, fix_policy: Path, create: bool = True
) -> None:
    """Materialize ASPIRE's baseline candidate without allowing drift."""
    if iteration != 0:
        return
    candidate = iteration_dir / "candidate_A"
    if not candidate.exists() and not create:
        return
    candidate.mkdir(parents=True, exist_ok=True)
    code = candidate / "code.py"
    if not code.is_file() or code.read_bytes() != fix_policy.read_bytes():
        shutil.copy2(fix_policy, code)
    metadata = candidate / "candidate-manifest.json"
    record: dict[str, Any] = {}
    if metadata.is_file():
        try:
            loaded = json.loads(metadata.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                record.update(loaded)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            pass
    if metadata.is_file():
        return
    record.update({
        "schema_version": 1,
        "candidate": "candidate_A",
        "iteration": 0,
        "parent": "fix_code.py",
        "hypothesis": record.get("hypothesis") or "Unmodified Fix policy baseline",
        "primary_change": record.get("primary_change") or "No change; verbatim Fix baseline",
        "code_sha256": digest(code),
    })
    write_json(metadata, record)


def _supersede_agent_generation_failures(log: Path, role: str, current_turn: int) -> None:
    """Mark recoverable generation interruptions once continuation succeeds."""
    root = log.parent / "agent-invocations" / role
    current = root / f"turn_{current_turn:03d}" / "invocation.json"
    if not current.is_file():
        return
    for path in sorted(root.glob("turn_*/invocation.json")):
        if path == current:
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if payload.get("status") not in {"budget_exceeded", "failed"}:
            continue
        terminal_reason = payload.get("terminal_reason") or (
            payload.get("agent_result") or {}
        ).get("terminal_reason")
        if terminal_reason not in {None, "budget_exceeded", "timeout", "tool_round_limit", "api_error"}:
            continue
        payload["superseded_by"] = str(current)
        payload["recovery"] = "same Actor session continued generation"
        write_json(path, payload)


def _accept_agent_generation_artifacts(log: Path, role: str, current_turn: int) -> None:
    """Close a recoverable Agent stop after its full population validates."""
    path = (
        log.parent / "agent-invocations" / role
        / f"turn_{current_turn:03d}" / "invocation.json"
    )
    if not path.is_file():
        return
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return
    if payload.get("status") in {
        "failed", "budget_exceeded", "recoverable_interruption"
    }:
        payload.update({
            "status": "recovered_from_artifacts",
            "recovery_pending": False,
            "recovered_at": now(),
            "recovery": "complete EvoSearch candidate population passed controller validation",
        })
        write_json(path, payload)
    if payload.get("status") in {"complete", "recovered_from_artifacts"}:
        # A generation can cross a Controller restart between a recoverable
        # provider failure and the successful continuation.  In that case the
        # local ``continuation`` flag is lost, but the validated population is
        # still definitive proof that the earlier failed invocation was
        # superseded.  Preserve every raw invocation and link old failures to
        # the accepted turn so the final gate does not reject recovered work.
        _supersede_agent_generation_failures(log, role, current_turn)


def _expected_evosearch_analysis_sha256(progress: dict[str, Any]) -> str | None:
    """Return the latest journaled analysis hash, including diagnosed rounds."""
    expected = progress.get("initial_analysis_sha256")
    iterations = progress.get("iterations") or {}
    ordered: list[tuple[int, dict[str, Any]]] = []
    for raw_index, record in iterations.items():
        if not isinstance(record, dict):
            continue
        try:
            index = int(raw_index)
        except (TypeError, ValueError):
            continue
        ordered.append((index, record))
    for _, record in sorted(ordered):
        if (
            record.get("diagnosis_status") == "complete"
            and isinstance(record.get("analysis_sha256"), str)
        ):
            expected = record["analysis_sha256"]
    return expected

def _sync_evosearch_evidence(
    td: Path, workspace: Path, *, include_media: bool = False
) -> None:
    destination = workspace/"evidence"
    if destination.exists():
        for path in destination.rglob("*"):
            if path.is_dir():
                path.chmod(0o755)
            elif path.suffix.lower() not in {".jpeg", ".jpg", ".png", ".npy", ".npz"}:
                path.chmod(0o644)
        destination.chmod(0o755)
        # Do not delete prior iteration evidence.  EvoSearch is one persistent
        # conversation and its evidence namespace is deliberately append-only;
        # the publisher overwrites only regenerated compact indexes.
    publish_development_evidence(
        td/"development", destination/"native", include_media=False
    )
    handoff = destination/"handoff"
    handoff.mkdir(parents=True, exist_ok=True)
    for name in ("initial_code.py", "fix_code.py", "fix-findings.md", "task_analysis.md"):
        source = td/"development"/name
        if source.is_file():
            shutil.copy2(source, handoff/name)
    iterations = td/"development"/"iterations"
    if iterations.is_dir():
        for code in iterations.glob("iter_*/candidate_*/code.py"):
            target = destination/"candidate-code"/code.relative_to(iterations)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(code, target)
        # Operator replay images and videos stay in the native run tree.  The
        # Agent receives only mode-invariant operation evidence above.
    _seal_agent_evidence(destination)


def _run_requested_evosearch_replays(
    *,
    args: argparse.Namespace,
    manifest: CampaignManifest,
    task: CampaignTask,
    td: Path,
    env: dict[str, str],
    iteration: int,
    iteration_dir: Path,
    request_path: Path,
    max_requests: int = 4,
) -> list[dict[str, Any]]:
    """Execute bounded Actor-selected development replays with Agent Evidence.

    The Actor selects informative candidate/seed pairs, matching original
    ASPIRE's post-evaluation replay step.  The controller retains process
    authority and validates every requested path and seed.  Replays never
    record Agent-facing MP4; their visual evidence is the mode-invariant,
    event-driven three-camera RGB-D operation record that the Actor can
    actually inspect.
    """
    replay_root = iteration_dir / "diagnostic_replays"
    frozen_request = replay_root / "requests.json"
    source_request = frozen_request if frozen_request.is_file() else request_path
    if not source_request.is_file():
        # Omitting the optional request is a final decision for this generation,
        # not permission to append a new replay batch during later analysis.
        replay_root.mkdir(parents=True, exist_ok=True)
        write_json(frozen_request, {"schema_version": 1, "requests": []})
    try:
        payload = json.loads(source_request.read_text(encoding="utf-8")) if source_request.is_file() else {
            "schema_version": 1, "requests": []}
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"invalid EvoSearch replay request JSON: {exc}") from exc
    requests = payload.get("requests") if isinstance(payload, dict) else None
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise RuntimeError("EvoSearch replay request schema_version must be 1")
    if not isinstance(requests, list):
        raise RuntimeError("EvoSearch replay request must contain a requests list")
    max_requests = min(max_requests, 4)
    if len(requests) > max_requests:
        raise RuntimeError(
            f"EvoSearch requested {len(requests)} replays; maximum is {max_requests}"
        )
    allowed_candidates = set(_candidate_names(int(manifest.experiment["candidates"])))
    allowed_seeds = set(task.development)
    replay_root = iteration_dir / "diagnostic_replays"
    records: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    validated = []
    for item in requests:
        if not isinstance(item, dict):
            raise RuntimeError("each EvoSearch replay request must be an object")
        candidate = item.get("candidate")
        seed = item.get("seed")
        reason = item.get("reason")
        if candidate not in allowed_candidates:
            raise RuntimeError(f"invalid EvoSearch replay candidate: {candidate!r}")
        if not isinstance(seed, int) or seed not in allowed_seeds:
            raise RuntimeError(f"invalid EvoSearch replay seed: {seed!r}")
        if not isinstance(reason, str) or not reason.strip():
            raise RuntimeError("each EvoSearch replay request requires a reason")
        key = (candidate, seed)
        if key in seen:
            continue
        seen.add(key)
        validated.append((candidate, seed, reason.strip()))
    # Validate the entire batch before executing anything. Freeze even an empty
    # list so resume or a later analysis cannot append a second replay round.
    replay_root.mkdir(parents=True, exist_ok=True)
    if not frozen_request.is_file():
        write_json(frozen_request, payload)

    def execute(item):
        candidate, seed, reason = item
        policy = iteration_dir / candidate / "code.py"
        attempt, outcome = run_development_replay(
            args=args,
            manifest=manifest,
            task=task,
            td=td,
            env=env,
            policy=policy,
            instance_id=seed,
            purpose=f"evosearch-replay-iter-{iteration:02d}-{candidate}",
        )
        destination = replay_root / candidate / f"seed_{seed:04d}"
        if destination.exists():
            shutil.rmtree(destination)
        destination.mkdir(parents=True, exist_ok=True)
        # Keep only inspectable/raw diagnostic evidence, not controller queue
        # internals or an accidental video artifact.
        for source in attempt.rglob("*"):
            if not source.is_file():
                continue
            if source.suffix.lower() in {".mp4", ".webm"}:
                continue
            relative = source.relative_to(attempt)
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        record = {
            "schema_version": 1,
            "iteration": iteration,
            "candidate": candidate,
            "seed": seed,
            "reason": reason.strip(),
            "outcome": outcome,
            "artifact_dir": destination.relative_to(iteration_dir).as_posix(),
        }
        write_json(destination / "replay-manifest.json", record)
        return record

    if validated:
        with concurrent.futures.ThreadPoolExecutor(
            max_workers=min(4, _isaac_process_count(manifest), len(validated))
        ) as executor:
            records = list(executor.map(execute, validated))
    write_json(
        replay_root / "replay-summary.json",
        {"schema_version": 1, "iteration": iteration, "replays": records},
    )
    return records


def _merge_diagnostic_seed_results(
    *,
    output: Path,
    native_output: Path,
    instance_ids: tuple[int, ...],
    protocol: str,
) -> None:
    """Aggregate parallel one-seed diagnostic runs without changing evidence."""
    successful: list[dict[str, Any]] = []
    terminal_trials: dict[int, dict[str, Any]] = {}
    for instance_id in instance_ids:
        seed_root = output / "oracle" / f"seed_{instance_id:04d}"
        result_path = seed_root / "benchmark_results.json"
        if result_path.is_file():
            result = json.loads(result_path.read_text(encoding="utf-8"))
            if (
                result.get("run_status") != "complete"
                or result.get("protocol") != protocol
                or result.get("requested_instance_ids") != [instance_id]
            ):
                raise RuntimeError(f"invalid diagnostic seed result: {result_path}")
            successful.append(result)
            continue
        terminal_path = seed_root / "terminal_status.json"
        if not terminal_path.is_file():
            raise RuntimeError(f"missing diagnostic seed result: {seed_root}")
        terminal = json.loads(terminal_path.read_text(encoding="utf-8"))
        status = terminal.get("status")
        if status not in POLICY_TERMINAL_STATUSES:
            raise RuntimeError(f"invalid diagnostic seed terminal: {terminal_path}")
        terminal_trials[instance_id] = {
            "instance_id": instance_id,
            "task_completed": False,
            "execution_success": False,
            "reward": 0.0,
            "missing_result": False,
            "terminal_status": status,
            "terminal_artifact": str(terminal_path.resolve()),
            "error": str(terminal.get("error") or ""),
        }

    first = successful[0] if successful else {
        "schema_version": 2,
        "protocol": protocol,
        "artifacts": {},
    }
    merged_tasks: dict[str, dict[str, Any]] = {}
    for result in successful:
        for task_name, task_result in (result.get("tasks") or {}).items():
            merged_tasks.setdefault(task_name, {**task_result, "trials": []})[
                "trials"
            ].extend(task_result.get("trials") or [])
    task_name = next(iter(merged_tasks), "task")
    merged_tasks.setdefault(task_name, {"trials": []})["trials"].extend(
        terminal_trials.values()
    )
    for task_result in merged_tasks.values():
        trials = sorted(task_result["trials"], key=lambda item: item["instance_id"])
        task_result["trials"] = trials
        for ordinal, trial in enumerate(trials, start=1):
            trial["trial"] = ordinal
        task_result["trial_count"] = len(trials)
        task_result["success_count"] = sum(bool(item.get("task_completed")) for item in trials)
        task_result["failure_count"] = len(trials) - task_result["success_count"]
        task_result["average_reward"] = sum(
            float(item.get("reward", 0.0)) for item in trials
        ) / len(trials)
        task_result["success_rate"] = task_result["success_count"] / len(trials)
        task_result["execution_success_count"] = sum(
            bool(item.get("execution_success")) for item in trials
        )
        task_result["execution_success_rate"] = (
            task_result["execution_success_count"] / len(trials)
        )
    merged = {
        **first,
        "requested_instance_ids": list(instance_ids),
        "tasks": merged_tasks,
        "task_count": len(merged_tasks),
        "trial_count": sum(item["trial_count"] for item in merged_tasks.values()),
        "success_count": sum(item["success_count"] for item in merged_tasks.values()),
        "failure_count": sum(item["failure_count"] for item in merged_tasks.values()),
        "average_reward": sum(
            float(trial.get("reward", 0.0))
            for task_result in merged_tasks.values()
            for trial in task_result["trials"]
        ) / len(instance_ids),
        "run_status": "complete",
        "isolated_schema_v2_replays": True,
        "isolated_seed_result_roots": [
            str((output / "oracle" / f"seed_{instance_id:04d}").resolve())
            for instance_id in instance_ids
        ],
    }
    native_output.mkdir(parents=True, exist_ok=True)
    write_json(native_output / "benchmark_results.json", merged)


def _legacy_full_evosearch_diagnostic_replay(
    args,
    manifest,
    task,
    td: Path,
    env: dict[str, str],
    policy: Path,
    *,
    iteration: int,
    candidate: str,
) -> Path:
    """Legacy all-development-seed winner replay retained for artifact tools.

    The campaign controller deliberately has no call site for this helper.
    Original-ASPIRE-aligned runs use bounded Actor-requested keyframe replays
    during each iteration and reserve full video for held-out evaluation.

    Candidate ranking deliberately uses fast/no-video replays.  This separate
    attempt preserves the original ASPIRE workflow's inspectable replay while
    avoiding eight video encoders per EvoSearch iteration.
    """
    root = td / "development" / "diagnostic-replay"
    attempts = root / "attempts"
    attempts.mkdir(parents=True, exist_ok=True)
    protocol = development_protocol(True)
    policy_hash = digest(policy)
    expected_input = {
        "schema_version": 1,
        "policy": str(policy),
        "policy_sha256": policy_hash,
        "source_iteration": int(iteration),
        "source_candidate": str(candidate),
        "instance_ids": list(task.development),
        "protocol": protocol,
        "evaluation_mode": "diagnostic",
        "record_video": True,
        "parallel_workers": _isaac_process_count(manifest),
    }

    for manifest_path in sorted(attempts.glob("attempt_*/attempt-manifest.json")):
        try:
            record = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if record.get("input") != expected_input:
            continue
        if record.get("status") == "complete":
            run_root = Path(str(record.get("evaluation_output_dir") or ""))
            issues, _ = _native_run_gate(
                run_root,
                manifest_path.parent,
                task.development,
                protocol,
                policy_hash,
                "EvoSearch diagnostic replay",
                allow_policy_terminal_trials=True,
            )
            if not issues:
                return manifest_path
            record.update({
                "status": "abandoned",
                "error": "; ".join(issues),
                "abandoned_at": now(),
            })
            write_json(manifest_path, record)
        elif record.get("status") == "running":
            # A controller crash may leave a complete native result behind.
            # Adopt it only after the same strict native gate passes.
            run_root = Path(str(record.get("evaluation_output_dir") or ""))
            issues, _ = _native_run_gate(
                run_root,
                manifest_path.parent,
                task.development,
                protocol,
                policy_hash,
                "EvoSearch diagnostic replay",
                allow_policy_terminal_trials=True,
            )
            if not issues:
                record.update({"status": "complete", "recovered_at": now()})
                write_json(manifest_path, record)
                return manifest_path
            record.update({
                "status": "abandoned",
                "error": "; ".join(issues),
                "abandoned_at": now(),
            })
            write_json(manifest_path, record)

    number = len(list(attempts.glob("attempt_*"))) + 1
    attempt = attempts / f"attempt_{number:03d}"
    output = attempt / "run"
    output.mkdir(parents=True, exist_ok=False)
    # Native oracle replay inserts an ``oracle/<base-name>`` model namespace
    # below the requested output directory.
    native_output = output.parent / "oracle" / output.name
    attempt_manifest = attempt / "attempt-manifest.json"
    record = {
        "schema_version": 1,
        "status": "running",
        "input": expected_input,
        "evaluation_output_dir": str(native_output.resolve()),
        "started_at": now(),
    }
    write_json(attempt_manifest, record)
    def seed_command(instance_id: int) -> list[str]:
        return [
            sys.executable,
            str(LIFT2 / "run_frozen_program.py"),
            "--task-file", str(task.task_file),
            "--replay-code", str(policy),
            "--instance-ids", str(instance_id),
            "--output-dir", str(output / f"seed_{instance_id:04d}"),
            "--service-config", str(Path(args.service_config).resolve()),
            *( [] if task.seed_file is None else ["--seed-file", str(task.seed_file)] ),
            "--protocol", protocol,
            "--evaluation-mode", "diagnostic",
            "--seed-timeout-seconds", str(_seed_timeout_seconds(manifest)),
            "--record-video",
            "--headless",
        ]

    # Keep every development seed and every diagnostic video, but submit each
    # seed as an independent queue job.  This matches the campaign's normal
    # four single-env Isaac workers instead of serialising eight 600s windows.
    commands = {instance_id: seed_command(instance_id) for instance_id in task.development}
    (attempt / "runner.log").write_text(
        "Parallel diagnostic replay; per-seed runner logs are seed_*.runner.log\n",
        encoding="utf-8",
    )
    try:
        errors: list[str] = []
        with concurrent.futures.ThreadPoolExecutor(
            max_workers=_isaac_process_count(manifest)
        ) as pool:
            futures = {
                pool.submit(
                    run_simulation_native,
                    command,
                    attempt / f"seed_{instance_id:04d}.runner.log",
                    env,
                    # The inner frozen runner owns the code/seed watchdog.
                    # This is only an Isaac worker liveness deadline.
                    timeout_seconds=int(manifest.execution["timeout_seconds"]),
                ): instance_id
                for instance_id, command in commands.items()
            }
            for future in concurrent.futures.as_completed(futures):
                instance_id = futures[future]
                try:
                    future.result()
                except Exception as exc:
                    expected_terminal = (
                        output / "oracle" / f"seed_{instance_id:04d}"
                        / "terminal_status.json"
                    )
                    try:
                        terminal = json.loads(
                            expected_terminal.read_text(encoding="utf-8")
                        )
                    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                        terminal = {}
                    if terminal.get("status") not in POLICY_TERMINAL_STATUSES:
                        errors.append(f"seed {instance_id}: {exc}")
        if errors:
            raise RuntimeError("; ".join(errors))
        _merge_diagnostic_seed_results(
            output=output,
            native_output=native_output,
            instance_ids=task.development,
            protocol=protocol,
        )
        issues, _ = _native_run_gate(
            native_output,
            attempt,
            task.development,
            protocol,
            policy_hash,
            "EvoSearch diagnostic replay",
            allow_policy_terminal_trials=True,
        )
        if issues:
            raise RuntimeError("; ".join(issues))
        record.update({"status": "complete", "finished_at": now()})
        write_json(attempt_manifest, record)
        return attempt_manifest
    except Exception as exc:
        record.update({
            "status": "infrastructure_failed",
            "error": str(exc),
            "finished_at": now(),
        })
        write_json(attempt_manifest, record)
        raise

def _evaluate_evo_iteration(
    args, manifest, task, iteration_dir, env
) -> dict[str, Any]:
    summary = iteration_dir/"iter_summary.json"
    expected_protocol = development_protocol(True)
    expected_ids = list(task.development)
    expected_count = int(manifest.experiment["candidates"])

    def has_eula_interruption() -> bool:
        """Identify historical harness timeouts, without relabeling policy timeouts.

        Only the exact Kit prompt qualifies.  This keeps a real 600-second
        candidate timeout as scored evidence while allowing an old deployment
        mistake to be rerun append-only on resume.
        """
        for log_path in iteration_dir.glob(
            "candidate_*/evaluation_attempts/seed_*/attempt_*/runner.log"
        ):
            try:
                if "Do you accept the EULA?" in log_path.read_text(
                    encoding="utf-8", errors="replace"
                ):
                    return True
            except OSError:
                continue
        return False

    def reusable_summary() -> bool:
        if not summary.is_file():
            return False
        try:
            payload = json.loads(summary.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return False
        candidates = payload.get("candidates")
        if (
            payload.get("protocol") != expected_protocol
            or payload.get("instance_ids") != expected_ids
            or payload.get("candidate_count") != expected_count
            or not isinstance(candidates, list)
            or len(candidates) != expected_count
        ):
            return False
        return all(
            item.get("trial_count") == len(expected_ids)
            and not any(trial.get("missing_result") for trial in item.get("trials", []))
            for item in candidates
            if isinstance(item, dict)
        ) and all(isinstance(item, dict) for item in candidates)

    retry_eula_terminal = has_eula_interruption()
    if not reusable_summary() or retry_eula_terminal:
        command = [
            sys.executable, str(LIFT2/"evaluate_candidates.py"),
            "--iteration-dir", str(iteration_dir),
            "--task-file", str(task.task_file),
            "--instance-ids", *(str(item) for item in task.development),
            "--service-config", str(Path(args.service_config).resolve()),
            *( [] if task.seed_file is None else ["--seed-file",str(task.seed_file)] ),
            "--protocol", development_protocol(True),
            "--expected-candidates", str(manifest.experiment["candidates"]),
            "--parallel-workers", str(_isaac_process_count(manifest)),
            "--gpu-ids", *(str(gpu) for gpu in manifest.execution["gpu_ids"]),
            "--evaluation-mode", "fast",
            "--no-record-video",
            "--seed-timeout-seconds", str(_seed_timeout_seconds(manifest)),
            "--resume",
            *( ["--retry-eula-terminal"] if retry_eula_terminal else [] ),
            "--headless",
        ]
        total_trials = manifest.experiment["candidates"] * len(task.development)
        # This is only a controller liveness guard. Individual policy trials
        # have their own isolated deadline inside evaluate_candidates.py.
        timeout = int(float(env.get("ASPIRE_CANDIDATE_BATCH_WATCHDOG_FACTOR", "2")) * _seed_timeout_seconds(manifest) * max(1, total_trials))
        evaluation_journal = iteration_dir / "evaluation-attempt.json"
        if retry_eula_terminal and evaluation_journal.is_file():
            # A previous EULA-repair resume on older queue code could fail
            # before launch because it reused the iteration directory as the
            # queue output identity.  It is a configuration failure, not a
            # consumed native retry.  Preserve it in the append-only journal
            # but exclude it from the retry budget so the repaired executor
            # can submit the corrected command once.
            try:
                journal_payload = json.loads(
                    evaluation_journal.read_text(encoding="utf-8")
                )
                changed = False
                for attempt in journal_payload.get("attempts", []):
                    if (
                        isinstance(attempt, dict)
                        and attempt.get("status") == "infrastructure_failed"
                        and "job_id/job_key already exists"
                        in str(attempt.get("error") or "")
                    ):
                        attempt.update({
                            "status": "invalidated",
                            "invalidated_at": now(),
                            "recovery": (
                                "superseded by command-specific queue output "
                                "identity during EULA repair"
                            ),
                        })
                        changed = True
                if changed:
                    write_json(evaluation_journal, journal_payload)
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                pass
        run_native_with_retries(
            command,
            iteration_dir/"evaluation.log",
            env,
            timeout_seconds=timeout,
            retries=int(manifest.execution.get("retries", 0)),
            journal=evaluation_journal,
            simulation=True,
        )
    payload = json.loads(summary.read_text(encoding="utf-8"))
    if payload.get("protocol") != expected_protocol:
        raise RuntimeError("EvoSearch iteration protocol mismatch")
    if payload.get("instance_ids") != expected_ids:
        raise RuntimeError("EvoSearch iteration development IDs mismatch")
    if payload.get("candidate_count") != expected_count:
        raise RuntimeError("EvoSearch iteration candidate denominator mismatch")
    for candidate in payload.get("candidates", []):
        if candidate.get("trial_count") != len(task.development):
            raise RuntimeError("EvoSearch candidate trial denominator mismatch")
        if any(trial.get("missing_result") for trial in candidate.get("trials", [])):
            raise RuntimeError("EvoSearch candidate has a missing development result")
    gate_issues = validation_gate(
        iteration_dir,
        _candidate_names(manifest.experiment["candidates"]),
        task.development,
        expected_protocol=expected_protocol,
        workspace_manifest=(
            iteration_dir.parents[2]
            / "reasoning/development/inputs/workspace-manifest.json"
        ),
        allow_policy_terminal_trials=True,
    )
    if gate_issues:
        raise RuntimeError("EvoSearch development gate: " + "; ".join(gate_issues))
    return payload

def run_evosearch_development(
    args: argparse.Namespace,
    manifest: CampaignManifest,
    task: CampaignTask,
    td: Path,
    library: Path,
    env: dict[str, str],
    entry: dict[str, Any],
    state: dict[str, Any],
    state_path: Path,
) -> None:
    development = td/"development"
    allowed_tool_names = _task_tool_names(task)
    completed = development/"evosearch-manifest.json"
    best_policy = development/"evosearch_best_code.py"
    if completed.is_file() and best_policy.is_file():
        payload = json.loads(completed.read_text(encoding="utf-8"))
        findings=development/"findings.md"
        if (
            payload.get("best_policy_sha256") == digest(best_policy)
            and _is_nonempty_file(findings)
            and payload.get("findings_sha256")==digest(findings)
            and not evosearch_development_gate(td,task,manifest.experiment)
        ):
            return
    fix_policy = development/"fix_code.py"
    _require_executable_policy(fix_policy, allowed_tool_names)
    fix_findings = development/"fix-findings.md"
    if not fix_findings.is_file():
        shutil.copy2(development/"findings.md", fix_findings)
    fix_task_analysis = development/"fix-task-analysis.md"
    if not fix_task_analysis.is_file() and (development/"task_analysis.md").is_file():
        shutil.copy2(development/"task_analysis.md", fix_task_analysis)
    workspace = td/"reasoning"/"evosearch"
    prepare_task_agent_workspace(
        task_file=task.task_file,
        skill_library=library,
        workspace=workspace,
        instruction_type=str(manifest.protocol.get("instruction_type", "default")),
    )
    model = args.model or manifest.protocol["model"]
    outputs = workspace/"outputs"
    task_analysis = development/"task_analysis.md"
    progress_path=development/"evosearch-progress.json"
    iterations_root = development/"iterations"
    iterations_root.mkdir(exist_ok=True)
    if progress_path.is_file():
        progress=json.loads(progress_path.read_text(encoding="utf-8"))
        if progress.get("fix_policy_sha256")!=digest(fix_policy):
            raise RuntimeError("EvoSearch progress Fix policy hash mismatch")
    else:
        if any(iterations_root.glob("iter_*")):
            raise RuntimeError("EvoSearch iterations exist without a progress journal")
        progress={
            "schema_version":1,
            "status":"searching",
            "fix_policy_sha256":digest(fix_policy),
            "initial_analysis_status":"complete" if task_analysis.is_file() else "pending",
            "iterations":{},
            "created_at":now(),
        }
        if task_analysis.is_file():
            progress["initial_analysis_sha256"]=digest(task_analysis)
        write_json(progress_path,progress)
    if not task_analysis.is_file():
        _sync_evosearch_evidence(td, workspace)
        output_analysis = outputs/"task_analysis.md"
        if progress.get("initial_analysis_status")!="planned":
            output_analysis.unlink(missing_ok=True)
            progress["initial_analysis_status"]="planned"
            write_json(progress_path,progress)
        if not _is_nonempty_file(output_analysis):
            _agent_turn(
                prompt=(
                    "Act as the original ASPIRE EvoSearch Actor. Read inputs/ and "
                    "development-only evidence/. Analyze the task, Fix policy, Fix findings, "
                    "observed geometry, failure stages, unresolved hypotheses, forbidden "
                    "shortcuts, and candidate strategy families. Write only "
                    "outputs/task_analysis.md. Do not create candidates yet."
                ),
                role="evosearch-analysis", report_stage="evosearch-analysis:initial",
                log=development/"evosearch-actor.log",
                workspace=workspace, model=model, manifest=manifest, env=env,
                entry=entry, state=state, state_path=state_path,
            )
        _copy_agent_file(output_analysis, task_analysis)
        progress.update({
            "initial_analysis_status":"complete",
            "initial_analysis_sha256":digest(task_analysis),
        })
        write_json(progress_path,progress)
    elif _expected_evosearch_analysis_sha256(progress) != digest(task_analysis):
        raise RuntimeError("EvoSearch task analysis changed during resume")

    summaries: list[tuple[int, dict[str, Any]]] = []
    stop_reason = "max_iterations"
    for iteration in range(manifest.experiment["max_iterations"]):
        iteration_dir = iterations_root/f"iter_{iteration:02d}"
        iteration_state=progress["iterations"].setdefault(str(iteration),{})
        iteration_complete = False
        if iteration_dir.is_dir():
            try:
                _validate_generated_iteration(
                    iteration_dir,
                    iteration=iteration,
                    expected_count=int(manifest.experiment["candidates"]),
                    fix_policy=fix_policy,
                    allowed_tool_names=allowed_tool_names,
                )
                iteration_complete = True
            except (OSError, RuntimeError, ValueError, SyntaxError, json.JSONDecodeError):
                iteration_complete = False
        if not iteration_complete:
            _sync_evosearch_evidence(td, workspace, include_media=True)
            staging = outputs/f"iter_{iteration:02d}"
            if not staging.exists() and iteration_dir.is_dir():
                # A crash during copytree may leave a partial immutable
                # iteration directory. Reattach its surviving files to the
                # mutable staging area and finish the same population.
                shutil.copytree(iteration_dir, staging)
            if iteration_state.get("generation_status")!="planned":
                iteration_state["generation_status"]="planned"
                write_json(progress_path,progress)
            candidate_names = _candidate_names(int(manifest.experiment["candidates"]))
            parent_rule = (
                "candidate_A must copy evidence/handoff/fix_code.py byte-for-byte and "
                "use parent fix_code.py."
                if iteration == 0
                else "Every parent must name a top survivor as candidate_X@iter_NN."
            )
            # ASPIRE plans the complete population in one Actor turn so the
            # hypotheses are deliberately diverse and mutually informed. A
            # provider timeout or output stop may leave a partial population;
            # continue the same session until the single population is closed.
            staging.mkdir(parents=True, exist_ok=True)
            generation_error: Exception | None = None
            no_progress_turns = 0
            for continuation in range(_EVOSEARCH_POPULATION_TURN_LIMIT):
                _ensure_verbatim_fix_candidate(
                    staging, iteration=iteration, fix_policy=fix_policy, create=False
                )
                complete = [
                    name for name in candidate_names
                    if _candidate_artifact_complete(
                        staging,
                        name,
                        iteration=iteration,
                        fix_policy=fix_policy,
                        allowed_tool_names=allowed_tool_names,
                    )
                ]
                missing = [name for name in candidate_names if name not in complete]
                if not missing:
                    break
                stage_record = entry.get("report_stage_deadlines", {}).get(
                    f"evosearch-generation:iter-{iteration:02d}", {})
                if (stage_record and stage_record.get("recovery_extension", {}).get("status") != "pending"
                        and time.time() >= min(stage_record["deadline_epoch"],
                                              stage_record.get("correction_deadline_epoch", float("inf")))):
                    iteration_state.update(status="blocked", blocked_reason="generation_stage_deadline",
                                           missing_candidates=missing)
                    write_json(progress_path, progress)
                    raise RuntimeError(f"EvoSearch generation stage deadline exhausted; missing={missing}")
                complete_before = set(complete)
                correction = ""
                invalid_existing = [
                    name for name in candidate_names
                    if (staging / name).is_dir() and name in missing
                ]
                if invalid_existing:
                    artifact_error = _candidate_artifact_error(
                        staging, invalid_existing[0], iteration=iteration,
                        fix_policy=fix_policy, allowed_tool_names=allowed_tool_names,
                    )
                    correction = (
                        " Existing candidate validation failed with: "
                        f"{artifact_error}. "
                        "Inspect and repair that artifact in place."
                    )
                if generation_error is not None:
                    correction += (
                        f" The previous continuation ended with {generation_error}. "
                        "Keep the same population plan, inspect all existing candidate "
                        "directories, and complete only missing or invalid artifacts."
                    )
                recovery_target = missing if continuation == 0 else missing[:1]
                recovery_instruction = (
                    "Plan and generate the complete population in this turn."
                    if continuation == 0
                    else (
                        "This is an artifact-recovery turn. Use the workspace write "
                        "tools immediately and create or repair only "
                        f"{recovery_target[0]}; do not send a progress update and do "
                        "not finish the turn until its two required files validate."
                    )
                )
                try:
                    _agent_turn(
                        prompt=(
                            f"Act as the ASPIRE EvoSearch Actor for iteration {iteration}. "
                            f"Plan the population, then Generate exactly {len(candidate_names)} "
                            f"candidates ({', '.join(candidate_names)}) as one complete, diverse "
                            f"population under outputs/iter_{iteration:02d}/ in this invocation/session. "
                            "Candidates must be generated as one related population with distinct "
                            "strategy families, not as independent requests. Read task analysis, "
                            "Fix findings, the handoff policy, and public Tool API first; raw native "
                            "traces are only needed when analysis leaves a question unresolved. "
                            "The Controller enforces candidate_A as an immutable byte-for-byte "
                            "Fix baseline. Existing valid candidate directories are immutable. Complete any "
                            f"currently missing or invalid candidates: {', '.join(recovery_target)}. "
                            f"{recovery_instruction} Each "
                            "candidate directory must contain executable code.py and "
                            "candidate-manifest.json with schema_version, candidate, iteration, "
                            "parent, hypothesis, and primary_change. The candidate field must "
                            f"exactly equal its directory name. {parent_rule} Use only the public "
                            "Tool API and do not evaluate candidates yourself. "
                            f"{POLICY_RUNTIME_INSTRUCTIONS}{correction}"
                        ),
                        role="evosearch-generation",
                        report_stage=f"evosearch-generation:iter-{iteration:02d}",
                        log=development/"evosearch-actor.log",
                        workspace=workspace, model=model, manifest=manifest, env=env,
                        entry=entry, state=state, state_path=state_path,
                    )
                    _ensure_verbatim_fix_candidate(
                        staging, iteration=iteration, fix_policy=fix_policy
                    )
                except Exception as exc:
                    generation_error = exc
                    latest = sorted(
                        (development / "agent-invocations" / "evosearch-generation").glob(
                            "turn_*/invocation.json"
                        )
                    )
                    if not latest:
                        raise
                    try:
                        invocation_payload = json.loads(
                            latest[-1].read_text(encoding="utf-8")
                        )
                    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                        raise
                    result_payload = invocation_payload.get("agent_result") or {}
                    if invocation_payload.get("status") not in {"budget_exceeded", "failed"}:
                        raise
                    if not _is_recoverable_evosearch_generation_result(
                        result_payload
                    ):
                        raise
                    entry.setdefault("agent_recoveries", []).append({
                        "type": "recoverable_agent_interruption",
                        "role": "evosearch-generation",
                        "iteration": iteration,
                        "detail": str(exc),
                        "recorded_at": now(),
                    })
                    write_json(state_path, state)
                    continue
                complete_after = {
                    name for name in candidate_names
                    if _candidate_artifact_complete(
                        staging,
                        name,
                        iteration=iteration,
                        fix_policy=fix_policy,
                        allowed_tool_names=allowed_tool_names,
                    )
                }
                if complete_after > complete_before:
                    no_progress_turns = 0
                else:
                    no_progress_turns += 1
                if (
                    no_progress_turns
                    >= _EVOSEARCH_NO_PROGRESS_SESSION_ROTATION
                ):
                    # Some Responses-compatible providers end a turn after a
                    # commentary-only message. Continuing that same thread can
                    # repeat the stale workspace view forever. Keep every raw
                    # invocation, but rotate only the CLI conversation while
                    # preserving the task workspace and completed candidates.
                    rotation_action = _handle_generation_no_progress(entry, env)
                    entry.setdefault("agent_recoveries", []).append({
                        "type": "evosearch_population_no_progress",
                        "role": "evosearch-generation",
                        "iteration": iteration,
                        "missing": sorted(set(candidate_names) - complete_after),
                        "action": rotation_action,
                        "recorded_at": now(),
                    })
                    write_json(state_path, state)
                    no_progress_turns = 0
                # A successful continuation supersedes only the prior
                # recoverable interruption; its invocation remains on disk.
                if continuation:
                    _supersede_agent_generation_failures(
                        development / "evosearch-actor.log",
                        "evosearch-generation",
                        int(entry.get("agent_sessions", {}).get("evosearch-generation", {}).get("turns", 0)),
                    )
                generation_error = None
                if complete_after == set(candidate_names):
                    break  # The last permitted turn may have completed the population.
                missing = sorted(set(candidate_names) - complete_after)
            else:
                raise RuntimeError(
                    "EvoSearch Actor did not complete the full candidate population "
                    f"after {_EVOSEARCH_POPULATION_TURN_LIMIT} progress-aware "
                    f"recovery turns; missing={missing}"
                )
            _validate_generated_iteration(
                staging, iteration=iteration,
                expected_count=manifest.experiment["candidates"],
                fix_policy=fix_policy,
                allowed_tool_names=allowed_tool_names,
            )
            current_generation_turn = int(
                entry.get("agent_sessions", {}).get(
                    "evosearch-generation", {}
                ).get("turns", 0)
            )
            _accept_agent_generation_artifacts(
                development / "evosearch-actor.log",
                "evosearch-generation",
                current_generation_turn,
            )
            if iteration_dir.exists():
                shutil.rmtree(iteration_dir)
            shutil.copytree(staging, iteration_dir)
            iteration_state["generation_status"]="complete"
            write_json(progress_path,progress)
        records = _validate_generated_iteration(
            iteration_dir, iteration=iteration,
            expected_count=manifest.experiment["candidates"],
            fix_policy=fix_policy,
            allowed_tool_names=allowed_tool_names,
        )
        _accept_agent_generation_artifacts(
            development / "evosearch-actor.log",
            "evosearch-generation",
            int(entry.get("agent_sessions", {}).get(
                "evosearch-generation", {}
            ).get("turns", 0)),
        )
        summary = _evaluate_evo_iteration(args, manifest, task, iteration_dir, env)
        iteration_manifest=iteration_dir/"iteration-manifest.json"
        iteration_record={
            "schema_version": 1,
            "iteration": iteration,
            "development_ids": list(task.development),
            "candidates": records,
            "summary_sha256": digest(iteration_dir/"iter_summary.json"),
        }
        if iteration_manifest.is_file():
            prior_iteration=json.loads(iteration_manifest.read_text())
            if any(prior_iteration.get(key)!=value for key,value in iteration_record.items()):
                raise RuntimeError(f"EvoSearch iteration {iteration} manifest changed during resume")
        else:
            write_json(iteration_manifest,{**iteration_record,"completed_at":now()})
        iteration_state.update({
            "evaluation_status":"complete",
            "summary_sha256":digest(iteration_dir/"iter_summary.json"),
        })
        write_json(progress_path,progress)
        summaries.append((iteration, summary))
        if iteration_state.get("diagnosis_status")=="complete":
            # task_analysis.md is cumulative and is intentionally replaced by
            # each later iteration's diagnosis.  The resume entry check above
            # validates it against the latest completed diagnosis; comparing
            # that current file with every historical iteration hash makes a
            # valid multi-iteration resume fail at iter_00.
            pass
        else:
            _sync_evosearch_evidence(td, workspace, include_media=True)
            output_analysis = outputs/"task_analysis.md"
            replay_request = outputs/f"replay_requests_iter_{iteration:02d}.json"
            if iteration_state.get("diagnosis_status")!="planned":
                shutil.copy2(task_analysis, output_analysis)
                replay_request.unlink(missing_ok=True)
                iteration_state.update({
                    "diagnosis_status":"planned",
                    "analysis_input_sha256":digest(task_analysis),
                })
                write_json(progress_path,progress)
            input_hash=iteration_state["analysis_input_sha256"]
            aggregate_path=(
                f"evidence/native/iterations/iter_{iteration:02d}/iter_summary.json"
            )
            candidate_result_glob=(
                f"evidence/native/iterations/iter_{iteration:02d}/"
                "candidate_*/candidate_result.json"
            )
            for diagnosis_attempt in range(2):
                if _is_nonempty_file(output_analysis) and digest(output_analysis)!=input_hash:
                    break
                correction = (
                    " Your previous diagnosis turn did not modify outputs/task_analysis.md."
                    if diagnosis_attempt else ""
                )
                _agent_turn(
                    prompt=(
                        f"Diagnose completed EvoSearch iteration {iteration} from evidence/. "
                        f"The completed authoritative aggregate exists at {aggregate_path}; "
                        f"read it first. Per-candidate results exist at {candidate_result_glob}, "
                        "with native traces below each candidate's evaluation_attempts/. Do not "
                        "look for Evo candidates under evidence/native/seed_*/attempts; those are "
                        "Fix replays. "
                        "Append its full leaderboard, per-candidate hypothesis verdicts, failure "
                        "clusters, successful mechanisms, top three survivors across all rounds, "
                        "eliminated approaches, and open questions to outputs/task_analysis.md. "
                        "If structured evidence leaves a concrete visual question unresolved, "
                        f"optionally write outputs/replay_requests_iter_{iteration:02d}.json as "
                        "JSON with schema_version=1 and a requests list. Each request must contain "
                        "candidate, integer development seed, and reason. Request at most four "
                        "informative candidate/seed pairs in ONE complete batch; the controller "
                        "will freeze this list and execute it concurrently. No later additions "
                        "or second replay batch are allowed. Do not request routine replays. "
                        "Do not create or change candidate code in this turn. Do not ask for "
                        "confirmation; edit the output file using the available evidence."
                        f"{correction}"
                    ),
                    role="evosearch-analysis",
                    report_stage=f"evosearch-analysis:iter-{iteration:02d}:initial",
                    log=development/"evosearch-actor.log",
                    workspace=workspace, model=model, manifest=manifest, env=env,
                    entry=entry, state=state, state_path=state_path,
                )
            if not _is_nonempty_file(output_analysis) or digest(output_analysis)==input_hash:
                raise RuntimeError(f"EvoSearch iteration {iteration} diagnosis was not appended")
            _copy_agent_file(output_analysis, task_analysis)
            try:
                replay_records = _run_requested_evosearch_replays(
                    args=args,
                    manifest=manifest,
                    task=task,
                    td=td,
                    env=env,
                    iteration=iteration,
                    iteration_dir=iteration_dir,
                    request_path=replay_request,
                )
            except RuntimeError as replay_error:
                # Replay is optional diagnostic evidence.  A malformed Actor
                # request must remain visible but cannot block an otherwise
                # complete scored iteration or consume simulation retries.
                replay_records = []
                replay_error_record = {
                    "schema_version": 1,
                    "iteration": iteration,
                    "status": "ignored_invalid_optional_request",
                    "error": str(replay_error),
                    "request_file": replay_request.name,
                }
                write_json(
                    iteration_dir / "replay-request-error.json",
                    replay_error_record,
                )
                iteration_state["replay_request_error"] = replay_error_record
            if replay_records:
                _sync_evosearch_evidence(td, workspace, include_media=True)
                shutil.copy2(task_analysis, output_analysis)
                before_replay_analysis = digest(output_analysis)
                _agent_turn(
                    prompt=(
                        f"Continue the EvoSearch diagnosis for iteration {iteration}. "
                        "The controller completed your bounded replay requests. Inspect the "
                        "operation manifests and synchronized camera observations indexed by "
                        "the agent-evidence catalogs under evidence/native/iterations/. Update "
                        "outputs/task_analysis.md with only evidence-supported visual findings, "
                        "including which requested question each replay answered. Do not modify "
                        "candidate code and do not request another replay round."
                    ),
                    role="evosearch-analysis",
                    report_stage=f"evosearch-analysis:iter-{iteration:02d}:post-replay",
                    log=development/"evosearch-actor.log",
                    workspace=workspace,
                    model=model,
                    manifest=manifest,
                    env=env,
                    entry=entry,
                    state=state,
                    state_path=state_path,
                )
                if (
                    not _is_nonempty_file(output_analysis)
                    or digest(output_analysis) == before_replay_analysis
                ):
                    iteration_state["replay_analysis_status"] = "no_change"
                else:
                    _copy_agent_file(output_analysis, task_analysis)
                    iteration_state["replay_analysis_status"] = "complete"
                iteration_state["diagnostic_replays"] = replay_records
            iteration_state.update({
                "diagnosis_status":"complete",
                "analysis_sha256":digest(task_analysis),
            })
            write_json(progress_path,progress)
        best_rate = max(float(item["success_rate"]) for item in summary["candidates"])
        if (
            not bool(manifest.experiment.get("run_exact_iterations", False))
            and best_rate >= float(manifest.experiment["success_threshold"])
        ):
            stop_reason = "success_threshold"
            break

    ranked = []
    for iteration, summary in summaries:
        for candidate in summary["candidates"]:
            ranked.append((
                -float(candidate["success_rate"]),
                -float(candidate["average_reward"]),
                int(candidate["execution_error_count"]),
                str(candidate["candidate"]),
                iteration,
                candidate,
            ))
    ranked.sort()
    _, _, _, candidate_name, best_iteration, best = ranked[0]
    source = iterations_root/f"iter_{best_iteration:02d}"/candidate_name/"code.py"
    if best_policy.is_file() and best_policy.read_bytes()!=source.read_bytes():
        raise RuntimeError("existing EvoSearch best policy differs from selected candidate")
    if not best_policy.is_file(): shutil.copy2(source, best_policy)
    selection = {
        "schema_version": 1,
        "source_iteration": best_iteration,
        "source_candidate": candidate_name,
        "source_sha256": digest(source),
        "best_policy_sha256": digest(best_policy),
        "success_rate": best["success_rate"],
        "average_reward": best["average_reward"],
        "stopping_reason": stop_reason,
    }
    selection_path=development/"evosearch-selection.json"
    if selection_path.is_file():
        prior_selection = json.loads(selection_path.read_text(encoding="utf-8"))
        if prior_selection != selection:
            # Migrate selections written by the former mandatory all-seed
            # winner-video replay.  The scored winner is unchanged; only the
            # obsolete diagnostic pointer/hash is removed.
            legacy_selection = dict(prior_selection)
            legacy_selection.pop("diagnostic_replay", None)
            legacy_selection.pop("diagnostic_replay_sha256", None)
            if legacy_selection == selection:
                history = development / "evosearch-selection-history"
                history.mkdir(parents=True, exist_ok=True)
                write_json(
                    history
                    / (
                        "selection-before-selective-replay-migration-"
                        f"{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}.json"
                    ),
                    prior_selection,
                )
                write_json(selection_path, selection)
            else:
                raise RuntimeError("EvoSearch selection changed during resume")
    else:
        write_json(selection_path, selection)
    # Publish the same mode-invariant Agent Evidence for bulk and requested
    # development replays. Operator keyframes/videos remain outside the Agent
    # workspace and cannot change its inputs.
    _sync_evosearch_evidence(td, workspace, include_media=True)
    output_findings = outputs/"findings.md"
    if progress.get("findings_status")!="planned":
        output_findings.unlink(missing_ok=True)
        progress["findings_status"]="planned"
        write_json(progress_path,progress)
    if not _is_nonempty_file(output_findings):
        _agent_turn(
            prompt=(
                "Complete the EvoSearch development handoff using only evidence/. Write "
                "outputs/findings.md with every iteration leaderboard and stopping reason, "
                "winning hypothesis and evidence, differences from Fix, eliminated failures, "
                "limitations/counterexamples, reusable public-API patterns with exact "
                "workspace-relative evidence/ paths (at least one), and proposed skill "
                "targets or no promotion. Never cite validation/evaluation or absolute paths."
                + FINDINGS_CITATION_INSTRUCTIONS
            ),
            role="evosearch-findings", log=development/"evosearch-actor.log",
            workspace=workspace, model=model, manifest=manifest, env=env,
            entry=entry, state=state, state_path=state_path,
        )
    _copy_agent_file(output_findings, development/"findings.md")
    provenance_error: RuntimeError | None = None
    for correction_attempt in range(4):
        try:
            _write_findings_provenance(
                td, workspace, development/"findings.md", role="evosearch-findings"
            )
            provenance_error = None
            break
        except RuntimeError as exc:
            provenance_error = exc
        if correction_attempt == 3:
            break
        exact_examples = sorted(
            path.relative_to(workspace).as_posix()
            for path in (workspace / "evidence").rglob("iter_summary.json")
            if path.is_file()
        )
        _agent_turn(
            prompt=(
                "Rewrite outputs/findings.md so it passes the development provenance "
                "contract. Cite exact existing development-only files beginning with "
                "evidence/. Do not cite validation, evaluation, held-out, absolute, or "
                "controller paths. Never use placeholders such as iter_XX or seed_N. "
                f"Exact existing aggregate paths include: {exact_examples}. "
                f"The previous output failed with: {provenance_error}. This is correction "
                f"attempt {correction_attempt + 1} of 3."
                + FINDINGS_CITATION_INSTRUCTIONS
            ),
            role="evosearch-findings", log=development/"evosearch-actor.log",
            workspace=workspace, model=model, manifest=manifest, env=env,
            entry=entry, state=state, state_path=state_path,
        )
        _copy_agent_file(output_findings, development/"findings.md")
    if provenance_error is not None:
        raise provenance_error
    progress.update({
        "status":"complete",
        "findings_status":"complete",
        "selection_sha256":digest(selection_path),
        "findings_sha256":digest(development/"findings.md"),
        "completed_at":now(),
    })
    write_json(progress_path,progress)
    write_json(completed, {
        **selection,
        "status": "complete",
        "findings_sha256": digest(development/"findings.md"),
        "completed_at": now(),
    })

def _has_terminal_artifact(directory: Path) -> bool:
    if not directory.is_dir():
        return False
    return any(
        path.is_file() and path.stat().st_size > 0
        for path in directory.rglob("*")
        if path.name in TERMINAL_ARTIFACT_NAMES
    )

def _seed_has_terminal_artifact(seed_dir: Path, root: Path, seed: int) -> bool:
    """Accept success, failure, timeout, or infrastructure terminal evidence."""
    if _has_terminal_artifact(seed_dir): return True
    for candidate in root.rglob(f"*seed_{seed:02d}*"):
        if _has_terminal_artifact(candidate): return True
    # Native ASPIRE output uses trial_N directories; the controller's
    # manifest seed is mapped to that trial by the evaluator's instance_map.
    for candidate in root.rglob(f"trial_{seed}"):
        if candidate.is_dir() and any(
            (candidate / name).is_file() and (candidate / name).stat().st_size > 0
            for name in TERMINAL_ARTIFACT_NAMES
        ): return True
    for candidate in root.rglob(f"trial_{seed:02d}_*"):
        if candidate.is_dir() and any(
            (candidate / name).is_file() and (candidate / name).stat().st_size > 0
            for name in TERMINAL_ARTIFACT_NAMES
        ): return True
    return False

def fix_loop_development_gate(
    td: Path,
    task: CampaignTask,
    *,
    findings_roles: set[str] | None = None,
    findings_workspace: str = "reasoning/development",
    findings_file: Path | None = None,
    check_findings_provenance: bool = True,
) -> list[str]:
    issues=[]; d=td/"development"
    initial=d/"initial_code.py"; fix=d/"fix_code.py"
    findings = findings_file or d/"findings.md"
    if not _is_within(findings, d):
        return ["development findings path escapes development directory"]
    if not _is_nonempty_file(initial): issues.append("missing development/initial_code.py (P0 chain artifact)")
    if not _is_nonempty_file(findings): issues.append("missing or empty development/findings.md")
    if not _is_nonempty_file(fix): issues.append("missing development/fix_code.py")
    try:
        allowed_tool_names = _task_tool_names(task)
    except Exception as exc:
        allowed_tool_names = frozenset()
        issues.append(f"cannot resolve task Tool API for policy checks: {exc}")
    for policy, label in ((initial, "initial_code.py"), (fix, "fix_code.py")):
        if policy.is_file() and allowed_tool_names:
            try:
                _require_executable_policy(policy, allowed_tool_names)
            except Exception as exc:
                issues.append(f"{label} execution contract failed: {exc}")
    accepted_replays=[]
    fix_manifest=d/"fix-loop-manifest.json"
    strategy=None
    fix_payload: dict[str, Any] = {}
    if fix_manifest.is_file():
        try:
            fix_payload=json.loads(fix_manifest.read_text(encoding="utf-8"))
            strategy=fix_payload.get("strategy")
        except Exception:
            issues.append("invalid development/fix-loop-manifest.json")
    # Legacy campaigns recorded P0 only for the first seed.  Baseline-first
    # campaigns must prove that the exact same initial policy ran on every
    # development seed before any repair was generated.
    baseline_first_strategies = {
        "aspire-uniform-baseline-then-failed-seed-debug-v1",
        "aspire-uniform-baseline-then-batched-shared-debug-v1",
    }
    baseline_ids = (
        task.development if strategy in baseline_first_strategies
        else task.development[:1]
    )
    if fix_payload.get("stage0_exploration"):
        task_analysis = d/"task_analysis.md"
        exploration = d/"stage0_exploration.py"
        if not _is_nonempty_file(task_analysis):
            issues.append("missing development/task_analysis.md from Stage-0 exploration")
        if not exploration.is_file():
            issues.append("missing development/stage0_exploration.py")
        else:
            explored = _completed_replay(
                d/f"seed_{task.development[0]:02d}",
                purpose="stage0-exploration",
                policy_sha256=digest(exploration),
            )
            if explored is None or not explored[1].get("execution_success"):
                issues.append("Stage-0 scene exploration did not complete successfully")
        smoke_path = d/"fix-smoke-progress.json"
        try:
            smoke = json.loads(smoke_path.read_text(encoding="utf-8"))
        except Exception:
            smoke = {}
            issues.append("missing or invalid development/fix-smoke-progress.json")
        if smoke and not (
            smoke.get("status") == "complete"
            and smoke.get("seed") == task.development[0]
            and smoke.get("policy_sha256") == (digest(initial) if initial.is_file() else None)
            and (smoke.get("outcome") or {}).get("execution_success") is True
        ):
            issues.append("Stage-0 smoke did not complete with the final initial_code.py")
    if initial.is_file():
        for sid in baseline_ids:
            p0=_completed_replay(
                d/f"seed_{sid:02d}",
                purpose="p0-initial",
                policy_sha256=digest(initial),
            )
            if p0 is None:
                issues.append(
                    f"development seed {sid} has no uniform initial_code.py baseline replay"
                )
            else:
                accepted_replays.append((sid,p0[0],initial,f"P0 baseline seed {sid}"))
    for sid in task.development:
        if not _seed_has_terminal_artifact(d/f"seed_{sid:02d}",d,sid): issues.append(f"missing terminal development artifact for seed {sid}")
        if (
            fix.is_file()
            and strategy != "aspire-uniform-baseline-then-failed-seed-debug-v1"
        ):
            purpose = fix_payload.get("verification_purpose", f"final-verification-{digest(fix)}")
            if strategy == SHARED_FIX_STRATEGY and not (
                purpose == "p0-initial" or re.fullmatch(r"shared-round-0[1-3]", str(purpose))
            ):
                issues.append("invalid shared Fix verification purpose")
                continue
            if strategy != SHARED_FIX_STRATEGY:
                purpose = f"final-verification-{digest(fix)}"
            final=_completed_replay(
                d/f"seed_{sid:02d}",
                purpose=purpose,
                policy_sha256=digest(fix),
            )
            if final is None:
                issues.append(f"missing final fix_code.py verification for seed {sid}")
            else:
                accepted_replays.append((sid,final[0],fix,f"final Fix replay seed {sid}"))
    if check_findings_provenance:
        issues.extend(
            _findings_provenance_gate(
                td,
                findings,
                expected_roles=findings_roles or {"findings-analysis"},
                expected_workspace=findings_workspace,
            )
        )
    tool_hashes=set()
    for sid, attempt, policy, label in accepted_replays:
        attempt_record=json.loads((attempt/"attempt-manifest.json").read_text())
        if attempt_record.get("instance_id")!=sid or attempt_record.get("protocol")!=development_protocol(False):
            issues.append(f"{label}: attempt manifest partition mismatch")
        outcome = attempt_record.get("outcome") or {}
        if outcome.get("terminal_status") in POLICY_TERMINAL_STATUSES:
            terminal_path = Path(str(outcome.get("terminal_artifact") or ""))
            if not _is_within(terminal_path, attempt) or not terminal_path.is_file():
                issues.append(f"{label}: policy terminal artifact is missing")
            continue
        results=sorted(attempt.rglob("benchmark_results.json"))
        if len(results)!=1:
            issues.append(f"{label}: expected exactly one native benchmark result")
            continue
        native_issues,tool_hash=_native_run_gate(
            results[0].parent,attempt,(sid,),development_protocol(False),
            digest(policy),label,
        )
        issues.extend(native_issues)
        if tool_hash is not None: tool_hashes.add(tool_hash)
    if len(tool_hashes)>1: issues.append("development replays used different ToolSpec hashes")
    workspace_manifest=td/"reasoning/development/inputs/workspace-manifest.json"
    if workspace_manifest.is_file():
        try:
            expected_tool_hash=json.loads(workspace_manifest.read_text())["tool_schema_sha256"]
            if tool_hashes and tool_hashes!={expected_tool_hash}:
                issues.append("development ToolSpec hash differs from agent workspace")
        except Exception:
            issues.append("invalid development workspace ToolSpec manifest")
    return issues

def evosearch_development_gate(td: Path, task: CampaignTask, experiment: dict[str,Any]) -> list[str]:
    issues=fix_loop_development_gate(
        td,
        task,
        findings_roles={"findings-analysis", "evosearch-findings"},
        findings_workspace="reasoning/evosearch",
    ); d=td/"development"; iterations=d/"iterations"
    best=d/"evosearch_best_code.py"; fix=d/"fix_code.py"; selection=d/"evosearch-selection.json"
    if not (d/"task_analysis.md").is_file(): issues.append("missing development/task_analysis.md")
    if not best.is_file(): issues.append("missing development/evosearch_best_code.py")
    if not selection.is_file(): issues.append("missing development/evosearch-selection.json")
    if not iterations.is_dir(): issues.append("missing development/iterations/")
    expected_k=experiment.get("candidates")
    max_iterations=experiment.get("max_iterations")
    if expected_k is not None and (not isinstance(expected_k,int) or expected_k<=0): issues.append("invalid experiment.candidates")
    if max_iterations is not None and (not isinstance(max_iterations,int) or max_iterations<=0): issues.append("invalid experiment.max_iterations")
    run_exact_iterations = bool(experiment.get("run_exact_iterations", False))
    iteration_dirs=sorted(iterations.glob("iter_*")) if iterations.is_dir() else []
    if not iteration_dirs: issues.append("no complete EvoSearch iteration")
    for index, idir in enumerate(iteration_dirs):
        if idir.name != f"iter_{index:02d}":
            issues.append(f"non-contiguous EvoSearch iteration directory: {idir.name}")
        candidates=sorted(p for p in idir.glob("candidate_*") if p.is_dir())
        if expected_k is not None and len(candidates)!=expected_k: issues.append(f"{idir.name}: expected {expected_k} candidates, found {len(candidates)}")
        if not (idir/"iter_summary.json").is_file(): issues.append(f"{idir.name}: missing iter_summary.json")
        if not (idir/"iteration-manifest.json").is_file(): issues.append(f"{idir.name}: missing iteration-manifest.json")
        for c in candidates:
            if not (c/"code.py").is_file(): issues.append(f"{idir.name}/{c.name}: missing code.py")
            if not (c/"candidate-manifest.json").is_file(): issues.append(f"{idir.name}/{c.name}: missing candidate-manifest.json")
        if expected_k is not None and fix.is_file():
            try:
                _validate_generated_iteration(
                    idir, iteration=index, expected_count=expected_k,
                    fix_policy=fix,
                    allowed_tool_names=_task_tool_names(task),
                )
            except Exception as exc:
                issues.append(f"{idir.name}: {exc}")
        iteration_manifest=idir/"iteration-manifest.json"
        if iteration_manifest.is_file():
            try:
                iteration_record=json.loads(iteration_manifest.read_text())
                if iteration_record.get("iteration")!=index: issues.append(f"{idir.name}: iteration manifest index mismatch")
                if iteration_record.get("development_ids")!=list(task.development): issues.append(f"{idir.name}: iteration manifest development IDs mismatch")
                if not (idir/"iter_summary.json").is_file() or iteration_record.get("summary_sha256")!=digest(idir/"iter_summary.json"): issues.append(f"{idir.name}: iteration summary hash mismatch")
            except Exception as exc:
                issues.append(f"{idir.name}: invalid iteration manifest: {exc}")
        if expected_k is not None:
            issues.extend(validation_gate(
                idir,
                _candidate_names(expected_k),
                task.development,
                expected_protocol=development_protocol(True),
                workspace_manifest=td/"reasoning/development/inputs/workspace-manifest.json",
                allow_policy_terminal_trials=True,
            ))
    if max_iterations is not None and iterations.is_dir() and len(list(iterations.glob("iter_*")))>max_iterations: issues.append("development iterations exceed configured max_iterations")
    iteration_count = len(list(iterations.glob("iter_*"))) if iterations.is_dir() else 0
    if (
        run_exact_iterations
        and isinstance(max_iterations, int)
        and iteration_count != max_iterations
    ):
        issues.append(
            "development iterations do not equal configured max_iterations "
            f"({iteration_count} != {max_iterations})"
        )
    if selection.is_file() and best.is_file():
        try:
            selected=json.loads(selection.read_text(encoding="utf-8"))
            if selected.get("best_policy_sha256") != digest(best):
                issues.append("EvoSearch best policy hash does not match selection")
            source=iterations/f"iter_{int(selected['source_iteration']):02d}"/str(selected["source_candidate"])/"code.py"
            if not source.is_file() or source.read_bytes() != best.read_bytes():
                issues.append("EvoSearch best policy is not the selected candidate verbatim")
        except Exception as exc:
            issues.append(f"invalid EvoSearch selection: {exc}")
    return issues

def development_gate(td: Path, task: CampaignTask, manifest: CampaignManifest) -> list[str]:
    if bool(manifest.protocol.get("evolutionary_search",False)):
        issues=evosearch_development_gate(td,task,manifest.experiment)
    else:
        issues=fix_loop_development_gate(td,task)
    issues.extend(
        agent_invocation_gate(
            td,
            int(manifest.protocol.get("max_tokens", 20480)),
            role_budgets=agent_budgets(manifest),
        )
    )
    return issues

def run_promotion_review(
    args, manifest, task, root, td, library, env, entry, state, state_path
):
    """Record task promotion or defer wave-isolated findings to the Curator."""
    isolated_wave = str((getattr(manifest, "scheduler", None) or {}).get(
        "skill_sharing", ""
    )) == "isolated"
    def read_review(path: Path) -> dict[str, Any]:
        try:
            candidate = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise RuntimeError(f"invalid promotion-review.json: {exc}") from exc
        if (
            not isinstance(candidate, dict)
            or candidate.get("schema_version") != 1
            or candidate.get("task_id") != task.task_id
            or not isinstance(candidate.get("decisions"), list)
        ):
            raise RuntimeError("invalid promotion review schema")
        return candidate

    def validate_review(candidate: dict[str, Any], workspace: Path) -> None:
        """Validate decisions before starting the native promotion recorder."""
        for index, decision in enumerate(candidate["decisions"]):
            if (
                not isinstance(decision, dict)
                or decision.get("decision") not in {"promote", "reject"}
            ):
                raise RuntimeError(f"invalid promotion decision {index}")
            target = decision.get("target_skill")
            if target is not None and (
                not isinstance(target, str)
                or Path(target).is_absolute()
                or ".." in Path(target).parts
            ):
                raise RuntimeError(f"invalid promotion target in decision {index}")
            if decision["decision"] == "reject":
                continue
            content = decision.get("content")
            if not target or not isinstance(content, str) or not content.strip():
                raise RuntimeError(f"promotion decision {index} requires complete content")
            evidence = decision.get("evidence", [])
            if not isinstance(evidence, list) or not evidence:
                raise RuntimeError(
                    f"promotion decision {index} requires development evidence"
                )
            for value in evidence:
                if not isinstance(value, str) or Path(value).is_absolute():
                    raise RuntimeError(
                        f"promotion evidence paths must be workspace-relative: {value}"
                    )
                evidence_path = (workspace / value).resolve()
                if (
                    workspace.resolve() not in evidence_path.parents
                    or not evidence_path.is_file()
                ):
                    raise RuntimeError(f"invalid promotion evidence path: {value}")

    findings = td/"development"/"findings.md"
    review = td/"promotion-review.json"
    helper = LIFT2/"record_skill_promotion.py"
    recorder_root=root/"promotions"/"lift2"/"skill_promotions"
    completed_records=[]
    pending_records=[]
    for record_path in recorder_root.glob("*/record.json") if recorder_root.is_dir() else []:
        record_payload=json.loads(record_path.read_text(encoding="utf-8"))
        if record_payload.get("task")==task.task_id: completed_records.append(record_path)
    for begin_path in recorder_root.glob("*/begin.json") if recorder_root.is_dir() else []:
        if (begin_path.parent/"record.json").exists(): continue
        begin_payload=json.loads(begin_path.read_text(encoding="utf-8"))
        if begin_payload.get("task")==task.task_id: pending_records.append(begin_path)
    if len(completed_records)>1 or len(pending_records)>1:
        raise RuntimeError("multiple promotion recorder operations for one task")
    if completed_records:
        if not review.is_file(): raise RuntimeError("completed promotion is missing review JSON")
        completed_payload=read_review(review)
        write_json(
            root/"promotions"/"lift2"/task.task_id/"review-summary.json",
            completed_payload,
        )
        run_native(
            [sys.executable,str(helper),"--root",str(root),"verify",
             "--suite","lift2","--task",task.task_id],
            root/"promotions"/"lift2"/task.task_id/"verify.log",env,
            timeout_seconds=manifest.execution["timeout_seconds"],
        )
        return completed_payload
    if isolated_wave:
        # Tasks inside a wave must not independently author the shared skill
        # library.  Record an audited no-op here; the single campaign-long
        # Skill Curator consumes every task's findings after the wave barrier
        # and owns the only semantic update applied to the cumulative snapshot.
        payload = {
            "schema_version": 1,
            "task_id": task.task_id,
            "decisions": [],
            "disposition": "deferred_to_campaign_skill_curator",
        }
        write_json(review, payload)
        out = root / "promotions" / "lift2" / task.task_id
        out.mkdir(parents=True, exist_ok=True)
        write_json(out / "review-summary.json", payload)
        if not pending_records:
            run_native(
                [sys.executable, str(helper), "--root", str(root), "begin",
                 "--suite", "lift2", "--task", task.task_id],
                out / "begin.log", env,
                timeout_seconds=manifest.execution["timeout_seconds"],
            )
        run_native(
            [sys.executable, str(helper), "--root", str(root), "finish",
             "--suite", "lift2", "--task", task.task_id,
             "--reason", "Deferred to campaign-long Skill Curator at the wave barrier"],
            out / "finish.log", env,
            timeout_seconds=manifest.execution["timeout_seconds"],
        )
        run_native(
            [sys.executable, str(helper), "--root", str(root), "verify",
             "--suite", "lift2", "--task", task.task_id],
            out / "verify.log", env,
            timeout_seconds=manifest.execution["timeout_seconds"],
        )
        return payload
    workspace = td/"reasoning"/"promotion"
    prepare_task_agent_workspace(
        task_file=task.task_file,
        skill_library=library,
        workspace=workspace,
        instruction_type=str(manifest.protocol.get("instruction_type", "default")),
    )
    handoff = workspace/"evidence"/"handoff"
    handoff.mkdir(parents=True, exist_ok=True)
    shutil.copy2(findings, handoff/"findings.md")
    provenance = td/"development"/"findings-provenance.json"
    if provenance.is_file():
        shutil.copy2(provenance, handoff/"findings-provenance.json")
    shutil.copy2(td/"development"/"fix_code.py", handoff/"fix_code.py")
    evo = td/"development"/"evosearch_best_code.py"
    if evo.is_file():
        shutil.copy2(evo, handoff/"evosearch_best_code.py")
    publish_development_evidence(
        td/"development", workspace/"evidence"/"native", include_media=False
    )
    _seal_agent_evidence(workspace / "evidence")
    output_review = workspace/"outputs"/"promotion-review.json"
    prompt = f"""Act as the ASPIRE promotion reviewer for this one task. Read only inputs/ and evidence/. Review evidence/handoff/findings.md, the policy files, public API, current skill snapshot, and cited development evidence. Write JSON only to outputs/promotion-review.json. Schema: {{"schema_version":1,"task_id":"{task.task_id}","decisions":[{{"decision":"promote"|"reject","target_skill":"relative/path.md","content":"complete skill file content for promote, otherwise null","evidence":["workspace-relative development evidence paths"],"reason":"..."}}]}}. You own the semantic judgment and authored skill text. Promote only reusable public-API knowledge supported by development evidence; reject task-specific constants or unsupported claims. Do not inspect any path outside this workspace."""
    payload = None
    if review.is_file():
        try:
            payload = read_review(review)
            validate_review(payload, workspace)
        except RuntimeError:
            # A prior interrupted run may have copied a malformed Agent artifact.
            # Keep it in the invocation snapshot, but require the Agent to replace it.
            payload = None
    if payload is None:
        artifact_prompt = prompt
        completed_invocations = td / "agent-invocations" / "promotion-review"
        if completed_invocations.is_dir():
            for invocation_path in completed_invocations.glob("turn_*/invocation.json"):
                try:
                    invocation = json.loads(invocation_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                if invocation.get("status") == "complete":
                    artifact_prompt = (
                        "Your previous promotion-review turn completed without creating the "
                        "required artifact. Do not merely describe what you will do. Create "
                        "outputs/promotion-review.json now, using the exact schema and evidence "
                        "rules from the preceding request."
                    )
                    break
        last_artifact_error = "promotion-review.json is missing"
        for artifact_attempt in range(3):
            if output_review.is_file() and output_review.stat().st_size > 0:
                try:
                    payload = read_review(output_review)
                    validate_review(payload, workspace)
                except RuntimeError as exc:
                    payload = None
                    last_artifact_error = str(exc)
                    artifact_prompt = (
                        f"The existing outputs/promotion-review.json is invalid: {exc}. "
                        f"Replace it with valid JSON using exactly this schema: "
                        f'{{"schema_version":1,"task_id":"{task.task_id}",'
                        '"decisions":[{"decision":"promote"|"reject",'
                        '"target_skill":"relative/path.md","content":"complete skill '
                        'file content for promote, otherwise null","evidence":['
                        '"workspace-relative development evidence paths"],"reason":"..."}]}. '
                        "Do not use any other top-level fields or merely explain the correction."
                    )
                else:
                    break
            _agent_turn(
                prompt=artifact_prompt,
                role="promotion-review",
                log=td/"promotion-review.log",
                workspace=workspace,
                model=args.model or manifest.protocol["model"],
                manifest=manifest,
                env=env,
                entry=entry,
                state=state,
                state_path=state_path,
            )
            artifact_prompt = (
                "The required outputs/promotion-review.json is still missing. Create that "
                "file now with valid JSON matching the exact schema from the original request. "
                "Do not return a plan or explanation, and do not write anywhere else."
            )
        if payload is None and output_review.is_file():
            try:
                payload = read_review(output_review)
                validate_review(payload, workspace)
            except RuntimeError as exc:
                payload = None
                last_artifact_error = str(exc)
        if payload is None:
            raise RuntimeError(
                "promotion reviewer did not produce a valid artifact after 3 correction "
                f"turns: {last_artifact_error}"
            )
        _copy_agent_file(output_review, review)
    out = root/"promotions"/"lift2"/task.task_id
    out.mkdir(parents=True, exist_ok=True)
    if not pending_records:
        run_native(
            [sys.executable, str(helper), "--root", str(root), "begin",
             "--suite", "lift2", "--task", task.task_id],
            out/"begin.log", env,
            timeout_seconds=manifest.execution["timeout_seconds"],
        )
    for index, decision in enumerate(payload["decisions"]):
        if not isinstance(decision, dict) or decision.get("decision") not in {"promote", "reject"}:
            raise RuntimeError("invalid promotion decision")
        target = decision.get("target_skill")
        if target is not None and (not isinstance(target, str) or Path(target).is_absolute() or ".." in Path(target).parts):
            raise RuntimeError("invalid promotion target")
        decision_record_path=out/f"decision_{index:03d}.json"
        record = {
            "schema_version": 1,
            "task_id": task.task_id,
            "decision": decision["decision"],
            "target_skill": target,
            "evidence": decision.get("evidence", []),
            "reason": decision.get("reason", ""),
            "findings": str(findings),
            "recorded_at": now(),
        }
        if decision["decision"] == "promote":
            content = decision.get("content")
            if not target or not isinstance(content, str) or not content.strip():
                raise RuntimeError("promote requires target_skill and complete content")
            destination = (library/target).resolve()
            if library.resolve() not in destination.parents:
                raise RuntimeError("promotion escapes library")
            evidence_paths = []
            for value in decision.get("evidence", []):
                if not isinstance(value, str) or Path(value).is_absolute():
                    raise RuntimeError("promotion evidence paths must be workspace-relative")
                evidence_path = (workspace/value).resolve()
                if workspace.resolve() not in evidence_path.parents or not evidence_path.is_file():
                    raise RuntimeError(f"invalid promotion evidence path: {value}")
                evidence_paths.append(evidence_path)
            if not evidence_paths:
                raise RuntimeError("promote decision requires development evidence")
            content_sha256=hashlib.sha256(content.encode("utf-8")).hexdigest()
            before = digest(destination) if destination.is_file() else None
            if decision_record_path.is_file():
                prior=json.loads(decision_record_path.read_text(encoding="utf-8"))
                if prior.get("decision")!=decision["decision"] or prior.get("target_skill")!=target or prior.get("content_sha256")!=content_sha256:
                    raise RuntimeError(f"promotion decision {index} changed during resume")
                before=prior.get("before_sha256")
                if destination.is_file() and digest(destination)==content_sha256:
                    record={**prior,"status":"applied","after_sha256":content_sha256,"applied":True}
                    write_json(decision_record_path,record)
                    continue
                current=digest(destination) if destination.is_file() else None
                if current!=before:
                    raise RuntimeError(f"promotion target drift before decision {index}")
            before_copy = out/f"decision_{index:03d}"/"before"/target
            if destination.is_file():
                before_copy.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(destination, before_copy)
            record.update({
                "status":"applying","before_sha256":before,
                "content_sha256":content_sha256,
                "evidence_sha256":[digest(path) for path in evidence_paths],
            })
            write_json(decision_record_path,record)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(content, encoding="utf-8")
            record.update({
                "status":"applied",
                "after_sha256": digest(destination),
                "applied": True,
            })
        else:
            record.update({"status":"recorded","applied":False})
        write_json(decision_record_path, record)
    run_native(
        [sys.executable, str(helper), "--root", str(root), "finish",
         "--suite", "lift2", "--task", task.task_id,
         "--reason", "Coordinator review completed"],
        out/"finish.log", env,
        timeout_seconds=manifest.execution["timeout_seconds"],
    )
    run_native(
        [sys.executable, str(helper), "--root", str(root), "verify",
         "--suite", "lift2", "--task", task.task_id],
        out/"verify.log", env,
        timeout_seconds=manifest.execution["timeout_seconds"],
    )
    write_json(out/"review-summary.json", payload)
    return payload

def make_validation(args, manifest, task, root, td, env):
    v=td/"validation"; v.mkdir(parents=True,exist_ok=True)
    fix=td/"development"/"fix_code.py"; evo=td/"development"/"evosearch_best_code.py"
    expected=["candidate_fix"]
    sources={"candidate_fix":fix}
    if bool(manifest.protocol.get("evolutionary_search",False)):
        expected.append("candidate_evosearch"); sources["candidate_evosearch"]=evo
    idir=v/"candidates"
    for name in expected:
        source=sources[name]
        _require_python(source)
        c=idir/name; c.mkdir(parents=True,exist_ok=True); code=c/"code.py"
        if code.is_file() and code.read_bytes()!=source.read_bytes():
            raise RuntimeError(f"existing validation {name} differs from frozen source")
        if not code.is_file(): shutil.copy2(source,code)
        write_json(c/"candidate-manifest.json",{
            "schema_version":1,"candidate":name,"source":str(source),
            "source_sha256":digest(source),"code_sha256":digest(code),
        })
    protocol=validation_protocol(len(expected)>1)
    write_json(v/"validation-manifest.json",{
        "schema_version":1,"protocol":protocol,
        "instance_ids":list(task.validation),
        "candidates":{
            name:{"source":str(sources[name]),"sha256":digest(sources[name])}
            for name in expected
        },
    })
    summary=idir/"iter_summary.json"
    reusable = False
    if summary.is_file():
        try:
            payload = json.loads(summary.read_text(encoding="utf-8"))
            candidates = payload.get("candidates")
            reusable = (
                payload.get("protocol") == protocol
                and payload.get("instance_ids") == list(task.validation)
                and payload.get("candidate_count") == len(expected)
                and isinstance(candidates, list)
                and sorted(str(item.get("candidate")) for item in candidates)
                == sorted(expected)
                and all(
                    isinstance(item, dict)
                    and item.get("trial_count") == len(task.validation)
                    and not any(
                        trial.get("missing_result")
                        for trial in item.get("trials", [])
                    )
                    for item in candidates
                )
            )
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            reusable = False
    if not reusable:
        cmd=[sys.executable,str(LIFT2/"evaluate_candidates.py"),"--iteration-dir",str(idir),"--task-file",str(task.task_file),"--instance-ids",*[str(x) for x in task.validation],"--service-config",str(Path(args.service_config).resolve()),*( [] if task.seed_file is None else ["--seed-file",str(task.seed_file)] ),"--protocol",protocol,"--expected-candidates",str(len(expected)),"--parallel-workers",str(_isaac_process_count(manifest)),"--gpu-ids",*[str(gpu) for gpu in manifest.execution["gpu_ids"]],"--evaluation-mode","fast","--no-record-video","--seed-timeout-seconds",str(_seed_timeout_seconds(manifest)),"--resume","--headless"]
        timeout=manifest.execution["timeout_seconds"]*len(expected)*len(task.validation)
        run_native_with_retries(
            cmd,
            v/"validation.log",
            env,
            timeout_seconds=timeout,
            retries=int(manifest.execution.get("retries", 0)),
            journal=v/"validation-attempt.json",
            simulation=True,
        )
    return idir, expected

def snapshot_library(
    root: Path,
    task: CampaignTask,
    library: Path,
    *,
    next_task_id: str | None,
    tool_schema_sha256: str,
    initial_parent: dict[str, Any] | None = None,
) -> tuple[Path, str]:
    """Persist an immutable, numbered cross-task library snapshot."""
    snapshots = root / "skill-library" / "snapshots"
    snapshots.mkdir(parents=True, exist_ok=True)
    existing = sorted(
        path for path in snapshots.glob("library_*")
        if path.is_dir() and not path.name.endswith(".tmp")
    )
    completed_for_task=[]
    for path in existing:
        manifest_path=path/"snapshot-manifest.json"
        if not manifest_path.is_file():
            raise RuntimeError(f"incomplete published skill snapshot: {path}")
        payload=json.loads(manifest_path.read_text(encoding="utf-8"))
        if payload.get("source_task")==task.task_id:
            completed_for_task.append((path,payload))
    if len(completed_for_task)>1:
        raise RuntimeError(f"multiple skill snapshots for task {task.task_id}")
    current_hash=digest(library)
    if completed_for_task:
        destination,snapshot_manifest=completed_for_task[0]
        content_hash=snapshot_content_digest(destination)
        expected_parent_id = (
            existing[existing.index(destination)-1].name
            if existing.index(destination) > 0
            else (initial_parent or {}).get("snapshot_id")
        )
        expected_parent_hash = (
            json.loads(
                (existing[existing.index(destination)-1]/"snapshot-manifest.json").read_text()
            ).get("content_tree_sha256")
            if existing.index(destination) > 0
            else (initial_parent or {}).get("content_tree_sha256")
        )
        if content_hash!=snapshot_manifest.get("content_tree_sha256") or current_hash!=content_hash:
            raise RuntimeError(f"skill snapshot content drift for task {task.task_id}")
        if snapshot_manifest.get("next_task")!=next_task_id or snapshot_manifest.get("tool_schema_sha256")!=tool_schema_sha256:
            raise RuntimeError(f"skill snapshot handoff contract drift for task {task.task_id}")
        if (
            snapshot_manifest.get("parent_snapshot_id") != expected_parent_id
            or snapshot_manifest.get("parent_content_sha256") != expected_parent_hash
        ):
            raise RuntimeError(f"skill snapshot parent contract drift for task {task.task_id}")
        write_json(root/"skill-library"/f"handoff_{task.task_id}.json", {
            **snapshot_manifest,"snapshot_path":str(destination),
        })
        return destination,content_hash
    destination = snapshots / f"library_{len(existing)+1:03d}"
    staging=destination.with_name(destination.name+".tmp")
    if staging.exists():
        for path in staging.rglob("*"):
            path.chmod(0o755 if path.is_dir() else 0o644)
        staging.chmod(0o755)
        shutil.rmtree(staging)
    shutil.copytree(library, staging)
    content_hash = digest(staging)
    parent = existing[-1] if existing else None
    parent_manifest = None
    if parent is not None and (parent/"snapshot-manifest.json").is_file():
        parent_manifest = json.loads((parent/"snapshot-manifest.json").read_text())
    parent_snapshot_id = (
        parent.name if parent else (initial_parent or {}).get("snapshot_id")
    )
    parent_content_sha256 = (
        parent_manifest.get("content_tree_sha256")
        if parent_manifest
        else (initial_parent or {}).get("content_tree_sha256")
    )
    promotion_summary = root/"promotions"/"lift2"/task.task_id/"review-summary.json"
    frozen_manifest = root/"tasks"/task.task_id/"frozen"/"frozen-manifest.json"
    snapshot_manifest = {
        "schema_version": 1,
        "snapshot_id": destination.name,
        "parent_snapshot_id": parent_snapshot_id,
        "parent_content_sha256": parent_content_sha256,
        "source_task": task.task_id,
        "next_task": next_task_id,
        "content_tree_sha256": content_hash,
        "tool_schema_sha256": tool_schema_sha256,
        "promotion_review_sha256": digest(promotion_summary) if promotion_summary.is_file() else None,
        "frozen_contract_sha256": digest(frozen_manifest) if frozen_manifest.is_file() else None,
        "created_at": now(),
    }
    write_json(staging/"snapshot-manifest.json", snapshot_manifest)
    for path in staging.rglob("*"):
        path.chmod(0o555 if path.is_dir() else 0o444)
    staging.chmod(0o555)
    staging.replace(destination)
    write_json(root/"skill-library"/f"handoff_{task.task_id}.json", {
        **snapshot_manifest, "snapshot_path": str(destination),
    })
    return destination, content_hash

def freeze_library(args, manifest, task, root, td, library, env):
    """Use the native ASPIRE freeze helper and record immutable contract inputs."""
    destination=td/"frozen"/"skill-library"; manifest_out=td/"frozen"/"frozen-manifest.json"
    contract=[root/"protocol-manifest.json", Path(args.service_config).resolve(), PROJECT_ROOT/"configs/agent_tools/contracts/lift2_tool_contract.json", task.task_file, *( [task.scene_usd] if task.scene_usd else [] ), *( [task.seed_file] if task.seed_file else [] ), td/"development"/"initial_code.py", td/"development"/"fix_code.py"]
    evo=td/"development"/"evosearch_best_code.py"
    if evo.is_file(): contract.append(evo)
    contract.extend([td/"development"/"findings.md", PROJECT_ROOT/"policies/ASPIRE/aspire/sim/.claude/lift2/evosearch/INSTRUCTIONS.md" if manifest.protocol.get("evolutionary_search",False) else PROJECT_ROOT/"policies/ASPIRE/aspire/sim/.claude/lift2/fix-loop/INSTRUCTIONS.md"])
    # Agent inputs and invocation telemetry are retained as raw provenance,
    # but they are operational records rather than executable policy inputs.
    # Some providers finalize token/status fields asynchronously, so treating
    # these JSON logs as immutable policy dependencies creates false drift.
    # Runtime source hashes belong to the campaign preflight/final provenance,
    # not to the frozen policy contract.  Freezing the live controller and
    # evaluator files here makes a reliability fix indistinguishable from a
    # policy/task mutation and can strand otherwise complete experimental data.
    cmd=[sys.executable,str(LIFT2/"freeze_snapshot.py"),"--source",str(library),"--destination",str(destination),"--manifest",str(manifest_out),"--contract-input",*[str(x) for x in contract],"--metadata",f"task_id={task.task_id}","--metadata",f"model={manifest.protocol.get('model','gpt-5.5')}"]
    run_native(
        cmd,td/"frozen"/"freeze.log",env,
        timeout_seconds=manifest.execution["timeout_seconds"],
    )
    return json.loads(manifest_out.read_text())

def _is_nonempty_file(path: Path) -> bool:
    return path.is_file() and path.stat().st_size > 0

def _is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


_FINDINGS_EVIDENCE_REF = re.compile(
    r"(?<![A-Za-z0-9_.-])evidence/[A-Za-z0-9_.\-/]+"
)
_FINDINGS_ABSOLUTE_REF = re.compile(r"(?<![A-Za-z0-9_.-])/(?:home|tmp|mnt|workspace)/")
_FINDINGS_FORBIDDEN_PATH = re.compile(
    r"(?<![A-Za-z0-9_.-])(?:validation|evaluation|held[-_ ]?out)(?:[/\\]|[A-Za-z0-9_.-]*\.(?:json|md|txt|py))",
    re.IGNORECASE,
)


def _findings_has_forbidden_path(text: str) -> bool:
    # A negative scope statement is prose, not a citation to a directory.
    # Exempt only these complete statements: actual paths, even inside other
    # negative statements, must still be rejected by the provenance gate.
    text = re.sub(
        r"\bNo\s+validation/evaluation(?:"
        r"(?: or controller(?:-absolute)?)? paths are\s+cited\."
        r"| evidence is\s+cited(?: here)?[.;])",
        "",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"\bNo\s+validation/evaluation\s+artifacts are\s+cited\.",
        "",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"\bNo\s+held-out/evaluation data exists in this workspace; all claims are development-only\.",
        "",
        text,
        flags=re.IGNORECASE,
    )
    return _FINDINGS_FORBIDDEN_PATH.search(text) is not None


def _findings_references(text: str, *, workspace: Path | None = None) -> list[str]:
    """Return exact evidence-file citations, ignoring prose directory ranges.

    Models naturally write phrases such as ``evidence/seed_01 … seed_08``.
    Those are useful scope descriptions but are not file citations.  The
    provenance contract remains strict: it records and verifies the concrete
    files cited elsewhere in the document.
    """
    if workspace is not None:
        # A wrapped extension is unambiguous only when the joined file exists.
        def join_extension(match):
            value = match.group(1) + match.group(2)
            target = (workspace / value).resolve()
            return value if _is_within(target, workspace) and target.is_file() else match.group(0)
        text = re.sub(r"(evidence/[A-Za-z0-9_./-]+\.)\n\s*(json|md|txt|jsonl)\b",
                      join_extension, text)
    references: list[str] = []
    for match in _FINDINGS_EVIDENCE_REF.finditer(text):
        value = match.group(0).rstrip(".,:;`)]}>")
        correction = re.match(
            r"\s+is not a\s+path\s*[—-]\s*correct aggregate is\s+(evidence/[A-Za-z0-9_./-]+)",
            text[match.end():],
        )
        if workspace is not None and correction:
            replacement = (workspace / correction.group(1).rstrip(".,:;" )).resolve()
            if _is_within(replacement, workspace) and replacement.is_file():
                continue  # The later, explicitly corrected citation is still validated.
        # Brace/glob ranges are prose shorthand (for example seed_000{1..8}),
        # not a claim that the truncated prefix itself is an evidence file.
        if match.end() < len(text) and text[match.end()] in "{[*?":
            continue
        # Keep prompt/documentation examples such as seed_0N and attempt_00M
        # out of the provenance set; they are not claimed runtime artifacts.
        if re.search(r"(?:seed_|attempt_)[0-9]*[A-Z]", value):
            continue
        # Globs such as ``evidence/seed_*/attempts/...`` are prose ranges, not
        # exact file citations.  The citation regex stops at ``*`` and would
        # otherwise misclassify the truncated ``evidence/seed_`` as a path.
        if any(
            part in {"seed_", "attempt_", "candidate_"}
            for part in Path(value).parts
        ):
            continue
        if workspace is not None:
            resolved = (workspace / value).resolve()
            if _is_within(resolved, workspace) and resolved.is_dir():
                continue
        if value not in references:
            references.append(value)
    return references


def _findings_content_issues(text, role, *, require_sections=True):
    issues = []
    # Reject unfinished declarations, not discussions of placeholders in code.
    if re.search(r"(?im)^\s*#.*\bdraft\b|^\s*(?:[-*]\s*)?[(\[]?\s*(?:placeholder\b|TODO\b|TBD\b|待补充|待完善)", text):
        issues.append("findings contains draft/placeholder content")
    sections = list(re.finditer(r"(?m)^##\s+(.+)$", text))
    for index, match in enumerate(sections):
        end = sections[index + 1].start() if index + 1 < len(sections) else len(text)
        body = re.sub(r"(?m)^#+.*$", "", text[match.end():end])
        if not re.search(r"[A-Za-z0-9\u4e00-\u9fff]", body):
            issues.append(f"empty findings section: {match.group(1)}")
    if require_sections:
        headings = "\n".join(match.group(1).lower() for match in sections)
        required = ([r"leaderboard|iteration.*result", r"stopping", r"winning|winner", r"differences.*fix",
                     r"eliminated|retired"] if role == "evosearch-findings" else
                    [r"root cause", r"revision", r"cross.instance"])
        required += [r"limitation|counterexample", r"reusable|public.api", r"skill|promotion"]
        for pattern in required:
            if not re.search(pattern, headings):
                issues.append(f"missing required findings section: {pattern}")
    return issues


def _write_findings_provenance(
    td: Path,
    workspace: Path,
    findings: Path,
    *,
    role: str,
) -> Path | None:
    """Record exactly which development evidence a findings document used."""
    if not _is_nonempty_file(findings):
        raise RuntimeError("cannot record provenance for an empty findings document")
    evidence = workspace / "evidence"
    if not evidence.is_dir():
        # Unit fixtures that bypass native replay do not have evidence. Real
        # campaign runs always materialize it and are checked strictly below.
        return None  # type: ignore[return-value]
    invocation_roots = (
        td / "development" / "agent-invocations" / role,
        td / "agent-invocations" / role,
    )
    invocations = [
        path.relative_to(td).as_posix()
        for invocation_root in invocation_roots
        for path in sorted(invocation_root.glob("turn_*/invocation.json"))
        if path.is_file()
    ]
    if not invocations:
        # Native-only unit fixtures do not run a findings Agent. Real campaign
        # findings always have a recorded invocation and remain strict.
        return None  # type: ignore[return-value]
    text = findings.read_text(encoding="utf-8")
    content_issues = _findings_content_issues(text, role, require_sections=any(
        (td / "development" / name).is_file()
        for name in ("fix-loop-progress.json", "evosearch-progress.json")))
    if content_issues:
        raise RuntimeError("; ".join(content_issues))
    if _FINDINGS_ABSOLUTE_REF.search(text):
        raise RuntimeError("findings contains an absolute artifact path")
    if _findings_has_forbidden_path(text):
        raise RuntimeError("findings references validation/evaluation evidence")
    references = _findings_references(text, workspace=workspace)
    if not references:
        raise RuntimeError("findings must cite at least one development evidence path")
    cited: list[dict[str, str]] = []
    for relative in references:
        if any(part.lower() in {"validation", "evaluation", "held-out", "heldout"}
               for part in Path(relative).parts):
            raise RuntimeError(f"findings references forbidden evidence path: {relative}")
        path = (workspace / relative).resolve()
        if not _is_within(path, workspace) or not path.is_file():
            raise RuntimeError(f"findings cites missing workspace evidence: {relative}")
        cited.append({"path": relative, "sha256": digest(path)})
    workspace_manifest = workspace / "inputs" / "workspace-manifest.json"
    if not workspace_manifest.is_file():
        raise RuntimeError("findings provenance is missing workspace-manifest.json")
    payload = {
        "schema_version": 1,
        "phase": "development",
        "role": role,
        "findings_sha256": digest(findings),
        "workspace": workspace.relative_to(td).as_posix(),
        "workspace_manifest_sha256": digest(workspace_manifest),
        "development_evidence_tree_sha256": digest(evidence),
        "cited_evidence": cited,
        "generation_invocations": invocations,
        "created_at": now(),
    }
    output = td / "development" / "findings-provenance.json"
    write_json(output, payload)
    return output


def _findings_provenance_gate(
    td: Path,
    findings: Path,
    *,
    expected_roles: set[str],
    expected_workspace: str,
) -> list[str]:
    issues: list[str] = []
    provenance = td / "development" / "findings-provenance.json"
    if not provenance.is_file():
        if not (td / expected_workspace / "evidence").is_dir():
            return []
        return ["missing development/findings-provenance.json"]
    try:
        payload = json.loads(provenance.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"invalid findings provenance: {exc}"]
    if payload.get("schema_version") != 1 or payload.get("phase") != "development":
        issues.append("findings provenance schema/phase mismatch")
    if payload.get("role") not in expected_roles:
        issues.append("findings provenance role mismatch")
    if payload.get("findings_sha256") != digest(findings):
        issues.append("findings provenance hash mismatch")
    if payload.get("workspace") != expected_workspace:
        issues.append("findings provenance workspace mismatch")
    workspace_value = payload.get("workspace")
    workspace = (td / str(workspace_value)).resolve()
    if not _is_within(workspace, td) or not workspace.is_dir():
        issues.append("findings provenance workspace escapes task directory")
        workspace = td / expected_workspace
    evidence = workspace / "evidence"
    workspace_manifest = workspace / "inputs" / "workspace-manifest.json"
    if not evidence.is_dir():
        issues.append("findings provenance evidence directory is missing")
    elif payload.get("development_evidence_tree_sha256") != digest(evidence):
        issues.append("development evidence changed after findings generation")
    if not workspace_manifest.is_file() or payload.get("workspace_manifest_sha256") != digest(workspace_manifest):
        issues.append("findings provenance workspace manifest mismatch")
    cited = payload.get("cited_evidence")
    if not isinstance(cited, list) or not cited:
        issues.append("findings provenance has no cited evidence")
        cited = []
    for item in cited:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            issues.append("findings provenance contains an invalid evidence record")
            continue
        relative = item["path"]
        path = (workspace / relative).resolve()
        if any(part.lower() in {"validation", "evaluation", "held-out", "heldout"}
               for part in Path(relative).parts):
            issues.append(f"findings provenance cites forbidden path: {relative}")
        if not _is_within(path, workspace) or not path.is_file():
            issues.append(f"findings provenance cites missing path: {relative}")
        elif item.get("sha256") != digest(path):
            issues.append(f"findings evidence hash mismatch: {relative}")
    try:
        text = findings.read_text(encoding="utf-8")
        issues.extend(_findings_content_issues(text, payload.get("role"), require_sections=any(
            (td / "development" / name).is_file()
            for name in ("fix-loop-progress.json", "evosearch-progress.json"))))
        if _FINDINGS_ABSOLUTE_REF.search(text) or _findings_has_forbidden_path(text):
            issues.append("findings text contains a forbidden validation/evaluation path")
        actual = _findings_references(text, workspace=workspace)
        declared = [item.get("path") for item in cited if isinstance(item, dict)]
        if sorted(set(actual)) != sorted(set(declared)):
            issues.append("findings evidence references do not match provenance")
    except Exception as exc:
        issues.append(f"cannot inspect findings text: {exc}")
    for relative in payload.get("generation_invocations", []):
        path = (td / str(relative)).resolve()
        if not _is_within(path, td) or not path.is_file():
            issues.append(f"findings provenance invocation is missing: {relative}")
    return issues

def _native_run_gate(
    run_root: Path,
    attempt_root: Path,
    instance_ids: tuple[int, ...],
    protocol: str,
    policy_sha256: str,
    label: str,
    *,
    require_runner_log: bool = True,
    allow_policy_terminal_trials: bool = False,
) -> tuple[list[str], str | None]:
    """Validate one native replay without trusting its aggregate summary."""
    issues: list[str] = []
    if require_runner_log and not _is_nonempty_file(attempt_root/"runner.log"):
        issues.append(f"{label}: missing runner stdout/stderr log")
    terminal_path = run_root / "terminal_status.json"
    if allow_policy_terminal_trials and terminal_path.is_file():
        try:
            terminal = json.loads(terminal_path.read_text(encoding="utf-8"))
            if terminal.get("status") not in POLICY_TERMINAL_STATUSES:
                issues.append(f"{label}: invalid policy terminal status")
        except Exception as exc:
            issues.append(f"{label}: invalid terminal_status.json: {exc}")
        return issues, None
    # Schema-v2 scenes are intentionally executed as isolated one-seed Isaac
    # processes.  Their aggregate contains the leaderboard-facing trial list;
    # the runtime manifests, traces and media remain in each seed root.
    aggregate_path = run_root / "benchmark_results.json"
    if aggregate_path.is_file():
        try:
            aggregate = json.loads(aggregate_path.read_text())
        except Exception:
            aggregate = {}
        if aggregate.get("isolated_schema_v2_replays") is True:
            roots = aggregate.get("isolated_seed_result_roots")
            if not isinstance(roots, list) or len(roots) != len(instance_ids):
                return [*issues, f"{label}: invalid isolated seed result roots"], None
            hashes: set[str] = set()
            for instance_id, raw_root in zip(instance_ids, roots):
                seed_root = Path(str(raw_root))
                if not _is_within(seed_root, attempt_root):
                    issues.append(f"{label}: isolated seed root escapes attempt")
                    continue
                seed_issues, seed_hash = _native_run_gate(
                    seed_root, attempt_root, (instance_id,), protocol,
                    policy_sha256, f"{label} instance {instance_id}",
                    require_runner_log=False,
                    allow_policy_terminal_trials=allow_policy_terminal_trials,
                )
                issues.extend(seed_issues)
                if seed_hash is not None:
                    hashes.add(seed_hash)
            trials = [
                trial for task in (aggregate.get("tasks") or {}).values()
                for trial in task.get("trials") or []
            ]
            if [trial.get("instance_id") for trial in trials] != list(instance_ids):
                issues.append(f"{label}: aggregate trial instance mapping mismatch")
            if len(hashes) > 1:
                issues.append(f"{label}: isolated seeds used different ToolSpec hashes")
            return issues, next(iter(hashes), None)
    required = (
        "benchmark_results.json",
        "instance_map.json",
        "agent_tool_manifest.json",
        "tool_contract_validation.json",
    )
    for name in required:
        if not _is_nonempty_file(run_root/name):
            issues.append(f"{label}: missing or empty native {name}")
    if issues:
        return issues, None
    try:
        result = json.loads((run_root/"benchmark_results.json").read_text())
    except Exception as exc:
        return [*issues, f"{label}: invalid benchmark_results.json: {exc}"], None
    trials: list[dict[str, Any]] = []
    for task_payload in (result.get("tasks") or {}).values():
        trials.extend(task_payload.get("trials") or [])
    # A policy may fail in the Python sandbox before its first Tool API call.
    # That run correctly has no tool trace.  Its non-zero sandbox return code,
    # trial summary, executed code and aggregate result are terminal evidence,
    # so it is a failed policy trial rather than damaged infrastructure.
    sandbox_failed_before_tools = bool(trials) and all(
        isinstance(trial.get("sandbox_rc"), int)
        and trial["sandbox_rc"] != 0
        for trial in trials
    )
    if (
        not _is_nonempty_file(run_root / "tool_trace.jsonl")
        and not sandbox_failed_before_tools
    ):
        issues.append(f"{label}: missing or empty native tool_trace.jsonl")
    if result.get("protocol") != protocol:
        issues.append(f"{label}: native protocol mismatch")
    if result.get("run_status") != "complete":
        issues.append(f"{label}: native run status is not complete")
    if result.get("requested_instance_ids") != list(instance_ids):
        issues.append(f"{label}: requested instance IDs mismatch")
    try:
        mapping = json.loads((run_root/"instance_map.json").read_text())
        expected_mapping = [
            {"trial": index, "instance_id": instance_id}
            for index, instance_id in enumerate(instance_ids, start=1)
        ]
        if mapping.get("configured_instance_ids") != list(instance_ids):
            issues.append(f"{label}: configured instance IDs mismatch")
        if mapping.get("trials") != expected_mapping:
            issues.append(f"{label}: native instance_map trial mapping mismatch")
    except Exception as exc:
        issues.append(f"{label}: invalid instance_map.json: {exc}")
    tool_hash = None
    try:
        tool_manifest = json.loads((run_root/"agent_tool_manifest.json").read_text())
        tool_hash = tool_manifest["tool_schema_sha256"]
        if not isinstance(tool_hash, str) or not tool_hash:
            raise ValueError("empty tool_schema_sha256")
    except Exception as exc:
        issues.append(f"{label}: invalid agent_tool_manifest.json: {exc}")
    try:
        contract = json.loads((run_root/"tool_contract_validation.json").read_text())
        if contract.get("status") != "passed":
            issues.append(f"{label}: Tool contract validation did not pass")
        if tool_hash is not None and contract.get("tool_schema_sha256") != tool_hash:
            issues.append(f"{label}: Tool contract hash differs from runtime manifest")
    except Exception as exc:
        issues.append(f"{label}: invalid tool_contract_validation.json: {exc}")
    for artifact_name in (
        "agent_tool_manifest", "tool_contract_validation", "instance_map"
    ):
        record = (result.get("artifacts") or {}).get(artifact_name)
        expected_path = run_root/f"{artifact_name}.json"
        if not isinstance(record, dict):
            issues.append(f"{label}: benchmark result omits {artifact_name} artifact")
            continue
        recorded_path = Path(str(record.get("path") or ""))
        if recorded_path.resolve() != expected_path.resolve():
            issues.append(f"{label}: {artifact_name} artifact path mismatch")
        if record.get("sha256") != digest(expected_path):
            issues.append(f"{label}: {artifact_name} artifact hash mismatch")
    if [trial.get("instance_id") for trial in trials] != list(instance_ids):
        issues.append(f"{label}: native trial IDs are not ordered and unique")
        return issues, tool_hash
    profile_path = run_root / "evaluation_profile.json"
    profile = None
    if profile_path.is_file():
        try:
            profile = json.loads(profile_path.read_text(encoding="utf-8"))
        except Exception:
            issues.append(f"{label}: invalid evaluation_profile.json")
    if (
        isinstance(profile, dict)
        and profile.get("agent_evidence_schema_version") == 1
        and not sandbox_failed_before_tools
    ):
        if profile.get("agent_evidence_mode_invariant") is not True:
            issues.append(f"{label}: Agent evidence is not declared mode-invariant")
        evidence_issues = validate_agent_evidence(run_root / "agent_evidence")
        issues.extend(
            f"{label}: invalid Agent evidence: {issue}"
            for issue in evidence_issues
        )
    # Older/fake native outputs have no profile and retain the strict evidence
    # requirement.  Explicit fast/no-video runs opt out of media artifacts.
    require_video = True if profile is None else bool(profile.get("record_video", True))
    require_keyframes = True if profile is None else bool(profile.get("debug_artifacts", False))
    expected_video_count = 1
    if profile is not None and require_video:
        cameras = profile.get("recorded_video_cameras")
        if isinstance(cameras, list) and cameras:
            expected_video_count = len(cameras)
    for expected_trial, (instance_id, trial) in enumerate(
        zip(instance_ids, trials), start=1
    ):
        trial_label = f"{label} instance {instance_id}"
        if trial.get("trial") != expected_trial:
            issues.append(f"{trial_label}: native trial number mismatch")
        if trial.get("missing_result"):
            issues.append(f"{trial_label}: native result is missing")
        artifact = Path(str(trial.get("artifact_dir") or ""))
        if not artifact.is_dir() or not _is_within(artifact, run_root):
            issues.append(f"{trial_label}: invalid trial artifact directory")
            continue
        if not _is_nonempty_file(artifact/"summary.txt"):
            issues.append(f"{trial_label}: missing trial summary")
        if not _is_nonempty_file(artifact/"trace.json"):
            issues.append(f"{trial_label}: missing trial trace")
        if require_keyframes:
            keyframes = artifact/"keyframes"
            if not keyframes.is_dir() or not any(
                path.is_file() and path.stat().st_size > 0
                for path in keyframes.rglob("*")
            ):
                issues.append(f"{trial_label}: missing keyframe evidence")
        if require_video:
            video_count = sum(
                path.stat().st_size > 0 for path in artifact.glob("*.mp4")
            )
            if video_count < expected_video_count:
                issues.append(
                    f"{trial_label}: expected at least {expected_video_count} trial videos, "
                    f"found {video_count}"
                )
        executed = Path(str(trial.get("code_path") or ""))
        if (
            not executed.is_file()
            or not _is_within(executed, artifact)
            or digest(executed) != policy_sha256
        ):
            issues.append(f"{trial_label}: executed code hash mismatch")
    return issues, tool_hash

def validation_gate(
    validation_dir: Path,
    expected: list[str],
    instance_ids: tuple[int, ...],
    *,
    expected_protocol: str | None = None,
    workspace_manifest: Path | None = None,
    allow_policy_terminal_trials: bool = False,
) -> list[str]:
    issues=[]; summary=validation_dir/"iter_summary.json"
    if not summary.is_file(): return ["missing validation iter_summary.json"]
    try: payload=json.loads(summary.read_text())
    except Exception as exc: return [f"invalid validation summary: {exc}"]
    candidates=payload.get('candidates',[])
    if not isinstance(candidates,list): return ["validation candidates must be a list"]
    names=sorted(str(x.get('candidate')) for x in candidates)
    if names != sorted(expected): issues.append(f"validation candidates mismatch: expected {sorted(expected)}, got {names}")
    if list(payload.get('instance_ids',[])) != list(instance_ids): issues.append("validation instance mapping mismatch")
    protocol = expected_protocol or validation_protocol(len(expected)>1)
    if payload.get("protocol") != protocol: issues.append("validation protocol mismatch")
    tool_hashes=set()
    schema_v2_trial_count = 0
    schema_v2_terminal_count = 0
    if workspace_manifest is None:
        workspace_manifest=validation_dir.parents[1]/"reasoning"/"development"/"inputs"/"workspace-manifest.json"
    expected_tool_hash=None
    if workspace_manifest.is_file():
        try: expected_tool_hash=json.loads(workspace_manifest.read_text())["tool_schema_sha256"]
        except Exception: issues.append("invalid development workspace ToolSpec manifest")
    for c in candidates:
        name=str(c.get('candidate'))
        schema_v2 = (
            isinstance(c.get("input"), dict)
            and c["input"].get("evaluation_schema") == 2
        )
        code=validation_dir/name/"code.py"
        if not code.is_file(): issues.append(f"{name}: missing validation code.py")
        elif c.get("code_sha256") != digest(code): issues.append(f"{name}: validation code hash mismatch")
        if c.get('trial_count') != len(instance_ids): issues.append(f"{c.get('candidate')}: incomplete validation denominator")
        if any(t.get('missing_result') for t in c.get('trials',[])): issues.append(f"{c.get('candidate')}: missing validation result")
        if int(c.get("command_returncode",1)) != 0 and not (
            schema_v2 and allow_policy_terminal_trials
        ):
            issues.append(f"{name}: validation runner failed")
        trials=c.get("trials",[])
        trial_ids=[t.get("instance_id") for t in trials]
        if trial_ids != list(instance_ids) or len(trial_ids)!=len(set(trial_ids)):
            issues.append(f"{name}: validation trial instance mapping mismatch")
        candidate_dir=validation_dir/name
        result_path=candidate_dir/"candidate_result.json"
        if schema_v2 and allow_policy_terminal_trials:
            if not result_path.is_file():
                issues.append(f"{name}: missing candidate_result.json")
            else:
                try:
                    if json.loads(result_path.read_text()) != c:
                        issues.append(f"{name}: leaderboard differs from candidate result")
                except Exception as exc:
                    issues.append(f"{name}: invalid candidate result: {exc}")
            for trial in trials:
                terminal = trial.get("terminal_status")
                schema_v2_trial_count += 1
                if terminal is not None and terminal not in {
                    "policy_timeout", "policy_execution_error", "evaluator_job_error"
                }:
                    issues.append(f"{name}: invalid policy terminal status {terminal!r}")
                if terminal is not None:
                    schema_v2_terminal_count += 1
                # Schema-v2 evaluates each (candidate, seed) in an isolated
                # run directory. Read ToolSpec provenance from those actual
                # runtime artifacts before skipping the legacy aggregate-run
                # checks below. Previously this branch continued with an
                # empty ``tool_hashes`` set, so an unchanged Tool API was
                # falsely reported as different from the development
                # workspace contract.
                output = Path(str(trial.get("evaluation_output_dir") or ""))
                if not _is_within(output, candidate_dir / "evaluation_attempts"):
                    issues.append(
                        f"{name} instance {trial.get('instance_id')}: "
                        "evaluation output escapes candidate attempts"
                    )
                    continue
                tool_manifest_path = output / "agent_tool_manifest.json"
                if not tool_manifest_path.is_file():
                    # A policy/evaluator terminal may occur before Isaac has
                    # initialized the public Tool API. Such a failed trial is
                    # still valid scored evidence, but contributes no runtime
                    # contract observation. Successful trials must always
                    # provide one.
                    if terminal is None:
                        issues.append(
                            f"{name} instance {trial.get('instance_id')}: "
                            "missing runtime agent_tool_manifest.json"
                        )
                    continue
                try:
                    tool_manifest = json.loads(
                        tool_manifest_path.read_text(encoding="utf-8")
                    )
                    tool_hash = tool_manifest["tool_schema_sha256"]
                    if not isinstance(tool_hash, str) or not tool_hash:
                        raise ValueError("empty tool_schema_sha256")
                    contract_path = output / "tool_contract_validation.json"
                    tool_hashes.add(tool_hash)
                    if contract_path.is_file():
                        contract = json.loads(
                            contract_path.read_text(encoding="utf-8")
                        )
                        if contract.get("status") != "passed":
                            issues.append(
                                f"{name} instance {trial.get('instance_id')}: "
                                "Tool contract validation did not pass"
                            )
                        if contract.get("tool_schema_sha256") != tool_hash:
                            issues.append(
                                f"{name} instance {trial.get('instance_id')}: "
                                "Tool contract hash differs from runtime manifest"
                            )
                    elif terminal is None:
                        issues.append(
                            f"{name} instance {trial.get('instance_id')}: "
                            "missing runtime tool_contract_validation.json"
                        )
                except Exception as exc:
                    issues.append(
                        f"{name} instance {trial.get('instance_id')}: "
                        f"invalid runtime ToolSpec provenance: {exc}"
                    )
            # Development EvoSearch deliberately preserves policy failures as
            # scored evidence. Strict native replay proof remains mandatory
            # for held-out validation and final evaluation.
            continue
        output=Path(str(c.get("evaluation_output_dir","")))
        if not output.is_dir() or not (output/"benchmark_results.json").is_file():
            issues.append(f"{name}: missing native benchmark_results.json")
        try: output.resolve().relative_to((validation_dir/name).resolve())
        except ValueError: issues.append(f"{name}: evaluation output escapes candidate directory")
        attempt_root=None
        if not result_path.is_file():
            issues.append(f"{name}: missing candidate_result.json")
        else:
            try:
                candidate_result=json.loads(result_path.read_text())
                if candidate_result != c:
                    issues.append(f"{name}: leaderboard differs from candidate result")
                attempt_manifest=Path(str(candidate_result.get("attempt_manifest") or ""))
                if not attempt_manifest.is_file() or not _is_within(attempt_manifest,candidate_dir/"evaluation_attempts"):
                    issues.append(f"{name}: invalid candidate attempt manifest path")
                else:
                    attempt_record=json.loads(attempt_manifest.read_text())
                    attempt_root=attempt_manifest.parent
                    input_record=attempt_record.get("input") or {}
                    if attempt_record.get("status")!="complete": issues.append(f"{name}: candidate attempt is not complete")
                    if attempt_record.get("result_sha256")!=digest(result_path): issues.append(f"{name}: candidate result hash mismatch")
                    if input_record.get("candidate")!=name or input_record.get("code_sha256")!=(digest(code) if code.is_file() else None): issues.append(f"{name}: candidate attempt code input mismatch")
                    if input_record.get("instance_ids")!=list(instance_ids) or input_record.get("protocol")!=protocol: issues.append(f"{name}: candidate attempt partition input mismatch")
            except Exception as exc: issues.append(f"{name}: invalid candidate attempt provenance: {exc}")
        if attempt_root is not None and code.is_file():
            native_issues, tool_hash = _native_run_gate(
                output, attempt_root, instance_ids,
                protocol, digest(code), name,
            )
            issues.extend(native_issues)
            if tool_hash is not None: tool_hashes.add(tool_hash)
    if len(tool_hashes)>1: issues.append("validation candidates used different ToolSpec hashes")
    if expected_tool_hash is not None:
        all_schema_v2_trials_terminal = (
            schema_v2_trial_count > 0
            and schema_v2_terminal_count == schema_v2_trial_count
        )
        if not tool_hashes and not all_schema_v2_trials_terminal:
            issues.append("validation has no runtime ToolSpec evidence")
        elif tool_hashes and tool_hashes != {expected_tool_hash}:
            issues.append("validation ToolSpec hash differs from development contract")
    return issues

def winner_gate(
    record_path: Path, policy: Path, summary: Path, expected: list[str],
    instance_ids: tuple[int,...],
) -> list[str]:
    issues=[]
    if not record_path.is_file(): return ["missing winner-record.json"]
    if not policy.is_file(): return ["missing frozen winner-policy.py"]
    try: record=json.loads(record_path.read_text(encoding="utf-8"))
    except Exception as exc: return [f"invalid winner record: {exc}"]
    if record.get("winner") not in expected: issues.append("winner is not an expected validation candidate")
    if record.get("instance_ids") != list(instance_ids): issues.append("winner validation IDs mismatch")
    if not summary.is_file() or record.get("validation_summary_sha256") != digest(summary): issues.append("winner validation summary hash mismatch")
    if record.get("frozen_policy_sha256") != digest(policy): issues.append("frozen winner hash mismatch")
    source=Path(str(record.get("source_policy") or ""))
    if not source.is_file() or record.get("source_policy_sha256") != digest(source): issues.append("winner source policy hash mismatch")
    elif source.read_bytes()!=policy.read_bytes(): issues.append("frozen winner is not a verbatim source copy")
    return issues

def evaluation_gate(
    td: Path,
    task: CampaignTask,
    evolutionary_search: bool = False,
    *,
    expected_protocol: str | None = None,
    workspace_manifest: Path | None = None,
    policy_path: Path | None = None,
) -> list[str]:
    issues=[]; ev=td/"evaluation"
    winner=policy_path or td/"frozen"/"winner-policy.py"
    winner_hash=digest(winner) if winner.is_file() else None
    expected_protocol=expected_protocol or heldout_protocol(evolutionary_search)
    winner_record=td/"validation"/"winner-record.json"
    if winner_record.is_file():
        try:
            json.loads(winner_record.read_text(encoding="utf-8"))
        except Exception: issues.append("invalid winner record during evaluation gate")
    tool_hashes=set()
    workspace_manifest=(
        workspace_manifest
        or td/"reasoning"/"development"/"inputs"/"workspace-manifest.json"
    )
    expected_tool_hash=None
    if workspace_manifest.is_file():
        try: expected_tool_hash=json.loads(workspace_manifest.read_text())["tool_schema_sha256"]
        except Exception: issues.append("invalid development workspace ToolSpec manifest")
    nonterminal_attempts = 0
    for sid in task.evaluation:
        d=ev/f"seed_{sid:02d}"
        complete_attempts=[]
        for attempt_manifest in sorted(d.glob("attempts/attempt_*/attempt-manifest.json")) if d.is_dir() else []:
            try: attempt_record=json.loads(attempt_manifest.read_text(encoding="utf-8"))
            except Exception:
                issues.append(f"evaluation seed {sid} has invalid attempt manifest"); continue
            if (
                attempt_record.get("status")=="complete"
                and attempt_record.get("instance_id")==sid
                and attempt_record.get("policy_sha256")==winner_hash
                and attempt_record.get("protocol")==expected_protocol
            ):
                complete_attempts.append((attempt_manifest.parent, attempt_record))
        if len(complete_attempts)!=1:
            issues.append(f"evaluation seed {sid} must have exactly one complete attempt, found {len(complete_attempts)}")
            continue
        attempt_root, attempt_record = complete_attempts[0]
        outcome = attempt_record.get("outcome") or {}
        terminal_status = outcome.get("terminal_status")
        if terminal_status is not None:
            if terminal_status not in POLICY_TERMINAL_STATUSES:
                issues.append(
                    f"evaluation seed {sid} has invalid policy terminal status"
                )
            terminal_artifact = Path(str(outcome.get("terminal_artifact") or ""))
            if (
                not terminal_artifact.is_file()
                or not _is_within(terminal_artifact, attempt_root)
            ):
                issues.append(
                    f"evaluation seed {sid} has invalid terminal artifact"
                )
            if not _is_nonempty_file(attempt_root / "runner.log"):
                issues.append(f"evaluation seed {sid} has no runner log")
            continue
        nonterminal_attempts += 1
        results=sorted(attempt_root.rglob("benchmark_results.json"))
        if len(results)!=1:
            issues.append(f"evaluation seed {sid} must have exactly one benchmark_results.json, found {len(results)}")
            continue
        try: payload=json.loads(results[0].read_text(encoding="utf-8"))
        except Exception as exc:
            issues.append(f"evaluation seed {sid} has invalid benchmark results: {exc}"); continue
        if payload.get("protocol")!=expected_protocol: issues.append(f"evaluation seed {sid} protocol mismatch")
        if payload.get("requested_instance_ids")!=[sid]: issues.append(f"evaluation seed {sid} requested instance mismatch")
        trials=[]
        for task_payload in (payload.get("tasks") or {}).values(): trials.extend(task_payload.get("trials") or [])
        matching=[trial for trial in trials if trial.get("instance_id")==sid]
        if len(matching)!=1 or len(trials)!=1:
            issues.append(f"evaluation seed {sid} must have exactly one mapped trial"); continue
        trial=matching[0]
        run_root=results[0].parent
        if winner_hash is not None:
            native_issues, tool_hash = _native_run_gate(
                run_root, attempt_root, (sid,), expected_protocol,
                winner_hash, f"evaluation seed {sid}",
            )
            issues.extend(native_issues)
            if tool_hash is not None: tool_hashes.add(tool_hash)
    if len(tool_hashes)>1: issues.append("evaluation seeds used different ToolSpec hashes")
    if (
        expected_tool_hash is not None
        and nonterminal_attempts
        and tool_hashes!={expected_tool_hash}
    ):
        issues.append("evaluation ToolSpec hash differs from frozen development contract")
    return issues

def run_evaluation(
    args, manifest, task, root, td, env, winner, *, protocol_override=None
):
    ev=td/"evaluation"; ev.mkdir(parents=True,exist_ok=True); policy=td/"frozen"/"winner-policy.py"; policy.parent.mkdir(exist_ok=True)
    if not winner.is_file(): raise FileNotFoundError(winner)
    if winner.resolve() != policy.resolve():
        if policy.is_file() and policy.read_bytes() != winner.read_bytes():
            raise RuntimeError(
                "existing frozen winner-policy.py differs from the requested winner; "
                "refusing to mix evaluation results"
            )
        if not policy.is_file():
            shutil.copy2(winner,policy)
    policy.chmod(0o444)
    def evaluate_seed(sid: int) -> None:
        seed_dir=ev/f"seed_{sid:02d}"; attempts=seed_dir/"attempts"; attempts.mkdir(parents=True,exist_ok=True)
        protocol=(
            protocol_override
            or heldout_protocol(bool(manifest.protocol.get("evolutionary_search",False)))
        )
        prior=[]
        matching_attempts=0
        next_retry=0
        for record_path in attempts.glob("attempt_*/attempt-manifest.json"):
            try: record=json.loads(record_path.read_text())
            except Exception: continue
            matches=(
                record.get("instance_id")==sid
                and record.get("policy_sha256")==digest(policy)
                and record.get("protocol")==protocol
            )
            if matches:
                matching_attempts += 1
                retry_index = record.get("retry_index")
                # A worker/controller lifecycle interruption is not a policy
                # attempt and must not consume the experimental retry budget.
                if not _retryable_lifecycle_error(record.get("error")):
                    if isinstance(retry_index, int) and retry_index >= 0:
                        next_retry = max(next_retry, retry_index + 1)
                    else:
                        next_retry = max(next_retry, matching_attempts)
            terminal_outcome = None
            if matches:
                terminal_outcome = _read_policy_terminal_outcome(
                    record_path.parent, sid
                ) or _materialize_queued_policy_timeout(record_path.parent, sid)
            if terminal_outcome is not None:
                record.update({
                    "status": "complete",
                    "outcome": terminal_outcome,
                    "recovered_at": now(),
                })
                write_json(record_path, record)
                prior.append(record_path)
                continue
            if matches and record.get("status")=="complete":
                try:
                    outcome = _read_attempt_outcome(record_path.parent, sid)
                    result_path = next(record_path.parent.rglob("benchmark_results.json"))
                    native_issues, _ = _native_run_gate(
                        result_path.parent,
                        record_path.parent,
                        (sid,),
                        protocol,
                        digest(policy),
                        f"evaluation seed {sid}",
                    )
                    if native_issues:
                        raise RuntimeError("; ".join(native_issues))
                    record.update({"outcome": outcome})
                    write_json(record_path, record)
                    prior.append(record_path)
                except Exception as exc:
                    record.update({
                        "status":"abandoned",
                        "error":f"invalid completed attempt: {exc}",
                        "abandoned_at":now(),
                    })
                    write_json(record_path, record)
            elif matches and record.get("status")=="running":
                try:
                    outcome=_read_attempt_outcome(record_path.parent,sid)
                    result_paths = sorted(record_path.parent.rglob("benchmark_results.json"))
                    native_issues, _ = _native_run_gate(
                        result_paths[0].parent if len(result_paths) == 1 else Path(),
                        record_path.parent,
                        (sid,),
                        protocol,
                        digest(policy),
                        f"evaluation seed {sid}",
                    )
                    if native_issues:
                        raise RuntimeError("; ".join(native_issues))
                    record.update({"status":"complete","outcome":outcome,"recovered_at":now()})
                    write_json(record_path,record); prior.append(record_path)
                except Exception as exc:
                    record.update({"status":"abandoned","error":str(exc),"abandoned_at":now()})
                    write_json(record_path,record)
        if len(prior)>1: raise RuntimeError(f"multiple complete evaluation attempts for seed {sid}")
        if prior:
            return
        max_retries = int(manifest.execution["retries"])
        if next_retry > max_retries:
            raise RuntimeError(
                f"evaluation retry budget exhausted for seed {sid}; "
                f"found {matching_attempts} prior attempts"
            )
        last_error: Exception | None = None
        retry_index = next_retry
        lifecycle_retries = 0
        while retry_index <= max_retries:
            attempt=attempts/f"attempt_{len(list(attempts.glob('attempt_*')))+1:03d}"
            out=attempt/"run"; out.mkdir(parents=True)
            attempt_record={"schema_version":1,"status":"running","instance_id":sid,"policy_sha256":digest(policy),"protocol":protocol,"retry_index":retry_index,"started_at":now()}
            write_json(attempt/"attempt-manifest.json",attempt_record)
            # Held-out evaluation is the only replay phase that retains media.
            # Fast mode omits the two diagnostic viewport cameras while still
            # recording the three public observation streams: head and wrists.
            cmd=[sys.executable,str(LIFT2/"run_frozen_program.py"),"--task-file",str(task.task_file),"--replay-code",str(policy),"--instance-ids",str(sid),"--output-dir",str(out),"--service-config",str(Path(args.service_config).resolve()),*( [] if task.seed_file is None else ["--seed-file",str(task.seed_file)] ),"--protocol",protocol,"--evaluation-mode",env.get("ROBOLAB_BENCHMARK_EVALUATION_MODE", "fast"),"--seed-timeout-seconds",str(_seed_timeout_seconds(manifest)),"--record-video","--headless"]
            try:
                run_simulation_native(
                    cmd,
                    attempt/"runner.log",
                    env,
                    # The inner replay owns the configured per-policy deadline.  The
                    # outer queue timeout includes Isaac startup/shutdown and
                    # is only an infrastructure liveness guard.
                    timeout_seconds=int(manifest.execution["timeout_seconds"]),
                )
                outcome=_read_attempt_outcome(attempt,sid)
                attempt_record.update({"status":"complete","outcome":outcome,"finished_at":now()})
                write_json(attempt/"attempt-manifest.json",attempt_record)
                return
            except Exception as exc:
                last_error=exc
                terminal_outcome = _read_policy_terminal_outcome(
                    attempt, sid
                ) or _materialize_queued_policy_timeout(attempt, sid)
                if terminal_outcome is not None:
                    attempt_record.update({
                        "status": "complete",
                        "outcome": terminal_outcome,
                        "finished_at": now(),
                        "recovered_from_runner_error": str(exc),
                    })
                    write_json(attempt/"attempt-manifest.json",attempt_record)
                    return
                lifecycle_interruption = _retryable_lifecycle_error(exc)
                attempt_record.update({
                    "status": (
                        "interrupted" if lifecycle_interruption
                        else "infrastructure_failed"
                    ),
                    "error":str(exc),
                    "finished_at":now(),
                })
                write_json(attempt/"attempt-manifest.json",attempt_record)
                if lifecycle_interruption:
                    lifecycle_retries += 1
                    if lifecycle_retries <= 3:
                        continue
                    raise RuntimeError(
                        "repeated transient queue interruptions prevented evaluation resume"
                    ) from exc
                retry_index += 1
        assert last_error is not None
        raise last_error

    if not task.evaluation:
        return
    evaluation_workers = min(_isaac_process_count(manifest), len(task.evaluation))
    with concurrent.futures.ThreadPoolExecutor(
        max_workers=evaluation_workers
    ) as executor:
        futures = [executor.submit(evaluate_seed, sid) for sid in task.evaluation]
        for future in futures:
            future.result()

def _artifact_record(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    return {"path":str(path),"sha256":digest(path),"bytes":path.stat().st_size}

def _evaluation_records(
    td: Path,
    task: CampaignTask,
    *,
    expected_protocol: str,
) -> list[dict[str, Any]]:
    frozen_policy = td / "frozen" / "winner-policy.py"
    if not frozen_policy.is_file():
        raise RuntimeError("cannot build evaluation report without frozen winner policy")
    winner_hash = digest(frozen_policy)
    # The caller has already passed evaluation_gate, but report generation must
    # independently select the same immutable attempt.  In particular, an old
    # abandoned/retried attempt may sort before the current winner attempt.
    records=[]
    for instance_id in task.evaluation:
        seed_dir=td/"evaluation"/f"seed_{instance_id:02d}"
        candidates = []
        for path in sorted(seed_dir.glob("attempts/attempt_*/attempt-manifest.json")):
            try:
                attempt = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                continue
            if (
                attempt.get("status") == "complete"
                and attempt.get("instance_id") == instance_id
                and attempt.get("policy_sha256") == winner_hash
            ):
                candidates.append((path.parent, attempt))
        if len(candidates) != 1:
            raise RuntimeError(
                f"evaluation seed {instance_id} has {len(candidates)} complete "
                "attempts for the frozen winner; report is ambiguous"
            )
        complete_attempt, attempt_record = candidates[0]
        outcome = attempt_record.get("outcome") or {}
        terminal_status = outcome.get("terminal_status")
        if terminal_status in POLICY_TERMINAL_STATUSES:
            terminal_artifact = Path(str(outcome.get("terminal_artifact") or ""))
            records.append({
                "instance_id": instance_id,
                "task_completed": False,
                "execution_success": False,
                "reward": 0.0,
                "failure_reason": terminal_status,
                "protocol": attempt_record.get("protocol"),
                "executed_code_sha256": winner_hash,
                "terminal_status": terminal_status,
                "attempt_manifest": _artifact_record(
                    complete_attempt/"attempt-manifest.json"
                ),
                "runner_log": _artifact_record(complete_attempt/"runner.log"),
                "terminal_artifact": _artifact_record(terminal_artifact),
                "worker_result": _artifact_record(
                    complete_attempt/"run"/"worker_result.json"
                ),
                "benchmark_results": None,
                "tool_trace": None,
                "tool_manifest": None,
                "tool_contract_validation": None,
                "instance_map": None,
                "evaluation_profile": None,
                "summary": None,
                "trial_trace": None,
                "keyframes": [],
                "videos": [],
            })
            continue
        result_path=next(complete_attempt.rglob("benchmark_results.json"))
        payload=json.loads(result_path.read_text(encoding="utf-8"))
        if (
            payload.get("protocol") != expected_protocol
            or attempt_record.get("protocol") != expected_protocol
        ):
            raise RuntimeError(
                f"evaluation seed {instance_id} attempt/native protocol mismatch"
            )
        trials=[]
        for task_payload in payload["tasks"].values(): trials.extend(task_payload["trials"])
        trial=next(item for item in trials if item.get("instance_id")==instance_id)
        artifact=Path(trial["artifact_dir"])
        if trial.get("missing_result"):
            failure_reason="missing_result"
        elif not trial.get("execution_success"):
            failure_reason=f"execution_failed:sandbox_rc={trial.get('sandbox_rc')}"
        elif not trial.get("task_completed"):
            failure_reason="task_not_completed"
        else:
            failure_reason=None
        run_root=result_path.parent
        records.append({
            "instance_id":instance_id,
            "task_completed":bool(trial.get("task_completed")),
            "execution_success":bool(trial.get("execution_success")),
            "reward":float(trial.get("reward",0.0)),
            "failure_reason":failure_reason,
            "protocol":payload.get("protocol"),
            "executed_code_sha256":digest(Path(trial["code_path"])),
            "attempt_manifest":_artifact_record(complete_attempt/"attempt-manifest.json"),
            "runner_log":_artifact_record(complete_attempt/"runner.log"),
            "benchmark_results":_artifact_record(result_path),
            "tool_trace":_artifact_record(run_root/"tool_trace.jsonl"),
            "tool_manifest":_artifact_record(run_root/"agent_tool_manifest.json"),
            "tool_contract_validation":_artifact_record(run_root/"tool_contract_validation.json"),
            "instance_map":_artifact_record(run_root/"instance_map.json"),
            "evaluation_profile":_artifact_record(run_root/"evaluation_profile.json"),
            "summary":_artifact_record(artifact/"summary.txt"),
            "trial_trace":_artifact_record(artifact/"trace.json"),
            "keyframes":[
                _artifact_record(path)
                for path in sorted((artifact/"keyframes").rglob("*"))
                if path.is_file()
            ],
            "videos":[
                _artifact_record(path) for path in sorted(artifact.glob("*.mp4"))
            ],
        })
    return records


def _evosearch_report_records(development: Path) -> list[dict[str, Any]]:
    """Expose immutable EvoSearch iteration/candidate provenance in the report."""
    iterations = development / "iterations"
    records: list[dict[str, Any]] = []
    if not iterations.is_dir():
        return records
    for iteration_dir in sorted(iterations.glob("iter_*")):
        if not iteration_dir.is_dir():
            continue
        candidates = []
        for candidate_dir in sorted(iteration_dir.glob("candidate_*")):
            if not candidate_dir.is_dir():
                continue
            candidates.append(
                {
                    "candidate": candidate_dir.name,
                    "manifest": _artifact_record(
                        candidate_dir / "candidate-manifest.json"
                    ),
                    "code": _artifact_record(candidate_dir / "code.py"),
                    "result": _artifact_record(
                        candidate_dir / "candidate_result.json"
                    ),
                    "attempt_manifests": [
                        _artifact_record(path)
                        for path in sorted(
                            candidate_dir.glob(
                                "evaluation_attempts/attempt_*/attempt-manifest.json"
                            )
                        )
                    ],
                }
            )
        records.append(
            {
                "iteration": iteration_dir.name,
                "manifest": _artifact_record(
                    iteration_dir / "iteration-manifest.json"
                ),
                "summary": _artifact_record(iteration_dir / "iter_summary.json"),
                "evaluation_journal": _artifact_record(
                    iteration_dir / "evaluation-attempt.json"
                ),
                "candidates": candidates,
            }
        )
    return records


def _evosearch_diagnostic_report(development: Path) -> list[dict[str, Any]]:
    """Report Actor-requested replay evidence without requiring a winner replay."""
    records: list[dict[str, Any]] = []
    for summary in sorted(
        development.glob("iterations/iter_*/diagnostic_replays/replay-summary.json")
    ):
        replay_root = summary.parent
        records.append(
            {
                "summary": _artifact_record(summary),
                "artifacts": [
                    _artifact_record(path)
                    for path in sorted(replay_root.rglob("*"))
                    if path.is_file()
                ],
            }
        )
    return records

def build_final_report(
    args: argparse.Namespace,
    manifest: CampaignManifest,
    task: CampaignTask,
    root: Path,
    td: Path,
    entry: dict[str, Any],
) -> dict[str, Any]:
    development=td/"development"
    validation_summary=td/"validation"/"candidates"/"iter_summary.json"
    winner_record=td/"validation"/"winner-record.json"
    frozen_policy=td/"frozen"/"winner-policy.py"
    workspace_manifest=td/"reasoning"/"development"/"inputs"/"workspace-manifest.json"
    source_files=protocol_source_paths()
    promotion_dir=root/"promotions"/"lift2"/task.task_id
    promotion_records=root/"promotions"/"lift2"/"skill_promotions"
    evaluations=_evaluation_records(
        td,
        task,
        expected_protocol=heldout_protocol(
            bool(manifest.protocol.get("evolutionary_search", False))
        ),
    )
    success_count=sum(item["task_completed"] for item in evaluations)
    report={
        "schema_version":2,
        "task_id":task.task_id,
        "status":"complete",
        "generated_at":now(),
        "partitions":{
            "development":list(task.development),
            "validation":list(task.validation),
            "evaluation":list(task.evaluation),
        },
        "execution":manifest.execution,
        "protocol":manifest.protocol,
        "experiment":manifest.experiment,
        "provenance":{
            "preflight_report":_artifact_record(root/"preflight-report.json"),
            "campaign_manifest":_artifact_record(manifest.path),
            "protocol_manifest":_artifact_record(root/"protocol-manifest.json"),
            "service_config":_artifact_record(Path(args.service_config).resolve()),
            "task_definition":_artifact_record(task.task_file),
            "scene_usd":_artifact_record(task.scene_usd) if task.scene_usd else None,
            "seed_file":_artifact_record(task.seed_file) if task.seed_file else None,
            "tool_contract":_artifact_record(PROJECT_ROOT/"configs/agent_tools/contracts/lift2_tool_contract.json"),
            "selected_tool_workspace_manifest":_artifact_record(workspace_manifest),
            "source_files":{name:_artifact_record(path) for name,path in source_files.items()},
        },
        "policies":{
            "initial":_artifact_record(development/"initial_code.py"),
            "fix":_artifact_record(development/"fix_code.py"),
            "evosearch":_artifact_record(development/"evosearch_best_code.py"),
            "winner":_artifact_record(frozen_policy),
        },
        "development":{
            "fix_loop_manifest":_artifact_record(development/"fix-loop-manifest.json"),
            "fix_loop_progress":_artifact_record(development/"fix-loop-progress.json"),
            "evosearch_manifest":_artifact_record(development/"evosearch-manifest.json"),
            "evosearch_selection":_artifact_record(development/"evosearch-selection.json"),
            "findings":_artifact_record(development/"findings.md"),
            "findings_provenance":_artifact_record(
                development/"findings-provenance.json"
            ),
            "evosearch_iterations": _evosearch_report_records(development),
            "evosearch_diagnostic_replays": _evosearch_diagnostic_report(development),
            "attempt_manifests":[
                _artifact_record(path)
                for path in sorted(development.glob("seed_*/attempts/attempt_*/attempt-manifest.json"))
            ],
        },
        "promotion":{
            "review":_artifact_record(td/"promotion-review.json"),
            "review_summary":_artifact_record(promotion_dir/"review-summary.json"),
            "decision_records":[
                _artifact_record(path) for path in sorted(promotion_dir.glob("decision_*.json"))
            ],
            "recorder_records":[
                _artifact_record(path)
                for path in sorted(promotion_records.glob("*/record.json"))
                if json.loads(path.read_text(encoding="utf-8")).get("task")==task.task_id
            ],
        },
        "skill_library":{
            "input_snapshot":entry.get("input_library_snapshot"),
            "input_sha256":entry.get("input_library_sha256"),
            "output_snapshot":entry.get("library_snapshot"),
            "output_content_sha256":entry.get("library_snapshot_sha256"),
            "working_content_sha256": (
                digest(root / "skill-library" / "working")
                if (root / "skill-library" / "working").is_dir()
                else None
            ),
            "handoff":_artifact_record(root/"skill-library"/f"handoff_{task.task_id}.json"),
            "frozen_manifest":_artifact_record(td/"frozen"/"frozen-manifest.json"),
            "snapshot_manifest":_artifact_record(
                Path(entry["library_snapshot"])/"snapshot-manifest.json"
            ) if entry.get("library_snapshot") else None,
        },
        "validation":{
            "summary":_artifact_record(validation_summary),
            "winner_record":_artifact_record(winner_record),
            "winner":entry.get("winner"),
            "candidates":[
                {
                    "candidate":candidate.name,
                    "code":_artifact_record(candidate/"code.py"),
                    "result":_artifact_record(candidate/"candidate_result.json"),
                    "attempt_manifests":[
                        _artifact_record(path)
                        for path in sorted(candidate.glob("evaluation_attempts/attempt_*/attempt-manifest.json"))
                    ],
                }
                for candidate in sorted((td/"validation"/"candidates").glob("candidate_*"))
                if candidate.is_dir()
            ],
        },
        "evaluation":{
            "success_count":success_count,
            "trial_count":len(evaluations),
            "success_rate":success_count/len(evaluations),
            "seeds":evaluations,
        },
        "agent_sessions":entry.get("agent_sessions",{}),
        "agent_usage": summarize_agent_usage(
            td,
            int(manifest.protocol.get("max_tokens", 20480)),
            role_budgets=(
                agent_budgets(manifest)
                if "agent_budgets" in manifest.protocol
                else None
            ),
        ),
        "agent_invocations":[
            _artifact_record(path)
            for invocation_root in (td/"agent-invocations",development/"agent-invocations")
            if invocation_root.is_dir()
            for path in sorted(invocation_root.rglob("*"))
            if path.is_file()
        ],
        "deviations":entry.get("deviations",[]),
    }
    write_json(td/"final-report.json",report)
    return report

def write_final_report_markdown(td: Path) -> None:
    """Render the narrative report deterministically from the audited JSON.

    Reporting is scheduler bookkeeping, not policy reasoning.  Keeping it out
    of an Agent conversation both matches the ASPIRE role boundary and makes a
    resume byte-for-byte reproducible.
    """
    report_path = td / "final-report.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    evaluation = report.get("evaluation") or {}
    lines = [
        f"# ASPIRE task report: {report.get('task_id', 'unknown')}",
        "",
        f"- Status: {report.get('status', 'unknown')}",
        f"- Evaluation success: {evaluation.get('success_count', 0)}/"
        f"{evaluation.get('trial_count', 0)} "
        f"({float(evaluation.get('success_rate', 0.0)):.6f})",
        f"- Validation winner: {(report.get('validation') or {}).get('winner')}",
        "",
        "## Held-out seeds",
        "",
        "| Seed | Completed | Execution | Reward | Terminal status | Failure |",
        "|---:|:---:|:---:|---:|---|---|",
    ]
    for seed in evaluation.get("seeds") or []:
        failure = str(
            seed.get("failure_reason")
            or seed.get("error")
            or seed.get("terminal_status")
            or ""
        ).replace("|", "\\|").replace("\n", " ")
        lines.append(
            "| {instance} | {completed} | {execution} | {reward} | {terminal} | {failure} |".format(
                instance=seed.get("instance_id"),
                completed=seed.get("task_completed"),
                execution=seed.get("execution_success"),
                reward=seed.get("reward"),
                terminal=seed.get("terminal_status", ""),
                failure=failure,
            )
        )
    lines.extend([
        "",
        "## Provenance",
        "",
        "The complete immutable artifact paths, hashes, policy lineage, Agent usage, "
        "promotion records, validation records, and deviations are recorded in "
        "`final-report.json`.",
        "",
    ])
    content = "\n".join(lines)
    output = td / "final-report.md"
    if output.is_file() and output.read_text(encoding="utf-8") == content:
        return
    output.write_text(content, encoding="utf-8")


def write_final_report_manifest(td: Path) -> None:
    write_json(td/"final-report-manifest.json",{
        "schema_version":1,
        "structured_report_sha256":digest(td/"final-report.json"),
        "narrative_report_sha256":digest(td/"final-report.md"),
        "generated_at":now(),
    })

def final_report_gate(td: Path, task: CampaignTask, evolutionary_search: bool) -> list[str]:
    issues=[]
    report_path=td/"final-report.json"
    narrative=td/"final-report.md"
    manifest_path=td/"final-report-manifest.json"
    if not _is_nonempty_file(report_path): return ["missing structured final report"]
    if not _is_nonempty_file(narrative): issues.append("missing narrative final report")
    if not _is_nonempty_file(manifest_path): return [*issues,"missing final report manifest"]
    try:
        report=json.loads(report_path.read_text(encoding="utf-8"))
        report_manifest=json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [*issues,f"invalid final report JSON: {exc}"]
    if report.get("task_id")!=task.task_id or report.get("status")!="complete":
        issues.append("final report task/status mismatch")
    expected_partitions={
        "development":list(task.development),
        "validation":list(task.validation),
        "evaluation":list(task.evaluation),
    }
    if report.get("partitions")!=expected_partitions:
        issues.append("final report partition manifest mismatch")
    seeds=(report.get("evaluation") or {}).get("seeds") or []
    if [seed.get("instance_id") for seed in seeds]!=list(task.evaluation):
        issues.append("final report held-out seed denominator mismatch")
    if (report.get("evaluation") or {}).get("trial_count")!=len(task.evaluation):
        issues.append("final report held-out trial count mismatch")
    required_policy=("initial","fix","winner")+(("evosearch",) if evolutionary_search else ())
    for name in required_policy:
        if not (report.get("policies") or {}).get(name):
            issues.append(f"final report is missing {name} policy provenance")
    for name in (
        "preflight_report","campaign_manifest","protocol_manifest","service_config",
        "task_definition","tool_contract","selected_tool_workspace_manifest",
    ):
        if not (report.get("provenance") or {}).get(name):
            issues.append(f"final report is missing {name} provenance")
    if task.scene_usd is not None and not (report.get("provenance") or {}).get("scene_usd"):
        issues.append("final report is missing scene_usd provenance")
    if task.seed_file is not None and not (report.get("provenance") or {}).get("seed_file"):
        issues.append("final report is missing seed_file provenance")
    reported_sources=(report.get("provenance") or {}).get("source_files") or {}
    for name in protocol_source_paths():
        if not reported_sources.get(name):
            issues.append(f"final report is missing {name} source provenance")
    if evolutionary_search:
        iterations = (report.get("development") or {}).get("evosearch_iterations")
        if not isinstance(iterations, list) or not iterations:
            issues.append("final report is missing EvoSearch iteration provenance")
        else:
            for iteration in iterations:
                if not isinstance(iteration, dict):
                    issues.append("final report contains an invalid EvoSearch iteration")
                    continue
                for key in ("manifest", "summary"):
                    if not iteration.get(key):
                        issues.append(f"final report EvoSearch iteration misses {key}")
                candidates = iteration.get("candidates")
                if not isinstance(candidates, list):
                    issues.append("final report EvoSearch iteration has no candidates")
                    continue
                for candidate in candidates:
                    if not isinstance(candidate, dict):
                        issues.append("final report contains an invalid EvoSearch candidate")
                        continue
                    for key in ("manifest", "code", "result"):
                        if not candidate.get(key):
                            issues.append(
                                f"final report EvoSearch candidate misses {key}"
                            )
    for seed in seeds:
        if seed.get("terminal_status") in POLICY_TERMINAL_STATUSES:
            for name in ("attempt_manifest", "runner_log", "terminal_artifact"):
                if not seed.get(name):
                    issues.append(
                        f"final report seed {seed.get('instance_id')} misses {name}"
                    )
            continue
        for name in (
            "attempt_manifest","runner_log","benchmark_results","tool_trace",
            "tool_manifest","tool_contract_validation","instance_map","summary",
            "trial_trace",
        ):
            if not seed.get(name): issues.append(f"final report seed {seed.get('instance_id')} misses {name}")
        videos = seed.get("videos") or []
        required_videos = 1
        profile = seed.get("evaluation_profile")
        if isinstance(profile, dict) and profile.get("path"):
            try:
                profile_payload = json.loads(Path(str(profile["path"])).read_text(encoding="utf-8"))
                if profile_payload.get("record_video") and len(profile_payload.get("recorded_video_cameras") or []) >= 3:
                    required_videos = 3
            except Exception:
                issues.append(f"final report seed {seed.get('instance_id')} has invalid evaluation profile")
        if len(videos) < required_videos:
            issues.append(
                f"final report seed {seed.get('instance_id')} requires {required_videos} camera videos"
            )
    try:
        protocol_payload = report.get("protocol") or {}
        max_output_tokens=int(protocol_payload["max_tokens"])
    except Exception:
        issues.append("final report is missing a valid Agent token budget")
    else:
        configured_budgets = protocol_payload.get("agent_budgets")
        # ``build_final_report`` records usage with ``agent_budgets(manifest)``,
        # which expands the manifest's overrides with the controller defaults
        # for roles that were not explicitly configured.  Reconstruct that
        # same effective map here.  Passing only the raw manifest overrides
        # made otherwise valid reports fail whenever a default-only role (for
        # example promotion-review or final-report) was present in the map.
        effective_budgets = None
        if isinstance(configured_budgets, dict):
            effective_budgets = dict(DEFAULT_AGENT_BUDGETS)
            effective_budgets.update(
                {str(key): int(value) for key, value in configured_budgets.items()}
            )
        expected_usage=summarize_agent_usage(
            td,
            max_output_tokens,
            role_budgets=effective_budgets,
        )
        if report.get("agent_usage")!=expected_usage:
            issues.append("final report Agent usage summary mismatch")
        if expected_usage["budget_exceeded_invocations"]:
            issues.append("final report contains Agent invocations over budget")
    def verify_artifacts(value: Any) -> None:
        if isinstance(value,dict):
            if {"path","sha256","bytes"} <= set(value):
                path=Path(str(value["path"]))
                if not path.is_file() or digest(path)!=value["sha256"] or path.stat().st_size!=value["bytes"]:
                    issues.append(f"final report artifact changed or missing: {path}")
            else:
                for item in value.values(): verify_artifacts(item)
        elif isinstance(value,list):
            for item in value: verify_artifacts(item)
    verify_artifacts(report)
    if report_manifest.get("structured_report_sha256")!=digest(report_path):
        issues.append("final report structured hash mismatch")
    if _is_nonempty_file(narrative) and report_manifest.get("narrative_report_sha256")!=digest(narrative):
        issues.append("final report narrative hash mismatch")
    return issues


def frozen_library_gate(td: Path, task: CampaignTask) -> list[str]:
    issues: list[str] = []
    frozen = td / "frozen" / "skill-library"
    manifest_path = td / "frozen" / "frozen-manifest.json"
    if not frozen.is_dir() or not manifest_path.is_file():
        return ["missing frozen skill library or manifest"]
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"invalid frozen skill manifest: {exc}"]
    symlinks = [path for path in frozen.rglob("*") if path.is_symlink()]
    if symlinks:
        issues.append(f"frozen skill library contains symlink: {symlinks[0]}")
    files = sorted(path for path in frozen.rglob("*") if path.is_file())
    rows = [
        {"path": path.relative_to(frozen).as_posix(), "sha256": digest(path)}
        for path in files
    ]
    tree_digest = hashlib.sha256()
    for row in rows:
        tree_digest.update(row["path"].encode("utf-8"))
        tree_digest.update(b"\0")
        tree_digest.update(row["sha256"].encode("ascii"))
        tree_digest.update(b"\0")
    if Path(str(manifest.get("frozen_directory") or "")).resolve() != frozen.resolve():
        issues.append("frozen skill directory path mismatch")
    if manifest.get("frozen_files") != rows:
        issues.append("frozen skill file manifest mismatch")
    if manifest.get("frozen_tree_sha256") != tree_digest.hexdigest():
        issues.append("frozen skill tree hash mismatch")
    if (manifest.get("metadata") or {}).get("task_id") != task.task_id:
        issues.append("frozen skill task metadata mismatch")
    runtime_sources = {path.resolve() for path in protocol_source_paths().values()}
    runtime_evidence_roots = (
        (td / "reasoning" / "development" / "inputs").resolve(),
        (td / "agent-invocations").resolve(),
        (td / "development" / "agent-invocations").resolve(),
    )
    for record in manifest.get("contract_inputs") or []:
        path = Path(str(record.get("path") or "")) if isinstance(record, dict) else Path()
        # Older snapshots included live orchestration sources.  Their hashes
        # remain recorded in the manifest as provenance, but they are not
        # policy-contract inputs and must not prevent a controller repair.
        if path.resolve() in runtime_sources or any(
            _is_within(path, root) for root in runtime_evidence_roots
        ):
            continue
        if not path.is_file() or record.get("sha256") != digest(path):
            issues.append(f"frozen skill contract input changed or missing: {path}")
    for path in [frozen, *frozen.rglob("*")]:
        if path.stat().st_mode & 0o222:
            issues.append(f"frozen skill path is writable: {path}")
            break
    return issues


def promotion_gate(
    root: Path, td: Path, task: CampaignTask, library: Path
) -> list[str]:
    issues: list[str] = []
    record_paths = []
    for path in sorted(
        (root / "promotions/lift2/skill_promotions").glob("*/record.json")
    ):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            issues.append(f"invalid promotion record {path}: {exc}")
            continue
        if payload.get("task") == task.task_id:
            record_paths.append((path, payload))
    if len(record_paths) != 1:
        return [*issues, f"expected one promotion record, found {len(record_paths)}"]
    record_path, record = record_paths[0]
    if record.get("suite") != "lift2" or record.get("schema_version") != 1:
        issues.append("promotion record suite/schema mismatch")
    current_hashes = {
        path.relative_to(root).as_posix(): digest(path)
        for path in sorted(library.rglob("*"))
        if path.is_file()
    }
    if record.get("skill_sha256_after") != current_hashes:
        issues.append("working skill library differs from promotion record")
    library_hash = hashlib.sha256(
        json.dumps(
            current_hashes, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
    ).hexdigest()
    if record.get("library_after_sha256") != library_hash:
        issues.append("promotion library hash mismatch")
    findings = td / "development/findings.md"
    if not findings.is_file() or record.get("findings_sha256") != digest(findings):
        issues.append("promotion findings hash mismatch")
    ledger_path = root / "promotions/lift2/skill_promotions.jsonl"
    try:
        ledger = [
            json.loads(line)
            for line in ledger_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    except Exception as exc:
        issues.append(f"invalid promotion ledger: {exc}")
    else:
        matches = [
            item
            for item in ledger
            if item.get("promotion_id") == record.get("promotion_id")
        ]
        if matches != [record]:
            issues.append("promotion ledger record mismatch")
    review = td / "promotion-review.json"
    summary = root / "promotions/lift2" / task.task_id / "review-summary.json"
    try:
        review_payload = json.loads(review.read_text(encoding="utf-8"))
        summary_payload = json.loads(summary.read_text(encoding="utf-8"))
    except Exception as exc:
        issues.append(f"invalid promotion review summary: {exc}")
    else:
        if review_payload != summary_payload:
            issues.append("promotion review summary mismatch")
    if not review.is_file() or not summary.is_file():
        issues.append("promotion review summary mismatch")
    if not record_path.parent.joinpath("begin.json").is_file():
        issues.append("promotion begin record is missing")
    if not record_path.parent.joinpath("changes.patch").is_file():
        issues.append("promotion patch is missing")
    return issues


def skill_snapshot_gate(
    root: Path,
    td: Path,
    task: CampaignTask,
    entry: dict[str, Any],
    *,
    next_task_id: str | None,
) -> list[str]:
    issues: list[str] = []
    snapshot = Path(str(entry.get("library_snapshot") or ""))
    snapshots_root = root / "skill-library" / "snapshots"
    if not snapshot.is_dir() or not _is_within(snapshot, snapshots_root):
        return ["missing or invalid published skill snapshot"]
    manifest_path = snapshot / "snapshot-manifest.json"
    if not manifest_path.is_file():
        return ["published skill snapshot has no manifest"]
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"invalid published skill snapshot manifest: {exc}"]
    symlinks = [path for path in snapshot.rglob("*") if path.is_symlink()]
    if symlinks:
        issues.append(f"published skill snapshot contains symlink: {symlinks[0]}")
    content_hash = snapshot_content_digest(snapshot)
    if entry.get("library_snapshot_sha256") != content_hash:
        issues.append("task state skill snapshot hash mismatch")
    if manifest.get("content_tree_sha256") != content_hash:
        issues.append("published skill snapshot content hash mismatch")
    if manifest.get("snapshot_id") != snapshot.name:
        issues.append("published skill snapshot ID mismatch")
    if manifest.get("source_task") != task.task_id:
        issues.append("published skill snapshot source task mismatch")
    if manifest.get("next_task") != next_task_id:
        issues.append("published skill snapshot next-task handoff mismatch")
    input_snapshot = entry.get("input_library_snapshot")
    expected_parent_id = None
    expected_parent_hash = None
    if isinstance(input_snapshot, str):
        parent_path = Path(input_snapshot)
        parent_manifest_path = parent_path / "snapshot-manifest.json"
        try:
            parent_manifest = json.loads(
                parent_manifest_path.read_text(encoding="utf-8")
            )
        except Exception as exc:
            issues.append(f"invalid parent skill snapshot: {exc}")
        else:
            expected_parent_id = parent_manifest.get("snapshot_id")
            expected_parent_hash = parent_manifest.get("content_tree_sha256")
            if snapshot_content_digest(parent_path) != expected_parent_hash:
                issues.append("parent skill snapshot content hash mismatch")
    elif isinstance(input_snapshot, dict):
        expected_parent_id = input_snapshot.get("snapshot_id")
        expected_parent_hash = input_snapshot.get("content_tree_sha256")
    elif input_snapshot is not None:
        issues.append("invalid task input skill snapshot provenance")
    if manifest.get("parent_snapshot_id") != expected_parent_id:
        issues.append("published skill snapshot parent ID mismatch")
    if manifest.get("parent_content_sha256") != expected_parent_hash:
        issues.append("published skill snapshot parent content hash mismatch")
    if entry.get("input_library_sha256") != expected_parent_hash and input_snapshot is not None:
        issues.append("task input library hash differs from parent snapshot")
    workspace_manifest = td / "reasoning/development/inputs/workspace-manifest.json"
    try:
        tool_hash = json.loads(workspace_manifest.read_text(encoding="utf-8"))[
            "tool_schema_sha256"
        ]
    except Exception as exc:
        issues.append(f"invalid development ToolSpec manifest during snapshot gate: {exc}")
    else:
        if manifest.get("tool_schema_sha256") != tool_hash:
            issues.append("published skill snapshot ToolSpec hash mismatch")
    frozen_manifest = td / "frozen/frozen-manifest.json"
    promotion_summary = root / "promotions/lift2" / task.task_id / "review-summary.json"
    if not frozen_manifest.is_file() or manifest.get("frozen_contract_sha256") != digest(
        frozen_manifest
    ):
        issues.append("published skill snapshot frozen contract hash mismatch")
    if not promotion_summary.is_file() or manifest.get("promotion_review_sha256") != digest(
        promotion_summary
    ):
        issues.append("published skill snapshot promotion review hash mismatch")
    handoff_path = root / "skill-library" / f"handoff_{task.task_id}.json"
    try:
        handoff = json.loads(handoff_path.read_text(encoding="utf-8"))
    except Exception as exc:
        issues.append(f"invalid skill snapshot handoff: {exc}")
    else:
        if handoff != {**manifest, "snapshot_path": str(snapshot)}:
            issues.append("skill snapshot handoff record mismatch")
    for path in [snapshot, *snapshot.rglob("*")]:
        if path.stat().st_mode & 0o222:
            issues.append(f"published skill snapshot path is writable: {path}")
            break
    return issues


def completed_task_gate(
    root: Path,
    td: Path,
    task: CampaignTask,
    manifest: CampaignManifest,
    entry: dict[str, Any],
    *,
    next_task_id: str | None,
) -> list[str]:
    evolutionary_search = bool(manifest.protocol.get("evolutionary_search", False))
    expected = (
        ["candidate_fix", "candidate_evosearch"]
        if evolutionary_search
        else ["candidate_fix"]
    )
    validation_dir = td / "validation/candidates"
    issues = development_gate(td, task, manifest)
    issues.extend(frozen_library_gate(td, task))
    issues.extend(
        skill_snapshot_gate(root, td, task, entry, next_task_id=next_task_id)
    )
    issues.extend(
        validation_gate(
            validation_dir, expected, task.validation,
            allow_policy_terminal_trials=True,
        )
    )
    issues.extend(
        winner_gate(
            td / "validation/winner-record.json",
            td / "frozen/winner-policy.py",
            validation_dir / "iter_summary.json",
            expected,
            task.validation,
        )
    )
    issues.extend(evaluation_gate(td, task, evolutionary_search))
    issues.extend(final_report_gate(td, task, evolutionary_search))
    return issues


def _effective_status(entry: dict[str, Any]) -> str | None:
    if entry.get("status") == "blocked":
        return entry.get("resume_status")
    return entry.get("status")

def _status_at_least(entry: dict[str, Any], milestone: str) -> bool:
    status = _effective_status(entry)
    if status not in TASK_STATUS_ORDER:
        return False
    return TASK_STATUS_ORDER.index(status) >= TASK_STATUS_ORDER.index(milestone)

def _block(entry: dict[str, Any], reason: str) -> None:
    entry.update({
        "status": "blocked",
        "resume_status": _effective_status(entry),
        "reason": reason,
        "blocked_at": now(),
    })


def _start_simulation_worker(
    manifest: CampaignManifest,
    root: Path,
    env: dict[str, str],
    *,
    worker_index: int = 0,
) -> subprocess.Popen[str] | None:
    """Start one queue consumer from this campaign's single-GPU worker pool."""
    if env.get("ASPIRE_SIM_WORKER_EXTERNAL") == "1":
        return None
    scheduler = getattr(manifest, "scheduler", None) or {}
    if scheduler.get("backend") != "sqlite":
        return None
    queue_path = _lexical_path(str(scheduler["queue_path"]))
    suffix = "" if worker_index == 0 else f"-{worker_index:02d}"
    log_path = root / f"simulation-worker{suffix}.log"
    # Worker zero owns the controller-facing health record.  Additional
    # workers use independent records so their idle/stopped transitions cannot
    # overwrite worker zero's liveness state.
    health_path = root / f"simulation-worker-health{suffix}.json"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable,
        str(PROJECT_ROOT / "scripts/isaac_sim_worker.py"),
        "--queue",
        str(queue_path),
        "--allowed-root",
        str(PROJECT_ROOT),
        "--allowed-root",
        str(root.resolve()),
        "--lease-seconds",
        str(scheduler.get("lease_seconds", 300)),
        "--poll-seconds",
        str(scheduler.get("poll_interval_seconds", 0.25)),
        "--parent-pid",
        str(os.getpid()),
        "--campaign-id",
        str(env.get("ASPIRE_CAMPAIGN_ID", "default")),
        "--queue-namespace",
        str(env.get("ASPIRE_QUEUE_NAMESPACE", env.get("ASPIRE_CAMPAIGN_ID", "default"))),
        "--wave-id",
        str(env.get("ASPIRE_WAVE_ID", "default")),
        "--controller-id",
        str(env.get("ASPIRE_CONTROLLER_ID", "default")),
        "--worker-pool-id",
        str(env.get("ASPIRE_WORKER_POOL_ID", "default")),
        "--health-file",
        str(health_path),
    ]
    stream = log_path.open("a", encoding="utf-8", buffering=1)
    stream.write(f"[{now()}] launch simulation worker: {command}\n")
    process = subprocess.Popen(
        command,
        cwd=PROJECT_ROOT,
        env=gpu_environment({**env, "PYTHONUNBUFFERED": "1"},
            manifest.execution["gpu_ids"][worker_index % len(manifest.execution["gpu_ids"])]),
        stdout=stream,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )

    def stop() -> None:
        if process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                return
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()
        stream.close()

    atexit.register(stop)
    return process


def _start_simulation_workers(
    manifest: CampaignManifest, root: Path, env: dict[str, str]
) -> list[subprocess.Popen[str]]:
    """Start the configured single-env Isaac queue consumers for one task."""
    if env.get("ASPIRE_SIM_WORKER_EXTERNAL") == "1":
        return []
    count = int(manifest.execution.get("isaac_processes", 1))
    workers: list[subprocess.Popen[str]] = []
    for worker_index in range(count):
        process = _start_simulation_worker(
            manifest, root, env, worker_index=worker_index
        )
        if process is not None:
            workers.append(process)
    return workers


def _run_development_phases(
    args: argparse.Namespace,
    manifest: CampaignManifest,
    task: CampaignTask,
    td: Path,
    library: Path,
    env: dict[str, str],
    entry: dict[str, Any],
    state: dict[str, Any],
    state_path: Path,
) -> None:
    run_fix_development(
        args, manifest, task, td, library, env, entry, state, state_path
    )
    frozen_fix_findings = td / "development/fix-findings.md"
    fix_issues = fix_loop_development_gate(
        td,
        task,
        findings_file=(
            frozen_fix_findings if frozen_fix_findings.is_file() else None
        ),
        # EvoSearch replaces the shared findings/provenance handoff after Fix
        # has already passed its gate.  On resume, the immutable Fix manifest
        # hash authenticates fix-findings.md; do not validate it against the
        # later EvoSearch provenance record.
        check_findings_provenance=not frozen_fix_findings.is_file(),
    )
    if fix_issues:
        raise RuntimeError("Fix development gate: " + "; ".join(fix_issues))
    if env.get("ASPIRE_STOP_AFTER_FIX") == "1":
        return
    if bool(manifest.protocol.get("evolutionary_search", False)):
        run_evosearch_development(
            args, manifest, task, td, library, env, entry, state, state_path
        )


def main()->int:
    signal.signal(signal.SIGTERM, _raise_on_termination)
    ap=argparse.ArgumentParser(); ap.add_argument("manifest",type=Path); ap.add_argument("--campaign-root",type=Path); ap.add_argument("--service-config",type=Path,default=Path("configs/agent_tools/services_remote_models.yaml")); ap.add_argument("--model"); ap.add_argument("--resume",action="store_true"); ap.add_argument("--preflight-only",action="store_true"); args=ap.parse_args()
    manifest=load_campaign_manifest(args.manifest)
    scheduler = getattr(manifest, "scheduler", None) or {}
    if int(scheduler.get("agent_workers", 1)) > 1 and len(manifest.tasks) > 1:
        from scripts.run_aspire_parallel_campaign import main as parallel_main

        forwarded = [str(args.manifest), "--service-config", str(args.service_config)]
        if args.campaign_root is not None:
            forwarded.extend(["--campaign-root", str(args.campaign_root)])
        if args.model is not None:
            forwarded.extend(["--model", args.model])
        if args.resume:
            forwarded.append("--resume")
        if args.preflight_only:
            forwarded.append("--preflight-only")
        return parallel_main(forwarded)
    if args.model is not None and args.model != manifest.protocol["model"]:
        raise SystemExit("--model must match the model pinned by the manifest")
    model=args.model or manifest.protocol["model"]
    root=(args.campaign_root or PROJECT_ROOT/"outputs"/f"{manifest.path.stem}_{model}_{datetime.now().strftime('%Y%m%d-%H%M%S')}").resolve()
    if root.exists() and any(root.iterdir()) and not args.resume: raise SystemExit(f"campaign root is non-empty; use --resume explicitly: {root}")
    preflight=build_preflight_report(args,manifest)
    preflight["campaign_root"]=str(root)
    if args.preflight_only:
        print(json.dumps(preflight,indent=2,sort_keys=True))
        return 0 if preflight["status"]=="passed" else 2
    if preflight["status"]!="passed":
        raise SystemExit("preflight failed: "+"; ".join(preflight["issues"]))
    root.mkdir(parents=True,exist_ok=True)
    lock=(root/"controller.lock").open("a+")
    try: fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError: raise SystemExit(f"campaign controller is already running: {root}")
    preflight_path=root/"preflight-report.json"
    if preflight_path.is_file():
        previous_preflight = json.loads(preflight_path.read_text(encoding="utf-8"))
        if _preflight_resume_contract(previous_preflight) != _preflight_resume_contract(preflight):
            source_only_change = (
                _preflight_without_source_hashes(previous_preflight)
                == _preflight_without_source_hashes(preflight)
            )
            if not (_accept_resume_source_drift() and source_only_change):
                raise SystemExit("resume preflight contract differs from preflight-report.json")
            history = root / "preflight-history"
            history.mkdir(parents=True, exist_ok=True)
            history_path = history / (
                "preflight-before-source-repair-"
                + datetime.now().strftime("%Y%m%d-%H%M%S-%f")
                + ".json"
            )
            write_json(history_path, previous_preflight)
            preflight["resume_source_change"] = {
                "accepted_at": now(),
                "previous_report": str(history_path.relative_to(root)),
                "previous_report_sha256": digest(history_path),
                "previous_source_sha256": previous_preflight.get("source_sha256", {}),
                "current_source_sha256": preflight.get("source_sha256", {}),
            }
        # Keep the report truthful when a resume intentionally uses a new
        # authenticated ChatGPT account or refreshed Codex cache.  The
        # immutable contract was checked above; only runtime auth metadata is
        # allowed to change here.
        if previous_preflight != preflight:
            write_json(preflight_path, preflight)
    else:
        write_json(preflight_path,preflight)
    subprocess.run([sys.executable,str(PROJECT_ROOT/"scripts/prepare_aspire_campaign.py"),str(manifest.path),str(root),"--service-config",str(args.service_config),"--model",model,"--resume"],check=True)
    campaign_env = env_for(args, manifest, root)
    if manifest.execution.get("cuda_mps", False):
        if len(manifest.execution["gpu_ids"]) != 1:
            raise RuntimeError("MPS task controllers require exactly one GPU per task")
        if campaign_env.get("ASPIRE_SIM_WORKER_EXTERNAL") == "1":
            raise RuntimeError("cuda_mps requires campaign-owned simulation workers")
        if campaign_env.get("ASPIRE_PARALLEL_PARENT_ROOT") and campaign_env.get("ROBOLAB_MPS_GPU_MAP"):
            # Parent owns and closes shared services after both tasks exit.
            campaign_env = gpu_environment(campaign_env, manifest.execution["gpu_ids"][0])
        else:
            mps = MpsPool(manifest.execution["gpu_ids"], root / "mps")
            campaign_env = mps.environment(campaign_env)
    simulation_workers = _start_simulation_workers(manifest, root, campaign_env)
    if simulation_workers:
        time.sleep(0.2)
        failed_workers = [
            worker for worker in simulation_workers if worker.poll() is not None
        ]
        if failed_workers:
            raise RuntimeError(
                "one or more simulation workers exited during startup; see "
                f"{root / 'simulation-worker*.log'}"
            )
    state_path=root/"controller-state.json"
    # A crash during preparation may leave a fully validated immutable
    # protocol/skill input tree before the first controller state write.  The
    # preparation helper has already checked that resume contract above, so it
    # is safe to initialize state at this exact boundary.
    resumed_existing_state = args.resume and state_path.is_file()
    state=(
        json.loads(state_path.read_text())
        if resumed_existing_state
        else {"schema_version":1,"status":"running","tasks":{}}
    )
    if resumed_existing_state and _mark_controller_resumed(state):
        write_json(state_path, state)
    elif args.resume and not state_path.is_file():
        state["recovered_from_partial_prepare_at"] = now()
        write_json(state_path, state)
    library=root/"skill-library"/"working"
    for task_index, task in enumerate(manifest.tasks):
        td=task_dir(root,task); entry=state["tasks"].setdefault(task.task_id,{})
        next_task_id=(
            manifest.tasks[task_index+1].task_id
            if task_index+1 < len(manifest.tasks) else None
        )
        _load_stage_recovery_requests(entry, task.task_id, campaign_env)
        write_json(state_path, state)
        recovery_issues = recover_finished_agent_invocations(
            td,
            entry,
            int(manifest.protocol.get("max_tokens", 20480)),
            role_budgets=agent_budgets(manifest),
            allow_generation_recovery=bool(
                getattr(manifest, "experiment", {}).get("smoke_run", False)
                or _generation_recovery_available(entry)
            ),
        )
        write_json(state_path,state)
        if recovery_issues:
            _block(entry,"Agent invocation recovery failed")
            entry["issues"]=recovery_issues
            state["status"]="blocked"
            write_json(state_path,state)
            print(
                f"{task.task_id}: Agent invocation recovery failed: "
                +"; ".join(recovery_issues),
                file=sys.stderr,
            )
            return 2
        if _effective_status(entry)=="complete":
            issues=completed_task_gate(
                root,td,task,manifest,entry,next_task_id=next_task_id
            )
            if issues:
                _block(entry,"completed task gate failed")
                entry["issues"]=issues
                state["status"]="blocked"
                write_json(state_path,state)
                print(f"{task.task_id}: completed task gate failed: {'; '.join(issues)}",file=sys.stderr)
                return 2
            if entry.get("status")!="complete":
                entry["status"]="complete"; write_json(state_path,state)
            continue
        env=dict(campaign_env)
        env["ASPIRE_TASK_ID"] = task.task_id
        env["ASPIRE_SIM_PHASE"] = "campaign"
        if task.scene_usd is not None:
            env["ASPIRE_SCENE_USD"] = str(task.scene_usd)
        invocation_issues = agent_invocation_gate(
            td,
            int(manifest.protocol.get("max_tokens", 20480)),
            role_budgets=agent_budgets(manifest),
        )
        if invocation_issues:
            _block(entry,"Agent invocation gate failed")
            entry["issues"]=invocation_issues
            state["status"]="blocked"
            write_json(state_path,state)
            print(
                f"{task.task_id}: Agent invocation gate failed: "
                +"; ".join(invocation_issues),
                file=sys.stderr,
            )
            return 2
        if not entry.get("input_library_sha256"):
            entry["input_library_sha256"]=digest(library)
            prior_snapshots=sorted((root/"skill-library"/"snapshots").glob("library_*"))
            if prior_snapshots:
                entry["input_library_snapshot"]=str(prior_snapshots[-1])
            elif manifest.initial_skill_snapshot is not None:
                entry["input_library_snapshot"]={
                    "snapshot_id":manifest.initial_skill_snapshot.snapshot_id,
                    "origin":str(manifest.initial_skill_snapshot.path),
                    "snapshot_manifest_sha256":manifest.initial_skill_snapshot.snapshot_manifest_sha256,
                    "content_tree_sha256":manifest.initial_skill_snapshot.content_tree_sha256,
                }
            else:
                entry["input_library_snapshot"]=None
            write_json(state_path,state)
        if not _status_at_least(entry, "development_complete"):
            entry.update({"status":"development_running","started_at":now()}); write_json(state_path,state)
            try:
                _run_development_phases(
                    args, manifest, task, td, library, env, entry, state, state_path
                )
            except Exception as exc:
                _block(entry,str(exc)); state["status"]="blocked"; write_json(state_path,state); print(f"{task.task_id}: {exc}",file=sys.stderr); return 2
            if env.get("ASPIRE_STOP_AFTER_FIX") == "1":
                entry.update(status="fix_complete", finished_at=now())
                state.update(status="stopped_after_fix", finished_at=now())
                write_json(state_path, state)
                print(f"{task.task_id}: Fix handoff complete; requested stop before EvoSearch")
                return 0
            entry.update({"status":"development_complete","findings":str(td/"development"/"findings.md")}); write_json(state_path,state)
        issues=development_gate(td,task,manifest)
        if issues:
            _block(entry,"development incomplete"); entry["issues"]=issues; state["status"]="blocked"; write_json(state_path,state); print(f"{task.task_id}: development incomplete: {'; '.join(issues)}",file=sys.stderr); return 2
        if not _status_at_least(entry, "promotion_recorded"):
            entry["status"]="promotion_review"; write_json(state_path,state)
            try:
                run_promotion_review(
                    args,manifest,task,root,td,library,env,entry,state,state_path
                )
            except Exception as exc:
                _block(entry,str(exc)); state["status"]="blocked"; write_json(state_path,state); print(f"{task.task_id}: {exc}",file=sys.stderr); return 2
            entry["status"]="promotion_recorded"; write_json(state_path,state)
        promotion_issues=promotion_gate(root,td,task,library)
        if promotion_issues:
            _block(entry,"promotion gate failed"); entry["issues"]=promotion_issues; state["status"]="blocked"; write_json(state_path,state); print(f"{task.task_id}: promotion gate failed: {'; '.join(promotion_issues)}",file=sys.stderr); return 2
        if not _status_at_least(entry, "library_frozen"):
            try:
                frozen=td/"frozen"; frozen.mkdir(exist_ok=True)
                if not (frozen/"frozen-manifest.json").is_file(): freeze_library(args,manifest,task,root,td,library,env)
                if not entry.get("library_snapshot"):
                    workspace_manifest=json.loads(
                        (td/"reasoning"/"development"/"inputs"/"workspace-manifest.json").read_text()
                    )
                    snap, snap_hash = snapshot_library(
                        root, task, library, next_task_id=next_task_id,
                        tool_schema_sha256=workspace_manifest["tool_schema_sha256"],
                        initial_parent=(
                            entry.get("input_library_snapshot")
                            if isinstance(entry.get("input_library_snapshot"),dict)
                            else None
                        ),
                    )
                    entry.update({"library_snapshot": str(snap), "library_snapshot_sha256": snap_hash})
            except Exception as exc:
                _block(entry,str(exc)); state["status"]="blocked"; write_json(state_path,state); print(f"{task.task_id}: {exc}",file=sys.stderr); return 2
            entry["status"]="library_frozen"; write_json(state_path,state)
        freeze_issues=frozen_library_gate(td,task)
        snapshot_issues=skill_snapshot_gate(
            root,td,task,entry,next_task_id=next_task_id
        )
        if freeze_issues or snapshot_issues:
            issues=[*freeze_issues,*snapshot_issues]
            _block(entry,"skill freeze gate failed"); entry["issues"]=issues; state["status"]="blocked"; write_json(state_path,state); print(f"{task.task_id}: skill freeze gate failed: {'; '.join(issues)}",file=sys.stderr); return 2
        try:
            expected=["candidate_fix","candidate_evosearch"] if bool(manifest.protocol.get("evolutionary_search",False)) else ["candidate_fix"]
            idir=td/"validation"/"candidates"
            if not _status_at_least(entry, "validation_complete"):
                entry["status"] = "validation_running"; write_json(state_path, state)
                idir, expected=make_validation(args,manifest,task,root,td,env)
                entry["status"] = "validation_complete"; write_json(state_path, state)
            # One isolated code/seed watchdog timeout is scored evidence, not
            # a reason to discard every other validation seed or strand the
            # campaign.  The schema-v2 gate still verifies provenance for all
            # native runs that initialized the Tool API.
            vissues=validation_gate(
                idir, expected, task.validation,
                allow_policy_terminal_trials=True,
            )
            if vissues: raise RuntimeError("validation gate: "+"; ".join(vissues))
            summary=idir/"iter_summary.json"; outpol=td/"frozen"/"winner-policy.py"; rec=td/"validation"/"winner-record.json"
            if not _status_at_least(entry, "winner_frozen"):
                if outpol.exists() != rec.exists():
                    raise RuntimeError("partial winner freeze artifacts")
                if outpol.is_file() and rec.is_file():
                    wissues=winner_gate(rec,outpol,summary,expected,task.validation)
                    if wissues: raise RuntimeError("winner gate: "+"; ".join(wissues))
                    record=json.loads(rec.read_text())
                    entry.update({"status":"winner_selected","winner":record.get("winner")}); write_json(state_path,state)
                else:
                    cmd=[sys.executable,str(LIFT2/"select_winner.py"),"--summary",str(summary),"--output-policy",str(outpol),"--output-record",str(rec),"--expected-candidates",*expected]
                    run_native(cmd,td/"validation"/"select-winner.log",env,timeout_seconds=manifest.execution["timeout_seconds"])
                    record=json.loads(rec.read_text()); entry.update({"status":"winner_selected","winner":record.get("winner")}); write_json(state_path,state)
                wissues=winner_gate(rec,outpol,summary,expected,task.validation)
                if wissues: raise RuntimeError("winner gate: "+"; ".join(wissues))
                outpol.chmod(0o444)
                entry["status"] = "winner_frozen"; write_json(state_path, state)
            wissues=winner_gate(rec,outpol,summary,expected,task.validation)
            if wissues: raise RuntimeError("winner gate: "+"; ".join(wissues))
            if not _status_at_least(entry, "evaluation_complete"):
                entry["status"] = "evaluation_running"; write_json(state_path, state)
                run_evaluation(args,manifest,task,root,td,env,outpol)
                entry["status"] = "evaluation_complete"; write_json(state_path, state)
            eissues=evaluation_gate(
                td,task,bool(manifest.protocol.get("evolutionary_search",False))
            )
            if eissues: raise RuntimeError("evaluation gate: "+"; ".join(eissues))
        except Exception as exc:
            _block(entry, str(exc)); state["status"]="blocked"; write_json(state_path,state); print(f"{task.task_id}: {exc}",file=sys.stderr); return 2
        if not _status_at_least(entry,"final_report_ready"):
            entry["status"]="final_report_running"; write_json(state_path,state)
            try:
                build_final_report(args,manifest,task,root,td,entry)
                write_final_report_markdown(td)
                write_final_report_manifest(td)
                report_issues=final_report_gate(
                    td,task,bool(manifest.protocol.get("evolutionary_search",False))
                )
                if report_issues:
                    raise RuntimeError("final report gate: "+"; ".join(report_issues))
            except Exception as exc:
                _block(entry,str(exc)); state["status"]="blocked"; write_json(state_path,state); print(f"{task.task_id}: {exc}",file=sys.stderr); return 2
            entry["status"]="final_report_ready"; write_json(state_path,state)
        report_issues=final_report_gate(
            td,task,bool(manifest.protocol.get("evolutionary_search",False))
        )
        if report_issues:
            _block(entry,"final report gate failed"); entry["issues"]=report_issues; state["status"]="blocked"; write_json(state_path,state); print(f"{task.task_id}: final report gate failed: {'; '.join(report_issues)}",file=sys.stderr); return 2
        entry.update({"status":"complete","finished_at":now()}); write_json(state_path,state)
    if state.get("status")!="complete":
        state.update({"status":"complete","finished_at":now()}); write_json(state_path,state)
    return 0

if __name__ == "__main__":
    if os.environ.get("ROBOLAB_BENCHMARK_ENTRY") != "1" and os.environ.get("ROBOLAB_ALLOW_LEGACY_LAUNCH") != "1":
        raise SystemExit("Legacy entry disabled. Use scripts/benchmark.py run --architecture aspire|capx; historical reproduction requires ROBOLAB_ALLOW_LEGACY_LAUNCH=1.")
    raise SystemExit(main())
