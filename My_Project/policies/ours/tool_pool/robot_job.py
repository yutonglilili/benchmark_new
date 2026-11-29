"""One native trial over the unchanged public RoboLab resident executor."""

import os
from pathlib import Path
import signal
import sys

from .builder import Builder
from .storage import publish, publish_bytes, read_json


def prepare_program(bundle, directory, execution_id):
    """Preserve executable bytes and grant imports through read-only mounts."""
    directory = Path(directory)
    workspace, task_tmp = directory / "workspace", directory / "task-tmp"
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
    submitted = publish_bytes(directory / "submitted/code.py", Path(bundle["code"]).read_bytes())
    publish(
        submitted.with_name("code.py.context.json"),
        {
            "working_directory": "/tmp/" + runtime_name,
            "import_directory": str(Path(bundle["files"]["runtime.py"]).parent),
        },
    )
    return submitted, workspace, task_tmp, runtime_name


def main():
    request_path = Path(sys.argv[1])
    request = read_json(request_path)
    config, task = request["config"], request["task"]
    os.environ["LYT_OURS_TRIAL_REQUEST"] = str(request_path.resolve())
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
    bundle = Builder.verify(request["bundle"])
    # Frozen executable files are public read-only inputs. Each physical trial
    # writes traces/scratch in its own private /tmp, never alongside the bundle
    # or another seed's captures. The entry bytes remain exactly the sealed code.
    submitted, workspace, task_tmp, _ = prepare_program(bundle, directory, request["execution_id"])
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
        row = summary["candidates"][0]["trials"][0]
        effective_tmp = directory / "native/tmp" if request["phase"] in executor.evaluation_phases else task_tmp
        publish(directory / "native-response.json", {"trial": row, "task_tmp": str(effective_tmp)})
    finally:
        executor.close()


if __name__ == "__main__":
    main()
