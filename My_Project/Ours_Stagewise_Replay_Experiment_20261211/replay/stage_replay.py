"""Nine independent stage replays from sealed 12/11 records; no robot executor."""
import os
os.environ['PYTHONDONTWRITEBYTECODE']='1'
os.environ['OPENBLAS_NUM_THREADS']='1'
os.environ['OMP_NUM_THREADS']='1'
os.environ['CUDA_VISIBLE_DEVICES']='6'
import sys
from pathlib import Path
PROJECT=Path('/home/lyt/benchmark_new/My_Project')
sys.path.insert(0,str(PROJECT))
import json, hashlib, threading, time, traceback, shutil
from copy import deepcopy
from datetime import datetime, timezone
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor, as_completed
from dotenv import load_dotenv
load_dotenv(PROJECT/'.env', override=False)
from policies.ours.tool_pool.agent import Stages, checker_runtime_files, stage_runtime_revision
from policies.ours.tool_pool.search import Analysis, ProblemSearch, accepted_submission
from policies.ours.tool_pool.services import TaskServices
from policies.ours.tool_pool.pool import Pool
from policies.ours.tool_pool.sandbox import IsolatedCalls
from policies.ours.tool_pool.context_index import ContextIndex, load_source
from policies.ours.tool_pool.reference_bindings import resolve
from policies.ours.tool_pool.facts import SealedEvidence
from policies.ours.tool_pool.storage import read_json, encode, identity
from policies.ours.tool_pool.ours_critic_api import assessment
from policies.ours.tool_pool.validation import validate_input, validate_output, validate_metrics, candidate_summary
from policies.ours.runtime import restore_public
RUN=Path(__file__).resolve().parent
SOURCE=Path('/data-training/lyt/outputs/ours_three_tasks_a2_stability_o5_i3_w4_20261211_015335/execution')
CONFIG=read_json(SOURCE/'resolved.json')
SAMPLES=[(11,4),(12,2),(15,3)]
CANCEL=threading.Event()
LOG_LOCK=threading.Lock()

def now():return datetime.now(timezone.utc).isoformat()
def write(path,value):
 path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
 pending=path.with_suffix(path.suffix+'.pending');pending.write_text(json.dumps(value,ensure_ascii=False,allow_nan=False,indent=2));pending.replace(path)
def log(event,**values):
 with LOG_LOCK:
  print(json.dumps(dict(time=now(),event=event,**values),ensure_ascii=False),flush=True)
def link_tree(source,dest):
 for file in source.glob('*.json'):
  target=dest/file.name;target.parent.mkdir(parents=True,exist_ok=True)
  if not target.exists():os.link(file,target)
def freeze_material(oldstage,role,shared):
 cap=read_json(oldstage/'capability.json'); inputs=oldstage/'workspace/inputs'
 skip=set(checker_runtime_files())|{'stage_context.json','task_packet.json','brief.md','stage/system_prompt.md'}
 material={}
 for granted in cap['files']:
  if not granted.startswith('inputs/'):continue
  name=granted.removeprefix('inputs/')
  if name in skip or name.startswith(('stage/a2_guides/','prepared/','checks/')):continue
  source=inputs/name
  data=source.read_bytes(); digest=hashlib.sha256(data).hexdigest();target=shared/'objects'/digest
  target.parent.mkdir(parents=True,exist_ok=True)
  if not target.exists():os.link(source,target)
  material[name]=target
 packet=deepcopy(read_json(inputs/'stage_context.json'))
 for key in ('package_stage','stage_interface','smoke_case_ids','smoke_coverage','case_plan'):packet.pop(key,None)
 for key in ('formal_tools','execution_stats','target','contract','critic','reference_profiles','candidates','matrix','input_schemas'):
  field=key+'_file'
  if field in packet:
   name=packet.pop(field);packet[key]=read_json(inputs/name);material.pop(name,None)
 return packet,material,cap

