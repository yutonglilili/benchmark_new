#!/usr/bin/env python3
"""Run frozen-snapshot ASPIRE zero-shot transfer on Lift2 tasks."""

from __future__ import annotations

import argparse
import fcntl
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from robolab.benchmark.aspire_protocol import AspireProtocol
from robolab.benchmark.aspire_transfer_manifest import (
    TransferManifest,
    load_transfer_manifest,
    transfer_manifest_to_dict,
)
from robolab.benchmark.aspire_workspace import prepare_task_agent_workspace
from robolab.benchmark.skill_snapshot import (
    file_sha256,
    skill_snapshot_reference_to_dict,
    snapshot_content_sha256,
)
from scripts import run_aspire_campaign as base


TRANSFER_STATUS_ORDER = (
    "codegen_running",
    "policy_frozen",
    "evaluation_running",
    "evaluation_complete",
    "final_report_running",
    "final_report_ready",
    "complete",
)


def transfer_source_paths() -> dict[str, Path]:
    return {
        **base.protocol_source_paths(),
        "transfer_controller": Path(__file__).resolve(),
        "transfer_manifest_loader": (
            PROJECT_ROOT / "robolab/benchmark/aspire_transfer_manifest.py"
        ),
        "skill_snapshot_contract": PROJECT_ROOT / "robolab/benchmark/skill_snapshot.py",
    }


def _make_tree_read_only(path: Path) -> None:
    for item in path.rglob("*"):
        item.chmod(0o555 if item.is_dir() else 0o444)
    path.chmod(0o555)


def _effective_status(entry: dict[str, Any]) -> str | None:
    if entry.get("status") == "blocked":
        return entry.get("resume_status")
    return entry.get("status")


def _status_at_least(entry: dict[str, Any], milestone: str) -> bool:
    status = _effective_status(entry)
    return (
        status in TRANSFER_STATUS_ORDER
        and TRANSFER_STATUS_ORDER.index(status) >= TRANSFER_STATUS_ORDER.index(milestone)
    )


def _block(entry: dict[str, Any], error: Exception) -> None:
    entry.update(
        {
            "status": "blocked",
            "resume_status": _effective_status(entry),
            "reason": str(error),
            "blocked_at": base.now(),
        }
    )


def _prepare_root(
    args: argparse.Namespace,
    manifest: TransferManifest,
    root: Path,
) -> Path:
    frozen_library = root / "skill-library" / "frozen-source"
    source = manifest.source_snapshot
    if not frozen_library.exists():
        frozen_library.parent.mkdir(parents=True, exist_ok=True)
        staging = frozen_library.with_name(".frozen-source.staging")
        if staging.exists():
            shutil.rmtree(staging)
        shutil.copytree(source.path, staging)
        if snapshot_content_sha256(staging) != source.content_tree_sha256:
            raise RuntimeError("copied zero-shot source snapshot content hash mismatch")
        if file_sha256(staging / "snapshot-manifest.json") != source.snapshot_manifest_sha256:
            raise RuntimeError("copied zero-shot source snapshot manifest hash mismatch")
        _make_tree_read_only(staging)
        staging.replace(frozen_library)
    if snapshot_content_sha256(frozen_library) != source.content_tree_sha256:
        raise RuntimeError("frozen zero-shot source snapshot changed")
    if file_sha256(frozen_library / "snapshot-manifest.json") != source.snapshot_manifest_sha256:
        raise RuntimeError("frozen zero-shot source snapshot manifest changed")

    manifest_copy = root / "manifest.yaml"
    if not manifest_copy.exists():
        shutil.copy2(manifest.path, manifest_copy)
    elif file_sha256(manifest_copy) != file_sha256(manifest.path):
        raise RuntimeError("frozen zero-shot manifest copy changed")
    protocol = {
        "schema_version": 1,
        "campaign_type": "zero_shot_transfer",
        "manifest": str(manifest.path),
        "manifest_sha256": file_sha256(manifest.path),
        "service_config": str(Path(args.service_config).resolve()),
        "service_config_sha256": file_sha256(Path(args.service_config).resolve()),
        "preflight_report_sha256": file_sha256(root / "preflight-report.json"),
        "source_snapshot": {
            **skill_snapshot_reference_to_dict(source),
            "frozen_copy": str(frozen_library),
        },
        "normalized_manifest": transfer_manifest_to_dict(manifest),
        "source_sha256": {
            name: base.digest(path) for name, path in transfer_source_paths().items()
        },
    }
    protocol_path = root / "protocol-manifest.json"
    if protocol_path.is_file():
        if json.loads(protocol_path.read_text(encoding="utf-8")) != protocol:
            raise RuntimeError("resume contract differs from zero-shot protocol-manifest.json")
        if file_sha256(manifest_copy) != protocol["manifest_sha256"]:
            raise RuntimeError("frozen zero-shot manifest copy changed")
    else:
        base.write_json(protocol_path, protocol)

    (root / "tasks").mkdir(exist_ok=True)
    for task in manifest.tasks:
        task_root = root / "tasks" / task.task_id
        task_root.mkdir(parents=True, exist_ok=True)
        for instance_id in task.evaluation:
            (task_root / "evaluation" / f"seed_{instance_id:02d}").mkdir(
                parents=True, exist_ok=True
            )
    return frozen_library


