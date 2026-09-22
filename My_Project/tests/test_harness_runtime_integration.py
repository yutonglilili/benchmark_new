"""Real pinned Harness + deterministic HTTP model, no GPU or simulator.

Opt in with ASPIRE_DSH_BIN. These cover the actual adapter/plugin ABI, not mocks
of the Harness agent loop.
"""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading
import time

import pytest

from robolab.benchmark import deepseek_harness_agent as adapter

pytestmark = pytest.mark.skipif(not os.environ.get('ASPIRE_DSH_BIN'), reason='isolated pinned dsh required')


@pytest.fixture
def model_server():
    requests = []
    replies = []
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            requests.append(body)
            response = replies.pop(0)
            if callable(response):
                response = response(body)
            delay = response.pop('delay', 0)
            time.sleep(delay)
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.end_headers()
            def emit(choices, usage=None):
                data = {'id': f'chatcmpl-{len(requests)}', 'object': 'chat.completion.chunk',
                        'created': 1, 'model': 'qwen-test', 'choices': choices}
                if usage is not None:
                    data['usage'] = usage
                self.wfile.write(('data: ' + json.dumps(data) + '\n\n').encode())
                self.wfile.flush()
            try:
                emit([{'index': 0, 'delta': {'role': 'assistant', **response['delta']}, 'finish_reason': None}])
                emit([{'index': 0, 'delta': {}, 'finish_reason': response.get('finish', 'stop')}])
                if not response.get('omit_usage'):
                    emit([], {'prompt_tokens': response.get('prompt_tokens', 100), 'completion_tokens': 20,
                              'total_tokens': response.get('prompt_tokens', 100) + 20})
                self.wfile.write(b'data: [DONE]\n\n')
            except (BrokenPipeError, ConnectionResetError):
                pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f'http://127.0.0.1:{server.server_port}/v1', requests, replies
    server.shutdown()
    server.server_close()


def tool(name, arguments):
    return {'delta': {'reasoning_content': 'Use the supplied tool.', 'tool_calls': [
        {'index': 0, 'id': 'call-1', 'type': 'function', 'function': {'name': name, 'arguments': json.dumps(arguments)}}]},
        'finish': 'tool_calls'}


def run(tmp_path, endpoint, turn=1, prompt='perform test', extra_environment=None):
    workspace = tmp_path / 'workspace'
    workspace.mkdir(exist_ok=True)
    return adapter.run_deepseek_harness_agent(prompt=prompt, model='qwen-test', reasoning_effort='medium',
        workspace=workspace, role_root=tmp_path / 'history', turn=turn, session_id='test-session',
        timeout_seconds=40, max_output_tokens=65536, response_path=tmp_path / f'result-{turn}.json',
        log_path=tmp_path / 'runtime.log', environment={'ASPIRE_DSH_BIN': os.environ['ASPIRE_DSH_BIN'],
        'ASPIRE_OPENAI_BASE_URL': endpoint, 'ASPIRE_OPENAI_API_KEY': 'local', **(extra_environment or {})})


def test_diagnostic_repetition_penalty_is_explicit_and_preserves_budget(tmp_path, model_server):
    endpoint, requests, replies = model_server
    replies.append({'delta': {'content': 'DONE'}})
    rc, payload = run(tmp_path, endpoint, extra_environment={'DSH_QWEN_REPETITION_PENALTY': '1.05'})
    assert rc == 0, payload
    assert requests[0]['repetition_penalty'] == 1.05
    assert requests[0]['reasoning_effort'] == 'medium'
    assert requests[0]['max_tokens'] == 20480


