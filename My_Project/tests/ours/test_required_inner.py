"""Regression scenarios for autonomous discovery, evaluator repairs and search."""
from pathlib import Path
import json

import numpy as np
import pytest

from policies.ours.artifacts import seal_bundle, stage_bundle, read_json
from policies.ours.config import resolve_method
from policies.ours.discovery import inventory, validate_discovery, verify_extractions, reference_source
from policies.ours.registry import fingerprint, tool_view
from policies.ours.scheduler import Budget, Journal, InnerObligation, admit
from policies.ours.critic import CriticManager, revision_view
from policies.ours.critic_checks import inspect_critic
from policies.ours.offline import OfflineRunner
from policies.ours.replay_compare import equivalent
from policies.ours.runtime import encode
from policies.ours.selection import select_tool
from policies.ours.campaign import OursCampaign
from robolab.benchmark.aspire_execution import write_json, prepare_program_files
from robolab.benchmark.policy_execution import PolicyProcess
from .helpers import package, FastRunner, FixtureAgent, evaluator_spec
from .test_branch_invariants import bundles, dataset


def test_tool_proposal_reports_exact_invalid_evidence_and_rejects_malformed_values():
    from policies.ours.routing import validate_tool_proposal
    valid = {'case_001_abc', 'execution_002_def'}
    proposal = {'hypothesis': 'repair shape mismatch', 'evidence_refs': sorted(valid)}
    assert validate_tool_proposal(proposal, valid) is proposal
    with pytest.raises(ValueError, match='case_001_wrong'):
        validate_tool_proposal({**proposal, 'evidence_refs': ['case_001_wrong']}, valid)
    for malformed in ([], {**proposal, 'hypothesis': 1},
                      {**proposal, 'hypothesis': '  '},
                      {**proposal, 'evidence_refs': []},
                      {**proposal, 'evidence_refs': [{}]}):
        with pytest.raises(ValueError):
            validate_tool_proposal(malformed, valid)


def reviews(catalogue, data, disposition='select'):
    ref = data['executions'][0]['id']
    return [{'candidate_id':str(i), 'source_ref':e['source_ref'], 'disposition':disposition,
             'reason':'observed scenario', 'failure_hypothesis':'repair numerical result', 'evidence_refs':[ref]}
            for i,e in enumerate(catalogue['entries'])]


def test_complete_review_still_cannot_discard_every_ready_tool(tmp_path):
    _,base,_=bundles(tmp_path);data=dataset(tool_view(base,'t','t001'))
    catalogue=inventory(base,'t',data)
    plan={'tool_candidates':reviews(catalogue,data,'not_relevant'),'tool_targets':[]}
    with pytest.raises(ValueError,match='discard all'):
        validate_discovery(plan,catalogue,data)
    plan['tool_candidates'].pop()
    with pytest.raises(ValueError,match='omitted'):
        validate_discovery(plan,catalogue,data)


def test_source_inventory_finds_top_level_computation_and_region_preserves_it(tmp_path):
    workspace=tmp_path/'actor'
    for n in ['inputs','outputs','evidence']:(workspace/n).mkdir(parents=True)
    source=workspace/'outputs/base';package(source,0)
    (source/'policy.py').write_text('import numpy as np\nFACTOR = 2\nx = observed_x()\ny = np.asarray(x) * FACTOR\nconsume(y)\n')
    base=seal_bundle(source,tmp_path/'bundle',resolve_method({}))
    catalogue=inventory(base,'t',{'cases':[],'executions':[]})
    entry=next(e for e in catalogue['entries'] if e.get('kind')=='module')
    reference=reference_source((source/'policy.py').read_text(),entry,
        {'mode':'region','line_range':[4,4],'input_names':['x'],'output_names':['y']})
    ref=tmp_path/'reference.py';ref.write_text(reference)
    result=OfflineRunner(resolve_method({})).tool(ref,{'inputs':encode({'x':np.array([1.,3.])})})
    assert result['status']=='ok'
    from policies.ours.runtime import decode
    assert np.array_equal(decode(result['output'])['y'],[2.,6.])
    with pytest.raises(ValueError,match='uncaptured dependencies'):
        reference_source((source/'policy.py').read_text(),entry,
            {'mode':'region','line_range':[4,4],'input_names':[],'output_names':['y']})


def test_region_reference_keeps_only_actual_global_dependencies(tmp_path):
    source = ('import numpy as np\nUNRELATED = [1, 2, 3]\n'
              'OFFSET = 100\nSCALE = 2\ndef compute(x, OFFSET):\n'
              '    y = np.asarray(x) * SCALE + OFFSET\n    return y\n')
    entry = {'name': 'compute', 'line_range': [5, 7]}
    reference = reference_source(source, entry, {'mode': 'region', 'line_range': [6, 6],
        'input_names': ['x', 'OFFSET'], 'output_names': ['y']})
    assert 'UNRELATED' not in reference and 'OFFSET = 100' not in reference
    assert 'SCALE = 2' in reference
    scope = {}
    exec(compile(reference, '<region>', 'exec'), scope)
    assert np.array_equal(scope['run']({'x': [1, 3], 'OFFSET': 5})['y'], [7, 11])
    with pytest.raises(ValueError, match='uncaptured dependencies'):
        reference_source(source.replace('SCALE = 2\n', 'MISSING = 2\n'), entry,
            {'mode': 'region', 'line_range': [6, 6], 'input_names': ['x', 'OFFSET'],
             'output_names': ['y']})


