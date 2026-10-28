"""Real controller/replay tests with deterministic model and robot fixtures."""
import json
from pathlib import Path

import pytest

from policies.ours.artifacts import read_json, write_json
from policies.ours.config import resolve_method
from policies.ours.inner.search import validate_batch, validate_selection
from tests.ours.helpers import FixtureAgent, FastRunner
from tests.ours.test_privileged_inner import FactExecutor
from tests.ours.test_integration import run_fixture


from tests.ours.batch_helpers import BatchAgent


SETTINGS = {'inner_mode': 'privileged', 'outer_flow': 'coordinated', 'outer_rounds': 1}


def test_three_directions_three_rounds_five_candidates_agent_keeps_three_and_nine_programs(tmp_path):
    BatchAgent.calls.clear()
    _, root, report = run_fixture(tmp_path, agent=BatchAgent, executor=FactExecutor, settings=SETTINGS)
    row = report['history'][0]
    assert len(row['sessions']) == 3
    for tid, session in row['sessions'].items():
        assert len(session['rounds']) == 3
        assert [len(r['new_candidates']) for r in session['rounds']] == [5, 5, 5]
        assert [len(r['pool']) for r in session['rounds']] == [5, 8, 8]
        assert len(session['complete_candidate_bundle_ids']) == 3
        assert session['complete_candidate_bundle_ids'] == session['rounds'][0]['retained']
        assert session['rounds'][-1]['action'] == 'round_limit'
        assert session['scaffold_id'] == row['scaffold']
        for version in session['complete_candidate_bundle_ids']:
            bundle = read_json(root / 'tasks/task_03_banana_plate/bundles' / version / 'bundle.json')
            assert bundle['target_tools'] == [tid]
    execution = row['outer_integration']['execution']
    assert len(execution['candidates']) == 9
    outer_context = read_json(root / 'tasks/task_03_banana_plate/actors/actor/workspace/inputs/outer_001_integration_batch_001_context.json')
    assert all(c['selection_reason'] and c['limitations']
        for item in outer_context['inner_directions'].values() for c in item['candidates'])
    learning = report['costs']['inner_learning']
    assert learning['complete_program_candidates'] == 9
    assert learning['candidate_native_episodes'] == 36
    assert learning['actor_attempts'] == 9
    assert learning['candidate_submissions'] == 45
    native = execution['native_results']['candidates']
    assert all(len(r['trials']) == 4 for r in native)
    task = root / 'tasks/task_03_banana_plate'
    stages = read_json(task / 'stage_index.json')['stages']
    assert not any('_t001_round_' in name or '_t002_round_' in name or '_t003_round_' in name for name in stages)
    assert len([name for name in stages if name.endswith('_candidates_live')]) == 1
    actual_versions = {v for stage in stages.values() for v in stage['candidates']}
    assert set(row['evaluated']) <= actual_versions
    assert not set(row['offline_candidates']) & set(row['evaluated'])
    assert report['selected']['version'] == execution['candidates'][0]
    before = len(BatchAgent.calls)
    from policies.ours.campaign import OursCampaign
    config = read_json(root / 'tasks/task_03_banana_plate/protocol.json')
    # Resume through the public fixture entry: no additional model calls.
    run_fixture(tmp_path, agent=BatchAgent, executor=FactExecutor, settings=SETTINGS)
    assert len(BatchAgent.calls) == before


def test_agent_can_deliver_after_first_offline_round(tmp_path):
    class Early(BatchAgent):
        def run(self, stage, template, facts):
            result = super().run(stage, template, facts)
            if facts.get('mode') == 'inner_selection':
                path = self.workspace / facts['output'] / 'selection.json'
                value = read_json(path); value.update(action='deliver', reason='Local comparison is sufficient.')
                write_json(path, value)
            return result
    _, _, report = run_fixture(tmp_path, agent=Early, executor=FactExecutor, settings=SETTINGS)
    assert all(len(s['rounds']) == 1 for s in report['history'][0]['sessions'].values())


