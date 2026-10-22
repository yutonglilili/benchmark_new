"""New protocol invariants: teacher isolation, factual checks and offline feedback."""
import hashlib
import json
from pathlib import Path
import numpy as np
import pytest

from policies.ours.artifacts import read_json, seal_bundle, write_json
from policies.ours.config import resolve_method
from policies.ours.inner.evaluate import FactualEvaluator, diagnose, validate_checks
from policies.ours.inner.selection import select
from policies.ours.inner.snapshot import SnapshotScene
from policies.ours.offline import OfflineRunner
from policies.ours.privileged.types import Reading, Stamp
from policies.ours.runtime import encode, decode
from policies.ours.registry import tool_view, fingerprint
from tests.ours.helpers import FastRunner, FixtureAgent, FixtureExecutor, package
from tests.ours.test_integration import run_fixture


def facts(root, call_id, seed=1, tool_id='t001'):
    stamp = Stamp(0, 10, 2, .1)
    readings = [('get_pose', ['object'], {}, {'position': np.array([seed + 1., 0, 0]),
        'quaternion_wxyz': np.array([1., 0, 0, 0]), 'reference_point': 'entity_origin'}),
        ('get_joint_axis', ['object/joint'], {}, {'kind': 'revolute', 'direction_world': np.array([0., 0, 1]),
                                                 'point_world': np.zeros(3)}),
        ('get_visible_mask', ['object', 'head_camera'], {}, {'mask': np.ones((2, 2), dtype=bool), 'camera_frame': 42})]
    rows = []
    for method, args, kwargs, data in readings:
        summary = Reading(data, stamp, 'controlled_fixture').save(root)
        manifest = Path(summary['output']['artifact']['manifest_path'])
        rows.append({'method': method, 'args': args, 'kwargs': kwargs, 'status': 'ok',
                     'manifest': str(manifest.relative_to(root)),
                     'files_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                      for p in (manifest, manifest.parent/'arrays.npz')}})
    from dataclasses import asdict
    return {'root': str(root), 'call_id': call_id, 'tool_id': tool_id, 'call_site_id': 'main',
            'before': {'stamp': asdict(stamp), 'queries': rows}}


def test_snapshot_same_state_and_integrity(tmp_path):
    value = facts(tmp_path, 'nonce/1')
    scene = SnapshotScene(value)
    assert scene.get_pose('object').data['position'][0] == 2
    assert not scene.get_pose('object').data['position'].flags.writeable
    with pytest.raises(LookupError): scene.get_joint_position('object/joint')
    with pytest.raises(LookupError): SnapshotScene(value, phase='after')
    p = tmp_path/value['before']['queries'][0]['manifest']
    p.write_text(p.read_text()+' ')
    with pytest.raises(ValueError, match='integrity'): scene.get_pose('object')


def test_rigid_arc_deviation_is_diagnostic_and_mask_requires_frame(tmp_path):
    scene = SnapshotScene(facts(tmp_path, 'nonce/1'))
    c = {'kind': 'trajectory', 'name': 'curve', 'joint': 'object/joint', 'output_path': [], 'start_input_path': ['start']}
    metrics, scope = diagnose(c, {'start': [1, 0, 0]}, [[1, 0, 0], [2, 0, 0]], scene)
    assert metrics['radial_error_m'] == 1 and scope == 'fixed_rigid_grasp_model_only'
    mask = {'kind': 'mask', 'name': 'seg', 'entity': 'object', 'camera': 'head_camera', 'output_path': []}
    with pytest.raises(LookupError, match='alignment'): diagnose(mask, {}, np.ones((2, 2), bool), scene)
    mask['camera_frame_input_path'] = ['frame']
    assert diagnose(mask, {'frame': 42}, np.ones((2, 2), bool), scene)[0]['mask_error'] == 0
    with pytest.raises(LookupError): diagnose(mask, {'frame': 41}, np.ones((2, 2), bool), scene)


def test_frozen_workspace_has_no_teacher_files(tmp_path):
    workspace = tmp_path/'developer'
    for name in ('inputs', 'outputs', 'evidence'): (workspace/name).mkdir(parents=True)
    (workspace/'inputs/teacher_secret.txt').write_text('secret teacher answer')
    (workspace/'evidence/private.json').write_text('{"position":999}')
    source = workspace/'outputs/v1'; package(source, 1)
    bundle = seal_bundle(source, tmp_path/'bundles/v1', resolve_method({}))
    context = read_json(Path(bundle['code']).with_name('code.py.context.json'))
    execution = Path(context['working_directory'])
    assert not list((execution/'inputs').iterdir())
    assert not list((execution/'evidence').iterdir())
    assert not any('teacher_secret' in str(p) for p in execution.rglob('*'))
    assert Path(bundle['files']['tools/t001.py']).is_relative_to(execution)


def test_actual_offline_process_cannot_read_teacher_or_import_interface(tmp_path):
    teacher = tmp_path/'teacher.txt'; teacher.write_text('PRIVATE')
    module = tmp_path/'tool.py'
    module.write_text(f'def run(inputs):\n    return open({str(teacher)!r}).read()\n')
    runner = OfflineRunner(resolve_method({}))
    result = runner.tool(module, {'inputs': encode({})})
    assert result['status'] == 'error' and 'PRIVATE' not in str(result)
    module.write_text('def run(inputs):\n    from policies.ours.privileged import PrivilegedScene\n    return True\n')
    assert runner.tool(module, {'inputs': encode({})})['status'] == 'error'


def test_fixed_evaluation_repairs_origin_error_and_does_not_predict_success(tmp_path):
    workspace = tmp_path/'dev'
    for name in ('inputs', 'outputs', 'evidence'): (workspace/name).mkdir(parents=True)
    source = workspace/'outputs/base'; package(source, 1)
    (source/'tools/t001.py').write_text('import numpy as np\ndef run(inputs): return np.array([inputs["x"],0.,0.])\n')
    write_json(source/'contracts/t001.json', {'name': 't001', 'purpose': 'world origin', 'replayable': True,
                                            'output_schema': {'type': 'array', 'shape': [3], 'finite': True}})
    bundle = seal_bundle(source, tmp_path/'bundles/base', resolve_method({}))
    base = tool_view(bundle, 'fixture', 't001')
    candidate = tmp_path/'candidate.py'
    candidate.write_text('import numpy as np\ndef run(inputs): return np.array([inputs["x"]+1,0.,0.])\n')
    case = {'id': 'case', 'execution_id': 'exec', 'seed': 1, 'inputs': encode({'x': 1}),
            'input_replayable': True, 'output_replayable': True, 'output': encode(np.array([1.,0.,0.])),
            'context_id': base['contexts']['main'], 'privileged': facts(tmp_path/'truth', 'nonce/1')}
    report = FactualEvaluator(FastRunner(resolve_method({}))).evaluate(base, base|{'source': str(candidate)},
        {'cases': [case], 'executions': []}, [{'kind': 'position', 'name': 'origin', 'entity': 'object', 'output_path': []}], tmp_path/'report.json')
    metric = report['rows'][0]['diagnostics']['origin']
    assert metric['deltas']['origin_error_m'] == 1 and not metric['can_reject_without_execution']
    assert 'ece_pred' not in report and 'cre_pred' not in report
    assert select({'candidate': report})['evaluation_status'] == 'local_diagnostics_only'
    report['live_comparison'] = {'status': 'measured', 'success_gain': 1, 'reward_gain': 0, 'regressed_seeds': [1]}
    assert select({'candidate': report})['selected'] == 'candidate'


class FactExecutor(FixtureExecutor):
    def evaluate(self, codes, seeds, output, phase, **kwargs):
        result = super().evaluate(codes, seeds, output, phase, **kwargs)
        if phase == 'ours_development':
            for row in result['candidates']:
                if row['candidate'] == 'scene': continue
                for trial in row['trials']:
                    trace = self.task_tmp/Path(trial['program_workspace']).relative_to('/tmp')/'outputs/ours_trace'
                    directory = Path(trial['artifact_dir'])/'ours_privileged'
                    index = {'calls': {}}
                    for path in sorted(trace.glob('calls/*/*.json')):
                        c = read_json(path)
                        f = facts(directory, c['call_id'], trial['instance_id'], c['tool_id'])
                        index['calls'][fingerprint(c['call_id'])] = {k: v for k,v in f.items() if k != 'root'}
                    write_json(directory/'index.json', index)
        return result


class TeacherAgent(FixtureAgent):
    reads = []
    def run(self, stage, template, bindings):
        if bindings.get('mode') == 'inner_tool':
            assert template == 'tool_privileged.md'
            feedback = read_json(self.workspace/bindings['feedback'])
            archive = read_json(self.workspace/feedback['case_data'])
            assert all(c['seed'] in (1, 2, 3, 4) for c in archive['cases'])
            assert 'critic' not in feedback
            for case in archive['cases']:
                f = case['privileged'] | {'root': str(self.workspace/case['privileged']['root'])}
                correction = SnapshotScene(f).get_pose('object').data['position'][0] - decode(case['inputs'])['x']
                assert correction == 1
                self.reads.append((stage, case['id']))
            assert 'candidate_interventions' not in feedback
            for name in feedback['candidate_evaluations'].values():
                report = read_json(self.workspace/name)
                assert 'training_actual_trials' not in report
        return super().run(stage, template, bindings)


def test_campaign_privileged_loop_offline_feedback_resume_and_no_critic(tmp_path):
    TeacherAgent.reads.clear()
    config, root, report = run_fixture(tmp_path, agent=TeacherAgent, executor=FactExecutor,
        settings={'inner_mode': 'privileged', 'outer_rounds': 1, 'inner_simulations_per_tool': 0})
    assert TeacherAgent.reads
    task = root/'tasks/task_01_banana_plate'
    stages = read_json(task/'stage_index.json')['stages']
    live = [s for name, s in stages.items() if name.endswith('_live')]
    assert len(live) == 0
    assert all(s['seeds'] == [1, 2, 3, 4] for s in live)
    assert all(row['trial_count'] == 4 for s in live for row in s['results'])
    assert all({c['seed'] for c in read_json(p)['cases']} == {1, 2, 3, 4}
               for p in (task/'actors').glob('tool_*/workspace/inputs/outer_001_t*_cases.json'))
    assert report['inner_protocol'] == 'privileged' and 'critics' not in report
    assert not (root/'tasks/task_01_banana_plate/critics').exists()
    for session in report['history'][0]['sessions'].values():
        assert session['protocol'] == 'privileged' and session['closure_status'] == 'completed'
        assert 'live_comparison' not in session['selected_report']
        assert session['selected_report']['rows']
        assert len(session['submissions']) == 3
    events = report['history'][0]['budget']['events'].values()
    assert not any(e['kind'] == 'critic' for e in events)
    assert sum(e['kind'] == 'inner_simulation' for e in events) == 0
    from policies.ours.campaign import OursCampaign
    previous = len(TeacherAgent.reads)
    campaign = OursCampaign(config, root, executor_type=FactExecutor, agent_type=TeacherAgent, offline_type=FastRunner)
    assert campaign.run() == 0 and len(TeacherAgent.reads) == previous


def test_stream_ignores_log_replay_and_malformed_markers():
    import io
    from policies.ours.resident import FactStream, BOUNDARY
    seen = []
    stream = FactStream(io.StringIO(), seen.append)
    marker = {'call_id':'nonce/1', 'tool_id':'t001', 'call_site_id':'main', 'phase':'before'}
    line = BOUNDARY + json.dumps(marker) + '\n'
    stream.write(line[:12]); stream.write(line[12:])
    stream.write('Summary stdout:\n' + line)
    stream.write(BOUNDARY+'{invalid}\n')
    assert seen == [marker]


def test_additional_queries_are_read_only_and_signature_checked():
    from policies.ours.inner.evidence import validate_queries, normalize_query
    value = {'method':'get_collision_geometry','args':[], 'kwargs':{'detail':'bounds'}}
    assert validate_queries([value]) == [value]
    assert normalize_query(value)['args'] == [None]
    with pytest.raises(ValueError): validate_queries([{'method':'move_hand','args':[]}])
    with pytest.raises(ValueError): validate_queries([{'method':'get_pose','args':[]}])


def test_outer_projection_excludes_teacher_sidecar():
    from policies.ours.inner.evidence import public_archive
    data = {'cases':[{'id':'case','privileged':{'root':'private'},'privileged_status':'captured'}],
            'executions':[{'id':'episode','privileged_source':'private/index.json'}]}
    public = public_archive(data)
    assert public == {'cases':[{'id':'case'}], 'executions':[{'id':'episode'}]}
    assert 'privileged' in data['cases'][0]


def test_requested_evidence_and_partial_session_resume(tmp_path, monkeypatch):
    from policies.ours.campaign import OursCampaign
    from robolab.benchmark.unified import resolve, ROOT
    class RequestAgent(TeacherAgent):
        def run(self, stage, template, bindings):
            if bindings.get('mode') == 'inner_batch':
                output = self.workspace/bindings['output']
                feedback = read_json(self.workspace / bindings['feedback'])
                write_json(output/'decision.json', {'action':'boundary_repair',
                    'evidence':'need targeted pose', 'reason':'inspect a different public observation',
                    'evidence_refs':feedback['allowed_evidence_refs'][:1],
                    'missing_inputs':['new_public_view'], 'missing_output_control':[],
                    'required_source_region':'policy.py:1-2'})
                return {}
            if bindings.get('mode') == 'inner_tool':
                raise AssertionError('evidence request should have returned to outer')
            return super().run(stage, template, bindings)
    config = resolve(ROOT/'configs/benchmark/default.yaml','ours',tasks=['task_01_banana_plate'],gpus=[[0]])
    config['ours'] = resolve_method({'inner_mode':'privileged', 'outer_flow':'coordinated', 'outer_rounds':1, 'max_tools_per_outer':1,
                                    'tool_candidates_per_outer':1})
    root = tmp_path/'ours'
    original = OursCampaign._submit
    failed = [False]
    def interrupt(self, ctx, stage, *args, **kwargs):
        value = original(self, ctx, stage, *args, **kwargs)
        if '_integration_001_candidate_' in stage and not failed[0]:
            failed[0] = True
            raise RuntimeError('interrupted after a persisted actor submission')
        return value
    monkeypatch.setattr(OursCampaign, '_submit', interrupt)
    campaign = OursCampaign(config,root,executor_type=FactExecutor,agent_type=RequestAgent,offline_type=FastRunner)
    assert campaign.run() == 1
    monkeypatch.setattr(OursCampaign, '_submit', original)
    campaign = OursCampaign(config,root,executor_type=FactExecutor,agent_type=RequestAgent,offline_type=FastRunner)
    assert campaign.run() == 0, read_json(root/'state.json')
    report = read_json(root/'tasks/task_01_banana_plate/report.json')
    session = report['history'][0]['sessions']['t001']
    assert len(session['submissions']) == 1 and session['closure_status'] == 'boundary_failed'
    events = report['history'][0]['budget']['events'].values()
    assert sum(e['kind'] == 'actor' for e in events) == 1
    assert sum(e['kind'] == 'probe' for e in events) == 0
    assert sum(e['kind'] == 'inner_simulation' for e in events) == 0


@pytest.mark.parametrize('initial_complete', [False, True])
def test_four_seed_completion_stops_evolution_after_mandatory_round(tmp_path, initial_complete):
    from robolab.benchmark.aspire_execution import summarize
    class CompletingExecutor(FactExecutor):
        def evaluate(self, codes, seeds, output, phase, **kwargs):
            result = super().evaluate(codes, seeds, output, phase, **kwargs)
            for row in result['candidates']:
                # Completing the initial Fix still must not skip the first round.
                complete = (initial_complete and row['candidate'] == 'initial_000'
                            or phase == 'ours_development' and row['candidate'].endswith('_actor_003'))
                if complete:
                    for trial in row['trials']:
                        trial['task_completed'] = True
                    row.update(summarize(row['trials'], seeds))
            write_json(output/'iter_summary.json', result)
            return result
    TeacherAgent.calls = []; TeacherAgent.reads.clear()
    _, root, report = run_fixture(tmp_path, agent=TeacherAgent, executor=CompletingExecutor,
        settings={'inner_mode':'privileged', 'outer_rounds':5, 'min_tool_sessions_per_outer':3})
    task = root/'tasks/task_01_banana_plate'
    assert len(report['history']) == 1
    round = report['history'][0]
    assert list(round['sessions']) == ['t001','t002','t003']
    session = round['sessions']['t001']
    assert not session['development_complete'] and len(session['submissions']) == 3
    assert 'live_comparison' not in session['selected_report']
    assert report['mechanism_acceptance']['passed']
    assert round['stop_reason'] == 'all development scenes succeeded after entering inner and outer evolution'
    stages = read_json(task/'stage_index.json')['stages']
    assert stages['initial']['results'][0]['success_count'] == (4 if initial_complete else 1)
    assert stages['outer_001']['status'] == 'complete'
    assert stages['validation']['status'] == stages['heldout']['status'] == 'complete'
    assert not list((task/'model_stages').glob('outer_002*'))
    assert list((task/'model_stages').glob('outer_001_t002*'))
    assert list((task/'model_stages').glob('outer_001_t001_actor_002*'))
    assert (task/'selected_result.json').is_file()


@pytest.mark.parametrize('successful_slot', [1, 3])
def test_old_scaffold_success_does_not_reset_or_stop_a_worse_continuation(tmp_path, successful_slot):
    from robolab.benchmark.aspire_execution import summarize

    class ScaffoldCompletes(FactExecutor):
        def evaluate(self, codes, seeds, output, phase, **kwargs):
            result = super().evaluate(codes, seeds, output, phase, **kwargs)
            if output.name.endswith(f'_actor_{successful_slot:03d}_live'):
                for row in result['candidates']:
                    solved = '_actor_' not in row['candidate']
                    for trial in row['trials']:
                        trial['task_completed'] = solved or trial['instance_id'] in seeds[:2]
                    row.update(summarize(row['trials'], seeds))
                write_json(output/'iter_summary.json', result)
            return result

    _, root, report = run_fixture(tmp_path, agent=TeacherAgent, executor=ScaffoldCompletes,
                                 settings={'inner_mode':'privileged', 'outer_rounds':2,
                                           'max_tools_per_outer':1, 'tool_candidates_per_outer':1})
    task = root/'tasks/task_01_banana_plate'
    assert len(report['history']) == 2
    round = report['history'][0]
    assert list(round['sessions']) == ['t001']
    session = round['sessions']['t001']
    assert len(session['submissions']) == 3
    assert not session['development_complete']
    assert session['development_completion'] is None
    assert round['retained'] == 'outer_001_t001_actor_003'
    assert report['history'][1]['baseline'] == round['retained']
    assert report['mechanism_acceptance']['passed']
    assert round['stop_reason'] is None
    assert list((task/'model_stages').glob('outer_002*'))
    assert not list((task/'model_stages').glob('outer_001_t002*'))
    assert 'reused_development_trials' not in round
    for stage in ['validation', 'heldout']:
        assert read_json(task/'stage_index.json')['stages'][stage]['status'] == 'complete'


def test_outer_and_validation_select_aggregate_gain_after_seed_swap(tmp_path):
    from robolab.benchmark.aspire_execution import summarize

    class SwappingExecutor(FactExecutor):
        def evaluate(self, codes, seeds, output, phase, **kwargs):
            result = super().evaluate(codes, seeds, output, phase, **kwargs)
            if output.name == 'outer_001' or phase == 'ours_validation':
                for row in result['candidates']:
                    successes = ({seeds[-1]} if row['candidate'] == 'initial_000' else
                                 set(seeds[:2]) if '_actor_' in row['candidate'] else set())
                    for trial in row['trials']:
                        trial['task_completed'] = trial['instance_id'] in successes
                    row.update(summarize(row['trials'], seeds))
                write_json(output/'iter_summary.json', result)
            return result

    _, root, report = run_fixture(tmp_path, agent=TeacherAgent, executor=SwappingExecutor,
        settings={'inner_mode':'privileged', 'outer_rounds':1})
    assert '_actor_' in report['history'][0]['retained']
    assert report['selected']['version'] == report['history'][0]['retained']
    assert report['policy_selection']['reject_seed_regressions'] is False
    validation = {row['candidate']: row for row in report['validation']['candidates']}
    assert validation['initial_000']['success_count'] == 1
    assert validation[report['selected']['version']]['success_count'] == 2
    assert {row['candidate'] for row in report['heldout']['candidates']} == {report['selected']['version']}


@pytest.mark.parametrize('success_stage', ['scaffold', 'probe', 'probe_after_sibling'])
def test_later_scaffold_or_probe_success_stops_without_another_generation(tmp_path, success_stage):
    from robolab.benchmark.aspire_execution import summarize

    class LaterSuccessExecutor(FactExecutor):
        def evaluate(self, codes, seeds, output, phase, **kwargs):
            result = super().evaluate(codes, seeds, output, phase, **kwargs)
            is_success = (output.name == 'outer_002_scaffold_control' if success_stage == 'scaffold'
                          else output.name.startswith('outer_002_probe_'))
            if is_success:
                for row in result['candidates']:
                    for trial in row['trials']: trial['task_completed'] = True
                    row.update(summarize(row['trials'], seeds))
                write_json(output/'iter_summary.json', result)
            return result

    seen_tools = []
    requested = []
    class LaterEvidenceAgent(TeacherAgent):
        def run(self, stage, template, bindings):
            if stage.startswith('outer_002_') and bindings.get('mode') == 'inner_tool' and bindings['tool_id'] not in seen_tools:
                seen_tools.append(bindings['tool_id'])
            if (success_stage.startswith('probe') and not requested
                    and stage.startswith('outer_002_') and bindings.get('mode') == 'inner_tool'
                    and stage.endswith('_actor_001')
                    and len(seen_tools) >= (2 if success_stage == 'probe_after_sibling' else 1)):
                requested.append(stage)
                feedback = read_json(self.workspace / bindings['feedback'])
                write_json(self.workspace/bindings['output']/'decision.json', {
                    'action':'boundary_repair', 'evidence':'inspect a different public view',
                    'reason':'request a fresh matched source state',
                    'evidence_refs':feedback['allowed_evidence_refs'][:1],
                    'missing_inputs':['new_public_view'], 'missing_output_control':[],
                    'required_source_region':'policy.py:1-2'})
                return {}
            result = super().run(stage, template, bindings)
            if success_stage == 'scaffold' and stage == 'outer_002_plan':
                plan = read_json(self.workspace/bindings['output']/'plan.json')
                plan['policy_issue'] = 'Controlled later caller revision'
                write_json(self.workspace/bindings['output']/'plan.json', plan)
            if success_stage == 'scaffold' and stage.startswith('outer_002_policy_'):
                policy = self.workspace/bindings['output']/'policy.py'
                policy.write_text(policy.read_text()+'\nFIXTURE_REVISION = 2\n')
            return result

    _, root, report = run_fixture(tmp_path, agent=LaterEvidenceAgent, executor=LaterSuccessExecutor,
                                 settings={'inner_mode':'privileged', 'outer_rounds':5})
    task = root/'tasks/task_01_banana_plate'
    if success_stage.startswith('probe'):
        assert len(report['history']) == 5
        assert requested
        stages = read_json(task/'stage_index.json')['stages']
        assert not any('_probe_' in name or '_actor_' in name for name in stages)
        assert report['history'][1]['sessions'][seen_tools[-1]]['boundary_status'] == 'needs_outer_repair'
        return
    assert len(report['history']) == 2
    final = report['history'][-1]
    assert final['stop_reason'] == 'all development scenes succeeded after entering inner and outer evolution'
    assert final['inner_obligation']['status'] == ('completed' if success_stage == 'probe_after_sibling' else 'not_required_development_success')
    assert final['inner_obligation']['completed_sessions'] == (1 if success_stage == 'probe_after_sibling' else 0)
    if success_stage != 'probe_after_sibling':
        assert final['inner_obligation']['actor_attempts'] == (0 if success_stage == 'scaffold' else 1)
    assert not list((task/'model_stages').glob('outer_003*'))
    if requested:
        assert not list((task/'model_stages').glob(requested[0].replace('actor_001','actor_002')+'*'))
    assert report['mechanism_acceptance']['passed']
    assert all(read_json(task/'stage_index.json')['stages'][s]['status']=='complete' for s in ['validation','heldout'])


@pytest.mark.parametrize('only_invalid', [False, True])
def test_first_scaffold_success_does_not_skip_mandatory_candidate_search(tmp_path, only_invalid):
    from robolab.benchmark.aspire_execution import summarize

    class InitialScaffoldSuccess(FactExecutor):
        def evaluate(self, codes, seeds, output, phase, **kwargs):
            result = super().evaluate(codes, seeds, output, phase, **kwargs)
            if output.name == 'outer_001_scaffold_control':
                for row in result['candidates']:
                    for trial in row['trials']: trial['task_completed'] = True
                    row.update(summarize(row['trials'], seeds))
                write_json(output/'iter_summary.json', result)
            return result

    class BadThenValid(TeacherAgent):
        def run(self, stage, template, bindings):
            result = super().run(stage, template, bindings)
            output = self.workspace/bindings['output']
            if stage == 'outer_001_plan':
                plan = read_json(output/'plan.json'); plan['policy_issue'] = 'Controlled first caller revision'
                write_json(output/'plan.json', plan)
            if stage.startswith('outer_001_policy_'):
                policy = output/'policy.py'; policy.write_text(policy.read_text()+'\nFIXTURE_REVISION = 1\n')
            if stage == 'outer_001_t001_actor_001' or only_invalid and stage.startswith('outer_001_t001_actor_'):
                (output/'tools/t001.py').write_text('def run(inputs): return inputs["x"] + None\n')
            return result

    _, root, report = run_fixture(tmp_path, agent=BadThenValid, executor=InitialScaffoldSuccess,
                                 settings={'inner_mode':'privileged', 'outer_rounds':2,
                                           'max_tools_per_outer':1, 'tool_candidates_per_outer':1})
    task = root/'tasks/task_01_banana_plate'
    session = report['history'][0]['sessions']['t001']
    assert len(report['history']) == (1 if only_invalid else 2)
    assert len(session['submissions']) == 3
    assert session['closure_status'] == ('inner_incomplete' if only_invalid else 'completed')
    stages = read_json(task/'stage_index.json')['stages']
    assert 'outer_001_t001_actor_001_live' not in stages
    if only_invalid:
        assert report['history'][0]['inner_obligation']['status'] == 'inner_incomplete'
        assert not report['mechanism_acceptance']['passed']
    else:
        assert not session['development_complete']
        assert not any('_actor_' in name for name in stages)
        assert list((task/'model_stages').glob('outer_001_t001_actor_003*'))
        assert report['history'][1]['baseline'] == report['history'][0]['retained']
    assert not list((task/'model_stages').glob('outer_001_t002*'))


def test_full_offline_candidate_budget_does_not_require_simulation_slots():
    settings = resolve_method({'inner_mode':'privileged', 'actor_submissions_per_tool':3,
                               'inner_simulations_per_tool':0})
    assert settings['actor_submissions_per_tool'] == 3
    with pytest.raises(ValueError, match='inner_simulations_per_tool'):
        resolve_method({'inner_mode':'privileged','inner_simulations_per_tool':1})


def test_successful_development_reuse_preserves_native_sources_on_resume(tmp_path):
    from policies.ours.campaign import OursCampaign
    controller = OursCampaign.__new__(OursCampaign)
    controller.seeds = {'development':[1,2,3,4]}
    root = tmp_path/'task'
    native = root/'executions/inner_live/iter_summary.json'
    row = {'candidate':'candidate','complete':True,'trial_count':4,'success_count':4,
           'execution_success_count':4,
           'trials':[{'instance_id':s,'task_completed':True,'execution_success':True,
                      'status':'complete','artifact_dir':f'/native/seed_{s}'} for s in [1,2,3,4]]}
    write_json(native, {'candidates':[row]})
    write_json(root/'stage_index.json', {'stages':{'inner_live':{
        'phase':'ours_development','status':'complete','seeds':[1,2,3,4],
        'candidates':['candidate'],'summary':str(native),'kind':'ours_development'}}})
    first = controller._reuse_development({'root':root}, {'candidate':{}}, 'outer_001')
    resumed = controller._reuse_development({'root':root}, {'candidate':{}}, 'outer_001')
    assert resumed['reused_source_stages'] == first['reused_source_stages'] == {'candidate':'inner_live'}
    assert resumed['candidates'][0]['trials'] == row['trials']


def test_development_reuse_keeps_recorded_four_seed_scaffold_after_later_noisy_reset(tmp_path):
    from copy import deepcopy
    from policies.ours.campaign import OursCampaign
    from policies.ours.inner.loop import development_completion
    controller = OursCampaign.__new__(OursCampaign)
    controller.seeds = {'development':[1,2,3,4]}
    root = tmp_path/'task'
    old = {'candidate':'scaffold','complete':True,'trial_count':4,'success_count':4,
           'execution_success_count':4,'trials':[{'instance_id':s, 'task_completed':True,
           'execution_success':True,'status':'complete'} for s in [1,2,3,4]]}
    latest = deepcopy(old)
    latest['success_count'] = 2
    for trial in latest['trials'][2:]: trial['task_completed'] = False
    candidate = deepcopy(latest) | {'candidate':'candidate'}
    stages = {}
    for stage, rows in [('first_pair', [old, candidate]), ('later_pair', [latest, candidate])]:
        path = root/'executions'/stage/'iter_summary.json'
        write_json(path, {'candidates':rows})
        stages[stage] = {'phase':'ours_development','status':'complete','seeds':[1,2,3,4],
                         'candidates':['scaffold','candidate'],'summary':str(path),'kind':'ours_development'}
    write_json(root/'stage_index.json', {'stages':stages})
    reused = controller._reuse_development({'root':root}, {'scaffold':{},'candidate':{}}, 'outer_001')
    assert reused['reused_source_stages'] == {'scaffold':'first_pair','candidate':'later_pair'}
    assert next(r for r in reused['candidates'] if r['candidate']=='scaffold')['success_count'] == 4
    assert development_completion({'candidate':{'live_trials':candidate['trials'],
        'live_baseline_trials':old['trials']}}, 'scaffold', [1,2,3,4]) == {
            'version':'scaffold','report_candidate':'candidate','side':'baseline'}