def test_preserved_function_extraction_executes_and_captures_actual_inputs(tmp_path):
    workspace=tmp_path/'actor'
    for n in ['inputs','outputs','evidence']:(workspace/n).mkdir(parents=True)
    original=workspace/'outputs/base';package(original,0)
    (original/'policy.py').write_text('import numpy as np\nFACTOR = 2\ndef length(x):\n    return float(np.linalg.norm(x)) * FACTOR\nRESULT = length(observed_x())\n')
    settings=resolve_method({});base=seal_bundle(original,tmp_path/'bundles/base',settings)
    catalogue=inventory(base,'t',{'cases':[],'executions':[]})
    entry=next(e for e in catalogue['entries'] if e['name']=='length')
    candidate=workspace/'outputs/extracted';stage_bundle(base,candidate)
    (candidate/'tools').mkdir();(candidate/'contracts').mkdir()
    (candidate/'tools/t001.py').write_text(entry['function_reference'])
    registry={'tools':{'t001':{'name':'length','origin':entry['function_origin'],'call_sites':['length']}}}
    write_json(candidate/'registry.json',registry)
    write_json(candidate/'contracts/t001.json',{'name':'length','purpose':'norm of actual observation','replayable':True})
    wrapper='def length(*args, **kwargs):\n    from runtime import call_tool\n    return call_tool("t001", {"args":args,"kwargs":kwargs}, call_site_id="length")\n'
    (candidate/'policy.py').write_text('import numpy as np\nFACTOR = 2\n'+wrapper+'RESULT = length(observed_x())\n')
    write_json(candidate/'extraction.json',[{'candidate_id':'c','source_ref':entry['source_ref'],'tool_id':'t001','mode':'function'}])
    plan={'tool_candidates':[{'candidate_id':'c','source_ref':entry['source_ref'],'disposition':'extract'}]}
    references=verify_extractions(base,candidate,catalogue,plan,tmp_path/'references')
    extracted=seal_bundle(candidate,tmp_path/'bundles/extracted',settings,parent=base)
    context=read_json(Path(extracted['code']+'.context.json'))
    program=tmp_path/'program';prepare_program_files(Path(context['working_directory']),program)
    imports=program/Path(context['import_directory']).relative_to(context['working_directory'])
    scratch=tmp_path/'scratch';scratch.mkdir()
    process=PolicyProcess(program,imports,task_tmp=scratch)
    try:
        result=process.execute(Path(extracted['code']).read_text(),{},{},{'observed_x':lambda:np.array([3.,4.])},lambda:None,{})
        assert result['ok'],result
    finally:process.close()
    call=read_json(program/'outputs/ours_trace/calls/t001/00000001.json')
    assert call['output']==10.
    replay=OfflineRunner(settings).tool(references['t001']['source'],call)
    assert replay['output']==call['output']
    (candidate/'tools/t001.py').write_text(entry['function_reference'].replace('* FACTOR','* (FACTOR + 1)'))
    with pytest.raises(ValueError,match='changed the extracted algorithm'):
        verify_extractions(base,candidate,catalogue,plan,tmp_path/'new_references')


def test_inner_obligation_needs_actual_actor_work_or_objective_blockers(tmp_path):
    obligation=InnerObligation(tmp_path/'obligation.json','S',1,True)
    with pytest.raises(ValueError,match='bypass'):
        obligation.finish({'t001':{'status':'ready','submissions':[]}},[])
    with pytest.raises(ValueError,match='without objective'):
        obligation.finish({},[])
    state=obligation.finish({'t001':{'status':'deferred','submissions':[]}},[{'reason':'actual captured calls missing'}])
    assert state['status']=='blocked' and state['actor_attempts']==0
    assert InnerObligation(tmp_path/'obligation.json','S',1,True).state==state


def test_later_local_improvement_changes_selection_and_bad_candidate_is_not_parent():
    common={'readiness':{'status':'ok'},'tool_errors':0,'hard_errors':0,'context_id':'ctx',
            'calibrated':False,'prediction_coverage':0,'ece_pred':None,'cre_pred':None,
            'candidate_valid_count':2,'reproducible_count':2,'diagnostic_coverage':1}
    reports={'first':common|{'identity':{'critic':'c','tool':'h1'},'diagnostic_improvement_count':0},
             'later':common|{'identity':{'critic':'c','tool':'h2'},'diagnostic_improvement_count':2},
             'bad':common|{'identity':{'critic':'c','tool':'h3'},'tool_errors':1,'diagnostic_improvement_count':9}}
    proposals={v:{'hypothesis':'repair actual property','evidence_refs':['case']} for v in reports}
    chosen=select_tool(reports,proposals,resolve_method({}),incumbent='first')
    assert chosen['selected']=='later' and chosen['ordering']=='local_evidence_only'
    reports['later']['cre_pred']=.1
    assert select_tool(reports,proposals,resolve_method({}))['selected']=='first'


def test_critic_support_changes_epoch_even_when_code_and_calibration_id_stay_same():
    from policies.ours.campaign import critic_epoch
    current={'code_sha256':'c','calibration_id':'d','calibrated':True,'evaluation_spec_hash':'s',
             'checks':{'verified_metrics':['norm']}}
    assert critic_epoch(current)!=critic_epoch(current|{'calibrated':False})
    assert critic_epoch(current)!=critic_epoch(current|{'checks':{'verified_metrics':[]}})


def test_abstention_cannot_win_exploration_by_hiding_measured_regressions():
    common={'readiness':{'status':'ok'},'tool_errors':0,'hard_errors':0,'context_id':'ctx',
        'calibrated':False,'prediction_coverage':0,'ece_pred':None,'cre_pred':None,
        'candidate_valid_count':2,'reproducible_count':2,'objective_repair_count':0,
        'identity':{'critic':'c','tool':'h1'}}
    reports={'incumbent':common|{'rows':[{'case_id':'c1','metric_deltas':{'error':-1}},
                                       {'case_id':'c2','metric_deltas':{'error':-1}}]},
             'abstaining':common|{'identity':{'critic':'c','tool':'h2'},
                                  'rows':[{'case_id':'c1','metric_deltas':{'error':-1}},
                                          {'case_id':'c2','metric_deltas':{}}]}}
    proposals={v:{'hypothesis':'controlled change','evidence_refs':['c1']} for v in reports}
    chosen=select_tool(reports,proposals,resolve_method({}),incumbent='incumbent')
    assert chosen['selected']=='incumbent' and chosen['common_diagnostic_measurements']==1


def norm_spec():
    return {'purpose':'explicit norm residual and controlled probability fixture',
        'metrics':{'norm_error':{'meaning':'absolute unit norm residual','unit':'dimensionless','direction':'min','reference_kind':'mathematical'}},
        'checks':[{'property':'unit_norm','metric':'norm_error','path':[]}],
        'probability_model':{'kind':'controlled fixture','features':[]},'unknown_when':['unsupported values']}


