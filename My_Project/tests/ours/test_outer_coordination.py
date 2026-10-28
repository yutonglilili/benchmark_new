"""Both outer editing phases, candidate cohorts and fresh-context verification."""
from pathlib import Path

import pytest
from policies.ours.artifacts import read_json, write_json
from policies.ours.campaign import OursCampaign
from policies.ours.config import resolve_method
from policies.ours.registry import tool_view
from policies.ours.evidence import scoped_archive
from robolab.benchmark.aspire_execution import summarize
from robolab.benchmark.unified import ROOT, resolve
from tests.ours.helpers import FastRunner
from tests.ours.batch_helpers import BatchAgent
from tests.ours.test_integration import run_fixture
from tests.ours.test_privileged_inner import FactExecutor

SETTINGS = {'inner_mode':'privileged','outer_flow':'coordinated','outer_rounds':1,
    'max_tools_per_outer':1,'tool_candidates_per_outer':1,'inner_rounds_per_direction':1,
    'inner_candidates_per_round':1,'inner_retained_candidates':1,'outer_candidate_count':1}


def candidate_id(outer=1, attempt=1, slot=1):
    return f'outer_{outer:03d}_integration_{attempt:03d}_candidate_{slot:03d}'


def test_automatic_integration_feedback_matches_final_coverage_check(tmp_path):
    from policies.ours.artifacts import stage_bundle
    from robolab.benchmark.deepseek_harness_agent import delivery_status
    _, root, report = run_fixture(tmp_path/'fixture', agent=EditingAgent,
                                  executor=FactExecutor, settings=SETTINGS)
    task = root/'tasks/task_03_banana_plate'
    actor = task/'actors/actor/workspace'
    feedback = read_json(actor/'inputs/outer_001_integration_batch_001_context.json')
    batch = read_json(actor/'outputs/outer_001_integration_batch_001/batch.json')
    workspace = tmp_path/'probe'
    output = workspace/'outputs/batch'
    stage_bundle(report['selected'], output/'c001')
    write_json(output/'batch.json', batch)
    spec = {'directory': 'outputs/batch', 'parent': feedback['parent'],
            'issues': feedback['issues'], 'prepared_parent': feedback['preparation_baseline'],
            'prepared_issue_ids': feedback['issues_reviewed_in_preparation'],
            'available_slots': feedback['available_slots'],
            'choices': {tid: [c['version'] for c in direction['candidates']]
                        for tid, direction in feedback['inner_directions'].items()}}
    assert delivery_status(workspace, ['outputs/batch/batch.json'], integration_check=spec)['complete']
    batch['candidates'][0]['integration']['tool_changes'] = {}
    write_json(output/'batch.json', batch)
    result = delivery_status(workspace, ['outputs/batch/batch.json'], integration_check=spec)
    assert not result['complete']
    assert "missing=['t001']" in result['problems'][0]['error']


def edit_batch(agent, facts, change):
    output = agent.workspace / facts['output']; batch = read_json(output / 'batch.json')
    for row in batch['candidates']:
        change(output / f'c{row["slot"]:03d}', row['integration'])
    write_json(output / 'batch.json', batch)


class EditingAgent(BatchAgent):
    events = []
    def run(self, stage, template, facts):
        self.events.append(stage)
        result = super().run(stage, template, facts)
        if facts.get('mode') == 'outer_batch':
            def edit(out, review):
                p = out/'policy.py'; p.write_text(p.read_text()+'\nOUTER_INTEGRATED = True\n')
            edit_batch(self, facts, edit)
        return result


def launch(tmp_path, agent, executor=FactExecutor, settings=None):
    cfg=resolve(ROOT/'configs/benchmark/default.yaml','ours',tasks=['task_03_banana_plate'],gpus=[[0]])
    cfg['ours']=resolve_method(SETTINGS | (settings or {})); root=tmp_path/'ours'
    controller=OursCampaign(cfg,root,agent_type=agent,executor_type=executor,offline_type=FastRunner)
    return controller,root


