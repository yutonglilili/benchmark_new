import subprocess,sys,json,os
from pathlib import Path
D=Path(__file__).resolve().parent
m=json.load(open(D/'early.json'));os.environ['PYTHONDONTWRITEBYTECODE']='1'
sid=sys.argv[1]
assert sid in m['samples']
for mode in ['independent','chain-from-a2']:
 with open(D/(sid+'_'+mode+'.log'),'a') as f:
  rc=subprocess.call([sys.executable,'-B','scripts/ours/experiments/stagewise_replay.py','run','--manifest',str(D/'early.json'),'--arm','quality','--sample',sid,'--roles','A2','--mode',mode,'--repeat','1','--worker'],cwd=m['arms']['quality']['project_root'],stdout=f,stderr=f)
 print(sid,mode,rc,flush=True)
 if rc:break