def test_constant_zero_diagnostic_fails_independent_counterexamples(tmp_path):
    _,base,_=bundles(tmp_path);data=dataset(tool_view(base,'t','t001'))
    code=tmp_path/'critic.py';code.write_text('def assess(inputs, output, context):\n return {"status":"pass","probability_success":None,"metrics":{"norm_error":0}}\n')
    checks=inspect_critic(code,norm_spec(),data,FastRunner(resolve_method({})))
    assert not checks['usable'] and checks['errors'] and not checks['verified_metrics']


def test_all_bad_training_outputs_cannot_certify_a_constant_failure_metric(tmp_path):
    _,base,_=bundles(tmp_path);data=dataset(tool_view(base,'t','t001'))
    for case in data['cases']:case['output']=encode(np.array([np.nan, np.nan, np.nan]))
    spec={'purpose':'finite violation on potentially invalid vectors',
          'metrics':{'finite':{'meaning':'nonfinite violation','direction':'constraint',
                               'unit':'dimensionless','reference_kind':'mathematical'}},
          'checks':[{'property':'finite','metric':'finite','path':[]}],
          'probability_model':{'kind':'none','features':[]},'unknown_when':[]}
    code=tmp_path/'critic.py';code.write_text('def assess(inputs, output, context):\n return {"status":"fail","probability_success":None,"metrics":{"finite":1}}\n')
    checks=inspect_critic(code,spec,data,FastRunner(resolve_method({})))
    assert not checks['usable'] and not checks['verified_metrics']
    assert any(c['kind']=='mathematical_positive_control' and not c['passed'] for c in checks['checks'])


def test_actual_candidate_counterexample_repairs_critic_without_calibration_leak(tmp_path):
    _,base,_=bundles(tmp_path);view=tool_view(base,'t','t001');data=dataset(view)
    workspace=tmp_path/'critic_workspace'
    for n in ['inputs','outputs']:(workspace/n).mkdir(parents=True)
    def publish(workspace,name,value,*,text=False):
        p=workspace/'inputs'/name
        p.write_text(value if text else json.dumps(value));return 'inputs/'+name
    class Agent:
        calls=0
        def run(self,stage,template,facts):
            self.calls+=1
            revisions=read_json(workspace/facts['revision_evidence'])
            if self.calls==2:
                assert [r['case_id'] for r in revisions]==['c1']
                assert revisions[0]['candidate_output']==13 and 'baseline_success' not in revisions[0]
                assert 'CALIBRATION_SECRET' not in json.dumps(revisions)
            output=workspace/facts['output']
            body='def assess(inputs, output, context):\n'
            if self.calls==1:body+=' if output > 10: raise ValueError("candidate blind spot")\n'
            body+=' return {"status":"pass","probability_success":float(output<=2),"metrics":{"norm_error":abs(float(output)-1)}}\n'
            (output/'critic.py').write_text(body);write_json(output/'evaluation_spec.json',norm_spec())
            return {}
    agent=Agent();settings=resolve_method({});runner=FastRunner(settings)
    manager=CriticManager(tmp_path/'critics',settings,runner,[1,2,3,4],publish,workspace,agent,Journal(tmp_path/'journal'))
    budget=Budget(tmp_path/'budget.json',{'critic':3})
    old=manager.prepare('first',view,data,budget)
    assert old['calibrated']
    evidence=[{'case_id':'c1','inputs':data['cases'][0]['inputs'],'candidate_output':13,
               'candidate':{'status':'unknown','error':'candidate blind spot'},'baseline_success':True},
              {'case_id':'c2','candidate_output':99,'candidate':{'error':'CALIBRATION_SECRET'}}]
    new=manager.prepare('repair',view,data,budget,revise=True,revision_evidence=evidence)
    assert new['code_sha256']!=old['code_sha256'] and new['checks']['usable']
    assert new['revision_case_ids']==['c1'] and new['verified_repair_promoted'] and new['calibrated']
    assert runner.assess(new['source'],data['cases'][0],13)['metrics']['norm_error']==12


def test_probe_recalibration_keeps_full_training_provenance_outside_bounded_sample(tmp_path):
    _,base,_=bundles(tmp_path);view=tool_view(base,'t','t001');data=dataset(view)
    workspace=tmp_path/'critic_workspace'
    for name in ['inputs','outputs']:(workspace/name).mkdir(parents=True)
    def publish(workspace,name,value,*,text=False):
        p=workspace/'inputs'/name;p.write_text(value if text else json.dumps(value));return 'inputs/'+name
    class Agent:
        calls=0
        def run(self,stage,template,facts):
            self.calls+=1
            training=read_json(workspace/facts['training_archive'])
            spec=norm_spec();spec['checks'][0]['evidence_refs']=[c['id'] for c in training['cases']]
            output=workspace/facts['output']
            (output/'critic.py').write_text('def assess(inputs, output, context):\n return {"status":"pass","probability_success":float(output<=2),"metrics":{"norm_error":abs(float(output)-1)}}\n')
            write_json(output/'evaluation_spec.json',spec)
            return {}
    agent=Agent();settings=resolve_method({});runner=FastRunner(settings)
    manager=CriticManager(tmp_path/'critics',settings,runner,[1,2,3,4],publish,workspace,agent,Journal(tmp_path/'journal'))
    budget=Budget(tmp_path/'budget.json',{'critic':3})
    old=manager.prepare('first',view,data,budget)
    assert old['checks']['usable'] and 'c3' in old['evaluation_spec']['checks'][0]['evidence_refs']
    # The diagnostic sample remains bounded even with group-balanced sampling.
    for i in range(12):
        cid,eid=f'probe{i}',f'aaa_probe{i:02d}'
        data['cases'].append(data['cases'][0] | {'id':cid,'execution_id':eid})
        data['executions'].append(data['executions'][0] | {'id':eid,'case_ids':[cid]})
    from policies.ours.critic import split_archive,diagnostic_archive
    from policies.ours.evidence import scoped_archive
    scoped=scoped_archive(data,view,limit=settings['max_cases'])
    training,_=split_archive(scoped['cases'],scoped['executions'],[1,2,3,4])
    sample=diagnostic_archive(training,[])
    assert 'probe11' not in {c['id'] for c in sample['cases']}
    revised=manager.prepare('probe',view,data,budget,generate=False)
    assert agent.calls==1 and revised['code_sha256']==old['code_sha256']
    assert revised['checks']['usable'] and revised['checks']['verified_metrics']==['norm_error']
    assert revised['calibration_id']!=old['calibration_id']
    invalid=json.loads(json.dumps(old['evaluation_spec']));invalid['checks'][0]['evidence_refs']=['c2']
    with pytest.raises(ValueError,match='training only'):
        inspect_critic(revised['source'],invalid,sample,runner,training_ids={c['id'] for c in training['cases']})


