import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from policies.ours.config import resolve_method
from policies.ours.artifacts import read_json, seal_bundle, collect_cases
from tests.ours.helpers import package, FixtureAgent, FixtureExecutor, FastRunner
from policies.ours.campaign import OursCampaign
from policies.ours.offline import OfflineRunner
from policies.ours.runtime import encode, decode
from policies.ours_family.execution import OursTrialExecutor
from robolab.benchmark.aspire_execution import digest, summarize, write_json
from robolab.benchmark.unified import ROOT, resolve


def test_method_resolution_preserves_shared_config_and_default_methods():
    configs = [resolve(ROOT / 'configs/benchmark/default.yaml', name) for name in ('aspire', 'capx', 'ours')]
    for key in ('runtime', 'model', 'services', 'seeds', 'selected_tasks', 'task_assets'):
        assert configs[0][key] == configs[1][key] == configs[2][key]
    assert 'ours' not in configs[0] and 'ours' not in configs[1]
    assert 'policies/ours/campaign.py' in configs[2]['source_sha256']
    assert 'policies/ours/prompts/critic.md' in configs[2]['source_sha256']
    with pytest.raises(ValueError):
        resolve_method({'outer_candidates': 1})
    with pytest.raises(ValueError):
        resolve_method({'other': True})


def test_ours_settings_do_not_change_existing_method_resume_identity(tmp_path):
    import yaml
    raw = yaml.safe_load((ROOT / 'configs/benchmark/default.yaml').read_text())
    raw['ours'] = {'outer_rounds': 1}
    path = tmp_path / 'with_ours.yaml'; path.write_text(yaml.safe_dump(raw))
    for architecture in ('aspire', 'capx'):
        assert resolve(path, architecture) == resolve(ROOT / 'configs/benchmark/default.yaml', architecture)


def test_ours_native_command_has_separate_identity_and_evaluation_isolation(tmp_path):
    from policies.aspire_family.persistent_evaluate import parse_frozen_command
    config = resolve(ROOT / 'configs/benchmark/default.yaml', 'ours')
    code = tmp_path / 'code.py'; code.write_text('pass\n')
    executor = OursTrialExecutor(config, config['selected_tasks'][0], [0], task_tmp=tmp_path / 'scratch', workspace=tmp_path)
    try:
        command = executor._command(code, 9, tmp_path / 'run', 'ours_heldout', False)
        args, rest = parse_frozen_command(command)
        assert args.result_architecture == 'ours'
        assert args.protocol == 'ours_heldout'
        assert '--record-video' in rest
        assert 'ours_heldout' in executor.evaluation_phases and 'ours_development' not in executor.evaluation_phases
    finally:
        executor.close()


def test_frozen_bundle_dependencies_survive_isolated_evaluation_and_resume(tmp_path):
    from robolab.benchmark.aspire_execution import prepare_program_files
    from robolab.benchmark.readonly_evidence import bind_task_tmp, reference_bindings
    config = resolve(ROOT / 'configs/benchmark/default.yaml', 'ours')
    workspace = tmp_path / 'actor'
    for name in ('inputs', 'outputs', 'evidence'):
        (workspace / name).mkdir(parents=True)
    task_tmp = tmp_path / 'scratch'
    bind_task_tmp(workspace, task_tmp)
    (workspace / 'inputs/value.txt').write_text('development input')
    source = workspace / 'outputs/version'; source.mkdir()
    package(source, 1)
    destination = tmp_path / 'bundles/version'
    bundle = seal_bundle(source, destination, config['ours'])
    snapshot = destination / 'workspace'
    assert snapshot in reference_bindings(workspace)
    prepare_program_files(snapshot, task_tmp / 'aspire-program-old')
    (task_tmp / 'scratch.txt').write_text('development only')
    # Existing runs sealed before dependency registration must recover on resume.
    (workspace / '.readonly-evidence.json').unlink()
    assert seal_bundle(source, destination, config['ours']) == bundle
    executor = OursTrialExecutor(config, config['selected_tasks'][0], [0],
                                 task_tmp=task_tmp, workspace=workspace)
    try:
        output = tmp_path / 'evaluation'; output.mkdir()
        copied = executor._evaluation_tmp(output)
        assert not (copied / 'aspire-program-old/inputs/value.txt').exists()
        (copied / 'scratch.txt').write_text('evaluation change')
        assert (task_tmp / 'scratch.txt').read_text() == 'development only'
        (task_tmp / 'private').symlink_to('/etc', target_is_directory=True)
        blocked = tmp_path / 'blocked'; blocked.mkdir()
        with pytest.raises(PermissionError):
            executor._evaluation_tmp(blocked)
    finally:
        executor.close()


