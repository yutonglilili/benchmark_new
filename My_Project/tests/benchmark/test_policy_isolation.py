from __future__ import annotations

from pathlib import Path
import sys

import pytest


ROOT = Path(__file__).resolve().parents[2]
ASPIRE_ROOT = ROOT / "policies/ASPIRE"
if str(ASPIRE_ROOT) not in sys.path:
    sys.path.insert(0, str(ASPIRE_ROOT))

from aspire.sim.cap.envs.tasks.base import SimpleExecutor, CodeExecutionEnvBase
from types import SimpleNamespace


def test_policy_uses_normal_python_files_imports_and_helpers(tmp_path):
    helper = tmp_path / 'helper.py'
    helper.write_text('def answer(): return 42\n')
    executor = SimpleExecutor(object(), {})
    result = executor.run("import sys, pathlib, tempfile\n"
        + f"sys.path.insert(0, {str(tmp_path)!r})\n"
        + "from helper import answer\n"
        + f"with open({str(tmp_path / 'result.txt')!r}, 'w') as f: f.write(str(answer()))\n"
        + "with tempfile.TemporaryDirectory(dir='/tmp') as scratch: pathlib.Path(scratch, 'probe').write_text('ok')\n"
        + "RESULT = answer()")
    assert result == {'ok': True, 'result': 42}
    assert (tmp_path / 'result.txt').read_text() == '42'


def test_normal_builtins_do_not_inject_private_backend_globals():
    env = CodeExecutionEnvBase.__new__(CodeExecutionEnvBase)
    env.cfg = SimpleNamespace(expose_backend_globals=False)
    env._apis = {}
    env._init_exec_globals()
    exec("import pathlib\nRESULT = pathlib.Path('/tmp').is_dir()", env._exec_globals)
    assert env._exec_globals['RESULT'] is True
    assert 'env' not in env._exec_globals and 'APIS' not in env._exec_globals


def test_resident_without_terminal_result_is_missing_and_resumable(tmp_path, monkeypatch):
    import json
    from robolab.benchmark.aspire import freeze
    from robolab.benchmark.aspire_execution import (
        TrialExecutor, ResidentInfrastructureTimeout, summarize,
    )
    from robolab.benchmark.unified import resolve

    workspace = tmp_path / 'workspace'
    (workspace / 'outputs').mkdir(parents=True)
    (workspace / 'inputs').mkdir()
    (workspace / 'evidence').mkdir()
    source = workspace / 'outputs/code.py'
    source.write_text('print("policy")\n')
    code = freeze(source, tmp_path / 'frozen/code.py')
    config = resolve(ROOT / 'configs/benchmark/default.yaml', 'aspire')
    executor = TrialExecutor(config, config['selected_tasks'][0], [0],
        task_tmp=tmp_path / 'tmp', workspace=workspace)
    calls = []

    def stalled(*args, **kwargs):
        calls.append(1)
        raise ResidentInfrastructureTimeout('No terminal result after policy deadline')

    monkeypatch.setattr(executor, '_worker_resident', lambda *args: SimpleNamespace(run=stalled))
    output = tmp_path / 'trial'
    try:
        row = executor.pool.submit(executor._run, code, 1, output, 'aspire_fix_loop', False).result()
        assert row['status'] == 'infrastructure_error'
        assert summarize([row], [1])['missing_seeds'] == [1]
        # Old interrupted rows have no native result either. Resume must retain
        # their attempt and execute the missing seed, rather than score it zero.
        row['status'] = 'policy_timeout'
        (output / 'trial-result.json').write_text(json.dumps(row))
        executor.pool.submit(executor._run, code, 1, output, 'aspire_fix_loop', False).result()
        assert len(calls) == 2
        assert (output / 'attempts/001/execution-result.json').is_file()
        assert (output / 'attempts/002/execution-result.json').is_file()
        assert summarize([row], [1])['success_rate'] is None
        # A native, finalized policy timeout remains a completed failed trial.
        native = dict(row, status='complete', task_completed=False, execution_success=False)
        assert summarize([native], [1])['missing_seeds'] == []
        assert summarize([native], [1])['success_rate'] == 0.
        (output / 'trial-result.json').write_text(json.dumps(native))
        cached = executor.pool.submit(executor._run, code, 1, output, 'aspire_fix_loop', False).result()
        assert cached['status'] == 'complete' and not cached['task_completed']
        assert len(calls) == 2
        assert not (output / 'attempts/003').exists()
    finally:
        executor.close()


