"""Wait for the five-A2 batch, then exercise the two accepted-A2 production chains.

E2 is the exploratory candidate selected for confirmation, not an adopted winner.
No A2 regeneration, custom Agent runner, threshold tuning, or forced extra inner.
"""
from pathlib import Path
import json,subprocess,time
ROOT=Path(__file__).resolve().parent
m=json.loads((ROOT/'manifest.json').read_text())
candidate=json.loads((ROOT/'screen_decision.json').read_text())['confirmation_candidate']
status=ROOT/'chain_status.json'
def save(value):
    tmp=status.with_suffix('.tmp');tmp.write_text(json.dumps(value,indent=2));tmp.replace(status)
save(dict(state='waiting_for_confirmations',order=['E0',candidate],repeat=1))
while True:
    previous=ROOT/'confirmation_status.json'
    value=json.loads(previous.read_text()) if previous.exists() else {}
    if value.get('state')=='complete':break
    if value.get('state')=='stopped':
        save(dict(state='stopped',reason='Confirmation failed; preserve evidence before further work'))
        raise SystemExit(1)
    time.sleep(5)
for arm in ('E0',candidate):
    project=Path(m['arms'][arm]['project_root'])
    command=[m['execution']['python'],str(project/'scripts/ours/experiments/stagewise_replay.py'),
        'run','--manifest',str(ROOT/'manifest.json'),'--arm',arm,'--sample','task12_o02_p01',
        '--mode','chain-from-a2','--repeat','1']
    save(dict(state='running',arm=arm,command=command,started=time.time(),candidate_status='exploratory; no production adoption'))
    with (ROOT/(arm+'_chain_repeat1_launch.log')).open('x') as log:
        code=subprocess.run(command,cwd=project,stdout=log,stderr=subprocess.STDOUT).returncode
    if code:
        save(dict(state='stopped',arm=arm,returncode=code,reason='Preserved chain failure; inspect before further runs'))
        raise SystemExit(code)
save(dict(state='complete',order=['E0',candidate],finished=time.time()))
