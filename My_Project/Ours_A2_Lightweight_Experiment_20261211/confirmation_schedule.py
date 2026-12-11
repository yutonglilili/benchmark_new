"""Execute only the two pre-registered reverse-order A2 confirmations."""
from pathlib import Path
import json,subprocess,time
ROOT=Path(__file__).resolve().parent
m=json.loads((ROOT/'manifest.json').read_text())
decision=json.loads((ROOT/'screen_decision.json').read_text())
candidate=decision['confirmation_candidate']
status=ROOT/'confirmation_status.json'
def save(value):
    tmp=status.with_suffix('.tmp');tmp.write_text(json.dumps(value,indent=2));tmp.replace(status)
for arm in (candidate,'E0'):
    if not any(r['arm']==arm and r['sample']=='task12_o02_p01' and r['repeat']==2 for r in m['schedule']):
        raise ValueError('confirmation must be registered before launching')
    project=Path(m['arms'][arm]['project_root'])
    command=[m['execution']['python'],str(project/'scripts/ours/experiments/stagewise_replay.py'),
        'run','--manifest',str(ROOT/'manifest.json'),'--arm',arm,'--sample','task12_o02_p01',
        '--mode','independent','--roles','A2','--repeat','2']
    save(dict(state='running',arm=arm,command=command,started=time.time()))
    with (ROOT/(arm+'_repeat2_launch.log')).open('x') as log:
        code=subprocess.run(command,cwd=project,stdout=log,stderr=subprocess.STDOUT).returncode
    result=Path(m['output_root'])/arm/'task12_o02_p01/repeat_2/chain/result_A2.json'
    if code or not result.exists() or json.loads(result.read_text())['status']!='complete':
        save(dict(state='stopped',arm=arm,returncode=code,reason='Preserved failure; inspect before any further run'))
        raise SystemExit(code or 1)
save(dict(state='complete',order=[candidate,'E0'],finished=time.time()))
