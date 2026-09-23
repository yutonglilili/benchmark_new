#!/usr/bin/env python3
"""Actual Isaac manual suite: one process/GPU, frozen seeds, independent verdicts."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import time

import yaml

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--tasks', nargs='*')
    parser.add_argument('--seeds', nargs='+', type=int, default=[1])
    parser.add_argument('--gpus', nargs='+', type=int, default=[0, 1, 2, 3, 4, 5])
    parser.add_argument('--code-budget', type=float, default=180)
    parser.add_argument('--oracle', action='store_true')
    parser.add_argument('--grasp-mode', choices=('atomic','ik'), default='atomic')
    args = parser.parse_args()
    campaign = yaml.safe_load((ROOT/'campaigns/archive/20260923/aspire_single_skill_24_waves.yaml').read_text())
    selected = [task['task_id'] for wave in campaign['waves'] for task in wave['tasks']]
    tasks = args.tasks or selected
    if any(task not in selected for task in tasks):
        parser.error('Tasks must belong to the active 24-task campaign')
    out = Path(args.output_dir).resolve()
    out.mkdir(parents=True, exist_ok=False)
    pending = queue.Queue()
    for task in tasks:
        for seed in args.seeds:
            pending.put((task, seed))
    started = time.time()
    (out/'invocation.json').write_text(json.dumps(vars(args), indent=2)+'\n')
    def worker(gpu):
        results = []
        while True:
            try:
                task, seed = pending.get_nowait()
            except queue.Empty:
                return results
            target = out/f'{task}_seed{seed:02d}'
            log = out/f'{task}_seed{seed:02d}.log'
            env = dict(os.environ, CUDA_VISIBLE_DEVICES=str(gpu), OMNI_KIT_ACCEPT_EULA='YES', ACCEPT_EULA='Y')
            cmd = [sys.executable, str(ROOT/'tests/scripts/run_manual_single_skill.py'),
                   '--task', task, '--seed', str(seed), '--output-dir', str(target),
                   '--code-budget', str(args.code_budget), '--headless', '--device', 'cuda:0']
            if args.oracle:
                cmd.append('--oracle')
            cmd.extend(('--grasp-mode', args.grasp_mode))
            record = {'task': task, 'seed': seed, 'gpu': gpu, 'log': str(log), 'start_time': time.time()}
            print(f'START gpu={gpu} {task} seed={seed}', flush=True)
            with log.open('w') as stream:
                try:
                    result = subprocess.run(cmd, cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT,
                                            timeout=args.code_budget+360)
                    record['returncode'] = result.returncode
                except subprocess.TimeoutExpired:
                    record['returncode'] = -1
                    record['error'] = 'Process watchdog exceeded startup + code + video allowance'
            record['wall_seconds'] = time.time()-record['start_time']
            report = target/'report.json'
            if report.exists():
                data = json.loads(report.read_text())
                record.update({k:data.get(k) for k in ('manual_completed','task_success','execution_seconds','startup_seconds','videos')})
                if data.get('error'):
                    record['error']=data['error']
                if 'execution_seconds' not in data and not record.get('error'):
                    record['error']='Isaac process ended without a completed trial report'
                record['report'] = str(report)
            elif not record.get('error'):
                record['error']='Isaac process ended without a trial report'
            results.append(record)
            (out/f'gpu{gpu}_results.json').write_text(json.dumps(results, indent=2)+'\n')
            print(f"END gpu={gpu} {task} seed={seed} task_success={record.get('task_success')} rc={record['returncode']}", flush=True)
    with ThreadPoolExecutor(max_workers=len(args.gpus)) as executor:
        results = [item for group in executor.map(worker, args.gpus) for item in group]
    summary = {'count':len(results), 'successes':sum(bool(r.get('task_success')) for r in results),
               'wall_seconds':time.time()-started, 'results':results}
    (out/'summary.json').write_text(json.dumps(summary, indent=2)+'\n')
    print(f"SUITE_RESULT {summary['successes']}/{summary['count']}", flush=True)
    return 0 if summary['successes'] == summary['count'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