@pytest.mark.parametrize('trial_started', [False, True])
def test_resident_deadline_preserves_owned_worker_stack(tmp_path, monkeypatch, trial_started):
    import io
    import subprocess
    import textwrap
    from robolab.benchmark import aspire_execution as execution

    # Exercise the real pipe, signal handler and process cleanup. The blocked
    # worker must stay an infrastructure failure, never become a scored trial.
    worker = textwrap.dedent('''\
        import faulthandler, json, signal, sys, time
        faulthandler.register(signal.SIGUSR1, file=sys.stderr, all_threads=True)
        request = json.loads(sys.stdin.readline())
        if sys.argv[1] == 'started':
            print('__ROBOLAB_PERSISTENT_EVENT__=' + json.dumps({
                'request_id': request['request_id'], 'event': 'trial_started'}), flush=True)
        def blocked_robot_call():
            time.sleep(60)
        blocked_robot_call()
    ''')
    process = subprocess.Popen(
        [sys.executable, '-c', worker, 'started' if trial_started else 'starting'],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, start_new_session=True)
    resident = execution.ResidentReplayExecutor(cwd=tmp_path, task_tmp=tmp_path / 'tmp')
    resident.process = process
    monkeypatch.setattr(resident, '_start', lambda: process)
    monkeypatch.setattr(execution, '_POLICY_RESULT_GRACE_SECONDS', 0)
    log = io.StringIO()
    try:
        with pytest.raises(execution.ResidentInfrastructureTimeout) as error:
            resident.run(['test-command'], log=log, timeout_seconds=1, startup_timeout_seconds=1)
        assert ('terminal result' if trial_started else 'startup/scene preparation') in str(error.value)
        assert 'blocked_robot_call' in log.getvalue()
        assert process.poll() is not None
        assert resident.process is None
    finally:
        resident.close(force=True)


def test_frozen_code_retains_actor_cwd_and_helper_import_location(tmp_path):
    import json
    from robolab.benchmark.aspire import freeze
    from robolab.benchmark.aspire_execution import TrialExecutor
    from robolab.benchmark.unified import resolve
    from policies.aspire_family.persistent_evaluate import parse_frozen_command, program_context
    workspace=tmp_path/'workspace'
    (workspace/'inputs').mkdir(parents=True);(workspace/'outputs').mkdir()
    (workspace/'outputs/context_helper.py').write_text('def answer(): return 17\n')
    (workspace/'inputs/value.txt').write_text('actor input')
    (workspace/'evidence').mkdir()
    (workspace/'evidence/value.txt').write_text('public evidence')
    source=workspace/'outputs/program.py'
    source.write_text("from context_helper import answer\nfrom pathlib import Path\nprint(Path('inputs/value.txt').read_text(), answer())\nprint(Path('evidence/value.txt').read_text())\n")
    frozen=freeze(source,tmp_path/'frozen/code.py')
    # Later Actor edits must not change the evaluated version's dependencies.
    (workspace/'outputs/context_helper.py').write_text('def answer(): return 99\n')
    (workspace/'inputs/value.txt').write_text('changed input')
    final=freeze(frozen,tmp_path/'final/code.py')
    config=resolve(ROOT/'configs/benchmark/default.yaml','aspire')
    executor=TrialExecutor(config,config['selected_tasks'][0],[0],task_tmp=tmp_path/'task/tmp',workspace=workspace)
    try:
        args,_=parse_frozen_command(executor._command(final,1,tmp_path/'trial','aspire_fix_loop',False))
    finally: executor.close()
    env=CodeExecutionEnvBase.__new__(CodeExecutionEnvBase)
    env.cfg=SimpleNamespace(expose_backend_globals=False);env._apis={}
    env._get_observation=lambda: {}
    env._init_exec_globals()
    env.execution_directory,env.import_directory=program_context(args, Path("/tmp"))
    cwd=Path.cwd()
    result=env._exec_user_code(final.read_text())
    assert result['ok'],result
    assert result['stdout']=='actor input 17\npublic evidence\n'
    # Scratch writes in one replay cannot alter either the frozen version or
    # the next replay's helper/input files.
    changed=env._exec_user_code("from pathlib import Path\nPath('outputs/context_helper.py').write_text('def answer(): return 2\\n')\n")
    assert changed['ok'],changed
    env._init_exec_globals()
    env.execution_directory,env.import_directory=program_context(args, Path("/tmp"))
    assert env._exec_user_code(final.read_text())['stdout']=='actor input 17\npublic evidence\n'
    env._init_exec_globals()
    assert Path.cwd()==cwd
    assert final.read_bytes()==source.read_bytes()


