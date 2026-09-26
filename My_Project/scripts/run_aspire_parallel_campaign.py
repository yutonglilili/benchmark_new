#!/usr/bin/env python3
"""Run independent ASPIRE tasks concurrently behind one simulation queue.

Each task is executed by an isolated child campaign.  The parent owns only
the scheduler, durable state, and one queue consumer; it never shares a
mutable skill library or Agent session between tasks.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import time
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from robolab.benchmark.campaign_manifest import load_campaign_manifest
from scripts import run_aspire_campaign as base


def _raise_on_termination(signum: int, _frame: Any) -> None:
    """Turn SIGTERM into an exception so the controller's finally block runs."""
    raise KeyboardInterrupt(f"received signal {signum}")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path: Path, value: Any) -> None:
    if path.exists() and path.is_symlink():
        raise RuntimeError(f"refusing to overwrite symlink: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def _write_text(path: Path, content: str) -> None:
    if path.exists() and path.is_symlink():
        raise RuntimeError(f"refusing to overwrite symlink: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(path)


def _lexical_path(value: str | Path) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else Path.cwd() / path


def _contains_symlink(path: Path) -> bool:
    current = _lexical_path(path)
    while True:
        if current.is_symlink():
            return True
        if current.parent == current:
            return False
        current = current.parent


def _report_artifacts(child_root: Path, task_id: str) -> dict[str, Any]:
    """Validate and content-address a completed child's report bundle."""
    task_root = child_root / "tasks" / task_id
    structured = task_root / "final-report.json"
    narrative = task_root / "final-report.md"
    report_manifest = task_root / "final-report-manifest.json"
    if not all(path.is_file() and not path.is_symlink() and path.stat().st_size > 0
               for path in (structured, narrative, report_manifest)):
        raise RuntimeError(f"child {task_id} omitted a complete final-report bundle")
    try:
        report = json.loads(structured.read_text(encoding="utf-8"))
        manifest = json.loads(report_manifest.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RuntimeError(f"child {task_id} report bundle is invalid: {exc}") from exc
    if report.get("task_id") != task_id or report.get("status") != "complete":
        raise RuntimeError(f"child {task_id} structured report is not complete")
    if manifest.get("structured_report_sha256") != _sha256(structured):
        raise RuntimeError(f"child {task_id} structured report hash mismatch")
    if manifest.get("narrative_report_sha256") != _sha256(narrative):
        raise RuntimeError(f"child {task_id} narrative report hash mismatch")
    return {
        "structured": base._artifact_record(structured),
        "narrative": base._artifact_record(narrative),
        "manifest": base._artifact_record(report_manifest),
    }


def _reconcile_completed_child(
    child: dict[str, Any], task_id: str
) -> bool:
    """Adopt a child that completed outside the parent controller.

    A failed parallel parent may be resumed after an individual child was
    repaired and resumed on its own. Re-launching that already-complete child
    is unnecessary and can make its completion audit reject later bookkeeping
    changes. The durable child state plus its validated report bundle are the
    source of truth here.
    """
    child_root = Path(child["root"])
    state_path = child_root / "controller-state.json"
    if not state_path.is_file() or state_path.is_symlink():
        return False
    try:
        child_state = json.loads(state_path.read_text(encoding="utf-8"))
    except Exception:
        return False
    task_state = (child_state.get("tasks") or {}).get(task_id) or {}
    completed = child_state.get("status") == "complete" or (
        child_state.get("status") == "blocked"
        and task_state.get("status") == "blocked"
        and task_state.get("resume_status") == "complete"
        and task_state.get("finished_at") is not None
    )
    if not completed:
        return False
    _report_artifacts(child_root, task_id)
    child.update({
        "status": "complete",
        "returncode": 0,
        "reconciled_from_child_state": True,
    })
    finished_at = child_state.get("finished_at") or task_state.get("finished_at")
    if finished_at is not None:
        child["child_finished_at"] = finished_at
    return True


def _write_aggregate_report(
    root: Path,
    manifest_path: Path,
    scheduler: dict[str, Any],
    children: dict[str, dict[str, Any]],
    *,
    status: str,
    queue: dict[str, Any] | None = None,
) -> None:
    child_records = []
    for task_id in sorted(children):
        child = children[task_id]
        child_root = Path(child["root"])
        controller_state_path = child_root / "controller-state.json"
        record = {
            "task_id": task_id,
            "status": child.get("status", "pending"),
            "returncode": child.get("returncode"),
            "manifest": {
                "path": child["manifest"],
                "sha256": child["manifest_sha256"],
            },
            "controller_state": (
                base._artifact_record(controller_state_path)
                if controller_state_path.is_file()
                else None
            ),
            "reports": None,
        }
        if record["status"] == "complete":
            record["reports"] = _report_artifacts(child_root, task_id)
        child_records.append(record)
    report = {
        "schema_version": 1,
        "campaign_type": "aspire_parallel",
        "status": status,
        "manifest": {"path": str(manifest_path), "sha256": _sha256(manifest_path)},
        "scheduler": dict(scheduler),
        "queue": dict(queue or {}),
        "children": child_records,
        "generated_at": time.time(),
    }
    output = root / "final-report.json"
    previous_status: str | None = None
    if output.is_file():
        existing = json.loads(output.read_text(encoding="utf-8"))
        previous_status = existing.get("status")
        old = dict(existing); old.pop("generated_at", None)
        current = dict(report); current.pop("generated_at", None)
        # A failed/interrupted parent is resumable and may legitimately gain
        # completed children.  Once a complete aggregate exists, however,
        # changing any immutable child/provenance field is a contract error.
        if existing.get("status") == "complete" and old != current:
            raise RuntimeError("parallel final report changed during resume")
        if existing.get("status") != "complete":
            _write_json(output, report)
    else:
        _write_json(output, report)
    narrative = root / "final-report.md"
    lines = [f"# Parallel ASPIRE campaign ({status})", "", f"Manifest: {manifest_path}", ""]
    lines.extend(
        f"- {task_id}: {children[task_id].get('status', 'pending')}"
        for task_id in sorted(children)
    )
    narrative_content = "\n".join(lines) + "\n"
    if not narrative.exists() or previous_status != status:
        _write_text(narrative, narrative_content)
    report_manifest = root / "final-report-manifest.json"
    manifest_payload = {
        "schema_version": 1,
        "structured_report_sha256": _sha256(output),
        "narrative_report_sha256": _sha256(narrative),
    }
    if report_manifest.is_file():
        existing = json.loads(report_manifest.read_text(encoding="utf-8"))
        if existing != manifest_payload:
            if previous_status == status == "complete":
                raise RuntimeError("parallel final report manifest changed during resume")
            _write_json(report_manifest, manifest_payload)
    else:
        _write_json(report_manifest, manifest_payload)


def _stop_process(process: subprocess.Popen[str] | None) -> None:
    if process is None or process.poll() is not None:
        return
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


def _export_queue_records(
    db_path: Path,
    *,
    campaign_id: str,
    queue_namespace: str,
    output_dir: Path,
) -> None:
    """Copy this campaign's raw SQLite rows into its immutable result tree."""
    if not db_path.is_file():
        return
    output_dir.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=30)
    connection.row_factory = sqlite3.Row
    try:
        rows = connection.execute(
            """SELECT * FROM simulation_jobs
               WHERE campaign_id=? AND queue_namespace=?
               ORDER BY created_at, job_id""",
            (campaign_id, queue_namespace),
        ).fetchall()
        schema = connection.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='simulation_jobs'"
        ).fetchone()
    finally:
        connection.close()
    jobs_path = output_dir / "simulation_jobs.jsonl"
    temporary = jobs_path.with_suffix(".jsonl.tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(dict(row), sort_keys=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(jobs_path)
    _write_json(
        output_dir / "simulation_queue_export.json",
        {
            "schema_version": 1,
            "exported_at": time.time(),
            "database": str(db_path),
            "campaign_id": campaign_id,
            "queue_namespace": queue_namespace,
            "job_count": len(rows),
            "simulation_jobs_schema": schema[0] if schema is not None else None,
            "jobs_sha256": _sha256(jobs_path),
        },
    )


def _child_payload(
    source: dict[str, Any],
    task: dict[str, Any],
    *,
    gpu_id: int,
    model_route: dict[str, str] | None = None,
) -> dict[str, Any]:
    payload = dict(source)
    payload["tasks"] = [task]
    execution = dict(payload.get("execution") or {})
    execution["gpu_ids"] = [int(gpu_id)]
    execution["tasks_per_gpu"] = 1
    payload["execution"] = execution
    if model_route is not None:
        protocol = dict(payload.get("protocol") or {})
        protocol["model"] = model_route["model"]
        protocol.pop("model_routes", None)
        payload["protocol"] = protocol
    scheduler = dict(payload.get("scheduler") or {})
    scheduler["backend"] = "sqlite"
    scheduler["skill_sharing"] = "isolated"
    scheduler["agent_workers"] = 1
    payload["scheduler"] = scheduler
    return payload


def _runtime_namespace_ids(manifest, root: Path) -> dict[str, str]:
    """Return stable queue ownership IDs for this parent campaign root."""
    scheduler = getattr(manifest, "scheduler", None) or {}
    identity = hashlib.sha256(
        f"{manifest.path}\0{root.resolve()}".encode("utf-8")
    ).hexdigest()[:24]
    campaign_id = str(scheduler.get("campaign_id") or f"campaign-{identity}")
    return {
        "campaign_id": campaign_id,
        "queue_namespace": str(scheduler.get("queue_namespace") or campaign_id),
        "wave_id": str(scheduler.get("wave_id") or "default"),
        "worker_pool_id": str(
            scheduler.get("worker_pool_id") or f"pool-{identity}"
        ),
        "controller_id": str(
            scheduler.get("controller_id") or f"controller-{identity}"
        ),
    }


def _task_category(task: Any) -> str:
    return str(getattr(task, "category", None) or "default")


def _ordered_pending_tasks(manifest, task_ids: list[str], scheduler: dict[str, Any]) -> list[str]:
    """Interleave task categories deterministically for fair wave scheduling."""
    if scheduler.get("strategy", "fifo") != "one_per_category":
        return list(task_ids)
    by_category: dict[str, list[str]] = {}
    task_map = {task.task_id: task for task in manifest.tasks}
    for task_id in task_ids:
        by_category.setdefault(_task_category(task_map[task_id]), []).append(task_id)
    order = list(scheduler.get("category_order") or [])
    order.extend(category for category in by_category if category not in order)
    result: list[str] = []
    while by_category:
        progressed = False
        for category in order:
            values = by_category.get(category)
            if not values:
                continue
            result.append(values.pop(0))
            progressed = True
        if not progressed:
            break
        by_category = {key: value for key, value in by_category.items() if value}
    return result


def _pick_pending_task(
    pending: list[str], active: dict[str, subprocess.Popen[str]], manifest, scheduler: dict[str, Any]
) -> tuple[str, int] | None:
    """Pick a task whose deterministic GPU slot is currently free."""
    if not pending:
        return None
    task_map = {task.task_id: task for task in manifest.tasks}
    task_order = {task.task_id: index for index, task in enumerate(manifest.tasks)}
    execution = getattr(manifest, "execution", None)
    enforce_gpu_affinity = isinstance(execution, dict) and bool(execution.get("gpu_ids"))
    gpu_ids = (
        tuple(int(item) for item in execution["gpu_ids"])
        if enforce_gpu_affinity
        else (0,)
    )

    def assigned_gpu(task_id: str) -> int:
        return gpu_ids[task_order[task_id] % len(gpu_ids)]

    slots_per_gpu = execution.get("tasks_per_gpu", 1) if enforce_gpu_affinity else 1
    active_gpus = {gpu: sum(assigned_gpu(task_id) == gpu for task_id in active)
                   for gpu in gpu_ids} if enforce_gpu_affinity else {}
    active_categories = {
        _task_category(task_map[task_id]) for task_id in active
    }
    index = next(
        (
            index
            for index, task_id in enumerate(pending)
            if active_gpus.get(assigned_gpu(task_id), 0) < slots_per_gpu
            and (
                scheduler.get("strategy", "fifo") != "one_per_category"
                or _task_category(task_map[task_id]) not in active_categories
            )
        ),
        None,
    )
    if index is None:
        return None
    task_id = pending.pop(index)
    return task_id, assigned_gpu(task_id)


def _prepare_children(
    manifest_path: Path,
    root: Path,
    raw: dict[str, Any],
    namespace_ids: dict[str, str],
) -> dict[str, dict[str, Any]]:
    children: dict[str, dict[str, Any]] = {}
    manifest_dir = root / "child-manifests"
    gpu_ids = [int(item) for item in raw["execution"]["gpu_ids"]]
    model_routes = list((raw.get("protocol") or {}).get("model_routes") or [])
    for task_index, raw_task in enumerate(raw["tasks"]):
        task_id = str(raw_task["task_id"])
        gpu_id = gpu_ids[task_index % len(gpu_ids)]
        child_manifest = manifest_dir / f"{task_id}.yaml"
        model_route = (
            dict(model_routes[task_index % len(model_routes)])
            if model_routes
            else None
        )
        payload = _child_payload(
            raw, raw_task, gpu_id=gpu_id, model_route=model_route
        )
        child_scheduler = dict(payload.get("scheduler") or {})
        child_scheduler.update(namespace_ids)
        # Child controllers share the durable queue namespace but own isolated
        # worker pools so jobs cannot cross task/GPU boundaries.
        child_scheduler["controller_id"] = f"child-{task_id}"
        child_scheduler["worker_pool_id"] = (
            f"{namespace_ids['worker_pool_id']}-{task_id}"
        )
        payload["scheduler"] = child_scheduler
        content = yaml.safe_dump(payload, sort_keys=False)
        if child_manifest.is_file():
            if child_manifest.read_text(encoding="utf-8") != content:
                raise RuntimeError(f"child manifest changed during resume: {child_manifest}")
        else:
            _write_text(child_manifest, content)
        child_root = root / "children" / task_id
        children[task_id] = {
            "manifest": str(child_manifest),
            "manifest_sha256": _sha256(child_manifest),
            "root": str(child_root),
            "task_id": task_id,
            "gpu_id": gpu_id,
            "isaac_processes": int(payload["execution"]["isaac_processes"]),
            "model": payload["protocol"]["model"],
            "model_base_url": (
                model_route["base_url"] if model_route is not None else None
            ),
        }
    return children


def _launch_worker(manifest, root: Path, env: dict[str, str]):
    worker_env = dict(env)
    worker_env.pop("ASPIRE_SIM_WORKER_EXTERNAL", None)
    return base._start_simulation_worker(manifest, root, worker_env)


def main(argv: list[str] | None = None) -> int:
    signal.signal(signal.SIGTERM, _raise_on_termination)
    parser = argparse.ArgumentParser(description=__doc__)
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
    args = parser.parse_args(argv)

    manifest_path = args.manifest.expanduser().resolve()
    manifest = load_campaign_manifest(manifest_path)
    scheduler = manifest.scheduler or {}
    if scheduler.get("backend") != "sqlite":
        raise SystemExit(
            "parallel campaign requires scheduler.backend: sqlite"
        )
    if scheduler.get("skill_sharing") != "isolated":
        raise SystemExit(
            "parallel campaign requires scheduler.skill_sharing: isolated"
        )
    if args.model is not None and args.model != manifest.protocol["model"]:
        raise SystemExit("--model must match the model pinned by the manifest")
    model_routes = list(manifest.protocol.get("model_routes") or [])
    if model_routes and args.model is not None:
        raise SystemExit("--model cannot override a manifest with protocol.model_routes")
    raw_root = (
        args.campaign_root
        or PROJECT_ROOT / "outputs" / f"parallel_{manifest_path.stem}_{time.strftime('%Y%m%d-%H%M%S')}"
    ).expanduser()
    if raw_root.exists() and raw_root.is_symlink():
        raise SystemExit(f"campaign root must not be a symlink: {raw_root}")
    if _contains_symlink(raw_root):
        raise SystemExit(f"campaign root path contains a symlink: {raw_root}")
    root = raw_root.resolve()
    if root.exists() and not root.is_dir():
        raise SystemExit(f"campaign root must be a directory: {root}")
    if root.exists() and any(root.iterdir()) and not args.resume:
        raise SystemExit(f"campaign root is non-empty; use --resume explicitly: {root}")

    preflight = base.build_preflight_report(args, manifest)
    preflight.update({
        "parallel": True,
        "campaign_root": str(root),
        "scheduler": dict(scheduler),
    })
    if model_routes:
        route_probes = []
        for index, route in enumerate(model_routes):
            route_environment = dict(os.environ)
            route_environment["ASPIRE_OPENAI_BASE_URL"] = route["base_url"]
            probe = base.probe_openai_responses(
                model=route["model"],
                reasoning_effort=manifest.protocol["reasoning_effort"],
                timeout_seconds=min(120, manifest.execution["timeout_seconds"]),
                environment=route_environment,
            )
            probe.update({"route_index": index, "base_url": route["base_url"]})
            route_probes.append(probe)
            if probe.get("status") != "passed":
                preflight["issues"].append(
                    f"model route {index} failed availability probe: "
                    f"{probe.get('error', 'unknown error')}"
                )
        preflight["agent_backend"]["model_route_probes"] = route_probes
        preflight["status"] = "failed" if preflight["issues"] else "passed"
    if args.preflight_only:
        print(json.dumps(preflight, indent=2, sort_keys=True))
        return 0 if preflight["status"] == "passed" else 2
    if preflight["status"] != "passed":
        raise SystemExit("parallel campaign preflight failed: " + "; ".join(preflight["issues"]))

    root.mkdir(parents=True, exist_ok=True)
    lock = (root / "controller.lock").open("a+")
    try:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        raise SystemExit(f"parallel campaign controller is already running: {root}") from exc

    raw = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("tasks"), list):
        raise SystemExit("manifest tasks must be a list")
    namespace_ids = _runtime_namespace_ids(manifest, root)
    children = _prepare_children(manifest_path, root, raw, namespace_ids)
    state_path = root / "parallel-controller-state.json"
    if args.resume and not state_path.is_file():
        raise SystemExit("cannot resume parallel campaign without parallel-controller-state.json")
    if state_path.is_file() and args.resume:
        state = json.loads(state_path.read_text(encoding="utf-8"))
        if state.get("manifest_sha256") != _sha256(manifest_path):
            raise SystemExit("resume manifest hash differs")
        expected_queue = {
            "path": str(scheduler.get("queue_path")),
            "wave_id": namespace_ids["wave_id"],
            "controller_id": namespace_ids["controller_id"],
            "campaign_id": namespace_ids["campaign_id"],
            "queue_namespace": namespace_ids["queue_namespace"],
            "worker_pool_id": namespace_ids["worker_pool_id"],
            "schema_version": 2,
        }
        if state.get("queue") != expected_queue:
            raise SystemExit("resume queue namespace/provenance differs")
        stored = state.get("children") or {}
        if set(stored) != set(children):
            raise SystemExit("resume child set differs")
        for task_id, child in children.items():
            prior = stored.get(task_id) or {}
            immutable = ("manifest", "manifest_sha256", "root", "task_id")
            if any(prior.get(key) != child.get(key) for key in immutable):
                raise SystemExit("resume child manifest contract differs")
            child.update({key: prior[key] for key in prior if key not in child})
        state["children"] = stored
        if base._mark_controller_resumed(state):
            _write_json(state_path, state)
    else:
        state = {
            "schema_version": 2,
            "status": "running",
            "manifest": str(manifest_path),
            "manifest_sha256": _sha256(manifest_path),
            "queue": {
                "path": str(scheduler.get("queue_path")),
                **namespace_ids,
                "schema_version": 2,
            },
            "children": children,
            "pending_order": [],
        }
        _write_json(state_path, state)

    env = base.env_for(args, manifest, root)
    # Each child owns a task-specific pool on its assigned GPU.  This prevents
    # a shared consumer from moving one task's jobs across GPU slots.
    worker = None
    shared_mps = None
    active: dict[str, subprocess.Popen[str]] = {}
    streams: dict[str, Any] = {}
    failure_seen = False
    raw_metrics_dir = root / "raw-metrics"
    try:
        if manifest.execution.get("tasks_per_gpu", 1) > 1:
            # One owner per physical GPU; isolated child queues share only MPS.
            shared_mps = base.MpsPool(manifest.execution["gpu_ids"], root / "mps")
            env = shared_mps.environment(env)
        pending = []
        for task in manifest.tasks:
            child_state = state["children"][task.task_id]
            if child_state.get("status") != "complete":
                _reconcile_completed_child(child_state, task.task_id)
            if child_state.get("status") == "complete":
                _report_artifacts(Path(child_state["root"]), task.task_id)
            else:
                pending.append(task.task_id)
        pending = _ordered_pending_tasks(manifest, pending, scheduler)
        stored_order = state.get("pending_order")
        if isinstance(stored_order, list):
            pending_set = set(pending)
            pending = [task_id for task_id in stored_order if task_id in pending_set] + [
                task_id for task_id in pending if task_id not in stored_order
            ]
        state["pending_order"] = list(pending)
        _write_json(state_path, state)
        max_workers = int(scheduler["agent_workers"])
        while pending or active:
            if worker is not None and worker.poll() is not None and (pending or active):
                # A dead queue consumer would otherwise leave every child
                # waiting forever on a queued Job. Mark the affected children
                # failed, preserve their roots, and let the parent emit its
                # normal aggregate failure report for an explicit resume.
                failure_seen = True
                worker_error = f"simulation worker exited with status {worker.returncode}"
                for task_id in pending:
                    state["children"][task_id].update(
                        {"status": "failed", "reason": worker_error, "finished_at": time.time()}
                    )
                pending.clear()
                for task_id, process in list(active.items()):
                    _stop_process(process)
                    active.pop(task_id, None)
                    stream = streams.pop(task_id, None)
                    if stream is not None:
                        stream.flush()
                        stream.close()
                    state["children"][task_id].update(
                        {"status": "failed", "reason": worker_error,
                         "returncode": process.returncode, "finished_at": time.time()}
                    )
                state["pending_order"] = []
                _write_json(state_path, state)
                continue
            while pending and len(active) < max_workers:
                selected = _pick_pending_task(pending, active, manifest, scheduler)
                if selected is None:
                    break
                task_id, gpu_id = selected
                child = children[task_id]
                child_root = Path(child["root"])
                child_root.mkdir(parents=True, exist_ok=True)
                log_path = root / "logs" / f"{task_id}.log"
                log_path.parent.mkdir(parents=True, exist_ok=True)
                child_env = dict(env)
                child_env["ASPIRE_PARALLEL_PARENT_ROOT"] = str(root)
                if child.get("model_base_url"):
                    child_env["ASPIRE_OPENAI_BASE_URL"] = str(
                        child["model_base_url"]
                    )
                command = [
                    sys.executable,
                    str(PROJECT_ROOT / "scripts/run_aspire_campaign.py"),
                    child["manifest"],
                    "--campaign-root",
                    str(child_root),
                    "--service-config",
                    str(args.service_config.resolve()),
                ]
                # Preparation can be interrupted after immutable inputs or a
                # skill snapshot were materialized but before the child wrote
                # controller-state.json.  Any non-empty root must therefore
                # enter the validated resume path instead of being rejected as
                # an attempted fresh run.
                if child_root.exists() and any(child_root.iterdir()):
                    command.append("--resume")
                if args.model is not None:
                    command.extend(["--model", args.model])
                stream = log_path.open("a", encoding="utf-8", buffering=1)
                streams[task_id] = stream
                stream.write(f"[{time.time()}] launch: {command}\n")
                active[task_id] = subprocess.Popen(
                    command,
                    cwd=PROJECT_ROOT,
                    env=child_env,
                    stdout=stream,
                    stderr=subprocess.STDOUT,
                    text=True,
                    start_new_session=True,
                )
                state["children"][task_id].update({
                    "status": "running",
                    "category": _task_category(
                        next(item for item in manifest.tasks if item.task_id == task_id)
                    ),
                    "wave_id": namespace_ids["wave_id"],
                    "gpu_id": gpu_id,
                    "isaac_processes": int(manifest.execution["isaac_processes"]),
                    "model": child["model"],
                    "model_base_url": child.get("model_base_url"),
                })
                state["children"][task_id]["started_at"] = time.time()
                _write_json(state_path, state)

            for task_id, process in list(active.items()):
                returncode = process.poll()
                if returncode is None:
                    continue
                active.pop(task_id)
                stream = streams.pop(task_id, None)
                if stream is not None:
                    stream.flush()
                    stream.close()
                state["children"][task_id].update({
                    "status": "complete" if returncode == 0 else "failed",
                    "returncode": returncode,
                    "finished_at": time.time(),
                })
                state["pending_order"] = list(pending)
                _write_json(state_path, state)
                if returncode != 0:
                    failure_seen = True
            if active:
                time.sleep(0.25)

        # A child can be repaired and completed by an independent resume while
        # this parent is still waiting for its other active children.  Re-read
        # every non-complete child at the wave barrier so an earlier non-zero
        # process exit does not permanently poison an otherwise complete wave.
        # The child's validated controller state and final-report bundle remain
        # the source of truth; incomplete or invalid children still fail.
        for task in manifest.tasks:
            child_state = state["children"][task.task_id]
            if child_state.get("status") != "complete":
                _reconcile_completed_child(child_state, task.task_id)
        failure_seen = any(
            child.get("status") != "complete"
            for child in state["children"].values()
        )
        state["status"] = "failed" if failure_seen else "complete"
        state["finished_at"] = time.time()
        _write_json(state_path, state)
        _write_aggregate_report(
            root, manifest_path, scheduler, state["children"],
            status=state["status"], queue=state.get("queue"),
        )
        return 2 if failure_seen else 0
    except BaseException:
        state["status"] = "interrupted"
        state["finished_at"] = time.time()
        _write_json(state_path, state)
        raise
    finally:
        for process in active.values():
            _stop_process(process)
        for stream in streams.values():
            stream.close()
        _stop_process(worker)
        if shared_mps is not None:
            shared_mps.close()
        queue_path = Path(str(scheduler.get("queue_path"))).expanduser()
        if not queue_path.is_absolute():
            queue_path = PROJECT_ROOT / queue_path
        try:
            _export_queue_records(
                queue_path.resolve(),
                campaign_id=namespace_ids["campaign_id"],
                queue_namespace=namespace_ids["queue_namespace"],
                output_dir=raw_metrics_dir,
            )
        except Exception as exc:
            _write_json(
                raw_metrics_dir / "simulation_queue_export_error.json",
                {
                    "schema_version": 1,
                    "recorded_at": time.time(),
                    "error": f"{type(exc).__name__}: {exc}",
                },
            )
        lock.close()


if __name__ == "__main__":
    raise SystemExit(main())