def test_new_architecture_budgets_are_bounded():
    resolved = resolve_method({})
    assert [resolved[k] for k in ('inner_rounds_per_direction', 'inner_candidates_per_round',
        'inner_retained_candidates', 'outer_candidate_count')] == [3, 5, 3, 9]
    for field, value in [('inner_rounds_per_direction',4),('inner_candidates_per_round',6),
                         ('inner_retained_candidates',4),('outer_candidate_count',10)]:
        with pytest.raises(ValueError):
            resolve_method({field:value})


def test_batch_rejects_extra_slots_and_foreign_parents():
    with pytest.raises(ValueError, match='parent'):
        validate_batch({'candidates':[{'slot':1,'parent_version':'foreign'}]},5,{'base'},set())
    with pytest.raises(ValueError, match='slot'):
        validate_batch({'candidates':[{'slot':6}]},5,{'base'},set())


def test_continue_requires_a_concrete_offline_test_and_not_just_more_attempts():
    with pytest.raises(ValueError, match='remaining_problem'):
        validate_selection({'selected':[],'action':'continue','reason':'Try more.'},[],{},3,set())


def test_invalid_candidate_metadata_does_not_discard_other_offline_candidates(tmp_path):
    class OneBad(BatchAgent):
        def run(self,stage,template,facts):
            result=super().run(stage,template,facts)
            if facts.get('mode')=='inner_batch':
                p=self.workspace/facts['output']/'batch.json';value=read_json(p)
                value['candidates'][0]['evidence_refs']=['invented-reference'];write_json(p,value)
            return result
    _,_,report=run_fixture(tmp_path,agent=OneBad,executor=FactExecutor,settings=SETTINGS|{
        'max_tools_per_outer':1,'tool_candidates_per_outer':1,'inner_rounds_per_direction':1})
    session=report['history'][0]['sessions']['t001']
    assert len(session['rounds'][0]['new_candidates'])==4
    assert session['submissions'][0]['status']=='invalid'
    assert len(session['complete_candidate_bundle_ids'])==3


def test_frozen_caller_violation_is_rejected_without_losing_other_candidates(tmp_path):
    class BadCaller(BatchAgent):
        def run(self,stage,template,facts):
            result=super().run(stage,template,facts)
            if facts.get('mode')=='inner_batch':
                (self.workspace/facts['output']/'c001/policy.py').write_text('raise RuntimeError("illegal caller change")\n')
            return result
    _,_,report=run_fixture(tmp_path,agent=BadCaller,executor=FactExecutor,settings=SETTINGS|{
        'max_tools_per_outer':1,'tool_candidates_per_outer':1,'inner_rounds_per_direction':1})
    session=report['history'][0]['sessions']['t001']
    assert 'frozen file' in session['submissions'][0]['error']
    assert len(session['rounds'][0]['new_candidates'])==4


def test_same_round_other_directions_continue_after_one_boundary_return(tmp_path):
    class BoundaryAfterSelection(BatchAgent):
        def run(self,stage,template,facts):
            result=super().run(stage,template,facts)
            if facts.get('mode')=='inner_selection' and facts['tool_id']=='t001':
                context=read_json(self.workspace/facts['feedback'])
                p=self.workspace/facts['output']/'selection.json';v=read_json(p)
                v.update(action='return_to_outer',reason='Caller needs a public recovery decision.',handoff={
                    'action':'boundary_repair','reason':'Missing recovery control.','evidence':'Actual public call.',
                    'evidence_refs':context['allowed_evidence_refs'][:1],
                    'missing_inputs':[],'missing_output_control':['recovery decision'],
                    'required_source_region':'policy.py:2-2'})
                write_json(p,v)
            return result
    _,_,report=run_fixture(tmp_path,agent=BoundaryAfterSelection,executor=FactExecutor,settings=SETTINGS|{
        'inner_rounds_per_direction':1,'inner_candidates_per_round':2,'inner_retained_candidates':2})
    row=report['history'][0]
    assert len(row['sessions'])==3
    assert len(row['sessions']['t001']['complete_candidate_bundle_ids'])==2
    assert row['sessions']['t001']['closure_status']=='boundary_failed'
    assert len(row['outer_integration']['candidates'])==6
    assert row['pending_policy_repairs']


