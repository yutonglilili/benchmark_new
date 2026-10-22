#!/usr/bin/env python3
"""Evaluate discovered candidates through the same execution owner as ASPIRE."""
import argparse
import json
import os
import signal
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[6]
sys.path.insert(0, str(ROOT))
from robolab.benchmark.aspire_execution import TrialExecutor
from robolab.benchmark.readonly_evidence import task_tmp_root


def discover_candidates(iteration_dir: Path) -> dict[str, Path]:
    candidates = {p.parent.name: p for p in sorted(iteration_dir.glob('candidate_*/code.py')) if p.is_file()}
    if not candidates:
        raise FileNotFoundError(f'No candidate_*/code.py in {iteration_dir}')
    return candidates


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--resolved-config', type=Path, required=True)
    parser.add_argument('--task', required=True)
    parser.add_argument('--iteration-dir', type=Path, required=True)
    parser.add_argument('--workspace', type=Path, required=True,
                        help='Actor workspace owning the candidate dependencies and private /tmp')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--gpus', type=int, nargs='+', required=True, help='One configured task GPU group')
    args = parser.parse_args(argv)
    config = json.loads(args.resolved_config.read_text())
    if args.gpus not in config['runtime']['gpu_groups']:
        raise ValueError('GPU group must belong to the resolved experiment allocation')
    if Path(sys.executable).resolve() != Path(config['deployment']['python']).resolve():
        raise RuntimeError('Candidate execution requires deployment.python from the resolved config')
    task = next(t for t in config['selected_tasks'] if t['task_id'] == args.task)
    workspace = args.workspace.resolve(strict=True)
    from robolab.benchmark.cuda_mps import MpsPool
    from robolab.benchmark.unified import environment, worker_gpu_ids
    previous = dict(os.environ)
    pool = MpsPool(args.gpus, args.output / 'mps')
    try:
        env = pool.environment(environment(config, args.output))
        os.environ.clear()
        os.environ.update(env)
        executor = TrialExecutor(config, task, worker_gpu_ids(config['runtime'], args.gpus),
                                 task_tmp=task_tmp_root(workspace), workspace=workspace)
        def stop(signum, frame):
            executor.cancelled.set()
            from robolab.benchmark.aspire_execution import _close_resident_executors
            _close_resident_executors()
            raise KeyboardInterrupt(f'signal {signum}')
        handlers = {sig: signal.signal(sig, stop) for sig in (signal.SIGINT, signal.SIGTERM)}
        try:
            result = executor.evaluate(discover_candidates(args.iteration_dir), config['seeds']['development'],
                args.output, 'aspire_evosearch_development')
        finally:
            executor.close()
            for sig, handler in handlers.items():
                signal.signal(sig, handler)
    finally:
        pool.close()
        os.environ.clear(); os.environ.update(previous)
    return int(not all(row['complete'] for row in result['candidates']))


if __name__ == '__main__':
    raise SystemExit(main())
