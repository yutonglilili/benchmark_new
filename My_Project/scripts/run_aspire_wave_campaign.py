#!/usr/bin/env python3
"""Run parallel ASPIRE task waves with deterministic skill handoffs."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import signal
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from robolab.benchmark.aspire_wave_manifest import (
    AspireWave,
    AspireWaveManifest,
    load_wave_manifest,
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


REPOSITORY_SKILLS = PROJECT_ROOT / "policies/ASPIRE/aspire/sim/.claude/lift2/skills"


def _reference_fields(reference: SkillSnapshotReference) -> dict[str, str]:
    # CampaignManifest deliberately derives snapshot_id from its authenticated
    # manifest rather than accepting it as an unauthenticated input field.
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


def _queue_path(root: Path, manifest: AspireWaveManifest, wave: AspireWave) -> Path:
    identity = hashlib.sha256(str(root).encode("utf-8")).hexdigest()[:12]
    name = re.sub(r"[^A-Za-z0-9_.-]+", "-", wave.wave_id)
    return PROJECT_ROOT / "outputs/queues" / f"{manifest.path.stem}-{identity}-{name}.db"


def materialize_wave_manifest(
    manifest: AspireWaveManifest,
    wave: AspireWave,
    *,
    root: Path,
    output: Path,
    input_snapshot: SkillSnapshotReference | None,
) -> Path:
    payload = manifest.payload
    execution = payload["execution"]
    agent = payload["agent"]
    evolution = payload["evolution"]
    scheduler = payload["scheduler"]
    flat: dict[str, Any] = {
        "schema_version": 1,
        "suite": "lift2",
        "tasks": [dict(task) for task in wave.tasks],
        "execution": {
            "gpu_ids": list(execution["gpu_ids"][: min(execution["tasks_parallel"], len(wave.tasks))]),
            "isaac_processes": execution["isaac_processes_per_task"],
            "tasks_per_gpu": execution.get("tasks_per_gpu", 1),
            "cuda_mps": execution.get("cuda_mps", False),
            "envs_per_process": execution["envs_per_process"],
            "max_parallel_jobs": min(execution["tasks_parallel"], len(wave.tasks)),
            "timeout_seconds": execution["task_timeout_seconds"],
            "seed_timeout_seconds": execution["seed_timeout_seconds"],
            "retries": execution["retries"],
        },
        "scheduler": {
            "backend": "sqlite",
            "agent_workers": min(scheduler["agent_workers_per_wave"], len(wave.tasks)),
            "queue_path": str(_queue_path(root, manifest, wave)),
            "poll_interval_seconds": scheduler["poll_interval_seconds"],
            "lease_seconds": scheduler["lease_seconds"],
            "skill_sharing": "isolated",
            # Every task in a wave intentionally belongs to one skill family;
            # one_per_category would serialize the five tasks.
            "strategy": "fifo",
            "wave_id": wave.wave_id,
        },
        "protocol": {
            "fix_loop": evolution["fix_loop"],
            "evolutionary_search": evolution["evolutionary_search"],
            "model": agent["model"],
            "max_tokens": agent["max_tokens"],
            "reasoning_effort": agent["reasoning_effort"],
            "agent_budgets": dict(agent["agent_budgets"]),
            "agent_timeouts": dict(agent["agent_timeouts"]),
        },
        "experiment": {
            "fix_attempts_per_seed": evolution["fix_attempts_per_seed"],
            "candidates": evolution["candidates"],
            "max_iterations": evolution["max_iterations"],
            "smoke_run": evolution["smoke_run"],
            "success_threshold": evolution["success_threshold"],
            "run_exact_iterations": bool(
                evolution.get("run_exact_iterations", False)
            ),
        },
    }
    if evolution.get("fix_mode") == "shared_batch":
        flat["experiment"].update(fix_strategy="shared_batch", fix_rounds=evolution["fix_rounds"])
    if input_snapshot is not None:
        flat["initial_skill_snapshot"] = _reference_fields(input_snapshot)
    content = yaml.safe_dump(flat, sort_keys=False)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.is_file():
        if output.read_text(encoding="utf-8") != content:
            raise RuntimeError(f"resolved wave manifest changed during resume: {output}")
    else:
        output.write_text(content, encoding="utf-8")
    # Validate the exact artifact that the child will consume.
    load_campaign_manifest(output)
    return output


def _run_wave_child(
    manifest_path: Path,
    campaign_root: Path,
    service_config: Path,
    log_path: Path,
) -> None:
    command = [
        sys.executable,
        str(PROJECT_ROOT / "scripts/run_aspire_campaign.py"),
        str(manifest_path),
        "--campaign-root", str(campaign_root),
        "--service-config", str(service_config),
    ]
    if campaign_root.exists() and any(campaign_root.iterdir()):
        command.append("--resume")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8", buffering=1) as stream:
        stream.write(f"[{base.now()}] launch: {command}\n")
        process = subprocess.Popen(
            command,
            cwd=PROJECT_ROOT,
            stdout=stream,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            returncode = process.wait()
        finally:
            if process.poll() is None:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    process.wait()
        stream.write(f"[{base.now()}] exit: {returncode}\n")
    if returncode != 0:
        raise RuntimeError(
            f"wave child controller exited {returncode}; see {log_path}"
        )


def _raise_on_termination(signum: int, _frame: Any) -> None:
    """Route service-manager termination through normal cleanup/finally paths."""
    raise KeyboardInterrupt(f"received signal {signum}")


def _completed_task_snapshots(
    resolved_manifest: Path,
    campaign_root: Path,
    input_snapshot: SkillSnapshotReference | None,
) -> list[tuple[str, SkillSnapshotReference]]:
    parent_state_path = campaign_root / "parallel-controller-state.json"
    if not parent_state_path.is_file():
        raise RuntimeError("parallel wave omitted parallel-controller-state.json")
    parent_state = json.loads(parent_state_path.read_text(encoding="utf-8"))
    if parent_state.get("status") != "complete":
        raise RuntimeError("parallel wave controller is not complete")
    flat = load_campaign_manifest(resolved_manifest)
    result: list[tuple[str, SkillSnapshotReference]] = []
    for task in flat.tasks:
        child_root = campaign_root / "children" / task.task_id
        source_path = child_root / "skill-library/source-snapshot.json"
        if not source_path.is_file():
            raise RuntimeError(f"{task.task_id} omitted its input skill provenance")
        source = json.loads(source_path.read_text(encoding="utf-8"))
        if input_snapshot is None:
            expected_source = {
                "kind": "repository_seed",
                "path": str(REPOSITORY_SKILLS),
                "content_tree_sha256": snapshot_content_sha256(REPOSITORY_SKILLS),
            }
        else:
            expected_source = {
                "kind": "campaign_snapshot",
                **skill_snapshot_reference_to_dict(input_snapshot),
            }
        if source != expected_source:
            raise RuntimeError(f"{task.task_id} did not consume the wave input snapshot")
        state_path = child_root / "controller-state.json"
        if not state_path.is_file():
            raise RuntimeError(f"{task.task_id} omitted controller-state.json")
        state = json.loads(state_path.read_text(encoding="utf-8"))
        entry = (state.get("tasks") or {}).get(task.task_id) or {}
        if entry.get("status") != "complete" and entry.get("resume_status") != "complete":
            raise RuntimeError(f"{task.task_id} is not complete")
        snapshot_path = Path(str(entry.get("library_snapshot") or ""))
        if not snapshot_path.is_dir():
            raise RuntimeError(f"{task.task_id} did not publish a skill snapshot")
        reference = _snapshot_reference(snapshot_path)
        if entry.get("library_snapshot_sha256") != reference.content_tree_sha256:
            raise RuntimeError(f"{task.task_id} snapshot hash differs from controller state")
        result.append((task.task_id, reference))
    return result


def _content_files(path: Path) -> dict[str, Path]:
    files: dict[str, Path] = {}
    for item in sorted(path.rglob("*")):
        if item.is_symlink():
            raise RuntimeError(f"skill library contains a symlink: {item}")
        if not item.is_file():
            continue
        relative = item.relative_to(path).as_posix()
        if relative == "snapshot-manifest.json":
            continue
        files[relative] = item
    return files


def _make_writable(path: Path) -> None:
    if not path.exists():
        return
    for item in path.rglob("*"):
        item.chmod(0o755 if item.is_dir() else 0o644)
    path.chmod(0o755)


def _seal_tree(path: Path) -> None:
    for item in path.rglob("*"):
        item.chmod(0o555 if item.is_dir() else 0o444)
    path.chmod(0o555)


def _prepare_curator_workspace(
    *,
    root: Path,
    wave: AspireWave,
    wave_index: int,
    campaign_root: Path,
    base_library: Path,
) -> Path:
    """Build one immutable, evidence-complete workspace for a wave review."""
    workspace = root / "reasoning" / "skill-curator" / f"wave_{wave_index:03d}_{wave.wave_id}"
    inputs = workspace / "inputs"
    evidence = workspace / "evidence" / "tasks"
    outputs = workspace / "outputs"
    input_manifest = inputs / "wave.json"
    if not input_manifest.is_file():
        # A controller interruption may leave a partial read-only copy before
        # wave.json is committed.  Treat that missing sentinel as an
        # incomplete transaction and rebuild it deterministically on resume.
        if inputs.exists():
            _make_writable(inputs)
            shutil.rmtree(inputs)
        (inputs / "skills").parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(base_library, inputs / "skills")
        # Published snapshots are deliberately sealed read-only.  copytree
        # preserves those modes, so the copied directory must be made writable
        # before removing its provenance manifest from the Agent-visible skill
        # content.  This first appears from wave 2 onward because wave 1 starts
        # from the repository seed, which has no snapshot manifest.
        _make_writable(inputs / "skills")
        (inputs / "skills" / "snapshot-manifest.json").unlink(missing_ok=True)
        base.write_json(
            input_manifest,
            {
                "schema_version": 1,
                "wave_id": wave.wave_id,
                "wave_index": wave_index,
                "task_ids": [task["task_id"] for task in wave.tasks],
                "base_skill_content_sha256": snapshot_content_sha256(base_library),
            },
        )
        _seal_tree(inputs)
    evidence.mkdir(parents=True, exist_ok=True)
    for task in wave.tasks:
        task_id = str(task["task_id"])
        task_root = campaign_root / "children" / task_id / "tasks" / task_id
        target = evidence / task_id
        sentinel = target / "curator-evidence-manifest.json"
        if sentinel.is_file():
            continue
        if target.exists():
            _make_writable(target)
            shutil.rmtree(target)
        target.mkdir(parents=True)
        for relative in (
            "development/findings.md",
            "development/findings-provenance.json",
            "promotion-review.json",
        ):
            source = task_root / relative
            if source.is_file():
                destination = target / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)
        # Preserve the compact-first evidence protocol used by the task
        # Actors.  Raw manifests remain available only as the indexed fallback.
        base.publish_development_evidence(
            task_root / "development", target / "native", include_media=False
        )
        base.write_json(
            sentinel,
            {
                "schema_version": 1,
                "task_id": task_id,
                "findings_sha256": (
                    file_sha256(target / "development/findings.md")
                    if (target / "development/findings.md").is_file()
                    else None
                ),
            },
        )
        _seal_tree(target)
    _seal_tree(workspace / "evidence")
    outputs.mkdir(parents=True, exist_ok=True)
    return workspace


def _read_curator_update(
    path: Path,
    *,
    workspace: Path,
    wave: AspireWave,
    base_content_sha256: str,
) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RuntimeError(f"invalid skill curator output: {exc}") from exc
    if (
        not isinstance(payload, dict)
        or payload.get("schema_version") != 1
        or payload.get("wave_id") != wave.wave_id
        or payload.get("base_skill_content_sha256") != base_content_sha256
        or payload.get("task_ids") != [task["task_id"] for task in wave.tasks]
        or not isinstance(payload.get("decisions"), list)
    ):
        raise RuntimeError("skill curator output does not match the wave contract")
    seen_targets: set[str] = set()
    for index, decision in enumerate(payload["decisions"]):
        if not isinstance(decision, dict) or decision.get("decision") not in {
            "promote", "reject"
        }:
            raise RuntimeError(f"invalid curator decision {index}")
        if decision["decision"] == "reject":
            continue
        target = decision.get("target_skill")
        if (
            not isinstance(target, str)
            or not target.endswith(".md")
            or Path(target).is_absolute()
            or ".." in Path(target).parts
            or Path(target).parts[0] == "promotions"
            or target in seen_targets
        ):
            raise RuntimeError(f"invalid or duplicate curated skill target {target!r}")
        seen_targets.add(target)
        content = decision.get("content")
        if not isinstance(content, str) or not content.strip():
            raise RuntimeError(f"curator decision {index} has no complete skill content")
        citations = decision.get("evidence")
        if not isinstance(citations, list) or not citations:
            raise RuntimeError(f"curator decision {index} has no evidence citations")
        for citation in citations:
            if not isinstance(citation, str) or Path(citation).is_absolute():
                raise RuntimeError(f"invalid curator evidence citation {citation!r}")
            source = (workspace / citation).resolve()
            if workspace.resolve() not in source.parents or not source.is_file():
                raise RuntimeError(f"missing curator evidence citation {citation!r}")
    return payload


def _rolling_curator_workspace(root: Path, archived_workspace: Path) -> Path:
    """Keep one Harness binding while retaining each review's immutable inputs."""
    current = root / "reasoning/rolling-curator/current"
    marker = current / "review-source.json"
    source = str(archived_workspace.resolve())
    if marker.is_file() and json.loads(marker.read_text()).get("source") == source:
        return current
    if current.exists():
        _make_writable(current)
        shutil.rmtree(current)
    current.mkdir(parents=True)
    for name in ("inputs", "evidence", "outputs"):
        original = archived_workspace / name
        if original.is_dir():
            shutil.copytree(original, current / name)
        else:
            (current / name).mkdir()
    # Commit the review identity last, so interrupted copies are rebuilt.
    base.write_json(marker, {"source": source})
    return current


