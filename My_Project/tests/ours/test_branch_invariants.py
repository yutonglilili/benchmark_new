import json
from pathlib import Path
import pytest
from policies.ours.config import resolve_method
from policies.ours.registry import tool_view, verify_lineage, fingerprint
from policies.ours.artifacts import seal_bundle, stage_bundle, verify_single_tool_diff, read_json
from policies.ours.scheduler import Budget, Journal, admit
from policies.ours.selection import promote, select_tool
from policies.ours.feedback import real_metrics
from policies.ours.evidence import scoped_archive
from policies.ours.critic import compare, split_archive, UNKNOWN_CRITIC
from policies.ours.runtime import encode, decode, configure, traced, finish
from robolab.benchmark.aspire_execution import write_json, digest, summarize
from .helpers import package, FastRunner, evaluator_spec


def bundles(tmp_path):
    workspace=tmp_path/'actor'
    for name in ('inputs','outputs','evidence'): (workspace/name).mkdir(parents=True)
    source=workspace/'outputs/base';package(source)
    base=seal_bundle(source,tmp_path/'bundles/base',resolve_method({}))
    target=workspace/'outputs/candidate';stage_bundle(base,target)
    (target/'tools/t001.py').write_text('def run(inputs): return inputs["x"] * 2\n')
    candidate=seal_bundle(target,tmp_path/'bundles/candidate',resolve_method({}),parent=base,target_tool='t001',scaffold_id='base')
    return workspace,base,candidate


def dataset(view, values=(1,2,3,4), *, offset=0, success=(1,2)):
    cases=[];executions=[]
    for seed in values:
        eid=f'execution{seed}'
        case={'id':f'c{seed}','execution_id':eid,'group':f't/seed{seed}','task_id':'t','seed':seed,
              'tool_id':view['tool_id'],'tool_version':view['version'],'context_id':view['contexts']['main'],
              'call_site_id':'main','spec':view['spec'],'version':'base',
              'inputs':encode({'x':seed}),'output':encode(seed+offset),'input_replayable':True,'output_replayable':True,
              'baseline_success':seed in success}
        cases.append(case)
        executions.append({'id':eid,'group':case['group'],'seed':seed,'success':seed in success,'version':'base',
            'case_ids':[case['id']],'capture_complete':True,'target_total':1,
            'capture':{'tools':{view['tool_id']:{'total':1}}},'tool_contexts':{view['tool_id']:view['contexts']}})
    return {'cases':cases,'executions':executions}


@pytest.mark.parametrize('field,value', [('outer_rounds',6),('max_tools_per_outer',4),('actor_submissions_per_tool',4),('combination_candidates_per_outer',1),('inner_rounds',3)])
def test_architecture_caps_and_old_keys_are_enforced(field,value):
    with pytest.raises(ValueError): resolve_method({field:value})
    assert resolve_method({'combination_candidates_per_outer':0})['combination_candidates_per_outer']==0


def test_context_excludes_target_version_but_includes_other_tools_policy_and_dependencies(tmp_path):
    workspace,base,candidate=bundles(tmp_path)
    assert tool_view(base,'t','t001')['contexts']==tool_view(candidate,'t','t001')['contexts']
    assert tool_view(base,'t','t002')['contexts']!=tool_view(candidate,'t','t002')['contexts']
    for key in ('policy.py','runtime.py','contracts/t001.json'):
        changed={**base,'hashes':base['hashes']|{key:'changed'}}
        assert tool_view(base,'t','t001')['contexts']!=tool_view(changed,'t','t001')['contexts']
    changed={**base,'dependencies':{'python':'other'}}
    assert tool_view(base,'t','t001')['contexts']!=tool_view(changed,'t','t001')['contexts']


@pytest.mark.parametrize('file', ['policy.py','registry.json','tools/t002.py','contracts/t001.json'])
def test_tool_branch_rejects_sibling_contract_policy_or_registry_edits(tmp_path,file):
    workspace,base,_=bundles(tmp_path)
    source=workspace/'outputs/bad';stage_bundle(base,source)
    with (source/file).open('a') as f:f.write('\n ')
    with pytest.raises(ValueError): verify_single_tool_diff(source,base,'t001')