def test_tool_actor_snapshots_survive_evaluation_without_sharing_private_scratch(tmp_path, monkeypatch):
    from robolab.benchmark.aspire_execution import prepare_program_files
    from robolab.benchmark.readonly_evidence import bind_task_tmp, reference_bindings
    config = resolve(ROOT / 'configs/benchmark/default.yaml', 'ours')
    task_root = tmp_path / 'task'
    outer = task_root / 'actors/actor/workspace'
    tool = task_root / 'actors/tool_t001/workspace'
    for workspace in (outer, tool):
        for name in ('inputs', 'outputs', 'evidence'):
            (workspace / name).mkdir(parents=True)
    task_tmp = task_root / 'tmp'
    private_tmp = task_root / 'tool_t001-tmp'
    bind_task_tmp(outer, task_tmp)
    bind_task_tmp(tool, private_tmp)
    (private_tmp / 'secret.txt').write_text('private role scratch')
    (tool / 'inputs/value.txt').write_text('published tool input')
    source = tool / 'outputs/candidate'
    package(source, 1)
    destination = task_root / 'bundles/candidate'
    seal_bundle(source, destination, config['ours'])
    snapshot = destination / 'workspace'
    assert snapshot not in reference_bindings(outer)
    prepare_program_files(snapshot, task_tmp / 'aspire-program-old')
    executor = OursTrialExecutor(config, config['selected_tasks'][0], [0],
        task_tmp=task_tmp, workspace=outer)
    try:
        output = task_root / 'validation'; output.mkdir()
        copied = executor._evaluation_tmp(output)
        assert not (copied / 'aspire-program-old/inputs/value.txt').exists()
        assert snapshot in reference_bindings(outer)
        assert private_tmp not in reference_bindings(outer)
        # Exercise concurrent publication with a widened overlap, rather than
        # relying on the filesystem race reproducing by chance.
        import concurrent.futures
        import threading
        import time
        import policies.ours_family.execution as execution
        original = execution.register_public_files
        active = 0
        peak = 0
        guard = threading.Lock()
        def publish(workspace, snapshots):
            nonlocal active, peak
            with guard:
                active += 1
                peak = max(peak, active)
            try:
                time.sleep(0.01)
                return original(workspace, snapshots)
            finally:
                with guard:
                    active -= 1
        monkeypatch.setattr(execution, 'register_public_files', publish)
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            copies = list(pool.map(executor._evaluation_tmp, [output] * 8))
        assert peak == 1 and all(p == copied for p in copies)
        (task_tmp / 'private-role').symlink_to('../tool_t001-tmp', target_is_directory=True)
        blocked = task_root / 'blocked'; blocked.mkdir()
        with pytest.raises(PermissionError):
            executor._evaluation_tmp(blocked)
    finally:
        executor.close()


def test_bundle_cannot_redirect_controller_writes_outside_actor_workspace(tmp_path):
    workspace = tmp_path / 'actor'
    (workspace / 'inputs').mkdir(parents=True)
    (workspace / 'outputs').mkdir()
    private = tmp_path / 'private'; private.mkdir()
    (private / 'policy.py').write_text('pass\n')
    (private / 'tool.py').write_text('def run(inputs): return inputs\n')
    source = workspace / 'outputs/proposal'; source.symlink_to(private, target_is_directory=True)
    with pytest.raises(ValueError):
        seal_bundle(source, tmp_path / 'frozen/v1', resolve_method({}))
    assert not (private / 'ours_runtime.py').exists()