def test_new_default_and_explicit_legacy_configuration():
    assert resolve_method({})['outer_flow']=='coordinated'
    assert resolve_method({'inner_mode':'critic'})['outer_flow']=='legacy'
    with pytest.raises(ValueError,match='requires privileged'):
        resolve_method({'inner_mode':'critic','outer_flow':'coordinated'})
    for value in (0,3,True):
        with pytest.raises(ValueError): resolve_method({'outer_integration_submissions':value})


def test_both_outer_edits_surround_inner_and_final_code_is_tested(tmp_path):
    EditingAgent.events=[]
    _,root,report=run_fixture(tmp_path,agent=EditingAgent,executor=FactExecutor,settings=SETTINGS)
    row=report['history'][0]; events=EditingAgent.events
    assert events.index('outer_001_policy_001') < events.index('outer_001_t001_round_001_generate')
    assert events.index('outer_001_t001_round_001_select') < events.index('outer_001_integration_batch_001')
    assert row['retained']==candidate_id()==report['selected']['version']
    assert 'OUTER_INTEGRATED = True' in Path(report['selected']['files']['policy.py']).read_text()
    assert ' + 1' in Path(report['selected']['files']['tools/t001.py']).read_text()
    execution=row['outer_integration']['execution']
    assert execution['parent']==row['scaffold']
    assert execution['verification'][row['retained']]['tools']['t001']['rows']
    assert all({t['instance_id'] for t in r['trials']}=={1,2,3,4} for r in execution['native_results']['candidates'])
    assert report['mechanism_acceptance']['passed']


def test_undeclared_overwrite_of_delivered_tool_is_rejected_and_charged(tmp_path):
    class MissingReason(EditingAgent):
        def run(self,stage,template,facts):
            result=super().run(stage,template,facts)
            if stage=='outer_001_integration_batch_001':
                edit_batch(self,facts,lambda out,review: review.update(tool_changes={}))
            return result
    _,root,report=run_fixture(tmp_path,agent=MissingReason,executor=FactExecutor,settings=SETTINGS)
    rejected=read_json(root/'tasks/task_03_banana_plate/submissions'/f'{candidate_id()}.json')
    assert rejected['status']=='invalid' and 'undeclared overwrites' in rejected['error']
    assert "integration.tool_changes missing=['t001']" in rejected['error']
    assert 'relative to prepared scaffold' in rejected['error']
    assert report['selected']['version']==candidate_id(attempt=2)
    events=report['history'][0]['budget']['events'].values()
    assert sum(e['kind']=='integration' for e in events)==2
    assert sum(e['kind']=='integration_simulation' for e in events)==1


def test_outer_contract_change_gets_new_context_and_only_fresh_calls(tmp_path):
    class NewContract(EditingAgent):
        def run(self,stage,template,facts):
            result=super().run(stage,template,facts)
            if facts.get('mode')=='outer_batch':
                def edit(out,review):
                    p=out/'contracts/t001.json'; c=read_json(p);c['output_schema']['minimum']=0;write_json(p,c)
                    review['tool_changes']['t001']='Apply variant and nonnegative output contract.'
                edit_batch(self,facts,edit)
            return result
    _,root,report=run_fixture(tmp_path,agent=NewContract,executor=FactExecutor,settings=SETTINGS)
    row=report['history'][0];task=root/'tasks/task_03_banana_plate'
    old=read_json(task/'bundles'/row['scaffold']/'bundle.json');new=report['selected']
    assert tool_view(old,task.name,'t001')['contexts'] != tool_view(new,task.name,'t001')['contexts']
    archive=read_json(task/'archive.json');data=scoped_archive(archive,tool_view(new,task.name,'t001'),version=new['version'])
    assert data['cases'] and all(c['version']==new['version'] for c in data['cases'])


def boundary(agent,facts):
    context=read_json(agent.workspace/facts['feedback'])
    write_json(agent.workspace/facts['output']/'decision.json',{'action':'boundary_repair',
        'reason':'Caller stop decision is missing.','evidence':'Public caller computation.',
        'evidence_refs':context['allowed_evidence_refs'][:1], 'missing_inputs':[],
        'missing_output_control':['caller stop decision'],'required_source_region':'policy.py:2-2'})