def test_identity_rename_cannot_reset_budget_and_a_b_a_is_same_identity(tmp_path):
    old={'tools':{'t001':{'origin':'old','name':'A'}}}
    verify_lineage(old,{'tools':{'t001':{'origin':'old','name':'renamed'}}})
    with pytest.raises(ValueError):verify_lineage(old,{'tools':{'t004':{'origin':'old','name':'renamed'}}})
    budget=Budget(tmp_path/'budget.json',{'actor':3})
    for stage,tid in [('a1','t001'),('b1','t002'),('a2','t001'),('a3','t001')]:budget.reserve(stage,'actor',tid)
    restored=Budget(tmp_path/'budget.json',{'actor':3})
    assert restored.remaining('actor','t001')==0 and restored.remaining('actor','t002')==2
    restored.reserve('a1','actor','t001')
    with pytest.raises(ValueError): restored.reserve('a4','actor','t001')


def test_interrupted_model_attempt_consumes_budget_without_implicit_retry(tmp_path):
    budget=Budget(tmp_path/'budget.json',{'actor':3});journal=Journal(tmp_path/'stages')
    def interrupt():raise InterruptedError()
    with pytest.raises(InterruptedError):journal.model('first',{'input':1},interrupt,budget,'actor','t001')
    state=journal.model('first',{'input':1},lambda:pytest.fail('must not rerun'),budget,'actor','t001')
    assert state['status']=='interrupted' and state['usage_unknown']
    assert budget.remaining('actor','t001')==2
    with pytest.raises(ValueError):journal.model('first',{'input':2},lambda:None,budget,'actor','t001')


def test_capture_multi_tools_unique_names_total_and_truncation_are_explicit(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path);configure(max_calls=1)
    a=traced(lambda x:x,tool_id='t001',call_site_id='a')
    b=traced(lambda x:x,tool_id='t002',call_site_id='b')
    assert [a(1),b(2),a(3)]==[1,2,3];finish()
    summary=read_json(tmp_path/'outputs/ours_trace/summary.json')
    assert summary['total_calls']==3 and summary['complete']
    assert summary['tools']['t001']['captured']==1
    calls=[read_json(p) for p in (tmp_path/'outputs/ours_trace/calls').glob('*/*.json')]
    assert len({c['call_id'] for c in calls})==3
    assert sum(c['input_replayable'] for c in calls)==2
    assert any(c.get('recording_error')=='capture limit exceeded' for c in calls)


def test_scoped_projection_keeps_zero_call_executions_and_other_tools_do_not_invalidate(tmp_path):
    _,base,_=bundles(tmp_path);view=tool_view(base,'t','t001');data=dataset(view)
    data['cases'].append(data['cases'][0]|{'id':'other','tool_id':'t002'})
    data['executions'][0]['case_ids'].append('other')
    data['executions'].append(data['executions'][0]|{'id':'uncalled','group':'t/seed99','case_ids':[], 'capture':{'tools':{}}})
    scoped=scoped_archive(data,view,limit=64)
    assert len(scoped['executions'])==5
    assert all(c['tool_id']=='t001' for c in scoped['cases'])
    assert scoped['executions'][-1]['target_total']==0


def test_ece_cre_full_domain_unknown_and_covered_subset_are_separate(tmp_path):
    _,base,candidate=bundles(tmp_path);view=tool_view(base,'t','t001');data=dataset(view)
    critic=tmp_path/'critic.py';critic.write_text('def assess(inputs, output, context):\n    return {"status":"pass","probability_success": min(output/10,1),"metrics":{"reference":None}}\n')
    runner=FastRunner(resolve_method({})); new=tool_view(candidate,'t','t001')
    report=runner.evaluate(new,critic,data,calibrated=True,output=tmp_path/'complete.json',baseline=view)
    assert report['ece_pred']==pytest.approx(.35) and report['cre_pred']==0
    assert report['prediction_coverage']==1
    data['executions'][3]['capture_complete']=False
    report=runner.evaluate(new,critic,data,calibrated=True,output=tmp_path/'unknown.json',baseline=view)
    assert report['ece_pred'] is None and report['cre_pred']==0
    assert report['covered_subset']['ece_pred']==pytest.approx(.3)
    assert report['prediction_coverage']==.75 and report['scene_count']==4
    data['executions'][2]['case_ids']=[];data['executions'][2]['target_total']=0
    data['cases']=[c for c in data['cases'] if c['seed']!=3]
    report=runner.evaluate(new,critic,data,calibrated=True,output=tmp_path/'uncalled.json',baseline=view)
    assert report['scene_count']==4 and report['called_scenes']==3
    assert report['ece_pred'] is None


