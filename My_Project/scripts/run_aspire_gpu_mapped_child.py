"""Run the unchanged single-task ASPIRE controller with explicit worker GPUs.

Only each simulation worker's CUDA_VISIBLE_DEVICES is changed. Actor lifecycle,
Fix/EvoSearch, tool schemas, candidate counts and validation remain native.
"""
import argparse
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def worker_environment(environment, gpu_map, worker_index):
    if not 0 <= worker_index < len(gpu_map):
        raise ValueError('Worker index outside explicit GPU map')
    return {**environment,'CUDA_VISIBLE_DEVICES':str(gpu_map[worker_index])}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--gpu-map',required=True)
    args,forwarded=p.parse_known_args()
    gpu_map=[int(value) for value in args.gpu_map.split(',')]
    if len(gpu_map)!=8 or any(g<0 for g in gpu_map):
        raise ValueError('Each logical model group requires eight simulation workers')
    from scripts import run_aspire_campaign as native
    start=native._start_simulation_worker
    def mapped(manifest,root,env,*,worker_index=0):
        if int(manifest.execution['isaac_processes'])!=len(gpu_map):
            raise ValueError('Native worker count does not match GPU map')
        if not set(gpu_map)<=set(manifest.execution['gpu_ids']):
            raise ValueError('Worker GPU outside manifest resource scope')
        return start(manifest,root,worker_environment(env,gpu_map,worker_index),worker_index=worker_index)
    native._start_simulation_worker=mapped
    sys.argv=['run_aspire_campaign.py',*forwarded]
    return native.main()


if __name__=='__main__':raise SystemExit(main())
