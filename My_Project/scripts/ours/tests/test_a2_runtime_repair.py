"""Durable repair orchestration with simulated model/receipt boundaries; no robot run."""
import json
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from policies.ours.tool_pool.agent import (Stages, CriticInvalidEvaluation, A2PreparationFailed,
    a2_job_chain, final_stage_delivery, require_active_stage, DeliveryError)
from policies.ours.tool_pool.evaluation_repair import invalid_critic, repair_inputs, verify_problem_failure
from policies.ours.tool_pool.search import current_evaluation, ProblemSearch
from policies.ours.tool_pool.storage import publish, read_json, identity

STAGE='outer_01/problems/p01/target_critic'

@contextmanager
def evaluation(initial_repair=False,provider='deepseek_harness'):
 with TemporaryDirectory(dir='/data-training/lyt/outputs',prefix='ours-runtime-repair-test-') as tmp:
  root=Path(tmp)/'execution/ours/tasks/test'; directory=root/'stages'/STAGE
  stages=Stages(root,{'provider':provider},100,threading.Event())
  calls=[]; crash=[False]; forbidden=[None]
  original=[dict(case_ref='one',output={'value':1},expected={'score_min':1,'score_max':1})]
  def backend(job,workspace,budget,purpose,conversation,repair_index,**kw):
   require_active_stage(directory)
   if crash[0]:crash[0]=False;raise RuntimeError('simulated crash before dispatch')
   turn=stages.backend.conversation_turn(conversation,job)
   calls.append(dict(job=job,index=repair_index,purpose=purpose,conversation=conversation,workspace=str(workspace),session=turn['session_id']))
   publish(Path(turn['conversation_root'])/'native_thread.json',{'session_id':'same-native-session'})
   budget.reserve(job,input_hash=job,purpose=purpose);budget.start(job)
   sub=workspace/'outputs/submission'; sub.mkdir(parents=True,exist_ok=True)
   runtime=a2_job_chain(directory)['runtime_repair']
   values={'target.json':{'goal':'independent x'},'critic.json':{'scoring':{'ready_threshold':.9}},'submit.json':{'status':'prepared'}}
   for name,value in values.items():(sub/name).write_text(json.dumps(value))
   (sub/'prepare_inputs.py').write_text('def prepare_inputs(context): return context')
   (sub/'critic.py').write_text('def evaluate(): return '+str(repair_index))
   fixtures=list(original)
   if runtime:
    # Keep all prior accepted independent expectations and append the exact regression.
    fixtures=read_json(Path(runtime['baseline'])/'self_test_cases.json')
    failure=read_json(runtime['failure']['file'])
    fixtures.append(dict(id='regression-'+str(repair_index),role='example',case_ref=failure['case_ref'],output=failure['output'],expected={'score_min':1,'score_max':1}))
   (sub/'self_test_cases.json').write_text(json.dumps(fixtures))
   if initial_repair and repair_index==0:(sub/'critic.py').unlink()
   if runtime and forbidden[0]:
    if forbidden[0]=='regression_missing_once':
     if repair_index==1:(sub/'self_test_cases.json').write_text(json.dumps(fixtures[:-1]))
    elif forbidden[0]=='fixture':
     fixtures[0]['expected']={'score_min':0};(sub/'self_test_cases.json').write_text(json.dumps(fixtures))
    elif forbidden[0] in ('atol','rtol','default_tolerances'):
     if forbidden[0]=='default_tolerances':fixtures[0].update(atol=1e-6,rtol=1e-6)
     else:fixtures[0][forbidden[0]]=1.0
     (sub/'self_test_cases.json').write_text(json.dumps(fixtures))
    else:(sub/forbidden[0]).write_text('{"changed":true}')
   response=stages.backend.root/'calls'/identity(job)/'response.json'
   publish(response,{'payload':{'session_id':'same-native-session','terminal_reason':'completed'}})
   budget.finish(job,stopped_at=budget.clock(),process_tree_stopped=True)
   return dict(process_stop_cause='completed',process_tree_stopped=True,model_response={'payload':{'terminal_reason':'completed','session_id':'same-native-session'}},model_response_ref=str(response))
  stages.backend.run=backend
  def accept(seal):
   delivery=read_json(seal.parent/'delivery.json'); epoch=identity(delivery['files'])
   state=dict(epoch_id=epoch,source_job=delivery['job'],source_submission=str(seal.resolve()))
   file=root/'outer_01/problems/p01/evaluations'/epoch/'problem_state.json';publish(file,state)
   return dict(state=state,state_file=str(file))
  cfg={'role':'A2','stage':STAGE,'root':str(root/'outer_01/problems/p01/target_critic'),'workspace':str(directory/'workspace')}
  with patch('policies.ours.tool_pool.agent.stage_runtime_revision',return_value='test-revision'),patch('policies.ours.tool_pool.trusted_checks.require_receipts'),patch.object(stages,'continue_stage'):
   result=stages.run(STAGE,'A2',{},host_tools=cfg,accept=accept)
   yield stages,root,directory,cfg,accept,result,calls,crash,forbidden

