import subprocess,sys,json,os
from pathlib import Path
D=Path(__file__).resolve().parent
m=json.load(open(D/'early.json'));os.environ['PYTHONDONTWRITEBYTECODE']='1'
for sid in m['samples']:
 with open(D/(sid+'A1.log'),'a') as f:
  rc=subprocess.call([sys.executable,'-B','scripts/ours/experiments/stagewise_replay.py','run','--manifest',str(D/'early.json'),'--arm','quality','--sample',sid,'--roles','A1','--repeat','1','--worker'],cwd=m['arms']['quality']['project_root'],stdout=f,stderr=f)
 print(sid,rc,flush=True)