def test_ours_structured_results_are_not_aspire_results(tmp_path):
    from policies.aspire_family.evaluate import _write_benchmark_results
    run = tmp_path / 'run'; run.mkdir()
    native = run / 'trial_01_sandboxrc_0_reward_1.000_taskcompleted_1'; native.mkdir()
    (native / 'code.py').write_text('pass\n')
    generated = run / 'config.yaml'; generated.write_text('trials: 1\n')
    args = SimpleNamespace(result_architecture='ours', protocol='ours_heldout', model='test',
        evaluation_mode='fast', instance_ids=[9], task_file=ROOT / 'robolab/tasks/apple_plate.py',
        service_config=ROOT / 'configs/agent_tools/services_local_models.yaml')
    result = read_json(_write_benchmark_results(args=args, task_name='task', run_output_dir=run,
        generated_config=generated, elapsed_time_s=1., run_error=None))
    assert set(result['architectures']) == {'ours'}
    assert result['architectures']['ours']['protocols']['ours_heldout']['success_count'] == 1


def test_frozen_ours_policy_executes_in_shared_policy_process(tmp_path):
    import time
    from robolab.benchmark.aspire_execution import prepare_program_files
    from robolab.benchmark.policy_execution import PolicyProcess
    workspace = tmp_path / 'actor'
    for name in ('inputs', 'outputs', 'evidence'):
        (workspace / name).mkdir(parents=True)
    source = workspace / 'outputs/proposal'; source.mkdir()
    package(source, 1)
    (source / 'policy.py').write_text('from runtime import call_tool\nrecord_result(call_tool("t001", {"x":3, "budget":2}, call_site_id="main"))\n')
    (source / 'tools/t001.py').write_text('def run(inputs): return inputs["x"] * 2\n')
    bundle = seal_bundle(source, tmp_path / 'frozen/v1', resolve_method({}))
    context = read_json(Path(bundle['code']).with_name('code.py.context.json'))
    program = tmp_path / 'replay'
    prepare_program_files(Path(context['working_directory']), program)
    scratch = tmp_path / 'scratch'; scratch.mkdir()
    imports = program / Path(context['import_directory']).relative_to(context['working_directory'])
    process = PolicyProcess(program, imports, task_tmp=scratch)
    observed = []
    deadline = time.monotonic() + 40
    def check():
        if time.monotonic() > deadline:
            raise TimeoutError('fixture policy process deadline')
    try:
        result = process.execute(Path(bundle['code']).read_text(), {}, {}, {'record_result': observed.append}, check, {})
        assert result['ok'], result
        assert observed == [6]
        case = read_json(program / 'outputs/ours_trace/calls/t001/00000001.json')
        assert decode(case['inputs']) == {'x': 3, 'budget': 2} and decode(case['output']) == 6
        (source / 'tools/t001.py').write_text('def run(inputs): return -1\n')
        assert digest(Path(bundle['files']['tools/t001.py'])) == bundle['hashes']['tools/t001.py']
    finally:
        process.close()


def test_unified_entry_dispatches_ours_without_starting_aspire(monkeypatch, tmp_path):
    import builtins
    import os
    import sys
    from scripts import benchmark
    from policies.ours import campaign
    from robolab.benchmark import aspire
    config = resolve(ROOT / 'configs/benchmark/default.yaml', 'ours', tasks=['task_01_banana_plate'])
    config['deployment']['python'] = sys.executable
    monkeypatch.setattr(benchmark, 'resolve', lambda *a, **kw: config)
    monkeypatch.setattr(benchmark, 'check', lambda c: [])
    lease = benchmark.benchmark_lease
    monkeypatch.setattr(benchmark, 'benchmark_lease', lambda c, owner: lease(
        c, owner, lock_path=tmp_path / 'lock', resource_dir=tmp_path / 'resource-locks'))
    class Mps:
        def __init__(self, *args): pass
        def environment(self, env): return env
        def close(self): pass
    class Campaign:
        def __init__(self, config, root):
            assert root.name == 'ours'
        def run(self):
            assert os.environ['DSH_MODEL_POOL_URL'].startswith('http://127.0.0.1:')
            return 0
        def cancel(self): pass
    def forbidden(*a, **kw):
        raise AssertionError('ASPIRE method should not be started')
    monkeypatch.setattr(benchmark, 'MpsPool', Mps)
    monkeypatch.setattr(campaign, 'OursCampaign', Campaign)
    monkeypatch.setattr(aspire, 'AspireCampaign', forbidden)
    before = dict(os.environ)
    assert benchmark.main(['run', '--architecture', 'ours', '--output', str(tmp_path / 'run')]) == 0
    assert dict(os.environ) == before
    assert read_json(tmp_path / 'run/run.json')['architecture'] == 'ours'



