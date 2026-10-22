"""Regression coverage for conditions shared by all three methods."""
from pathlib import Path
from types import SimpleNamespace
import threading

import numpy as np
import pytest

from robolab.benchmark.unified import ROOT, resolve, environment
from robolab.benchmark.aspire import development_succeeded, select_evo
from robolab.eval.runtime_setup import NUMERIC_ENVIRONMENT, evaluation_kit_args


def test_all_architectures_pin_numeric_environment_and_shared_sources(tmp_path, monkeypatch):
    monkeypatch.setenv('OPENBLAS_NUM_THREADS', '64')
    monkeypatch.setenv('PYTHONHASHSEED', 'random')
    monkeypatch.setenv('ROBOLAB_LIFT2_ARM_VELOCITY_SCALE', '0.01')
    monkeypatch.setenv('ROBOLAB_LIFT2_URDF', '/old/debug/robot.urdf')
    common = ['robolab/eval/runtime_setup.py', 'robolab/eval/tool_session.py',
        'robolab/benchmark/policy_execution.py',
        'robolab/core/navigation/agent_tool/footprint.py',
        'robolab/core/capabilities/lift2.py']
    fingerprints = []
    for method in ('capx', 'aspire', 'ours'):
        config = resolve(ROOT/'configs/benchmark/default.yaml', method)
        env = environment(config, tmp_path/method)
        assert all(env[key] == value for key, value in NUMERIC_ENVIRONMENT.items())
        assert not any(key.startswith('ROBOLAB_LIFT2_') for key in env)
        fingerprints.append({name: config['source_sha256'][name] for name in common})
    assert fingerprints[0] == fingerprints[1] == fingerprints[2]


@pytest.mark.parametrize('broken', ['missing', 'duplicate', 'incomplete', 'crashed', 'false', 'wrong_requested'])
def test_early_stop_needs_all_actual_development_results(broken):
    from robolab.benchmark.aspire_execution import summarize
    seeds = [1, 2, 3, 4]
    trials = [dict(instance_id=seed, status='complete', task_completed=True,
                   execution_success=True) for seed in seeds]
    row = summarize(trials, seeds)
    assert development_succeeded(row, seeds)
    if broken == 'missing': row['trials'].pop()
    if broken == 'duplicate': row['trials'][3]['instance_id'] = 1
    if broken == 'incomplete': row['complete'] = False
    if broken == 'crashed': row['trials'][3]['execution_success'] = False
    if broken == 'false': row['trials'][3]['task_completed'] = False
    if broken == 'wrong_requested': row['requested_instance_ids'] = [5, 6, 7, 8]
    # An aggregate success_rate alone is not sufficient proof.
    assert not development_succeeded(row, seeds)


def test_later_successful_candidate_A_is_kept_instead_of_failing_fix(tmp_path):
    fix = tmp_path/'fix.py'; fix.write_text('print("fix")')
    good = tmp_path/'good.py'; good.write_text('print("evolved")')
    def row(code, score):
        return dict(candidate='candidate_A', code_path=str(code), mean_progress_score=score,
            success_rate=score, code_sha256=__import__('hashlib').sha256(code.read_bytes()).hexdigest())
    old, success = row(fix, .25), row(good, 1.)
    selected, report = select_evo([{'candidates':[old]}, {'candidates':[success]}], fix,
                                 successful_candidate=success)
    assert selected == good
    assert not report['selected_code_is_fix']
    assert report['selected_from'] == 'development_all_success'


def test_capabilities_reset_discards_previous_episode_observations():
    from robolab.core.capabilities.lift2 import Lift2ToolCapabilities
    capabilities = Lift2ToolCapabilities(object())
    capabilities._object_search_cache['can'] = {'found': True}
    capabilities._diagnostic_events.append({'old': True})
    capabilities._navigation_debug_call_index = 8
    capabilities.begin_episode()
    assert capabilities._object_search_cache == {}
    assert capabilities.diagnostic_cursor() == 0
    assert capabilities._navigation_debug_call_index == 0


@pytest.mark.parametrize('kind', ['arm', 'base'])
def test_episode_reset_restarts_real_curobo_private_sampler(kind):
    from curobo._src.util.sampling.sample_buffer import SampleBuffer
    from curobo._src.types.device_cfg import DeviceCfg
    from robolab.core.motion.lift2_curobo import Lift2ArmMotionPlanner
    from robolab.core.motion.lift2_base_curobo import Lift2BaseMotionPlanner
    samples = SampleBuffer.create_halton_sample_buffer(6, [1.]*6, [0.]*6,
        seed=123, device_cfg=DeviceCfg(device='cpu'))
    planner_class = Lift2ArmMotionPlanner if kind == 'arm' else Lift2BaseMotionPlanner
    planner = planner_class.__new__(planner_class)
    planner._lock = threading.RLock()
    planner.planner = SimpleNamespace(reset_seed=samples.reset)
    original = samples.get_samples(32).clone()
    assert not original.equal(samples.get_samples(32))
    planner.begin_episode()
    assert original.equal(samples.get_samples(32))


