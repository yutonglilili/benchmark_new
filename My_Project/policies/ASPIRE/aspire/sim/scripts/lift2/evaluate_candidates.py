#!/usr/bin/env python3
"""Execute frozen Lift2 candidate programs and write an EvoSearch leaderboard."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


TRIAL_PATTERN = re.compile(
    r"^trial_(?P<trial>\d+)_sandboxrc_(?P<sandbox>-?\d+)_"
    r"reward_(?P<reward>-?\d+(?:\.\d+)?)_taskcompleted_(?P<completed>[01])$"
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def native_replay_output_dir(base_output_dir: Path) -> Path:
    """Match ASPIRE runner's forced ``oracle`` directory for replay code."""

    base = base_output_dir.expanduser().resolve()
    return base.parent / "oracle" / base.name


def discover_candidates(iteration_dir: Path) -> dict[str, Path]:
    found = {
        path.name: path / "code.py"
        for path in sorted(iteration_dir.iterdir())
        if path.is_dir()
        and path.name.startswith("candidate_")
        and (path / "code.py").is_file()
    }
    if not found:
        raise FileNotFoundError(
            f"no candidate_*/code.py programs found in {iteration_dir}"
        )
    return found


def _trial_records(output_root: Path, instance_ids: list[int]) -> list[dict[str, Any]]:
    by_trial: dict[int, dict[str, Any]] = {}
    for path in sorted(output_root.rglob("trial_*_taskcompleted_*")):
        if not path.is_dir():
            continue
        match = TRIAL_PATTERN.fullmatch(path.name)
        if match is None:
            continue
        trial = int(match.group("trial"))
        if trial in by_trial:
            raise RuntimeError(
                f"multiple terminal directories found for trial {trial}: "
                f"{by_trial[trial]['artifact_dir']} and {path}"
            )
        if trial < 1 or trial > len(instance_ids):
            raise RuntimeError(f"unexpected trial {trial} under {output_root}")
        sandbox_rc = int(match.group("sandbox"))
        by_trial[trial] = {
            "trial": trial,
            "instance_id": instance_ids[trial - 1],
            "task_completed": match.group("completed") == "1",
            "reward": float(match.group("reward")),
            "execution_success": sandbox_rc == 0,
            "sandbox_rc": sandbox_rc,
            "artifact_dir": str(path.resolve()),
        }
    return [by_trial[trial] for trial in sorted(by_trial)]


def _candidate_summary(
    candidate: str,
    code_path: Path,
    instance_ids: list[int],
    output_root: Path,
    returncode: int,
    log_path: Path,
) -> dict[str, Any]:
    trials = _trial_records(output_root, instance_ids)
    found = {trial["trial"] for trial in trials}
    for trial, instance_id in enumerate(instance_ids, start=1):
        if trial not in found:
            trials.append(
                {
                    "trial": trial,
                    "instance_id": instance_id,
                    "task_completed": False,
                    "reward": 0.0,
                    "execution_success": False,
                    "sandbox_rc": None,
                    "artifact_dir": None,
                    "missing_result": True,
                }
            )
    trials.sort(key=lambda item: item["trial"])
    success_count = sum(bool(item["task_completed"]) for item in trials)
    execution_error_count = sum(
        not bool(item["execution_success"]) for item in trials
    )
    return {
        "candidate": candidate,
        "code_path": str(code_path.resolve()),
        "code_sha256": _sha256(code_path),
        "command_returncode": int(returncode),
        "runner_log": str(log_path.resolve()),
        "evaluation_output_dir": str(output_root.resolve()),
        "trial_count": len(trials),
        "success_count": success_count,
        "success_rate": success_count / len(trials) if trials else 0.0,
        "average_reward": (
            sum(float(item["reward"]) for item in trials) / len(trials)
            if trials
            else 0.0
        ),
        "execution_error_count": execution_error_count,
        "trials": trials,
    }


def rank_candidates(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        candidates,
        key=lambda item: (
            -float(item["success_rate"]),
            -float(item["average_reward"]),
            int(item["execution_error_count"]),
            str(item["candidate"]),
        ),
    )


def _write_json(path: Path, value: dict[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iteration-dir", type=Path, required=True)
    parser.add_argument("--task-file", type=Path, required=True)
    parser.add_argument("--instance-ids", type=int, nargs="+", required=True)
    parser.add_argument("--service-config", type=Path, required=True)
    parser.add_argument("--protocol", required=True)
    parser.add_argument(
        "--evaluation-mode",
        choices=("fast", "diagnostic", "full"),
        default="diagnostic",
    )
    parser.add_argument("--expected-candidates", type=int, default=8)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--headless", action="store_true", default=True)
    args, passthrough = parser.parse_known_args()

    iteration_dir = args.iteration_dir.expanduser().resolve()
    task_file = args.task_file.expanduser().resolve()
    service_config = args.service_config.expanduser().resolve()
    if not iteration_dir.is_dir():
        raise FileNotFoundError(iteration_dir)
    for path in (task_file, service_config):
        if not path.is_file():
            raise FileNotFoundError(path)
    if len(args.instance_ids) != len(set(args.instance_ids)):
        parser.error("--instance-ids must not contain duplicates")

    candidates = discover_candidates(iteration_dir)
    if len(candidates) != args.expected_candidates:
        raise ValueError(
            f"expected {args.expected_candidates} candidates, found "
            f"{len(candidates)}: {sorted(candidates)}"
        )
    summary_path = iteration_dir / "iter_summary.json"
    if summary_path.exists() and not args.resume:
        raise FileExistsError(summary_path)

    runner = Path(__file__).with_name("run_frozen_program.py")
    results: list[dict[str, Any]] = []
    for candidate, code_path in candidates.items():
        candidate_dir = code_path.parent
        result_path = candidate_dir / "candidate_result.json"
        if args.resume and result_path.is_file():
            results.append(json.loads(result_path.read_text(encoding="utf-8")))
            continue
        output_container = candidate_dir / "eval"
        base_output_root = output_container / "run"
        output_root = native_replay_output_dir(base_output_root)
        if output_container.exists():
            raise FileExistsError(
                "candidate output exists without resumable result: "
                f"{output_container}"
            )
        log_path = candidate_dir / "runner.log"
        command = [
            sys.executable,
            str(runner),
            "--task-file",
            str(task_file),
            "--replay-code",
            str(code_path),
            "--instance-ids",
            *(str(item) for item in args.instance_ids),
            "--output-dir",
            str(base_output_root),
            "--service-config",
            str(service_config),
            "--protocol",
            args.protocol,
            "--evaluation-mode",
            args.evaluation_mode,
            "--headless",
            *passthrough,
        ]
        with log_path.open("w", encoding="utf-8") as log:
            completed = subprocess.run(
                command,
                cwd=iteration_dir,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=False,
            )
        result = _candidate_summary(
            candidate,
            code_path,
            list(args.instance_ids),
            output_root,
            completed.returncode,
            log_path,
        )
        _write_json(result_path, result)
        results.append(result)

    ranked = rank_candidates(results)
    summary = {
        "schema_version": 1,
        "protocol": args.protocol,
        "task_file": str(task_file),
        "instance_ids": list(args.instance_ids),
        "candidate_count": len(ranked),
        "ranking_rule": [
            "success_rate_desc",
            "average_reward_desc",
            "execution_error_count_asc",
            "candidate_name_asc",
        ],
        "best_candidate": ranked[0]["candidate"],
        "best_success_rate": ranked[0]["success_rate"],
        "candidates": ranked,
    }
    _write_json(summary_path, summary)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