def run_fixture(tmp_path, *, agent=FixtureAgent, settings=None, executor=FixtureExecutor):
    config=resolve(ROOT/'configs/benchmark/default.yaml','ours',tasks=['task_01_banana_plate'],gpus=[[0]])
    # These fixtures exercise the retained historical critic protocol. The
    # privileged protocol has separate fact-capture and live-feedback tests.
    config['ours']=resolve_method({'inner_mode': 'critic', 'outer_flow': 'legacy'} | (settings or {}))
    root=tmp_path/'ours'
    campaign=OursCampaign(config,root,executor_type=executor,agent_type=agent,offline_type=FastRunner)
    assert campaign.run()==0,read_json(root/'state.json')
    return config,root,read_json(root/'tasks/task_01_banana_plate/report.json')


def test_selected_result_stays_bound_to_selected_policy_when_control_ranks_first(tmp_path):
    from copy import deepcopy
    from tests.ours.test_privileged_inner import FactExecutor, TeacherAgent

    class RankedControlExecutor(FactExecutor):
        def evaluate(self, codes, seeds, output, phase, **kwargs):
            result = super().evaluate(codes, seeds, output, phase, **kwargs)
            if phase == 'ours_heldout':
                # The Fix adapter adds a control; the shared evaluator ranks
                # returned rows by score, independently of input dictionary order.
                control = deepcopy(result['candidates'][0])
                control['candidate'] = 'fix_control'
                for trial in control['trials']:
                    trial.update(task_completed=True, reward=1., execution_wall_seconds=37.)
                control.update(summarize(control['trials'], seeds))
                result['candidates'].insert(0, control)
                write_json(output/'iter_summary.json', result)
            return result

    _, root, report = run_fixture(tmp_path, agent=TeacherAgent, executor=RankedControlExecutor,
        settings={'inner_mode': 'privileged', 'outer_rounds': 1, 'max_tools_per_outer': 1,
                  'tool_candidates_per_outer': 1, 'actor_submissions_per_tool': 1})
    selected = report['selected']['version']
    assert report['heldout']['candidates'][0]['candidate'] == 'fix_control'
    expected = next(row for row in report['heldout']['candidates'] if row['candidate'] == selected)
    document = read_json(root/'tasks/task_01_banana_plate/selected_result.json')
    task = document['architectures']['ours']['protocols']['ours_heldout']['tasks']['task_01_banana_plate']
    assert len(task['trials']) == len(expected['trials'])
    assert [{key: trial[key] for key in original} for trial, original
            in zip(task['trials'], expected['trials'])] == expected['trials']


def test_promoted_skill_survives_library_move_and_original_run_removal(tmp_path):
    import shutil
    import threading
    from policies.ours.artifacts import verify_bundle
    from policies.ours.skills import relocate_library
    from policies.ours.registry import fingerprint
    original = tmp_path / 'original'
    workspace = original / 'actor'
    for name in ('inputs', 'outputs', 'evidence'):
        (workspace / name).mkdir(parents=True)
    source = workspace / 'outputs/base'
    package(source, 1)
    bundle = seal_bundle(source, original / 'bundles/base', resolve_method({}))
    reference = original / 'reference.py'
    reference.write_text('def run(inputs): return inputs["x"]\n')
    bundle['extraction_references'] = {'t001': {'source': str(reference), 'source_hash': fingerprint(reference.read_text())}}
    critic_source = original / 'critic.py'
    critic_source.write_text('def assess(inputs, output, context): return {"status":"unknown"}\n')
    critic = {'source': str(critic_source), 'tool_id': 't001', 'contexts': {'main': 'old-context'},
              'status': 'calibrated', 'calibrated': True, 'code_sha256': digest(critic_source),
              'calibration_id': 'old-calibration', 'evaluation_spec': {'purpose': 'saved rule'},
              'evaluation_spec_hash': 'old-spec', 'checks': {'verified_metrics': []},
              'comparison': {'private_calibration_labels': 'MUST_NOT_EXPORT'}}
    campaign = object.__new__(OursCampaign)
    campaign.root, campaign.skills, campaign.guard = original, original / 'skills', threading.Lock()
    campaign._promote({'task_id': 'task'}, bundle, {'t001': critic},
                      {'success_count': 1, 'success_rate': .25})
    relocated = tmp_path / 'relocated'
    shutil.copytree(campaign.skills, relocated)
    relocate_library(relocated)
    for directory in (original, *[p for p in original.rglob('*') if p.is_dir()]):
        directory.chmod(0o755)
    shutil.rmtree(original)
    manifest = next(relocated.glob('*/*/bundle.json'))
    restored = verify_bundle(read_json(manifest))
    assert restored['code'] == restored['files']['code.py']
    assert Path(restored['code']).is_file()
    context = read_json(Path(restored['code']).with_name('code.py.context.json'))
    assert Path(context['working_directory']).is_dir()
    assert Path(context['import_directory']).is_dir()
    ref = restored['extraction_references']['t001']
    assert fingerprint(Path(ref['source']).read_text()) == ref['source_hash']
    state = read_json(manifest.parent / 'critics/t001/state.json')
    assert not state['calibrated'] and state['status'] == 'diagnostic_only'
    assert Path(state['source']).is_file() and state['evaluation_spec']['purpose'] == 'saved rule'
    assert 'MUST_NOT_EXPORT' not in json.dumps(state)
    assert str(original) not in json.dumps(restored)