def test_interrupted_offline_candidate_reuses_journalled_batch(tmp_path,monkeypatch):
    from policies.ours.inner.package import PackageEvaluator
    from tests.ours.test_outer_coordination import launch, SETTINGS as SMALL
    original=PackageEvaluator.evaluate; interrupted=[]
    def stop(*args,**kwargs):
        result=original(*args,**kwargs)
        if not interrupted:interrupted.append(True);raise RuntimeError('after durable offline output')
        return result
    monkeypatch.setattr(PackageEvaluator,'evaluate',stop)
    BatchAgent.calls=[];controller,root=launch(tmp_path,BatchAgent)
    assert controller.run()==1
    controller,_=launch(tmp_path,BatchAgent);assert controller.run()==0
    generate=[s for _,s in BatchAgent.calls if s.endswith('_generate')]
    assert len(generate)==1
    budget=read_json(root/'tasks/task_03_banana_plate/rounds/001_budget.json')
    assert sum(e['kind']=='actor' for e in budget['events'].values())==1


def test_outer_agent_choice_is_not_replaced_by_highest_reward(tmp_path):
    _,_,report=run_fixture(tmp_path,agent=BatchAgent,executor=FactExecutor,settings=SETTINGS|{
        'max_tools_per_outer':1,'tool_candidates_per_outer':1,'inner_rounds_per_direction':1,
        'inner_candidates_per_round':2,'inner_retained_candidates':2})
    integration=report['history'][0]['outer_integration'];chosen=integration['delivered']
    rows={r['candidate']:r for r in integration['execution']['native_results']['candidates']}
    assert rows[chosen]['reward_sum'] < max(r['reward_sum'] for r in rows.values())
    assert report['selected']['version']==chosen


def test_new_full_program_cohort_requires_four_distinct_seeds(tmp_path):
    from policies.ours.campaign import OursCampaign
    with pytest.raises(ValueError,match='four distinct'):
        OursCampaign({'ours':resolve_method({}),'seeds':{'development':[1,2]},'selected_tasks':[]},tmp_path/'bad')


def test_journalled_batch_bytes_cannot_change_between_materializations(tmp_path):
    from policies.ours.batch_artifacts import freeze_outputs
    workspace=tmp_path/'workspace';out=workspace/'outputs/batch';out.mkdir(parents=True)
    (out/'batch.json').write_text('{"candidates":[]}')
    facts={'mode':'inner_batch','output':'outputs/batch','allowed_write_files':['batch.json','decision.json']}
    first=freeze_outputs(tmp_path/'task',workspace,'batch',facts)
    assert freeze_outputs(tmp_path/'task',workspace,'batch',facts)==first
    (out/'decision.json').write_text('{}')
    with pytest.raises(ValueError,match='changed on resume'):
        freeze_outputs(tmp_path/'task',workspace,'batch',facts)


def test_all_invalid_generation_can_be_repaired_next_round_within_existing_budget(tmp_path):
    class SyntaxRepair(BatchAgent):
        def run(self,stage,template,facts):
            result=super().run(stage,template,facts)
            if facts.get('mode')=='inner_batch' and '_round_001_' in stage:
                context=read_json(self.workspace/facts['feedback'])
                for slot in range(1,context['max_candidates']+1):
                    (self.workspace/facts['output']/f'c{slot:03d}/tools/{facts["tool_id"]}.py').write_text('def run(:\n')
            if facts.get('mode')=='inner_selection' and '_round_001_' in stage:
                context=read_json(self.workspace/facts['feedback'])
                assert not context['candidates'] and context['submissions']
                assert all(s['status']=='invalid' and 'SyntaxError' in s['error'] for s in context['submissions'])
            return result
    _,_,report=run_fixture(tmp_path,agent=SyntaxRepair,executor=FactExecutor,settings=SETTINGS|{
        'max_tools_per_outer':1,'tool_candidates_per_outer':1,'inner_rounds_per_direction':2,
        'inner_candidates_per_round':2,'inner_retained_candidates':2})
    session=report['history'][0]['sessions']['t001']
    assert session['rounds'][0]['action']=='continue'
    assert not session['rounds'][0]['new_candidates']
    assert len(session['rounds'][1]['new_candidates'])==2
    assert len(session['complete_candidate_bundle_ids'])==2
