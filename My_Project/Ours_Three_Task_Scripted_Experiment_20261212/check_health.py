"""Inspect current public execution logs and live handles; never retry automatically."""
from pathlib import Path
from collections import Counter
import json,time,re
R=Path(__file__).resolve().parent
m=json.loads((R/'configuration/process.json').read_text());root=Path(m['execution'])/'ours/tasks'
result=dict(at=time.time(),tasks={})
for task in m['tasks']:
 base=root/task;logs=[]
 log_roots=[base/'executions',base/'final']
 for p in (p for log_root in log_roots for p in log_root.rglob('runner.log')):
  # Bounded recent scan avoids repeatedly rereading complete robot traces.
  with p.open('rb') as f:f.seek(max(0,p.stat().st_size-24000));s=f.read().decode(errors='replace')
  events=[]
  for line in s.splitlines():
   if line.startswith('__ROBOLAB_PERSISTENT_EVENT__='):
    try:events.append(json.loads(line.split('=',1)[1]))
    except ValueError:pass
  error_lines=[line for line in s.splitlines() if
               any(x in line for x in ('CUDA out of memory','Segmentation fault','Fatal Python error'))
               or re.match(r'^\s*[A-Za-z_][\w.]*(?:Error|Exception):', line)]
  logs.append(dict(file=str(p.relative_to(base)),modified_at=p.stat().st_mtime,last_event=events[-1] if events else None,error_lines=error_lines[-8:],bytes=p.stat().st_size))
 stages=[]
 for p in (base/'stages').rglob('terminal.json'):
  stages.append(dict(stage=str(p.parent.relative_to(base/'stages')),terminal=json.loads(p.read_text())))
 result['tasks'][task]=dict(robot_logs=logs,stages=stages,interruption=json.loads((base/'interruption.json').read_text()) if (base/'interruption.json').exists() else None)
(R/'monitor/health.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({task:dict(robot_logs=len(v['robot_logs']),recent_error_logs=sum(bool(x['error_lines']) for x in v['robot_logs']),stages=len(v['stages']),interrupted=v['interruption'] is not None) for task,v in result['tasks'].items()}))