def test_harness_routes_each_request_and_keeps_session_across_backends(tmp_path, model_server):
    from robolab.benchmark.harness_model_pool import ModelPools, make_server
    endpoint, requests, replies = model_server
    pools = ModelPools({'aspire': [{'base_url': endpoint, 'model': 'qwen-test'} for _ in range(2)]})
    coordinator = make_server(pools)
    threading.Thread(target=coordinator.serve_forever, daemon=True).start()
    try:
        replies.extend([tool('write_file', {'path': 'outputs/proof.txt', 'content': 'retained-marker'}),
                        {'delta': {'content': 'DONE'}}, {'delta': {'content': 'RESUMED'}}])
        environment = {'DSH_MODEL_POOL_URL': f'http://127.0.0.1:{coordinator.server_port}',
                       'DSH_MODEL_POOL_NAME': 'aspire'}
        rc, payload = run(tmp_path, endpoint, prompt='retain-private-marker', extra_environment=environment)
        assert rc == 0, payload
        rc, payload = run(tmp_path, endpoint, turn=2, extra_environment=environment)
        assert rc == 0, payload
        assert 'retain-private-marker' in json.dumps(requests[-1]['messages'])
        assert 'retained-marker' in json.dumps(requests[-1]['messages'])
        routes = []
        for path in [tmp_path / 'result-1.events.jsonl', tmp_path / 'result-2.events.jsonl']:
            routes += [row for line in path.read_text().splitlines() if (row := json.loads(line)).get('type') == 'pool_route']
        assert [row['backend_index'] for row in routes] == [0, 1, 0]
        assert all(row['active'] == 0 for row in pools.metrics()['aspire']['backends'])
        assert all(request['max_tokens'] == 20480 for request in requests)
    finally:
        coordinator.shutdown()
        coordinator.server_close()


def test_capx_contract_uses_real_harness_without_changing_prompt_or_temperature(tmp_path, model_server, monkeypatch):
    from types import SimpleNamespace
    from robolab.benchmark.harness_completion import query_harness_completion
    import base64
    import io
    from PIL import Image
    endpoint, requests, replies = model_server
    monkeypatch.setenv('CAPX_HARNESS_ROOT', str(tmp_path / 'capx'))
    image = io.BytesIO()
    Image.new('RGB', (16, 16), 'red').save(image, format='PNG')
    uri = 'data:image/png;base64,' + base64.b64encode(image.getvalue()).decode()
    prompt = [{'role': 'system', 'content': 'Original CAP-X contract; output code.'},
              {'role': 'user', 'content': [{'type': 'text', 'text': 'exact task observation'},
                                            {'type': 'image_url', 'image_url': {'url': uri}}]}]
    replies.append({'delta': {'content': 'print(42)'}})
    result = query_harness_completion(SimpleNamespace(model='qwen-test', server_url=endpoint + '/chat/completions',
        api_key=None, max_tokens=20480, reasoning_effort='medium', temperature=0.3), prompt)
    assert result['content'] == 'print(42)'
    assert result['usage']['prompt_tokens'] == 100
    assert result['usage']['completion_tokens'] == 20
    assert result['usage']['total_tokens'] == 120
    assert len(requests) == 1
    body = requests[0]
    assert body['temperature'] == 0.3
    assert body['reasoning_effort'] == 'medium'
    assert body['max_tokens'] == 20480
    assert not body.get('tools')
    assert body['messages'][0] == prompt[0]
    assert body['messages'][1]['content'][0]['text'] == 'exact task observation'
    assert uri in json.dumps(body)
    response = json.loads(Path(result['harness_response']).read_text())
    assert response['provider'] == 'deepseek_harness'
    assert response['num_turns'] == 1
    assert response['tool_names'] == []


def test_real_harness_tool_roundtrip_and_durable_resume(tmp_path, model_server):
    endpoint, requests, replies = model_server
    replies.extend([tool('write_file', {'path': 'outputs/proof.json', 'content': '{"marker":"secret123"}'}),
                    {'delta': {'content': 'DONE'}}, {'delta': {'content': 'RESUMED'}}])
    rc, payload = run(tmp_path, endpoint, prompt='private marker secret123')
    assert rc == 0, payload
    assert payload['usage']['output_tokens'] == 40
    assert requests[0]['reasoning_effort'] == 'medium'
    assert requests[0]['max_tokens'] == 20480
    assert requests[0]['stream'] is True
    assert set(t['function']['name'] for t in requests[0]['tools']) == set(t['name'] for t in adapter.WORKSPACE_TOOLS) | {'read_tool_output'}
    assert any(m.get('reasoning_content') for m in requests[1]['messages'] if m['role'] == 'assistant')
    tool_results = [m for m in requests[1]['messages'] if m['role'] == 'tool']
    assert len(tool_results) == 1
    assert tool_results[0]['tool_call_id'] == 'call-1'
    assert json.loads(tool_results[0]['content'])['ok'] is True
    rc, payload = run(tmp_path, endpoint, turn=2)
    assert rc == 0, payload
    assert 'private marker secret123' in json.dumps(requests[-1]['messages'])
    assert (tmp_path / 'workspace/outputs/proof.json').is_file()


