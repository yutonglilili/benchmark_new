"""Focused stage/critic regressions, using production workers and no simulator."""
import unittest, json, importlib, io
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch
from contextlib import redirect_stdout
from pathlib import Path
from score_ready_helpers import runtime, critic_workspace, samples, TARGET, CODE, config, SCORING
from policies.ours.tool_pool.validation import self_test_samples, check_expectation, metric_contract, validate_metrics
from policies.ours.tool_pool.views import a2_guide_files, task_packet, render_brief
from policies.ours.tool_pool.agent import published_runtime_files

class A2Authoring(unittest.TestCase):
 def test_a1_injected_examples_match_the_actual_manifest_parser(self):
  from policies.ours.tool_pool.search import analysis_manifest
  from policies.ours.tool_pool.delivery import problem_manifest_reference
  packet=task_packet('outer_01/analysis','A1',{}, {},{})
  contract=packet['facts']['submission_contract']['value']
  self.assertEqual(contract,problem_manifest_reference())
  self.assertEqual(contract['root_type'],'object')
  self.assertIn('"problems":',render_brief(packet))
  for key,count in [('example',1),('empty_example',0)]:
   rows,summary=analysis_manifest(contract[key],'outer_01/analysis')
   self.assertEqual(len(rows),count);self.assertEqual(summary['problem_count'],count)
  with self.assertRaisesRegex(ValueError,'problems.json'):
   analysis_manifest(contract['example']['problems'],'outer_01/analysis')

 def test_only_a2_has_self_test_and_other_roles_require_no_receipt(self):
  from robolab.benchmark.stage_tools import StageTools
  from policies.ours.tool_pool.trusted_checks import require_receipts, run
  with runtime() as (root,inputs):
   for role in ['A1','A2','A3','A4','A5']:
    cap=dict(role=role,workspace=str(root))
    tools=StageTools(root,cap)
    self.assertEqual(tools.handles('self_test'),role=='A2')
    if role!='A2':
     require_receipts(cap,root/'missing')
     with self.assertRaisesRegex(ValueError,'only to A2'):run(cap,root,{})
     with self.assertRaises(ValueError):tools.execute('self_test',{})

 def test_small_format_and_no_hidden_pair_or_exact_measurement_requirements(self):
  self.assertEqual(len(self_test_samples(samples(),{'one'},{'goal_1'})),2)
  for value in [[],samples()*3,[dict(samples()[0],case_ref='missing')]]:
   with self.assertRaises(ValueError):self_test_samples(value,{'one'},{'goal_1'})
  check_expectation({'measurements':{'error':.1}},{'measurements':{'error':.10000001,'extra':99}})
  check_expectation({'measurements':{'branch':True}},{'measurements':{'branch':True}})
  with self.assertRaises(ValueError):check_expectation({'measurements':{'error':.1}},{'measurements':{}})
  with self.assertRaises(ValueError):check_expectation({'measurements':{'branch':True}},{'measurements':{'branch':1}})

 def test_real_checker_only_selected_inputs_once_and_two_output_functions(self):
  with critic_workspace() as (root,st,sub,loaded):
   bundle=json.loads((st.INPUTS/'prepared/p01/bundle.json').read_text())
   bundle['preview'] += [{'case_ref':'unused_'+str(i)} for i in range(100)]
   (st.INPUTS/'prepared/p01/bundle.json').write_text(json.dumps(bundle))
   with patch.object(st,'load_prepared_case',return_value=loaded) as loader,patch.object(st,'isolated_call',wraps=st.isolated_call) as calls,redirect_stdout(io.StringIO()):
    rc=st.run_critic_self_test(sub,out=root/'outputs/self_test/check')
   report=json.loads((root/'outputs/self_test/check/summary.json').read_text())
   self.assertEqual(rc,0,report['failures']);self.assertEqual(loader.call_count,1)
   from collections import Counter
   self.assertEqual(Counter(c.args[0] for c in calls.call_args_list),{'import':1,'classify':1,'critic':2,'effect':2})
   self.assertEqual(report['sample_count'],2);self.assertNotIn('case_plan',report);self.assertNotIn('scoring_calibration',report)
   details=[json.loads(p.read_text()) for p in sorted((root/'outputs/self_test/check').glob('check_*.json'))]
   from policies.ours.runtime import restore_public
   effects=[e for d in details for e in restore_public(d).get('effects',[])]
   self.assertEqual([e['status'] for e in effects],['pass','fail'])

 def test_bad_measurement_returns_one_short_failure_and_stops(self):
  with critic_workspace() as (root,st,sub,loaded):
   code=CODE.replace("{'fidelity':fidelity}","{}")
   (sub/'critic.py').write_text(code)
   raw=json.loads((sub/'critic.json').read_text())
   raw['metrics']=[dict(name='fidelity',semantic='Independent fidelity',unit='1',reference='public x',applicability='quality',role='ranking',missing='error',scopes=['quality'])]
   (sub/'critic.json').write_text(json.dumps(raw))
   with patch.object(st,'load_prepared_case',return_value=loaded),redirect_stdout(io.StringIO()):
    rc=st.run_critic_self_test(sub,out=root/'outputs/self_test/bad')
   report=json.loads((root/'outputs/self_test/bad/summary.json').read_text())
   self.assertEqual(rc,1);self.assertEqual(len(report['failures']),1);self.assertIn('fidelity',report['failures'][0]['message'])
   self.assertTrue(report['not_run'])

 def test_missing_online_evidence_stays_unknown_without_calling_checker(self):
  with critic_workspace() as (root,st,sub,loaded):
   raw=json.loads((sub/'critic.json').read_text())
   raw['effects']=[dict(name='action',kind='execution_effect',checkpoint='consumer_completed')]
   (sub/'critic.json').write_text(json.dumps(raw))
   (sub/'critic.py').write_text(CODE[:CODE.index('def check_effect')]+"def check_effect(event, api): raise AssertionError('unreached event must not run')\n")
   (sub/'self_test_cases.json').write_text(json.dumps([dict(case_ref='one',output={'value':1},effects={'action':{'reached':False,'expected':{'status':'unknown'}}})]))
   with patch.object(st,'load_prepared_case',return_value=loaded),redirect_stdout(io.StringIO()):rc=st.run_critic_self_test(sub,out=root/'outputs/self_test/unknown')
   report=json.loads((root/'outputs/self_test/unknown/summary.json').read_text())
   self.assertEqual(rc,0,report['failures']);self.assertTrue(report['not_tested'])

 def test_physical_effect_fixed_event_shape_and_observed_operations(self):
  with critic_workspace() as (root,st,sub,loaded):
   raw=json.loads((sub/'critic.json').read_text());raw['effects']=[dict(name='move',kind='execution_effect',checkpoint='after_move',subject_roles=['first','second'])]
   (sub/'critic.json').write_text(json.dumps(raw));(st.INPUTS/'tools.json').write_text(json.dumps({'move@1':{'name':'move','locked':True}}))
   code=CODE[:CODE.index('def check_effect')]+"""def check_effect(event, api):
    assert [s.subject_role for s in event.subjects]==['first','second']
    op=event.checkpoint.operations[-1]
    measured=op['output']['distance']
    return effect_result('pass' if measured>=.1 else 'fail',{'distance':measured},'observed displacement')
"""
   (sub/'critic.py').write_text(code)
   examples=[dict(case_ref='one',output={'value':1},effects={'move':{'reached':True,'subjects':[{'inputs':{'x':1},'output':{'value':1}},{'inputs':{'x':1},'output':{'value':1}}],'operations':[{'name':'move','inputs':{},'output':{'distance':distance},'status':'returned'}],'expected':{'status':status}}}) for distance,status in [(.12,'pass'),(.01,'fail')]]
   (sub/'self_test_cases.json').write_text(json.dumps(examples))
   with patch.object(st,'load_prepared_case',return_value=loaded),redirect_stdout(io.StringIO()):rc=st.run_critic_self_test(sub,out=root/'outputs/self_test/physical')
   report=json.loads((root/'outputs/self_test/physical/summary.json').read_text());self.assertEqual(rc,0,report['failures']);self.assertFalse(report['not_tested'])

 def test_published_guides_and_briefs_have_no_removed_smoke_dependencies(self):
  with runtime():
   for name in ['authoring','validation','critic_math','self_test']:importlib.import_module(name)
  guides=a2_guide_files();self.assertEqual(len(guides),2)
  for role in ['A1','A2','A3','A4','A5']:
   material={**guides,**{k:v.read_bytes() for k,v in published_runtime_files('A2').items()}} if role=='A2' else {}
   p=task_packet('outer_01/stage',role,{}, {},material);brief=render_brief(p)
   self.assertNotIn('smoke_case_ids',brief)
  self.assertNotIn('self_test.py',published_runtime_files('A3'))

 def test_notes_do_not_stale_check_but_semantic_changes_do(self):
  from policies.ours.tool_pool.trusted_checks import binding, receipt_for, delivery_capability
  from policies.ours.tool_pool.agent import Stages
  from policies.ours.tool_pool.storage import publish, identity
  from policies.ours.tool_pool.delivery import A2_PREPARED_FILES
  with runtime() as (root,inputs):
   stage=root/'stage';workspace=stage/'workspace';(workspace/'inputs').mkdir(parents=True);sub=workspace/'outputs/submission';sub.mkdir(parents=True)
   cfg=dict(role='A2',stage='outer_01/problems/p01/target_critic',workspace=str(workspace),problem={'id':'p01'},bundle_path='prepared/p01/bundle.json',python=__import__('sys').executable,problem_identity='problem',source_identity='source')
   from policies.ours.tool_pool.authoring import example_files
   for name,value in example_files().items():(sub/name).write_text(value if isinstance(value,str) else json.dumps(value))
   publish(stage/'capability.json',dict(files={}))
   publish(workspace/'inputs/prepared/p01/bundle.json',dict(material_files=[]))
   with patch('policies.ours.tool_pool.agent.stage_runtime_revision',return_value='r'),patch('policies.ours.tool_pool.preparation.problem_capability',return_value=cfg),patch('policies.ours.tool_pool.preparation.verify_prepared_request',return_value=({},dict(version='prepared',bundle=cfg['bundle_path']))),patch('policies.ours.tool_pool.sandbox.IsolatedCalls.semantic_identity',return_value={}),patch('policies.ours.tool_pool.evaluation_repair.repair_inputs',return_value={}):
    bound=binding(cfg,sub);publish(stage/'host_checks/receipts'/(identity(bound)+'.json'),dict(binding=bound,passed=True,state='complete',returncode=0))
    (sub/'direction_notes.json').write_text(json.dumps({'rationale':'new explanation'}))
    (sub/'submit.json').write_text('{"status":"prepared"}')
    self.assertEqual(binding(cfg,sub),bound);receipt_for(cfg,sub)
    seal=Stages.seal_submission(workspace,stage,'job');receipt_for(delivery_capability(cfg,seal),seal)
    for name in ['critic.json','critic.py','target.json','self_test_cases.json']:
     original=(sub/name).read_text();(sub/name).write_text(original+'\n')
     with self.assertRaisesRegex(ValueError,'missing or stale'):receipt_for(cfg,sub)
     (sub/name).write_text(original)


 def test_effect_gates_remain_quality_gates_rejected(self):
  m=dict(name='distance',semantic='Independent distance',unit='m',reference='measured pose',applicability='observed poses',role='gate',missing='unknown',scopes=['execution_effect'],operator='le',threshold=.1)
  metric_contract([m]);validate_metrics({'status':'unknown','measurements':{}},[m],scope='execution_effect')
  with self.assertRaises(ValueError):validate_metrics({'status':'pass','measurements':{'distance':1}},[m],scope='execution_effect')
  with self.assertRaises(ValueError):metric_contract([dict(m,scopes=['quality'])])

 def test_public_binding_time_and_reference_boundaries(self):
  from collections import defaultdict
  from policies.ours.tool_pool.context_index import ContextIndex
  from policies.ours.tool_pool.validation import validate_plan
  index=ContextIndex.__new__(ContextIndex);index.executions={'e':{'public_calls':[]}};index.verify_execution=lambda e:None
  index.by_operation=defaultdict(list)
  index.by_operation['e','observe']=[dict(entry_id='future',execution_id='e',order_seq=8,order_kind='call')]
  index.by_operation['other','observe']=[dict(entry_id='past',execution_id='other',order_seq=1,order_kind='call')]
  anchor=dict(entry_id='anchor',execution_id='e',order_seq=5)
  declaration={'observation':dict(operation='observe',required=True,max_public_calls=10,invalidated_by=[])}
  self.assertEqual(index.resolve_bindings(anchor,declaration)['observation']['status'],'missing')
  index.by_operation['e','observe'].append(dict(entry_id='valid',execution_id='e',order_seq=1,order_kind='call'))
  self.assertEqual(index.resolve_bindings(anchor,declaration)['observation']['status'],'available')
  with self.assertRaisesRegex(ValueError,'required reference'):
   validate_plan([dict(case_id='one',evaluation_status='quality',reason='known',references={'truth':{'available':False}})],[dict(id='truth',required=True)])
  from policies.ours.tool_pool.sandbox import IsolatedCalls
  with __import__('tempfile').TemporaryDirectory(dir='/data-training/lyt/outputs',prefix='ours-score-ready-test-') as tmp:
   calls=IsolatedCalls(Path(tmp),python=__import__('sys').executable)
   with self.assertRaisesRegex(ValueError,'invalid isolated job fields'):
    calls.execute('tool','def run(inputs): return inputs',dict(inputs={},references={'private':1}))

 def test_notes_freeze_and_summary_only_consume_registered_files(self):
  from tempfile import TemporaryDirectory
  from policies.ours.tool_pool.agent import Stages
  from policies.ours.tool_pool.search import ProblemSearch, preparation_summary
  from policies.ours.tool_pool.storage import publish, identity
  from policies.ours.tool_pool.delivery import A2_PREPARED_FILES
  for registered in [False,True]:
   with self.subTest(registered=registered),TemporaryDirectory() as tmp:
    root=Path(tmp);workspace=root/'workspace';sub=workspace/'outputs/submission';sub.mkdir(parents=True)
    for name in A2_PREPARED_FILES:(sub/name).write_text('{"status":"prepared"}' if name=='submit.json' else '{}')
    notes={'known_issues':['observed'],'rationale':'a'*1700,'ignored':42}
    if registered:(sub/'direction_notes.json').write_text(json.dumps(notes))
    seal=Stages.seal_submission(workspace,root/'delivery','job')
    if not registered:(seal/'direction_notes.json').write_text('{"known_issues":42}')
    epoch={'preparation_version':'p'};version=identity(epoch)
    publish(root/'library/epochs'/(version+'.json'),epoch)
    s=ProblemSearch.__new__(ProblemSearch);s.cases=[];s.problem={'id':'p01'};s.stage='outer_01/problems/p01';s.critic={'references':[]};s.critic_code='code';s.target={};s.preparation_version='p';s.epoch=version;s.case_plan=[];s.smoke={};s.contract={}
    s.preparation_capability={'problem_identity':'problem','source_identity':'source','object_store':str(root/'library/objects')}
    state=s.freeze_state(seal)
    self.assertEqual(state['judgments'],{'known_issues':['observed'],'rationale':'a'*1600} if registered else {})
    self.assertEqual('direction_notes.json' in state['source_files'],registered)
    publish(root/'outer_01/problems/p01/problem_state.json',state)
    analysis=root/'analysis';publish(analysis/'problems.json',{})
    (sub/'direction_notes.json').write_text('{"known_issues":42}')
    with patch('policies.ours.tool_pool.search.accepted_submission',side_effect=lambda _,stage:analysis if stage.endswith('/analysis') else seal),patch('policies.ours.tool_pool.search.analysis_manifest',return_value=([s.problem],{})),patch('policies.ours.tool_pool.search.current_evaluation',return_value=state):
     summary=preparation_summary(root,1,verify=False)
    self.assertEqual(summary['problems'][0]['known_issues'],['observed'] if registered else [])

 def test_formal_plan_uses_all_cases_without_self_test_receipt_and_repairs_reuse_it(self):
  import sys
  from tempfile import TemporaryDirectory
  from policies.ours.tool_pool.search import ProblemSearch
  from policies.ours.tool_pool.sandbox import IsolatedCalls
  with TemporaryDirectory(dir='/data-training/lyt/outputs',prefix='ours-formal-plan-') as tmp:
   root=Path(tmp);sub=root/'submission';sub.mkdir()
   raw=dict(scoring=SCORING,metrics=[],references=[],effects=[dict(name='goal_1',kind='output_quality')])
   (sub/'critic.json').write_text(json.dumps(raw));(sub/'critic.py').write_text(CODE)
   (sub/'self_test_cases.json').write_text(json.dumps(samples()))
   s=ProblemSearch.__new__(ProblemSearch);s.s=SimpleNamespace(root=root,manifest={'public_api':[]},method={'protocol_id':'ours-tool-pool-v11-score-ready'})
   s.stage='outer_01/problems/p01';s.root=root/'problem';s.q='perception';s.target=TARGET;s.contract={};s.preparation_version='prepared'
   s.preparation_capability={'workspace':str(root/'stage/workspace')};s.calls=IsolatedCalls(root/'offline',python=sys.executable,execution_seconds=30)
   s.preview=[dict(case_id='c'+str(i),seed=i,source={},capture_id='anchor',inputs={'x':i},context={}) for i in range(1,8)]
   with patch('policies.ours.tool_pool.search.package_binding',return_value={}),patch('policies.ours.tool_pool.search.reference_catalog',return_value={}),patch('policies.ours.tool_pool.evaluation_repair.active_repair',return_value=None),patch('policies.ours.tool_pool.trusted_checks.receipt_for',side_effect=AssertionError('not a formal case plan')):
    with patch.object(s.calls,'execute',wraps=s.calls.execute) as call:s.accept_critic(sub)
    self.assertEqual(call.call_count,7);self.assertTrue(all(c.args[0]=='classify' for c in call.call_args_list))
   original=deepcopy(s.case_plan);self.assertEqual(len(original),7);self.assertNotIn('smoke',s.epoch_content)
   (sub/'critic.py').write_text(CODE.replace("return dict(evaluation_status='quality',reason='public x available')","raise AssertionError('frozen plan must be reused')"))
   with patch('policies.ours.tool_pool.search.package_binding',return_value={}),patch('policies.ours.tool_pool.search.reference_catalog',return_value={}),patch('policies.ours.tool_pool.evaluation_repair.active_repair',return_value={'old_epoch':s.epoch}),patch('policies.ours.tool_pool.search.current_evaluation',return_value={'case_plan':original}),patch.object(s.calls,'execute',side_effect=AssertionError('no reclassification during implementation repair')):
    s.accept_critic(sub)
   self.assertEqual(s.case_plan,original)

 def test_a3_proposal_and_a4_build_need_no_agent_checks(self):
  import sys
  from tempfile import TemporaryDirectory
  from policies.ours.tool_pool.search import ProblemSearch
  from policies.ours.tool_pool.builder import Builder
  from policies.ours.tool_pool.storage import identity
  with TemporaryDirectory(dir='/data-training/lyt/outputs',prefix='ours-delivery-') as tmp:
   root=Path(tmp);sub=root/'candidates';sub.mkdir();names=['one','two','three']
   (sub/'submit.json').write_text(json.dumps({'candidates':names}))
   for i,name in enumerate(names):
    folder=sub/name;folder.mkdir();(folder/'tool.py').write_text('def run(inputs): return {"value": inputs["x"]+'+str(i)+'}\n');(folder/'card.json').write_text('{}')
   s=ProblemSearch.__new__(ProblemSearch);s.versions={};s.tools={};s.champion=None;s.choices={};s.contract=TARGET;s.prepare='';s.summaries=[]
   s.s=SimpleNamespace(formal={'tools':{}},pool=SimpleNamespace(store_tool=lambda impl,card:identity(impl)));s.calls=SimpleNamespace(execute=lambda *args: self.fail('A3 proposal must not run candidates'))
   s.propose(sub,1);self.assertEqual(len(s.versions),3)
   program=root/'program_01';program.mkdir();(program/'policy.py').write_text('def run_task(public, tools): return\n');(program/'tool_requirements.json').write_text('{"aliases":[]}')
   builder=Builder(root/'build',None,{'public_api':[],'dependency_lock_hash':'local'},python=sys.executable)
   with patch('policies.ours.tool_pool.trusted_checks.receipt_for',side_effect=AssertionError('A4 has no Agent check receipt')):
    bundle=builder.build(program,{},{});Builder.verify(bundle)
   self.assertEqual(bundle['registry']['aliases'],{})

 def test_real_effect_classification_packaging_and_three_state_history(self):
  import sys
  from tempfile import TemporaryDirectory
  from policies.ours.tool_pool.effects import classify
  from policies.ours.tool_pool.monitor import EVENT_ORDER_VERSION
  from policies.ours.tool_pool.delivery import normalize_critic
  from policies.ours.tool_pool.sandbox import IsolatedCalls
  from policies.ours.tool_pool.rebuffer import trace_body
  from policies.ours.tool_pool.records import statistics, history, rng_for
  from policies.ours.tool_pool.storage import publish, identity
  for outcome,distance,completed,broken in [('pass',.12,True,False),('fail',.01,True,False),('unknown',.12,False,False),('unknown',.12,True,True)]:
   with self.subTest(outcome=outcome,broken=broken),TemporaryDirectory(dir='/data-training/lyt/outputs',prefix='ours-effects-') as tmp:
    root=Path(tmp);version='tool@1'
    op=dict(name='move',invocation_id='action',capture_id='after',started_seq=4,finished_seq=5)
    event=dict(checkpoint='scope',uses=['tool'],operations=[op],completed=completed,opened_seq=1,closed_seq=6)
    tool=dict(call_no=1,tool_call_no=1,invocation_id='tool',version=version,call_site=version,status='returned',scope='scope',subject_role='output',context={'capture_id':'before','observation':{'x':1}},inputs={'x':1},output={'value':1},consumers=[event],started_seq=2,finished_seq=3)
    action=dict(call_no=2,tool_call_no=2,invocation_id='action',version='move@1',call_site='move',status='returned',inputs={},output={'distance':distance},capture_id='after',consumers=[],started_seq=4,finished_seq=5)
    monitor=dict(event_order_version=EVENT_ORDER_VERSION,calls=[tool,action],contexts=[{'capture_id':'before','observation':{'x':1}},{'capture_id':'after','observation':{'distance':distance}}])
    class Source(dict):
     def read(self,path):return json.dumps(monitor).encode()
    native=Source(monitor_ref='monitor.json',files={'monitor.json':'monitor-sha'})
    critic=normalize_critic(dict(scoring=SCORING,metrics=[],references=[],effects=[dict(name='move',kind='execution_effect',checkpoint='consumer_completed')]),{},'manipulation')
    code="def check_effect(event, api):\n    distance=event.checkpoint.operations[-1]['output']['distance']\n    return dict(status='pass' if distance>=.1 else 'fail',measurements={'distance':distance},reason='measured action')\n"
    if broken:code="def check_effect(event, api): raise RuntimeError('critic defect')\n"
    epoch=dict(critic=critic,code=code,contract=TARGET);eid=identity(epoch);publish(root/'epochs'/(eid+'.json'),epoch)
    evaluation=dict(version=version,epoch_id=eid);ref=identity(evaluation);publish(root/'evaluations'/(ref+'.json'),evaluation)
    service=SimpleNamespace(shared=root,calls=IsolatedCalls(root/'offline',python=sys.executable,execution_seconds=30))
    bundle={'registry':{'sites':[dict(call_site=version,version=version,evaluation=ref)],'api':{'move@1':'move'}}}
    with patch('policies.ours.tool_pool.execution.load_trace',return_value=native):calls,effects=classify(service,{'execution_id':'episode'},bundle)
    self.assertEqual(len(effects),1);effect=effects[0];self.assertEqual(effect['status'],outcome);self.assertEqual(effect['subjects'],['tool'])
    self.assertEqual(effect['evaluation_complete'],not broken)
    if broken:self.assertEqual(effect['reason_code'],'checker_error')
    row=dict(execution_id='episode',task_id='task',program_id='program',seed=1,task_outcome='failure',progress=0,calls=calls,effects=effects,execution_record={'source_program_hash':'source'},trace_checksum='trace-sha',classification_ref='classified',interpretation_revision='revision',registry_id='registry')
    body,_=trace_body(row,native,monitor,'manipulation',{},root/'objects')
    fragment=next(f for f in body['fragments'] if f['scope_id']=='scope')
    self.assertEqual(fragment['effects'][0]['status'],outcome);self.assertTrue({'tool','action'} <= {c['invocation_id'] for c in fragment['calls']})
    self.assertTrue({'before','after'} <= {c['capture_id'] for c in fragment['public_observations']})
    self.assertEqual(body['execution']['task_outcome'],'failure')
    wave={'rows':[row],'fresh':[row]};stats=statistics([wave],[version])[version]
    self.assertEqual(stats['execution_effect']['outcomes'][outcome],1);self.assertEqual(stats['task_outcomes']['task']['failure'],1)
    self.assertEqual(history([wave],'manipulation',rng_for(0),include_results=False)['traces'],['episode'])

 def test_native_host_self_test_receipt_and_cache_use_small_example_file(self):
  import shutil, sys
  from policies.ours.tool_pool.authoring import example_files
  from policies.ours.tool_pool.trusted_checks import run, receipt_for
  from policies.ours.tool_pool.storage import publish
  from robolab.benchmark.budget_handle import BudgetHandle
  with critic_workspace() as (root,st,sub,loaded):
   stage=root/'stage';workspace=stage/'workspace';workspace.mkdir(parents=True)
   shutil.copytree(root/'inputs',workspace/'inputs');shutil.copytree(root/'outputs/submission',workspace/'outputs/submission')
   for name,value in example_files().items():
    (workspace/'outputs/submission'/name).write_text(value if isinstance(value,str) else json.dumps(value))
   bundle_name='prepared/p01/bundle.json';bundle=json.loads((workspace/'inputs'/bundle_name).read_text());bundle['material_files']=[]
   (workspace/'inputs'/bundle_name).write_text(json.dumps(bundle))
   budget=BudgetHandle(stage/'budget.json',budget_id='implementation-test',seconds=60)
   budget.reserve('owner',input_hash='owner',purpose='business');budget.start('owner')
   cfg=dict(role='A2',stage='outer_01/problems/p01/target_critic',workspace=str(workspace),problem={'id':'p01'},root=str(stage/'preparation'),bundle_path=bundle_name,python=sys.executable,problem_identity='problem',source_identity='source',parent_budget_path=str(stage/'budget.json'))
   publish(stage/'capability.json',dict(files={'inputs/'+name:'issued' for name in ('problem.json','stage_context.json','profiles.json','tools.json')}))
   with patch('policies.ours.tool_pool.agent.require_active_stage'),patch('policies.ours.tool_pool.preparation.problem_capability',return_value=cfg),patch('policies.ours.tool_pool.preparation.verify_prepared_request',return_value=({},dict(version='prepared',bundle=bundle_name))):
    result=run(cfg,workspace,{})
    self.assertTrue(result['passed'],result);self.assertEqual(result['sample_count'],3)
    self.assertFalse(result['cached']);self.assertTrue(run(cfg,workspace,{})['cached'])
    self.assertNotIn('case_plan',receipt_for(cfg,workspace/'outputs/submission')['summary'])
   budget.finish('owner',stopped_at=budget.clock(),process_tree_stopped=True)

 def test_new_template_is_safe_idempotent_and_not_a_receipt(self):
  from tempfile import TemporaryDirectory
  from policies.ours.tool_pool.agent import provision_a2_submission,DeliveryError
  with TemporaryDirectory() as tmp:
   workspace=Path(tmp)/'workspace';sub=workspace/'outputs/submission';sub.mkdir(parents=True)
   provision_a2_submission(workspace)
   self.assertEqual([p.name for p in sub.iterdir()],['submit.json'])
   p=sub/'submit.json';p.write_text(' { "status": "prepared" }\n');original=p.read_bytes()
   provision_a2_submission(workspace);self.assertEqual(p.read_bytes(),original)
   p.write_text('{"status":"blocked"}')
   with self.assertRaises(DeliveryError):provision_a2_submission(workspace)
   p.unlink();p.symlink_to(Path(tmp)/'other')
   with self.assertRaises(DeliveryError):provision_a2_submission(workspace)
   p.unlink();other=Path(tmp)/'other';other.write_text('{"status":"prepared"}')
   __import__('os').link(other,p)
   with self.assertRaises(DeliveryError):provision_a2_submission(workspace)
   self.assertFalse((workspace.parent/'acceptance.json').exists())
   self.assertFalse((workspace.parent/'host_checks').exists())

 def test_new_issuance_has_independent_prompt_and_resume_does_not_reprovision(self):
  import tempfile,threading
  from policies.ours.tool_pool.agent import Stages
  with tempfile.TemporaryDirectory(dir='/data-training/lyt/outputs',prefix='ours-lightweight-') as tmp:
   stages=Stages(Path(tmp)/'ours/tasks/t',{'provider':'codex_cli'},100,threading.Event())
   stage='outer_01/problems/p01/target_critic';path=stages.root/'stages'/stage
   with patch.object(stages.backend,'run',side_effect=RuntimeError('dispatch boundary')):
    with self.assertRaisesRegex(RuntimeError,'dispatch boundary'):stages.run(stage,'A2',{})
    sub=path/'workspace/outputs/submission';self.assertEqual([p.name for p in sub.iterdir()],['submit.json'])
    system=(path/'system_prompt.txt').read_text()
    self.assertEqual(system,Path('policies/ours/tool_pool/prompts/evaluation_prepare.md').read_text())
    (sub/'submit.json').unlink()
    with patch('policies.ours.tool_pool.agent.provision_a2_submission',side_effect=AssertionError('resume must not provision')):
     with self.assertRaisesRegex(RuntimeError,'dispatch boundary'):stages.run(stage,'A2',{})
    self.assertFalse((sub/'submit.json').exists())

 def test_two_activity_packet_and_independent_error_examples(self):
  from policies.ours.tool_pool.views import A2_GUIDES
  self.assertEqual(list(A2_GUIDES),['prepare','critic'])
  material={**a2_guide_files(),**{k:v.read_bytes() for k,v in published_runtime_files('A2').items()}}
  packet=task_packet('stage','A2',{}, {},material)
  self.assertNotIn('reader',packet['examples']);self.assertNotIn('a2_guide_design',packet['facts'])
  self.assertIsInstance(packet['facts']['a2_guide_prepare']['value'],str)
  self.assertEqual(packet['facts']['a2_guide_critic']['value']['query'],{'sections':['a2_guide_critic']})
  self.assertIn('numerical_helpers',__import__('policies.ours.tool_pool.authoring',fromlist=['reference_for_step']).reference_for_step('critic'))
  from policies.ours.tool_pool.authoring import example_files
  files=example_files();ns={};exec(files['critic.py'],ns)
  api=SimpleNamespace(parameters=files['critic.json']['parameters'])
  for sample in files['self_test_cases.json']:
   case=SimpleNamespace(inputs=sample['case']['inputs'])
   result=ns['evaluate'](sample['output'],case,api);check_expectation(sample['expected'],result)
   subject=SimpleNamespace(inputs=case.inputs,output=sample['output'])
   status=ns['check_effect'](SimpleNamespace(subjects=[subject]),api)['status']
   self.assertEqual(status,sample['effects']['values']['expected']['status'])

 def test_fixed_template_alone_cannot_be_accepted(self):
  import tempfile
  from policies.ours.tool_pool.agent import provision_a2_submission,Stages,validate_a2_seal,A2RepairableError
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);workspace=root/'workspace';(workspace/'outputs/submission').mkdir(parents=True)
   provision_a2_submission(workspace)
   Stages.seal_submission(workspace,root/'attempt','job')
   with self.assertRaises(A2RepairableError):validate_a2_seal(root/'attempt',{'role':'A2'})
   self.assertFalse((root/'attempt/acceptance.json').exists())
