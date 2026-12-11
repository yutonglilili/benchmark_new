"""One pre-registered follow-up after an existing model slot finishes."""
import argparse,json,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parent

def main():
 p=argparse.ArgumentParser();p.add_argument('--wait-result',required=True);p.add_argument('--arm',required=True);p.add_argument('--role',required=True);p.add_argument('--repeat',type=int,default=1);a=p.parse_args()
 m=json.loads((ROOT/'manifest.json').read_text());out=Path(m['output_root'])/a.arm/'task12_o02_p01'/f'repeat_{a.repeat}'/('chain' if a.role=='A2' else 'independent_'+a.role)
 result=out/('result_'+a.role+'.json')
 if result.exists():raise ValueError('follow-up already has a result; do not duplicate '+str(result))
 wait=Path(a.wait_result)
 print('Waiting for',str(wait),flush=True)
 while True:
  try:status=json.loads(wait.read_text()).get('status')
  except (FileNotFoundError,ValueError):status=None
  if status in ('complete','failed'):break
  time.sleep(10)
 print('Starting',a.arm,a.role,'after dependency',status,flush=True)
 log=ROOT/'validation'/f'{a.arm}_r{a.repeat}_{a.role}.log'
 with log.open('x') as f:
  r=subprocess.run([sys.executable,'-B',str(ROOT.parent/'scripts/ours/experiments/stagewise_replay.py'),'run','--manifest',str(ROOT/'manifest.json'),'--arm',a.arm,'--sample','task12_o02_p01','--repeat',str(a.repeat),'--roles',a.role],stdout=f,stderr=subprocess.STDOUT,cwd=ROOT.parent)
 print('Finished',a.arm,a.role,'exit',r.returncode,flush=True);sys.exit(r.returncode)
if __name__=='__main__':main()
