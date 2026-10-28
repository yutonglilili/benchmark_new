"""No score rollback; the outer agent may choose any earned skeleton source."""
from pathlib import Path

import pytest

from policies.ours.artifacts import read_json, write_json
from policies.ours.inner.selection import select
from policies.ours.lineage import continuation_head, skeleton_selection
from robolab.benchmark.aspire_execution import summarize
from tests.ours.test_integration import run_fixture
from tests.ours.test_privileged_inner import FactExecutor, TeacherAgent


class RegressingExecutor(FactExecutor):
    def evaluate(self, codes, seeds, output, phase, **kwargs):
        result = super().evaluate(codes, seeds, output, phase, **kwargs)
        for row in result['candidates']:
            for trial in row['trials']:
                trial['task_completed'] = row['candidate'] == 'initial_000' and trial['instance_id'] == seeds[0]
                trial['reward'] = float(trial['task_completed'])
            row.update(summarize(row['trials'], seeds))
        write_json(output/'iter_summary.json', result)
        return result


def test_inner_and_outer_continue_regressions_and_final_validation_does_not_restore_initial(tmp_path):
    _, root, report = run_fixture(tmp_path, agent=TeacherAgent, executor=RegressingExecutor,
        settings={'inner_mode': 'privileged', 'outer_rounds': 2,
                  'max_tools_per_outer': 1, 'tool_candidates_per_outer': 1,
                  'actor_submissions_per_tool': 2, 'inner_simulations_per_tool': 0})
    first, second = report['history']
    assert first['retained'] == 'outer_001_t001_actor_002'
    assert second['baseline'] == first['retained']
    assert second['retained'] == 'outer_002_t001_actor_002'
    assert report['selected']['version'] == second['retained']
    assert 'OFFSET = 4' in Path(report['selected']['files']['tools/t001.py']).read_text()
    rows = {r['candidate']: r for r in report['validation']['candidates']}
    assert rows['initial_000']['success_count'] > rows[second['retained']]['success_count']
    assert report['policy_selection']['best_development']['version'] == 'initial_000'
    task = root/'tasks/task_03_banana_plate'
    context = read_json(task/'actors/actor/workspace/inputs/outer_002_plan_context.json')
    sources = {s['version'] for s in context['skeleton_sources']}
    assert {'outer_001_t001_actor_001', 'outer_001_t001_actor_002'} <= sources
    session = first['sessions']['t001']
    assert [s['bundle']['search_parent'] for s in session['submissions']] == [
        session['scaffold_id'], 'outer_001_t001_actor_001']
    _, _, resumed = run_fixture(tmp_path, agent=TeacherAgent, executor=RegressingExecutor,
        settings={'inner_mode': 'privileged', 'outer_rounds': 2,
                  'max_tools_per_outer': 1, 'tool_candidates_per_outer': 1,
                  'actor_submissions_per_tool': 2, 'inner_simulations_per_tool': 0})
    assert resumed == report
    assert read_json(task/'rounds/002.json')['baseline'] == first['retained']


def test_later_tool_session_inherits_preceding_tool_changes(tmp_path):
    _, _, report = run_fixture(tmp_path, agent=TeacherAgent, executor=RegressingExecutor,
        settings={'inner_mode': 'privileged', 'outer_rounds': 1,
                  'max_tools_per_outer': 2, 'tool_candidates_per_outer': 2,
                  'actor_submissions_per_tool': 1, 'inner_simulations_per_tool': 0})
    sessions = list(report['history'][0]['sessions'].values())
    assert len(sessions) == 2
    assert sessions[1]['scaffold_id'] == sessions[0]['complete_candidate_bundle_id']
    for tid in ('t001', 't002'):
        assert 'OFFSET = 1' in Path(report['selected']['files'][f'tools/{tid}.py']).read_text()


def test_incomplete_cohort_blocks_continuation_instead_of_silently_rolling_back():
    with pytest.raises(ValueError, match='no automatic rollback'):
        continuation_head('fix', 'scaffold', {'t001': {'complete_candidate_bundle_id': 'new'}},
                          {'fix': {'complete': True}, 'new': {'complete': False}})


def test_invalid_latest_draft_does_not_replace_a_valid_parent():
    identity = {k: 'same' for k in ('baseline_tool', 'data', 'checks', 'contexts')}
    valid = {'identity': identity, 'tool_errors': [], 'hard_errors': [], 'candidate_valid_count': 1,
             'rows': [], 'live_status': 'complete',
             'live_comparison': {'status': 'measured', 'scores': {'candidate': [0, 0., 4]}}}
    bad = valid | {'tool_errors': ['contract error']}
    result = select({'v1': valid, 'v2_invalid': bad}, continue_latest=True)
    assert result['selected'] == 'v1'


