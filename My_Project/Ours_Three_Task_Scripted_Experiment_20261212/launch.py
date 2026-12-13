"""Start or resume this exact campaign, retaining numbered controller logs."""
from pathlib import Path
import json,subprocess,sys,time,os
R=Path(__file__).resolve().parent
p=R/'configuration/process.json';m=json.loads(p.read_text());resume='--resume' in sys.argv
if m.get('controller_pid'):
 try:os.kill(m['controller_pid'],0)
 except ProcessLookupError:pass
 else:raise SystemExit('Existing controller PID is still alive; inspect before launching.')
argv=['bash','scripts/ours/start_ours_campaign.sh','--config',m['config'],'--tasks',*m['tasks'],'--ours-fix-source',m['fix_source'],'--output',m['execution']]
if resume:argv.append('--resume')
number=len(list((R/'monitor').glob('controller_*.log')))+1
log=R/'monitor'/f'controller_{number:03d}.log'
with log.open('ab',buffering=0) as f:
 proc=subprocess.Popen(argv,cwd=R.parent,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
m.update(controller_pid=proc.pid,status='resumed' if resume else 'launched',launched_at=time.time(),argv=argv,controller_log=str(log))
p.write_text(json.dumps(m,indent=2)+'\n')
with (R/'monitor/launch_history.jsonl').open('a') as f:f.write(json.dumps(m)+'\n')
print(json.dumps(dict(pid=proc.pid,execution=m['execution'],log=str(log),resume=resume)))