def test_boundary_is_repaired_by_same_round_outer_agent(tmp_path):
    class Repair(EditingAgent):
        def run(self,stage,template,facts):
            if facts.get('mode')=='inner_batch': boundary(self,facts);return {}
            result=super().run(stage,template,facts)
            if facts.get('mode')=='outer_batch':
                context=read_json(self.workspace/facts['feedback'])
                def edit(out,review):
                    review.update(addressed_issue_ids=[i['issue_id'] for i in context['issues']],unresolved_issue_ids=[])
                edit_batch(self,facts,edit)
            return result
    _,_,report=run_fixture(tmp_path,agent=Repair,executor=FactExecutor,settings=SETTINGS)
    row=report['history'][0]
    assert row['sessions']['t001']['closure_status']=='boundary_failed'
    assert row['outer_integration']['review']['addressed_issue_ids'] and not row['pending_policy_repairs']
    assert row['outer_integration']['review']['changed_files']


def test_later_caller_only_round_still_has_both_outer_edits(tmp_path):
    class CallerOnly(EditingAgent):
        def run(self,stage,template,facts):
            result=super().run(stage,template,facts)
            out=self.workspace/facts['output']
            if stage=='outer_002_plan':
                plan=read_json(out/'plan.json');plan['tool_targets']=[]
                for item in plan['tool_candidates']:item['disposition']='not_relevant'
                plan['inner_decision']={'action':'outer_only','reason':'Repair program control.'}
                write_json(out/'plan.json',plan)
            if stage=='outer_002_policy_001':
                p=out/'policy.py';p.write_text(p.read_text()+'\nCALLER_CHANGED = True\n')
            return result
    _,_,report=run_fixture(tmp_path,agent=CallerOnly,executor=FactExecutor,settings=SETTINGS|{'outer_rounds':2})
    row=report['history'][1]
    assert row['sessions']=={} and row['inner_obligation']['status']=='not_requested'
    assert row['retained']==candidate_id(outer=2)


def test_inner_success_does_not_hide_regression_after_outer_integration(tmp_path):
    class Failed(FactExecutor):
        def evaluate(self,codes,seeds,output,phase,**kwargs):
            result=super().evaluate(codes,seeds,output,phase,**kwargs)
            for r in result['candidates']:
                for t in r['trials']:t['task_completed']=False
                r.update(summarize(r['trials'],seeds))
            write_json(output/'iter_summary.json',result);return result
    _,_,report=run_fixture(tmp_path,agent=EditingAgent,executor=Failed,settings=SETTINGS|{'outer_rounds':2})
    assert len(report['history'])==2 and report['history'][0]['stop_reason'] is None
    assert report['history'][1]['baseline']==candidate_id()


def test_resume_after_integration_keeps_completed_call_and_budget(tmp_path,monkeypatch):
    from policies.ours import multicandidate
    original=multicandidate.generate_and_execute; interrupted=[]
    def stop(*args,**kwargs):
        value=original(*args,**kwargs)
        if not interrupted:interrupted.append(True);raise InterruptedError('after persisted cohort')
        return value
    monkeypatch.setattr(multicandidate,'generate_and_execute',stop)
    EditingAgent.events=[];controller,root=launch(tmp_path,EditingAgent)
    assert controller.run()==1
    calls=list(EditingAgent.events)
    controller,_=launch(tmp_path,EditingAgent);assert controller.run()==0
    assert EditingAgent.events[:len(calls)]==calls
    assert all('_select_program_' in name for name in EditingAgent.events[len(calls):])
    before=list(EditingAgent.events); budget=(root/'tasks/task_03_banana_plate/rounds/001_budget.json').read_bytes()
    controller,_=launch(tmp_path,EditingAgent);assert controller.run()==0
    assert EditingAgent.events==before
    assert (root/'tasks/task_03_banana_plate/rounds/001_budget.json').read_bytes()==budget


def test_first_required_inner_cannot_be_skipped():
    from policies.ours.coordination import inner_decision
    with pytest.raises(ValueError,match='first required'):
        inner_decision({'tool_targets':[],'tool_candidates':[],'inner_decision':{'action':'outer_only','reason':'Skip'}},required=True)


