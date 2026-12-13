"""One native trial over the unchanged public RoboLab resident executor."""

import os
from pathlib import Path
import signal
import sys

from .builder import Builder
from .storage import publish, publish_bytes, read_json


def finalized_trial(row, request_path):
    """Keep the original executor cause when the ownership receipt also fails."""
    from .monitor import load_trial_finish
    try:
        finish = load_trial_finish(request_path)
    except (RuntimeError, FileNotFoundError) as exc:
        phase = row.get("failure_phase") or ("finalization" if row.get("status") == "complete" else None)
        return dict(row, status="infrastructure_error", error=row.get("error") or str(exc),
                    receipt_error=str(exc), failure_phase=phase), None
    if row.get("status") == "complete" and not finish["reusable"]:
        row = dict(row, status="infrastructure_error", error="trial finalization is not trusted",
                   failure_phase="finalization")
    return row, finish


def prepare_program(bundle, directory, execution_id, entry_bytes):
    """Preserve executable bytes and grant imports through read-only mounts."""
    directory = Path(directory)
    workspace, task_tmp = directory / "workspace", directory / "policy-tmp"
    for folder in ("inputs", "outputs", "evidence"):
        (workspace / folder).mkdir(parents=True, exist_ok=True)
    from robolab.benchmark.readonly_evidence import bind_task_tmp, register_public_files

    bind_task_tmp(workspace, task_tmp)
    public = Path(bundle["code"]).parent / "workspace"
    register_public_files(workspace, [public])
    runtime_name = "ours-runtime-" + execution_id[:24]
    for folder in ("inputs", "outputs", "evidence"):
        (task_tmp / runtime_name / folder).mkdir(parents=True, exist_ok=True)
    register_public_files(task_tmp / runtime_name, [public])
    submitted = publish_bytes(directory / "submitted/code.py", entry_bytes)
    publish(
        submitted.with_name("code.py.context.json"),
        {
            "working_directory": str(task_tmp / runtime_name),
            "import_directory": str(Path(bundle["files"]["runtime.py"]).parent),
        },
    )
    return submitted, workspace, task_tmp, runtime_name


def single_main():
    request_path = Path(sys.argv[1])
    request = read_json(request_path)
    config, task = request["config"], request["task"]
    directory = request_path.parent
    from robolab.benchmark.storage import prepare_storage
    from robolab.benchmark.unified import environment

    os.environ.update(prepare_storage(environment(config, Path(request["experiment_root"]))))
    home = directory / "home"
    home.mkdir(exist_ok=True)
    os.environ["HOME"] = str(home)
    # The explicit experiment cache remains fixed throughout development and
    # independent evaluation; it is never moved during a trial.
    if not os.environ.get("LYT_NAVIGATION_MAP_CACHE_DIR"):
        raise ValueError("native execution requires an explicit experiment navigation cache")
    bundle, entry_bytes = Builder.verify(request["bundle"],contents=True)
    # Frozen executable files are public read-only inputs. Each physical trial
    # writes traces/scratch in its own private /tmp, never alongside the bundle
    # or another seed's captures. The entry bytes remain exactly the sealed code.
    submitted, workspace, task_tmp, _ = prepare_program(bundle, directory, request["execution_id"],entry_bytes)
    from policies.ours_family.execution import OursTrialExecutor

    executor = OursTrialExecutor(config, task, [request["gpu"]], task_tmp=task_tmp, workspace=workspace)

    def cancel(signum, frame):
        executor.cancelled.set()
        raise KeyboardInterrupt("native job cancelled")

    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, cancel)
    try:
        summary = executor.evaluate(
            {bundle["program_hash"]: submitted}, [request["seed"]], directory / "native", request["phase"]
        )
        row, finish = finalized_trial(summary["candidates"][0]["trials"][0], request_path)
        publish(directory / "native-response.json", {"trial": row, "task_tmp": str(task_tmp), "trial_finish":finish})
    finally:
        executor.close()