def curate_wave_snapshot(
    *,
    manifest: AspireWaveManifest,
    root: Path,
    state: dict[str, Any],
    state_path: Path,
    wave: AspireWave,
    wave_index: int,
    campaign_root: Path,
    base_library: Path,
    input_snapshot: SkillSnapshotReference | None,
    task_snapshots: list[tuple[str, SkillSnapshotReference]],
) -> SkillSnapshotReference:
    """Run the campaign-long Skill Curator and publish an audited snapshot."""
    snapshots_root = root / "skill-library" / "snapshots"
    destination = snapshots_root / f"wave_{wave_index:03d}_{wave.output_skill_snapshot}"
    parent_record = (
        skill_snapshot_reference_to_dict(input_snapshot)
        if input_snapshot is not None
        else {
            "kind": "repository_seed",
            "path": str(REPOSITORY_SKILLS),
            "content_tree_sha256": snapshot_content_sha256(REPOSITORY_SKILLS),
        }
    )
    source_records = [
        {"task_id": task_id, **skill_snapshot_reference_to_dict(reference)}
        for task_id, reference in task_snapshots
    ]
    if destination.is_dir():
        payload = json.loads(
            (destination / "snapshot-manifest.json").read_text(encoding="utf-8")
        )
        if (
            payload.get("source_wave") != wave.wave_id
            or payload.get("parent") != parent_record
            or payload.get("task_snapshots") != source_records
            or payload.get("merge_policy") != "campaign_long_skill_curator"
        ):
            raise RuntimeError(f"published curated snapshot provenance changed: {destination}")
        return _snapshot_reference(destination)

    workspace = _prepare_curator_workspace(
        root=root,
        wave=wave,
        wave_index=wave_index,
        campaign_root=campaign_root,
        base_library=base_library,
    )
    agent_workspace = (_rolling_curator_workspace(root, workspace)
                       if manifest.payload.get("skill_library", {}).get("mode") == "cumulative_on_task_completion"
                       else workspace)
    output = workspace / "outputs" / "skill-update.json"
    live_output = agent_workspace / "outputs" / "skill-update.json"
    if agent_workspace != workspace and live_output.is_file():
        shutil.copy2(live_output, output)
    base_hash = snapshot_content_sha256(base_library)
    update: dict[str, Any] | None = None
    if output.is_file():
        try:
            update = _read_curator_update(
                output,
                workspace=workspace,
                wave=wave,
                base_content_sha256=base_hash,
            )
        except RuntimeError:
            update = None
    agent = manifest.payload["agent"]
    execution = manifest.payload["execution"]
    budgets = dict(agent["agent_budgets"])
    timeouts = dict(agent["agent_timeouts"])
    budgets["skill-curator"] = int(
        budgets.get("skill-curator", budgets.get("promotion-review", agent["max_tokens"]))
    )
    timeouts["skill-curator"] = int(
        timeouts.get(
            "skill-curator",
            timeouts.get("promotion-review", execution["task_timeout_seconds"]),
        )
    )
    adapter = SimpleNamespace(
        protocol={
            "model": agent["model"],
            "reasoning_effort": agent["reasoning_effort"],
            "max_tokens": agent["max_tokens"],
            "agent_budgets": budgets,
            "agent_timeouts": timeouts,
        },
        execution={"timeout_seconds": execution["task_timeout_seconds"]},
    )
    curator_entry = state.setdefault("skill_curator", {})
    prompt = (
        "Continue as the single campaign-long ASPIRE Skill Curator. Read the complete "
        "current library in inputs/skills and every task's development findings, per-task "
        "review, compact trace, and cited raw development evidence under evidence/tasks. "
        "Validation and held-out evaluation are intentionally unavailable. Consolidate "
        "only task-agnostic, evidence-supported knowledge into the shared categorized "
        "skill library; do not preserve task IDs, seed-specific coordinates, object poses, "
        "or one-off policy code as skills. Write outputs/skill-update.json only. The exact "
        f"schema is {{\"schema_version\":1,\"wave_id\":\"{wave.wave_id}\","
        f"\"base_skill_content_sha256\":\"{base_hash}\",\"task_ids\":"
        f"{json.dumps([task['task_id'] for task in wave.tasks])},\"decisions\":["
        "{\"decision\":\"promote\"|\"reject\",\"target_skill\":"
        "\"relative/category.md\"|null,\"content\":\"complete replacement file\"|null,"
        "\"evidence\":[\"workspace-relative evidence paths\"],\"reason\":\"...\"}]}. "
        "Promoted targets must be Markdown files outside promotions/, each target may occur "
        "once, and every promotion needs concrete evidence citations. Preserve useful prior "
        "knowledge when replacing an existing file. Do not merely describe a plan."
    )
    correction = prompt
    last_error = "skill-update.json is missing"
    for _ in range(3):
        if update is not None:
            break
        base._agent_turn(
            prompt=correction,
            role="skill-curator",
            report_stage=f"skill-curator:{wave.wave_id}",
            log=root / "skill-curator.log",
            workspace=agent_workspace,
            model=agent["model"],
            manifest=adapter,
            env=dict(os.environ),
            entry=curator_entry,
            state=state,
            state_path=state_path,
        )
        if agent_workspace != workspace and live_output.is_file():
            shutil.copy2(live_output, output)
        try:
            update = _read_curator_update(
                output,
                workspace=workspace,
                wave=wave,
                base_content_sha256=base_hash,
            )
        except RuntimeError as exc:
            last_error = str(exc)
            correction = (
                f"The skill-update.json artifact is missing or invalid: {exc}. Replace it "
                "now with the exact schema from the preceding request; write the artifact, "
                "not an explanation."
            )
    if update is None:
        raise RuntimeError(f"Skill Curator failed to produce a valid update: {last_error}")

    snapshots_root.mkdir(parents=True, exist_ok=True)
    staging = destination.with_name(destination.name + ".tmp")
    if staging.exists():
        _make_writable(staging)
        shutil.rmtree(staging)
    shutil.copytree(base_library, staging)
    _make_writable(staging)
    (staging / "snapshot-manifest.json").unlink(missing_ok=True)
    operations: list[dict[str, Any]] = []
    for decision in update["decisions"]:
        if decision["decision"] != "promote":
            continue
        target_name = decision["target_skill"]
        target = staging / target_name
        before = file_sha256(target) if target.is_file() else None
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(decision["content"], encoding="utf-8")
        operations.append(
            {
                "path": target_name,
                "action": "modify" if before else "add",
                "before_sha256": before,
                "sha256": file_sha256(target),
                "evidence": decision["evidence"],
                "reason": decision.get("reason", ""),
            }
        )
    update_copy = root / "skill-library" / "curation" / f"wave_{wave_index:03d}_{wave.wave_id}.json"
    base.write_json(update_copy, update)
    snapshot_manifest = {
        "schema_version": 1,
        "snapshot_id": wave.output_skill_snapshot,
        "source_wave": wave.wave_id,
        "source_tasks": [task_id for task_id, _ in task_snapshots],
        "parent": parent_record,
        "task_snapshots": source_records,
        "merge_policy": "campaign_long_skill_curator",
        "curator_update": {
            "path": str(update_copy),
            "sha256": file_sha256(update_copy),
        },
        "curated_operations": operations,
        "content_tree_sha256": snapshot_content_sha256(staging),
        "created_at": base.now(),
    }
    base.write_json(staging / "snapshot-manifest.json", snapshot_manifest)
    _seal_tree(staging)
    staging.replace(destination)
    return _snapshot_reference(destination)