def test_baseline_nonreproducible_and_all_failure_metrics_stay_unknown(tmp_path):
    _,base,candidate=bundles(tmp_path);view=tool_view(base,'t','t001');data=dataset(view,offset=5,success=())
    critic=tmp_path/'critic.py';critic.write_text(UNKNOWN_CRITIC)
    report=FastRunner(resolve_method({})).evaluate(tool_view(candidate,'t','t001'),critic,data,
        calibrated=False,output=tmp_path/'unknown.json',baseline=view)
    assert report['reproducible_count']==0 and report['ece_pred'] is None and report['cre_pred'] is None
    assert all(r['reason']=='baseline output not reproducible' for r in report['rows'])


def test_captured_tool_exception_can_be_repaired_without_faking_baseline_output(tmp_path):
    _,base,candidate=bundles(tmp_path);view=tool_view(base,'t','t001');data=dataset(view)
    bad=tmp_path/'bad.py';bad.write_text('def run(inputs): raise ValueError("bad geometry")\n')
    view=view|{'source':str(bad),'version':digest(bad)}
    for case in data['cases']:
        case.pop('output');case.update(output_replayable=False,tool_error='ValueError: bad geometry')
    critic=tmp_path/'critic.py';critic.write_text(UNKNOWN_CRITIC)
    report=FastRunner(resolve_method({})).evaluate(tool_view(candidate,'t','t001'),critic,data,
        calibrated=False,output=tmp_path/'repaired.json',baseline=view)
    assert report['reproducible_count']==4 and report['tool_errors']==0
    assert report['ece_pred'] is None and report['cre_pred'] is None


def row(successes, reward=0):
    trials=[{'instance_id':i,'task_completed':i in successes,'execution_success':True,'status':'complete','reward':reward} for i in range(1,5)]
    return summarize(trials,[1,2,3,4])


def test_fixed_baseline_promotion_is_order_independent_and_real_metrics_use_scaffold():
    baseline=row({1});a=row({1,2});b=row({1,3,4})
    assert promote('base',{'base':baseline,'a':a,'b':b})=='b'
    assert promote('base',{'b':b,'a':a,'base':baseline})=='b'
    assert promote('base',{'base':baseline,'bad':row({2,3,4})})=='bad'
    metrics=real_metrics(row({1,2}),row({1,3,4}))
    assert metrics['ece_real']==1 and metrics['cre_real']==.5
    assert real_metrics(row(set()),a)['cre_real'] is None
    assert real_metrics(row({1,2,3,4}),a)['ece_real'] is None


def test_critic_split_keeps_all_tool_versions_of_a_seed_together(tmp_path):
    _,base,_=bundles(tmp_path);data=dataset(tool_view(base,'t','t001'))
    data['executions'].append(data['executions'][0]|{'id':'another_version'})
    train,calibration=split_archive(**data,development_seeds=[1,2,3,4])
    assert {e['seed'] for e in train['executions']}=={1,3}
    assert {e['seed'] for e in calibration['executions']}=={2,4}


def test_calibration_needs_diverse_independent_groups_and_beats_prior(tmp_path):
    _,base,_=bundles(tmp_path);data=dataset(tool_view(base,'t','t001'))
    old=tmp_path/'old.py';old.write_text(UNKNOWN_CRITIC)
    critic=tmp_path/'critic.py';critic.write_text('def assess(inputs, output, context):\n    return {"status":"pass","probability_success":float(output<=2)}\n')
    train,calibration=split_archive(**data,development_seeds=[1,2,3,4])
    runner=FastRunner(resolve_method({}));settings=resolve_method({})
    result=compare(old,critic,train,calibration,runner,settings)
    assert result['promote'] and result['after']['coverage']==1
    for e in train['executions']+calibration['executions']:e['success']=False
    assert not compare(old,critic,train,calibration,runner,settings)['promote']