def _codegen_gate(
    task_root: Path,
    task,
    manifest: TransferManifest,
    frozen_library: Path,
    entry: dict[str, Any],
) -> list[str]:
    issues = base.agent_invocation_gate(
        task_root, int(manifest.protocol["max_tokens"])
    )
    policy = task_root / "frozen" / "winner-policy.py"
    record_path = task_root / "frozen" / "zero-shot-codegen-manifest.json"
    workspace_manifest = (
        task_root / "reasoning/zero-shot-codegen/inputs/workspace-manifest.json"
    )
    if not policy.is_file():
        issues.append("missing frozen zero-shot policy")
    else:
        try:
            base._require_executable_policy(policy, base._task_tool_names(task))
        except Exception as exc:
            issues.append(f"invalid frozen zero-shot policy: {exc}")
    if not record_path.is_file():
        issues.append("missing zero-shot codegen manifest")
        return issues
    try:
        record = json.loads(record_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [*issues, f"invalid zero-shot codegen manifest: {exc}"]
    if record.get("task_id") != task.task_id:
        issues.append("zero-shot codegen task mismatch")
    if policy.is_file() and record.get("policy_sha256") != base.digest(policy):
        issues.append("zero-shot codegen policy hash mismatch")
    if record.get("source_snapshot_content_sha256") != manifest.source_snapshot.content_tree_sha256:
        issues.append("zero-shot codegen source snapshot mismatch")
    if snapshot_content_sha256(frozen_library) != manifest.source_snapshot.content_tree_sha256:
        issues.append("zero-shot frozen library changed after codegen")
    if not workspace_manifest.is_file() or record.get("workspace_manifest_sha256") != base.digest(workspace_manifest):
        issues.append("zero-shot codegen workspace manifest mismatch")
    session = (entry.get("agent_sessions") or {}).get("zero-shot-codegen") or {}
    if session.get("turns") != 1:
        issues.append("zero-shot codegen must have exactly one completed Agent turn")
    invocation_manifests = sorted(
        (task_root / "agent-invocations/zero-shot-codegen").glob(
            "turn_*/invocation.json"
        )
    )
    if len(invocation_manifests) != 1:
        issues.append(
            "zero-shot codegen must have exactly one Agent invocation manifest"
        )
    elif record.get("agent_invocation_sha256") != base.digest(
        invocation_manifests[0]
    ):
        issues.append("zero-shot codegen Agent invocation hash mismatch")
    if any((task_root / name).exists() for name in ("development", "validation", "promotion")):
        issues.append("zero-shot task contains forbidden adaptation directories")
    return issues


def run_zero_shot_codegen(
    args: argparse.Namespace,
    manifest: TransferManifest,
    task,
    task_root: Path,
    frozen_library: Path,
    env: dict[str, str],
    entry: dict[str, Any],
    state: dict[str, Any],
    state_path: Path,
) -> Path:
    frozen = task_root / "frozen"
    policy = frozen / "winner-policy.py"
    codegen_manifest = frozen / "zero-shot-codegen-manifest.json"
    if policy.is_file() and codegen_manifest.is_file():
        issues = _codegen_gate(task_root, task, manifest, frozen_library, entry)
        if issues:
            raise RuntimeError("zero-shot codegen gate: " + "; ".join(issues))
        return policy
    if policy.exists() and not policy.is_file():
        raise RuntimeError("zero-shot frozen policy path is not a file")
    if codegen_manifest.exists() and not codegen_manifest.is_file():
        raise RuntimeError("zero-shot codegen manifest path is not a file")
    if codegen_manifest.is_file() and not policy.is_file():
        raise RuntimeError("partial zero-shot policy freeze artifacts")
    recover_partial_freeze = policy.is_file() and not codegen_manifest.is_file()

    workspace = task_root / "reasoning" / "zero-shot-codegen"
    prepare_task_agent_workspace(
        task_file=task.task_file,
        skill_library=frozen_library,
        workspace=workspace,
    )
    if any((workspace / "evidence").rglob("*")):
        raise RuntimeError("zero-shot codegen workspace unexpectedly contains evidence")
    output = workspace / "outputs" / "zero_shot_code.py"
    session = (entry.get("agent_sessions") or {}).get("zero-shot-codegen") or {}
    if not output.is_file():
        if session.get("started_once"):
            raise RuntimeError(
                "zero-shot codegen was already attempted and produced no recoverable policy"
            )
        base._agent_turn(
            prompt=(
                "Act as the ASPIRE frozen-transfer code-generation Actor. Read only "
                "inputs/task.md, inputs/api-reference.md, inputs/tool-spec.json, and "
                "inputs/skills/. There is deliberately no development evidence. Write "
                "exactly one complete executable policy to outputs/zero_shot_code.py. "
                "Do not create findings, candidates, retries, tests, or skill updates. "
                "The Controller will freeze this first program and execute it unchanged "
                "on every hidden evaluation seed; you will receive no execution feedback. "
                + base.POLICY_RUNTIME_INSTRUCTIONS
            ),
            role="zero-shot-codegen",
            log=task_root / "zero-shot-codegen.log",
            workspace=workspace,
            model=args.model or manifest.protocol["model"],
            manifest=manifest,
            env=env,
            entry=entry,
            state=state,
            state_path=state_path,
        )
    elif not session.get("started_once"):
        raise RuntimeError("unattributed zero-shot policy exists without an Agent invocation")
    base._require_executable_policy(output, base._task_tool_names(task))
    session = (entry.get("agent_sessions") or {}).get("zero-shot-codegen") or {}
    invocation_path = (
        task_root / "agent-invocations/zero-shot-codegen/turn_001/invocation.json"
    )
    if session.get("started_once") and session.get("turns") == 0:
        if not invocation_path.is_file():
            raise RuntimeError("zero-shot Agent recovery is missing its invocation record")
        invocation = json.loads(invocation_path.read_text(encoding="utf-8"))
        invocation.update(
            {
                "status": "recovered_from_output",
                "finished_at": base.now(),
            }
        )
        base.write_json(invocation_path, invocation)
        session.update(
            {
                "turns": 1,
                "status": "recovered_from_output",
                "last_finished_at": base.now(),
            }
        )
        base.write_json(state_path, state)
    if session.get("turns") != 1:
        raise RuntimeError("zero-shot policy generation did not complete exactly one Agent turn")
    if not invocation_path.is_file():
        raise RuntimeError("zero-shot policy generation is missing its invocation record")
    frozen.mkdir(exist_ok=True)
    if recover_partial_freeze:
        if policy.read_bytes() != output.read_bytes():
            raise RuntimeError(
                "partial zero-shot frozen policy differs from the first Agent output"
            )
    else:
        shutil.copy2(output, policy)
    policy.chmod(0o444)
    workspace_manifest = workspace / "inputs" / "workspace-manifest.json"
    base.write_json(
        codegen_manifest,
        {
            "schema_version": 1,
            "task_id": task.task_id,
            "generated_at": base.now(),
            "agent_role": "zero-shot-codegen",
            "agent_turns": 1,
            "agent_invocation_sha256": base.digest(invocation_path),
            "policy_sha256": base.digest(policy),
            "workspace_manifest_sha256": base.digest(workspace_manifest),
            "source_snapshot_id": manifest.source_snapshot.snapshot_id,
            "source_snapshot_manifest_sha256": (
                manifest.source_snapshot.snapshot_manifest_sha256
            ),
            "source_snapshot_content_sha256": (
                manifest.source_snapshot.content_tree_sha256
            ),
            "evaluation_ids": list(task.evaluation),
            "execution_feedback_seen": False,
        },
    )
    issues = _codegen_gate(task_root, task, manifest, frozen_library, entry)
    if issues:
        raise RuntimeError("zero-shot codegen gate: " + "; ".join(issues))
    return policy


def build_transfer_report(
    args: argparse.Namespace,
    manifest: TransferManifest,
    task,
    root: Path,
    task_root: Path,
    frozen_library: Path,
    entry: dict[str, Any],
) -> dict[str, Any]:
    policy = task_root / "frozen" / "winner-policy.py"
    evaluations = base._evaluation_records(
        task_root,
        task,
        expected_protocol="aspire_zero_shot_transfer",
    )
    success_count = sum(item["task_completed"] for item in evaluations)
    workspace_manifest = (
        task_root / "reasoning/zero-shot-codegen/inputs/workspace-manifest.json"
    )
    report = {
        "schema_version": 2,
        "campaign_type": "zero_shot_transfer",
        "task_id": task.task_id,
        "status": "complete",
        "generated_at": base.now(),
        "evaluation_ids": list(task.evaluation),
        "execution": manifest.execution,
        "protocol": manifest.protocol,
        "source_snapshot": {
            **skill_snapshot_reference_to_dict(manifest.source_snapshot),
            "frozen_copy": str(frozen_library),
            "frozen_content_sha256": snapshot_content_sha256(frozen_library),
            "frozen_manifest": base._artifact_record(
                frozen_library / "snapshot-manifest.json"
            ),
        },
        "policy": base._artifact_record(policy),
        "codegen_manifest": base._artifact_record(
            task_root / "frozen/zero-shot-codegen-manifest.json"
        ),
        "evaluation": {
            "success_count": success_count,
            "trial_count": len(evaluations),
            "success_rate": success_count / len(evaluations),
            "seeds": evaluations,
        },
        "provenance": {
            "preflight_report": base._artifact_record(root / "preflight-report.json"),
            "campaign_manifest": base._artifact_record(root / "manifest.yaml"),
            "protocol_manifest": base._artifact_record(root / "protocol-manifest.json"),
            "service_config": base._artifact_record(Path(args.service_config).resolve()),
            "task_definition": base._artifact_record(task.task_file),
            "scene_usd": base._artifact_record(task.scene_usd),
            "seed_file": base._artifact_record(task.seed_file),
            "tool_contract": base._artifact_record(
                PROJECT_ROOT / "configs/agent_tools/contracts/lift2_tool_contract.json"
            ),
            "selected_tool_workspace_manifest": base._artifact_record(
                workspace_manifest
            ),
            "source_files": {
                name: base._artifact_record(path)
                for name, path in transfer_source_paths().items()
            },
        },
        "agent_sessions": entry.get("agent_sessions", {}),
        "agent_usage": base.summarize_agent_usage(
            task_root, int(manifest.protocol["max_tokens"])
        ),
        "agent_invocations": [
            base._artifact_record(path)
            for path in sorted((task_root / "agent-invocations").rglob("*"))
            if path.is_file()
        ],
        "invariants": {
            "codegen_turns": 1,
            "execution_feedback_seen": False,
            "library_writable": False,
            "development_performed": False,
            "validation_performed": False,
            "promotion_performed": False,
        },
    }
    base.write_json(task_root / "final-report.json", report)
    return report


def run_report_agent(
    args: argparse.Namespace,
    manifest: TransferManifest,
    task,
    task_root: Path,
    frozen_library: Path,
    env: dict[str, str],
    entry: dict[str, Any],
    state: dict[str, Any],
    state_path: Path,
) -> None:
    narrative = task_root / "final-report.md"
    if narrative.is_file() and narrative.stat().st_size:
        return
    workspace = task_root / "reasoning" / "final-report"
    prepare_task_agent_workspace(
        task_file=task.task_file,
        skill_library=frozen_library,
        workspace=workspace,
    )
    shutil.copy2(task_root / "final-report.json", workspace / "evidence/final-report.json")
    output = workspace / "outputs/final-report.md"
    if not output.is_file() or not output.stat().st_size:
        base._agent_turn(
            prompt=(
                "Act as the ASPIRE frozen-transfer report writer. Read only inputs/ and "
                "evidence/final-report.json. Write outputs/final-report.md with the "
                "source snapshot hashes, one-shot policy hash, every evaluation seed "
                "outcome and failure reason, denominator, success rate, and any failures. "
                "Do not propose, edit, or retry policy code or update the skill library."
            ),
            role="zero-shot-report",
            log=task_root / "final-report-agent.log",
            workspace=workspace,
            model=args.model or manifest.protocol["model"],
            manifest=manifest,
            env=env,
            entry=entry,
            state=state,
            state_path=state_path,
        )
    base._copy_agent_file(output, narrative)
    base.write_json(
        task_root / "final-report-manifest.json",
        {
            "schema_version": 1,
            "structured_report_sha256": base.digest(task_root / "final-report.json"),
            "narrative_report_sha256": base.digest(narrative),
            "generated_at": base.now(),
        },
    )


def transfer_report_gate(
    manifest: TransferManifest,
    task,
    task_root: Path,
    frozen_library: Path,
    entry: dict[str, Any],
) -> list[str]:
    issues = _codegen_gate(task_root, task, manifest, frozen_library, entry)
    policy = task_root / "frozen/winner-policy.py"
    workspace_manifest = (
        task_root / "reasoning/zero-shot-codegen/inputs/workspace-manifest.json"
    )
    issues.extend(
        base.evaluation_gate(
            task_root,
            task,
            expected_protocol=AspireProtocol.ZERO_SHOT_TRANSFER.value,
            workspace_manifest=workspace_manifest,
            policy_path=policy,
        )
    )
    report_path = task_root / "final-report.json"
    narrative = task_root / "final-report.md"
    report_manifest_path = task_root / "final-report-manifest.json"
    if not report_path.is_file() or not narrative.is_file() or not report_manifest_path.is_file():
        return [*issues, "missing zero-shot final report artifacts"]
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
        report_manifest = json.loads(report_manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [*issues, f"invalid zero-shot final report JSON: {exc}"]
    if (
        report.get("schema_version") != 2
        or report.get("campaign_type") != "zero_shot_transfer"
        or report.get("status") != "complete"
    ):
        issues.append("zero-shot final report type/status mismatch")
    if report.get("evaluation_ids") != list(task.evaluation):
        issues.append("zero-shot final report denominator mismatch")
    seeds = (report.get("evaluation") or {}).get("seeds") or []
    if [item.get("instance_id") for item in seeds] != list(task.evaluation):
        issues.append("zero-shot final report seed mapping mismatch")
    if (report.get("evaluation") or {}).get("trial_count") != len(task.evaluation):
        issues.append("zero-shot final report trial count mismatch")
    if (report.get("policy") or {}).get("sha256") != base.digest(policy):
        issues.append("zero-shot final report policy hash mismatch")
    if any(item.get("executed_code_sha256") != base.digest(policy) for item in seeds):
        issues.append("zero-shot evaluation did not execute one unchanged policy")
    invariants = report.get("invariants") or {}
    if invariants != {
        "codegen_turns": 1,
        "execution_feedback_seen": False,
        "library_writable": False,
        "development_performed": False,
        "validation_performed": False,
        "promotion_performed": False,
    }:
        issues.append("zero-shot final report invariants mismatch")
    expected_usage = base.summarize_agent_usage(
        task_root, int(manifest.protocol["max_tokens"])
    )
    if report.get("agent_usage") != expected_usage:
        issues.append("zero-shot final report Agent usage summary mismatch")
    if expected_usage["budget_exceeded_invocations"]:
        issues.append("zero-shot final report contains Agent invocations over budget")

    def verify_artifacts(value: Any) -> None:
        if isinstance(value, dict):
            if {"path", "sha256", "bytes"} <= set(value):
                path = Path(str(value["path"]))
                if (
                    not path.is_file()
                    or base.digest(path) != value["sha256"]
                    or path.stat().st_size != value["bytes"]
                ):
                    issues.append(f"zero-shot report artifact changed or missing: {path}")
            else:
                for item in value.values():
                    verify_artifacts(item)
        elif isinstance(value, list):
            for item in value:
                verify_artifacts(item)

    verify_artifacts(report)
    if report_manifest.get("structured_report_sha256") != base.digest(report_path):
        issues.append("zero-shot structured report hash mismatch")
    if report_manifest.get("narrative_report_sha256") != base.digest(narrative):
        issues.append("zero-shot narrative report hash mismatch")
    return issues


def _write_campaign_report(
    manifest: TransferManifest, root: Path, state: dict[str, Any]
) -> None:
    output = root / "final-report.json"
    if output.is_file():
        existing = json.loads(output.read_text(encoding="utf-8"))
        expected_usage = base.summarize_agent_usage(
            root / "tasks", int(manifest.protocol["max_tokens"])
        )
        if (
            existing.get("schema_version") != 2
            or existing.get("campaign_type") != "zero_shot_transfer"
            or existing.get("status") != "complete"
            or existing.get("source_snapshot")
            != skill_snapshot_reference_to_dict(manifest.source_snapshot)
            or [item.get("task_id") for item in existing.get("tasks", [])]
            != [task.task_id for task in manifest.tasks]
            or existing.get("agent_usage") != expected_usage
        ):
            raise RuntimeError("existing zero-shot campaign report is inconsistent")
        for item in existing["tasks"]:
            record = item.get("report") or {}
            path = Path(str(record.get("path") or ""))
            if not path.is_file() or record.get("sha256") != base.digest(path):
                raise RuntimeError("zero-shot campaign report references changed task report")
        return
    task_reports = []
    total_success = 0
    total_trials = 0
    for task in manifest.tasks:
        report_path = root / "tasks" / task.task_id / "final-report.json"
        report = json.loads(report_path.read_text(encoding="utf-8"))
        evaluation = report["evaluation"]
        total_success += evaluation["success_count"]
        total_trials += evaluation["trial_count"]
        task_reports.append(
            {
                "task_id": task.task_id,
                "report": base._artifact_record(report_path),
                "success_count": evaluation["success_count"],
                "trial_count": evaluation["trial_count"],
            }
        )
    base.write_json(
        output,
        {
            "schema_version": 2,
            "campaign_type": "zero_shot_transfer",
            "status": "complete",
            "generated_at": base.now(),
            "source_snapshot": skill_snapshot_reference_to_dict(
                manifest.source_snapshot
            ),
            "task_count": len(task_reports),
            "success_count": total_success,
            "trial_count": total_trials,
            "success_rate": total_success / total_trials,
            "agent_usage": base.summarize_agent_usage(
                root / "tasks", int(manifest.protocol["max_tokens"])
            ),
            "tasks": task_reports,
            "controller_state_sha256_before_completion": base.digest(
                root / "controller-state.json"
            ),
        },
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--campaign-root", type=Path)
    parser.add_argument(
        "--service-config",
        type=Path,
        default=Path("configs/agent_tools/services_remote_models.yaml"),
    )
    parser.add_argument("--model")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args()
    manifest = load_transfer_manifest(args.manifest)
    if args.model is not None and args.model != manifest.protocol["model"]:
        raise SystemExit("--model must match the model pinned by the manifest")
    model = args.model or manifest.protocol["model"]
    root = (
        args.campaign_root
        or PROJECT_ROOT
        / "outputs"
        / f"{manifest.path.stem}_{model}_{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    ).resolve()
    if root.exists() and any(root.iterdir()) and not args.resume:
        raise SystemExit(f"transfer campaign root is non-empty; use --resume: {root}")

    preflight = base.build_preflight_report(args, manifest)
    preflight.update(
        {
            "campaign_type": "zero_shot_transfer",
            "campaign_root": str(root),
            "source_snapshot": skill_snapshot_reference_to_dict(
                manifest.source_snapshot
            ),
        }
    )
    preflight["source_sha256"] = {
        name: base.digest(path) for name, path in transfer_source_paths().items()
    }
    if args.preflight_only:
        print(json.dumps(preflight, indent=2, sort_keys=True))
        return 0 if preflight["status"] == "passed" else 2
    if preflight["status"] != "passed":
        raise SystemExit("preflight failed: " + "; ".join(preflight["issues"]))

    root.mkdir(parents=True, exist_ok=True)
    lock = (root / "controller.lock").open("a+")
    try:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit(f"transfer controller is already running: {root}")
    preflight_path = root / "preflight-report.json"
    if preflight_path.is_file():
        if json.loads(preflight_path.read_text(encoding="utf-8")) != preflight:
            raise SystemExit("resume transfer preflight contract differs")
    else:
        base.write_json(preflight_path, preflight)
    frozen_library = _prepare_root(args, manifest, root)

    state_path = root / "controller-state.json"
    if args.resume and not state_path.is_file():
        raise SystemExit("cannot resume transfer campaign without controller-state.json")
    state = (
        json.loads(state_path.read_text(encoding="utf-8"))
        if args.resume
        else {
            "schema_version": 1,
            "campaign_type": "zero_shot_transfer",
            "status": "running",
            "tasks": {},
        }
    )
    if not state_path.is_file():
        base.write_json(state_path, state)
    env = base.env_for(args, manifest, root)
    for task in manifest.tasks:
        task_root = base.task_dir(root, task)
        entry = state["tasks"].setdefault(task.task_id, {})
        try:
            recovery_issues = base.recover_finished_agent_invocations(
                task_root, entry, int(manifest.protocol["max_tokens"])
            )
            base.write_json(state_path, state)
            if recovery_issues:
                raise RuntimeError(
                    "Agent invocation recovery failed: " + "; ".join(recovery_issues)
                )
            invocation_issues = base.agent_invocation_gate(
                task_root, int(manifest.protocol["max_tokens"])
            )
            if invocation_issues:
                raise RuntimeError(
                    "Agent invocation gate: " + "; ".join(invocation_issues)
                )
            if _effective_status(entry) == "complete":
                report_issues = transfer_report_gate(
                    manifest, task, task_root, frozen_library, entry
                )
                if report_issues:
                    raise RuntimeError(
                        "completed zero-shot task gate: " + "; ".join(report_issues)
                    )
                continue
            if not _status_at_least(entry, "policy_frozen"):
                entry.update({"status": "codegen_running", "started_at": base.now()})
                base.write_json(state_path, state)
                run_zero_shot_codegen(
                    args,
                    manifest,
                    task,
                    task_root,
                    frozen_library,
                    env,
                    entry,
                    state,
                    state_path,
                )
                entry["status"] = "policy_frozen"
                base.write_json(state_path, state)
            codegen_issues = _codegen_gate(
                task_root, task, manifest, frozen_library, entry
            )
            if codegen_issues:
                raise RuntimeError(
                    "zero-shot codegen gate: " + "; ".join(codegen_issues)
                )
            if not _status_at_least(entry, "evaluation_complete"):
                entry["status"] = "evaluation_running"
                base.write_json(state_path, state)
                policy = task_root / "frozen/winner-policy.py"
                base.run_evaluation(
                    args,
                    manifest,
                    task,
                    root,
                    task_root,
                    env,
                    policy,
                    protocol_override=AspireProtocol.ZERO_SHOT_TRANSFER.value,
                )
                evaluation_issues = base.evaluation_gate(
                    task_root,
                    task,
                    expected_protocol=AspireProtocol.ZERO_SHOT_TRANSFER.value,
                    workspace_manifest=(
                        task_root
                        / "reasoning/zero-shot-codegen/inputs/workspace-manifest.json"
                    ),
                    policy_path=policy,
                )
                if evaluation_issues:
                    raise RuntimeError(
                        "zero-shot evaluation gate: " + "; ".join(evaluation_issues)
                    )
                entry["status"] = "evaluation_complete"
                base.write_json(state_path, state)
            evaluation_issues = base.evaluation_gate(
                task_root,
                task,
                expected_protocol=AspireProtocol.ZERO_SHOT_TRANSFER.value,
                workspace_manifest=(
                    task_root
                    / "reasoning/zero-shot-codegen/inputs/workspace-manifest.json"
                ),
                policy_path=task_root / "frozen/winner-policy.py",
            )
            if evaluation_issues:
                raise RuntimeError(
                    "zero-shot evaluation gate: " + "; ".join(evaluation_issues)
                )
            if not _status_at_least(entry, "final_report_ready"):
                entry["status"] = "final_report_running"
                base.write_json(state_path, state)
                build_transfer_report(
                    args, manifest, task, root, task_root, frozen_library, entry
                )
                run_report_agent(
                    args,
                    manifest,
                    task,
                    task_root,
                    frozen_library,
                    env,
                    entry,
                    state,
                    state_path,
                )
                build_transfer_report(
                    args, manifest, task, root, task_root, frozen_library, entry
                )
                base.write_json(
                    task_root / "final-report-manifest.json",
                    {
                        "schema_version": 1,
                        "structured_report_sha256": base.digest(
                            task_root / "final-report.json"
                        ),
                        "narrative_report_sha256": base.digest(
                            task_root / "final-report.md"
                        ),
                        "generated_at": base.now(),
                    },
                )
                report_issues = transfer_report_gate(
                    manifest, task, task_root, frozen_library, entry
                )
                if report_issues:
                    raise RuntimeError(
                        "zero-shot final report gate: " + "; ".join(report_issues)
                    )
                entry["status"] = "final_report_ready"
                base.write_json(state_path, state)
            report_issues = transfer_report_gate(
                manifest, task, task_root, frozen_library, entry
            )
            if report_issues:
                raise RuntimeError(
                    "zero-shot final report gate: " + "; ".join(report_issues)
                )
        except Exception as exc:
            _block(entry, exc)
            state["status"] = "blocked"
            base.write_json(state_path, state)
            print(f"{task.task_id}: {exc}", file=sys.stderr)
            return 2
        entry.update({"status": "complete", "finished_at": base.now()})
        base.write_json(state_path, state)
    try:
        _write_campaign_report(manifest, root, state)
    except Exception as exc:
        state.update(
            {"status": "blocked", "reason": str(exc), "blocked_at": base.now()}
        )
        base.write_json(state_path, state)
        print(f"zero-shot campaign report gate: {exc}", file=sys.stderr)
        return 2
    if state.get("status") != "complete":
        state.update({"status": "complete", "finished_at": base.now()})
        base.write_json(state_path, state)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