@pytest.mark.parametrize('mode,a,b',[
    ('numeric',np.array([1.,2.]),np.array([1.+1e-9,2.])),
    ('quaternion',np.array([1.,0.,0.,0.]),np.array([-1.,0.,0.,0.])),
    ('unsigned_axis',np.array([0.,1.,0.]),np.array([0.,-1.,0.])),
    ('pointcloud',np.array([[0.,0.,0.],[1.,1.,1.]]),np.array([[1.,1.,1.],[0.,0.,0.]]))])
def test_reference_equivalence_respects_declared_representations(mode,a,b):
    assert equivalent(encode(a),encode(b),{'replay_comparison':{'mode':mode}})
    assert not equivalent(encode(a),encode(b+10),{'replay_comparison':{'mode':mode}})


def test_point_cloud_duplicate_multiplicity_is_not_lost():
    p=np.array([0.,0.,0.]);q=np.array([1.,1.,1.])
    assert not equivalent(encode(np.array([p,p,q])),encode(np.array([p,q,q])),{'replay_comparison':{'mode':'pointcloud'}})


def test_orchestration_only_source_can_report_an_objective_empty_inventory(tmp_path):
    workspace=tmp_path/'actor'
    for n in ['inputs','outputs','evidence']:(workspace/n).mkdir(parents=True)
    source=workspace/'outputs/base';package(source,0)
    (source/'policy.py').write_text('move_robot()\nRESULT = False\n')
    base=seal_bundle(source,tmp_path/'bundle',resolve_method({}))
    data={'cases':[],'executions':[{'id':'execution','seed':1}]}
    catalogue=inventory(base,'t',data)
    assert catalogue['entries']==[]
    assert validate_discovery({'tool_candidates':[],'tool_targets':[]},catalogue,data)==[]
    state=InnerObligation(tmp_path/'obligation.json',base['version'],1,True).finish(
        {},[{'inventory_id':catalogue['inventory_id'],'reason':'no computational source'}])
    assert state['status']=='blocked' and state['actor_attempts']==0


def test_region_extraction_rejects_corrupt_caller_bindings(tmp_path):
    workspace=tmp_path/'actor'
    for n in ['inputs','outputs','evidence']:(workspace/n).mkdir(parents=True)
    source=workspace/'outputs/base';package(source,0)
    (source/'policy.py').write_text('FACTOR = 2\nx = observed_x()\ny = x * FACTOR\nconsume(y)\n')
    base=seal_bundle(source,tmp_path/'bundle',resolve_method({}))
    catalogue=inventory(base,'t',{'cases':[],'executions':[]})
    entry=next(e for e in catalogue['entries'] if e.get('kind')=='module')
    item={'candidate_id':'c','source_ref':entry['source_ref'],'tool_id':'t001','mode':'region',
          'line_range':[3,3],'input_names':['x'],'output_names':['y'],'result_name':'replayed'}
    candidate=workspace/'outputs/extracted';stage_bundle(base,candidate)
    (candidate/'tools').mkdir();(candidate/'contracts').mkdir()
    (candidate/'tools/t001.py').write_text(reference_source((source/'policy.py').read_text(),entry,item))
    write_json(candidate/'registry.json',{'tools':{'t001':{'name':'scale',
        'origin':'source:'+fingerprint([base['version'],entry['source_ref'],[3,3]]),'call_sites':['scale']}}})
    write_json(candidate/'extraction.json',[item])
    plan={'tool_candidates':[{'candidate_id':'c','source_ref':entry['source_ref'],'disposition':'extract'}]}
    adapter='from runtime import call_tool\nx = observed_x()\nreplayed = call_tool("t001", {"x":x}, call_site_id="scale")\ny = replayed["y"]\nconsume(y)\n'
    (candidate/'policy.py').write_text(adapter)
    assert 't001' in verify_extractions(base,candidate,catalogue,plan,tmp_path/'references')
    (candidate/'policy.py').write_text(adapter.replace('{"x":x}','{"x":x + 1}'))
    with pytest.raises(ValueError,match='input and output bindings'):
        verify_extractions(base,candidate,catalogue,plan,tmp_path/'bad_references')


def test_scene_sampling_keeps_complete_calls_and_original_unknown_denominators(tmp_path):
    import copy
    from policies.ours.evidence import scoped_archive
    _,base,_=bundles(tmp_path);view=tool_view(base,'t','t001');data=dataset(view)
    first=data['cases'][0]
    for i in range(3):
        call=copy.deepcopy(first);call['id']=f'extra{i}'
        data['cases'].append(call);data['executions'][0]['case_ids'].append(call['id'])
    data['executions'][0]['capture']['tools']['t001']['total']=4
    sampled=scoped_archive(data,view,limit=2)
    assert len(sampled['executions'])==4 and len(sampled['cases'])==2
    assert {c['id'] for c in sampled['cases']}=={'c2','c3'}
    assert sampled['executions'][0]['target_total']==4
    assert sampled['executions'][0]['case_ids']==['c1','extra0','extra1','extra2']