def _prepare_root(
    manifest: AspireWaveManifest, root: Path, service_config: Path
) -> None:
    root.mkdir(parents=True, exist_ok=True)
    manifest_copy = root / "manifest.yaml"
    if manifest_copy.is_file():
        if file_sha256(manifest_copy) != file_sha256(manifest.path):
            raise RuntimeError("frozen wave manifest changed")
    else:
        shutil.copy2(manifest.path, manifest_copy)
    protocol = {
        "schema_version": 1,
        "experiment_type": manifest.payload["experiment_type"],
        "manifest": str(manifest.path),
        "manifest_sha256": file_sha256(manifest.path),
        "service_config": str(service_config),
        "service_config_sha256": file_sha256(service_config),
        "wave_order": [wave.wave_id for wave in manifest.waves],
        "task_order": [task["task_id"] for task in manifest.tasks],
    }
    protocol_path = root / "protocol-manifest.json"
    if protocol_path.is_file():
        if json.loads(protocol_path.read_text(encoding="utf-8")) != protocol:
            raise RuntimeError("resume wave experiment contract differs")
    else:
        base.write_json(protocol_path, protocol)
    (root / "waves").mkdir(exist_ok=True)


def _write_final_report(
    manifest: AspireWaveManifest, root: Path, state: dict[str, Any]
) -> None:
    report = {
        "schema_version": 1,
        "experiment_type": manifest.payload["experiment_type"],
        "status": "complete",
        "manifest": base._artifact_record(root / "manifest.yaml"),
        "waves": [state["waves"][wave.wave_id] for wave in manifest.waves],
        "final_skill_snapshot": state.get("final_skill_snapshot"),
    }
    output = root / "final-report.json"
    if output.is_file() and json.loads(output.read_text(encoding="utf-8")) != report:
        raise RuntimeError("wave final report changed during resume")
    if not output.is_file():
        base.write_json(output, report)


