#!/usr/bin/env python3
"""Run single-skill, multi-skill, and zero-shot ASPIRE batches in order."""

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

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from robolab.benchmark.aspire_experiment_manifest import (
    BATCH_ORDER,
    AspireExperimentManifest,
    load_experiment_manifest,
)
from robolab.benchmark.campaign_manifest import load_campaign_manifest
from robolab.benchmark.skill_snapshot import (
    SkillSnapshotReference,
    file_sha256,
    load_skill_snapshot_reference,
    skill_snapshot_reference_to_dict,
    snapshot_content_sha256,
)
from scripts import run_aspire_campaign as base
from scripts import run_aspire_transfer as transfer


def experiment_source_paths() -> dict[str, Path]:
    return {
        **transfer.transfer_source_paths(),
        "experiment_controller": Path(__file__).resolve(),
        "experiment_manifest_loader": (
            PROJECT_ROOT / "robolab/benchmark/aspire_experiment_manifest.py"
        ),
    }


def _reference_fields(reference: SkillSnapshotReference) -> dict[str, str]:
    return {
        "path": str(reference.path),
        "snapshot_manifest_sha256": reference.snapshot_manifest_sha256,
        "content_tree_sha256": reference.content_tree_sha256,
    }


def _snapshot_reference(path: Path) -> SkillSnapshotReference:
    manifest_path = path / "snapshot-manifest.json"
    return load_skill_snapshot_reference(
        {
            "path": str(path),
            "snapshot_manifest_sha256": file_sha256(manifest_path),
            "content_tree_sha256": snapshot_content_sha256(path),
        },
        project_root=PROJECT_ROOT,
    )


def _prepare_root(
    args: argparse.Namespace,
    manifest: AspireExperimentManifest,
    root: Path,
) -> None:
    manifest_copy = root / "manifest.yaml"
    if not manifest_copy.exists():
        shutil.copy2(manifest.path, manifest_copy)
    elif file_sha256(manifest_copy) != file_sha256(manifest.path):
        raise RuntimeError("frozen experiment manifest copy changed")
    protocol = {
        "schema_version": 1,
        "experiment_type": "aspire_skill_evolution",
        "manifest": str(manifest.path),
        "manifest_sha256": file_sha256(manifest.path),
        "service_config": str(Path(args.service_config).resolve()),
        "service_config_sha256": file_sha256(Path(args.service_config).resolve()),
        "preflight_report_sha256": file_sha256(root / "preflight-report.json"),
        "batch_order": list(BATCH_ORDER),
        "templates": {
            "single_skill": {
                "path": str(manifest.single_skill_path),
                "sha256": file_sha256(manifest.single_skill_path),
            },
            "multi_skill": {
                "path": str(manifest.multi_skill_path),
                "sha256": file_sha256(manifest.multi_skill_path),
            },
            "zero_shot": {
                "path": str(manifest.zero_shot_path),
                "sha256": file_sha256(manifest.zero_shot_path),
            },
        },
        "source_sha256": {
            name: base.digest(path) for name, path in experiment_source_paths().items()
        },
    }
    protocol_path = root / "protocol-manifest.json"
    if protocol_path.is_file():
        if json.loads(protocol_path.read_text(encoding="utf-8")) != protocol:
            raise RuntimeError("resume experiment contract differs from protocol manifest")
        if file_sha256(manifest_copy) != protocol["manifest_sha256"]:
            raise RuntimeError("frozen experiment manifest copy changed")
    else:
        base.write_json(protocol_path, protocol)
    (root / "batches").mkdir(exist_ok=True)