def test_missing_new_calls_remain_unknown_instead_of_using_old_replay(tmp_path):
    class Missing(FactExecutor):
        def evaluate(self,codes,seeds,output,phase,**kwargs):
            result=super().evaluate(codes,seeds,output,phase,**kwargs)
            if phase=='ours_development' and output.name.endswith('_candidates_live'):
                for row in result['candidates']:
                    if 'integration_' not in row['candidate']:continue
                    for trial in row['trials']:
                        trace=self.task_tmp/Path(trial['program_workspace']).relative_to('/tmp')/'outputs/ours_trace'
                        for p in (trace/'calls/t001').glob('*.json'):p.unlink()
            return result
    _,_,report=run_fixture(tmp_path,agent=EditingAgent,executor=Missing,settings=SETTINGS)
    row=report['history'][0];v=row['outer_integration']['execution']['verification'][row['retained']]['tools']['t001']
    assert v['coverage']=='unknown_no_matching_calls' and v['rows']==[]


def test_pre_inner_outer_edit_can_remove_authored_150s_guard(tmp_path):
    class TimeGuard(EditingAgent):
        def run(self,stage,template,facts):
            result=super().run(stage,template,facts);out=self.workspace/facts['output']
            if template=='initial.md':
                p=out/'policy.py';p.write_text(p.read_text()+'\nMOTION_BUDGET_S = 150\n')
            if facts.get('mode')=='policy_prepare':
                p=out/'policy.py';limit=read_json(self.workspace/'inputs/execution-budget.json')['policy_wall_seconds']
                p.write_text(p.read_text().replace('MOTION_BUDGET_S = 150',f'MOTION_BUDGET_S = {limit}'))
            return result
    _,_,report=run_fixture(tmp_path,agent=TimeGuard,executor=FactExecutor,settings=SETTINGS)
    assert 'MOTION_BUDGET_S = 300' in Path(report['selected']['files']['policy.py']).read_text()


def test_invalid_integration_exhaustion_does_not_silently_deliver_inner_parent(tmp_path):
    class Bad(EditingAgent):
        def run(self,stage,template,facts):
            result=super().run(stage,template,facts)
            if facts.get('mode')=='outer_batch':edit_batch(self,facts,lambda out,r:r.update(tool_changes={}))
            return result
    controller,root=launch(tmp_path,Bad);assert controller.run()==1
    task=root/'tasks/task_03_banana_plate'
    assert not (task/'selected_result.json').exists() and not (task/'rounds/001.json').exists()
    assert len(read_json(task/'integration/001_failure.json')['failures'])==2


def test_changed_contract_must_match_actual_new_output_before_delivery(tmp_path):
    class Contract(EditingAgent):
        def run(self,stage,template,facts):
            result=super().run(stage,template,facts)
            if facts.get('mode')=='outer_batch':
                def edit(out,review):
                    if out.name=='c001':
                        p=out/'contracts/t001.json';c=read_json(p);c['output_schema']={'type':'dict','required':['decision']};write_json(p,c)
                        review['tool_changes']['t001']='Use variant and explicit decision-object contract.'
                edit_batch(self,facts,edit)
            return result
    _,_,report=run_fixture(tmp_path,agent=Contract,executor=FactExecutor,settings=SETTINGS|{
        'inner_candidates_per_round':2,'inner_retained_candidates':2,'outer_candidate_count':2})
    row=report['history'][0];execution=row['outer_integration']['execution']
    assert execution['verification'][candidate_id()]['hard_errors']
    assert row['retained']==candidate_id(slot=2)
    assert len(execution['native_results']['candidates'])==3


def test_failed_tool_call_is_not_mislabeled_as_missing_replay(tmp_path):
    class Broken(FactExecutor):
        def evaluate(self,codes,seeds,output,phase,**kwargs):
            result=super().evaluate(codes,seeds,output,phase,**kwargs)
            if phase=='ours_development' and output.name.endswith('_candidates_live'):
                for row in result['candidates']:
                    if row['candidate']!=candidate_id():continue
                    for trial in row['trials']:
                        trace=self.task_tmp/Path(trial['program_workspace']).relative_to('/tmp')/'outputs/ours_trace'
                        for p in (trace/'calls/t001').glob('*.json'):
                            c=read_json(p);c.update(tool_error='KeyError: missing input',output_replayable=False);c.pop('output',None);write_json(p,c)
            return result
    _,_,report=run_fixture(tmp_path,agent=EditingAgent,executor=Broken,settings=SETTINGS|{
        'inner_candidates_per_round':2,'inner_retained_candidates':2,'outer_candidate_count':2})
    row=report['history'][0]
    assert 'captured tool call failed' in str(row['outer_integration']['execution']['verification'][candidate_id()])
    assert row['retained']==candidate_id(slot=2)


