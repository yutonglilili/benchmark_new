"""Public status snapshots; no private model transcripts or secret environment."""
from pathlib import Path
from collections import Counter
import json,subprocess,time,os,sys
R=Path(__file__).resolve().parent
read=lambda p:json.loads(p.read_text())
def snapshot():
 m=read(R/'configuration/process.json');root=Path(m['execution']);state=dict(at=time.time(),controller_pid=m['controller_pid'],tasks={})
 try:
  stat=Path(f"/proc/{m['controller_pid']}/stat").read_text().split();state['controller_alive']=stat[2]!='Z'
 except FileNotFoundError:state['controller_alive']=False
 state['gpu']=subprocess.check_output(['nvidia-smi','--query-gpu=index,memory.used,memory.free,utilization.gpu','--format=csv,noheader,nounits'],text=True).strip().splitlines()
 for task in m['tasks']:
  base=root/'ours/tasks'/task;item=dict(gpus=m['task_gpus'][task],workers=4)
  for name in ('interruption.json','result.json','final.json'):
   p=base/name
   if p.exists():item[name]=read(p)
  item['completed_waves']=[p.parent.name for p in sorted(base.glob('outer_*/wave.json'))]
  item['stages']=[]
  for p in sorted((base/'stages').rglob('terminal.json')):
   v=read(p);item['stages'].append(dict(stage=str(p.parent.relative_to(base/'stages')),terminal=v))
  item['stage_count']=len(list((base/'stages').rglob('capability.json')))
  item['active_stages']=[str(p.parent.relative_to(base/'stages'))
                        for p in sorted((base/'stages').rglob('capability.json'))
                        if not any(p.parent.rglob('acceptance.json'))]
  item['completed_execution_records']=len(list((base/'executions').glob('*/attempts/*/record.json')))
  item['resident_workers']=len({p.parent.parent.name for p in (base/'resident-workers/ours_development').glob('slot_*/generation_*/service.json')})
  item['resident_worker_generations']=len(list((base/'resident-workers/ours_development').glob('slot_*/generation_*/service.json')))
  state['tasks'][task]=item
 p=R/'monitor/status.json';tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(state,ensure_ascii=False,indent=2)+'\n');tmp.replace(p)
 # Compact append-only history, rotating well below the requested 100 MB.
 history=R/'monitor/history.jsonl'
 if history.exists() and history.stat().st_size>20_000_000:history.rename(history.with_name(f'history_{time.time_ns()}.jsonl'))
 compact=dict(at=state['at'],controller_alive=state['controller_alive'],gpu=state['gpu'],tasks={k:dict(stage_count=v['stage_count'],completed_waves=v['completed_waves'],interrupted='interruption.json' in v,terminal_count=len(v['stages']),completed_execution_records=v['completed_execution_records'],resident_workers=v['resident_workers']) for k,v in state['tasks'].items()})
 with history.open('a') as f:f.write(json.dumps(compact)+'\n')
 return compact
if __name__=='__main__':
 while True:
  try:state=snapshot()
  except Exception as e:print(type(e).__name__+': '+str(e),flush=True)
  else:
   if '--watch' not in sys.argv:print(json.dumps(state));break
   if not state['controller_alive']:break
  time.sleep(30)