def service(task,outer,role):
 old=SOURCE/f'ours/tasks/task_{task}';root=RUN/role/f'ours/tasks/task_{task}';shared=root.parent.parent/'library'
 for folder in ('artifacts','epochs','evaluations'):link_tree(SOURCE/'ours/library'/folder,shared/folder)
 manifest=read_json(old/'task_manifest.json')
 s=TaskServices.__new__(TaskServices)
 s.root,s.shared,s.manifest,s.config=root,shared,manifest,CONFIG
 s.method=CONFIG['ours'];s.seed=s.method['sampling_seed'];s.outer=outer
 s.calls=IsolatedCalls(root/'offline',python=CONFIG['deployment']['python'],execution_seconds=300,cancelled=CANCEL)
 s.pool=Pool(shared,manifest['public_api'])
 s.stages=Stages(root,CONFIG['model'],s.method['agent_stage_seconds'],CANCEL,
  assets=(manifest['agent_assets'],CONFIG['deployment']['python']))
 s.prior_waves=[]
 return s

def prepare_all():
 plans=[]
 for task,outer in SAMPLES:
  for role,suffix in [('A1','analysis'),('A2','problems/p01/target_critic'),('A3','problems/p01/inner_01')]:
   s=service(task,outer,role);stage=f'outer_{outer:02d}/{suffix}'
   oldstage=SOURCE/f'ours/tasks/task_{task}/stages'/stage
   packet,material,oldcap=freeze_material(oldstage,role,s.shared)
   s.formal={'tools':packet['formal_tools']}
   cfg=oldcap['host_tools']; contexts=ContextIndex(cfg['source_index']) if role!='A3' else None
   plan=dict(id=f'task_{task}_{role}',task=task,outer=outer,role=role,stage=stage,
    source_stage=str(oldstage),root=str(s.root),source_index=cfg.get('source_index'),
    original_bytes=sum(oldcap['files'].values()),original_files=len(oldcap['files']))
   write(RUN/'plans'/f"{plan['id']}.json",plan)
   plans.append((plan,s,packet,material,contexts))
   log('prepared',id=plan['id'],files=len(material))
 return plans

def frozen_cases(task,outer):
 old=SOURCE/f'ours/tasks/task_{task}'
 state=read_json(old/f'outer_{outer:02d}/problems/p01/problem_state.json')
 prepared=read_json(Path(state['preparation_capability']['root'])/'versions'/state['preparation_version']/'prepared.json')
 complete=read_json(prepared['result'])
 if identity(complete)!=prepared['result_identity']:raise RuntimeError('original frozen cases changed')
 sources={};cases=[]
 for raw in complete['cases']:
  ref=raw['source_ref'];key=ref['sha256']
  if key not in sources:sources[key]=load_source(ref)
  case={k:v for k,v in raw.items() if k!='source_ref'}
  case['source']=sources[key];evidence=SealedEvidence(case['source'])
  case['refs']={r['id']:resolve(r,case['context'],case['source'],case['capture_id'],'after',evidence=evidence,anchor_context=case['context']) for r in state['critic']['references']}
  cases.append(case)
 return state,cases