class HistoricalSkeletonAgent(TeacherAgent):
    strategy = 'inherit'

    def run(self, stage, template, facts):
        if stage.startswith('outer_002') and facts.get('mode') == 'inner_tool':
            feedback = read_json(self.workspace/facts['feedback'])
            versions = {c['version'] for c in feedback['related_candidates']}
            assert {'initial_000', 'outer_001_t001_actor_001'} <= versions
        result = super().run(stage, template, facts)
        output = self.workspace / facts['output']
        if stage == 'outer_002_plan':
            feedback = read_json(self.workspace/facts['feedback'])
            sources = {s['version']: s for s in feedback['skeleton_sources']}
            assert {'initial_000', 'outer_001_t001_actor_001'} <= sources.keys()
            assert not any(v.startswith('outer_002') for v in sources)
            for source in sources.values():
                archive = read_json(self.workspace/source['development_archive'])
                assert all(e['seed'] in (1, 2, 3, 4) for e in archive['executions'])
                assert 'privileged' not in str(archive)
            from tests.ours.helpers import discovery_plan
            chosen = sources['initial_000']
            plan = discovery_plan(feedback | {'baseline': chosen['bundle'],
                'source_inventory': chosen['source_inventory'], '_workspace': str(self.workspace)})
            plan['skeleton_selection'] = {'base_version': 'initial_000', 'strategy': self.strategy,
                'reference_versions': ['outer_001_t001_actor_001'],
                'reason': 'Use earlier tool package and compare the measured failing trace.'}
            write_json(output/'plan.json', plan)
        elif stage.startswith('outer_002_policy') and facts['mode'] == 'policy_prepare':
            # A fresh skeleton can consume the historical references while
            # its numerical tools stay frozen for the coming inner stage.
            feedback = read_json(self.workspace/facts['feedback'])
            assert facts['parent'] == 'initial_000'
            assert feedback['skeleton_selection']['strategy'] == self.strategy
            sources = {s['version']: s for s in feedback['skeleton_sources']}
            initial_lines = (self.workspace/sources['initial_000']['reference_policy']).read_text().splitlines()
            prior_lines = (self.workspace/sources['outer_001_t001_actor_001']['reference_policy']).read_text().splitlines()
            (output/'policy.py').write_text('\n'.join([
                'from runtime import call_tool', 'REWRITTEN_SKELETON = True',
                prior_lines[-1], *initial_lines[1:-1]]) + '\n')
        return result


@pytest.mark.parametrize('strategy', ['inherit', 'merge', 'rewrite'])
def test_agent_can_select_earlier_package_and_integrate_inner_updates(tmp_path, strategy):
    class Agent(HistoricalSkeletonAgent):
        pass
    Agent.strategy = strategy
    settings = {'inner_mode': 'privileged', 'outer_rounds': 2,
                'max_tools_per_outer': 1, 'tool_candidates_per_outer': 1,
                'actor_submissions_per_tool': 1, 'inner_simulations_per_tool': 0}
    _, _, report = run_fixture(tmp_path, agent=Agent, executor=RegressingExecutor, settings=settings)
    first, second = report['history']
    assert second['baseline'] == first['retained']
    assert second['skeleton_selection']['base_version'] == 'initial_000'
    assert second['skeleton_selection']['strategy'] == strategy
    session = second['sessions']['t001']
    if strategy == 'inherit':
        assert session['scaffold_id'] == 'initial_000'
    else:
        assert session['scaffold_id'].startswith('outer_002_policy')
        assert 'REWRITTEN_SKELETON = True' in Path(report['selected']['files']['policy.py']).read_text()
    # The actual inner parent used OFFSET=0 from the selected historical package,
    # not OFFSET=1 from last round; its updated OFFSET=1 ships with the new policy.
    assert 'OFFSET = 1' in Path(report['selected']['files']['tools/t001.py']).read_text()
    assert report['selected']['version'] == second['retained']
    _, _, resumed = run_fixture(tmp_path, agent=Agent, executor=RegressingExecutor, settings=settings)
    assert resumed == report


@pytest.mark.parametrize('choice', [
    {'base_version': 'future', 'strategy': 'inherit', 'reason': 'x'},
    {'base_version': 'old', 'strategy': 'merge', 'reference_versions': ['private'], 'reason': 'x'},
    {'base_version': 'old', 'strategy': 'best_score', 'reason': 'x'},
])
def test_skeleton_selection_cannot_reference_unearned_or_private_packages(choice):
    with pytest.raises(ValueError):
        skeleton_selection({'skeleton_selection': choice}, {'old': {}}, 'old')