def test_full_five_by_three_by_three_independent_branches_and_resume(tmp_path):
    FixtureAgent.calls=[];FixtureExecutor.calls=[]
    config,root,report=run_fixture(tmp_path)
    assert len(report['history'])==5
    actor=[s for role,s in FixtureAgent.calls if role.startswith('tool_') and '_actor_' in s]
    assert len(actor)==45
    learning=report['costs']['inner_learning']
    assert learning['actor_attempts']==45 and learning['tool_sessions']==15
    assert learning['shortlisted_tool_branches']==15
    assert learning['candidates_pruned_before_simulation']>0
    assert learning['tool_branches_promoted']==5
    assert learning['critic_model_attempts']>0
    task=root/'tasks/task_01_banana_plate'
    planning=task/'actors/actor/workspace/inputs/outer_005_plan_context.json'
    assert planning.stat().st_size < 100_000
    context=read_json(planning)
    assert {e['version'] for e in context['development']['executions']}=={report['history'][4]['baseline']}
    assert {e['seed'] for e in context['development']['executions']}=={1,3}
    assert context['development_archives']
    assert all('dependencies' not in json.dumps(event) for event in context['tool_history'])
    for round in report['history']:
        assert len(round['sessions'])==3
        assert len(round['evaluated'])==4
        scaffold=read_json(task/'bundles'/round['scaffold']/'bundle.json')
        for tid,session in round['sessions'].items():
            assert len(session['submissions'])==3
            candidate=read_json(task/'bundles'/session['complete_candidate_bundle_id']/'bundle.json')
            assert candidate['scaffold_id']==scaffold['version']
            assert candidate['hashes']['policy.py']==scaffold['hashes']['policy.py']
            for other in scaffold['registry']['tools']:
                assert (candidate['hashes'][f'tools/{other}.py']!=scaffold['hashes'][f'tools/{other}.py'])==(other==tid)
        assert round['feedback']['tools']
    before=(len(FixtureAgent.calls),len(FixtureExecutor.calls))
    assert OursCampaign(config,root,executor_type=FixtureExecutor,agent_type=FixtureAgent,offline_type=FastRunner).run()==0
    assert before==(len(FixtureAgent.calls),len(FixtureExecutor.calls))
    # A crash between task completion and task-state commit must also be idempotent.
    write_json(root/'state.json',{'architecture':'ours','tasks':{'task_01_banana_plate':{'status':'failed'}}})
    assert OursCampaign(config,root,executor_type=FixtureExecutor,agent_type=FixtureAgent,offline_type=FastRunner).run()==0
    assert before==(len(FixtureAgent.calls),len(FixtureExecutor.calls))
    assert all(e['seed'] in (1,2,3,4) for e in read_json(task/'archive.json')['executions'])