def test_real_harness_rejects_escape_and_keeps_image(tmp_path, model_server):
    from PIL import Image
    endpoint, requests, replies = model_server
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    Image.new('RGB', (32, 32), 'red').save(workspace / 'red.png')
    replies.extend([tool('read_file', {'path': '../private.txt', 'start_line': None, 'end_line': None}),
                    tool('read_image', {'path': 'red.png'}), {'delta': {'content': 'DONE'}}])
    rc, payload = run(tmp_path, endpoint)
    assert rc == 0, payload
    denied = next(m for m in requests[1]['messages'] if m['role'] == 'tool')
    assert json.loads(denied['content'])['ok'] is False
    assert 'data:image/png;base64,' in json.dumps(requests[2]['messages'])


def test_length_is_failure_not_success(tmp_path, model_server):
    endpoint, _, replies = model_server
    replies.append({'delta': {'content': 'unfinished code'}, 'finish': 'length'})
    rc, payload = run(tmp_path, endpoint)
    assert rc == 1
    assert payload['terminal_reason'] == 'incomplete_response'


def test_missing_usage_cannot_be_a_successful_zero_token_invocation(tmp_path, model_server):
    endpoint, _, replies = model_server
    replies.append({'delta': {'content': 'DONE'}, 'omit_usage': True})
    rc, payload = run(tmp_path, endpoint)
    assert rc == 1
    assert payload['terminal_reason'] == 'usage_unavailable'
    assert payload['usage']['output_tokens'] is None


def test_large_initial_prompt_does_not_silently_reduce_output_cap(tmp_path, model_server):
    endpoint, requests, replies = model_server
    replies.append({'delta': {'content': 'DONE'}, 'prompt_tokens': 101284})
    rc, payload = run(tmp_path, endpoint, prompt='background ' * 52000)
    assert rc == 0, payload
    assert requests[0]['max_tokens'] == 20480
    events = (tmp_path / 'result-1.events.jsonl').read_text()
    assert 'output_budget_transport' in events


def test_provider_deadline_cancels_owned_runtime(tmp_path, model_server, monkeypatch):
    endpoint, _, replies = model_server
    monkeypatch.setattr(adapter, 'REQUEST_TIMEOUT_MS', 500)
    replies.append({'delay': 3, 'delta': {'content': 'too late'}})
    before = time.monotonic()
    rc, payload = run(tmp_path, endpoint)
    assert rc == 1
    assert time.monotonic() - before < 15
    assert payload['terminal_reason'] == 'timeout', payload
    assert payload['api_calls'][-1]['status'] == 'timeout'
    assert not adapter._CHILDREN


def test_timed_out_turn_can_resume_without_resetting_history(tmp_path, model_server, monkeypatch):
    endpoint, requests, replies = model_server
    monkeypatch.setattr(adapter, 'REQUEST_TIMEOUT_MS', 500)
    replies.append({'delay': 3, 'delta': {'content': 'too late'}})
    rc, payload = run(tmp_path, endpoint, prompt='retain-before-timeout-marker')
    assert rc == 1 and payload['terminal_reason'] == 'timeout', payload
    monkeypatch.setattr(adapter, 'REQUEST_TIMEOUT_MS', 200000)
    replies.append({'delta': {'content': 'Recovered normally.'}})
    rc, payload = run(tmp_path, endpoint, turn=2, prompt='continue-after-timeout-marker')
    assert rc == 0, payload
    assert len(requests) == 2
    messages = json.dumps(requests[-1]['messages'])
    assert 'retain-before-timeout-marker' in messages
    assert 'continue-after-timeout-marker' in messages