def test_repeated_probe_cases_cannot_starve_other_seed_groups(tmp_path):
    from policies.ours.evidence import scoped_archive
    _, base, _ = bundles(tmp_path)
    view = tool_view(base, 't', 't001')
    data = dataset(view)
    for i in range(20):
        case = data['cases'][0] | {'id': f'a_probe_{i}', 'execution_id': f'a_probe_{i}'}
        data['cases'].append(case)
        data['executions'].append(data['executions'][0] | {
            'id': case['execution_id'], 'case_ids': [case['id']]})
    sampled = scoped_archive(data, view, limit=4)
    assert {c['seed'] for c in sampled['cases']} == {1, 2, 3, 4}
    assert len(sampled['executions']) == 24


def test_scene_aggregator_nondeterminism_cannot_receive_calibrated_trust(tmp_path):
    from policies.ours.critic_checks import inspect_critic
    _, base, _ = bundles(tmp_path)
    data = dataset(tool_view(base, 't', 't001'))
    source = tmp_path / 'critic.py'
    source.write_text('def assess(inputs, output, context):\n'
                      ' return {"status":"pass","probability_success":float(output<=2),"metrics":{}}\n')
    class UnstableRunner(FastRunner):
        counter = 0
        def call(self, source, request):
            if request['mode'] == 'aggregate':
                self.counter += 1
                return {'status': 'ok', 'probability': (self.counter % 2) / 2}
            return super().call(source, request)
    runner = UnstableRunner(resolve_method({}))
    checks = inspect_critic(source, evaluator_spec(), data, runner)
    assert not checks['usable']
    assert any(e['reason'] == 'non-deterministic scene aggregation' for e in checks['errors'])
    assert len(checks['aggregation_checks']) == 2


def test_critic_checks_representation_equivalence_against_independent_formula(tmp_path):
    _,base,_=bundles(tmp_path);data=dataset(tool_view(base,'t','t001'))
    data['cases'][0]['output']=encode(np.array([1.,0.,0.,0.]))
    data['cases']=data['cases'][:1]
    spec=norm_spec()|{'equivalences':[{'transform':'quaternion_sign','path':[],'metrics':['norm_error']}]}
    code=tmp_path/'critic.py'
    code.write_text('import numpy as np\ndef assess(inputs, output, context):\n return {"status":"pass","probability_success":None,"metrics":{"norm_error":abs(float(np.linalg.norm(output))-1)}}\n')
    checks=inspect_critic(code,spec,data,FastRunner(resolve_method({})))
    assert checks['usable'] and checks['verified_metrics']==['norm_error']
    assert any(c['kind']=='quaternion_sign' and c['passed'] for c in checks['checks'])
    code.write_text(code.read_text().replace('abs(float(np.linalg.norm(output))-1)', 'abs(float(np.linalg.norm(output))-1) + float(output[0]<0)'))
    checks=inspect_critic(code,spec,data,FastRunner(resolve_method({})))
    assert not checks['usable']


def test_descriptive_critic_metadata_cannot_bypass_numeric_checks(tmp_path):
    _,base,_=bundles(tmp_path);data=dataset(tool_view(base,'t','t001'))
    spec=norm_spec()|{'supported_call_shape':{'output':'scalar'},'scope':'training numerical values',
                     'gating':{'pass':'always'},'local_cre_max':1.0}
    code=tmp_path/'critic.py';code.write_text('def assess(inputs, output, context):\n return {"status":"pass","probability_success":None,"metrics":{"norm_error":0}}\n')
    checks=inspect_critic(code,spec,data,FastRunner(resolve_method({})))
    assert not checks['usable'] and not checks['verified_metrics']


def test_tool_actor_receives_actual_critic_delivery_error(tmp_path):
    from .test_integration import run_fixture
    class Agent(FixtureAgent):
        failures_seen=0
        def run(self,stage,template,facts):
            if self.role=='critic':
                output=self.workspace/facts['output']
                (output/'critic.py').write_text('def assess(inputs, output, context): return {"status":"unknown"}\n')
                write_json(output/'evaluation_spec.json',evaluator_spec()|{'metrics':[]})
                return {}
            if facts.get('mode')=='inner_tool':
                feedback=read_json(self.workspace/facts['feedback'])
                assert feedback['critic']['generation_error']
                diagnostics=read_json(self.workspace/feedback['critic']['diagnostics'])
                assert diagnostics['generation_error']==feedback['critic']['generation_error']
                self.failures_seen+=1
            return super().run(stage,template,facts)
    run_fixture(tmp_path,agent=Agent,settings={'outer_rounds':1,'max_tools_per_outer':1,'tool_candidates_per_outer':1})


def test_invalid_actor_attempts_are_not_valid_evolutions_and_cannot_mask_ready_tools(tmp_path):
    obligation=InnerObligation(tmp_path/'obligation.json','S',1,True)
    sessions={'t001':{'status':'no_improvement','submissions':[{'status':'invalid'}],
                     'candidate_versions':['runtime_invalid'], 'valid_replay_candidate_count':0}}
    state=obligation.finish(sessions,[],eligible_targets=['t001'])
    assert state['actor_attempts']==1 and state['valid_changed_sessions']==0
    with pytest.raises(ValueError,match='cannot hide'):
        obligation.finish({'t002':{'status':'deferred','submissions':[]}},[{'reason':'t002 missing calls'}],eligible_targets=['t001'])


def test_outer_prompt_projects_latest_baseline_without_trimming_replay_archive():
    from policies.ours.evidence import latest_archive
    data={'executions':[
        {'id':'old','group':'s1','version':'baseline','case_ids':['c1']},
        {'id':'new','group':'s1','version':'baseline','case_ids':['c2']},
        {'id':'alternative','group':'s1','version':'candidate','case_ids':['c3']},
        {'id':'second','group':'s2','version':'baseline','case_ids':['c4']}],
        'cases':[{'id':f'c{i}'} for i in range(1,5)]}
    projected=latest_archive(data,'baseline')
    assert [e['id'] for e in projected['executions']]==['new','second']
    assert [c['id'] for c in projected['cases']]==['c2','c4']
    assert len(data['executions'])==len(data['cases'])==4