def _materialize_manifest(
    *,
    template: Path,
    output: Path,
    batch: str,
    input_snapshot: SkillSnapshotReference | None,
) -> Path:
    payload = yaml.safe_load(template.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise TypeError(f"batch template is not a mapping: {template}")
    if batch == "single_skill":
        if input_snapshot is not None or payload.get("initial_skill_snapshot") is not None:
            raise RuntimeError("single_skill cannot consume a prior snapshot")
    elif batch == "multi_skill":
        if input_snapshot is None:
            raise RuntimeError("multi_skill requires the single_skill output snapshot")
        if payload.get("initial_skill_snapshot") is not None:
            raise RuntimeError("multi_skill template already contains a snapshot")
        payload["initial_skill_snapshot"] = _reference_fields(input_snapshot)
    elif batch == "zero_shot":
        if input_snapshot is None:
            raise RuntimeError("zero_shot requires the multi_skill output snapshot")
        if payload.get("source_snapshot") != "previous_batch":
            raise RuntimeError("zero_shot template source must be previous_batch")
        payload["source_snapshot"] = _reference_fields(input_snapshot)
    else:
        raise ValueError(batch)
    content = yaml.safe_dump(payload, sort_keys=False)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.is_file():
        if output.read_text(encoding="utf-8") != content:
            raise RuntimeError(f"resolved manifest changed during resume: {output}")
    else:
        output.write_text(content, encoding="utf-8")
    return output


def _run_child(
    *,
    batch: str,
    manifest_path: Path,
    campaign_root: Path,
    service_config: Path,
    log: Path,
) -> None:
    script = (
        PROJECT_ROOT / "scripts/run_aspire_transfer.py"
        if batch == "zero_shot"
        else PROJECT_ROOT / "scripts/run_aspire_campaign.py"
    )
    command = [
        sys.executable,
        str(script),
        str(manifest_path),
        "--campaign-root",
        str(campaign_root),
        "--service-config",
        str(service_config),
    ]
    if campaign_root.exists() and any(campaign_root.iterdir()):
        command.append("--resume")
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8", buffering=1) as stream:
        stream.write(f"[{base.now()}] launch: {command}\n")
        completed = subprocess.run(
            command,
            cwd=PROJECT_ROOT,
            stdout=stream,
            stderr=subprocess.STDOUT,
            check=False,
        )
        stream.write(f"[{base.now()}] exit: {completed.returncode}\n")
    if completed.returncode != 0:
        raise RuntimeError(
            f"{batch} child controller exited {completed.returncode}; see {log}"
        )


def _completed_child_state(campaign_root: Path) -> dict[str, Any]:
    state_path = campaign_root / "controller-state.json"
    if not state_path.is_file():
        raise RuntimeError(f"child controller has no state: {campaign_root}")
    state = json.loads(state_path.read_text(encoding="utf-8"))
    if state.get("status") != "complete":
        raise RuntimeError(f"child controller is not complete: {campaign_root}")
    return state


def _adaptive_output_snapshot(
    resolved_manifest: Path, campaign_root: Path
) -> SkillSnapshotReference:
    child_manifest = load_campaign_manifest(resolved_manifest)
    state = _completed_child_state(campaign_root)
    last_task = child_manifest.tasks[-1]
    entry = (state.get("tasks") or {}).get(last_task.task_id) or {}
    snapshot_path = Path(str(entry.get("library_snapshot") or ""))
    if not snapshot_path.is_dir():
        raise RuntimeError("adaptive batch did not publish its final skill snapshot")
    reference = _snapshot_reference(snapshot_path)
    if entry.get("library_snapshot_sha256") != reference.content_tree_sha256:
        raise RuntimeError("adaptive batch state has the wrong final snapshot hash")
    return reference


def _batch_report_records(
    batch: str, resolved_manifest: Path, campaign_root: Path
) -> dict[str, Any]:
    if batch == "zero_shot":
        child_manifest = transfer.load_transfer_manifest(resolved_manifest)
        campaign_report_path = campaign_root / "final-report.json"
        if not campaign_report_path.is_file():
            raise RuntimeError("zero_shot child omitted its campaign report")
        campaign_report = json.loads(campaign_report_path.read_text(encoding="utf-8"))
        if (
            campaign_report.get("status") != "complete"
            or campaign_report.get("campaign_type") != "zero_shot_transfer"
        ):
            raise RuntimeError("zero_shot child campaign report is not complete")
    else:
        child_manifest = load_campaign_manifest(resolved_manifest)
        campaign_report_path = None

    task_reports = []
    for task in child_manifest.tasks:
        task_root = campaign_root / "tasks" / task.task_id
        structured = task_root / "final-report.json"
        narrative = task_root / "final-report.md"
        report_manifest_path = task_root / "final-report-manifest.json"
        if not all(
            path.is_file() and path.stat().st_size > 0
            for path in (structured, narrative, report_manifest_path)
        ):
            raise RuntimeError(f"{batch} task {task.task_id} has incomplete reports")
        report = json.loads(structured.read_text(encoding="utf-8"))
        if report.get("task_id") != task.task_id or report.get("status") != "complete":
            raise RuntimeError(f"{batch} task {task.task_id} report is not complete")
        report_manifest = json.loads(report_manifest_path.read_text(encoding="utf-8"))
        if report_manifest.get("structured_report_sha256") != file_sha256(structured):
            raise RuntimeError(f"{batch} task {task.task_id} structured report hash mismatch")
        if report_manifest.get("narrative_report_sha256") != file_sha256(narrative):
            raise RuntimeError(f"{batch} task {task.task_id} narrative report hash mismatch")
        task_reports.append(
            {
                "task_id": task.task_id,
                "structured": base._artifact_record(structured),
                "narrative": base._artifact_record(narrative),
                "manifest": base._artifact_record(report_manifest_path),
            }
        )
    return {
        "campaign": (
            base._artifact_record(campaign_report_path)
            if campaign_report_path is not None
            else None
        ),
        "tasks": task_reports,
    }


def _validate_completed_stage(
    batch: str,
    entry: dict[str, Any],
    resolved_manifest: Path,
    campaign_root: Path,
) -> SkillSnapshotReference | None:
    _completed_child_state(campaign_root)
    if entry.get("resolved_manifest_sha256") != file_sha256(resolved_manifest):
        raise RuntimeError(f"{batch} resolved manifest hash changed")
    reports = _batch_report_records(batch, resolved_manifest, campaign_root)
    if entry.get("reports") != reports:
        raise RuntimeError(f"{batch} report provenance changed")
    if batch == "zero_shot":
        report = campaign_root / "final-report.json"
        if entry.get("final_report_sha256") != file_sha256(report):
            raise RuntimeError("zero_shot campaign report hash changed")
        return None
    reference = _adaptive_output_snapshot(resolved_manifest, campaign_root)
    if entry.get("output_snapshot") != skill_snapshot_reference_to_dict(reference):
        raise RuntimeError(f"{batch} output snapshot provenance changed")
    return reference


def _write_final_report(
    manifest: AspireExperimentManifest, root: Path, state: dict[str, Any]
) -> None:
    output = root / "final-report.json"
    batches = []
    for name in BATCH_ORDER:
        entry = state["batches"][name]
        batch_root = root / "batches" / name
        batches.append(
            {
                "batch": name,
                "resolved_manifest": base._artifact_record(
                    batch_root / "resolved-manifest.yaml"
                ),
                "controller_state": base._artifact_record(
                    batch_root / "campaign/controller-state.json"
                ),
                "input_snapshot": entry.get("input_snapshot"),
                "output_snapshot": entry.get("output_snapshot"),
                "reports": entry.get("reports"),
            }
        )
    report = {
        "schema_version": 2,
        "experiment_type": "aspire_skill_evolution",
        "status": "complete",
        "generated_at": base.now(),
        "batch_order": list(BATCH_ORDER),
        "batches": batches,
    }
    if output.is_file():
        existing = json.loads(output.read_text(encoding="utf-8"))
        existing.pop("generated_at", None)
        report_without_time = dict(report)
        report_without_time.pop("generated_at", None)
        if existing != report_without_time:
            raise RuntimeError("experiment final report changed during resume")
        return
    base.write_json(output, report)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--experiment-root", type=Path)
    parser.add_argument(
        "--service-config",
        type=Path,
        default=Path("configs/agent_tools/services_remote_models.yaml"),
    )
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args()
    manifest = load_experiment_manifest(args.manifest)
    root = (
        args.experiment_root
        or PROJECT_ROOT
        / "outputs"
        / f"{manifest.path.stem}_{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    ).resolve()
    if root.exists() and any(root.iterdir()) and not args.resume:
        raise SystemExit(f"experiment root is non-empty; use --resume: {root}")

    preflight = base.build_preflight_report(args, manifest)
    preflight.update(
        {
            "experiment_type": "aspire_skill_evolution",
            "experiment_root": str(root),
            "batch_order": list(BATCH_ORDER),
        }
    )
    preflight["source_sha256"] = {
        name: base.digest(path) for name, path in experiment_source_paths().items()
    }
    if args.preflight_only:
        print(json.dumps(preflight, indent=2, sort_keys=True))
        return 0 if preflight["status"] == "passed" else 2
    if preflight["status"] != "passed":
        raise SystemExit("experiment preflight failed: " + "; ".join(preflight["issues"]))

    root.mkdir(parents=True, exist_ok=True)
    lock = (root / "controller.lock").open("a+")
    try:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit(f"experiment controller is already running: {root}")
    preflight_path = root / "preflight-report.json"
    if preflight_path.is_file():
        if json.loads(preflight_path.read_text(encoding="utf-8")) != preflight:
            raise SystemExit("resume experiment preflight contract differs")
    else:
        base.write_json(preflight_path, preflight)
    _prepare_root(args, manifest, root)

    state_path = root / "controller-state.json"
    if args.resume and not state_path.is_file():
        raise SystemExit("cannot resume experiment without controller-state.json")
    state = (
        json.loads(state_path.read_text(encoding="utf-8"))
        if args.resume
        else {
            "schema_version": 1,
            "experiment_type": "aspire_skill_evolution",
            "status": "running",
            "batches": {},
        }
    )
    if not state_path.is_file():
        base.write_json(state_path, state)

    input_snapshot: SkillSnapshotReference | None = None
    templates = {
        "single_skill": manifest.single_skill_path,
        "multi_skill": manifest.multi_skill_path,
        "zero_shot": manifest.zero_shot_path,
    }
    for batch in BATCH_ORDER:
        entry = state["batches"].setdefault(batch, {})
        batch_root = root / "batches" / batch
        resolved = _materialize_manifest(
            template=templates[batch],
            output=batch_root / "resolved-manifest.yaml",
            batch=batch,
            input_snapshot=input_snapshot,
        )
        campaign_root = batch_root / "campaign"
        if entry.get("status") == "complete":
            expected_input = (
                skill_snapshot_reference_to_dict(input_snapshot)
                if input_snapshot is not None
                else None
            )
            if entry.get("input_snapshot") != expected_input:
                raise RuntimeError(f"{batch} input snapshot provenance changed")
            output_snapshot = _validate_completed_stage(
                batch, entry, resolved, campaign_root
            )
            if output_snapshot is not None:
                input_snapshot = output_snapshot
            continue
        entry.update(
            {
                "status": "running",
                "started_at": entry.get("started_at") or base.now(),
                "input_snapshot": (
                    skill_snapshot_reference_to_dict(input_snapshot)
                    if input_snapshot is not None
                    else None
                ),
                "resolved_manifest": str(resolved),
                "resolved_manifest_sha256": file_sha256(resolved),
            }
        )
        base.write_json(state_path, state)
        try:
            _run_child(
                batch=batch,
                manifest_path=resolved,
                campaign_root=campaign_root,
                service_config=Path(args.service_config).resolve(),
                log=batch_root / "controller.log",
            )
            _completed_child_state(campaign_root)
            entry["reports"] = _batch_report_records(
                batch, resolved, campaign_root
            )
            if batch == "zero_shot":
                report = campaign_root / "final-report.json"
                entry["final_report_sha256"] = file_sha256(report)
            else:
                output_snapshot = _adaptive_output_snapshot(resolved, campaign_root)
                entry["output_snapshot"] = skill_snapshot_reference_to_dict(
                    output_snapshot
                )
                input_snapshot = output_snapshot
            entry.update({"status": "complete", "finished_at": base.now()})
            base.write_json(state_path, state)
        except Exception as exc:
            entry.update(
                {
                    "status": "blocked",
                    "reason": str(exc),
                    "blocked_at": base.now(),
                }
            )
            base.write_json(state_path, state)
            print(f"{batch}: {exc}", file=sys.stderr)
            return 2
    if state.get("status") != "complete":
        state.update({"status": "complete", "finished_at": base.now()})
        base.write_json(state_path, state)
    _write_final_report(manifest, root, state)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