def test_policy_handoff_does_not_change_siblings_and_repaired_next_round(tmp_path):
    class Agent(FixtureAgent):
        def run(self,stage,template,facts):
            output=self.workspace/facts['output']
            if facts.get('mode')=='inner_tool' and stage.startswith('outer_001_t001'):
                self.calls.append((self.role,stage))
                feedback=read_json(self.workspace/facts['feedback'])
                write_json(output/'decision.json',{'action':'boundary_repair','evidence':'actual call','reason':'caller order',
                    'evidence_refs':[feedback['cases']['cases'][0]['id']], 'missing_inputs':[],
                    'missing_output_control':['caller execution order'], 'required_source_region':'policy.py:2-2'})
                return {}
            if template=='outer.md' and stage.startswith('outer_002'):
                from .helpers import discovery_plan
                feedback=read_json(self.workspace/facts['feedback'])
                feedback['_workspace']=str(self.workspace)
                plan=discovery_plan(feedback, policy_issue='repair caller ordering')
                plan['tool_targets']=[t for t in plan['tool_targets'] if t['tool_id']!='t001']
                next(c for c in plan['tool_candidates'] if c['source_ref']=='tool:t001')['disposition']='not_relevant'
                write_json(output/'plan.json',plan)
                return {}
            if facts.get('mode')=='policy_prepare':
                self.calls.append((self.role,stage))
                with (output/'policy.py').open('a') as f:f.write('POLICY_REPAIRED = True\n')
                feedback=read_json(self.workspace/facts['feedback'])
                write_json(output/'plan.json',feedback['plan']|{'policy_issue':None})
                return {}
            return super().run(stage,template,facts)
    _,_,report=run_fixture(tmp_path,agent=Agent,settings={'outer_rounds':2})
    first,second=report['history']
    assert first['sessions']['t001']['status']=='boundary_failed'
    assert first['sessions']['t001']['closure_status']=='boundary_failed'
    assert first['inner_obligation']['status']=='inner_incomplete'
    assert first['pending_policy_repairs']
    assert len(first['sessions']['t002']['submissions'])==3
    assert second['scaffold']!=second['baseline']
    assert len(second['evaluated'])==4
    assert second['budget']['events']['outer_002_policy_001']['kind']=='policy'


def test_critic_handoff_forwards_bound_training_request_and_rescores_all_candidates(tmp_path):
    class Agent(FixtureAgent):
        def run(self,stage,template,facts):
            if facts.get('mode')=='inner_tool' and stage.endswith('_actor_002'):
                feedback=read_json(self.workspace/facts['feedback'])
                write_json(self.workspace/facts['output']/'decision.json',{
                    'action':'critic_repair','evidence':'training output conflicts with metric direction',
                    'reason':'check direction against captured input reference',
                    'evidence_refs':[feedback['cases']['cases'][0]['id']]})
                return {}
            if self.role=='critic' and stage.endswith('_critic_repair'):
                diagnostics=read_json(self.workspace/facts['diagnostic_feedback'])
                request=json.loads(diagnostics['revision_reason'])
                assert request['reason']=='check direction against captured input reference'
                assert request['evidence']=='training output conflicts with metric direction'
                training=read_json(self.workspace/facts['training_archive'])
                assert request['evidence_refs']
                assert set(request['evidence_refs']) <= {c['id'] for c in training['cases']}
                assert all(e['seed'] in (1,3) for e in training['executions'])
            return super().run(stage,template,facts)
    _,root,report=run_fixture(tmp_path,agent=Agent,settings={'outer_rounds':1})
    for session in report['history'][0]['sessions'].values():
        assert len(session['submissions'])==3
        assert session['critic']['generation_attempted']
        reports=[read_json(Path(p)) for p in session['offline_replay_reports'].values()]
        assert len({r['identity']['critic'] for r in reports})==1
    critic_events=[e for e in report['history'][0]['budget']['events'].values() if e['kind']=='critic']
    assert len(critic_events)==9
    assert all(sum(e['tool_id']==tid for e in critic_events)==3 for tid in report['history'][0]['sessions'])