def test_constant_scene_predictor_cannot_unlock_ece_cre_by_label_prior_shift(tmp_path):
    _, base, _ = bundles(tmp_path)
    data = dataset(tool_view(base, 't', 't001'), values=range(1, 9), success=(1, 2, 4, 6))
    train, calibration = split_archive(**data, development_seeds=list(range(1, 9)))
    critic = tmp_path / 'constant.py'
    critic.write_text('def assess(inputs, output, context):\n'
                      ' return {"status":"pass","probability_success":.75,"metrics":{}}\n')
    unknown = tmp_path / 'unknown.py'
    unknown.write_text(UNKNOWN_CRITIC)
    result = compare(unknown, critic, train, calibration,
                     FastRunner(resolve_method({})), resolve_method({}))
    assert result['calibration_eligible']
    assert result['after']['loss_with_abstention'] < result['constant_loss']
    assert not result['after']['discriminative'] and not result['promote']
    assert 'scene predictions missing or constant' in result['unsupported_reasons']['challenger']
    reused = compare(critic, critic, train, calibration,
                     FastRunner(resolve_method({})), resolve_method({}))
    assert not reused['current_supported']


def test_local_selection_never_converts_unknown_to_zero_or_ignores_hard_failures():
    common={'identity':{'critic':'c','calibration_id':'k','tool':'fixture-hash'},'context_id':'ctx','readiness':{'status':'ok'},
            'tool_errors':0,'hard_errors':0,'calibrated':True,'prediction_coverage':1.,
            'reproducible_count':4,'diagnostic_coverage':1.}
    reports={'regression':common|{'ece_pred':.9,'cre_pred':.1},
             'good':common|{'ece_pred':.1,'cre_pred':0.},
             'dominated':common|{'ece_pred':.05,'cre_pred':0.},
             'hard_fail':common|{'ece_pred':1.,'cre_pred':0.,'hard_errors':1}}
    proposals={v:{'hypothesis':'repair','evidence_refs':['real']} for v in reports}
    assert select_tool(reports,proposals,resolve_method({}))['selected']=='good'
    unknown=common|{'ece_pred':None,'cre_pred':None,'calibrated':False}
    selection=select_tool({'unknown':unknown},{'unknown':{'hypothesis':'repair','evidence_refs':['real']}},resolve_method({}))
    assert selection['status']=='exploration'
    assert select_tool({'unknown':unknown},{'unknown':{}},resolve_method({}))['status']=='no_improvement'
    with pytest.raises(ValueError): select_tool({'a':unknown,'b':unknown|{'context_id':'different'}},{},resolve_method({}))


def test_critic_pattern_reuse_is_executable_and_does_not_transfer_confidence(tmp_path):
    from policies.ours.patterns import PatternLibrary
    import numpy as np
    runner=FastRunner(resolve_method({})); library=PatternLibrary(tmp_path/'patterns')
    assert not library.applicable({'output_kind':'point_cloud'},runner)
    matches=library.applicable({'output_kind':'rigid_transform'},runner)
    assert len(matches)==1
    result=runner.assess(matches[0]['source'],{'inputs':encode(None)},encode(np.eye(4)))
    assert result['status']=='pass' and result['probability_success'] is None
    assert matches[0]['metadata']['provenance']['phase']=='training_only'


def test_wrong_call_site_and_upstream_dependencies_defer_without_new_ids():
    targets=[{'tool_id':'t001','depends_on':[]},{'tool_id':'t002','depends_on':['t001']},{'tool_id':'t001','depends_on':[]}]
    admitted,deferred=admit(targets,{'tools':{'t001':{},'t002':{}}},3)
    assert [t['tool_id'] for t in admitted]==['t001']
    assert deferred[0]['tool_id']=='t002'


def test_critic_code_reuse_does_not_carry_calibration_into_new_context(tmp_path):
    from policies.ours.critic import CriticManager
    workspace,base,_=bundles(tmp_path); view=tool_view(base,'t','t001'); data=dataset(view)
    cw=tmp_path/'critic_workspace'
    for name in ('inputs','outputs'):(cw/name).mkdir(parents=True)
    def publish(workspace,name,value,*,text=False):
        p=workspace/'inputs'/name
        if text:p.write_text(value)
        else:write_json(p,value)
        return 'inputs/'+name
    class Agent:
        count=0
        def run(self,stage,template,facts):
            self.count+=1
            training=read_json(cw/facts['training_archive'])
            assert {e['seed'] for e in training['executions']}=={1,3}
            (cw/facts['output']/'critic.py').write_text('def assess(inputs, output, context):\n    return {"status":"pass","probability_success":float(output<=2)}\n')
            write_json(cw/facts['output']/'evaluation_spec.json', evaluator_spec())
            return {}
    agent=Agent();settings=resolve_method({});runner=FastRunner(settings)
    manager=CriticManager(tmp_path/'critics',settings,runner,[1,2,3,4],publish,cw,agent,Journal(tmp_path/'journal'))
    budget=Budget(tmp_path/'budget.json',{'critic':3})
    calibrated=manager.prepare('supported',view,data,budget)
    assert calibrated['calibrated'] and agent.count==1
    changed=base|{'hashes':base['hashes']|{'policy.py':'new caller'}}
    new_view=tool_view(changed,'t','t001')
    unsupported=manager.prepare('new_context',new_view,data,budget)
    assert not unsupported['calibrated'] and unsupported['status']=='unsupported_context'
    assert unsupported['source']==calibrated['source'] and agent.count==1
    assert manager.prepare('supported',view,data,budget)==calibrated


