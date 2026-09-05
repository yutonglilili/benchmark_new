#!/usr/bin/env python3
"""Run one frozen program through ASPIRE's native Lift2 trial path."""

from __future__ import annotations

import argparse
import os
import subprocess
from pathlib import Path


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
    evaluation_python = _evaluation_python()
    command = [
        str(evaluation_python),
        str(root / "scripts/evaluate.py"),
        "--architecture",
        "aspire",
        "--task-file",
        str(task_file),
        "--replay-code",
        str(replay_code),
        "--instance-ids",
        *(str(item) for item in args.instance_ids),
        "--output-dir",
        str(output_dir),
        "--service-config",
        str(service_config),
        "--model",
        args.model,
        "--protocol",
        args.protocol,
        "--evaluation-mode",
        args.evaluation_mode,
        "--headless",
        *( [] if seed_file is None else ["--seed-file", str(seed_file)] ),
        *passthrough,
    ]
    return subprocess.run(command, cwd=root, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
