"""Run explicitly: python -m pytest experiments/ours_model_backends/test_backends.py."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from experiments.ours_model_backends import codex_session as c
from experiments.ours_model_backends.configuration import DEFAULT_CONFIG, resolve_trial, trial_environment
from experiments.ours_model_backends import run as runner
from robolab.benchmark.unified import environment


def test_both_profiles_preserve_method_tasks_seeds_runtime_and_original_qwen_agent():
    qwen, codex = resolve_trial(backend='qwen'), resolve_trial(backend='codex')
    for key in ('ours', 'selected_tasks', 'task_assets', 'runtime', 'seeds', 'services'):
        assert qwen[key] == codex[key]
    from policies.ours.agent import OursAgent
    assert c.agent_type('qwen') is OursAgent
    assert issubclass(c.agent_type('codex'), OursAgent)
    assert c.agent_type('codex').run is OursAgent.run
    assert codex['model']['name'] == 'gpt-6-astra'
    assert codex['model']['reasoning_effort'] == 'medium'
    assert codex['config_sha256'] != qwen['config_sha256']
    assert len(codex['selected_tasks']) == 2
    assert qwen['model'] == qwen['benchmark_model']


@pytest.mark.parametrize('mode', ['privileged', 'critic'])
def test_codex_agent_binds_actual_inner_mode_to_inherited_stage_prompt(monkeypatch, tmp_path, mode):
    class Session:
        def __init__(self, *args, **kwargs): pass
        def request_policy(self, scope): return scope
        def run(self, stage, prompt, **kwargs): return prompt, kwargs
    monkeypatch.setattr(c, 'CodexStageSession', Session)
    actor = c.agent_type('codex')({'model': {}, 'ours': {'inner_mode': mode}},
        tmp_path/'actor', tmp_path/'workspace', 'actor')
    prompt, options = actor.run('outer_001', 'outer.md', {'output': 'outputs/stage'})
    assert json.loads(prompt.split('\n\nStage bindings:\n')[1])['inner_mode'] == mode
    assert actor.rules == ('rules_privileged.md' if mode == 'privileged' else 'rules.md')


def test_qwen_environment_is_unchanged_and_codex_does_not_inherit_qwen_routing(monkeypatch, tmp_path):
    monkeypatch.delenv('ASPIRE_OPENAI_API_KEY', raising=False)
    monkeypatch.delenv('ASPIRE_OPENAI_BASE_URL', raising=False)
    monkeypatch.setenv('DSH_MODEL_POOL_URL', 'http://stale-qwen.invalid')
    monkeypatch.setenv('OPENAI_API_KEY', 'explicit-test-key')
    qwen, codex = resolve_trial(backend='qwen'), resolve_trial(backend='codex')
    assert trial_environment(qwen, tmp_path) == environment(qwen, tmp_path)
    env = trial_environment(codex, tmp_path)
    assert env['OPENAI_API_KEY'] == 'explicit-test-key'
    assert 'ASPIRE_OPENAI_API_KEY' not in env
    assert 'ASPIRE_OPENAI_BASE_URL' not in env
    assert not any(name.startswith(('DSH_', 'HARNESS_', 'QWEN_')) for name in env)
    for name in ('SAM3_BASE_URL', 'CONTACT_GRASPNET_BASE_URL', 'MOLMO_BASE_URL',
                 'ROBOLAB_BENCHMARK_EVALUATION_MODE', 'OPENBLAS_NUM_THREADS'):
        assert env[name] == environment(qwen, tmp_path)[name]


def test_reject_bad_profile_and_protect_formal_output(tmp_path):
    spec = yaml.safe_load(DEFAULT_CONFIG.read_text())
    spec['model_backends']['codex']['provider'] = 'deepseek_harness'
    path = tmp_path / 'invalid.yaml'
    path.write_text(yaml.safe_dump(spec))
    with pytest.raises(ValueError, match='Codex model profile'):
        resolve_trial(path)
    with pytest.raises(ValueError, match='formal runs are protected'):
        runner.output_path('outputs/histroy/ours_single_skill24_privileged_20261014_0058', 'codex')
    codex = runner.output_path(runner.OUTPUT_ROOT / 'trial', 'codex')
    qwen = runner.output_path(runner.OUTPUT_ROOT / 'trial', 'qwen')
    assert codex != qwen and codex.parent == qwen.parent


def test_environment_restored_on_failure(monkeypatch, tmp_path):
    import os
    before = dict(os.environ)
    with pytest.raises(RuntimeError):
        with runner.configured_environment(resolve_trial(), tmp_path):
            os.environ['TEMPORARY_MODEL_TEST_VARIABLE'] = 'yes'
            raise RuntimeError('test')
    assert dict(os.environ) == before


def test_changed_source_or_model_cannot_resume(tmp_path):
    cfg = resolve_trial()
    runner.write_json(tmp_path / 'resolved.json', cfg)
    runner.verify_resolved(tmp_path, cfg)
    with pytest.raises(ValueError, match='Configuration/source/backend changed'):
        runner.verify_resolved(tmp_path, resolve_trial(backend='qwen'))


@pytest.mark.parametrize('change', ['framework', 'mps', 'model', 'seeds', 'budget', 'predicate'])
def test_runtime_repair_only_accepts_framework_source_changes(tmp_path, change):
    import copy
    cfg = resolve_trial()
    runner.write_json(tmp_path / 'resolved.json', cfg)
    changed = copy.deepcopy(cfg)
    changed['source_sha256']['policies/ours/offline.py'] = 'repaired-code'
    changed['config_sha256'] = 'new-fingerprint'
    if change == 'mps':
        changed['source_sha256']['robolab/benchmark/cuda_mps.py'] = 'fixed-gpu-ownership'
    elif change == 'model':
        changed['model']['name'] = 'another-model'
    elif change == 'seeds':
        changed['seeds']['development'] = [20, 21, 22, 23]
    elif change == 'budget':
        changed['ours']['outer_rounds'] += 1
    elif change == 'predicate':
        changed['source_sha256']['robolab/tasks/single_skill_tasks/common.py'] = 'changed-predicate'
    with pytest.raises(ValueError, match='Configuration/source/backend changed'):
        runner.verify_resolved(tmp_path, changed)
    if change in {'framework', 'mps'}:
        runner.verify_resolved(tmp_path, changed, repair_reason='Restore canonical public adapter')
        records = list((tmp_path / 'configuration_repairs').glob('*.json'))
        assert len(records) == 1
        record = json.loads(records[0].read_text())
        assert record['before'] == cfg and record['after'] == changed
        assert record['changed_sources'] == (['policies/ours/offline.py', 'robolab/benchmark/cuda_mps.py']
                                              if change == 'mps' else ['policies/ours/offline.py'])
        assert record['model_or_search_budgets_reset'] is False
        assert json.loads((tmp_path / 'resolved.json').read_text()) == cfg
    else:
        with pytest.raises(ValueError, match='Configuration/source/backend changed'):
            runner.verify_resolved(tmp_path, changed, repair_reason='Cannot authorize protocol changes')
        assert not (tmp_path / 'configuration_repairs').exists()


def test_output_lock_does_not_allow_two_launchers(tmp_path):
    with runner.output_lock(tmp_path):
        with pytest.raises(RuntimeError, match='live launcher'):
            with runner.output_lock(tmp_path):
                pytest.fail('Second launcher entered the same experiment')
    with runner.output_lock(tmp_path):
        pass


def test_qwen_pool_is_closed_and_prior_routing_restored(monkeypatch, tmp_path):
    import os
    import urllib.request
    import urllib.error
    monkeypatch.setenv('DSH_MODEL_POOL_URL', 'http://previous-pool.invalid')
    cfg = resolve_trial(backend='qwen')
    with runner.model_pool(cfg, tmp_path):
        active = os.environ['DSH_MODEL_POOL_URL']
        assert active != 'http://previous-pool.invalid'
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(active + '/health', timeout=2) as response:
            assert response.status == 200
    assert os.environ['DSH_MODEL_POOL_URL'] == 'http://previous-pool.invalid'
    with pytest.raises(urllib.error.URLError):
        opener.open(active + '/health', timeout=2)


@pytest.fixture
def fake_session(monkeypatch, tmp_path):
    c.close_sessions()
    c._SLOTS.clear()
    model = resolve_trial()['model']
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    home = tmp_path / 'private-home'
    home.mkdir()
    monkeypatch.setattr(c, '_CODEX_RUNTIME_ROOT', tmp_path)
    monkeypatch.setattr(c, 'authentication_identity', lambda _: 'test-account-and-provider')
    monkeypatch.setattr(c, '_prepare_private_codex_home', lambda *_: home)
    monkeypatch.setattr(c, 'codex_executable', lambda _: '/fake/codex')
    monkeypatch.setattr(c, 'finish_workspace_jobs', lambda *a, **kw: None)
    def file_tool(workspace, name, raw, **kwargs):
        args = json.loads(raw)
        path = workspace / args['path']
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(args['content'])
        return json.dumps({'ok': True})
    monkeypatch.setattr(c, 'execute_workspace_tool', file_tool)
    class Transport:
        instances = []
        totals = {}
        fail = False
        calls = 0
        def __init__(self, **kw):
            self.thread_id = kw['thread_id'] or 'thread-owned-by-test'
            self.model, self.reasoning_effort = kw['model'], kw['reasoning_effort']
            self.closed = False
            self.process = SimpleNamespace(poll=lambda: 0 if self.closed else None)
            self.kw = kw
            self.__class__.instances.append(self)
        def stage_turn(self, prompt, *, deadline, cancelled, on_event):
            self.__class__.calls += 1
            n = self.__class__.calls
            # Duplicate notifications must not double-count cumulative usage.
            total = {'inputTokens': 100 * n, 'outputTokens': 30000 * n,
                     'cachedInputTokens': 10 * n, 'reasoningOutputTokens': 1000 * n}
            event = {'method': 'thread/tokenUsage/updated', 'params': {
                'threadId': self.thread_id, 'turnId': str(n), 'tokenUsage': {'total': total}}}
            on_event(event, str(n))
            on_event(event, str(n))
            if self.fail:
                raise RuntimeError('lost connection after measured usage')
            self.tool_handler('write_file', json.dumps({
                'path': 'outputs/result.json', 'content': json.dumps({'turn': n})}))
            return 'done'
        def close(self):
            self.closed = True
    monkeypatch.setattr(c.CodexStageSession, 'transport_type', Transport)
    session = c.CodexStageSession(model, tmp_path / 'actor', workspace)
    yield session, Transport
    c.close_sessions()


def test_real_thread_id_and_usage_survive_restart_without_stage_token_cap(fake_session):
    session, transport = fake_session
    policy = session.request_policy({'read_paths': [], 'read_trees': ['outputs'],
        'write_paths': ['outputs/result.json'], 'write_trees': [],
        'required_files': ['outputs/result.json']})
    first = session.run('one', 'first stage', request_policy=policy)
    c.close_sessions()
    restored = c.CodexStageSession(session.model, session.root, session.workspace)
    second = restored.run('two', 'second stage', request_policy=policy)
    assert transport.instances[1].kw['thread_id'] == first['session_id'] == second['session_id']
    for response in (first, second):
        assert response['usage']['input_tokens'] == 100
        assert response['usage']['output_tokens'] == 30000
        assert response['usage']['cache_read_input_tokens'] == 10
        assert response['usage_complete']
        assert response['api_request_count'] is None
    assert restored.run('two', 'second stage', request_policy=policy) == second
    assert transport.calls == 2


def test_failed_stage_keeps_usage_and_is_not_retried(fake_session):
    session, transport = fake_session
    transport.fail = True
    with pytest.raises(RuntimeError, match='lost connection'):
        session.run('broken', 'test')
    saved = json.loads(Path(session.state['stages']['broken']['response']).read_text())
    assert saved['usage']['input_tokens'] == 100
    assert not saved['usage_complete']
    with pytest.raises(RuntimeError, match='already consumed'):
        session.run('broken', 'test')
    assert transport.calls == 1


def test_closeout_blocks_commands_and_other_deliverables(fake_session):
    session, transport = fake_session
    original = transport.stage_turn
    results = []
    def attempt(self, *args, **kwargs):
        results.append(self.tool_handler('bash', '{"command":"true"}'))
        results.append(self.tool_handler('write_file', '{"path":"outputs/forbidden.py","content":"pass"}'))
        return original(self, *args, **kwargs)
    transport.stage_turn = attempt
    policy = session.request_policy({'read_paths': [], 'read_trees': [],
        'write_paths': ['outputs/result.json'], 'write_trees': [],
        'required_files': ['outputs/result.json'], 'delivery_only': True})
    result = session.run('closeout', 'test', request_policy=policy)
    assert not result['is_error']
    assert all(json.loads(value)['ok'] is False for value in results)
    assert not (session.workspace / 'outputs/forbidden.py').exists()


def test_cancellation_before_stage_never_calls_provider(fake_session):
    import threading
    session, transport = fake_session
    event = threading.Event()
    event.set()
    with pytest.raises(InterruptedError):
        session.run('cancelled', 'test', cancel_event=event)
    assert transport.calls == 0
    assert not session.path.exists()


def test_transport_rejects_native_tools_and_model_fallback():
    transport = object.__new__(c.WorkspaceTransport)
    transport.thread_id, transport.model, transport.reasoning_effort = 't', 'gpt-6-astra', 'medium'
    transport.workspace = Path('/private/workspace')
    starts = []
    transport._request = lambda method, params, **kw: starts.append(params) or {'turn': {'id': 'one'}}
    for params, match in (({'item': {'type': 'commandExecution'}}, 'workspace tools'),
                          ({'toModel': 'other-model'}, 'rerouted')):
        event = {'method': 'item/started' if 'item' in params else 'model/rerouted',
                 'params': {'threadId': 't', 'turnId': 'one', **params}}
        transport._read_line = lambda _timeout: event
        import time
        with pytest.raises(RuntimeError, match=match):
            transport.stage_turn('test', deadline=time.time() + 2, cancelled=None,
                                 on_event=lambda *_: None)
    assert starts[0]['model'] == 'gpt-6-astra' and starts[0]['effort'] == 'medium'


def test_usage_summary_preserves_unknown_counts_and_missing_usage(tmp_path):
    runner.write_json(tmp_path / 'actor/turn_001/response.json', {
        'usage': {'input_tokens': 12, 'output_tokens': 4}, 'usage_complete': True})
    runner.write_json(tmp_path / 'actor/turn_002/response.json', {'usage': {}})
    summary = runner.usage_summary(tmp_path)
    assert summary['input_tokens'] == {'known_sum': 12, 'missing_measurements': 1}
    assert summary['api_requests'] is None and summary['incomplete_usage_invocations'] == 1
