import unittest, json, hashlib, importlib, io
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch
from contextlib import redirect_stdout
from pathlib import Path
from score_ready_helpers import runtime, fixtures, TARGET, CODE, config, SCORING
from policies.ours.tool_pool.validation import fixture_preflight, metric_contract, validate_metrics
from policies.ours.tool_pool.views import a2_guide_files, task_packet, render_brief
from policies.ours.tool_pool.agent import published_runtime_files

class A2Authoring(unittest.TestCase):
 def test_minimal_pair_and_rejected_old_fields(self):
  samples=fixtures();self.assertEqual(set(fixture_preflight(samples,TARGET,config(),set())),{'fidelity'})
  for mutate in [lambda f:f[0].update(calibration_roles=['functional_failure']),
                 lambda f:f[0]['expected'].update(ready=False),
                 lambda f:f[1].update(case={'inputs':{'x':2},'context':{}}),
                 lambda f:f.append(dict(deepcopy(f[0]),id='extra')),
                 lambda f:f[0].update(output={'wrong':1})]:
   changed=deepcopy(samples);mutate(changed)
   with self.assertRaises(ValueError):fixture_preflight(changed,TARGET,config(),set())
 def test_effect_gates_remain_quality_gates_rejected(self):
  m=dict(name='distance',semantic='Independent distance',unit='m',reference='measured pose',applicability='observed poses',role='gate',missing='unknown',scopes=['execution_effect'],operator='le',threshold=.1)
  metric_contract([m]);validate_metrics({'status':'unknown','measurements':{}},[m],scope='execution_effect')
  with self.assertRaises(ValueError):validate_metrics({'status':'pass','measurements':{'distance':1}},[m],scope='execution_effect')
  with self.assertRaises(ValueError):metric_contract([dict(m,scopes=['quality'])])
 def test_published_imports_and_assembled_guides(self):
  with runtime() as (root,inputs):
   for name in ['authoring','validation','critic_math']:importlib.import_module(name)
  self.assertNotIn('critic_template.py',published_runtime_files('A2'))
  self.assertNotIn('ours_critic_api.py',published_runtime_files('A3'))
  guides=a2_guide_files();self.assertEqual(len(guides),3)
  for role,suffix in [('A1','analysis'),('A2','problems/p01/target_critic'),('A3','problems/p01/inner_01'),('A4','programs'),('A5','maintenance')]:
   p=task_packet('outer_01/'+suffix,role,{}, {},{**guides,**{k:v.read_bytes() for k,v in published_runtime_files('A2').items()}} if role=='A2' else {})
   brief=render_brief(p);self.assertNotIn('accepted_blocked',brief)
  from policies.ours.tool_pool.authoring import reference_for_step
  self.assertIn('*, unoriented=False',reference_for_step('design')['numerical_helpers']['direction_error']['signature'])
 def test_full_checker_reuses_scores_and_tracks_failures(self):
  # Actual isolated import/classifier/critic/preparer/effect calls; only prepared loader uses a tiny CPU fixture.
  with runtime() as (root,inputs):
   st=importlib.import_module('self_test');case_data=importlib.import_module('case_data')
   submission=root/'outputs/submission';submission.mkdir(parents=True)
   target=dict(TARGET,context_operations=['read_value'])
   prepare='def prepare_inputs(context):\n    return context["observation"]\n'
   for name,data in [('problem.json',{'id':'p01'}),('stage_context.json',{'reference_profiles_file':'profiles.json','formal_tools_file':'tools.json'}),('profiles.json',{}),('tools.json',{})]: (inputs/name).write_text(json.dumps(data))
   bundle=dict(problem={'id':'p01'},target=target,prepare_sha256=hashlib.sha256(prepare.encode()).hexdigest(),preview=[{'case_ref':'one'}])
   (inputs/'prepared/p01').mkdir(parents=True);(inputs/'prepared/p01/bundle.json').write_text(json.dumps(bundle))
   for name,data in [('target.json',target),('critic.json',dict(scoring=SCORING,metrics=[],references=[],effects=[])),('submit.json',{'status':'prepared'})]: (submission/name).write_text(json.dumps(data))
   (submission/'prepare_inputs.py').write_text(prepare);(submission/'critic.py').write_text(CODE)
   samples=fixtures();(submission/'critic_fixtures.jsonl').write_text('\n'.join(json.dumps(f) for f in samples))
   cfg=config();loaded=case_data.CaseRead(SimpleNamespace(inputs={'x':1},context={'observation':{'x':1}},case_id='one',seed=1),None,dict(config=cfg,references={},unavailable={},assets={}))
   original=st.isolated_call
   calls=[]
   def call(*args,**kwargs): calls.append(args[0]);return original(*args,**kwargs)
   with patch.object(st,'load_prepared_case',return_value=loaded),patch.object(st,'isolated_call',side_effect=call),redirect_stdout(io.StringIO()):
    rc=st.run_critic_self_test(submission,problem_id='p01',out=root/'outputs/self_test/check')
   report=json.loads((root/'outputs/self_test/check/summary.json').read_text())
   self.assertEqual(rc,0,report.get('failures'));self.assertEqual(report['scoring_calibration']['Q_good'],'1')
   self.assertEqual(calls.count('critic'),4) # two outputs, original deterministic repeat only
   self.assertNotIn('functional_calibration',report)
   self.assertEqual(report['unfinished_checks'],0)
   # Wrong numeric expected is checked before completion, no fake passed row.
   samples[0]['expected']={'score_min':.1};(submission/'critic_fixtures.jsonl').write_text('\n'.join(json.dumps(f) for f in samples))
   with patch.object(st,'load_prepared_case',return_value=loaded),redirect_stdout(io.StringIO()):rc=st.run_critic_self_test(submission,problem_id='p01',out=root/'outputs/self_test/failed')
   report=json.loads((root/'outputs/self_test/failed/summary.json').read_text());self.assertEqual(rc,1);self.assertGreater(len(report['not_run']),0)
   self.assertFalse(any(r.get('fixture_id')=='worse' and r['status']=='completed' for r in json.loads((root/'outputs/self_test/failed/index.json').read_text())['records']))
   # Threshold calibration uses already computed scores, never an extra critic call.
   for name,critic_code,threshold,scores,expected_code in [
       ('threshold',CODE,1.1,(0,1),'scoring_threshold_mismatch'),
       ('constant',CODE.replace("return score_result(fidelity,", "return score_result(1.,"),.9,(1,1),'fixture_ordering_mismatch'),
       ('reverse',CODE.replace("return score_result(fidelity,", "return score_result(1.-fidelity,"),.9,(1,0),'fixture_ordering_mismatch')]:
    samples=fixtures()
    for f,value in zip(samples[:2],scores):f['expected']={'score_min':value,'score_max':value}
    (submission/'critic.py').write_text(critic_code);(submission/'critic_fixtures.jsonl').write_text('\n'.join(json.dumps(f) for f in samples))
    raw=dict(scoring=dict(SCORING,ready_threshold=threshold),metrics=[],references=[],effects=[])
    (submission/'critic.json').write_text(json.dumps(raw))
    loaded.diagnostics['config']=config(threshold)
    with patch.object(st,'load_prepared_case',return_value=loaded),redirect_stdout(io.StringIO()):rc=st.run_critic_self_test(submission,problem_id='p01',out=root/('outputs/self_test/'+name))
    report=json.loads((root/('outputs/self_test/'+name+'/summary.json')).read_text());self.assertEqual(rc,1)
    self.assertEqual(report['failures'][0]['reason_code'],expected_code)
   # Aggregate calibration permits individual examples across the threshold.
   samples=fixtures(); pair2=deepcopy(samples[:2])
   for f,value,score in zip(samples[:2],[.95,1],[.95,1]):f['output']={'value':value};f['expected']={'score_min':score,'score_max':score}
   for f,value,score in zip(pair2,[0,.85],[0,.85]):f.update(id=f['id']+'2',pair_id='fidelity2',output={'value':value},expected={'score_min':score,'score_max':score})
   samples+=pair2
   (submission/'critic.py').write_text(CODE);(submission/'critic.json').write_text(json.dumps(dict(scoring=SCORING,metrics=[],references=[],effects=[])))
   (submission/'critic_fixtures.jsonl').write_text('\n'.join(json.dumps(f) for f in samples));loaded.diagnostics['config']=config()
   with patch.object(st,'load_prepared_case',return_value=loaded),redirect_stdout(io.StringIO()):rc=st.run_critic_self_test(submission,problem_id='p01',out=root/'outputs/self_test/aggregate')
   report=json.loads((root/'outputs/self_test/aggregate/summary.json').read_text());self.assertEqual(rc,0,report['failures']);self.assertEqual(report['scoring_calibration']['Q_good'],'37/40')
   # Optional evidence may affect diagnostics, never the score.
   profile={'semantic':'numeric_diagnostic','frame':'none','unit':'1'}
   (inputs/'profiles.json').write_text(json.dumps({'diagnostic':profile}))
   ref=dict(profile,available=True,value=7)
   for affects_score in [False,True]:
    samples=fixtures()
    for f in samples:f['references']={'opt':ref}
    raw=dict(scoring=SCORING,metrics=[],references=[dict(profile='diagnostic',name='opt',entity_binding='context.target_entity',required=False)],effects=[dict(references=[])])
    (submission/'critic.json').write_text(json.dumps(raw));(submission/'critic_fixtures.jsonl').write_text('\n'.join(json.dumps(f) for f in samples))
    code=CODE.replace("return score_result(fidelity, {'fidelity':fidelity})", "return score_result("+("fidelity if api.resolve('opt').available else 0." if affects_score else "fidelity")+", {'diagnostic':1. if api.resolve('opt').available else 0.})")
    (submission/'critic.py').write_text(code)
    from policies.ours.tool_pool.delivery import normalize_critic
    loaded.diagnostics.update(config=normalize_critic(raw,{'diagnostic':profile},'perception'),references={'opt':ref})
    name='optional_bad' if affects_score else 'optional_good'
    with patch.object(st,'load_prepared_case',return_value=loaded),redirect_stdout(io.StringIO()):rc=st.run_critic_self_test(submission,problem_id='p01',out=root/('outputs/self_test/'+name))
    report=json.loads((root/('outputs/self_test/'+name+'/summary.json')).read_text());self.assertEqual(rc,int(affects_score),report['failures'])
   # Actual preparer must match independent inputs, even if prepared-case replay was valid.
   (inputs/'profiles.json').write_text('{}');loaded.diagnostics.update(config=config(),references={})
   (submission/'critic.py').write_text(CODE);(submission/'critic.json').write_text(json.dumps(dict(scoring=SCORING,metrics=[],references=[],effects=[])))
   (submission/'critic_fixtures.jsonl').write_text('\n'.join(json.dumps(f) for f in fixtures()))
   bad_prepare='def prepare_inputs(context):\n    return {"x":2}\n'
   (submission/'prepare_inputs.py').write_text(bad_prepare);bundle['prepare_sha256']=hashlib.sha256(bad_prepare.encode()).hexdigest();(inputs/'prepared/p01/bundle.json').write_text(json.dumps(bundle))
   with patch.object(st,'load_prepared_case',return_value=loaded),redirect_stdout(io.StringIO()):rc=st.run_critic_self_test(submission,problem_id='p01',out=root/'outputs/self_test/extraction_bad')
   report=json.loads((root/'outputs/self_test/extraction_bad/summary.json').read_text());self.assertEqual(rc,1);self.assertEqual(report['failures'][0]['reason_code'],'preparer_input_mismatch')
 def test_threshold_changes_stale_receipt_but_preserve_accepted_seal(self):
  from policies.ours.tool_pool.trusted_checks import binding, receipt_for, delivery_capability
  from policies.ours.tool_pool.agent import Stages
  from policies.ours.tool_pool.storage import publish, identity
  from policies.ours.tool_pool.delivery import A2_PREPARED_FILES
  with runtime() as (root,inputs):
   stage=root/'stage';workspace=stage/'workspace';(workspace/'inputs').mkdir(parents=True);submission=workspace/'outputs/submission';submission.mkdir(parents=True)
   cfg=dict(role='A2',stage='outer_01/problems/p01/target_critic',workspace=str(workspace),problem={'id':'p01'},bundle_path='prepared/p01/bundle.json',python=__import__('sys').executable,problem_identity='problem',source_identity='source')
   for name in A2_PREPARED_FILES:(submission/name).write_text('{"status":"prepared"}' if name=='submit.json' else json.dumps({'scoring':SCORING}) if name=='critic.json' else '{}')
   (submission/'direction_notes.json').write_text('{}')
   publish(stage/'capability.json',dict(files={}))
   publish(workspace/'inputs/prepared/p01/bundle.json',dict(material_files=[]))
   with patch('policies.ours.tool_pool.agent.stage_runtime_revision',return_value='r'),patch('policies.ours.tool_pool.preparation.problem_capability',return_value=cfg),patch('policies.ours.tool_pool.preparation.verify_prepared_request',return_value=({},dict(version='prepared',bundle=cfg['bundle_path']))),patch('policies.ours.tool_pool.sandbox.IsolatedCalls.semantic_identity',return_value={}):
    bound=binding(cfg,submission);publish(stage/'host_checks/receipts'/(identity(bound)+'.json'),dict(binding=bound,passed=True,state='complete',returncode=0))
    receipt_for(cfg,submission)
    seal=Stages.seal_submission(workspace,stage,'job')
    for name in ['critic.json','critic.py','critic_fixtures.jsonl','direction_notes.json']:
     text=(submission/name).read_text();changed=json.dumps({'scoring':dict(SCORING,ready_threshold=.95)}) if name=='critic.json' else text+'\n';(submission/name).write_text(changed)
     with self.assertRaisesRegex(ValueError,'missing or stale'):receipt_for(cfg,submission)
     (submission/name).write_text(text)
    fixed=delivery_capability(cfg,seal);self.assertEqual(fixed['preparation_version'],'prepared');receipt_for(fixed,seal)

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
 def test_epoch_freezes_threshold_and_rejects_preview_measurement_mismatch(self):
  from policies.ours.tool_pool.search import ProblemSearch
  from policies.ours.tool_pool.agent import DeliveryError
  from policies.ours.tool_pool.storage import publish
  from tempfile import TemporaryDirectory
  with TemporaryDirectory() as tmp:
   root=Path(tmp);submission=root/'submission';submission.mkdir()
   raw=dict(scoring=SCORING,metrics=[],references=[dict(profile='numeric',name='truth',required=True,entity_binding='context.target_entity')],effects=[])
   (submission/'critic.json').write_text(json.dumps(raw));(submission/'critic.py').write_text(CODE);(submission/'critic_fixtures.jsonl').write_text('{}')
   publish(root/'stage/capability.json',{'host_tools':{}})
   s=ProblemSearch.__new__(ProblemSearch);s.s=SimpleNamespace(root=root,manifest={'public_api':[]},method={'protocol_id':'ours-tool-pool-v11-score-ready'});s.q='perception';s.preparation_capability={'workspace':str(root/'stage/workspace')};s.preparation_version='v';s.contract={}
   s.preview=[dict(case_id='c',seed=1,source={},capture_id='capture',inputs={},context={})]
   reference=dict(available=True,value=1,semantic='numeric',frame='none',unit='1')
   plan=[dict(case_id='c',seed=1,evaluation_status='quality',reason='known',references={'truth':dict(reference)})]
   with patch('policies.ours.tool_pool.search.package_binding',return_value={}),patch('policies.ours.tool_pool.search.reference_catalog',return_value={'numeric':dict(semantic='numeric',frame='none',unit='1')}),patch('policies.ours.tool_pool.search.resolve',return_value=reference),patch('policies.ours.tool_pool.facts.SealedEvidence'),patch('policies.ours.tool_pool.trusted_checks.receipt_for',return_value={'summary':{'case_plan':plan}}):
    s.accept_critic(submission);original=s.epoch
    raw['scoring']=dict(SCORING,ready_threshold=.95);(submission/'critic.json').write_text(json.dumps(raw));s.accept_critic(submission);self.assertNotEqual(s.epoch,original)
    plan[0]['references']['truth']['value']=2
    with self.assertRaisesRegex(DeliveryError,'measurements differ'):s.accept_critic(submission)

 def test_paired_helper_routes_effect_probes_and_executes_checker(self):
  from policies.ours.tool_pool.authoring import paired_output_quality_fixtures, output_fixture, event_fixture
  from policies.ours.tool_pool.delivery import normalize_critic
  from score_ready_helpers import critic_workspace
  metric=dict(name='fidelity',semantic='Independent numeric fidelity',unit='1',reference='public x',
      applicability='available subject value',role='gate',missing='unknown',scopes=['output_quality'],operator='ge',threshold=.9)
  cfg=normalize_critic(dict(scoring=SCORING,metrics=[metric],references=[],effects=[]),{},'perception')
  checker=cfg['effect_checkers'][0]; samples=fixtures(); case=samples[0]['case']; source=samples[0]['answer_source']
  arguments=dict(case=case,output={'value':1},checker=checker,references={},output_expected={'score_min':1},
      event_expected={'status':'pass','measurements':{'fidelity':1}},answer_source=source,role='better',pair_id='fidelity')
  offline,online=paired_output_quality_fixtures(**arguments,gate_cases={'fidelity':'satisfied'})
  self.assertNotIn('gate_cases',offline);self.assertEqual(online['gate_cases'],{'fidelity':'satisfied'})
  plain=paired_output_quality_fixtures(**arguments)
  self.assertTrue(all('gate_cases' not in f for f in plain))
  with self.assertRaises(TypeError):output_fixture(output={'value':1},role='example',expected={'score_min':1},answer_source=source,case=case,gate_cases={})
  samples=[samples[0],samples[2],offline,online]
  for probe,value,status in [('boundary',.9,'pass'),('failed',0,'fail'),('missing',None,'unknown')]:
   samples.append(event_fixture(checker=checker,public_context={},subjects=[dict(inputs={'x':1},output={} if value is None else {'value':value},subject_role='output')],
       reached=True,references={},expected={'status':status},answer_source=source,gate_cases={'fidelity':probe}))
  fixture_preflight(samples,TARGET,cfg,set())
  for index in [0,1]:
   changed=deepcopy(samples);changed[index]['gate_cases']={}
   with self.assertRaises(ValueError) as caught:fixture_preflight(changed,TARGET,cfg,set())
   self.assertEqual(caught.exception.location['json_pointer'],'/gate_cases')
  for probes in [{'missing_gate':'satisfied'},{'fidelity':'invalid'}]:
   changed=deepcopy(samples);changed[3]['gate_cases']=probes
   with self.assertRaises(ValueError):fixture_preflight(changed,TARGET,cfg,set())
  extra=dict(arguments,checker=dict(checker,reference_ids=['used']),references={'used':{'value':1},'extra':{'value':2}})
  off,on=paired_output_quality_fixtures(**extra)
  from policies.ours.runtime import restore_public
  self.assertEqual(set(restore_public(off['references'])),{'used','extra'});self.assertEqual(set(restore_public(on['references'])),{'used'})
  code=CODE[:CODE.index('def check_effect')]+'''def check_effect(event, api):
    subject=event.subjects[0]
    if 'value' not in subject.output: return effect_result('unknown')
    fidelity=max(0.,1.-abs(subject.output['value']-subject.inputs['x']))
    return effect_result('pass' if fidelity>=.9 else 'fail', {'fidelity':fidelity})
'''
  with critic_workspace() as (root,st,submission,loaded):
   (submission/'critic.json').write_text(json.dumps(dict(scoring=SCORING,metrics=[metric],references=[],effects=[])))
   (submission/'critic.py').write_text(code);(submission/'critic_fixtures.jsonl').write_text('\n'.join(json.dumps(f) for f in samples));loaded.diagnostics['config']=cfg
   with patch.object(st,'load_prepared_case',return_value=loaded),redirect_stdout(io.StringIO()):
    rc=st.run_critic_self_test(submission,problem_id='p01',out=root/'outputs/self_test/probes')
   report=json.loads((root/'outputs/self_test/probes/summary.json').read_text());self.assertEqual(rc,0,report['failures'])
   self.assertGreater(report['effect_statuses'].get('pass',0),0)

 def test_notes_normalizer_and_static_errors_before_workers(self):
  from policies.ours.tool_pool.delivery import normalize_direction_notes
  from score_ready_helpers import critic_workspace
  value=dict(rationale='x'*1700,known_issues=list(range(10)),hypotheses=['a',{'b':1}],other=42)
  original=deepcopy(value);result=normalize_direction_notes(value)
  self.assertEqual(value,original);self.assertEqual(len(result['rationale']),1600);self.assertEqual(result['known_issues'],list(range(8)));self.assertNotIn('other',result)
  for raw,pointer in [('[]',''),('null',''),('42',''),('{"known_issues":42}','/known_issues'),('{bad','')]:
   with self.subTest(raw=raw),critic_workspace() as (root,st,submission,loaded):
    (submission/'direction_notes.json').write_text(raw)
    with patch.object(st,'isolated_call') as call,redirect_stdout(io.StringIO()):
     rc=st.run_critic_self_test(submission,problem_id='p01',out=root/'outputs/self_test/notes')
    self.assertEqual(rc,1);call.assert_not_called()
    report=json.loads((root/'outputs/self_test/notes/summary.json').read_text());failure=next(f for f in report['failures'] if f['file'].endswith('direction_notes.json'))
    self.assertEqual(failure['json_pointer'],pointer)
    with self.assertRaises(ValueError):st.check('A2',submission)
  with critic_workspace() as (root,st,submission,loaded):
   (submission/'direction_notes.json').write_text(json.dumps(value))
   with patch.object(st,'load_prepared_case',return_value=loaded),redirect_stdout(io.StringIO()):
    rc=st.run_critic_self_test(submission,problem_id='p01',out=root/'outputs/self_test/valid_notes')
   report=json.loads((root/'outputs/self_test/valid_notes/summary.json').read_text());self.assertEqual(rc,0,report['failures'])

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
    with patch('policies.ours.tool_pool.search.accepted_submission',side_effect=lambda _,stage:analysis if stage.endswith('/analysis') else seal),patch('policies.ours.tool_pool.search.analysis_manifest',return_value=([s.problem],{})):
     summary=preparation_summary(root,1,verify=False)
    self.assertEqual(summary['problems'][0]['known_issues'],['observed'] if registered else [])