def score_fixed(search,versions,directory):
 """Original frozen plan, production isolation/contracts/aggregation; errors stay distinct."""
 summaries=[]
 for group,version in versions:
  impl=search.s.pool.artifact(version)['implementation'];rows=[]
  for index,case in enumerate(search.cases):
   p=next(r for r in search.case_plan if r['case_id']==case['case_id'])
   row=dict(case_id=case['case_id'],seed=case['seed'],evaluation_status='error',score=None,hard_contract_ok=False)
   validate_input(case['inputs'],impl['contract']['input_schema'])
   deps=impl['public_dependencies']; bindings=search.s.offline_bindings(deps,case['context']) if deps else {}
   response=search.calls.execute('tool',impl['code'],dict(inputs=case['inputs'],**bindings),search.s.dependency_files(deps))
   if response['status']=='ok':
    try:branch=validate_output(response['output'],impl['contract']['output_schema'])
    except (ValueError,TypeError,KeyError) as exc:row.update(error_domain='candidate',error=str(exc))
    else:
     row.update(hard_contract_ok=True,output=response['output'])
     if p['evaluation_status']=='expected_rejection':row.update(evaluation_status='checked',rejection_ok=branch=='rejection')
     elif p['evaluation_status']=='unscorable':row.update(evaluation_status='unscorable',reason=p['reason'])
     else:
      judged=search.calls.execute('critic',search.critic_code,dict(inputs=search.public(case),output=response['output'],references=case['refs'],parameters=search.critic['parameters']))
      try:
       value=assessment(judged)
       if value is None:raise ValueError(str(judged.get('error','invalid critic return')))
       validate_metrics(value,search.critic['metrics'],output=response['output'])
      except (ValueError,TypeError,KeyError) as exc:row.update(error_domain='critic',error=str(exc))
      else:row.update(evaluation_status='scored',**value)
   else:row.update(error_domain='candidate',error=response.get('error'),runtime_status=response['status'])
   rows.append(row)
   if (index+1)%12==0:log('offline_progress',id=directory.parent.name,group=group,version=version[:12],done=index+1,total=len(search.cases))
  summary=dict(group=group,version=version,**candidate_summary(rows,search.case_plan,search.critic['scoring']))
  write(directory/(group+'_'+version+'.json'),dict(summary=summary,rows=rows))
  summaries.append(summary)
 return summaries

def run_one(item):
 plan,s,packet,material,contexts=item
 name=plan['id'];result_path=RUN/'results'/f'{name}.json'
 if result_path.is_file() and read_json(result_path).get('status')=='complete':return read_json(result_path)
 started=time.time();write(RUN/'status'/f'{name}.json',dict(status='running',started=now(),**plan));log('stage_started',id=name)
 try:
  role=plan['role']
  if role=='A1':
   result=Analysis(s,plan['outer'],packet,material,contexts,packet['formal_tools']).run()
   details=dict(problems=result['problems'],summary=result['summary'])
  else:
   search=ProblemSearch(s,plan['outer'],packet['problem'],packet,material,contexts,packet['formal_tools'])
   if role=='A2':
    prepared=search.prepare_evaluation();state=prepared['state']
    details=dict(epoch_id=state['epoch_id'],target=state['target'],case_plan=state['case_plan'],critic=state['critic'],source_submission=state['source_submission'])
   else:
    state,cases=frozen_cases(plan['task'],plan['outer'])
    search.target,search.contract=state['target'],state['facts']['final_contract']
    search.prepare=(Path(state['source_submission'])/'prepare_inputs.py').read_text()
    search.critic,search.critic_code,search.epoch=state['critic'],state['critic_code'],state['epoch_id']
    search.case_plan,search.cases=state['case_plan'],cases
    if (s.root/'stages'/plan['stage']/'acceptance.json').is_file():
     search.propose(accepted_submission(s.root,plan['stage']),1)
    else:
     s.stages.run(plan['stage'],'A3',packet,material,accept=lambda root:search.propose(root,1),host_tools=search.stage_capability('A3','inner_01'))
    stage_finished=time.time()
    oldroot=SOURCE/f"ours/tasks/task_{plan['task']}"
    old_bindings=read_json(oldroot/f"outer_{plan['outer']:02d}/problems/p01/inner_01/candidate_bindings.json")
    old_versions=list(old_bindings['versions'])
    pairs=[('new',v) for v in search.versions]+[('old',v) for v in old_versions]
    write(RUN/'status'/f'{name}.json',dict(status='offline_evaluation',agent_seconds=stage_finished-started,**plan))
    scores=score_fixed(search,pairs,RUN/'offline_evaluations'/name)
    details=dict(new_versions=list(search.versions),old_versions=old_versions,scores=scores,agent_seconds=stage_finished-started,offline_seconds=time.time()-stage_finished)
  record=dict(status='complete',started_epoch=started,finished=now(),wall_seconds=time.time()-started,**plan,details=details)
 except BaseException as exc:
  record=dict(status='failed',error_type=type(exc).__name__,error=str(exc),traceback=traceback.format_exc(),wall_seconds=time.time()-started,finished=now(),**plan)
 write(result_path,record);write(RUN/'status'/f'{name}.json',{k:v for k,v in record.items() if k not in ('details','traceback')});log('stage_finished',id=name,status=record['status'],wall_seconds=round(record['wall_seconds'],1),error=record.get('error'))
 return record