def failure(root,epoch,number=1):
 detail=dict(epoch_id=epoch,version='candidate',case_id='formal-one',case_ref='one',output={'value':2},response={'status':'error','error':'missing declared metric: fidelity'})
 file=root/'outer_01/problems/p01/invalid_evaluations'/f'{number}.json';publish(file,detail)
 return CriticInvalidEvaluation(dict(detail,failure_file=str(file)))

def legacy_authorization(stages, stage, failure):
    """Build a v1 receipt to exercise historical resume, never used in production."""
    import hashlib
    from policies.ours.tool_pool.storage import encode
    from policies.ours.tool_pool.agent import repair_job
    from policies.ours.tool_pool.views import link_object
    from robolab.benchmark.budget_handle import BudgetHandle
    directory = stages.root / 'stages' / stage
    capability = directory / 'capability.json'
    issued = read_json(capability)
    issued['a2_evaluation_repair_version'] = 1
    capability.chmod(0o644)
    capability.write_text(json.dumps(issued))
    chain = a2_job_chain(directory)
    previous = chain['accepted'][-1]
    path = previous['attempt']/'evaluation_repair.json'
    if path.exists():
        return
    accepted = previous['acceptance']
    source = Path(failure.detail['failure_file'])
    frozen = read_json(source)
    workspace = directory/'workspace'
    name = 'repairs/'+identity(frozen)+'.json'
    # Only the legal output and its exact formal case reference are disclosed.
    public = {k:frozen[k] for k in ('epoch_id','version','case_id','case_ref','output','response')}
    data = encode(public)
    link_object(directory/'repair_objects', workspace/'inputs'/name, data)
    budget = BudgetHandle(directory/'budget.json', budget_id=read_json(directory/'budget.json')['budget_id'], seconds=stages.seconds)
    remaining = budget.snapshot()['remaining_seconds']
    index = chain['repair_index']
    reason = 'a2_repair_exhausted' if index >= 2 else 'stage_time_exhausted' if remaining <= 0 else None
    prompt = 'Historical technical repair'
    repair = None if reason else dict(index=index+1,prompt=prompt,
        next_job=repair_job(read_json(directory/'budget.json')['budget_id'],chain['job'],index+1,prompt))
    authorization = dict(job=chain['job'],repair_index=index,old_epoch=accepted['epoch_id'],
        predecessor_state=accepted['state_file'],baseline=str(previous['attempt']/'sealed_submission'),
        failure=dict(file=str(source),sha256=hashlib.sha256(source.read_bytes()).hexdigest()),
        workspace=str(workspace),attachment=dict(name=name,sha256=hashlib.sha256(data).hexdigest()),
        repair=repair,final_reason=reason)
    publish(path,authorization)
    if reason:
        raise A2PreparationFailed(reason, path)


