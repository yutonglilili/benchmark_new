#!/usr/bin/env python3
"""Import completed Fix programs and run the current Ours tool-pool protocol."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--tasks', nargs='+')
    parser.add_argument('--gpus', nargs='+', type=int)
    parser.add_argument('--prepare-only', action='store_true', help='Print the current protocol plan without running tasks')
    parser.add_argument('--resume', action='store_true')
    args = parser.parse_args(argv)
    from scripts.benchmark import main as benchmark_main
    command = ['plan' if args.prepare_only else 'run', '--architecture', 'ours', '--config', str(args.config),
               '--ours-fix-source', str(args.source), '--output', str(args.output)]
    if args.tasks: command += ['--tasks', *args.tasks]
    if args.gpus: command += ['--gpus', *[str(gpu) for gpu in args.gpus]]
    if args.resume: command += ['--resume']
    return benchmark_main(command)


if __name__ == '__main__': raise SystemExit(main())