def test_sufficient_reusable_diagnostic_does_not_regenerate_on_new_caller(tmp_path):
    from policies.ours.critic import CriticManager
    _,base,_=bundles(tmp_path);view=tool_view(base,'t','t001');data=dataset(view,success=())
    cw=tmp_path/'critic_workspace'
    for name in ('inputs','outputs'):(cw/name).mkdir(parents=True)
    def publish(workspace,name,value,*,text=False):
        p=workspace/'inputs'/name
        if text:p.write_text(value)
        else:write_json(p,value)
        return 'inputs/'+name
    class Agent:
        count=0
        def run(self,stage,template,facts):
            self.count+=1
            (cw/facts['output']/'critic.py').write_text('def assess(inputs, output, context):\n    return {"status":"pass","probability_success":None,"metrics":{"finite":True}}\n')
            write_json(cw/facts['output']/'evaluation_spec.json', evaluator_spec(['finite']))
            return {}
    agent=Agent();settings=resolve_method({});manager=CriticManager(tmp_path/'critics',settings,FastRunner(settings),[1,2,3,4],publish,cw,agent,Journal(tmp_path/'journal'))
    budget=Budget(tmp_path/'budget.json',{'critic':3})
    first=manager.prepare('initial',view,data,budget)
    assert agent.count==1 and first['status']=='diagnostic_only'
    new=tool_view(base|{'hashes':base['hashes']|{'policy.py':'new'}},'t','t001')
    data=dataset(new,success=())
    second=manager.prepare('changed_context',new,data,budget)
    assert agent.count==1 and not second['generation_attempted']
    assert second['source']==first['source'] and not second['calibrated']


@pytest.mark.parametrize('schema', ['invalid',[], {'type':'bogus'},{'shape':['many']},{'finite':1},{'maximum':float('nan')},{'properties':{'x':[]}}])
def test_generated_contract_errors_are_bounded_validation_failures(tmp_path,schema):
    from policies.ours.registry import validate_registry
    source=tmp_path/'package';package(source,1)
    spec=read_json(source/'contracts/t001.json')|{'output_schema':schema}
    write_json(source/'contracts/t001.json',spec)
    with pytest.raises(ValueError):validate_registry(source)


@pytest.mark.parametrize('target', [1,[],{'tool_id':[]},{'tool_id':'t001','priority':'high'},{'tool_id':'t001','depends_on':[{}]}])
def test_malformed_generated_targets_return_validation_errors(target):
    from policies.ours.routing import validate_plan
    with pytest.raises(ValueError):validate_plan({'tool_targets':[target]}, {'tools':{'t001':{}}}, set())


def test_nonreproducible_reference_allows_diagnostic_exploration_not_predicted_gain(tmp_path):
    _,base,candidate=bundles(tmp_path);view=tool_view(base,'t','t001');data=dataset(view,offset=5)
    critic=tmp_path/'critic.py';critic.write_text(UNKNOWN_CRITIC)
    settings=resolve_method({})
    report=FastRunner(settings).evaluate(tool_view(candidate,'t','t001'),critic,data,
        calibrated=False,output=tmp_path/'diagnostic.json',baseline=view)
    assert report['reproducible_count']==0 and report['candidate_valid_count']==4
    assert report['ece_pred'] is None and report['cre_pred'] is None
    selected=select_tool({'candidate':report},{'candidate':{'hypothesis':'remove uncaptured nondeterminism','evidence_refs':['c1']}},settings)
    assert selected['status']=='exploration'
    assert all('candidate_output' in r and r['baseline']['probability_success'] is None for r in report['rows'])
