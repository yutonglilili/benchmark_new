#!/usr/bin/env python3
"""Select and freeze the deterministic winner from complete validation results."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def select_winner(
    summary_path: Path,
    output_policy: Path,
    output_record: Path,
    *,
    expected_candidates: tuple[str, ...],
) -> dict:
    summary_path = summary_path.expanduser().resolve()
    output_policy = output_policy.expanduser().resolve()
    output_record = output_record.expanduser().resolve()
    if output_policy.exists() or output_record.exists():
        raise FileExistsError("winner output already exists")
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    candidates = summary.get("candidates", [])
    names = tuple(sorted(str(item.get("candidate")) for item in candidates))
    if names != tuple(sorted(expected_candidates)):
        raise ValueError(
            f"validation requires candidates {sorted(expected_candidates)}, got {list(names)}"
        )
    instance_count = len(summary.get("instance_ids", []))
    if instance_count <= 0:
        raise ValueError("validation summary has no instances")
    for candidate in candidates:
        if candidate.get("trial_count") != instance_count:
            raise ValueError(
                f"incomplete validation for {candidate.get('candidate')}: "
                f"{candidate.get('trial_count')} != {instance_count}"
            )
        if any(item.get("missing_result") for item in candidate.get("trials", [])):
            raise ValueError(
                f"missing validation result for {candidate.get('candidate')}"
            )
        terminal_statuses = {
            item.get("terminal_status") for item in candidate.get("trials", [])
            if item.get("terminal_status") is not None
        }
        schema_v2_terminals = (
            (candidate.get("input") or {}).get("evaluation_schema") == 2
            and terminal_statuses
            <= {"policy_timeout", "policy_execution_error", "evaluator_job_error"}
            and all(
                item.get("terminal_status") is None
                or item.get("terminal_status") in terminal_statuses
                for item in candidate.get("trials", [])
            )
        )
        if int(candidate.get("command_returncode", 1)) != 0 and not schema_v2_terminals:
            raise ValueError(
                f"validation command failed for {candidate.get('candidate')}"
            )
    ranked = sorted(
        candidates,
        key=lambda item: (
            -float(item["success_rate"]),
            -float(item["average_reward"]),
            int(item["execution_error_count"]),
            str(item["candidate"]),
        ),
    )
    winner = ranked[0]
    source = Path(winner["code_path"]).resolve()
    if not source.is_file() or _sha256(source) != winner["code_sha256"]:
        raise ValueError("winner source is missing or its hash changed")
    output_policy.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, output_policy)
    output_policy.chmod(0o444)
    record = {
        "schema_version": 1,
        "selected_at": datetime.now(timezone.utc).isoformat(),
        "validation_summary": str(summary_path),
        "validation_summary_sha256": _sha256(summary_path),
        "instance_ids": summary["instance_ids"],
        "ranking_rule": summary["ranking_rule"],
        "winner": winner["candidate"],
        "winner_metrics": {
            "success_rate": winner["success_rate"],
            "average_reward": winner["average_reward"],
            "execution_error_count": winner["execution_error_count"],
        },
        "source_policy": str(source),
        "source_policy_sha256": winner["code_sha256"],
        "frozen_policy": str(output_policy),
        "frozen_policy_sha256": _sha256(output_policy),
    }
    output_record.parent.mkdir(parents=True, exist_ok=True)
    output_record.write_text(
        json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summary", type=Path, required=True)
    parser.add_argument("--output-policy", type=Path, required=True)
    parser.add_argument("--output-record", type=Path, required=True)
    parser.add_argument(
        "--expected-candidates",
        nargs="+",
        default=("candidate_fix", "candidate_evosearch"),
    )
    args = parser.parse_args()
    result = select_winner(
        args.summary,
        args.output_policy,
        args.output_record,
        expected_candidates=tuple(args.expected_candidates),
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
