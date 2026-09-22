"""Run 32 real CAP-X trials with independent simulator and model placement.

Only orchestration changes: the original pilot's child command and architecture
are reused. Two replicas of the same eight held-out seeds preserve task scope.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import run_capx_qwen_pilot_parallel as pilot


def layout_slots(value):
    slots = []
    seen = set()
    for entry in value.split(','):
        gpu, count = map(int, entry.split(':'))
        if gpu < 0 or count < 1 or gpu in seen:
            raise ValueError('GPU indices must be unique and worker counts positive')
        seen.add(gpu)
        slots.extend([gpu]*count)
    if len(slots) != 32:
        raise ValueError('Exactly 32 simulator slots required')
    return slots


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--layout', default='0:4,1:4,2:4,3:4,4:8,5:8')
    p.add_argument('--output', required=True, type=Path)
    p.add_argument('--dry-run', action='store_true')
    p.add_argument('--wait-for-memory-seconds', type=int, default=0)
    p.add_argument('--worker-memory-mib', type=int, default=8704)
    a = p.parse_args()
    slots = layout_slots(a.layout)
    routes = [('http://127.0.0.1:8000/v1/chat/completions','Qwen3.8-27B-FP8-gpu3'),
              ('http://127.0.0.1:8001/v1/chat/completions','Qwen3.8-27B-FP8-gpu6-mm'),
              ('http://127.0.0.1:8002/v1/chat/completions','Qwen3.8-27B-FP8-gpu7'),
              ('http://127.0.0.1:8003/v1/chat/completions','Qwen3.8-27B-FP8-gpu5')]
    tasks = [t for t in pilot.TASKS if t[0] in {'task_01_banana_plate','task_41_nav2_microwave'}]
    plan = []
    for replica in range(2):
        for task_id, task_file, seed_file in tasks:
            for seed in range(9,17):
                i = len(plan)
                endpoint, model = routes[i % 4]
                plan.append(dict(worker=i, replica=replica, gpu=slots[i], task=task_id,
                    task_file=task_file, seed_file=seed_file, seed=seed,
                    endpoint=endpoint, model=model))
    a.output.mkdir(parents=True, exist_ok=True)
    (a.output/'placement.json').write_text(json.dumps(plan, indent=2))
    if a.dry_run:
        print(json.dumps(plan, indent=2)); return 0
    deadline = time.monotonic()+a.wait_for_memory_seconds
    stable = 0
    while True:
        raw = subprocess.check_output(['nvidia-smi','--query-gpu=index,memory.free',
                                      '--format=csv,noheader,nounits'], text=True)
        free = {int(row.split(',')[0]):int(row.split(',')[1]) for row in raw.splitlines()}
        deficits = {g: {'free_mib':free.get(g,0),'required_mib':slots.count(g)*a.worker_memory_mib}
                    for g in set(slots) if free.get(g,0) < slots.count(g)*a.worker_memory_mib}
        stable = stable+1 if not deficits else 0
        if stable >= 3:
            (a.output/'admission.json').write_text(json.dumps({'status':'admitted',
                'free_mib':free,'worker_memory_mib':a.worker_memory_mib,'time':time.time()},indent=2))
            break
        if not deficits and a.wait_for_memory_seconds == 0:
            print('Memory fits now; use --wait-for-memory-seconds >= 30 for stability checks',flush=True)
            return 2
        status = {'status':'waiting_for_simulator_memory','deficits':deficits,'stable_samples':stable,'time':time.time()}
        (a.output/'admission.json').write_text(json.dumps(status,indent=2))
        print(json.dumps(status),flush=True)
        if time.monotonic() >= deadline: return 2
        time.sleep(min(15,max(0,deadline-time.monotonic())))
    os.environ.update(CAPX_QWEN_ENABLE_THINKING='true',CAPX_QWEN_REASONING_EFFORT='medium',
        CAPX_QWEN_REQUEST_TIMEOUT_SECONDS='200',QWEN_MAX_TOKENS='20480',CAPX_MAX_TRIAL_ATTEMPTS='3')
    def stop(signum, _):
        pilot._terminate_active_processes()
        raise SystemExit(128+signum)
    signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGHUP,stop);signal.signal(signal.SIGINT,stop)
    def run(item):
        out = a.output/f"replica_{item['replica']}"/item['task']/f"seed_{item['seed']}"
        job = (item['task'],item['task_file'],item['seed_file'],item['seed'],out)
        rc = pilot._run_job('Qwen3.8-27B-FP8',job,item['gpu'],item['endpoint'],item['model'],
                            'configs/agent_tools/services_local_models.yaml',[],False)
        return {**item,'returncode':rc}
    results = []
    with ThreadPoolExecutor(max_workers=32) as pool:
        for future in as_completed([pool.submit(run,item) for item in plan]):
            results.append(future.result())
            (a.output/'results.json').write_text(json.dumps(results,indent=2))
    return 0 if all(r['returncode']==0 for r in results) else 1


if __name__ == '__main__': raise SystemExit(main())