def main():
 write(RUN/'experiment.json',dict(created=now(),source=str(SOURCE),samples=SAMPLES,roles=['A1','A2','A3'],independent=True,parallel_stages=9,model={k:CONFIG['model'][k] for k in ('profile','provider','name','reasoning_effort','endpoints','codex_version')},stage_seconds=CONFIG['ours']['agent_stage_seconds'],runtime_revision=stage_runtime_revision(CONFIG['model']),robot_execution=False,offline_gpu=6))
 snapshot=RUN/'runtime_source'
 for file in (PROJECT/'policies/ours/tool_pool').rglob('*'):
  if file.is_file() and file.suffix in ('.py','.md','.json') and '__pycache__' not in file.parts:
   dest=snapshot/file.relative_to(PROJECT);dest.parent.mkdir(parents=True,exist_ok=True)
   if not dest.exists():shutil.copyfile(file,dest)
 plans=prepare_all();write(RUN/'prepared.json',[p[0] for p in plans]);log('all_prepared',count=len(plans))
 records=[]
 with ThreadPoolExecutor(max_workers=9) as pool:
  for future in as_completed([pool.submit(run_one,item) for item in plans]):
   records.append(future.result());write(RUN/'summary.json',dict(finished=len(records),complete=sum(r['status']=='complete' for r in records),results=[{k:v for k,v in r.items() if k not in ('details','traceback')} for r in records]))
 log('experiment_finished',complete=sum(r['status']=='complete' for r in records),total=len(records))
def feedback_followup():
 item=next(x for x in prepare_all() if x[0]['id']=='task_11_A3')
 plan,s,packet,material,_=item
 search=ProblemSearch(s,plan['outer'],packet['problem'],packet,material,None,packet['formal_tools'])
 state,cases=frozen_cases(11,4)
 search.target,search.contract=state['target'],state['facts']['final_contract']
 search.prepare=(Path(state['source_submission'])/'prepare_inputs.py').read_text()
 search.critic,search.critic_code,search.epoch=state['critic'],state['critic_code'],state['epoch_id']
 search.case_plan,search.cases=state['case_plan'],cases
 search.problem_state=state;search.preparation_version=state['preparation_version'];search.preparation_capability=state['preparation_capability']
 search.propose(accepted_submission(s.root,plan['stage']),1)
 search.score_all()
 write(RUN/'followup/task_11_A3_inner01_feedback.json',search.feedback)
 # Material before original issuance used bytes for this Host-only graph.
 if isinstance(search.material.get('details/dependency_graph.json'),Path):
  search.material['details/dependency_graph.json']=search.material['details/dependency_graph.json'].read_bytes()
 started=time.time();log('feedback_stage_started',id='task_11_A3_inner02')
 extra=dict(target=search.target,contract=search.contract,prepare_source=search.prepare,
  evaluation_description={k:search.critic[k] for k in ('metrics','parameters','scoring')},current_feedback=search.feedback,
  problem_state={k:v for k,v in state.items() if k not in ('preparation_capability','source_submission','critic_code','critic','smoke')},
  preparation_version=search.preparation_version,evaluation_version=search.epoch,inner=2,inner_cap=3)
 try:
  search.stage_call('A3','inner_02',extra,lambda root:search.propose(root,2))
  agent_seconds=time.time()-started
  search.score_all()
  summaries=[dict(version=v,inner=search.versions[v][0],**candidate_summary(rows,search.case_plan,search.critic['scoring'])) for v,rows in search.result_rows.items()]
  write(RUN/'followup/task_11_A3_inner02.json',dict(status='complete',agent_seconds=agent_seconds,wall_seconds=time.time()-started,scores=summaries,feedback=search.feedback))
  log('feedback_stage_finished',id='task_11_A3_inner02',status='complete')
 except BaseException as exc:
  write(RUN/'followup/task_11_A3_inner02.json',dict(status='failed',error=str(exc),traceback=traceback.format_exc(),wall_seconds=time.time()-started))
  log('feedback_stage_finished',id='task_11_A3_inner02',status='failed',error=str(exc))