class RuntimeRepair(unittest.TestCase):
 def test_frozen_critic_failure_never_reopens_a2_and_resumes_as_failed(self):
  from types import SimpleNamespace
  from unittest.mock import Mock
  with evaluation(initial_repair=True) as (stages,root,d,cfg,accept,result,calls,crash,forbidden):
   search=ProblemSearch.__new__(ProblemSearch)
   search.stage=STAGE.rsplit('/',1)[0];search.root=root/search.stage
   search.s=SimpleNamespace(stages=stages,root=root)
   search.cap=3;search.epoch=result['state']['epoch_id'];search.versions={};search.summaries=[]
   search.target={};search.contract={};search.prepare='';search.problem_state={};search.preparation_version='v'
   search.critic={'metrics':[],'scoring':{},'parameters':{}};search.feedback=None
   search.stage_call=Mock()
   detail=dict(epoch_id=search.epoch,version='v',case_id='c',case_ref='case_01',
               error_domain='critic',response={'status':'error'},output={'value':2})
   path=search.root/'invalid_evaluations'/(identity(detail)+'.json')
   publish(path,detail)
   search.score_all=Mock(side_effect=CriticInvalidEvaluation(dict(detail,failure_file=str(path))))
   seal=root/'test_seal'
   publish(root/'delivery.json',{'job':'a3','files':{}})
   with patch('policies.ours.tool_pool.search.accepted_submission',return_value=seal),patch.object(stages,'run') as run:
    with self.assertRaises(A2PreparationFailed) as failure:search.run()
    with self.assertRaises(A2PreparationFailed) as resumed:search.prepare_evaluation()
    run.assert_not_called()
   self.assertEqual(failure.exception.record,resumed.exception.record)
   self.assertEqual(verify_problem_failure(d,resumed.exception)['final_reason'],'critic_invalid_evaluation')
   self.assertEqual(search.stage_call.call_count,1)
   self.assertEqual(search.stage_call.call_args.args[0],'A3')
   self.assertFalse((d/'workspace/inputs/repairs').exists())
   self.assertIsNone(a2_job_chain(d)['runtime_repair'])
   self.assertEqual(len(calls),2)  # initial A2 and its pre-acceptance correction
   path.chmod(0o644);path.write_text(json.dumps(dict(detail,output={})))
   with self.assertRaisesRegex(RuntimeError,'evidence changed'):verify_problem_failure(d,resumed.exception)

 def test_shared_two_repairs_and_preserved_accepted_history(self):
  for provider in ['deepseek_harness','codex_cli']:
   with evaluation(initial_repair=True,provider=provider) as (stages,root,d,cfg,accept,result,calls,crash,forbidden):
    first=final_stage_delivery(d,accepted_only=True);accepted_path=first['attempt']/'acceptance.json'
    original=accepted_path.read_bytes();first_epoch=result['state']['epoch_id']
    legacy_authorization(stages,STAGE,failure(root,first_epoch))
    self.assertIsNone(final_stage_delivery(d));require_active_stage(d)
    repaired=stages.run(STAGE,'A2',{},host_tools=cfg,accept=accept)
    chain=a2_job_chain(d);self.assertEqual(chain['repair_index'],2);self.assertEqual(len(chain['accepted']),2)
    self.assertEqual(accepted_path.read_bytes(),original)
    self.assertNotEqual(repaired['state']['epoch_id'],first_epoch)
    self.assertEqual(current_evaluation(root,'outer_01/problems/p01'),repaired['state'])
    self.assertEqual([c['index'] for c in calls],[0,1,2]);self.assertEqual(len({c['workspace'] for c in calls}),1)
    self.assertEqual(calls[-1]['session'],'same-native-session')
    self.assertEqual(final_stage_delivery(d,accepted_only=True)['job'],chain['job'])
    resumed=stages.run(STAGE,'A2',{},host_tools=cfg,accept=accept)
    self.assertEqual(resumed['state']['epoch_id'],repaired['state']['epoch_id']);self.assertEqual(len(calls),3)
    with self.assertRaises(DeliveryError):require_active_stage(d)
    with self.assertRaises(A2PreparationFailed) as error:legacy_authorization(stages,STAGE,failure(root,repaired['state']['epoch_id'],2))
    self.assertEqual(error.exception.final_reason,'a2_repair_exhausted');verify_problem_failure(d,error.exception)
    self.assertEqual(len(calls),3)

 def test_authorized_undispatched_repair_resumes_original_job(self):
  with evaluation() as (stages,root,d,cfg,accept,result,calls,crash,forbidden):
   error=failure(root,result['state']['epoch_id']);legacy_authorization(stages,STAGE,error)
   expected=a2_job_chain(d)['job'];crash[0]=True
   with self.assertRaisesRegex(RuntimeError,'before dispatch'):stages.run(STAGE,'A2',{},host_tools=cfg,accept=accept)
   legacy_authorization(stages,STAGE,error) # observation/restart does not reserve another repair
   stages.run(STAGE,'A2',{},host_tools=cfg,accept=accept)
   self.assertEqual(calls[-1]['job'],expected);self.assertEqual(len(calls),2)
   self.assertEqual(a2_job_chain(d)['repair_index'],1)

 def test_scope_changes_end_problem_without_rewriting_old_acceptance(self):
  for name in ['critic.json','target.json','prepare_inputs.py','fixture','atol','rtol']:
   with self.subTest(name=name),evaluation() as (stages,root,d,cfg,accept,result,calls,crash,forbidden):
    old=(d/'acceptance.json').read_bytes();legacy_authorization(stages,STAGE,failure(root,result['state']['epoch_id']));forbidden[0]=name
    with self.assertRaises(A2PreparationFailed) as error:stages.run(STAGE,'A2',{},host_tools=cfg,accept=accept)
    self.assertEqual(error.exception.final_reason,'evaluation_design_changed');verify_problem_failure(d,error.exception)
    self.assertEqual((d/'acceptance.json').read_bytes(),old)

 def test_explicit_default_tolerances_preserve_retained_expectations(self):
  with evaluation() as (stages,root,d,cfg,accept,result,calls,crash,forbidden):
   legacy_authorization(stages,STAGE,failure(root,result['state']['epoch_id']))
   forbidden[0]='default_tolerances'
   repaired=stages.run(STAGE,'A2',{},host_tools=cfg,accept=accept)
   self.assertEqual(len(calls),2)
   self.assertEqual(current_evaluation(root,'outer_01/problems/p01')['epoch_id'],repaired['state']['epoch_id'])

 def test_attachment_identity_and_budget_exhaustion_are_not_reset(self):
  with evaluation() as (stages,root,d,cfg,accept,result,calls,crash,forbidden):
   legacy_authorization(stages,STAGE,failure(root,result['state']['epoch_id']))
   names=repair_inputs(cfg);self.assertEqual(len(names),1)
   path=d/'workspace/inputs'/next(iter(names));path.chmod(0o644);path.write_text('{}')
   with self.assertRaisesRegex(RuntimeError,'attachment changed'):a2_job_chain(d)
  with evaluation() as (stages,root,d,cfg,accept,result,calls,crash,forbidden):
   budget=read_json(d/'budget.json');budget['used_seconds']=budget['limit_seconds']
   (d/'budget.json').write_text(json.dumps(budget))
   with self.assertRaises(A2PreparationFailed) as error:legacy_authorization(stages,STAGE,failure(root,result['state']['epoch_id']))
   self.assertEqual(error.exception.final_reason,'stage_time_exhausted');verify_problem_failure(d,error.exception)
   self.assertEqual(len(calls),1)

 def test_invalid_critic_stops_real_scoring_and_historical_epoch_can_be_read(self):
  import sys
  from types import SimpleNamespace
  from policies.ours.tool_pool.sandbox import IsolatedCalls
  from score_ready_helpers import TARGET,CODE,config
  with TemporaryDirectory(dir='/data-training/lyt/outputs',prefix='ours-epoch-cache-test-') as tmp:
   root=Path(tmp);s=ProblemSearch.__new__(ProblemSearch);s.root=root/'search';s.stage='outer_01/problems/p01'
   s.summaries=[];s.champion=None;s.feedback=None
   implementations={name:dict(code='def run(inputs):\n    return {"value":'+value+'}\n',contract=TARGET,public_dependencies=[]) for name,value in [('bad','0'),('good','inputs["x"]')]}
   s.s=SimpleNamespace(shared=root/'library',seed=0,outer=1,stages=object(),pool=SimpleNamespace(artifact=lambda v:dict(implementation=implementations[v])),dependency_files=lambda deps:{})
   s.calls=IsolatedCalls(root/'offline',python=sys.executable,execution_seconds=30)
   original_execute=s.calls.execute;calls=[]
   def execute(mode,code,request,*args):
    calls.append((mode,code,request));return original_execute(mode,code,request,*args)
   s.calls.execute=execute
   s.versions={'bad':(1,0),'good':(1,1)};s.result_rows={};s.result_records={};s.case_records={};s.outputs={};s.epoch='old'
   s.target={'Q':'perception'};s.critic=config();s.critic['metrics']=[dict(name='fidelity',semantic='Independent x fidelity',unit='1',reference='public x',applicability='all legal outputs',role='ranking',missing='error',scopes=['quality'])]
   s.critic_code=CODE.replace("return score_result(fidelity, {'fidelity':fidelity})","return score_result(fidelity, {} if output['value']==1 else {'fidelity':fidelity})")
   s.cases=[dict(case_id='case',seed=1,inputs={'x':1},context={},refs={})];s.case_plan=[dict(case_id='case',seed=1,evaluation_status='quality')]
   s.preparation_capability={'workspace':str(root)};s.problem_state={'source_submission':str(root)}
   publish(root/'inputs/bundle.json',{'preview':[dict(case_id='case',case_ref='one')]})
   with patch('policies.ours.tool_pool.preparation.verify_prepared_request',return_value=({}, {'bundle':'bundle.json'})):
    with self.assertRaises(CriticInvalidEvaluation):s.score_all()
   self.assertEqual(s.epoch,'old')
   # Simulate loading a previously archived corrected evaluation.
   s.epoch='new';s.critic_code=CODE;s.result_rows={};s.result_records={}
   s.score_all()
   self.assertEqual(len([r for r in calls if r[0]=='tool']),2)
   self.assertEqual(len([r for r in calls if r[0]=='critic' and r[1]==CODE]),2)
   self.assertEqual(set(s.result_rows),{'good','bad'});self.assertTrue(all(r['epoch_id']=='new' for rows in s.result_rows.values() for r in rows))
   self.assertEqual(s.ranked(),['good','bad'])
   # Simulate resuming after new acceptance; immutable raw outputs survive in the existing call cache.
   before={str(f):f.read_bytes() for f in (root/'offline/calls').glob('*/input/request.json')}
   s.result_rows={};s.result_records={};s.outputs={};s.feedback=None;s.champion=None
   s.score_all()
   after={str(f):f.read_bytes() for f in (root/'offline/calls').glob('*/input/request.json')}
   self.assertEqual(before,after);self.assertEqual(s.ranked(),['good','bad'])

 def test_business_failure_isolated_but_integrity_and_cancel_propagate(self):
  from types import SimpleNamespace
  from policies.ours.tool_pool import controller
  with evaluation() as (stages,root,d,cfg,accept,result,calls,crash,forbidden):
   legacy_authorization(stages,STAGE,failure(root,result['state']['epoch_id']));forbidden[0]='critic.json'
   try:stages.run(STAGE,'A2',{},host_tools=cfg,accept=accept)
   except A2PreparationFailed as exc:business=exc
   problems=[{'id':f'p0{i}'} for i in range(1,4)]
   service=SimpleNamespace(root=root,contexts=lambda waves:None,analysis_packet=lambda *args:({},{}),matrix_scores=lambda waves:{},problem_packet=lambda *args:({}, {},None))
   class Search:
    def __init__(self,svc,outer,problem,*args):self.problem=problem
    def prepare_evaluation(self):
     if self.problem['id']=='p01':raise business
     return {'state':{}}
    def load_state(self,state):pass
    def run(self):return {self.problem['id']:{'version':self.problem['id']}}
   analysis=dict(problems=problems,summary={'manifest_identity':'analysis'},anchors={p['id']:[] for p in problems},source_packet={})
   with patch.object(controller,'Analysis') as a,patch.object(controller,'ProblemSearch',Search),patch.object(controller,'preparation_summary',return_value={'problems':[]}):
    a.return_value.run.return_value=analysis
    tools=controller._search_problems(service,1,[],None,{})
   self.assertEqual(set(tools),{'p02','p03'});self.assertTrue((root/'outer_01/problems/p01/problem_failure.json').exists())
   # The failure summary never needs a problem_state for the failed problem.
   with patch.object(controller,'preparation_summary',return_value={'problems':[{'problem':{'id':'p01','use_plan':'consumer'},'status':'failed','failure':{'final_reason':'evaluation_design_changed'}}]}):
    self.assertEqual(controller.delivery_summaries(service,1,{})[0]['handoff'],[])
  for error in [RuntimeError('epoch changed'),InterruptedError('cancelled'),DeliveryError('frozen hash changed')]:
   with self.subTest(error=error),TemporaryDirectory() as tmp:
    service=SimpleNamespace(root=Path(tmp),contexts=lambda waves:None,analysis_packet=lambda *args:({},{}),matrix_scores=lambda waves:{},problem_packet=lambda *args:({}, {},None))
    analysis=dict(problems=[{'id':'p01'}],summary={'manifest_identity':'analysis'},anchors={'p01':[]},source_packet={})
    with patch.object(controller,'Analysis') as a,patch.object(controller,'ProblemSearch') as search:
     a.return_value.run.return_value=analysis;search.return_value.prepare_evaluation.side_effect=error
     with self.assertRaises(type(error)):controller._search_problems(service,1,[],None,{})

 def test_reclassification_and_full_contract_changes_rejected_before_publication(self):
  from types import SimpleNamespace
  for field in ['case_plan','local_goals','primary_goal_ids']:
   with self.subTest(field=field),TemporaryDirectory() as tmp:
    root=Path(tmp);previous=dict(epoch_id='old',case_plan=[dict(case_id='c',seed=1,evaluation_status='quality',reason='public')],facts={'final_contract':dict(input_schema={},output_schema={},local_goals=['g'],primary_goal_ids=['g'])})
    publish(root/'previous.json',previous)
    search=ProblemSearch.__new__(ProblemSearch);search.root=root/'problem';search.s=SimpleNamespace(root=root);search.stage='outer_01/problems/p01'
    def critic(seal):
     search.case_plan=previous['case_plan'];search.contract=dict(previous['facts']['final_contract'])
     if field=='case_plan':search.case_plan=[dict(previous['case_plan'][0],evaluation_status='expected_rejection')]
     else:search.contract[field]=['changed']
    search.accept_critic=critic
    with patch('policies.ours.tool_pool.preparation.load_prepared',return_value=({'target':{},'prepare':'same','contract':{}},[{'case_id':'c'}],'prepared')),patch('policies.ours.tool_pool.evaluation_repair.active_repair',return_value={'predecessor_state':str(root/'previous.json'),'old_epoch':'old'}),patch('policies.ours.tool_pool.search.current_evaluation',return_value=previous),patch('policies.ours.tool_pool.search.a2_job_chain',return_value={'attempt':root/'attempt','job':'repair'}):
     with self.assertRaises(A2PreparationFailed):search.accept_prepared(root/'seal',{})
    self.assertFalse((root/'problem/evaluations').exists())

 def test_outer_failure_preserves_best_and_resume_and_zero_problem_route(self):
  from types import SimpleNamespace
  from policies.ours.tool_pool import controller
  def service(root):
   initial={'program_id':'fix'}
   return SimpleNamespace(root=root,builder=SimpleNamespace(initial=lambda:initial),method={'max_outer_rounds':5},seeds=[1],pool=SimpleNamespace(load=lambda pool:{}),offered_tools=lambda:{},evaluate_frozen=lambda *args:{'status':'complete'})
  def summary(root,outer):
   return read_json(root/f'outer_{outer:02d}/problem_preparation_summary.json')
  with TemporaryDirectory() as tmp:
   root=Path(tmp);s=service(root);publish(root/'wave_00.json',{'rows':[{'execution_id':'baseline','task_outcome':'failure'}]})
   def search(s,outer,*args):
    publish(root/f'outer_{outer:02d}/problem_preparation_summary.json',{'problem_count':1,'problems':[{'status':'failed'}]});return {}
   with patch('policies.ours.tool_pool.interpretation.check_waves'),patch.object(controller,'development_scores'),patch.object(controller,'_search_problems',side_effect=search) as run,patch.object(controller,'preparation_summary',side_effect=lambda r,o:summary(r,o)),patch.object(controller,'read_analysis_summary',return_value={'manifest_identity':'a1'}),patch.object(controller,'execute_wave',side_effect=AssertionError('must not rerun baseline')):
    result,pool=controller.run_task(s,'pool');self.assertEqual(run.call_count,5);self.assertEqual(pool,'pool')
    self.assertEqual(len(list(root.glob('outer_*/problem_optimization_failed.json'))),5)
    self.assertFalse(list(root.glob('outer_*/wave.json')));self.assertFalse(list(root.glob('outer_*/maintenance_receipt.json')))
    run.reset_mock();controller.run_task(s,'pool');run.assert_not_called()
    self.assertIsNone(read_json(root/'freeze.json')['final'])
    record=root/'outer_01/problem_optimization_failed.json';value=read_json(record);value['after']='tampered';record.chmod(0o644);record.write_text(json.dumps(value))
    with self.assertRaisesRegex(RuntimeError,'conflicts'):controller.run_task(s,'pool')
  # A1 zero new problems must reach the original A4 route, not the failed-optimization exit.
  with TemporaryDirectory() as tmp:
   root=Path(tmp);s=service(root);publish(root/'wave_00.json',{'rows':[{'execution_id':'baseline','task_outcome':'failure'}]})
   def packet(*args):raise RuntimeError('A4 route reached')
   s.lightweight_packet=packet
   with patch('policies.ours.tool_pool.interpretation.check_waves'),patch.object(controller,'development_scores'),patch.object(controller,'_search_problems',return_value={}),patch.object(controller,'preparation_summary',return_value={'problem_count':0,'problems':[]}):
    with self.assertRaisesRegex(RuntimeError,'A4 route reached'):controller.run_task(s,'pool')
   self.assertFalse((root/'outer_01/problem_optimization_failed.json').exists())

 def test_failed_outer_then_successful_outer_restores_without_reexecution(self):
  from types import SimpleNamespace
  from policies.ours.tool_pool import controller
  from policies.ours.tool_pool.records import select_evolution
  with TemporaryDirectory() as tmp:
   root=Path(tmp);baseline=dict(program_id='fix',execution_id='fix-1',seed=1,progress=0,task_outcome='failure')
   publish(root/'wave_00.json',{'rows':[baseline]})
   manifest={'programs':{'evolved':{}},'program_order':[dict(index=1,name='program_01',program_id='evolved')]}
   publish(root/'outer_02/deployment_manifest.json',manifest)
   rows=[baseline,dict(program_id='evolved',execution_id='new-1',seed=1,progress=1,task_outcome='success')]
   selection=select_evolution(rows,manifest['program_order'],None,[1]);selection['deployment_manifest']=identity(manifest)
   publish(root/'outer_02/wave.json',dict(rows=rows,wave_id='w2',**selection))
   publish(root/'outer_02/outer_receipt.json',dict(before='pool0',after='pool1',winner_all_success=True,**selection))
   captured=[]
   s=SimpleNamespace(root=root,builder=SimpleNamespace(initial=lambda:{'program_id':'fix'}),method={'max_outer_rounds':5},seeds=[1],pool=SimpleNamespace(load=lambda pool:{}),offered_tools=lambda:{},program=lambda pid:{'program_id':pid},evaluate_frozen=lambda initial,evolution,freeze:captured.append((evolution,freeze)) or {'status':'complete'})
   def failed(s,outer,*args):
    self.assertEqual(outer,1);publish(root/'outer_01/problem_preparation_summary.json',{'problem_count':1,'problems':[{'status':'failed'}]});return {}
   with patch('policies.ours.tool_pool.interpretation.check_waves'),patch.object(controller,'_search_problems',side_effect=failed) as search,patch.object(controller,'preparation_summary',side_effect=lambda r,o:read_json(root/f'outer_{o:02d}/problem_preparation_summary.json')),patch.object(controller,'read_analysis_summary',return_value={'manifest_identity':'a1'}),patch.object(controller,'execute_wave',side_effect=AssertionError('must reuse completed execution')):
    self.assertEqual(controller.run_task(s,'pool0')[1],'pool1');self.assertEqual(captured[-1][0]['program_id'],'evolved')
    search.reset_mock();controller.run_task(s,'pool0');search.assert_not_called()
    self.assertEqual(captured[-1][1]['reason'],'DEVELOPMENT_ALL_SUCCESS')
    self.assertEqual(read_json(root/'outer_01/problem_optimization_failed.json')['evolution'],None)

 def test_previous_preparation_failure_reaches_actual_A1_brief(self):
  from random import Random
  from policies.ours.tool_pool.services import TaskServices
  from policies.ours.tool_pool.views import task_packet,render_brief
  with TemporaryDirectory() as tmp:
   root=Path(tmp);publish(root/'outer_01/analysis_summary.json',{})
   service=TaskServices.__new__(TaskServices);service.root=root;service.outer=2;service.seed=0;service.task={'task_id':'test'};service.shared=root/'library';service.lightweight_packet=lambda *args:({}, {})
   previous={'problem_count':1,'problems':[{'problem':{'id':'p01'},'status':'failed','failure':{'final_reason':'a2_repair_exhausted'}}],'prepared':0}
   with patch('policies.ours.tool_pool.rebuffer.select',return_value=(None,Random(0))),patch('policies.ours.tool_pool.services.history',return_value={'traces':[],'results':[]}),patch('policies.ours.tool_pool.search.read_analysis_summary',return_value={}),patch('policies.ours.tool_pool.search.preparation_summary',return_value=previous):
    packet,materials=service.analysis_packet([],None)
   self.assertEqual(packet['previous_preparation'],previous)
   brief=render_brief(task_packet('outer_02/analysis','A1',packet,{},materials))
   self.assertIn('a2_repair_exhausted',brief)

 def test_cancel_does_not_authorize_and_state_tampering_stops(self):
  with evaluation() as (stages,root,d,cfg,accept,result,calls,crash,forbidden):
   stages.backend.cancelled.set()
   with self.assertRaises(InterruptedError):invalid_critic(stages,STAGE,failure(root,result['state']['epoch_id']))
   self.assertFalse((d/'evaluation_repair.json').exists());self.assertEqual(a2_job_chain(d)['repair_index'],0)
   path=Path(result['state_file']);state=read_json(path);state['extra']='tampered';path.chmod(0o644);path.write_text(json.dumps(state))
   with self.assertRaisesRegex(RuntimeError,'state changed'):current_evaluation(root,'outer_01/problems/p01')

 def test_legacy_accepted_reader_does_not_authorize_new_runtime_repairs(self):
  with evaluation(initial_repair=True) as (stages,root,d,cfg,accept,result,calls,crash,forbidden):
   accepted=final_stage_delivery(d,accepted_only=True)
   publish(d/'acceptance.json',read_json(accepted['attempt']/'acceptance.json'))
   (accepted['attempt']/'acceptance.json').unlink()
   capability=read_json(d/'capability.json');capability.pop('a2_evaluation_repair_version');(d/'capability.json').chmod(0o644);(d/'capability.json').write_text(json.dumps(capability))
   self.assertEqual(final_stage_delivery(d,accepted_only=True)['job'],accepted['job'])
   self.assertIsNone(a2_job_chain(d)['runtime_repair'])

 def test_new_stage_rejects_old_runtime_authorization(self):
  with evaluation() as (stages,root,d,cfg,accept,result,calls,crash,forbidden):
   self.assertEqual(read_json(d/'capability.json')['a2_evaluation_repair_version'],2)
   publish(d/'evaluation_repair.json',{'repair':{'prompt':'old receipt'}})
   with self.assertRaisesRegex(RuntimeError,'cannot be reopened'):a2_job_chain(d)

 def test_search_resume_reuses_proposals_and_current_epoch_receipts(self):
  from types import SimpleNamespace
  from unittest.mock import Mock
  from score_ready_helpers import SCORING
  with TemporaryDirectory() as tmp:
   root=Path(tmp);seal=root/'sealed';seal.mkdir();delivery={'job':'sealed-proposal','files':{}}
   publish(root/'delivery.json',delivery)
   implementations={name:{'contract':{},'prepare':'same'} for name in ['t1','t2','t3']}
   def search():
    s=ProblemSearch.__new__(ProblemSearch);s.root=root;s.stage='outer_01/problems/p01';s.s=SimpleNamespace(root=root,pool=SimpleNamespace(artifact=lambda v:{'implementation':implementations[v]}))
    s.cap=3;s.epoch='epoch';s.origin_epoch='epoch';s.target={};s.contract={};s.prepare='same';s.problem_state={};s.preparation_version='p';s.critic={'scoring':SCORING,'metrics':[],'parameters':{}}
    s.versions={};s.summaries=[];s.feedback=None;s.champion=None;s.case_plan=[dict(case_id='c',seed=1,evaluation_status='quality')];s.final=lambda:{}
    def propose(*args):
     s.versions.update({v:(1,i) for i,v in enumerate(implementations)})
     s.summaries.extend(dict(inner=1,version=v,order=i) for i,v in enumerate(implementations))
    def score():
     s.result_rows={v:[dict(case_id='c',seed=1,evaluation_status='scored',hard_contract_ok=True,score=0 if v=='t1' else 1)] for v in s.versions}
     s.feedback={'candidate_summaries':[], 'diagnostic_history_count':len(s.summaries)}
    s.stage_call=Mock(side_effect=propose);s.score_all=score
    return s
   with patch('policies.ours.tool_pool.search.accepted_submission',return_value=seal),patch('policies.ours.tool_pool.search.final_stage_delivery',return_value={'delivery':delivery,'status':'accepted'}):
    first=search();first.run();self.assertEqual(first.stage_call.call_count,1)
    files={str(f):f.read_bytes() for f in root.rglob('*.json')}
    resumed=search();resumed.run();resumed.stage_call.assert_not_called()
    self.assertEqual(len(resumed.summaries),3);self.assertEqual(files,{str(f):f.read_bytes() for f in root.rglob('*.json')})
    implementations['t1']['prepare']='changed'
    with self.assertRaisesRegex(DeliveryError,'contract/preparer'):search().run()

 def test_missing_runtime_regression_uses_remaining_shared_repair(self):
  with evaluation() as (stages,root,d,cfg,accept,result,calls,crash,forbidden):
   original=(d/'acceptance.json').read_bytes();legacy_authorization(stages,STAGE,failure(root,result['state']['epoch_id']))
   forbidden[0]='regression_missing_once'
   stages.run(STAGE,'A2',{},host_tools=cfg,accept=accept)
   self.assertEqual([c['index'] for c in calls],[0,1,2])
   self.assertEqual(a2_job_chain(d)['repair_index'],2)
   self.assertEqual((d/'acceptance.json').read_bytes(),original)
   self.assertEqual(len(a2_job_chain(d)['accepted']),2)