def test_service_function_hint_cannot_veto_its_pure_region(tmp_path):
    workspace,base,_=bundles(tmp_path)
    source=workspace/'outputs/mixed';stage_bundle(base,source)
    with (source/'policy.py').open('a') as f:
        f.write('def navigation():\n    x = observe_robot()\n    y = x * 2\n    return y\n')
    mixed=seal_bundle(source,tmp_path/'bundles/mixed',resolve_method({}),parent=base)
    data=dataset(tool_view(mixed,'t','t001'))
    for e in data['executions']:e['version']=mixed['version']
    catalogue=inventory(mixed,'t',data)
    entry=next(e for e in catalogue['entries'] if e['name']=='navigation')
    assert not entry['eligible_hint'] and entry['extraction_issue']
    candidates=reviews(catalogue,data,'not_relevant')
    chosen=next(c for c in candidates if c['source_ref']==entry['source_ref'])
    chosen['disposition']='extract'
    line=entry['line_range'][0]+2
    chosen['extraction']={'mode':'region','line_range':[line,line],'input_names':['x'],'output_names':['y']}
    plan={'tool_candidates':candidates,'tool_targets':[]}
    assert validate_discovery(plan,catalogue,data,source=(source/'policy.py').read_text())==[chosen]
    reference=reference_source((source/'policy.py').read_text(),entry,{
        'mode':'region','line_range':[line,line],'input_names':['x'],'output_names':['y']})
    assert 'y = x * 2' in reference
    chosen.pop('extraction')
    with pytest.raises(ValueError,match='cannot extract the whole function'):
        validate_discovery(plan,catalogue,data,source=(source/'policy.py').read_text())
    chosen['extraction']={'mode':'region','line_range':[line-1,line],'input_names':[],'output_names':['y']}
    with pytest.raises(ValueError,match='uncaptured dependencies.*observe_robot'):
        validate_discovery(plan,catalogue,data,source=(source/'policy.py').read_text())


def test_invalid_review_identifies_candidate_and_exact_bad_reference(tmp_path):
    _,base,_=bundles(tmp_path);data=dataset(tool_view(base,'t','t001'))
    catalogue=inventory(base,'t',data)
    candidates=reviews(catalogue,data,'not_relevant')
    candidates[0]['evidence_refs']=['truncated-reference']
    with pytest.raises(ValueError,match='candidate 0 .*invalid evidence_refs.*truncated-reference'):
        validate_discovery({'tool_candidates':candidates,'tool_targets':[]},catalogue,data)


def test_invalid_outer_plan_is_preserved_for_bounded_preparation_repair(tmp_path):
    workspace,base,_=bundles(tmp_path);data=dataset(tool_view(base,'t','t001'))
    catalogue=inventory(base,'t',data)
    raw={'policy_issue':None,'tool_candidates':reviews(catalogue,data,'not_relevant'),
         'tool_targets':[{'tool_id':'t001','hypothesis':'wrong schema field','evidence_refs':['c1']}]}
    campaign=OursCampaign.__new__(OursCampaign);campaign.settings=resolve_method({});campaign.seeds={'development':[1,2,3,4]}
    class Ledger:
        def history(self):return []
    ctx={'workspace':workspace,'task':{'task_id':'t'},'archive':data,'ledger':Ledger()}
    def model(ctx,stage,*args):
        write_json(workspace/'outputs'/stage/'plan.json',raw)
        return {'status':'complete'}
    campaign._model=model
    plan=campaign._plan(ctx,1,base,None,[])
    assert plan['discovery_error']=='target requires failure_hypothesis'
    assert plan['tool_candidates']==raw['tool_candidates']
    assert plan['tool_targets']==raw['tool_targets']


def test_latest_public_execution_evidence_exposes_real_api_return_without_private_files(tmp_path):
    from policies.ours.evidence import public_execution_view
    workspace=tmp_path/'workspace';public=workspace/'evidence/current/trial';public.mkdir(parents=True)
    rows=[{'step':i,'function':'earlier','result':{'points':[[1,2,3]]*100}} for i in range(8)]
    rows.append({'step':8,'function':'get_robot_position','args':{},'duration_ms':25.1,
                 'result':{'result':[[1,2,3],[0,0,0,1],0]}})
    write_json(public/'trace.json',rows);(public/'private_predicate.json').write_text('PRIVATE_SECRET')
    execution={'id':'e','seed':1,'success':False,'execution_success':False,'public_evidence_dir':'evidence/current/trial'}
    view=public_execution_view(workspace,execution,max_bytes=100_000)
    assert len(view['last_api_calls'])==3 and view['last_api_calls'][-1]['function']=='get_robot_position'
    assert view['last_api_calls'][-1]['result']['result'][0]==[1,2,3]
    assert view['public_paths']['trace']=='evidence/current/trial/trace.json'
    assert len(json.dumps(view))<3000 and 'PRIVATE_SECRET' not in json.dumps(view)
    with pytest.raises(ValueError,match='published public tree'):
        public_execution_view(workspace,execution | {'public_evidence_dir':'../private'},max_bytes=100_000)


def test_archive_publishes_latest_trace_index_even_when_candidate_label_differs(tmp_path):
    workspace,base,_=bundles(tmp_path);root=tmp_path/'task'
    relative=Path('stage/branch_alias/seed_01/trial')
    artifact=root/'executions'/relative;artifact.mkdir(parents=True)
    public=workspace/'evidence'/relative;public.mkdir(parents=True)
    write_json(public/'trace.json',[{'step':1,'function':'get_robot_position','result':{'result':[[1,2,3]]}}])
    trial={'instance_id':1,'artifact_dir':str(artifact),'task_completed':False,
           'execution_success':False,'status':'complete','reward':0}
    summary={'candidates':[{'candidate':'branch_alias','code_sha256':'sha','trials':[trial]}]}
    campaign=OursCampaign.__new__(OursCampaign);campaign.settings=resolve_method({});campaign.seeds={'development':[1,2,3,4]}
    archive=campaign._archive({'task_id':'t'},root,workspace,summary,{'branch_alias':base})
    assert archive['executions'][0]['public_evidence_dir']==str(Path('evidence')/relative)
    feedback=campaign._outer_evidence({'workspace':workspace,'archive':archive},base,'next')
    calls=feedback['development_execution_evidence'][0]['last_api_calls']
    assert calls[-1]['function']=='get_robot_position'