def test_old_protocol_rejected_without_modifying_old_output(tmp_path):
    config=resolve(ROOT/'configs/benchmark/default.yaml','ours',tasks=['task_01_banana_plate'])
    path=tmp_path/'tasks/task_01_banana_plate/protocol.json'
    write_json(path,{'version':2}); original=path.read_bytes()
    with pytest.raises(ValueError,match='legacy'):
        OursCampaign(config,tmp_path)
    assert path.read_bytes()==original
    assert not (tmp_path/'skill-library').exists()


def test_partial_round_resume_preserves_used_slots_and_frozen_critic(tmp_path,monkeypatch):
    FixtureAgent.calls=[];FixtureExecutor.calls=[]
    config=resolve(ROOT/'configs/benchmark/default.yaml','ours',tasks=['task_01_banana_plate'],gpus=[[0]])
    config['ours']=resolve_method({'inner_mode':'critic', 'outer_rounds':1})
    root=tmp_path/'ours';original=OursCampaign._submit
    crashed=[False]
    def interrupt(self,ctx,stage,*args,**kwargs):
        result=original(self,ctx,stage,*args,**kwargs)
        if stage=='outer_001_t001_actor_002' and not crashed[0]:
            crashed[0]=True;raise RuntimeError('fixture interruption after durable submission')
        return result
    monkeypatch.setattr(OursCampaign,'_submit',interrupt)
    assert OursCampaign(config,root,executor_type=FixtureExecutor,agent_type=FixtureAgent,offline_type=FastRunner).run()==1
    monkeypatch.setattr(OursCampaign,'_submit',original)
    assert OursCampaign(config,root,executor_type=FixtureExecutor,agent_type=FixtureAgent,offline_type=FastRunner).run()==0,read_json(root/'state.json')
    stages=[stage for role,stage in FixtureAgent.calls if role.startswith('tool_') and '_actor_' in stage]
    assert len(stages)==len(set(stages))==9


def test_available_tools_cannot_escape_inner_loop_by_pure_policy_repair(tmp_path):
    class Agent(FixtureAgent):
        def run(self,stage,template,facts):
            result=super().run(stage,template,facts) if facts.get('mode')!='policy_prepare' else {}
            output=self.workspace/facts['output']
            if template=='outer.md':
                write_json(output/'plan.json',{'policy_issue':'control flow repair','tool_targets':[]})
            if facts.get('mode')=='policy_prepare':
                with (output/'policy.py').open('a') as f:f.write('REPAIRED = True\n')
                write_json(output/'plan.json',{'policy_issue':None,'tool_targets':[]})
            return result
    config=resolve(ROOT/'configs/benchmark/default.yaml','ours',tasks=['task_01_banana_plate'],gpus=[[0]])
    config['ours']=resolve_method({'outer_rounds':1})
    root=tmp_path/'ours'
    campaign=OursCampaign(config,root,executor_type=FixtureExecutor,agent_type=Agent,offline_type=FastRunner)
    assert campaign.run()==1
    task=root/'tasks/task_01_banana_plate'
    failure=read_json(task/'rounds/001_discovery_failure.json')
    assert len(failure['failures'])==2
    assert sum(e['kind']=='policy' for e in failure['budget']['events'].values())==2
    assert not (task/'rounds/001.json').exists()


def test_illegal_tool_edit_is_rejected_and_consumes_each_slot(tmp_path):
    class Agent(FixtureAgent):
        def run(self,stage,template,facts):
            result=super().run(stage,template,facts)
            if facts.get('mode')=='inner_tool':
                with (self.workspace/facts['output']/'policy.py').open('a') as f:f.write('ILLEGAL = True\n')
            return result
    _,_,report=run_fixture(tmp_path,agent=Agent,settings={'outer_rounds':1})
    for session in report['history'][0]['sessions'].values():
        assert len(session['submissions'])==3
        assert all(s['status']=='invalid' for s in session['submissions'])
        assert session['complete_candidate_bundle_id'] is None


def test_inner_collect_evidence_never_spends_outer_probe_budget(tmp_path):
    class Agent(FixtureAgent):
        def run(self,stage,template,facts):
            if facts.get('mode')=='inner_tool' and stage.endswith('_actor_001'):
                write_json(self.workspace/facts['output']/'decision.json',{
                    'action':'collect_evidence','evidence':'actual trace','reason':'need fresh captured inputs'})
                return {}
            return super().run(stage,template,facts)
    _,root,report=run_fixture(tmp_path,agent=Agent,settings={'outer_rounds':1,'probes_per_outer':1})
    events=report['history'][0]['budget']['events']
    assert sum(e['kind']=='probe' for e in events.values())==0
    archive=read_json(root/'tasks/task_01_banana_plate/archive.json')
    assert not any(e['source_kind']=='probe_execution' for e in archive['executions'])
    assert len(report['history'][0]['sessions']['t001']['submissions'])==1
    assert len(report['history'][0]['sessions']['t002']['submissions'])==1


