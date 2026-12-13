"""Run accepted A4 programs on the identical 12-seed development cohort.

No model calls. Uses the production cache, native execution and effect classifier.
Repeat invocation resumes trusted samples and never replays a completed matrix.
"""
import argparse,json,sys,threading
from pathlib import Path
HERE=Path(__file__).resolve().parent
m=json.loads((HERE/next(name for name in ('manifest_a4_reuse.json','manifest_v2.json','manifest.json') if (HERE/name).exists())).read_text())
p=argparse.ArgumentParser();p.add_argument('--arm',required=True);p.add_argument('--sample',required=True);p.add_argument('--gpu',type=int,required=True);args=p.parse_args()
project=Path(m['arms'][args.arm]['project_root']);sys.path.insert(0,str(project))
from scripts.ours.experiments.stagewise_replay import arm_config,run_root,read,write
from policies.ours.tool_pool.services import TaskServices
from policies.ours.tool_pool.pool import Pool
from policies.ours.tool_pool.storage import publish,locked
from policies.ours.tool_pool.execution import execute_wave
from policies.ours.tool_pool.records import development_scores
sample=m['samples'][args.sample]
base=run_root(m,args.arm,args.sample,1,'A4','independent')
result=read(base/'result_A4.json')
if result['status']!='complete':raise ValueError('A4 must be accepted before behavioral execution')
root=base/'ours/tasks'/f"task_{sample['task']}";shared=base/'ours/library'
config=arm_config(m,args.arm)
task=next(t for t in config['selected_tasks'] if t['task_id']==f"task_{sample['task']}")
source=Path(m['source_execution']['path'])/'ours/tasks'/task['task_id']
manifest=read(source/'task_manifest.json')
svc=TaskServices(config,task,root,manifest,Pool(shared,manifest['public_api']),shared,[args.gpu]*4,threading.Event())
svc.outer=sample['outer'];svc.cache.resume=True
outer=root/f"outer_{sample['outer']:02d}"
publish(outer/'C_t.json',read(source/f"outer_{sample['outer']:02d}/C_t.json"))
programs={pid:svc.program(pid) for pid in result['details']['program_ids']}
quality=base/'behavior';quality.mkdir(exist_ok=True)
with locked(quality/'run.lock'):
 try:
  matrix_file=quality/'matrix.json'
  matrix=read(matrix_file) if matrix_file.exists() else execute_wave(list(programs.values()),None,manifest,manifest['dev_seeds'],svc.cache,seen_execution_ids=[])
  if not matrix['complete']:raise RuntimeError('incomplete trusted development cohort')
  if not matrix_file.exists():publish(matrix_file,matrix)
  wave_file=quality/'wave.json'
  wave=read(wave_file) if wave_file.exists() else svc.wave(matrix,list(programs.values()),None,sample['outer'])
  if not wave_file.exists():publish(wave_file,wave)
  exact=development_scores(wave['rows'],manifest['dev_seeds'])
  scores={pid:dict(success_rate_exact=str(values[0]),mean_progress_exact=str(values[1]),
                   success_rate=float(values[0]),mean_progress=float(values[1])) for pid,values in exact.items()}
  write(quality/'report.json',dict(arm=args.arm,sample=args.sample,model_calls=0,
   seeds=manifest['dev_seeds'],program_count=len(programs),scores=scores,
   real_executions=len(matrix['records']),complete=True,gpu=args.gpu,workers=4))
  print(json.dumps(dict(arm=args.arm,sample=args.sample,scores=scores)))
 finally:svc.native.close()
