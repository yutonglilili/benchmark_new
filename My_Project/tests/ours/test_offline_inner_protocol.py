"""The inner loop cannot execute a simulator, including evidence requests."""
import ast
from pathlib import Path

from policies.ours.artifacts import read_json, write_json
from policies.ours.campaign import OursCampaign
from policies.ours.config import resolve_method
from tests.ours.helpers import FastRunner
from tests.ours.test_integration import run_fixture
from tests.ours.test_privileged_inner import TeacherAgent, FactExecutor


def test_inner_candidates_iterate_on_offline_feedback_without_native_calls(tmp_path, monkeypatch):
    execute = OursCampaign._execute_archive
    seen_reports = []
    class Agent(TeacherAgent):
        def run(self, stage, template, facts):
            if facts.get('mode') == 'inner_selection':
                feedback = read_json(self.workspace / facts['feedback'])
                for item in feedback['candidates'].values():
                    report = read_json(self.workspace / item['report'])
                    assert report['rows'] and 'training_actual_trials' not in report
                    seen_reports.append(stage)
            return super().run(stage, template, facts)
    def guarded(owner, ctx, bundles, name, **kwargs):
        assert '_actor_' not in name, 'inner candidate triggered physical execution'
        return execute(owner, ctx, bundles, name, **kwargs)
    monkeypatch.setattr(OursCampaign, '_execute_archive', guarded)
    _, root, report = run_fixture(tmp_path, agent=Agent, executor=FactExecutor,
        settings={'inner_mode':'privileged','outer_flow':'coordinated','outer_rounds':1})
    task = root / 'tasks/task_01_banana_plate'
    assert seen_reports
    assert not any('_actor_' in name for name in read_json(task/'stage_index.json')['stages'])
    for session in report['history'][0]['sessions'].values():
        if not session.get('submissions'):
            continue
        assert len(session['rounds']) == 3
        assert len(session['submissions']) == 15
        assert session['selected_report']['rows']
        assert 'live_trials' not in session['selected_report']
        assert 'live_comparison' not in session['selected_report']
    assert report['history'][0]['outer_integration']['execution']['native_results']['candidates']
    assert not any(e['kind']=='inner_simulation' for e in report['history'][0]['budget']['events'].values())


def test_inner_source_has_no_simulation_or_probe_path():
    from policies.ours.inner import loop
    tree = ast.parse(Path(loop.__file__).read_text())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name=='PrivilegedInnerLoop')
    assert not [n for n in ast.walk(cls) if isinstance(n, ast.Attribute) and n.attr in {
        '_execute_archive','_probe','evaluate_public','fact_queries'}]
    assert resolve_method({})['inner_simulations_per_tool'] == 0


def test_current_stage_prompts_do_not_describe_hidden_evaluation_or_rollback():
    from policies.ours.agent import PROMPTS
    active = ['rules_privileged.md','initial.md','outer.md','policy_prepare.md',
              'tool_privileged.md','inner_selection.md','outer_integrate.md','outer_selection.md']
    for name in active:
        text=(PROMPTS/name).read_text().lower()
        for forbidden in ['heldout','held-out','validation set','rollback','回退','最终测试','验证集']:
            assert forbidden not in text, (name,forbidden)
    assert 'offline' in (PROMPTS/'tool_privileged.md').read_text()


def test_request_for_new_evidence_returns_to_outer_without_probe(tmp_path, monkeypatch):
    execute = OursCampaign._execute_archive
    class Request(TeacherAgent):
        def run(self, stage, template, facts):
            if facts.get('mode') == 'inner_batch':
                out = self.workspace / facts['output']
                feedback = read_json(self.workspace / facts['feedback'])
                write_json(out/'decision.json', {'action':'boundary_repair',
                    'reason':'need a different observation','evidence':'recorded view is incomplete',
                    'evidence_refs':feedback['allowed_evidence_refs'][:1],
                    'missing_inputs':['new_public_view'],'missing_output_control':[],
                    'required_source_region':'policy.py:1-2'})
                return {}
            return super().run(stage, template, facts)
    def guarded(owner, ctx, bundles, name, **kwargs):
        assert '_probe_' not in name and '_actor_' not in name
        return execute(owner, ctx, bundles, name, **kwargs)
    monkeypatch.setattr(OursCampaign, '_execute_archive', guarded)
    _, root, report = run_fixture(tmp_path, agent=Request, executor=FactExecutor,
        settings={'inner_mode':'privileged','outer_flow':'coordinated','outer_rounds':1})
    row = report['history'][0]
    session = row['sessions']['t001']
    assert len(session['submissions']) == 1
    assert session['boundary_status'] == 'needs_outer_repair'
    assert row['outer_integration']['status'] == 'completed'
    assert row['pending_policy_repairs'][0]['action'] == 'boundary_repair'
