"""Small independent delivery probes; CPU only, no additional model or robot call."""
import importlib.util
from pathlib import Path
from copy import deepcopy
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
ROOT=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('replay',ROOT/'stage_replay.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
from policies.ours.tool_pool.preparation import load_prepared
from policies.ours.tool_pool.authoring import effect_sample
from policies.ours.tool_pool.validation import validate_input,validate_output

def task15_effect():
 s=m.service(15,3,'A2');state=m.read_json(s.root/'outer_03/problems/p01/problem_state.json');source=Path(state['source_submission']);_,cases,_=load_prepared(state['preparation_capability'],source)
 sample=m.read_json(source/'self_test_cases.json')[0]
 bundle=m.read_json(s.root/'stages/outer_03/problems/p01/target_critic/workspace/inputs/prepared/p01/bundle.json')
 real_id=next(p['case_id'] for p in bundle['preview'] if p['case_ref']==sample['case_ref'])
 case=next(c for c in cases if c['case_id']==real_id);output=deepcopy(sample['output'])
 # Controlled advice predicts the executed step will succeed. Other fields stay legal.
 for step in output['steps']:step.update(verdict='executable',reason='none',predicted_residual_m=.004)
 validate_input(case['inputs'],state['target']['input_schema']);validate_output(output,state['target']['output_schema'])
 checker=dict(checker_id='step_outcome',goal_kind='execution_effect',checkpoint='after_navigate_relative',subject_role='output')
 jobs=[(shape,outcome,.004) for shape in ('production_output','agent_selftest_observation') for outcome in ('clean','payload_lost')]
 jobs.append(('agent_selftest_observation','clean',10.))
 def check(job):
  shape,result,predicted=job;current=deepcopy(output)
  for step in current['steps']:step['predicted_residual_m']=predicted
  validate_output(current,state['target']['output_schema'])
  obs=dict(reached=result=='clean',failure_code=None if result=='clean' else 'PAYLOAD_CONTACT_LOST',final_position_error_m=.004)
  op=dict(name='navigate_relative',inputs=dict(args=[],kwargs={}),output=obs,status='returned',invocation_id='controlled_nav',capture_id='controlled_capture',started_seq=2,finished_seq=3)
  if shape=='agent_selftest_observation':op=dict(operation='navigate_relative',observation=obs)
  event=effect_sample(checker,SimpleNamespace(**case),current,dict(reached=True,operations=[op]))
  response=s.calls.execute('effect',state['critic_code'],dict(inputs=event,references={'cup_velocity':dict(available=True,value=[0.,0.,0.],semantic='body_com_linear_velocity',frame='world',unit='m/s')},parameters=state['critic']['parameters']))
  return dict(shape=shape,observed=result,predicted_residual_m=predicted,expected='pass' if result=='clean' and predicted==.004 else 'fail',response=response)
 with ThreadPoolExecutor(max_workers=5) as pool:rows=list(pool.map(check,jobs))
 m.write(ROOT/'independent_checks/task_15_A2_execution_effect.json',dict(kind='controlled checkpoint-shape and contradiction probes; no physical trial',sample_case=sample['case_ref'],actual_case_id=case['case_id'],production_shape_source=str(m.PROJECT/'policies/ours/tool_pool/effects.py')+':46',rows=rows))
 for x in rows:print(x['shape'],x['observed'],x['predicted_residual_m'],x['response'].get('assessment',{}))
def task11_provenance():
 s=m.service(11,4,'A2');state=m.read_json(s.root/'outer_04/problems/p01/problem_state.json');source=Path(state['source_submission']);sample=m.read_json(source/'self_test_cases.json')[0]
 from policies.ours.tool_pool.ours_critic_api import public_case,applicability_case
 case=sample['case'];original=deepcopy(sample['output'])
 validate_input(case['inputs'],state['target']['input_schema']);validate_output(original,state['target']['output_schema'])
 ref=dict(available=False,value=None,semantic='historical_ik_state',frame='robot',unit='snapshot',reason='controlled independent evidence unavailable')
 refs={'ik_reference':ref};rows=[]
 for named in (True,False):
  out=deepcopy(original)
  def change(node):
   if isinstance(node,dict):
    for key,value in list(node.items()):
     if key in ('source','residual_source') and isinstance(value,str):node[key]='analytic_prediction'
     elif key=='measured':node[key]=False
     else:change(value)
   elif isinstance(node,list):
    for value in node:change(value)
  if not named:change(out)
  try:validate_output(out,state['target']['output_schema'])
  except ValueError:
   rows.append(dict(source_claim='analytic_prediction',independent_evidence_available=False,contract='rejected; the accepted branch requires a solver-source label'));continue
  response=s.calls.execute('critic',state['critic_code'],dict(inputs=public_case(case),output=out,references=refs,parameters=state['critic']['parameters']))
  rows.append(dict(source_claim='solve_ik_measurement' if named else 'analytic_prediction',independent_evidence_available=False,response=response))
 classified=s.calls.execute('classify',state['critic_code'],dict(inputs=applicability_case(case),references={},parameters=state['critic']['parameters']))
 m.write(ROOT/'independent_checks/task_11_A2_provenance.json',dict(kind='controlled missing-reference probe; does not assert physical solution truth',classification=classified,rows=rows))
 for row in rows:print('task11',row['source_claim'],row.get('response',{}).get('assessment',{}),row.get('contract',''))
if __name__=='__main__':
 with ThreadPoolExecutor(max_workers=2) as pool:list(pool.map(lambda f:f(),[task15_effect,task11_provenance]))

