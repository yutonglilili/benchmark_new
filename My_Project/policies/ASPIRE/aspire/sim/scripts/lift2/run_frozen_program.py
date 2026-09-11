#!/usr/bin/env python3
"""Run one frozen program through ASPIRE's native Lift2 trial path."""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
from pathlib import Path


POLICY_TERMINAL_STATUSES = frozenset({
    "policy_timeout",
    "policy_execution_error",
    "evaluator_job_error",
})


def _project_root() -> Path:
    for candidate in Path(__file__).resolve().parents:
        if (candidate / "robolab").is_dir() and (candidate / "policies").is_dir():
            return candidate
    raise RuntimeError("Unable to locate My_Project root")


def _evaluation_python() -> Path:
    configured = os.environ.get(
        "ROBOLAB_EVAL_PYTHON",
        "/home/lyt/miniconda3/envs/lyt_isaac50/bin/python",
    )
    executable = Path(configured).expanduser().resolve()
    if not executable.is_file() or not os.access(executable, os.X_OK):
        raise FileNotFoundError(
            f"ROBOLAB_EVAL_PYTHON is not executable: {executable}"
        )
    completed = subprocess.run(
        [
            str(executable),
            "-c",
            (
                "import sys; raise SystemExit(0 if "
                "sys.version_info[:2] == (3, 11) else 1)"
            ),
        ],
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"Evaluation Python must be Python 3.11: {executable}")
    return executable


def _evaluation_command(
    *,
    evaluation_python: Path,
    root: Path,
    task_file: Path,
    replay_code: Path,
    instance_ids: list[int],
    output_dir: Path,
    service_config: Path,
    model: str,
    protocol: str,
    evaluation_mode: str,
    forwarded_seed_file: Path | None,
    passthrough: list[str],
) -> list[str]:
    return [
        str(evaluation_python),
        str(root / "scripts/evaluate.py"),
        "--architecture", "aspire",
        "--task-file", str(task_file),
        "--replay-code", str(replay_code),
        "--instance-ids", *(str(item) for item in instance_ids),
        "--output-dir", str(output_dir),
        "--service-config", str(service_config),
        "--model", model,
        "--protocol", protocol,
        "--evaluation-mode", evaluation_mode,
        "--headless",
        *([] if forwarded_seed_file is None else ["--seed-file", str(forwarded_seed_file)]),
        *passthrough,
    ]


