"""Prepare/run four native ASPIRE task replicas with 32 mapped simulator slots.

Two task types, two isolated replicas each; eight native workers per task
Actor. Replica-level capacity evidence is not a single-campaign score.
"""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import yaml
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.run_capx_qwen_layout import layout_slots

PROJECT=Path(__file__).resolve().parents[1]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--template',type=Path,default=PROJECT/'campaigns/archive/20260923/aspire_qwen_128k_two_task_diagnostic.yaml')
    p.add_argument('--layout',default='0:3,1:5,2:5,3:5,4:5,5:5,7:4')
    p.add_argument('--output',type=Path,required=True)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--run',action='store_true')
    mode.add_argument('--preflight-only',action='store_true')
    a=p.parse_args();root=a.output.resolve();slots=layout_slots(a.layout)
    template=yaml.safe_load(a.template.read_text());plan=[]
    models=['Qwen3.8-27B-FP8-gpu3','Qwen3.8-27B-FP8-gpu6-mm','Qwen3.8-27B-FP8-gpu7','Qwen3.8-27B-FP8-gpu5']
    (root/'manifests').mkdir(parents=True,exist_ok=True);(root/'logs').mkdir(exist_ok=True)
    for group in range(4):
        payload=copy.deepcopy(template);task=payload['tasks'][group%2];payload['tasks']=[task]
        gpu_map=slots[group*8:(group+1)*8]
        payload['execution'].update(gpu_ids=sorted(set(gpu_map)),isaac_processes=8,max_parallel_jobs=1)
        identity=hashlib.sha256(f'{root}:{group}'.encode()).hexdigest()[:24]
        payload['scheduler'].update(agent_workers=1,queue_path=f'outputs/queues/aspire-layout-{identity}.db',
            category_order=[task['category']],campaign_id=f'campaign-{identity}',
            queue_namespace=f'campaign-{identity}',controller_id=f'controller-{identity}',worker_pool_id=f'pool-{identity}')
        payload['protocol'].pop('model_routes',None);payload['protocol']['model']=models[group]
        manifest=root/'manifests'/f'group_{group}.yaml'
        rendered=yaml.safe_dump(payload,sort_keys=False)
        if manifest.exists() and manifest.read_text()!=rendered:raise ValueError('Refusing to overwrite changed manifest')
        manifest.write_text(rendered)
        command=[sys.executable,str(PROJECT/'scripts/run_aspire_gpu_mapped_child.py'),
                 '--gpu-map',','.join(map(str,gpu_map)),str(manifest),'--campaign-root',str(root/'runs'/f'group_{group}'),
                 '--service-config',str(PROJECT/'configs/agent_tools/services_local_models.yaml')]
        plan.append({'group':group,'replica':group//2,'task':task['task_id'],'gpu_map':gpu_map,
                     'model':models[group],'endpoint':f'http://127.0.0.1:{8000+group}/v1','command':command})
    (root/'placement.json').write_text(json.dumps(plan,indent=2))
    if not a.run and not a.preflight_only:
        print(json.dumps(plan,indent=2));return 0
    if a.run:
        raw=subprocess.check_output(['nvidia-smi','--query-gpu=index,memory.free','--format=csv,noheader,nounits'],text=True)
        free={int(r.split(',')[0]):int(r.split(',')[1]) for r in raw.splitlines()}
        deficits={g:free.get(g,0) for g in set(slots) if free.get(g,0)<slots.count(g)*8704}
        if deficits:raise RuntimeError(f'Insufficient simulator memory: {deficits}')
    processes=[];streams=[]
    def stop(*_):
        for child in processes:
            if child.poll() is None:os.killpg(child.pid,signal.SIGTERM)
    signal.signal(signal.SIGTERM,lambda *_:(stop(),sys.exit(143)))
    signal.signal(signal.SIGINT,lambda *_:(stop(),sys.exit(130)))
    try:
        for item in plan:
            env={**os.environ,'ASPIRE_AGENT_PROVIDER':'openai_responses','ASPIRE_OPENAI_API_KEY':'local',
                 'ASPIRE_OPENAI_BASE_URL':item['endpoint'],'QWEN_MAX_TOKENS':'20480',
                 'QWEN_CONTEXT_COUNTER_URL':'http://127.0.0.1:8804','PYTHONUNBUFFERED':'1'}
            for key in ('HTTP_PROXY','HTTPS_PROXY','ALL_PROXY','http_proxy','https_proxy','all_proxy'):env.pop(key,None)
            command=item['command']+(['--preflight-only'] if a.preflight_only else [])
            stream=(root/'logs'/f"group_{item['group']}{'_preflight' if a.preflight_only else ''}.log").open('a')
            streams.append(stream)
            processes.append(subprocess.Popen(command,cwd=PROJECT,env=env,stdout=stream,stderr=subprocess.STDOUT,start_new_session=True))
        while any(child.poll() is None for child in processes):time.sleep(1)
        result={'preflight_only':a.preflight_only,'returncodes':[child.returncode for child in processes]}
        (root/('preflight-status.json' if a.preflight_only else 'run-status.json')).write_text(json.dumps(result,indent=2))
        print(json.dumps(result),flush=True)
        return 0 if all(child.returncode==0 for child in processes) else 1
    finally:
        stop()
        for stream in streams:stream.close()


if __name__=='__main__':raise SystemExit(main())
