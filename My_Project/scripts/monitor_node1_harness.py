"""Read-only node1 stage inspection controlled from node4; save local evidence."""
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess


REMOTE = r'''
from pathlib import Path
import collections,json,subprocess
root=Path('/home/lyt/benchmark_new/My_Project/outputs/harness_node1')
report={'stages':{},'worker_processes':{'capx_isaac':[],'aspire_queue':[]}}
for name in ['capx_w8_run01','aspire_w8_run01']:
    p=root/name
    counts=collections.Counter(); calls=collections.Counter(); times=[]; query_times=[]; errors=[]
    for f in p.rglob('response.json'):
        if '/reasoning/' in str(f):continue
        d=json.loads(f.read_text());counts[d.get('terminal_reason')]+=1;times.append(d.get('duration_ms',0)/1000)
        if d.get('is_error'):errors.append({'path':str(f),'reason':d.get('terminal_reason')})
    # Includes API calls in invocations whose overall Agent turn is still live.
    for f in p.rglob('response.events.jsonl'):
        if '/reasoning/' in str(f):continue
        for line in f.read_text().splitlines():
            try:r=json.loads(line)
            except json.JSONDecodeError:continue
            if r.get('type')=='api_call':
                calls[r['call'].get('status')]+=1;query_times.append(r['call'].get('seconds',0))
    stage={'invocations':dict(counts),'api_calls':dict(calls),'errors':errors,
           'longest_invocation_seconds':max(times,default=None),'longest_query_seconds':max(query_times,default=None)}
    launch=p/'launch.json'
    if launch.exists():stage['launch']=json.loads(launch.read_text())
    stage['benchmark_result_files_excluding_reasoning_mirrors']=sum('/reasoning/' not in str(f) for f in p.rglob('benchmark_results.json'))
    report['stages'][name]=stage
for proc in Path('/proc').iterdir():
    if not proc.name.isdigit():continue
    try:args=(proc/'cmdline').read_bytes().decode().replace('\0',' ')
    except (OSError,UnicodeError):continue
    if 'capx_w8_run01' in args and '/policies/capx_family/evaluate_lift2.py' in args:report['worker_processes']['capx_isaac'].append(int(proc.name))
    if 'aspire_w8_run01' in args and 'scripts/isaac_sim_worker.py' in args:report['worker_processes']['aspire_queue'].append(int(proc.name))
report['gpu']=subprocess.check_output(['nvidia-smi','--query-gpu=index,memory.used,utilization.gpu','--format=csv'],text=True)
print(json.dumps(report))
'''


def main():
    result = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10',
        'lyt@172.31.0.119', '/home/lyt/miniconda3/envs/lyt_isaac50/bin/python', '-'],
        input=REMOTE, text=True, capture_output=True, check=True, timeout=45)
    report = json.loads(result.stdout)
    report['observed_at_utc'] = datetime.now(timezone.utc).isoformat()
    root = Path(__file__).resolve().parents[1] / 'outputs/harness_node1/monitor'
    root.mkdir(parents=True, exist_ok=True)
    path = root / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S') + '.json')
    path.write_text(json.dumps(report, indent=2))
    print(json.dumps({'evidence': str(path), 'workers': {k:len(v) for k,v in report['worker_processes'].items()},
        'stages': {k:{field:value for field,value in row.items() if field!='launch'} for k,row in report['stages'].items()},
        'gpu': report['gpu']}, indent=2))


if __name__ == '__main__':
    main()