def serve(path):
    """One service owns the executor across serial trial requests."""
    import time
    from .storage import identity
    from robolab.benchmark.storage import prepare_storage
    from robolab.benchmark.unified import environment
    from policies.ours_family.execution import OursTrialExecutor
    cfg = read_json(path)
    root = path.parent
    os.environ.update(prepare_storage(environment(cfg["config"], Path(cfg["experiment_root"]))))
    home = root / "home"; home.mkdir(exist_ok=True)
    os.environ["HOME"] = str(home)
    if not os.environ.get("LYT_NAVIGATION_MAP_CACHE_DIR"):
        raise ValueError("resident requires an explicit fixed navigation cache")
    workspace = root / "workspace"
    for name in ("inputs", "outputs", "evidence"):
        (workspace / name).mkdir(parents=True, exist_ok=True)
    executor = OursTrialExecutor(cfg["config"], cfg["task"], [cfg["gpu"]],
                                 task_tmp=root / "task-tmp", workspace=workspace)
    def event(name, **details):
        import json
        row = dict(event=name, at=time.time(), owner_pid=os.getpid(), job_id=cfg["job_id"],
                   task_id=cfg["task"].get("task_id"), gpu=cfg["gpu"], phase=cfg["phase"], **details)
        try:
            with (root/"lifecycle.jsonl").open("a") as stream:
                stream.write(json.dumps(row)+"\n")
        except OSError as exc:
            # Diagnostics cannot prevent the original executor closer. The
            # authoritative stop proof remains the supervisor's terminal.
            print(f"resident lifecycle diagnostic failed: {exc}", file=sys.stderr)
    event("service_started")
    def cancel(signum, frame):
        if executor.cancelled.is_set():
            return  # A repeated stop must not interrupt the existing closer.
        executor.cancelled.set()
        event("stop_requested", reason="signal", signal=signum)
        raise KeyboardInterrupt("resident service cancelled")
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, cancel)
    try:
        while not (root / "stop.json").exists():
            pending = [p for p in sorted((root / "requests").glob("*.json")) if not (root / "completed" / p.name).exists()]
            if not pending:
                time.sleep(.1)
                continue
            envelope = read_json(pending[0])
            request_path = Path(envelope["request"])
            request = read_json(request_path)
            if envelope["identity"] != identity([str(request_path), request]):
                raise RuntimeError("resident request identity changed")
            if any(cfg[k] != request[k] for k in ("config", "task", "gpu", "phase", "experiment_root")):
                raise RuntimeError("cross-slot or cross-phase trial request")
            received_at = time.time()
            began = time.monotonic()
            directory = request_path.parent
            bundle, entry_bytes = Builder.verify(request["bundle"],contents=True)
            submitted, _, policy_tmp, _ = prepare_program(bundle, directory, request["execution_id"],entry_bytes)
            if str(policy_tmp) != request["policy_tmp"]:
                raise RuntimeError("prepared policy directory does not match request")
            event("request_started", request_id=envelope["identity"])
            prepared_seconds = time.monotonic()-began
            summary = executor.evaluate({bundle["program_hash"]: submitted}, [request["seed"]], directory / "native", request["phase"])
            row, finish = finalized_trial(summary["candidates"][0]["trials"][0], request_path)
            reusable = row.get("status") == "complete" and finish is not None and finish["reusable"]
            publish(directory / "native-response.json", dict(trial=row, task_tmp=str(policy_tmp), trial_finish=finish,
                                                              resident_request_id=envelope["identity"],
                resident_metrics=dict(request_received_at=received_at, request_finished_at=time.time(),
                    prepare_program_seconds=prepared_seconds, request_seconds=time.monotonic()-began)))
            publish(root / "completed" / pending[0].name, dict(identity=envelope["identity"], reusable=reusable,trial_finish=finish))
            event("request_finished", request_id=envelope["identity"], reusable=reusable)
            if not reusable:
                break
    finally:
        event("stop_requested", reason="service_finally")
        executor.cancelled.set()
        try:
            executor.close()
        except BaseException as exc:
            event("executor_close_failed", error=f"{type(exc).__name__}: {exc}")
            raise
        else:
            event("executor_closed")


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--serve":
        return serve(Path(sys.argv[2]))
    return single_main()


if __name__ == "__main__":
    main()
