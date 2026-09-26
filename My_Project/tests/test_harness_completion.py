from types import SimpleNamespace

import pytest

from robolab.benchmark import harness_completion as completion


def test_completion_sessions_isolated_and_contract_preserved(tmp_path, monkeypatch):
    monkeypatch.setenv('CAPX_HARNESS_ROOT', str(tmp_path))
    monkeypatch.setenv('CAPX_QWEN_THINKING_BUDGET', '6144')
    monkeypatch.setenv('DSH_QWEN_THINKING_BUDGET', '8192')
    calls = []
    def fake(**kwargs):
        calls.append(kwargs)
        return 0, {'result': 'code', 'usage': {}, 'reasoning': 'reason'}
    monkeypatch.setattr(completion, 'run_deepseek_harness_agent', fake)
    args = SimpleNamespace(model='Qwen-test', server_url='http://localhost:8000/v1/chat/completions',
                           api_key=None, reasoning_effort='medium', max_tokens=20480, temperature=0.7)
    prompt = [{'role': 'system', 'content': 'original'}, {'role': 'user', 'content': 'observation'}]
    first = completion.query_harness_completion(args, prompt)
    second = completion.query_harness_completion(args, prompt)
    assert first['harness_session'] != second['harness_session']
    assert calls[0]['role_root'] != calls[1]['role_root']
    assert calls[0]['completion_contract'] == {
        'system_prompt': 'original', 'content': [{'type': 'text', 'text': 'observation'}], 'temperature': 0.7}
    assert calls[0]['environment']['HARNESS_BASE_URL'] == 'http://localhost:8000/v1'
    assert calls[0]['environment']['DSH_QWEN_THINKING_BUDGET'] == '6144'
    assert calls[0]['timeout_seconds'] == 400
    assert calls[0]['request_timeout_seconds'] == 400
    args.query_phase = 'synthesis'
    completion.query_harness_completion(args, prompt)
    assert calls[-1]['timeout_seconds'] == 400
    assert calls[-1]['request_timeout_seconds'] == 400
    assert prompt[1]['content'] == 'observation'


def test_completion_rejects_history_loss_and_does_not_fallback(tmp_path, monkeypatch):
    monkeypatch.setenv('CAPX_HARNESS_ROOT', str(tmp_path))
    with pytest.raises(ValueError, match='refusing to flatten'):
        completion.query_harness_completion(None, [{'role': 'user', 'content': 'wrong contract'}])
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('reason,result,expected', [
    ('timeout', 'deadline reached', TimeoutError),
    ('api_error', '{"message":"Request timed out.","code":"TIMEOUT"}', TimeoutError),
    ('api_error', {'code': 'TIMEOUT'}, TimeoutError),
    ('api_error', '{"message":"terminated","code":"TRANSPORT"}', RuntimeError),
    ('api_error', '{"message":"TIMEOUT in prompt","code":"BAD_REQUEST"}', RuntimeError),
    ('api_error', 'unstructured error', RuntimeError),
])
def test_completion_preserves_transport_timeout_type_without_retry(
        tmp_path, monkeypatch, reason, result, expected):
    monkeypatch.setenv('CAPX_HARNESS_ROOT', str(tmp_path))
    calls = []
    def fake(**kwargs):
        calls.append(kwargs)
        return 1, {'terminal_reason': reason, 'result': result}
    monkeypatch.setattr(completion, 'run_deepseek_harness_agent', fake)
    args = SimpleNamespace(model='Qwen-test', server_url='http://localhost:8000/v1',
                           api_key=None, reasoning_effort='medium', max_tokens=20480, temperature=0.7)
    with pytest.raises(expected) as error:
        completion.query_harness_completion(args, [
            {'role': 'system', 'content': 'original'}, {'role': 'user', 'content': 'observation'}])
    assert type(error.value) is expected
    assert 'audit:' in str(error.value)
    assert len(calls) == 1


def test_provider_idle_watchdog_allows_admission_wait_before_transport_deadline(tmp_path):
    from robolab.benchmark.deepseek_harness_agent import build_patch
    def provider(timeout):
        rows = build_patch(home=tmp_path, modules=tmp_path, endpoint='http://localhost/v1',
                           model='qwen', max_tokens=20480, request_timeout_ms=timeout)
        return next(item for row in rows for item in row.get('insert', [])
                    if item['id'] == 'qwen-provider')['config']['providers']['qwen-local']
    assert provider(400000)['streamIdleTimeoutMs'] == 1300000
    assert provider(200000)['streamIdleTimeoutMs'] == 1100000


def test_node1_stage_preserves_architecture_budgets(tmp_path):
    import yaml
    from scripts.run_node1_harness_stage import prepare_manifest, ROOT
    baseline = yaml.safe_load((ROOT / 'campaigns/archive/20260923/aspire_qwen_128k_two_task_diagnostic.yaml').read_text())
    for workers in [1, 2, 8]:
        output = tmp_path / str(workers)
        output.mkdir()
        manifest = yaml.safe_load(prepare_manifest(output, workers).read_text())
        assert manifest['experiment'] == baseline['experiment']
        for key in baseline['protocol'].keys() - {'model', 'model_routes'}:
            assert manifest['protocol'][key] == baseline['protocol'][key]
        assert manifest['execution']['seed_timeout_seconds'] == 300
        assert manifest['execution']['isaac_processes'] == workers
        assert manifest['execution']['gpu_ids'] == [0]


def test_capx_ensemble_routes_all_nine_candidates_and_synthesis_through_harness(monkeypatch):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'policies/cap-x'))
    from capx.llm import client
    calls = []
    monkeypatch.setenv('CAPX_AGENT_PROVIDER', 'deepseek_harness')
    phases = []
    def fake(args, prompt):
        phases.append(args.query_phase)
        calls.append((args.temperature, prompt))
        return {'content': '```python\nprint(42)\n```'}
    monkeypatch.setattr(completion, 'query_harness_completion', fake)
    def forbidden(*args, **kwargs):
        raise AssertionError('CAP-X bypassed Harness')
    monkeypatch.setattr(client.requests, 'post', forbidden)
    args = SimpleNamespace(model='Qwen-test', server_url='http://localhost:8000/v1',
                           api_key=None, reasoning_effort='medium', max_tokens=20480, temperature=1.0)
    prompt = [{'role': 'system', 'content': 'original'}, {'role': 'user', 'content': 'observation'}]
    result = client.query_single_model_ensemble(args, prompt, args.model)
    assert len(calls) == 10
    assert sorted(t for t, _ in calls[:9]) == [n / 10 for n in range(1, 10)]
    assert calls[-1][0] == 0.2
    assert phases == ['candidate'] * 9 + ['synthesis']
    assert all(p == prompt for _, p in calls[:9])
    assert len(result['all_responses']) == 9