def test_skill_preserves_complete_execution_snapshot_and_per_tool_critic_scopes(tmp_path):
    class Executor(FixtureExecutor):
        def evaluate(self,codes,seeds,output,phase,**kwargs):
            result=super().evaluate(codes,seeds,output,phase,**kwargs)
            if phase=='ours_validation':
                for row in result['candidates']:
                    row['trials'][0]['task_completed']=True
                    row['success_count']=1;row['success_rate']=1/len(seeds)
                write_json(output/'iter_summary.json',result)
            return result
    _,root,report=run_fixture(tmp_path,executor=Executor,settings={'outer_rounds':1})
    skill=next((root/'skill-library/working/task_01_banana_plate').glob('*'))
    assert (skill/'workspace').is_dir() and (skill/'code.py.context.json').exists()
    metadata=read_json(skill/'provenance.json')
    assert len(metadata['critics'])==3
    context=read_json(skill/'code.py.context.json')
    assert Path(context['import_directory']).is_relative_to(skill)
    assert Path(context['import_directory']).is_dir()
    assert (skill/'critic_patterns').is_dir() and (skill/'lineage').is_dir()


def test_outer_and_preparation_share_lossless_ownership_normalization(tmp_path):
    class Agent(FixtureAgent):
        def run(self,stage,template,facts):
            if template=='outer.md':
                result=super().run(stage,template,facts)
                path=self.workspace/facts['output']/'plan.json';plan=read_json(path)
                plan['policy_issue']='repair caller ordering'
                for c in plan['tool_candidates']:
                    if c['disposition'] in ('select','extract'):
                        c['optimization']['preserved_semantics']=['scalar result','preserve input units']
                write_json(path,plan);return result
            if facts.get('mode')=='policy_prepare':
                feedback=read_json(self.workspace/facts['feedback'])
                assert 'discovery_error' not in feedback['plan']
                assert feedback['plan']['policy_issue']=='repair caller ordering'
                for c in feedback['plan']['tool_candidates']:
                    if c['disposition'] in ('select','extract'):
                        assert c['optimization']['preserved_semantics']=='scalar result\npreserve input units'
                result=super().run(stage,template,facts)
                path=self.workspace/facts['output']/'plan.json';prepared=read_json(path)
                ownership={c['source_ref']:c['optimization'] for c in feedback['plan']['tool_candidates']
                           if c['disposition'] in ('select','extract')}
                for c in prepared['tool_candidates']:
                    if c['source_ref'] in ownership:
                        c['optimization']=ownership[c['source_ref']]
                write_json(path,prepared);return result
            return super().run(stage,template,facts)
    _,_,report=run_fixture(tmp_path,agent=Agent,settings={'outer_rounds':1})
    assert report['history'][0]['inner_obligation']['status']=='completed'


def test_invalid_ownership_does_not_erase_original_policy_repair(tmp_path):
    class Agent(FixtureAgent):
        def run(self,stage,template,facts):
            if template=='outer.md':
                result=super().run(stage,template,facts)
                path=self.workspace/facts['output']/'plan.json';plan=read_json(path)
                plan['policy_issue']='repair caller ordering'
                next(c for c in plan['tool_candidates'] if c['disposition']=='select')['optimization']['evaluation_targets']=[]
                write_json(path,plan);return result
            if facts.get('mode')=='policy_prepare':
                feedback=read_json(self.workspace/facts['feedback'])
                assert feedback['plan']['policy_issue']=='repair caller ordering'
                assert 'evaluation_targets' in feedback['plan']['discovery_error']
            return super().run(stage,template,facts)
    _,_,report=run_fixture(tmp_path,agent=Agent,settings={'outer_rounds':1})
    assert report['history'][0]['inner_obligation']['status']=='completed'
