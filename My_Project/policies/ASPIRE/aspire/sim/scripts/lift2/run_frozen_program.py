#!/usr/bin/env python3
"""Run one frozen program through ASPIRE's native Lift2 trial path."""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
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


def _merge_scene_seed_results(
    *,
    output_dir: Path,
    instance_ids: list[int],
    protocol: str,
    task_name: str,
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
    trials = []
    for result in results:
        tasks = result["architectures"]["aspire"]["protocols"][protocol]["tasks"]
        trials.extend(tasks[task_name]["trials"])
    trials.extend(terminal_trials.values())
    trials.sort(key=lambda row: row['instance_id'])
    for ordinal, trial in enumerate(trials, start=1):
        trial['trial'] = ordinal
    from robolab.eval.benchmark_results import single_task_document
    merged = first | single_task_document(task_name=task_name,
        model=first.get('model', 'frozen-replay'), trials=trials,
        git_commit=first.get('git_commit', ''), git_dirty=first.get('git_dirty', False),
        elapsed_time_s=sum(row.get('elapsed_time_s', 0.) for row in results),
        architecture='aspire', protocol=protocol)
    merged.update(requested_instance_ids=instance_ids, run_status='complete',
        isolated_schema_v2_replays=True, isolated_seed_result_roots=[
            str((output_dir / 'oracle' / f'seed_{seed:04d}').resolve()) for seed in instance_ids])
    target = output_dir.parent / "oracle" / output_dir.name / "benchmark_results.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(merged, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task-file", type=Path, required=True)
    parser.add_argument("--replay-code", type=Path, required=True)
    parser.add_argument("--working-directory", type=Path)
    parser.add_argument("--import-directory", type=Path)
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
    parser.add_argument("--capture-keyframes", action=argparse.BooleanOptionalAction, default=True)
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
    sys.path.insert(0, str(root))
    os.environ['PYTHONPATH'] = f'{root}/policies/ASPIRE:{root}'
    from robolab.benchmark.aspire_execution import ResidentReplayExecutor
    os.environ['OMNI_KIT_ACCEPT_EULA'] = 'YES'
    os.environ['ACCEPT_EULA'] = 'Y'
    os.environ['PRIVACY_CONSENT'] = 'Y'
    # The same resident runner owns startup and policy timing in both paths.
    # Each request is one seed; native result files retain their normal schema.
    executor = ResidentReplayExecutor(cwd=root)
    def stop(signum, frame):
        executor.close(force=True)
        raise KeyboardInterrupt(f'signal {signum}')
    handlers = {sig: signal.signal(sig, stop) for sig in (signal.SIGINT, signal.SIGTERM)}
    multiple = len(args.instance_ids) > 1
    try:
        for seed in args.instance_ids:
            base = output_dir / f'seed_{seed:04d}' if multiple else output_dir
            base.mkdir(parents=True, exist_ok=True)
            command = [sys.executable, str(Path(__file__).resolve()),
                '--task-file', str(task_file), '--replay-code', str(replay_code),
                '--instance-ids', str(seed), '--output-dir', str(base),
                '--service-config', str(service_config), '--model', args.model,
                '--protocol', args.protocol, '--evaluation-mode', args.evaluation_mode,
                '--seed-timeout-seconds', str(args.seed_timeout_seconds), '--headless',
                '--capture-keyframes' if args.capture_keyframes else '--no-capture-keyframes',
                *([] if seed_file is None else ['--seed-file', str(seed_file)]),
                *([] if args.working_directory is None else ['--working-directory', str(args.working_directory.resolve())]),
                *([] if args.import_directory is None else ['--import-directory', str(args.import_directory.resolve())]), *passthrough]
            with (base / 'runner.log').open('a') as log:
                try:
                    result = executor.run(command, log=log, timeout_seconds=args.seed_timeout_seconds)
                except subprocess.TimeoutExpired as error:
                    terminal = base.parent / 'oracle' / base.name
                    terminal.mkdir(parents=True, exist_ok=True)
                    (terminal / 'terminal_status.json').write_text(json.dumps({
                        'status':'policy_timeout', 'error':str(error)}))
                    if not multiple:
                        return 124
                    continue
            if result.returncode:
                return result.returncode
        if multiple:
            _merge_scene_seed_results(output_dir=output_dir, instance_ids=args.instance_ids,
                protocol=args.protocol, task_name=task_file.stem)
        return 0
    finally:
        executor.close()
        for sig, handler in handlers.items():
            signal.signal(sig, handler)


if __name__ == '__main__':
    raise SystemExit(main())
