#!/usr/bin/env python3
"""Unified evaluation entry point.

This dispatcher deliberately does not import or modify any family runner.
It selects a backend and execs the existing entry point with the remaining
arguments, so cap-x's prompts, observations, and tool contract stay byte-for-
byte on its original path.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _headless_isaac_environment(env: dict[str, str]) -> dict[str, str]:
    """Make dispatcher-launched Isaac runs non-interactive by construction."""
    env["OMNI_KIT_ACCEPT_EULA"] = "YES"
    env["ACCEPT_EULA"] = "Y"
    env["PRIVACY_CONSENT"] = "Y"
    return env


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--architecture", choices=("capx", "aspire", "pi0"), required=True)
    args, rest = parser.parse_known_args(argv)
    commands = {
        "capx": [sys.executable, str(ROOT / "policies/capx_family/evaluate_lift2.py")],
        "aspire": [sys.executable, "-m", "policies.aspire_family.evaluate"],
        "pi0": [sys.executable, str(ROOT / "policies/pi0_family/evaluate_lift2.py")],
    }
    env = _headless_isaac_environment(os.environ.copy())
    env.setdefault("PYTHONPATH", str(ROOT))
    # Keep native runner progress visible when this dispatcher is launched
    # from a shell script (otherwise Python may block-buffer child stdout).
    env.setdefault("PYTHONUNBUFFERED", "1")
    completed = subprocess.run(commands[args.architecture] + rest, cwd=ROOT, env=env)
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