def test_public_api_array_location_is_bounded_and_does_not_invent_tuple_values(tmp_path):
    from policies.ours.evidence import public_execution_view
    workspace=tmp_path/'workspace';public=workspace/'evidence/current/oracle/run/trial'
    public.mkdir(parents=True)
    write_json(public/'trace.json',[{'function':'get_object_pose','result':{'result_type':'tuple'}}])
    api=public.parent/'agent_evidence';api.mkdir()
    (api/'evidence-index.jsonl').write_text('{"manifest":"operations/get_object_pose_000001/manifest.json"}\n')
    # Even large recorded arrays must be located, not printed into model context.
    (api/'large.npy').write_bytes(b'UNREAD_ARRAY_PAYLOAD'*100000)
    execution={'id':'e','seed':1,'success':False,'public_evidence_dir':str(public.relative_to(workspace))}
    view=public_execution_view(workspace,execution,max_bytes=100_000)
    assert view['public_paths']['api_evidence_index'].endswith('agent_evidence/evidence-index.jsonl')
    assert view['public_api_artifacts']['root']==str(api.relative_to(workspace))
    assert view['last_api_calls'][0]['result']=={'result_type':'tuple'}
    assert 'UNREAD_ARRAY_PAYLOAD' not in json.dumps(view) and len(json.dumps(view))<1500
    private=tmp_path/'private';private.mkdir();(private/'index').write_text('PRIVATE_SECRET')
    (api/'evidence-index.jsonl').unlink();(api/'evidence-index.jsonl').symlink_to(private/'index')
    hidden=public_execution_view(workspace,execution,max_bytes=100_000)
    assert 'api_evidence_index' not in hidden['public_paths'] and 'public_api_artifacts' not in hidden


def test_registered_dispatcher_cannot_be_extracted_as_a_second_identity(tmp_path):
    workspace,base,_=bundles(tmp_path)
    source=workspace/'outputs/alias';stage_bundle(base,source)
    with (source/'policy.py').open('a') as f:
        f.write('def alias(*args, **kwargs):\n    from runtime import call_tool\n    return call_tool("t001", {"args":args,"kwargs":kwargs}, call_site_id="main")\n')
    alias=seal_bundle(source,tmp_path/'bundles/alias',resolve_method({}),parent=base)
    data=dataset(tool_view(alias,'t','t001'));catalogue=inventory(alias,'t',data)
    entry=next(e for e in catalogue['entries'] if e['name']=='alias')
    assert entry['registered_dispatcher']=='t001' and not entry['eligible_hint']
    candidates=reviews(catalogue,data,'not_relevant')
    next(c for c in candidates if c['source_ref']==entry['source_ref'])['disposition']='extract'
    with pytest.raises(ValueError,match='existing tool identity'):
        validate_discovery({'tool_candidates':candidates,'tool_targets':[]},catalogue,data)


def test_all_geometry_roles_receive_the_same_public_decoder(tmp_path):
    from robolab.benchmark.unified import resolve, ROOT
    config=resolve(ROOT/'configs/benchmark/default.yaml','ours',tasks=['task_01_banana_plate'])
    campaign=OursCampaign(config,tmp_path/'ours')
    task=config['selected_tasks'][0]
    expected=Path('policies/ours/runtime.py').read_text()
    for role in ['actor','tool_t001','critic_t001']:
        workspace=campaign.workspace(task,role)
        assert (workspace/'inputs/replay_codec.py').read_text()==expected


def test_open3d_numerical_helper_can_be_extracted_and_replayed(tmp_path):
    from policies.ours.bootstrap import extract
    source='import open3d as o3d\ndef volume(points):\n    cloud = o3d.geometry.PointCloud()\n    cloud.points = o3d.utility.Vector3dVector(points)\n    return float(cloud.get_axis_aligned_bounding_box().volume())\n'
    code=tmp_path/'tool.py';code.write_text(extract(source,'volume')[1])
    points=np.array([[x,y,z] for x in [0.,1.] for y in [0.,1.] for z in [0.,1.]])
    result=OfflineRunner(resolve_method({})).tool(code,{'inputs':encode({'args':(points,),'kwargs':{}})})
    assert result['status']=='ok' and result['output']==1.0


def test_routing_repair_uses_existing_policy_budget_and_selects_available_tool(tmp_path):
    workspace,base,_=bundles(tmp_path);data=dataset(tool_view(base,'t','t001'))
    for case in data['cases']:
        case['privileged_status'] = 'captured'
    settings=resolve_method({})
    campaign=OursCampaign({'ours':settings,'seeds':{'development':[1,2,3,4]},'selected_tasks':[]},tmp_path/'root',agent_type=FixtureAgent)
    ctx={'root':tmp_path/'task','task':{'task_id':'t'},'workspace':workspace,'archive':data,
         'reference_validation':{},'journal':Journal(tmp_path/'journal'),
         'actor':FixtureAgent({},tmp_path/'agent',workspace,'actor')}
    from policies.ours.ledger import ToolEvolutionLedger
    ctx['ledger']=ToolEvolutionLedger(tmp_path/'ledger')
    budget=Budget(tmp_path/'budget.json',{'policy':1})
    revised=campaign._ensure_actionable_targets(ctx,base,{'tool_targets':[]},1,budget)
    assert any(t['tool_id']=='t001' for t in revised['tool_targets'])
    assert budget.remaining('policy')==0
    with pytest.raises(ValueError,match='within policy budget'):
        campaign._ensure_actionable_targets(ctx,base,{'tool_targets':[]},2,budget)