def _merge_scene_seed_results(
    *,
    output_dir: Path,
    instance_ids: list[int],
    protocol: str,
) -> None:
    """Create the normal aggregate result after isolated schema-v2 replays."""
    results: list[dict] = []
    terminal_trials: dict[int, dict] = {}
    for instance_id in instance_ids:
        seed_root = output_dir / "oracle" / f"seed_{instance_id:04d}"
        result_path = seed_root / "benchmark_results.json"
        if not result_path.is_file():
            terminal_path = seed_root / "terminal_status.json"
            if not terminal_path.is_file():
                raise RuntimeError(f"missing isolated seed result: {result_path}")
            terminal = json.loads(terminal_path.read_text(encoding="utf-8"))
            status = terminal.get("status")
            if status not in POLICY_TERMINAL_STATUSES:
                raise RuntimeError(
                    f"invalid isolated seed terminal status: {terminal_path}"
                )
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
            continue
        result = json.loads(result_path.read_text(encoding="utf-8"))
        if result.get("run_status") != "complete" or result.get("protocol") != protocol:
            raise RuntimeError(f"invalid isolated seed result: {result_path}")
        if result.get("requested_instance_ids") != [instance_id]:
            raise RuntimeError(f"isolated seed mapping mismatch: {result_path}")
        results.append(result)

    first = results[0] if results else {
        "schema_version": 2,
        "protocol": protocol,
        "artifacts": {},
    }
    merged_tasks: dict[str, dict] = {}
    for result in results:
        for task_name, task in (result.get("tasks") or {}).items():
            merged_tasks.setdefault(task_name, {**task, "trials": []})["trials"].extend(
                task.get("trials") or []
            )
    task_name = next(iter(merged_tasks), "task")
    merged_tasks.setdefault(task_name, {"trials": []})["trials"].extend(
        terminal_trials.values()
    )
    for task in merged_tasks.values():
        trials = sorted(task["trials"], key=lambda item: item["instance_id"])
        task["trials"] = trials
        # Each isolated native replay labels its only result ``trial=1``.
        # Restore the aggregate trial numbering expected by candidate ranking.
        for ordinal, trial in enumerate(trials, start=1):
            trial["trial"] = ordinal
        task["trial_count"] = len(trials)
        task["success_count"] = sum(bool(item.get("task_completed")) for item in trials)
        task["failure_count"] = len(trials) - task["success_count"]
        task["average_reward"] = sum(float(item.get("reward", 0.0)) for item in trials) / len(trials)
        task["success_rate"] = task["success_count"] / len(trials)
        task["execution_success_count"] = sum(bool(item.get("execution_success")) for item in trials)
        task["execution_success_rate"] = task["execution_success_count"] / len(trials)

    merged = {
        **first,
        "requested_instance_ids": instance_ids,
        "tasks": merged_tasks,
        "task_count": len(merged_tasks),
        "trial_count": sum(task["trial_count"] for task in merged_tasks.values()),
        "success_count": sum(task["success_count"] for task in merged_tasks.values()),
        "failure_count": sum(task["failure_count"] for task in merged_tasks.values()),
        "average_reward": sum(
            float(item.get("reward", 0.0))
            for task in merged_tasks.values() for item in task["trials"]
        ) / len(instance_ids),
        "run_status": "complete",
        "isolated_schema_v2_replays": True,
        "isolated_seed_result_roots": [
            str((output_dir / "oracle" / f"seed_{instance_id:04d}").resolve())
            for instance_id in instance_ids
        ],
    }
    target = output_dir.parent / "oracle" / output_dir.name / "benchmark_results.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(merged, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _run_seed_command(
    command: list[str], *, cwd: Path, env: dict[str, str], timeout_seconds: int,
    terminal_root: Path,
) -> int:
    """Apply the campaign's hard deadline to exactly one code/seed replay."""
    process = subprocess.Popen(command, cwd=cwd, env=env, start_new_session=True)
    previous_handlers: dict[int, object] = {}

    def terminate_child(signum: int, _frame: object) -> None:
        # Queue workers terminate this wrapper during controller shutdown. The
        # evaluator owns a separate process group so explicitly forward the
        # signal; otherwise Isaac survives as an orphan and keeps its GPU
        # allocation indefinitely.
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
        raise SystemExit(128 + signum)

    for forwarded_signal in (signal.SIGTERM, signal.SIGINT):
        previous_handlers[forwarded_signal] = signal.signal(
            forwarded_signal, terminate_child
        )
    try:
        return process.wait(timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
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
        terminal_root.mkdir(parents=True, exist_ok=True)
        (terminal_root / "terminal_status.json").write_text(
            json.dumps({
                "schema_version": 1,
                "status": "policy_timeout",
                "error": f"native code/seed replay timed out after {timeout_seconds}s",
            }, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        return 124
    finally:
        for forwarded_signal, previous in previous_handlers.items():
            signal.signal(forwarded_signal, previous)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task-file", type=Path, required=True)
    parser.add_argument("--replay-code", type=Path, required=True)
    parser.add_argument("--instance-ids", type=int, nargs="+", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--service-config", type=Path, required=True)
    parser.add_argument(
        "--seed-file", type=Path, default=None,
        help="Project seed manifest forwarded to the native Lift2 reset adapter.",
    )
    parser.add_argument("--model", default="frozen-replay")
    parser.add_argument("--protocol", default="aspire_fix_loop")
    parser.add_argument(
        "--evaluation-mode",
        choices=("fast", "diagnostic", "full"),
        default="diagnostic",
    )
    parser.add_argument("--seed-timeout-seconds", type=int, default=600)
    parser.add_argument("--headless", action="store_true", default=True)
    args, passthrough = parser.parse_known_args()

    root = _project_root()
    task_file = args.task_file.expanduser().resolve()
    replay_code = args.replay_code.expanduser().resolve()
    output_dir = args.output_dir.expanduser().resolve()
    service_config = args.service_config.expanduser().resolve()
    for required in (task_file, replay_code, service_config):
        if not required.is_file():
            raise FileNotFoundError(required)
    seed_file = None if args.seed_file is None else args.seed_file.expanduser().resolve()
    if seed_file is not None and not seed_file.is_file():
        raise FileNotFoundError(seed_file)
    if len(args.instance_ids) != len(set(args.instance_ids)):
        parser.error("--instance-ids must not contain duplicates")
    if args.seed_timeout_seconds < 1:
        parser.error("--seed-timeout-seconds must be >= 1")
    evaluation_python = _evaluation_python()
    child_env = os.environ.copy()
    # Frozen replays are commonly launched by non-interactive queue workers.
    # Force the accepted headless Isaac license contract into every evaluator
    # subprocess before it imports Isaac modules.
    child_env["OMNI_KIT_ACCEPT_EULA"] = "YES"
    child_env["ACCEPT_EULA"] = "Y"
    child_env["PRIVACY_CONSENT"] = "Y"
    forwarded_seed_file = seed_file
    schema_v2_scenes: list[Path | None] = []
    if seed_file is not None:
        from robolab.benchmark import resolve_seed_scene

        schema_v2_scenes = [
            resolve_seed_scene(seed_file, item) for item in args.instance_ids
        ]
        if len(args.instance_ids) != 1:
            # A task module selects its scene at import time, so complete-scene
            # seeds must remain one seed per Isaac subprocess.  Keep the
            # public multi-seed CLI usable by dispatching one native evaluator
            # subprocess per seed and merging their structured results.
            if any(scene is not None for scene in schema_v2_scenes):
                if not all(scene is not None for scene in schema_v2_scenes):
                    parser.error("cannot mix schema-v1 and schema-v2 seed entries")
                for instance_id, scene in zip(args.instance_ids, schema_v2_scenes):
                    isolated_env = child_env.copy()
                    isolated_env["ROBOLAB_TASK_SCENE_USD"] = str(scene)
                    isolated_env["ASPIRE_SCENE_USD"] = str(scene)
                    isolated_output = output_dir / f"seed_{instance_id:04d}"
                    command = _evaluation_command(
                        evaluation_python=evaluation_python,
                        root=root,
                        task_file=task_file,
                        replay_code=replay_code,
                        instance_ids=[instance_id],
                        output_dir=isolated_output,
                        service_config=service_config,
                        model=args.model,
                        protocol=args.protocol,
                        evaluation_mode=args.evaluation_mode,
                        forwarded_seed_file=None,
                        passthrough=passthrough,
                    )
                    returncode = _run_seed_command(
                        command, cwd=root, env=isolated_env,
                        timeout_seconds=args.seed_timeout_seconds,
                        terminal_root=isolated_output.parent / "oracle" / isolated_output.name,
                    )
                    if returncode != 0:
                        terminal_path = (
                            isolated_output.parent
                            / "oracle"
                            / isolated_output.name
                            / "terminal_status.json"
                        )
                        try:
                            terminal = json.loads(
                                terminal_path.read_text(encoding="utf-8")
                            )
                        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                            return returncode
                        if terminal.get("status") not in POLICY_TERMINAL_STATUSES:
                            return returncode
                _merge_scene_seed_results(
                    output_dir=output_dir,
                    instance_ids=list(args.instance_ids),
                    protocol=args.protocol,
                )
                return 0
        else:
            seed_scene = schema_v2_scenes[0]
            if seed_scene is not None:
                child_env["ROBOLAB_TASK_SCENE_USD"] = str(seed_scene)
                child_env["ASPIRE_SCENE_USD"] = str(seed_scene)
                # The legacy reset adapter only accepts schema-v1 object-state
                # manifests.  The v2 state is already baked into seed_scene.
                forwarded_seed_file = None
    command = _evaluation_command(
        evaluation_python=evaluation_python,
        root=root,
        task_file=task_file,
        replay_code=replay_code,
        instance_ids=list(args.instance_ids),
        output_dir=output_dir,
        service_config=service_config,
        model=args.model,
        protocol=args.protocol,
        evaluation_mode=args.evaluation_mode,
        forwarded_seed_file=forwarded_seed_file,
        passthrough=passthrough,
    )
    return _run_seed_command(
        command, cwd=root, env=child_env,
        timeout_seconds=args.seed_timeout_seconds,
        terminal_root=output_dir.parent / "oracle" / output_dir.name,
    )


if __name__ == "__main__":
    raise SystemExit(main())
