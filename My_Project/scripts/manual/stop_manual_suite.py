#!/usr/bin/env python3
"""Stop one explicitly identified suite, preserve verdicts, quit its private MPS."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess

import psutil


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--launch', type=Path, required=True)
    parser.add_argument('--reason', required=True)
    args = parser.parse_args()
    info = json.loads(args.launch.read_text())
    parent = psutil.Process(info['pid'])
    command = parent.cmdline()
    formal = any('run_formal_single_skill_suite.py' in item for item in command)
    root = Path(info.get('root', command[command.index('--output-dir')+1])).resolve()
    if not formal and not any('run_manual_single_skill_suite.py' in item for item in command):
        raise RuntimeError('PID is not a manual suite')
    destination = Path(command[command.index('--output-dir') + 1])
    if not destination.is_absolute():
        destination = Path(parent.cwd()) / destination
    if destination.resolve() != root:
        raise RuntimeError('PID output directory differs from launch record')
    if formal:
        # Stop dispatch first, then terminate only this verified controller's
        # process tree and its explicitly registered private MPS controllers.
        os.kill(parent.pid, signal.SIGSTOP)
        children = parent.children(recursive=True)
        groups = {os.getpgid(p.pid) for p in children if p.is_running()}
        owned_ids = {p.pid for p in children}
        groups = groups & owned_ids
        groups.discard(os.getpgrp())
        groups.discard(os.getpgid(parent.pid))
        for group in groups:
            try:os.killpg(group, signal.SIGTERM)
            except ProcessLookupError:pass
        _, alive = psutil.wait_procs(children, timeout=5)
        for process in alive:
            try:process.kill()
            except psutil.NoSuchProcess:pass
        os.kill(parent.pid, signal.SIGKILL)
        psutil.wait_procs(alive,timeout=3)
        cleanup=[]
        services=root/'mps/services.json'
        if services.exists():
            for gpu,record in json.loads(services.read_text()).items():
                if not Path(record['log']).resolve().is_relative_to(root):
                    raise RuntimeError('MPS log is outside this campaign')
                result=subprocess.run(['nvidia-cuda-mps-control'],input='quit\n',text=True,
                    capture_output=True,timeout=20,env={**os.environ,
                    'CUDA_VISIBLE_DEVICES':record['uuid'],'CUDA_MPS_PIPE_DIRECTORY':record['pipe'],
                    'CUDA_MPS_LOG_DIRECTORY':record['log']})
                cleanup.append(dict(gpu=gpu,returncode=result.returncode,stderr=result.stderr))
        completed=sorted(str(p) for p in root.glob('tasks/*/evaluation/manual/seed_*/trial-result.json'))
        payload=dict(reason=args.reason,status='stopped_for_code_revision',
                     completed_result_records=completed,terminated_descendants=len(children),
                     mps_cleanup=cleanup,interrupted_trials='retained as incomplete; never counted as terminal failures')
        (root/'stopped.json').write_text(json.dumps(payload,indent=2)+'\n')
        (root/'campaign_status.json').write_text(json.dumps({'status':'stopped_for_code_revision','reason':args.reason},indent=2)+'\n')
        print(json.dumps({'status':payload['status'],'completed_result_records':len(completed),
                          'terminated_descendants':len(children),'mps_cleanup':cleanup}))
        return
    os.kill(parent.pid, signal.SIGSTOP)
    children = parent.children(recursive=True)
    trials = [p for p in children if any('run_manual_single_skill.py' in a for a in p.cmdline())]
    for process in trials:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    os.kill(parent.pid, signal.SIGKILL)
    psutil.wait_procs(children, timeout=3)
    known = {(r['task'], r['seed']) for f in root.glob('gpu*_worker*_results.json')
             for r in json.loads(f.read_text())}
    extra = []
    for path in root.glob('task_*/report.json'):
        data = json.loads(path.read_text())
        task, text = path.parent.name.rsplit('_seed', 1)
        seed = int(text)
        if (task, seed) in known or 'execution_seconds' not in data:
            continue
        extra.append(dict(task=task, seed=seed, report=str(path),
                          log=str(root/(path.parent.name+'.log')),
                          task_success=data.get('task_success'),
                          execution_seconds=data['execution_seconds'],
                          returncode=None, harvested_after_stop=True))
    (root/'gpu_harvested_worker0_results.json').write_text(json.dumps(extra, indent=2)+'\n')
    cleanup = []
    services = root/'mps/services.json'
    if services.exists():
        for gpu, record in json.loads(services.read_text()).items():
            result = subprocess.run(
                ['nvidia-cuda-mps-control'], input='quit\n', text=True,
                capture_output=True, timeout=20,
                env={**os.environ, 'CUDA_VISIBLE_DEVICES': record['uuid'],
                     'CUDA_MPS_PIPE_DIRECTORY': record['pipe'],
                     'CUDA_MPS_LOG_DIRECTORY': record['log']})
            cleanup.append(dict(gpu=gpu, returncode=result.returncode, stderr=result.stderr))
    payload = dict(reason=args.reason, harvested=len(extra),
                   interrupted_trial_processes=len(trials), mps_cleanup=cleanup)
    (root/'stopped.json').write_text(json.dumps(payload, indent=2)+'\n')
    print(json.dumps(payload))


if __name__ == '__main__':
    main()
