"""Sequential coordinator; each arm uses the existing manifest-bound production replay."""
from pathlib import Path
import json,subprocess,time
ROOT=Path(__file__).resolve().parent
m=json.loads((ROOT/'manifest.json').read_text());output=Path(m['output_root'])
status=ROOT/'screen_status.json'
def save(value):
 tmp=status.with_suffix('.tmp');tmp.write_text(json.dumps(value,indent=2));tmp.replace(status)
first=output/'E0/task12_o02_p01/repeat_1/chain/result_A2.json'
save(dict(state='waiting_for_E0',order=['E0','E1','E2'],concurrency=1))
while not first.exists() or json.loads(first.read_text())['status']=='running':time.sleep(5)
if json.loads(first.read_text())['status']!='complete':
 save(dict(state='stopped',arm='E0',reason='first replay failed; inspect preserved failure before continuing'));raise SystemExit(1)
for arm in ['E1','E2']:
 project=Path(m['arms'][arm]['project_root'])
 command=[m['execution']['python'],str(project/'scripts/ours/experiments/stagewise_replay.py'),'run','--manifest',str(ROOT/'manifest.json'),'--arm',arm,'--sample','task12_o02_p01','--mode','independent','--roles','A2','--repeat','1']
 save(dict(state='running',arm=arm,command=command,started=time.time()))
 with (ROOT/(arm+'_repeat1_launch.log')).open('x') as log:
  code=subprocess.run(command,cwd=project,stdout=log,stderr=subprocess.STDOUT).returncode
 if code:
  save(dict(state='stopped',arm=arm,returncode=code,reason='preserve failure and inspect before continuing'));raise SystemExit(code)
save(dict(state='complete',arms=['E0','E1','E2'],finished=time.time()))