def test_resident_module_updates_between_trials_and_stays_live_within_repl(tmp_path):
    env = CodeExecutionEnvBase.__new__(CodeExecutionEnvBase)
    env.cfg = SimpleNamespace(expose_backend_globals=False)
    env._apis = {}
    env._get_observation = lambda: {}
    env.execution_directory = env.import_directory = tmp_path
    helper = tmp_path / 'resident_trial_helper.py'
    helper.write_text('value = 17\n')
    env._init_exec_globals()
    code = 'import resident_trial_helper\nRESULT = resident_trial_helper.value'
    assert env._exec_user_code(code)['result'] == 17
    helper.write_text('value = 99\n')
    assert env._exec_user_code(code)['result'] == 17  # same live REPL
    env._init_exec_globals()
    assert env._exec_user_code(code)['result'] == 99  # fresh trial
    second = tmp_path / 'candidate_B'
    second.mkdir()
    (second / helper.name).write_text('value = 23\n')
    env._init_exec_globals()
    env.execution_directory = env.import_directory = second
    assert env._exec_user_code(code)['result'] == 23
    env._init_exec_globals()
    # Namespace packages have no __file__; retaining their old search path
    # must not make the next candidate import the previous candidate's helper.
    for directory,value in ((tmp_path,31),(second,47)):
        package=directory/'trial_namespace_package';package.mkdir()
        (package/'helper.py').write_text(f'value = {value}\n')
    code='from trial_namespace_package.helper import value\nRESULT = value'
    env.execution_directory=env.import_directory=tmp_path
    assert env._exec_user_code(code)['result']==31
    env._init_exec_globals()
    env.execution_directory=env.import_directory=second
    assert env._exec_user_code(code)['result']==47
    env._init_exec_globals()


def test_readonly_reference_data_is_shared_but_program_writes_are_isolated(tmp_path):
    import json
    import os
    from robolab.benchmark.aspire_execution import freeze, prepare_program_files
    workspace = tmp_path / 'actor'
    for name in ('inputs', 'outputs', 'evidence'):
        (workspace / name).mkdir(parents=True)
    observed = workspace / 'evidence/observed.bin'
    observed.write_bytes(b'public camera data')
    observed.chmod(0o444)
    (workspace / 'inputs/api.md').write_text('reference')
    code = workspace / 'outputs/code.py'; code.write_text('print(42)')
    frozen = freeze(code, tmp_path / 'saved/code.py')
    source = Path(json.loads(frozen.with_name('code.py.context.json').read_text())['working_directory'])
    copies = [tmp_path / 'seed1', tmp_path / 'seed2']
    for target in copies:
        prepare_program_files(source, target)
        assert not (target / 'evidence/observed.bin').is_symlink()
        assert os.path.samefile(observed, target / 'evidence/observed.bin')
        assert os.path.samefile(source / 'inputs/api.md', target / 'inputs/api.md')
        assert not os.path.samefile(source / 'outputs/code.py', target / 'outputs/code.py')
        with pytest.raises(PermissionError):
            (target / 'evidence/observed.bin').write_text('not writable')
    (copies[0] / 'outputs/code.py').write_text('seed 1 only')
    assert (copies[1] / 'outputs/code.py').read_text() == 'print(42)'
    replacement = observed.with_suffix('.new'); replacement.write_bytes(b'new published observation')
    replacement.replace(observed)
    assert (copies[0] / 'evidence/observed.bin').read_bytes() == b'public camera data'