def test_required_routing_checks_the_actual_reduced_tool_slots(tmp_path):
    from policies.ours.ledger import ToolEvolutionLedger
    _, base, _ = bundles(tmp_path)
    data = dataset(tool_view(base, 't', 't001'))
    for case in data['cases']:
        case['privileged_status'] = 'captured'
    campaign = object.__new__(OursCampaign)
    campaign.settings = resolve_method({'tool_candidates_per_outer': 1})
    campaign.seeds = {'development': [1, 2, 3, 4]}
    ctx = {'task': {'task_id': 't'}, 'archive': data, 'reference_validation': {},
           'ledger': ToolEvolutionLedger(tmp_path / 'ledger')}
    plan = {'tool_targets': [{'tool_id': 't002', 'priority': 0},
                             {'tool_id': 't001', 'priority': 1}]}
    budget = Budget(tmp_path / 'budget.json', {'policy': 0})
    # An isolated offline direction needs its own actual input records;
    # an uncalled higher-priority sibling cannot occupy the only slot.
    assert campaign._ensure_actionable_targets(ctx, base, plan, 1, budget) == plan
    chosen, deferred = admit(plan['tool_targets'], base['registry'], 1,
                             eligible=ctx['eligible_tool_ids'])
    assert [t['tool_id'] for t in chosen] == ['t001'] and len(chosen) == 1
    assert [t['tool_id'] for t in deferred] == ['t002']
    # The historical critic protocol keeps its existing admission semantics.
    campaign.settings['inner_mode'] = 'critic'
    with pytest.raises(ValueError, match='within policy budget'):
        campaign._ensure_actionable_targets(ctx, base, plan, 1, budget)


def test_controller_discovers_extracts_and_evolves_unregistered_source(tmp_path):
    """No target is supplied to the campaign; the test actor reads its inventory."""
    import ast
    from .test_integration import run_fixture
    from .helpers import FixtureExecutor
    class Agent(FixtureAgent):
        def run(self,stage,template,facts):
            output=self.workspace/facts['output']
            if template=='initial.md':
                package(output,1)
                with (output/'policy.py').open('a') as f:
                    f.write('def measured_adjustment(x):\n    return x + 5\nRESULT = measured_adjustment(observed_x())\n')
                self.calls.append((self.role,stage));return {}
            if template=='outer.md':
                feedback=read_json(self.workspace/facts['feedback'])
                catalogue=read_json(self.workspace/feedback['source_inventory'])
                entry=next(e for e in catalogue['entries'] if e.get('function_reference'))
                candidates=reviews(catalogue,feedback['development'],'not_relevant')
                chosen=next(c for c in candidates if c['source_ref']==entry['source_ref'])
                chosen.update(candidate_id='selected-computation',disposition='extract', optimization={
                    'input_names':['args','kwargs'], 'output_names':['output'],
                    'owned_decisions':['fixture observation adjustment'], 'preserved_semantics':'adjusted scalar',
                    'evaluation_targets':['numerical adjustment improvement']})
                write_json(output/'plan.json',{'policy_issue':None,'tool_targets':[],'tool_candidates':candidates})
                self.calls.append((self.role,stage));return {}
            if facts.get('mode')=='policy_prepare':
                feedback=read_json(self.workspace/facts['feedback']);catalogue=feedback['source_inventory']
                c=next(c for c in feedback['plan']['tool_candidates'] if c['disposition']=='extract')
                entry=next(e for e in catalogue['entries'] if e['source_ref']==c['source_ref'])
                registry=read_json(output/'registry.json');tid='t002'
                registry['tools'][tid]={'name':entry['name'],'origin':entry['function_origin'],'call_sites':['extracted']}
                write_json(output/'registry.json',registry)
                write_json(output/f'contracts/{tid}.json',{'name':entry['name'],'purpose':'adjust actual numerical observation','replayable':True})
                (output/f'tools/{tid}.py').write_text(entry['function_reference'])
                wrapper=f'def {entry["name"]}(*args, **kwargs):\n    from runtime import call_tool\n    return call_tool("{tid}", {{"args":args,"kwargs":kwargs}}, call_site_id="extracted")'
                p=output/'policy.py';p.write_text(p.read_text().replace(entry['source'],wrapper))
                write_json(output/'extraction.json',[{'candidate_id':c['candidate_id'],'source_ref':c['source_ref'],'tool_id':tid,'mode':'function'}])
                write_json(output/'plan.json',feedback['plan']|{'policy_issue':None,'tool_targets':[
                    {'tool_id':tid,'failure_hypothesis':c['failure_hypothesis'],'evidence_refs':c['evidence_refs'],'depends_on':[]}]})
                self.calls.append((self.role,stage));return {}
            if facts.get('mode')=='inner_tool':
                self.calls.append((self.role,stage))
                feedback=read_json(self.workspace/facts['feedback'])
                raw=read_json(self.workspace/feedback['case_data'])
                assert {c['tool_id'] for c in raw['cases']}=={facts['tool_id']}
                assert self.role=='tool_'+facts['tool_id'] and 'tool_t002' in str(self.workspace)
                p=output/f'tools/{facts["tool_id"]}.py';tree=ast.parse(p.read_text())
                helper=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name!='run')
                helper.body[0].value.right.value+=1
                p.write_text(ast.unparse(tree)+'\n')
                write_json(output/'proposal.json',{'hypothesis':'repair numerical offset','evidence_refs':[raw['cases'][0]['id']]})
                return {}
            return super().run(stage,template,facts)
    class Executor(FixtureExecutor):
        def evaluate(self,codes,seeds,output,phase,**kwargs):
            result=super().evaluate(codes,seeds,output,phase,**kwargs)
            for row in result['candidates']:
                if row['candidate']=='scene':continue
                bundle=read_json(Path(row['code_path']).parent/'bundle.json')
                if len(bundle['registry']['tools'])==1:
                    for trial in row['trials']:trial['reward']+=trial['instance_id']+5
                    row['reward_sum']=sum(t['reward'] for t in row['trials'])
            write_json(output/'iter_summary.json',result);return result
    _,root,report=run_fixture(tmp_path,agent=Agent,executor=Executor,settings={'outer_rounds':1})
    round=report['history'][0]
    assert list(round['sessions'])==['t002']
    assert round['inner_obligation']['actor_attempts']==3
    assert round['inner_obligation']['replay_completed_sessions']==1
    task=root/'tasks/task_01_banana_plate'
    references=read_json(task/'extractions/outer_001_verification.json')
    assert references['t002']['status']=='verified' and references['t002']['cases']
    assert any(e['kind']=='actor' and e['tool_id']=='t002' for e in round['budget']['events'].values())
    session=round['sessions']['t002']
    assert session['complete_candidate_bundle_id'] and session['search_history']
    assert len(session['submissions'])==3