def a2_rotation_probe():
 import math
 from policies.ours.tool_pool.preparation import load_prepared
 from policies.ours.runtime import encode as codec
 s=service(12,2,'A2')
 state=read_json(s.root/'outer_02/problems/p01/problem_state.json')
 _,cases,_=load_prepared(state['preparation_capability'],Path(state['source_submission']))
 samples=read_json(Path(state['source_submission'])/'self_test_cases.json')
 sample=samples[0]
 # A declared public quaternion pair rotates exactly +90 degrees about world up.
 case=cases[int(sample['case_ref'].split('_')[-1])-1]
 inputs=restore_public(case['inputs'])
 inputs['part_start']=dict(center_world=[0.,0.,0.],quaternion_wxyz=[1.,0.,0.,0.],gap_public_calls=4)
 inputs['part_end']=dict(center_world=[0.,0.,0.],quaternion_wxyz=[math.sqrt(.5),0.,0.,math.sqrt(.5)],gap_public_calls=1)
 validate_input(inputs,state['target']['input_schema'])
 context=search_context={k:v for k,v in case.items() if k not in ('source','refs','source_ref')}
 from policies.ours.tool_pool.ours_critic_api import public_case,applicability_case
 public=public_case(dict(context,inputs=codec(inputs)))
 classified=s.calls.execute('classify',state['critic_code'],dict(inputs=applicability_case(public),references={},parameters=state['critic']['parameters']))
 rows=[]
 for angle in (90.,0.,-90.):
  output=deepcopy(sample['output']);output.update(joint_rotation_deg=angle,joint_rotation_uncertainty_deg=1.,joint_rotation_convention='positive_ccw_about_world_up_from_above')
  output['unavailable'].pop('joint_rotation',None)
  validate_output(output,state['target']['output_schema'])
  response=s.calls.execute('critic',state['critic_code'],dict(inputs=public,output=codec(output),references={},parameters=state['critic']['parameters']))
  rows.append(dict(output_angle_deg=angle,expected_angle_deg=90.,expected_abs_error_deg=abs(angle-90.),response=response))
 write(RUN/'independent_checks/task_12_A2_rotation.json',dict(kind='controlled independent mathematical counterexample; not a physical trial',classification=classified,input=codec(inputs),rows=rows))
 print(json.dumps([dict(angle=x['output_angle_deg'],score=x['response'].get('assessment',{}).get('score'),rotation_quality=x['response'].get('assessment',{}).get('measurements',{}).get('joint_rotation_quality')) for x in rows]),flush=True)

if __name__=='__main__':
 if len(sys.argv)>1 and sys.argv[1]=='--a2-rotation-probe':
  a2_rotation_probe()
 elif len(sys.argv)>1 and sys.argv[1]=='--feedback-followup':
  feedback_followup()
 elif len(sys.argv)>1 and sys.argv[1]=='--resume-offline':
  requested=set(sys.argv[2:])
  for item in prepare_all():
   if item[0]['id'] not in requested:continue
   plan=item[0]
   if plan['role']!='A3' or not (Path(plan['root'])/'stages'/plan['stage']/'acceptance.json').is_file():
    raise RuntimeError('offline resume requires an already accepted A3 delivery')
   prior=RUN/'results'/f"{plan['id']}.json"
   if prior.is_file() and not (RUN/'harness_issues'/prior.name).exists():
    write(RUN/'harness_issues'/prior.name,read_json(prior))
   run_one(item)
 else:main()