def test_evaluation_carries_prior_actor_references_without_granting_private_paths(tmp_path):
    import json
    from robolab.benchmark.aspire_execution import TrialExecutor, freeze, prepare_program_files
    from robolab.benchmark.readonly_evidence import bind_task_tmp, register_public_files, reference_bindings
    from robolab.benchmark.unified import resolve

    task_tmp = tmp_path / 'task/tmp'
    workspaces = [tmp_path / 'task/actors' / role / 'workspace' for role in ('fix', 'evo')]
    for workspace in workspaces:
        for name in ('inputs', 'outputs', 'evidence'):
            (workspace / name).mkdir(parents=True)
        bind_task_tmp(workspace, task_tmp)
    fix, evo = workspaces
    (fix / 'inputs/value.txt').write_text('frozen dependency')
    code = fix / 'outputs/code.py'
    code.write_text('print(42)')
    frozen = freeze(code, tmp_path / 'task/development/code.py')
    snapshot = Path(json.loads(frozen.with_name('code.py.context.json').read_text())['working_directory'])
    register_public_files(fix, [snapshot])
    prepare_program_files(snapshot, task_tmp / 'aspire-program-old')
    (task_tmp / 'scratch.txt').write_text('development scratch')
    original_refs = reference_bindings(evo)
    config = resolve(ROOT / 'configs/benchmark/default.yaml', 'aspire')
    executor = TrialExecutor(config, config['selected_tasks'][0], [0], task_tmp=task_tmp,
        workspace=evo, evaluation_reference_workspaces=(fix,))
    try:
        for name in ('evaluation', 'evaluation_private', 'evaluation_other_task'):
            (tmp_path / name).mkdir()
        copied = executor._evaluation_tmp(tmp_path / 'evaluation')
        assert (copied / 'aspire-program-old/inputs/value.txt').read_text() == 'frozen dependency'
        assert (copied / 'aspire-program-old/inputs').is_symlink()
        assert reference_bindings(evo) == original_refs
        (copied / 'scratch.txt').write_text('evaluation only')
        assert (task_tmp / 'scratch.txt').read_text() == 'development scratch'
        private = tmp_path / 'unpublished'
        private.mkdir(); (private / 'secret.txt').write_text('private')
        (task_tmp / 'aspire-program-old/private').symlink_to(private, target_is_directory=True)
        # A host /tmp path is interpreted in the private task mount, so this
        # unregistered host directory is not available there.
        with pytest.raises((PermissionError, FileNotFoundError)):
            executor._evaluation_tmp(tmp_path / 'evaluation_private')
        (task_tmp / 'aspire-program-old/private').unlink()
        (task_tmp / 'aspire-program-old/private').symlink_to('/etc', target_is_directory=True)
        with pytest.raises(PermissionError):
            executor._evaluation_tmp(tmp_path / 'evaluation_private')
        (task_tmp / 'aspire-program-old/private').unlink()
        other = tmp_path / 'other/workspace'
        other.mkdir(parents=True)
        bind_task_tmp(other, tmp_path / 'other/tmp')
        executor.evaluation_reference_workspaces = (other,)
        with pytest.raises(ValueError, match='same task'):
            executor._evaluation_tmp(tmp_path / 'evaluation_other_task')
    finally:
        executor.close()