@pytest.mark.parametrize('method', ['capx', 'aspire'])
def test_actual_policy_boundary_preserves_turn_state_but_resets_episode(tmp_path, method, monkeypatch):
    # Both methods must use the actual sandbox/RPC, not an in-process exec mock.
    if method == 'capx':
        import sys
        from types import ModuleType
        # Match the native Lift2 launcher's lightweight package registration;
        # optional physical-robot/other-simulator modules are not dependencies.
        for name, directory in [('capx.envs', 'envs'), ('capx.envs.tasks', 'envs/tasks'),
                                ('capx.integrations', 'integrations')]:
            if name not in sys.modules:
                package = ModuleType(name)
                package.__path__ = [str(ROOT/'policies/cap-x/capx'/directory)]
                monkeypatch.setitem(sys.modules, name, package)
        from capx.envs.tasks.lift2.lift2_behavior import Lift2BehaviorCodeEnv as Env
    else:
        from aspire.sim.cap.envs.tasks.lift2.lift2_behavior import Lift2CodeEnv as Env
    workspace = tmp_path/'workspace'
    for name in ('inputs', 'outputs', 'evidence'): (workspace/name).mkdir(parents=True)
    private = tmp_path/'private.txt'; private.write_text('hidden simulator fact')
    calls = []
    class API:
        def functions(self): return {'public_pose': lambda: np.array([1., 2., 3.])}
    env = Env.__new__(Env)
    env.cfg = SimpleNamespace(expose_backend_globals=False)
    env._apis = {'public': API()}
    env.policy_timeout_event = threading.Event()
    env.low_level_env = SimpleNamespace(set_execution_check=calls.append, close=lambda: None)
    env._get_observation = lambda: {'public': 'observation'}
    env.execution_directory = env.import_directory = workspace
    env.execution_task_tmp = tmp_path/'scratch'; env.execution_task_tmp.mkdir()
    env._init_exec_globals()
    try:
        first = env._exec_user_code('import random, numpy as np\nx=7\nprint(public_pose().tolist())\nprint(random.random(), np.random.random())')
        assert first['ok'], first
        second = env._exec_user_code(f'''assert x == 7
assert 'env' not in globals() and 'APIS' not in globals()
try:
    open({str(private)!r}).read()
except (PermissionError, FileNotFoundError):
    print('private denied')
else:
    raise AssertionError('private simulator fact leaked')
''')
        assert second['ok'] and 'private denied' in second['stdout'], second
        env._init_exec_globals()
        fresh = env._exec_user_code('assert "x" not in globals()\nimport random, numpy as np\nprint(public_pose().tolist())\nprint(random.random(), np.random.random())')
        assert fresh['ok'], fresh
        assert fresh['stdout'] == first['stdout']
        assert calls[-1] is None
    finally:
        env.close_policy_process()


def test_validation_selection_cannot_fall_back_to_heldout_scores():
    from robolab.benchmark.aspire_reports import compare_methods
    def row(name, score):
        return dict(candidate=name, complete=True, missing_seeds=[],
                    mean_progress_score=score, success_rate=score)
    fix, evo = row('fix', 1.), row('evo', 0.)
    # Held-out strongly favors Fix, but validation alone determines selection.
    report = compare_methods(fix, evo, {'candidates': [row('fix', .25), row('evo', .75)]})
    assert report['winner'] == 'evo'
    assert report['selected_result']['success_rate'] == 0.
    for validation in (None, {'candidates': [row('fix', .25)]},
                       {'candidates': [row('fix', .25), row('evo', .75) | {'complete': False}]}):
        with pytest.raises(RuntimeError, match='Complete validation'):
            compare_methods(fix, evo, validation)


def test_actual_aspire_config_binds_shared_public_prompt(tmp_path):
    from argparse import Namespace
    from omegaconf import OmegaConf
    from policies.aspire_family.evaluate import _prepare_config
    from robolab.eval.lift2_prompt import ASPIRE_CODE_PROMPT
    args = Namespace(config_path=ROOT/'policies/ASPIRE/aspire/sim/env_configs/lift2/lift2_agent.yaml',
        instance_ids=[1], total_trials=None, output_dir=None, evolve_skill_library=False,
        skill_library_path=None, replay_code=None, prompt_context_file=None)
    cfg = OmegaConf.load(_prepare_config(args, ('lift2.get_env_observation@1',), tmp_path))
    assert cfg.env.cfg.prompt == ASPIRE_CODE_PROMPT
    assert 'get_object_pose returns WXYZ' in cfg.env.cfg.prompt
    assert 'shared lift' in cfg.env.cfg.prompt


def test_early_completed_generation_finishes_campaign_and_freezes_library(tmp_path, monkeypatch):
    import json
    from robolab.benchmark import aspire as method
    task = {'task_id': 'example'}
    initial = tmp_path/'initial'; initial.mkdir(); (initial/'skill.md').write_text('initial')
    campaign = method.AspireCampaign({'model': {}, 'initial_skills': str(initial),
        'selected_tasks': [task], 'seeds': {},
        'runtime': {'gpu_groups': [[0]], 'workers_per_task': 4}}, tmp_path/'campaign')
    campaign.phases = ('evo',)
    method.write_json(campaign.root/'state.json', {'tasks': {'example': {'fix': 'complete'}}})
    closed = []
    campaign.executor_type = lambda *a, **kw: SimpleNamespace(close=lambda: closed.append(True))
    def finish(task, executor):
        task_root = campaign.root/'tasks/example'
        method.write_json(task_root/'evo/search-state.json', {
            'completed_generations': 1, 'stopping_reason': 'development_all_success'})
        for name in ('evo/iter_00/eval', 'evo-stage2', 'validation'):
            method.write_json(task_root/name/'iter_summary.json', {'candidates': [{'complete': True}]})
        method.write_json(task_root/'report.json', {'finished': True})
    campaign.evo = finish
    assert campaign.run() == 0
    assert closed == [True]
    state = json.loads((campaign.root/'state.json').read_text())
    assert state['tasks']['example']['evo'] == 'complete'
    assert (campaign.root/'skill-library/frozen/skill.md').read_text() == 'initial'
    # Resume completed work without another evolution/evaluation.
    campaign.evo = lambda *args: pytest.fail('completed search was rerun')
    assert campaign.run() == 0
