"""Final consistency audit for the paired eight-seed capacity test."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.analyze_capx_seed_capacity import analyze,report,lines,read
from scripts.run_capx_seed_capacity import get


def main():
 p=argparse.ArgumentParser();p.add_argument('root',type=Path);a=p.parse_args();root=a.root.resolve()
 data=analyze(root);report(root,data)
 assert data['complete'],'Experiment is not terminal'
 plan=read(root/'plan.json');expected=set(plan['seeds']);assert expected==set(range(9,17))
 hashes=read(root/'code_hashes.json');repo=Path(__file__).resolve().parents[1]
 source_matches={name:hashlib.sha256((repo/name).read_bytes()).hexdigest()==sha for name,sha in hashes.items()}
 assert all(source_matches.values()),source_matches
 pool=get(plan['groups'][0]['environment']['DSH_MODEL_POOL_URL']+'/metrics')
 assert all(g['pending']==0 and all(b['active']==0 for b in g['backends']) for g in pool['pools'].values()),'Pool still active'
 audit={'time':time.time(),'source_hashes_unchanged':source_matches,'pool_idle':pool,'groups':{}}
 for group in plan['groups']:
  name=group['name'];folder=root/name;summary=data['groups'][name]
  jobs=[v for f in folder.glob('slot_*.json') for v in read(f,[])]
  assert len(jobs)==8 and {j['seed'] for j in jobs}==expected
  checks=[]
  for seed in summary['seeds']:
   assert seed['job'] is not None
   if seed['result'] is not None:
    assert seed['job']['returncode']==0
    assert seed['result']['instance_id']==seed['seed']
    assert seed['result']['attempts']==len(seed['regenerations_by_attempt'])
    assert seed['result']['num_regenerations']==seed['regenerations_by_attempt'][-1]
   else:assert seed['job']['returncode']!=0
   events=lines(folder/'timing'/f"seed_{seed['seed']}"/'execution.jsonl')
   starts={(e['attempt'],e['index']) for e in events if e['event']=='code_start'}
   ends={(e['attempt'],e['index']) for e in events if e['event']=='code_end'}
   assert starts==ends,(name,seed['seed'],'unpaired code intervals')
   for e in events:
    if e['event']=='code_start':assert hashlib.sha256(Path(e['path']).read_bytes()).hexdigest()==e['sha256']
   checks.append(dict(seed=seed['seed'],returncode=seed['job']['returncode'],
     attempts=len(seed['regenerations_by_attempt']),regenerations=seed['regenerations_by_attempt'],
     code_executions=len(ends),success=seed['result']['task_completed'] if seed['result'] else None))
  sessions=list((folder/'harness').glob('seed_*/capx-*'));routes=0;headers=0;missing=[]
  for session in sessions:
   events=lines(session/'response.events.jsonl')
   for e in events:
    if e.get('type')=='pool_route':
     assert e['pool']==name and e['base_url'] in group['endpoints'];routes+=1
    if e.get('type')=='event' and e['event']['type']=='request/header':
     config=e['event']['data']['header']['config']
     assert config['reasoningEffort']=='medium' and config['maxTokens']==20480 and config['temperature']==1,config
     headers+=1
   if not (session/'response.json').exists():missing.append(str(session))
  audit['groups'][name]=dict(seeds=checks,sessions=len(sessions),routed_requests=routes,
   checked_request_headers=headers,missing_response_sessions=missing,
   successes=summary['successes'],infrastructure_failures=summary['infrastructure_failures'],
   server_timing_request_count=summary['server_stages']['inference']['requests'],
   pool_finished=pool['pools'][name]['finished'])
 for launch in read(root/'launches.json'):
  if launch['name']=='pool':continue
  f=Path(f"/proc/{launch['pid']}/cmdline")
  cmd=f.read_bytes().decode(errors='replace') if f.exists() else ''
  assert str(root) not in cmd,'Group controller still alive'
 audit['all_checks_passed']=True
 (root/'completion_audit.json').write_text(json.dumps(audit,indent=2)+'\n')
 print(json.dumps({n:{k:g[k] for k in ['successes','infrastructure_failures','sessions','routed_requests','server_timing_request_count','pool_finished']} for n,g in audit['groups'].items()},indent=2))
 print('All checks passed')

if __name__=='__main__':main()