@pytest.mark.parametrize("missing_heldout", [True, False])
@pytest.mark.parametrize("success_generation", [0, 2, None])
def test_evo_promotes_development_before_heldout_and_requires_results_for_findings(tmp_path, monkeypatch, missing_heldout, success_generation):
    import json
    import robolab.benchmark.aspire as method

    task = {'task_id': 'example'}
    class Coordinator:
        def __init__(self, config, root, workspace, role): self.workspace = workspace
        def run(self, stage, templates, facts):
            assert stage == 'promotion_example_evo'
            assert (self.workspace/facts['findings']).read_text() == 'development-only'
            (self.workspace/'working/skill.md').write_text('promoted')
            return {'result': 'promoted'}
    initial = tmp_path/'initial'; initial.mkdir(); (initial/'skill.md').write_text('initial')
    campaign = method.AspireCampaign({'model': {}, 'initial_skills': str(initial),
        'seeds': {'development': [1, 2, 3, 4], 'evaluation': list(range(9, 17)), 'validation': [5, 6, 7, 8]}},
        tmp_path, actor_type=Coordinator)
    task_root = tmp_path / 'tasks/example'
    workspace = task_root / 'actors/evo/workspace'
    for name in ('inputs', 'outputs', 'evidence'):
        (workspace / name).mkdir(parents=True)
    (task_root / 'development').mkdir()
    (task_root / 'development/fix_code.py').write_text('print(42)')
    (task_root / 'fix-stage2').mkdir()
    (task_root / 'fix-stage2/iter_summary.json').write_text(json.dumps({'candidates': [
        {'complete': True, 'success_rate': 1., 'missing_seeds': []}]}))
    fix_row = dict(method.json.loads((task_root/'fix-stage2/iter_summary.json').read_text())['candidates'][0],
        candidate='fix', code_sha256=method.digest(task_root/'development/fix_code.py'),
        requested_instance_ids=[1,2,3,4], mean_progress_score=0., success_rate=0., success_count=0, trial_count=4)
    method.write_json(task_root/'development/fix-development.json', {'candidates': [fix_row]})
    stages = []
    evaluations = []
    class Actor:
        def run(self, stage, *args):
            stages.append(stage)
            facts = args[-1]
            if stage.startswith('iter_'):
                assert facts['baseline_report'] == 'inputs/fix-development.json'
                assert not (workspace/'inputs/fix-stage2.json').exists()
                for name in 'ABCDEFGH':
                    code = workspace / 'outputs' / stage / f'candidate_{name}/code.py'
                    code.parent.mkdir(parents=True); code.write_text('print(42)')
            if stage == 'final_diagnosis':
                assert not (task_root/'evo-stage2').exists()
                (workspace/'outputs/development-findings.md').write_text('development-only')
            if stage == 'findings':
                (workspace/'outputs/findings.md').write_text('heldout-report')
            return {'result': 'development-only'}
    campaign.workspace = lambda *args: workspace
    campaign.actor = lambda *args: Actor()
    def evaluate_public(executor, codes, seeds, *args, **kwargs):
        generation = len(evaluations)
        evaluations.append(generation)
        success = generation == success_generation
        from robolab.benchmark.aspire_execution import summarize
        rows = []
        for name, code in codes.items():
            done = success and name == 'candidate_A'
            trials = [{'instance_id': seed, 'status': 'complete',
                'task_completed': done, 'execution_success': True} for seed in seeds]
            rows.append(summarize(trials, seeds) | {'candidate': name,
                'code_path': str(code), 'code_sha256': method.digest(code)})
        return {'candidates': rows}, None
    campaign.evaluate_public = evaluate_public
    monkeypatch.setattr(method, 'publish_development_evidence', lambda *args, **kwargs: None)
    monkeypatch.setattr(method, 'ReplayService', lambda *args, **kwargs: SimpleNamespace(close=lambda: None))
    def evaluate(codes, seeds, directory, phase):
        assert (tmp_path/'skill-library/published/skill.md').read_text() == 'promoted'
        directory.mkdir(parents=True)
        return {'candidates': [{'candidate': name, 'complete': not missing_heldout,
            'success_rate': 1., 'mean_progress_score': 1., 'trials': [],
            'missing_seeds': list(seeds) if missing_heldout else []} for name in codes]}
    executor = SimpleNamespace(evaluate=evaluate)
    if missing_heldout:
        with pytest.raises(RuntimeError, match='held-out replay has missing'):
            campaign.evo(task, executor)
    else:
        campaign.evo(task, executor)
        assert (task_root/'evo/findings.md').read_text() == 'heldout-report'
        assert json.loads((task_root/'report.json').read_text())['selection_method'] == 'validation_mean_progress_then_task_success_rate'
    count = 5 if success_generation is None else success_generation + 1
    assert method.evo_generation_count(task_root) == count
    assert stages == [f'iter_{i:02d}' for i in range(count)] + ['final_diagnosis'] + ([] if missing_heldout else ['findings'])
    state = json.loads((task_root/'evo/search-state.json').read_text())
    assert state['stopping_reason'] == ('max_generations' if success_generation is None else 'development_all_success')
    assert (workspace / 'inputs/stage2.json').exists() == (not missing_heldout)
    assert (task_root/'evo/development-findings.md').read_text() == 'development-only'