def test_missing_history_does_not_start_new_session(tmp_path, model_server):
    endpoint, requests, _ = model_server
    rc, payload = run(tmp_path, endpoint, turn=2)
    assert rc == 1
    assert 'Missing prior' in payload['result']
    assert not requests


def test_concurrent_actors_do_not_share_history_or_files(tmp_path, model_server):
    from concurrent.futures import ThreadPoolExecutor
    endpoint, requests, replies = model_server
    def respond(body):
        user_text = json.dumps([m for m in body['messages'] if m['role'] == 'user'])
        marker = 'PRIVATE-A-123' if 'PRIVATE-A-123' in user_text else 'PRIVATE-B-456'
        if any(m['role'] == 'tool' for m in body['messages']):
            return {'delta': {'content': 'DONE'}}
        return tool('write_file', {'path': 'outputs/identity.txt', 'content': marker})
    replies.extend([respond] * 4)
    roots = [tmp_path / 'a', tmp_path / 'b']
    for root in roots:
        root.mkdir()
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(run, root, endpoint, prompt=marker)
                   for root, marker in zip(roots, ['PRIVATE-A-123', 'PRIVATE-B-456'])]
        for future in futures:
            rc, payload = future.result()
            assert rc == 0, payload
    assert (roots[0] / 'workspace/outputs/identity.txt').read_text() == 'PRIVATE-A-123'
    assert (roots[1] / 'workspace/outputs/identity.txt').read_text() == 'PRIVATE-B-456'
    for body in requests:
        text = json.dumps(body['messages'])
        assert ('PRIVATE-A-123' in text) != ('PRIVATE-B-456' in text)


def test_actor_lock_rejects_second_owner_before_model_call(tmp_path, model_server):
    import fcntl
    endpoint, requests, _ = model_server
    home = tmp_path / 'history/harness'
    home.mkdir(parents=True)
    with (home / 'owner.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        rc, payload = run(tmp_path, endpoint)
    assert rc == 1
    assert 'BlockingIOError' in payload['result']
    assert not requests


def test_route_change_cannot_reuse_actor_history(tmp_path, model_server):
    endpoint, requests, replies = model_server
    replies.append({'delta': {'content': 'DONE'}})
    assert run(tmp_path, endpoint)[0] == 0
    rc, payload = run(tmp_path, endpoint + '/different', turn=2)
    assert rc == 1
    assert 'identity/route mismatch' in payload['result']
    assert len(requests) == 1


def test_native_compaction_preserves_recent_turn_and_logs_summary(tmp_path, model_server):
    endpoint, requests, replies = model_server
    replies.extend([
        {'delta': {'content': 'First turn noted.'}, 'prompt_tokens': 45000},
        {**tool('glob_files', {'pattern': '*.txt'}), 'prompt_tokens': 94000},
        {'delta': {'content': 'Checkpoint: keep private marker HISTORY-KEEP-123.'}},
        {'delta': {'content': 'After compaction.'}},
    ])
    rc, payload = run(tmp_path, endpoint, prompt='HISTORY-KEEP-123 ' + 'old context ' * 15000)
    assert rc == 0, payload
    rc, payload = run(tmp_path, endpoint, turn=2, prompt='RECENT-KEEP-456 ' + 'new context ' * 16000)
    assert rc == 0, payload
    assert any(call['purpose'] == 'compaction' for call in payload['api_calls']), payload
    assert 'at most 900 English words' in json.dumps(requests[-2]['messages'][-1])
    assert 'Checkpoint size requirement' not in json.dumps(requests[-1]['messages'])
    assert 'Checkpoint: keep private marker HISTORY-KEEP-123.' in json.dumps(requests[-1]['messages'])
    assert 'RECENT-KEEP-456' in json.dumps(requests[-1]['messages'])
    assert 'compaction/summary' in (tmp_path / 'result-2.events.jsonl').read_text()
