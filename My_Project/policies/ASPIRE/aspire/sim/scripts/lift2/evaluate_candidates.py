#!/usr/bin/env python3
"""Execute frozen Lift2 candidate programs and write an EvoSearch leaderboard."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import signal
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


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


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
    *,
    protocol: str | None = None,
) -> dict[str, Any]:
    benchmark_results = output_root / "benchmark_results.json"
    native_result: dict[str, Any] | None = None
    if benchmark_results.is_file():
        native_result = json.loads(benchmark_results.read_text(encoding="utf-8"))
        if protocol is not None and native_result.get("protocol") != protocol:
            raise RuntimeError(
                f"native protocol mismatch for {candidate}: "
                f"{native_result.get('protocol')!r} != {protocol!r}"
            )
        if native_result.get("requested_instance_ids") != instance_ids:
            raise RuntimeError(
                f"native instance mapping mismatch for {candidate}: "
                f"{native_result.get('requested_instance_ids')!r} != {instance_ids!r}"
            )
        trials = []
        for task_payload in (native_result.get("tasks") or {}).values():
            trials.extend(task_payload.get("trials") or [])
        trial_ids = [trial.get("instance_id") for trial in trials]
        if trial_ids != instance_ids or len(trial_ids) != len(set(trial_ids)):
            raise RuntimeError(
                f"native trials do not map one-to-one to requested instances for {candidate}"
            )
        for trial in trials:
            executed = Path(str(trial.get("code_path") or ""))
            if not executed.is_file() or _sha256(executed) != _sha256(code_path):
                raise RuntimeError(
                    f"native executed code mismatch for {candidate}, "
                    f"instance {trial.get('instance_id')}"
                )
    else:
        # Preserve explicit missing results when the native wrapper itself fails
        # before it can emit its structured result document.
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
        "benchmark_results": (
            str(benchmark_results.resolve()) if benchmark_results.is_file() else None
        ),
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


def _input_record(
    *,
    candidate: str,
    code_path: Path,
    task_file: Path,
    service_config: Path,
    seed_file: Path | None,
    instance_ids: list[int],
    protocol: str,
    evaluation_mode: str,
) -> dict[str, Any]:
    return {
        "candidate": candidate,
        "code_sha256": _sha256(code_path),
        "task_file_sha256": _sha256(task_file),
        "service_config_sha256": _sha256(service_config),
        "seed_file_sha256": _sha256(seed_file) if seed_file is not None else None,
        "instance_ids": instance_ids,
        "protocol": protocol,
        "evaluation_mode": evaluation_mode,
    }


def _result_matches_inputs(result: dict[str, Any], expected: dict[str, Any]) -> bool:
    return (
        result.get("input") == expected
        and result.get("candidate") == expected["candidate"]
        and result.get("code_sha256") == expected["code_sha256"]
        and [trial.get("instance_id") for trial in result.get("trials", [])]
        == expected["instance_ids"]
    )


def _recover_attempt(
    attempt_manifest: Path,
    *,
    expected: dict[str, Any],
    code_path: Path,
) -> dict[str, Any] | None:
    """Finalize an interrupted attempt only when all native results are present."""

    record = json.loads(attempt_manifest.read_text(encoding="utf-8"))
    if record.get("input") != expected:
        return None
    attempt = attempt_manifest.parent
    output_root = Path(record["evaluation_output_dir"])
    log_path = attempt / "runner.log"
    try:
        native = json.loads(
            (output_root / "benchmark_results.json").read_text(encoding="utf-8")
        )
        recovered_returncode = 0 if native.get("run_status") == "complete" else 1
        result = _candidate_summary(
            expected["candidate"],
            code_path,
            expected["instance_ids"],
            output_root,
            recovered_returncode,
            log_path,
            protocol=expected["protocol"],
        )
        if recovered_returncode != 0 or any(
            trial.get("missing_result") for trial in result["trials"]
        ):
            raise RuntimeError("interrupted native replay has no complete result")
    except Exception as error:
        record.update(
            status="abandoned",
            error=str(error),
            abandoned_at=_now(),
        )
        _write_json(attempt_manifest, record)
        return None
    result["input"] = expected
    result["attempt_manifest"] = str(attempt_manifest.resolve())
    record.update(
        status="complete",
        command_returncode=recovered_returncode,
        result_sha256=None,
        recovered_at=_now(),
    )
    return {"record": record, "result": result}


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


def _run_candidate_process(
    command: list[str], *, cwd: Path, log, timeout_seconds: int | None
) -> subprocess.CompletedProcess[str]:
    """Run one candidate in its own process group and enforce its hard timeout."""
    # Keep the no-timeout path as a normal ``subprocess.run`` call.  Besides
    # avoiding needless process-group setup for standalone users, this keeps
    # the helper straightforward to replace in controller/fault-injection
    # tests.
    if timeout_seconds is None:
        return subprocess.run(
            command,
            cwd=cwd,
            stdout=log,
            stderr=subprocess.STDOUT,
            check=False,
        )
    process = subprocess.Popen(
        command,
        cwd=cwd,
        stdout=log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
        text=True,
    )
    try:
        returncode = process.wait(
            timeout=None if timeout_seconds is None else max(1, int(timeout_seconds))
        )
    except subprocess.TimeoutExpired as error:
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
        raise error
    return subprocess.CompletedProcess(command, returncode)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iteration-dir", type=Path, required=True)
    parser.add_argument("--task-file", type=Path, required=True)
    parser.add_argument("--instance-ids", type=int, nargs="+", required=True)
    parser.add_argument("--service-config", type=Path, required=True)
    parser.add_argument("--seed-file", type=Path, default=None)
    parser.add_argument("--protocol", required=True)
    parser.add_argument(
        "--evaluation-mode",
        choices=("fast", "diagnostic", "full"),
        default="diagnostic",
    )
    parser.add_argument("--expected-candidates", type=int, default=8)
    parser.add_argument(
        "--timeout-seconds",
        type=int,
        default=None,
        help="Hard timeout for each native candidate replay subprocess.",
    )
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
        expected_input = _input_record(
            candidate=candidate,
            code_path=code_path,
            task_file=task_file,
            service_config=service_config,
            seed_file=(
                None
                if args.seed_file is None
                else args.seed_file.expanduser().resolve()
            ),
            instance_ids=list(args.instance_ids),
            protocol=args.protocol,
            evaluation_mode=args.evaluation_mode,
        )
        if args.resume and result_path.is_file():
            prior_result = json.loads(result_path.read_text(encoding="utf-8"))
            if not _result_matches_inputs(prior_result, expected_input):
                raise RuntimeError(
                    f"stale or modified candidate result for {candidate}; "
                    "refusing to mix evaluation inputs"
                )
            attempt_manifest = Path(str(prior_result.get("attempt_manifest") or ""))
            if not attempt_manifest.is_file():
                raise RuntimeError(f"missing attempt manifest for {candidate}")
            attempt_record = json.loads(attempt_manifest.read_text(encoding="utf-8"))
            if (
                attempt_record.get("status") != "complete"
                or attempt_record.get("input") != expected_input
                or attempt_record.get("result_sha256") != _sha256(result_path)
            ):
                raise RuntimeError(f"invalid completed attempt provenance for {candidate}")
            results.append(prior_result)
            continue
        attempts_dir = candidate_dir / "evaluation_attempts"
        attempts_dir.mkdir(exist_ok=True)
        recovered_result = None
        if args.resume:
            for prior_manifest in sorted(
                attempts_dir.glob("attempt_*/attempt-manifest.json")
            ):
                prior_record = json.loads(prior_manifest.read_text(encoding="utf-8"))
                if prior_record.get("status") != "running":
                    continue
                recovered = _recover_attempt(
                    prior_manifest,
                    expected=expected_input,
                    code_path=code_path,
                )
                if recovered is None:
                    continue
                if recovered_result is not None:
                    raise RuntimeError(
                        f"multiple recoverable attempts found for {candidate}"
                    )
                recovered_result = (prior_manifest, recovered)
        if recovered_result is not None:
            prior_manifest, recovered = recovered_result
            result = recovered["result"]
            _write_json(result_path, result)
            recovered["record"]["result_sha256"] = _sha256(result_path)
            _write_json(prior_manifest, recovered["record"])
            results.append(result)
            continue
        attempt_number = len(list(attempts_dir.glob("attempt_*"))) + 1
        output_container = attempts_dir / f"attempt_{attempt_number:03d}"
        base_output_root = output_container / "run"
        output_root = native_replay_output_dir(base_output_root)
        output_container.mkdir()
        log_path = output_container / "runner.log"
        attempt_manifest = output_container / "attempt-manifest.json"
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
            *( [] if args.seed_file is None else ["--seed-file", str(args.seed_file.expanduser().resolve())] ),
            "--protocol",
            args.protocol,
            "--evaluation-mode",
            args.evaluation_mode,
            "--headless",
            *passthrough,
        ]
        attempt_record = {
            "schema_version": 1,
            "status": "running",
            "input": expected_input,
            "command": command,
            "evaluation_output_dir": str(output_root.resolve()),
            "started_at": _now(),
        }
        _write_json(attempt_manifest, attempt_record)
        with log_path.open("w", encoding="utf-8") as log:
            try:
                completed = _run_candidate_process(
                    command,
                    cwd=iteration_dir,
                    log=log,
                    timeout_seconds=args.timeout_seconds,
                )
            except subprocess.TimeoutExpired as error:
                message = (
                    f"native replay timed out after {args.timeout_seconds}s for "
                    f"{candidate}"
                )
                log.write(f"\n{message}\n")
                attempt_record.update(
                    status="infrastructure_failed",
                    command_returncode=None,
                    error=message,
                    finished_at=_now(),
                )
                _write_json(attempt_manifest, attempt_record)
                _write_json(
                    output_container / "terminal_status.json",
                    {
                        "schema_version": 1,
                        "status": "timeout",
                        "error": message,
                        "recorded_at": _now(),
                    },
                )
                raise RuntimeError(message) from error
        try:
            result = _candidate_summary(
                candidate,
                code_path,
                list(args.instance_ids),
                output_root,
                completed.returncode,
                log_path,
                protocol=args.protocol,
            )
            if completed.returncode != 0 or any(
                trial.get("missing_result") for trial in result["trials"]
            ):
                raise RuntimeError(
                    f"native replay did not complete all instances for {candidate} "
                    f"(returncode={completed.returncode})"
                )
            result["input"] = expected_input
            result["attempt_manifest"] = str(attempt_manifest.resolve())
            _write_json(result_path, result)
            attempt_record.update(
                status="complete",
                command_returncode=completed.returncode,
                result_sha256=_sha256(result_path),
                finished_at=_now(),
            )
            _write_json(attempt_manifest, attempt_record)
        except Exception as error:
            attempt_record.update(
                status="infrastructure_failed",
                command_returncode=completed.returncode,
                error=str(error),
                finished_at=_now(),
            )
            _write_json(attempt_manifest, attempt_record)
            raise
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
