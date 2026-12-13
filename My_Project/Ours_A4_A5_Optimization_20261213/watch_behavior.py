"""Schedule each accepted paired A4 matrix once; failures require explicit review."""
import argparse,concurrent.futures,json,subprocess,time
from pathlib import Path
HERE=Path(__file__).resolve().parent
parser=argparse.ArgumentParser();parser.add_argument('--manifest',default=str(HERE/'manifest.json'));parser.add_argument('--arm');parser.add_argument('--after-baseline',action='store_true');parser.add_argument('--after-arm');args=parser.parse_args()
m=json.loads(Path(args.manifest).read_text());out=Path(m['output_root'])
requested_arms=[args.arm] if args.arm else list(m['arms'])
GPUS={11:7,12:1,15:6}
state_path=HERE/('behavior_scheduler_status_'+args.arm+'.json' if args.arm else 'behavior_scheduler_status.json')
state=json.loads(state_path.read_text()) if state_path.exists() else {}
def run(arm,sample):
 task=m['samples'][sample]['task'];project=Path(m['arms'][arm]['project_root'])
 with (HERE/'run_logs'/f'behavior_{arm}_{sample}.log').open('a') as log:
  rc=subprocess.run([m['execution']['python'],'-B',str(HERE/'run_behavior.py'),'--arm',arm,'--sample',sample,'--gpu',str(GPUS[task])],cwd=project,stdout=log,stderr=subprocess.STDOUT).returncode
 return dict(status='complete' if rc==0 else 'failed',returncode=rc,finished=time.time(),gpu=GPUS[task])
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
 pending={}
 while True:
  busy={sample for _,sample in pending.values()}
  for future,(arm,sample) in list(pending.items()):
   if future.done():state[arm+'/'+sample]=future.result();del pending[future]
  for sample in m['samples']:
   if sample in busy:continue
   predecessor=args.after_arm or ('baseline' if args.after_baseline else None)
   if predecessor and not (out/predecessor/sample/'repeat_1/independent_A4/behavior/report.json').exists():continue
   for arm in requested_arms:
    key=arm+'/'+sample
    if key in state:continue
    result=out/arm/sample/'repeat_1/independent_A4/result_A4.json'
    if not result.exists():continue
    value=json.loads(result.read_text())
    if value['status']=='failed':
     state[key]=dict(status='stage_failed',error=value.get('error'));continue
    if value['status']!='complete':continue
    state[key]=dict(status='running',started=time.time(),gpu=GPUS[m['samples'][sample]['task']])
    pending[pool.submit(run,arm,sample)]=(arm,sample)
    break
  state_path.write_text(json.dumps(state,indent=2))
  if len(state)==len(m['samples'])*len(requested_arms) and not pending:break
  time.sleep(20)
