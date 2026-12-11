"""Run the registered 24K-threshold pair after the current 48K pair finishes."""
import concurrent.futures
import json
from pathlib import Path
import subprocess
import time

ARCHIVE = Path(__file__).resolve().parent
MANIFEST = ARCHIVE/'manifest.json'
M = json.loads(MANIFEST.read_text())
ROOT = Path(M['output_root'])


def finished(arm):
    p=ROOT/arm/'task12_o02_p01/repeat_1/chain/result_A2.json'
    return p.exists() and json.loads(p.read_text()).get('status') in ('complete','failed')


def run(arm):
    if finished(arm):
        return dict(arm=arm,already_finished=True)
    log=ARCHIVE/'validation'/(arm+'_r1_A2.log')
    cmd=[M['execution']['python'],'-B','scripts/ours/experiments/stagewise_replay.py','run',
        '--manifest',str(MANIFEST),'--arm',arm,'--sample','task12_o02_p01','--repeat','1','--roles','A2']
    print(json.dumps(dict(event='starting',arm=arm,time=time.time())),flush=True)
    with log.open('w') as stream:
        p=subprocess.run(cmd,cwd=ARCHIVE.parent,stdout=stream,stderr=subprocess.STDOUT)
    return dict(arm=arm,exit_code=p.returncode,time=time.time())


if __name__=='__main__':
    while not all(finished(a) for a in ['C48','L64']):
        time.sleep(10)
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        a=pool.submit(run,'C24')
        b=pool.submit(run,'L32')
        for f in concurrent.futures.as_completed([a,b]):
            print(json.dumps(f.result()),flush=True)