def test_incomplete_native_cohort_cannot_be_delivered(tmp_path):
    class Incomplete(FactExecutor):
        def evaluate(self,codes,seeds,output,phase,**kwargs):
            r=super().evaluate(codes,seeds,output,phase,**kwargs)
            if output.name.endswith('_candidates_live'):r['candidates'][-1]['complete']=False
            return r
    controller,root=launch(tmp_path,EditingAgent,Incomplete);assert controller.run()==1
    assert not (root/'tasks/task_03_banana_plate/selected_result.json').exists()


def test_outer_integration_receives_no_inner_teacher_payload(tmp_path):
    class PublicOnly(EditingAgent):
        def run(self,stage,template,facts):
            if facts.get('mode') in {'outer_batch','outer_selection'}:
                def public(value):
                    if isinstance(value,dict):
                        assert not {'privileged','queries','privileged_snapshots'} & value.keys()
                        for v in value.values():public(v)
                    elif isinstance(value,list):
                        for v in value:public(v)
                public(read_json(self.workspace/facts['feedback']))
            return super().run(stage,template,facts)
    run_fixture(tmp_path,agent=PublicOnly,executor=FactExecutor,settings=SETTINGS)


@pytest.mark.parametrize('update_caller',[False,True])
def test_call_site_interface_change_requires_consistent_caller(tmp_path,update_caller):
    class CallSite(EditingAgent):
        def run(self,stage,template,facts):
            result=super().run(stage,template,facts)
            if stage=='outer_001_integration_batch_001':
                def edit(out,review):
                    p=out/'registry.json';r=read_json(p);r['tools']['t001']['call_sites']=['integrated_site'];write_json(p,r)
                    review['tool_changes']['t001']='Change variant and consumer call-site binding.'
                    if update_caller:
                        p=out/'policy.py';p.write_text(p.read_text().replace('call_tool("t001", {"x": 1}, call_site_id="main")','call_tool("t001", {"x": 1}, call_site_id="integrated_site")'))
                edit_batch(self,facts,edit)
            return result
    _,root,report=run_fixture(tmp_path,agent=CallSite,executor=FactExecutor,settings=SETTINGS)
    row=report['history'][0]
    assert row['retained']==candidate_id(attempt=1 if update_caller else 2)
    if update_caller:
        v=row['outer_integration']['execution']['verification'][row['retained']]['tools']['t001']
        assert set(v['contexts'])=={'integrated_site'} and v['rows']
    else:
        rejected=read_json(root/'tasks/task_03_banana_plate/submissions'/f'{candidate_id()}.json')
        assert 'unregistered tool/call-site binding' in rejected['error']


@pytest.mark.parametrize('repair_in_preparation',[False,True])
def test_unresolved_issues_survive_next_round_and_preparation_can_repair_them(tmp_path,repair_in_preparation):
    class Carry(BatchAgent):
        def run(self,stage,template,facts):
            if facts.get('mode')=='inner_batch' and stage.startswith('outer_001'):
                boundary(self,facts);return {}
            result=super().run(stage,template,facts);out=self.workspace/facts['output']
            if stage=='outer_002_policy_001' and repair_in_preparation:
                p=out/'policy.py';p.write_text(p.read_text()+'\nCALLER_STOP_REVIEWED = True\n')
            if facts.get('mode')=='outer_batch' and stage.startswith('outer_002'):
                context=read_json(self.workspace/facts['feedback']);assert context['issues']
                if repair_in_preparation:
                    edit_batch(self,facts,lambda out,r:r.update(
                        addressed_issue_ids=[i['issue_id'] for i in context['issues']],unresolved_issue_ids=[]))
            return result
    _,_,report=run_fixture(tmp_path,agent=Carry,executor=FactExecutor,settings=SETTINGS|{'outer_rounds':2})
    first,second=report['history'];assert first['pending_policy_repairs']
    if repair_in_preparation:assert not second['pending_policy_repairs']
