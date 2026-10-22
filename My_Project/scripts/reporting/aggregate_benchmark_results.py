#!/usr/bin/env python3
"""Aggregate schema-v2 results without mixing architectures or protocols."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from robolab.eval.benchmark_results import aggregate_documents


def _result_files(inputs: list[Path]) -> list[Path]:
    files: set[Path] = set()
    for path in inputs:
        resolved = path.expanduser().resolve()
        if resolved.is_file():
            files.add(resolved)
        elif resolved.is_dir():
            files.update(resolved.rglob("benchmark_results.json"))
        else:
            raise FileNotFoundError(resolved)
    return sorted(files)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument(
        "--output", type=Path, default=Path("benchmark_summary.json")
    )
    args = parser.parse_args()
    files = _result_files(args.inputs)
    if not files:
        raise FileNotFoundError("No benchmark_results.json files found")
    documents = [json.loads(path.read_text(encoding="utf-8")) for path in files]
    result = aggregate_documents(documents)
    result["source_files"] = [str(path) for path in files]
    output = args.output.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        f"Wrote {output}: architectures={result['architecture_count']} "
        f"protocols={result['protocol_count']} "
        f"task_groups={result['task_count']} "
        f"trials={result['trial_count']} "
        f"macro_success={result['macro_task_success_rate']:.3f}"
    )


if __name__ == "__main__":
    main()