def main(argv: list[str] | None = None) -> int:
    signal.signal(signal.SIGTERM, _raise_on_termination)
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
    args = parser.parse_args(argv)
    manifest = load_wave_manifest(args.manifest)
    service_config = args.service_config.expanduser().resolve()
    if not service_config.is_file():
        raise SystemExit(f"service config does not exist: {service_config}")
    root = (
        args.experiment_root
        or PROJECT_ROOT / "outputs" /
        f"{manifest.path.stem}_{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    ).expanduser().resolve()
    if args.preflight_only:
        # Materializing every wave through the ordinary CampaignManifest
        # validator catches scene/seed hashes and runtime schema mismatches
        # without starting services or Isaac Sim.
        with tempfile.TemporaryDirectory(prefix="aspire-wave-preflight-") as temporary:
            temporary_root = Path(temporary)
            for wave in manifest.waves:
                materialize_wave_manifest(
                    manifest,
                    wave,
                    root=temporary_root,
                    output=temporary_root / f"{wave.wave_id}.yaml",
                    input_snapshot=None,
                )
        report = {
            "schema_version": 1,
            "status": "passed",
            "experiment_type": manifest.payload["experiment_type"],
            "manifest": str(manifest.path),
            "task_count": len(manifest.tasks),
            "wave_count": len(manifest.waves),
            "wave_size": manifest.payload["wave_size"],
            "isaac_processes_per_task": manifest.payload["execution"]["isaac_processes_per_task"],
            "seed_timeout_seconds": manifest.payload["execution"]["seed_timeout_seconds"],
            "service_config": str(service_config),
            "issues": [],
        }
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0
    if root.exists() and any(root.iterdir()) and not args.resume:
        raise SystemExit(f"experiment root is non-empty; use --resume: {root}")

    if manifest.payload["skill_library"]["mode"] == "cumulative_on_task_completion":
        from scripts.run_aspire_rolling_campaign import run
        return run(manifest, root, service_config, resume=args.resume)

    _prepare_root(manifest, root, service_config)
    lock = (root / "controller.lock").open("a+")
    try:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit(f"wave experiment controller is already running: {root}")
    state_path = root / "controller-state.json"
    if args.resume and not state_path.is_file():
        raise SystemExit("cannot resume wave experiment without controller-state.json")
    state = (
        json.loads(state_path.read_text(encoding="utf-8"))
        if state_path.is_file()
        else {
            "schema_version": 1,
            "experiment_type": manifest.payload["experiment_type"],
            "status": "running",
            "waves": {},
        }
    )
    # A resumed controller is active again. Preserve the prior blocked reason
    # inside the affected wave entry, but do not leave the experiment-level
    # lifecycle status stale while work is actually running.
    state["status"] = "running"
    base.write_json(state_path, state)

    input_snapshot: SkillSnapshotReference | None = None
    for index, wave in enumerate(manifest.waves, start=1):
        entry = state["waves"].setdefault(wave.wave_id, {})
        wave_root = root / "waves" / f"{index:02d}_{wave.wave_id}"
        resolved = materialize_wave_manifest(
            manifest,
            wave,
            root=root,
            output=wave_root / "resolved-manifest.yaml",
            input_snapshot=input_snapshot,
        )
        expected_input = (
            skill_snapshot_reference_to_dict(input_snapshot)
            if input_snapshot is not None else None
        )
        if entry.get("status") == "complete":
            if entry.get("input_snapshot") != expected_input:
                raise RuntimeError(f"{wave.wave_id} input snapshot changed")
            if entry.get("resolved_manifest_sha256") != file_sha256(resolved):
                raise RuntimeError(f"{wave.wave_id} resolved manifest changed")
            recorded = entry.get("output_snapshot") or {}
            input_snapshot = load_skill_snapshot_reference(
                {
                    "path": recorded.get("path"),
                    "snapshot_manifest_sha256": recorded.get("snapshot_manifest_sha256"),
                    "content_tree_sha256": recorded.get("content_tree_sha256"),
                },
                project_root=PROJECT_ROOT,
            )
            continue
        entry.update(
            {
                "status": "running",
                "started_at": entry.get("started_at") or base.now(),
                "input_snapshot": expected_input,
                "resolved_manifest": str(resolved),
                "resolved_manifest_sha256": file_sha256(resolved),
            }
        )
        entry.pop("reason", None)
        entry.pop("blocked_at", None)
        base.write_json(state_path, state)
        campaign_root = wave_root / "campaign"
        try:
            _run_wave_child(
                resolved,
                campaign_root,
                service_config,
                wave_root / "controller.log",
            )
            task_snapshots = _completed_task_snapshots(
                resolved, campaign_root, input_snapshot
            )
            base_library = input_snapshot.path if input_snapshot is not None else REPOSITORY_SKILLS
            output_snapshot = curate_wave_snapshot(
                manifest=manifest,
                root=root,
                state=state,
                state_path=state_path,
                wave=wave,
                wave_index=index,
                campaign_root=campaign_root,
                base_library=base_library,
                input_snapshot=input_snapshot,
                task_snapshots=task_snapshots,
            )
            entry.update(
                {
                    "status": "complete",
                    "finished_at": base.now(),
                    "task_snapshots": [
                        {"task_id": task_id, **skill_snapshot_reference_to_dict(reference)}
                        for task_id, reference in task_snapshots
                    ],
                    "output_snapshot": skill_snapshot_reference_to_dict(output_snapshot),
                }
            )
            input_snapshot = output_snapshot
            base.write_json(state_path, state)
        except Exception as exc:
            entry.update({"status": "blocked", "reason": str(exc), "blocked_at": base.now()})
            state["status"] = "blocked"
            base.write_json(state_path, state)
            print(f"{wave.wave_id}: {exc}", file=sys.stderr)
            return 2
    state.update(
        {
            "status": "complete",
            "finished_at": base.now(),
            "final_skill_snapshot": (
                skill_snapshot_reference_to_dict(input_snapshot)
                if input_snapshot is not None else None
            ),
        }
    )
    base.write_json(state_path, state)
    _write_final_report(manifest, root, state)
    return 0


if __name__ == "__main__":
    if os.environ.get("ROBOLAB_BENCHMARK_ENTRY") != "1" and os.environ.get("ROBOLAB_ALLOW_LEGACY_LAUNCH") != "1":
        raise SystemExit("Legacy entry disabled. Use scripts/benchmark.py run --architecture aspire|capx; historical reproduction requires ROBOLAB_ALLOW_LEGACY_LAUNCH=1.")
    raise SystemExit(main())
