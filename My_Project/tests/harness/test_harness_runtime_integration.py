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
            if self.path == '/tokenize':
                text = body.get('prompt', json.dumps(body.get('messages', []), ensure_ascii=False))
                dense = sum(ord(c) > 127 for c in text)
                count = dense + (len(text) - dense + 3) // 4 + 100
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({'count': count, 'max_model_len': 131072}).encode())
                return
            requests.append(body)
            response = replies.pop(0)
            if callable(response):
                response = response(body)
            if response.get('forward_to'):
                import urllib.request
                import urllib.error
                request = urllib.request.Request(response['forward_to'] + '/chat/completions',
                    data=json.dumps(body).encode(), headers={'Content-Type': 'application/json',
                    'Authorization': 'Bearer local'})
                try:
                    upstream = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=900)
                except urllib.error.HTTPError as error:
                    self.send_response(error.code)
                    self.send_header('Content-Type', 'application/json')
                    self.end_headers()
                    self.wfile.write(error.read())
                    return
                with upstream:
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/event-stream')
                    self.end_headers()
                    for line in upstream:
                        self.wfile.write(line)
                        self.wfile.flush()
                return
            if response.get('http_status'):
                self.send_response(response['http_status'])
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({'error': response['error']}).encode())
                return
            delay = response.pop('delay', 0)
            stream_delay = response.pop('stream_delay', 0)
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
                time.sleep(stream_delay)
                emit([{'index': 0, 'delta': {}, 'finish_reason': response.get('finish', 'stop')}])
                if not response.get('omit_usage'):
                    emit([], {'prompt_tokens': response.get('prompt_tokens', 100), 'completion_tokens': 20,
                              'total_tokens': response.get('prompt_tokens', 100) + 20,
                              **({'completion_tokens_details': {'reasoning_tokens': response['reasoning_tokens']}}
                                 if 'reasoning_tokens' in response else {})})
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


def test_integration_feedback_automatically_repairs_missing_change_reason(tmp_path, model_server):
    import hashlib
    endpoint, requests, replies = model_server
    workspace = tmp_path/'workspace'
    root = workspace/'outputs/batch'
    source = root/'c001'
    (source/'tools').mkdir(parents=True)
    (source/'contracts').mkdir()
    registry = {'tools': {'t001': {'name': 'geometry', 'origin': 'original', 'call_sites': ['site']}}}
    (source/'registry.json').write_text(json.dumps(registry))
    (source/'policy.py').write_text('def main(): return None\n')
    (source/'tools/t001.py').write_text('def run(inputs): return 1\n')
    (source/'contracts/t001.json').write_text('{"name":"geometry","purpose":"test","replayable":true}')
    parent = {'version': 'prepared', 'registry': registry,
              'hashes': {str(p.relative_to(source)): hashlib.sha256(p.read_bytes()).hexdigest()
                         for p in source.rglob('*') if p.is_file()}}
    (source/'tools/t001.py').write_text('def run(inputs): return 2\n')
    review = {k: 'Reviewed.' for k in ['summary', 'runtime_and_stopping',
        'observations_and_state', 'control_flow_and_recovery', 'tool_wiring']}
    review.update(tool_changes={}, addressed_issue_ids=[], unresolved_issue_ids=[])
    (root/'batch.json').write_text(json.dumps({'candidates': [
        {'slot': 1, 'tool_variants': {}, 'reason': 'Use revised tool.', 'integration': review}]}))
    replies.extend([{'delta': {'content': 'DONE'}},
        tool('edit_file', {'path': 'outputs/batch/batch.json', 'old_text': '"tool_changes": {}',
                          'new_text': '"tool_changes": {"t001": "Use revised numerical function."}'}),
        {'delta': {'content': 'FIXED'}}])
    policy = adapter.model_request_policy(scope={'required_files': ['outputs/batch/batch.json'],
        'integration_check': {'directory': 'outputs/batch', 'parent': parent, 'issues': [],
                              'available_slots': [1], 'choices': {}}})
    rc, payload = adapter.run_deepseek_harness_agent(prompt='Finish integration.',
        model='qwen-test', reasoning_effort='medium', workspace=workspace,
        role_root=tmp_path/'history', turn=1, session_id='automatic-integration', timeout_seconds=40,
        request_policy=policy, response_path=tmp_path/'response.json', log_path=tmp_path/'runtime.log',
        environment={'ASPIRE_DSH_BIN': os.environ['ASPIRE_DSH_BIN'],
                     'ASPIRE_OPENAI_BASE_URL': endpoint, 'DSH_BUDGET_GUIDANCE_MODE': 'stage_events'})
    assert rc == 0, payload
    assert len(requests) == 3
    assert "missing=['t001']" in json.dumps(requests[1]['messages'])
    assert payload['delivery']['complete']


@pytest.mark.parametrize('defect', ['missing_target', 'unsupported_schema', 'missing_source', 'missing_runtime', 'missing_evidence'])
def test_preparation_feedback_automatically_reopens_incomplete_delivery(tmp_path, model_server, defect):
    endpoint, requests, replies = model_server
    workspace = tmp_path/'workspace'
    root = workspace/'outputs/prepared'
    (root/'tools').mkdir(parents=True)
    (root/'contracts').mkdir()
    (root/'policy.py').write_text('def main(): pass\n')
    (root/'registry.json').write_text('{"tools":{"t001":{"name":"geometry"}}}')
    (root/'tools/t001.py').write_text('def run(inputs): return inputs\n')
    (root/'contracts/t001.json').write_text('{"name":"geometry"}')
    (root/'plan.json').write_text('{"tool_targets":[]}')
    repair_path = 'outputs/prepared/plan.json'
    repair_text = '{"tool_targets":[{"tool_id":"t001"}]}'
    expected_error = "missing=['t001']"
    check_spec = {'directory': 'outputs/prepared', 'required_tool_ids': ['t001']}
    if defect == 'unsupported_schema':
        (root/'plan.json').write_text(repair_text)
        (root/'contracts/t001.json').write_text('{"name":"geometry","output_schema":{"type":"object"}}')
        repair_path = 'outputs/prepared/contracts/t001.json'
        repair_text = '{"name":"geometry","output_schema":{"type":"dict"}}'
        expected_error = "unsupported output_schema type 'object'"
    elif defect == 'missing_source':
        (root/'plan.json').write_text('{"tool_candidates":[{"source_ref":"code:a","evidence_refs":["execution-1"]}]}')
        repair_text = '{"tool_candidates":[{"source_ref":"code:a","evidence_refs":["execution-1"]},{"source_ref":"code:b","evidence_refs":["execution-1"]}]}'
        expected_error = 'discovery omitted source entries: code:b'
        check_spec = {'directory': 'outputs/prepared', 'plan_only': True,
                      'default_version': 'v1', 'source_refs_by_version': {'v1': ['code:a', 'code:b']}}
    elif defect == 'missing_evidence':
        (root/'plan.json').write_text('{"tool_candidates":[{"candidate_id":"c1","source_ref":"code:a","evidence_refs":[]}]}')
        repair_text = '{"tool_candidates":[{"candidate_id":"c1","source_ref":"code:a","evidence_refs":["execution-1"]}]}'
        expected_error = 'needs actual execution/call evidence_refs'
        check_spec = {'directory': 'outputs/prepared', 'plan_only': True,
                      'default_version': 'v1', 'source_refs_by_version': {'v1': ['code:a']}}
    elif defect == 'missing_runtime':
        (root/'plan.json').write_text(repair_text)
        policy_code = "def main(): return runtime.call_tool('t001', {})\n"
        (root/'policy.py').write_text(policy_code)
        repair_path = 'outputs/prepared/policy.py'
        repair_text = 'import runtime\n' + policy_code
        expected_error = 'undefined runtime'
    replies.extend([{'delta': {'content': 'DONE'}},
        tool('write_file', {'path': repair_path, 'content': repair_text}),
        {'delta': {'content': 'FIXED'}}])
    policy = adapter.model_request_policy(scope={
        'required_files': ['outputs/prepared/plan.json'],
        'preparation_check': check_spec})
    rc, payload = adapter.run_deepseek_harness_agent(prompt='Finish preparation.',
        model='qwen-test', reasoning_effort='medium', workspace=workspace,
        role_root=tmp_path/'history', turn=1, session_id='automatic-preparation', timeout_seconds=40,
        request_policy=policy, response_path=tmp_path/'response.json', log_path=tmp_path/'runtime.log',
        environment={'ASPIRE_DSH_BIN': os.environ['ASPIRE_DSH_BIN'],
                     'ASPIRE_OPENAI_BASE_URL': endpoint,
                     'DSH_BUDGET_GUIDANCE_MODE': 'stage_events'})
    assert rc == 0, payload
    assert len(requests) == 3
    assert expected_error in json.dumps(requests[1]['messages'])
    assert payload['delivery']['complete']
    assert payload['result'] == 'FIXED'


@pytest.mark.parametrize('preserve_thinking', [True, False])
def test_system_workspace_rules_reach_wire_without_user_role_duplicate(tmp_path, model_server, preserve_thinking):
    endpoint, requests, replies = model_server
    replies.extend([tool('write_file', {'path': 'outputs/value.txt', 'content': 'saved'}),
                    {'delta': {'content': 'DONE'}}])
    workspace = tmp_path/'workspace'
    workspace.mkdir()
    rc, payload = adapter.run_deepseek_harness_agent(prompt='Save the requested file.',
        model='qwen-test', reasoning_effort='medium', workspace=workspace,
        role_root=tmp_path/'history', turn=1, session_id='system-rules', timeout_seconds=40,
        response_path=tmp_path/'response.json', log_path=tmp_path/'runtime.log',
        workspace_instructions='CANONICAL_RULE_MARKER: use only public task evidence.',
        environment={'ASPIRE_DSH_BIN': os.environ['ASPIRE_DSH_BIN'],
            'ASPIRE_OPENAI_BASE_URL': endpoint, 'DSH_WORKSPACE_INSTRUCTION_CHANNEL': 'system',
            'DSH_QWEN_PRESERVE_THINKING': '1' if preserve_thinking else '0',
            'DSH_BUDGET_GUIDANCE_MODE': 'stage_events'})
    assert rc == 0, payload
    assert len(requests) == 2
    for request in requests:
        system = [m for m in request['messages'] if m['role'] == 'system']
        assert sum('CANONICAL_RULE_MARKER' in str(m['content']) for m in system) == 1
        assert not any('CANONICAL_RULE_MARKER' in str(m['content'])
                       for m in request['messages'] if m['role'] != 'system')
        assert len(request['tools']) == 8
        assert request['chat_template_kwargs']['preserve_thinking'] is preserve_thinking
    assert payload['runtime_policy']['preserve_thinking'] is preserve_thinking
    assert (workspace/'outputs/value.txt').read_text() == 'saved'


def test_stage_event_guidance_preserves_tools_without_repeated_countdowns(tmp_path, model_server):
    endpoint, requests, replies = model_server
    replies.extend([tool('write_file', {'path': 'outputs/value.txt', 'content': 'one'}),
                    tool('read_file', {'path': 'outputs/value.txt'}),
                    tool('edit_file', {'path': 'outputs/value.txt', 'old_text': 'one', 'new_text': 'two'}),
                    {'delta': {'content': 'DONE'}}])
    rc, payload = run(tmp_path, endpoint,
        extra_environment={'DSH_BUDGET_GUIDANCE_MODE': 'stage_events'})
    assert rc == 0, payload
    assert len(requests) == 4
    assert (tmp_path/'workspace/outputs/value.txt').read_text() == 'two'
    notices = [str(m.get('content', '')) for m in requests[-1]['messages']
               if m['role'] == 'user' and 'Controller stage deadline' in str(m.get('content', ''))]
    assert len(notices) == 1
    assert 'read_file/write_file/edit_file/move_file/copy_file' in notices[0]
    assert 'save work throughout' in notices[0]


@pytest.mark.parametrize('refresh,expected_notices', [('0', 4), ('300', 1)])
def test_countdown_coalescing_keeps_every_tool_roundtrip(tmp_path, model_server, refresh, expected_notices):
    endpoint, requests, replies = model_server
    replies.extend([tool('write_file', {'path': 'outputs/value.txt', 'content': 'one'}),
                    tool('read_file', {'path': 'outputs/value.txt'}),
                    tool('edit_file', {'path': 'outputs/value.txt', 'old_text': 'one', 'new_text': 'two'}),
                    {'delta': {'content': 'DONE'}}])
    rc, payload = run(tmp_path, endpoint,
        extra_environment={'DSH_BUDGET_GUIDANCE_REFRESH_SECONDS': refresh})
    assert rc == 0, payload
    assert len(requests) == 4
    assert [call['name'] for call in payload['tool_calls']] == ['write_file', 'read_file', 'edit_file']
    assert (tmp_path/'workspace/outputs/value.txt').read_text() == 'two'
    last = requests[-1]['messages']
    text = lambda message: str(message.get('content', ''))
    assert sum('seconds remain in this stage' in text(m) or 'wall-time budget of' in text(m)
               for m in last if m['role'] == 'user') == expected_notices


@pytest.mark.parametrize('mode', ['per_request', 'stage_events'])
def test_coalesced_guidance_still_announces_closeout_immediately(tmp_path, model_server, mode):
    endpoint, requests, replies = model_server
    delayed = tool('write_file', {'path': 'outputs/value.txt', 'content': 'one'})
    delayed['delay'] = .5
    replies.extend([delayed, {'delta': {'content': 'DONE'}}])
    workspace = tmp_path/'workspace'
    workspace.mkdir()
    policy = adapter.model_request_policy({'time_budget': {'analysis_seconds': .25, 'closeout_seconds': 30}})
    rc, payload = adapter.run_deepseek_harness_agent(prompt='Save the requested file.',
        model='qwen-test', reasoning_effort='medium', workspace=workspace,
        role_root=tmp_path/'history', turn=1, session_id='phase-transition', timeout_seconds=40,
        request_timeout_seconds=None, response_path=tmp_path/'response.json',
        log_path=tmp_path/'runtime.log', request_policy=policy,
        environment={'ASPIRE_DSH_BIN': os.environ['ASPIRE_DSH_BIN'],
                     'ASPIRE_OPENAI_BASE_URL': endpoint,
                     'DSH_BUDGET_GUIDANCE_MODE': mode,
                     'DSH_BUDGET_GUIDANCE_REFRESH_SECONDS': '300'})
    assert rc == 0, payload
    user_messages = [str(m.get('content', '')) for m in requests[-1]['messages'] if m['role'] == 'user']
    assert any('Current closeout is enforced' in text or 'Closeout is enforced' in text for text in user_messages)


@pytest.mark.parametrize('temperature', [None, '0', '0.6', '1.0'])
def test_optional_research_temperature_preserves_tool_conversation(tmp_path, model_server, temperature):
    endpoint, requests, replies = model_server
    replies.extend([tool('write_file', {'path': 'outputs/value.txt', 'content': 'checked'}),
                    {'delta': {'content': 'DONE'}}])
    env = {} if temperature is None else {'DSH_RESEARCH_TEMPERATURE': temperature}
    rc, result = run(tmp_path, endpoint, extra_environment=env)
    assert rc == 0, result
    assert len(requests) == 2 and result['tool_calls'][0]['name'] == 'write_file'
    for body in requests:
        if temperature is None:
            assert 'temperature' not in body
        else:
            assert body['temperature'] == float(temperature)
        assert body['thinking_token_budget'] == 8192
        assert body['chat_template_kwargs']['enable_thinking'] is True


def test_canonical_environment_and_no_inherited_capx_deadline(tmp_path, model_server, monkeypatch):
    from robolab.benchmark.unified import resolve, environment
    from robolab.benchmark.active_budget import ActiveBudget
    endpoint, requests, replies = model_server
    monkeypatch.setenv('HARNESS_BASE_URL', 'http://127.0.0.1:1/wrong')
    monkeypatch.setenv('HARNESS_DSH_BIN', '/missing/old/runtime')
    clock = ActiveBudget(tmp_path/'expired-capx.json'); clock.initialize(.01)
    clock.update('previous-request', 'running'); time.sleep(.02)
    monkeypatch.setenv('CAPX_ACTIVE_BUDGET_FILE', str(clock.path))
    config = resolve('configs/benchmark/default.yaml', 'aspire')
    config['model']['name'] = 'qwen-test'; config['model']['endpoints'] = [endpoint]
    env = environment(config, tmp_path)
    for key in ('DSH_MODEL_POOL_NAME', 'DSH_MODEL_POOL_URL', 'DSH_POOL_AFFINITY'):
        env.pop(key, None)
    replies.append({'delta': {'content': 'completed without CAP-X deadline'}})
    workspace = tmp_path/'workspace'; workspace.mkdir()
    rc, result = adapter.run_deepseek_harness_agent(prompt='Finish this stage.', model='qwen-test',
        reasoning_effort='medium', workspace=workspace, role_root=tmp_path/'actor', turn=1,
        session_id='canonical-config', timeout_seconds=None, request_timeout_seconds=None,
        response_path=tmp_path/'response.json', log_path=tmp_path/'runtime.log', environment=env)
    assert rc==0, result
    assert len(requests)==1 and requests[0]['model']=='qwen-test'
    assert clock.snapshot()['remaining_seconds']==0


def test_shared_deadline_allows_long_tool_conversation_without_count_cap(tmp_path, model_server):
    endpoint, requests, replies = model_server
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    replies.append({**tool('write_file', {'path': 'outputs/answer.txt', 'content': 'complete'}), 'delay': 2})
    replies.extend(tool('read_file', {'path': 'outputs/answer.txt'}) for _ in range(64))
    replies.append({'delta': {'content': 'done'}, 'delay': 2})
    env = {**os.environ, 'ASPIRE_OPENAI_BASE_URL': endpoint,
           'QWEN_MAX_TOKENS': '20480'}
    env.pop('DSH_MODEL_POOL_URL', None)
    env.pop('DSH_MODEL_POOL_NAME', None)
    rc, payload = adapter.run_deepseek_harness_agent(
        prompt='Write answer.txt, then finish.', model='qwen-test', reasoning_effort='medium',
        workspace=workspace, role_root=tmp_path/'role', turn=1, session_id='unbounded-test',
        timeout_seconds=None, response_path=tmp_path/'response.json',
        log_path=tmp_path/'agent.log', environment=env)
    assert rc == 0, payload
    assert (workspace/'outputs/answer.txt').read_text() == 'complete'
    assert payload['usage']['output_tokens'] > 1
    assert len(requests) == 66
    assert 'finalization' not in payload
    assert all('FINALIZE NOW' not in json.dumps(r) and 'Stage time remaining:' not in json.dumps(r) for r in requests)


@pytest.mark.parametrize('budget', [8192, 6144])
def test_capx_matched_parameters_reach_wire(tmp_path, model_server, monkeypatch, budget):
    from types import SimpleNamespace
    from robolab.benchmark.harness_completion import query_harness_completion
    endpoint, requests, replies = model_server
    monkeypatch.setenv('CAPX_HARNESS_ROOT', str(tmp_path / 'capx'))
    monkeypatch.setenv('CAPX_HARNESS_TEMPERATURE', '1.0')
    monkeypatch.setenv('DSH_QWEN_THINKING_BUDGET', str(budget))
    monkeypatch.setenv('CAPX_QWEN_REQUEST_TIMEOUT_SECONDS', '400')
    replies.append({'delta': {'content': 'print(42)'}})
    args = SimpleNamespace(model='qwen-test', server_url=endpoint, api_key=None,
                           reasoning_effort='medium', max_tokens=20480, temperature=0.2)
    query_harness_completion(args, [{'role': 'system', 'content': 'Generate code'},
                                    {'role': 'user', 'content': 'Print 42'}])
    assert requests[0].get('tool_choice') in (None,'none')
    assert requests[0]['temperature'] == 1.0
    assert requests[0]['max_tokens'] == 20480
    assert requests[0]['thinking_token_budget'] == budget
    assert requests[0]['chat_template_kwargs']['enable_thinking'] is True
    assert requests[0]['chat_template_kwargs']['reasoning_effort'] == 'medium'


def run(tmp_path, endpoint, turn=1, prompt='perform test', extra_environment=None, request_timeout_seconds=None, timeout_seconds=40, reasoning_effort='medium', cancel_event=None, exact_preflight=None):
    workspace = tmp_path / 'workspace'
    workspace.mkdir(exist_ok=True)
    return adapter.run_deepseek_harness_agent(prompt=prompt, model='qwen-test', reasoning_effort=reasoning_effort,
        workspace=workspace, role_root=tmp_path / 'history', turn=turn, session_id='test-session',
        timeout_seconds=timeout_seconds, request_timeout_seconds=request_timeout_seconds, cancel_event=cancel_event,
        request_policy=None if exact_preflight is None else adapter.model_request_policy(scope={'project_pending_context': exact_preflight}),
        response_path=tmp_path / f'result-{turn}.json',
        log_path=tmp_path / 'runtime.log', environment={'ASPIRE_DSH_BIN': os.environ['ASPIRE_DSH_BIN'],
        'ASPIRE_OPENAI_BASE_URL': endpoint, 'ASPIRE_OPENAI_API_KEY': 'local', **(extra_environment or {})})


def test_transport_releases_a_lease_rejected_before_inference(model_server):
    import subprocess
    from robolab.benchmark.harness_model_pool import ModelPools, make_server
    endpoint, requests, _ = model_server
    pools = ModelPools({'test': [{'base_url': endpoint, 'model': 'different-model'}]}, per_backend=1)
    coordinator = make_server(pools)
    threading.Thread(target=coordinator.serve_forever, daemon=True).start()
    module = Path(adapter.__file__).with_name('harness_transport.mjs').as_uri()
    script = f"""
import {{ installModelPoolTransport }} from {json.dumps(module)};
const events = [];
const scoped = installModelPoolTransport(event => events.push(event));
async function* request() {{
  const response = await fetch({json.dumps(endpoint + '/chat/completions')}, {{
    method: 'POST', headers: {{'content-type': 'application/json'}},
    body: JSON.stringify({{model: 'qwen-test'}})
  }});
  yield await response.text();
}}
let error;
try {{ for await (const event of scoped({{model: 'qwen-test'}}, request)) {{}} }}
catch (caught) {{ error = String(caught); }}
console.log(JSON.stringify({{error, events}}));
"""
    try:
        result = subprocess.run(['node', '--input-type=module', '-e', script],
            env={**os.environ, 'DSH_MODEL_POOL_URL': f'http://127.0.0.1:{coordinator.server_port}',
                 'DSH_MODEL_POOL_NAME': 'test', 'DSH_REQUEST_TIMEOUT_SECONDS': '0'},
            capture_output=True, text=True, check=True, timeout=10)
        report = json.loads(result.stdout)
        assert 'Model pool returned a different model' in report['error']
        assert not requests
        assert pools.metrics()['test']['backends'][0]['active'] == 0
        assert any(event.get('lease_released') is True for event in report['events'])
    finally:
        coordinator.shutdown(); coordinator.server_close()


@pytest.mark.parametrize('affinity', [False, True])
def test_harness_routes_each_request_and_keeps_session_across_backends(tmp_path, model_server, affinity):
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
        if affinity:
            environment['DSH_POOL_AFFINITY'] = '1'
        rc, payload = run(tmp_path, endpoint, prompt='retain-private-marker', extra_environment=environment)
        assert rc == 0, payload
        rc, payload = run(tmp_path, endpoint, turn=2, extra_environment=environment)
        assert rc == 0, payload
        assert 'retain-private-marker' in json.dumps(requests[-1]['messages'])
        assert 'retained-marker' in json.dumps(requests[-1]['messages'])
        routes = []
        for path in [tmp_path / 'result-1.events.jsonl', tmp_path / 'result-2.events.jsonl']:
            routes += [row for line in path.read_text().splitlines() if (row := json.loads(line)).get('type') == 'pool_route']
        assert [row['backend_index'] for row in routes] == ([0, 0, 0] if affinity else [0, 1, 0])
        if affinity:
            assert [row['affinity_hit'] for row in routes] == [False, True, True]
        assert all(row['active'] == 0 for row in pools.metrics()['aspire']['backends'])
        assert all(request['max_tokens'] == 20480 for request in requests)
    finally:
        coordinator.shutdown()
        coordinator.server_close()


@pytest.mark.parametrize('lose_lease', [False, True])
def test_unbounded_pool_stream_renews_or_aborts_on_lost_lease(tmp_path, model_server, lose_lease):
    from robolab.benchmark.harness_model_pool import ModelPools, make_server
    endpoint, requests, replies = model_server
    class ShortLeasePool(ModelPools):
        renewals = 0
        events = None
        def acquire(self, *args, **kwargs):
            reply = super().acquire(*args, **kwargs)
            assert kwargs['request_seconds'] == 0
            assert kwargs['timeout'] == 0
            self.events = [('acquire', time.monotonic())]
            # Native provider startup can block its event loop for a few seconds.
            # Leave startup margin, but hold the response beyond the initial TTL.
            self.leases[reply['lease_id']].update(duration=10, expires=time.monotonic()+10)
            reply.update(lease_seconds=10, renew_after_seconds=.5)
            return reply
        def renew(self, ident):
            self.renewals += 1
            self.events.append(('renew', time.monotonic()))
            if lose_lease:
                self.release(ident, 'test_coordinator_lost_state')
            return super().renew(ident)
    pools = ShortLeasePool({'aspire': [{'base_url': endpoint, 'model': 'qwen-test'}]}, per_backend=1)
    coordinator = make_server(pools)
    threading.Thread(target=coordinator.serve_forever, daemon=True).start()
    try:
        replies.append({'delta': {'content': 'DONE'}, 'delay': 1, 'stream_delay': 12})
        rc, payload = run(tmp_path, endpoint, extra_environment={
            'DSH_MODEL_POOL_URL': f'http://127.0.0.1:{coordinator.server_port}',
            'DSH_MODEL_POOL_NAME': 'aspire'})
        assert (rc != 0) if lose_lease else (rc == 0), (payload, pools.events)
        assert pools.renewals >= (1 if lose_lease else 3), pools.events
        assert pools.metrics()['aspire']['finished'].get('lease_expired', 0) == 0
        assert not pools.leases
        events = [json.loads(line) for line in (tmp_path/'result-1.events.jsonl').read_text().splitlines()]
        assert any(e.get('type') == 'pool_lease_lost' for e in events) == lose_lease
        if not lose_lease:
            assert payload['result'] == 'DONE'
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
    assert body['chat_template_kwargs']['enable_thinking'] is True
    assert body['max_tokens'] == 20480
    assert not body.get('tools')
    assert body['messages'][0] == prompt[0]
    assert body['messages'][1]['content'][0]['text'] == 'exact task observation'
    assert uri in json.dumps(body)
    response = json.loads(Path(result['harness_response']).read_text())
    assert response['provider'] == 'deepseek_harness'
    assert response['num_turns'] == 1
    assert response['tool_names'] == []


def test_real_harness_reads_numpy_through_bash(tmp_path, model_server):
    import numpy as np
    endpoint, requests, replies = model_server
    directory=tmp_path/'workspace/inputs';directory.mkdir(parents=True)
    np.save(directory/'depth.npy',np.arange(6).reshape(2,3))
    replies.extend([tool('bash',{'command': 'python -c "import numpy as np; print(np.load(\'inputs/depth.npy\',allow_pickle=False).tolist())"'}),{'delta':{'content':'DONE'}}])
    rc,payload=run(tmp_path,endpoint)
    assert rc==0,payload
    result=next(m for m in requests[1]['messages'] if m['role']=='tool')
    assert '"ok": true' in result['content'] and '[[0, 1, 2], [3, 4, 5]]' in result['content']
    assert payload['tool_calls'][0]['is_error'] is False


def test_real_harness_tool_roundtrip_and_durable_resume(tmp_path, model_server):
    endpoint, requests, replies = model_server
    replies.extend([tool('write_file', {'path': 'outputs/proof.json', 'content': '{"marker":"secret123"}'}),
                    {'delta': {'content': 'DONE'}}, {'delta': {'content': 'RESUMED'}}])
    rc, payload = run(tmp_path, endpoint, prompt='private marker secret123')
    assert rc == 0, payload
    assert payload['usage']['output_tokens'] == 40
    assert requests[0]['chat_template_kwargs']['enable_thinking'] is True
    assert requests[0]['max_tokens'] == 20480
    assert requests[0]['stream'] is True
    assert set(t['function']['name'] for t in requests[0]['tools']) == set(t['name'] for t in adapter.WORKSPACE_TOOLS)
    assert any(m.get('reasoning_content') for m in requests[1]['messages'] if m['role'] == 'assistant')
    tool_results = [m for m in requests[1]['messages'] if m['role'] == 'tool']
    assert len(tool_results) == 1
    assert tool_results[0]['tool_call_id'] == 'call-1'
    assert json.loads(tool_results[0]['content'])['ok'] is True
    rc, payload = run(tmp_path, endpoint, turn=2)
    assert rc == 0, payload
    assert 'private marker secret123' in json.dumps(requests[-1]['messages'])
    assert (tmp_path / 'workspace/outputs/proof.json').is_file()


def test_resumed_actor_uses_current_phase_prompt_without_rewriting_history(tmp_path, model_server, monkeypatch):
    from robolab.benchmark import aspire
    endpoint, requests, replies = model_server
    for key in ('DSH_MODEL_POOL_NAME', 'DSH_MODEL_POOL_URL', 'DSH_POOL_AFFINITY'):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv('ASPIRE_OPENAI_BASE_URL', endpoint)
    monkeypatch.setenv('HARNESS_BASE_URL', endpoint)
    monkeypatch.setenv('ASPIRE_OPENAI_API_KEY', 'local')
    templates = tmp_path/'source-prompts'
    phase = 'fix-loop/prompts/initial.md'
    (templates/phase).parent.mkdir(parents=True)
    for name in ('agent-rules.md', 'skill-promotion.md', 'transfer.md'):
        (templates/name).write_text('Owned prompt fixture: '+name)
    (templates/phase).write_text('PHASE_GUIDANCE_VERSION_ONE')
    monkeypatch.setattr(aspire, 'PROMPTS', templates)
    workspace = tmp_path/'workspace'; workspace.mkdir()
    root = tmp_path/'actor'
    # Simulate an existing campaign's private template snapshot. It is history,
    # not an authoritative source of instructions after an approved code update.
    import shutil
    shutil.copytree(templates, root/'prompts')
    config = {'model': {'name': 'qwen-test', 'reasoning_effort': 'medium'}}
    replies.extend([{'delta': {'content': 'FIRST_COMPLETE'}},
                    {'delta': {'content': 'SECOND_COMPLETE'}}])
    first = aspire.TaskActor(config, root, workspace, 'fix')
    # This test exercises prompt/session continuity only.  Use neutral stage
    # names so it does not also invoke the real Fix-stage deliverable contract.
    first.run('phase_one', [phase], {})
    session_id = first.session.state['session_id']
    saved_first = (root/'turn_001/prompt.md').read_bytes()
    (templates/phase).write_text('PHASE_GUIDANCE_VERSION_TWO')
    updated_rules = (templates/'agent-rules.md').read_text().replace('Owned', 'Newer')
    (templates/'agent-rules.md').write_text(updated_rules)
    resumed = aspire.TaskActor(config, root, workspace, 'fix')
    resumed.run('phase_one', [phase], {})  # Completed turn remains completed.
    assert len(requests) == 1
    resumed.run('phase_two', [phase], {})
    assert len(requests) == 2
    last_user = [m for m in requests[-1]['messages']
                 if m['role'] == 'user' and 'PHASE_GUIDANCE_VERSION_' in json.dumps(m)][-1]
    assert 'PHASE_GUIDANCE_VERSION_TWO' in json.dumps(last_user)
    assert 'PHASE_GUIDANCE_VERSION_ONE' not in json.dumps(last_user)
    assert 'PHASE_GUIDANCE_VERSION_ONE' in json.dumps(requests[-1]['messages'])
    assert updated_rules in json.dumps(requests[-1]['messages'])
    assert resumed.session.state['session_id'] == session_id
    assert (root/'turn_001/prompt.md').read_bytes() == saved_first
    assert (root/'prompts'/phase).read_text() == 'PHASE_GUIDANCE_VERSION_ONE'
    assert 'PHASE_GUIDANCE_VERSION_TWO' in (root/'turn_002/prompt.md').read_text()


@pytest.mark.parametrize('role', ['fix', 'evo'])
def test_actor_rules_reload_after_native_compaction_without_host_instructions(tmp_path, model_server, monkeypatch, role):
    from robolab.benchmark import aspire
    endpoint, requests, replies = model_server
    for key in ('DSH_MODEL_POOL_NAME', 'DSH_MODEL_POOL_URL', 'DSH_POOL_AFFINITY'):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv('ASPIRE_OPENAI_BASE_URL', endpoint)
    monkeypatch.setenv('HARNESS_BASE_URL', endpoint)
    monkeypatch.setenv('ASPIRE_OPENAI_API_KEY', 'local')
    rules = (aspire.PROMPTS/'agent-rules.md').read_text()
    templates = tmp_path/'source-prompts'; templates.mkdir()
    (templates/'agent-rules.md').write_text(rules)
    (templates/'first.md').write_text('HISTORY-KEEP-123 ' + 'old context ' * 15000)
    (templates/'next.md').write_text('RECENT-KEEP-456 ' + 'new context ' * 16000)
    monkeypatch.setattr(aspire, 'PROMPTS', templates)
    workspace = tmp_path/'workspace'; workspace.mkdir()
    (tmp_path/'AGENTS.md').write_text('PRIVATE_PARENT_INSTRUCTIONS')
    (workspace/'AGENTS.md').write_text('UNSELECTED_WORKSPACE_INSTRUCTIONS')
    replies.extend([
        {'delta': {'content': 'First stage complete.'}, 'prompt_tokens': 45000},
        {**tool('glob_files', {'pattern': '*.txt'}), 'prompt_tokens': 112000},
        # Deliberately omit runtime rules from the model-generated summary.
        {'delta': {'content': 'Checkpoint: keep HISTORY-KEEP-123.'}},
        tool('write_file', {'path': 'outputs/after-summary.txt', 'content': 'continued'}),
        {'delta': {'content': 'Second stage complete.'}},
    ])
    root = tmp_path/'actor'
    config = {'model': {'name': 'qwen-test', 'reasoning_effort': 'medium'}}
    actor = aspire.TaskActor(config, root, workspace, role)
    actor.run('first', ['first.md'], {})
    result = actor.run('next', ['next.md'], {})
    assert any(call['purpose'] == 'compaction' for call in result['api_calls'])
    assert len(requests) == 5
    for request in (requests[0], requests[3], requests[4]):
        messages = request['messages']
        assert any(rules in m['content'] for m in messages
                   if m['role'] == 'user' and isinstance(m['content'], str))
        assert all('deployed Python environment' not in json.dumps(m)
                   for m in messages if m['role'] == 'system')
        assert 'PRIVATE_PARENT_INSTRUCTIONS' not in json.dumps(messages)
        assert 'UNSELECTED_WORKSPACE_INSTRUCTIONS' not in json.dumps(messages)
    assert 'RECENT-KEEP-456' in json.dumps(requests[-1]['messages'])
    assert (workspace/'outputs/after-summary.txt').read_text() == 'continued'
    log = next((root/'harness/sessions').rglob('session.v3.jsonl'))
    events = [json.loads(line) for line in log.read_text().splitlines()]
    loads = [event for event in events if event['type'] == 'user/message'
             and event['data'].get('source', {}).get('kind') == 'agent-instructions']
    assert len(loads) == 2
    compact_end = next(event['seq'] for event in events if event['type'] == 'compaction/end')
    assert loads[1]['seq'] > compact_end
    assert rules not in (root/'turn_002/prompt.md').read_text()


def test_real_harness_rejects_escape_and_keeps_image(tmp_path, model_server):
    from PIL import Image
    endpoint, requests, replies = model_server
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    Image.new('RGB', (32, 32), 'red').save(workspace / 'red.png')
    replies.extend([tool('read_file', {'path': '../private.txt', 'start_line': None, 'end_line': None}),
                    tool('read_file', {'path': str(workspace / 'red.png')}), {'delta': {'content': 'DONE'}}])
    rc, payload = run(tmp_path, endpoint)
    assert rc == 0, payload
    denied = next(m for m in requests[1]['messages'] if m['role'] == 'tool')
    assert denied["content"].startswith("Error:")
    assert 'data:image/png;base64,' in json.dumps(requests[2]['messages'])


@pytest.mark.parametrize('name,arguments', [
    ('read_file', {'path': 'large.txt'}),
    ('grep_files', {'path': 'large.txt', 'pattern': 'needle'}),
])
def test_oversized_text_returns_small_error_and_allows_targeted_read(
    tmp_path, model_server, name, arguments
):
    endpoint, requests, replies = model_server
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    original = 'needle ' + 'x' * 100_000 + '\nEND_OF_RECORD\n'
    (workspace / 'large.txt').write_text(original)
    replies.extend([
        tool(name, arguments),
        tool('bash', {'command': 'python -c "from pathlib import Path; print(Path(\'large.txt\').read_text().splitlines()[-1])"'}),
        {'delta': {'content': 'DONE'}},
    ])
    rc, payload = run(tmp_path, endpoint)
    assert rc == 0, payload
    error = next(m for m in requests[1]['messages'] if m['role'] == 'tool')
    assert error['content'].startswith('Error:')
    assert 'character page' in error['content']
    assert len(error['content']) < 1000
    for request in requests:
        assert 'x' * 1000 not in json.dumps(request['messages'])
    results = [m for m in requests[2]['messages'] if m['role'] == 'tool']
    assert any('END_OF_RECORD' in m['content'] for m in results)
    assert (workspace / 'large.txt').read_text() == original


def test_invalid_numpy_selection_returns_to_agent_without_scheduler_retry(tmp_path, model_server):
    import numpy as np
    endpoint, requests, replies = model_server
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    np.save(workspace / 'depth.npy', np.arange(16).reshape(4, 4))
    replies.extend([
        tool('bash', {'command': 'python -c "import numpy as np; a=np.load(\'depth.npy\'); print(a[0:2:0])"'}),
        tool('bash', {'command': 'python -c "import numpy as np; a=np.load(\'depth.npy\'); print(a[0:2,1:3].tolist())"'}),
        {'delta': {'content': 'DONE'}},
    ])
    rc, payload = run(tmp_path, endpoint)
    assert rc == 0, payload
    assert len(requests) == 3
    assert 'slice step cannot be zero' in json.dumps(requests[1]['messages'])
    returned = [m for m in requests[2]['messages'] if m['role'] == 'tool']
    assert json.loads(returned[-1]['content'])['stdout'].strip() == '[[1, 2], [5, 6]]'


def test_bash_timeout_preserves_partial_output_for_next_model_request(tmp_path, model_server):
    endpoint, requests, replies = model_server
    replies.extend([
        tool('bash', {'command': "sleep 0; printf 'partial evidence\\n'; printf 'diagnostic detail\\n' >&2; sleep 10",
                      'timeout_seconds': 1}),
        {'delta': {'content': 'Observed timeout and partial evidence'}},
    ])
    rc, payload = run(tmp_path, endpoint)
    assert rc == 0, payload
    assert len(requests) == 2
    result = next(m for m in requests[1]['messages'] if m['role'] == 'tool')
    assert result['content'].startswith('Error:')
    assert 'bash timeout after 1s' in result['content']
    assert 'partial evidence' in result['content']
    assert 'diagnostic detail' in result['content']
    assert 'returncode' in result['content']
    assert payload['tool_calls'][0]['is_error'] is True
    output = next((tmp_path / 'workspace/outputs/.bash').iterdir())
    assert (output / 'stdout.txt').read_text() == 'partial evidence\n'
    assert (output / 'stderr.txt').read_text() == 'diagnostic detail\n'


def test_bash_foreground_timeout_returns_control_to_harness(tmp_path, model_server):
    endpoint, requests, replies = model_server
    replies.extend([
        tool('bash', {'command': 'echo started; while [ ! -f outputs/continued.txt ]; do sleep .05; done; cat outputs/continued.txt > outputs/late.txt',
                      'timeout_seconds': 1}),
        tool('bash', {'command': 'echo continued > outputs/continued.tmp; mv outputs/continued.tmp outputs/continued.txt'}),
        {'delta': {'content': 'Received background job and continued'}},
    ])
    rc, payload = run(tmp_path, endpoint)
    assert rc == 0, payload
    assert len(requests) == 3
    result = next(m for m in requests[1]['messages'] if m['role'] == 'tool')
    handoff = json.loads(result['content'])
    assert handoff['running'] and handoff['moved_to_background']
    assert not payload['tool_calls'][0]['is_error']
    outputs = tmp_path / 'workspace/outputs'
    # Atomic publication followed by the background read proves ordering even
    # when two writes have the same filesystem timestamp.
    assert (outputs / 'continued.txt').read_text() == 'continued\n'
    assert (outputs / 'late.txt').read_text() == 'continued\n'
    assert json.loads(Path(handoff['result_file']).read_text())['ok']
    assert not Path(f"/proc/{handoff['pid']}").exists()


def test_harness_stopping_owned_background_job_reaps_its_children(tmp_path, model_server):
    import signal
    endpoint, requests, replies = model_server
    job = {}
    descendants = []
    def children_of(pid):
        children = [int(value) for value in Path(f'/proc/{pid}/task/{pid}/children').read_text().split()]
        return children + [child for parent in children for child in children_of(parent)]
    def stop_job(body):
        result = next(m for m in body['messages'] if m['role'] == 'tool')
        job.update(json.loads(result['content']))
        child_file = tmp_path / 'workspace/outputs/child.pid'
        deadline = time.monotonic() + 5
        while not child_file.exists() and time.monotonic() < deadline:
            time.sleep(.01)
        assert child_file.exists()
        descendants.extend(children_of(job['pid']))
        assert len(descendants) >= 3
        return tool('bash', {'stop_pid': job['pid']})
    replies.extend([
        tool('bash', {'command': 'sleep 60 & echo $! > outputs/child.pid; wait',
                      'run_in_background': True}),
        stop_job,
        {'delta': {'content': 'Stopped the background command'}},
    ])
    try:
        rc, payload = run(tmp_path, endpoint)
        assert rc == 0, payload
        assert len(requests) == 3
        result = json.loads(Path(job['result_file']).read_text())
        assert result['returncode'] != 0
        assert not payload['tool_calls'][1]['is_error']
        for child in descendants:
            try:
                state = Path(f'/proc/{child}/stat').read_text().rsplit(')', 1)[1].split()[0]
            except (FileNotFoundError, ProcessLookupError):
                state = None
            assert state is None or state == 'Z'
    finally:
        if 'pid' in job:
            try:
                os.killpg(job['pid'], signal.SIGKILL)
            except ProcessLookupError:
                pass


def test_harness_final_cancels_unclaimed_background_job(tmp_path, model_server):
    endpoint, requests, replies = model_server
    job = {}
    def finish_without_waiting(body):
        result = next(m for m in body['messages'] if m['role'] == 'tool')
        job.update(json.loads(result['content']))
        return {'delta': {'content': 'Final answer is complete'}}
    replies.extend([
        tool('bash', {'command': 'sleep 60', 'run_in_background': True}),
        finish_without_waiting,
    ])
    started = time.monotonic()
    rc, payload = run(tmp_path, endpoint)
    elapsed = time.monotonic() - started
    assert rc == 0, payload
    assert elapsed < 5
    assert len(requests) == 2
    result = json.loads(Path(job['result_file']).read_text())
    assert result['returncode'] != 0
    assert not Path(f"/proc/{job['pid']}").exists()


def test_length_continues_same_native_session_until_tools_and_answer_finish(tmp_path, model_server):
    endpoint, requests, replies = model_server
    replies.extend([
        {'delta': {'reasoning_content': 'Retain this reasoning.', 'content': 'unfinished analysis'}, 'finish': 'length'},
        {'delta': {'content': 'continued analysis'}, 'finish': 'length'},
        tool('write_file', {'path': 'outputs/answer.txt', 'content': 'complete'}),
        {'delta': {'content': 'DONE'}},
    ])
    rc, payload = run(tmp_path, endpoint)
    assert rc == 0, payload
    assert payload['terminal_reason'] == 'completed'
    assert [call['status'] for call in payload['api_calls']] == ['truncated', 'truncated', 'completed', 'completed']
    assert payload['num_turns'] == 4
    assert (tmp_path / 'workspace/outputs/answer.txt').read_text() == 'complete'
    assert len(requests) == 4
    assert len({request['max_tokens'] for request in requests}) == 1
    history = requests[1]['messages']
    partial = next(message for message in history if message.get('content') == 'unfinished analysis')
    assert partial['reasoning_content'] == 'Retain this reasoning.'
    assert any('output token limit' in str(m.get('content','')) for m in history)
    assert sum(message.get('content') == 'perform test' for message in requests[-1]['messages']) == 1
    assert payload['result'] == 'DONE'


@pytest.mark.parametrize('partial_arguments', [True, False])
def test_length_does_not_execute_truncated_tool_and_native_provider_closes_history(tmp_path, model_server, partial_arguments):
    endpoint, requests, replies = model_server
    partial = tool('write_file', {'path': 'outputs/answer.txt', 'content': 'WRONG'})
    if partial_arguments:
        partial['delta']['tool_calls'][0]['function']['arguments'] = '{"path":"outputs/answer.txt","content":"WRONG'
    partial['finish'] = 'length'
    file_existed_before_reissue = []
    def continue_after_truncation(body):
        file_existed_before_reissue.append((tmp_path / 'workspace/outputs/answer.txt').exists())
        reminder=json.dumps(body['messages'])
        assert 'Do not resend the same oversized response' in reminder
        assert 'existing budget and permissions' in reminder
        reply = tool('write_file', {'path': 'outputs/answer.txt', 'content': 'complete'})
        reply['delta']['tool_calls'][0]['id'] = 'call-2'
        return reply
    replies.extend([partial, continue_after_truncation, {'delta': {'content': 'DONE'}}])
    rc, payload = run(tmp_path, endpoint)
    assert rc == 0, payload
    assert len(requests) == 3
    assert file_existed_before_reissue == [False]
    # Native projection may omit an incomplete tool block or supply an error
    # result. Either way the next real HTTP request must have no dangling call.
    messages = requests[1]['messages']
    calls = {call['id'] for message in messages for call in message.get('tool_calls', [])}
    results = {message['tool_call_id'] for message in messages if message.get('role') == 'tool'}
    assert calls == results
    assert (tmp_path / 'workspace/outputs/answer.txt').read_text() == 'complete'


def test_one_shot_completion_still_reports_length(tmp_path, model_server):
    endpoint, requests, replies = model_server
    replies.append({'delta': {'content': 'unfinished code'}, 'finish': 'length'})
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    rc, payload = adapter.run_deepseek_harness_agent(
        prompt='Finish code.', model='qwen-test', reasoning_effort='medium', workspace=workspace,
        role_root=tmp_path / 'history', turn=1, session_id='completion-length', timeout_seconds=40,
        response_path=tmp_path / 'response.json', log_path=tmp_path / 'runtime.log',
        completion_contract={'system_prompt': 'Write code.', 'content': [{'type': 'text', 'text': 'Finish code.'}], 'temperature': 1.0},
        environment={'ASPIRE_DSH_BIN': os.environ['ASPIRE_DSH_BIN'], 'ASPIRE_OPENAI_BASE_URL': endpoint})
    assert rc == 1
    assert payload['terminal_reason'] == 'incomplete_response'
    assert len(requests) == 1


def test_missing_usage_is_unknown_and_does_not_repeat_successful_work(tmp_path, model_server):
    endpoint, _, replies = model_server
    replies.append({'delta': {'content': 'DONE'}, 'omit_usage': True})
    rc, payload = run(tmp_path, endpoint)
    assert rc == 0
    assert payload['terminal_reason'] == 'completed'
    assert payload['usage']['output_tokens'] is None


def test_native_context_recovery_does_not_require_usage_from_rejected_request(tmp_path, model_server):
    endpoint, requests, replies = model_server
    replies.extend([
        {'delta': {'content': 'First turn complete.'}},
        {'http_status': 400, 'error': {'message': "This model's maximum context length is 131072 tokens. Please reduce the length of the input prompt.",
                                     'type': 'BadRequestError', 'code': 400}},
        {'delta': {'content': 'Summary: immutable evidence is in inputs/facts.json.'}},
        {'delta': {'content': 'Recovered and complete.'}},
    ])
    # Each message fits the declared window; their combined history does not.
    # The old 30,000 repeats made the first message alone exceed 131,072
    # estimated tokens, which this always-accepting fixture had concealed.
    # Exercise the server-rejection fallback specifically. The default exact
    # preflight has independent coverage below and can prevent this rejection.
    rc, payload = run(tmp_path, endpoint, prompt='Historical evidence ' * 15000, exact_preflight=False)
    assert rc == 0, payload
    rc, payload = run(tmp_path, endpoint, turn=2, prompt='Recent evidence ' * 18000, exact_preflight=False)
    assert rc == 0, payload
    assert payload['terminal_reason'] == 'completed'
    assert payload['usage']['output_tokens'] is None  # Rejected request has no usage measurement.
    assert any(c['purpose'] == 'compaction' for c in payload['api_calls'])
    assert payload['api_calls'][0]['status'] == 'error'
    assert requests[2]['tool_choice'] == 'none'
    assert requests[3].get('tool_choice') != 'none'
    assert not replies


def test_large_initial_prompt_does_not_silently_reduce_output_cap(tmp_path, model_server):
    endpoint, requests, replies = model_server
    replies.append({'delta': {'content': 'DONE'}, 'prompt_tokens': 101284})
    # Large but inside this fixture tokenizer's window, including output.
    rc, payload = run(tmp_path, endpoint, prompt='background ' * 36000)
    assert rc == 0, payload
    assert requests[0]['max_tokens'] == 20480
    events = (tmp_path / 'result-1.events.jsonl').read_text()
    assert 'output_budget_transport' not in events


def test_native_overflow_summary_fits_window_and_preserves_uncompacted_tail(tmp_path, model_server):
    endpoint, requests, replies = model_server
    old = 'OLD-EVIDENCE ' + 'old ' * 58000
    recent = 'RECENT-UNCOMPACTED ' + 'recent ' * 39000
    rejected = {'http_status': 400, 'error': {
        'message': "This model's maximum context length is 131072 tokens. Please reduce the length of the input prompt.",
        'type': 'BadRequestError', 'code': 400}}

    def summarize(body):
        # The server rejects an oversized summary too, rather than accepting
        # every auxiliary request and hiding the production recovery defect.
        approximate_input = len(json.dumps(body['messages']) + json.dumps(body.get('tools', []))) / 4
        if approximate_input + body['max_tokens'] > 131072:
            return rejected
        return {'delta': {'content': 'Checkpoint: OLD-EVIDENCE is saved in inputs/facts.json.'}}

    replies.extend([
        {'delta': {'content': 'Historical turn complete.'}},
        tool('write_file', {'path': 'outputs/before-summary.txt', 'content': 'tail tool result'}),
        {'delta': {'content': 'Incomplete pressure checkpoint'}, 'finish': 'length'},
        rejected,
        summarize,
        tool('write_file', {'path': 'outputs/after-overflow.txt', 'content': 'continued in same session'}),
        {'delta': {'content': 'Recovered.'}},
    ])
    assert run(tmp_path, endpoint, prompt=old, exact_preflight=False)[0] == 0
    rc, payload = run(tmp_path, endpoint, turn=2, prompt=recent, exact_preflight=False)
    assert rc == 0, payload
    summary = requests[4]
    assert summary['max_tokens'] == 14336 and summary['tool_choice'] == 'none'
    assert summary['thinking_token_budget'] == 4096
    assert summary['chat_template_kwargs']['reasoning_effort'] == 'low'
    assert old in json.dumps(summary['messages'])
    assert recent not in json.dumps(summary['messages'])
    resumed = requests[5]['messages']
    assert recent in json.dumps(resumed)
    assert old not in json.dumps(resumed)
    assert 'Checkpoint: OLD-EVIDENCE' in json.dumps(resumed)
    calls = [call['id'] for message in resumed for call in message.get('tool_calls', [])]
    results = [message['tool_call_id'] for message in resumed if message['role'] == 'tool']
    assert calls == results and calls
    assert (tmp_path / 'workspace/outputs/after-overflow.txt').read_text() == 'continued in same session'
    assert not replies


def test_caller_cancellation_is_not_reported_as_a_deadline(tmp_path, model_server):
    endpoint, requests, replies = model_server
    cancelled = threading.Event()
    def accepted_request(body):
        cancelled.set()
        return {'delay': 3, 'delta': {'content': 'too late'}}
    replies.append(accepted_request)
    rc, payload = run(tmp_path, endpoint, cancel_event=cancelled, timeout_seconds=None)
    assert len(requests) == 1
    assert rc == 1 and payload['terminal_reason'] == 'cancelled', payload
    assert not adapter._CHILDREN
    saved = json.loads((tmp_path / 'result-1.json').read_text())
    assert saved['terminal_reason'] == 'cancelled'


@pytest.mark.parametrize('cancel_requested', [True, False])
def test_closed_harness_after_tool_execution_preserves_cancellation_cause(tmp_path, model_server, monkeypatch, cancel_requested):
    endpoint, requests, replies = model_server
    replies.append(tool('bash', {'command': 'printf completed > outputs/completed.txt'}))
    cancelled = threading.Event()
    execute = adapter.execute_workspace_tool
    def execute_then_cancel(*args, **kwargs):
        result = execute(*args, **kwargs)
        # Campaign cancellation can close the native runtime before Python
        # delivers the result of the tool it was executing.
        if cancel_requested:
            cancelled.set()
        adapter.close_harness_children()
        return result
    monkeypatch.setattr(adapter, 'execute_workspace_tool', execute_then_cancel)
    rc, payload = run(tmp_path, endpoint, cancel_event=cancelled, timeout_seconds=None)
    assert (tmp_path/'workspace/outputs/completed.txt').read_text() == 'completed'
    assert len(requests) == 1
    assert rc == 1, payload
    assert payload['terminal_reason'] == ('cancelled' if cancel_requested else 'adapter_error'), payload
    assert not adapter._CHILDREN


def test_provider_deadline_cancels_owned_runtime(tmp_path, model_server, monkeypatch):
    endpoint, _, replies = model_server
    replies.append({'delay': 3, 'delta': {'content': 'too late'}})
    before = time.monotonic()
    rc, payload = run(tmp_path, endpoint, request_timeout_seconds=.5)
    assert rc == 1
    assert time.monotonic() - before < 15
    assert payload['terminal_reason'] == 'timeout', payload
    assert payload['api_calls'][-1]['status'] == 'timeout'
    assert not adapter._CHILDREN


def test_timed_out_turn_can_resume_without_resetting_history(tmp_path, model_server, monkeypatch):
    endpoint, requests, replies = model_server
    replies.append({'delay': 3, 'delta': {'content': 'too late'}})
    rc, payload = run(tmp_path, endpoint, prompt='retain-before-timeout-marker', request_timeout_seconds=.5)
    assert rc == 1 and payload['terminal_reason'] == 'timeout', payload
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


def test_native_pressure_prunes_tool_text_and_preserves_durable_original(tmp_path, model_server):
    endpoint, requests, replies = model_server
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    original = 'HEAD-KEEP\n' + 'middle-evidence-line\n' * 1600 + 'TAIL-KEEP\n'
    (workspace / 'evidence.txt').write_text(original)
    replies.extend([
        {**tool('read_file', {'path': 'evidence.txt'}), 'prompt_tokens': 112000},
        {'delta': {'content': 'Checkpoint or final response.'}},
        {'delta': {'content': 'Finished.'}},
    ])
    rc, payload = run(tmp_path, endpoint, prompt='Read evidence.txt and report.')
    assert rc == 0, payload
    wire = json.dumps(requests[1:])
    assert '[... tool result middle pruned ...]' in wire
    assert 'HEAD-KEEP' in wire and 'TAIL-KEEP' in wire
    assert all(original not in message.get('content', '')
               for request in requests[1:] for message in request['messages']
               if isinstance(message.get('content'), str))
    events = (tmp_path / 'result-1.events.jsonl').read_text()
    assert 'compaction/prune' in events
    sessions = list((tmp_path / 'history/harness/sessions').rglob('session.v3.jsonl'))
    assert len(sessions) == 1
    durable = [json.loads(line) for line in sessions[0].read_text().splitlines()]
    # The pruning projection must not destroy the original tool evidence.
    assert any('middle-evidence-line' in str(event) and
               str(event).count('middle-evidence-line') == 1600 for event in durable)
    assert (workspace / 'evidence.txt').read_text() == original


def test_progressive_pressure_keeps_middle_evidence_available_to_summary(tmp_path, model_server):
    endpoint, requests, replies = model_server
    workspace = tmp_path/'workspace'; workspace.mkdir()
    original = 'header\n' + 'evidence-line\n'*800 + 'CRITICAL-MIDDLE-ERROR\n' + 'evidence-line\n'*800 + 'tail\n'
    (workspace/'evidence.txt').write_text(original)
    summaries = []
    def summarize(body):
        assert body.get('tool_choice') == 'none'
        assert 'CRITICAL-MIDDLE-ERROR' in json.dumps(body['messages'])
        summaries.append(body)
        return {'delta': {'content': 'Critical evidence: CRITICAL-MIDDLE-ERROR.'}}
    replies.extend([{**tool('read_file', {'path': 'evidence.txt'}), 'prompt_tokens': 45000},
                    {'delta': {'content': 'Previous stage finished.'}, 'prompt_tokens': 60000},
                    summarize, {'delta': {'content': 'Finished.'}}])
    env = {'HARNESS_MODEL_POLICY': json.dumps({'delivery_mode': 'progressive'})}
    rc, payload = run(tmp_path, endpoint, prompt='Read evidence.txt. '+'old context '*15000,
                      extra_environment=env)
    assert rc == 0, payload
    current = 'CURRENT_STAGE_UNIQUE: report truthfully. '+'new incoming evidence '*16000
    rc, payload = run(tmp_path, endpoint, turn=2, prompt=current, extra_environment=env)
    assert rc == 0, payload
    assert len(summaries) == 1
    wire = json.dumps(requests)
    assert '[... tool result middle pruned ...]' not in wire
    final_wire = json.dumps(requests[-1]['messages'])
    assert 'CRITICAL-MIDDLE-ERROR' in final_wire
    assert final_wire.count('CURRENT_STAGE_UNIQUE:') == 1
    events = (tmp_path/'result-2.events.jsonl').read_text()
    assert 'compaction/prune' not in events
    assert payload['runtime_policy']['tool_result_pruning'] is False


def test_native_compaction_preserves_recent_turn_and_logs_summary(tmp_path, model_server):
    endpoint, requests, replies = model_server
    def summarize(body):
        # Model a summary needing its previous full text capacity after thinking.
        # Reusing the research budget without increasing total capacity truncates.
        thinking = body.get('thinking_token_budget', 0) if body['chat_template_kwargs']['enable_thinking'] else 0
        if body['max_tokens'] - thinking < 10240:
            return {'delta': {'reasoning_content': 'Long research thought', 'content': 'Incomplete checkpoint'}, 'finish': 'length'}
        checkpoint = 'Checkpoint: keep private marker HISTORY-KEEP-123.'
        if body.get('tool_choice') != 'none':
            # Reproduce a real summary that continued into research/tool output.
            response = tool('write_file', {'path': 'outputs/unwanted-summary-tool.txt', 'content': 'must not run'})
            response['delta']['content'] = checkpoint
            return response
        return {'delta': {'reasoning_content': 'SUMMARY-PRIVATE-REASONING: reconcile versions.',
                          'content': checkpoint}, 'reasoning_tokens': 100}
    replies.extend([
        {'delta': {'content': 'First turn noted.'}, 'prompt_tokens': 45000},
        {**tool('glob_files', {'pattern': '*.txt'}), 'prompt_tokens': 112000},
        summarize,
        tool('write_file', {'path': 'outputs/after-summary.txt', 'content': 'agent tools still work'}),
        {'delta': {'content': 'After compaction.'}},
    ])
    rc, payload = run(tmp_path, endpoint, prompt='HISTORY-KEEP-123 ' + 'old context ' * 15000,
                      extra_environment={'DSH_QWEN_THINKING_BUDGET': '8192'})
    assert rc == 0, payload
    rc, payload = run(tmp_path, endpoint, turn=2, prompt='RECENT-KEEP-456 ' + 'new context ' * 16000,
                      extra_environment={'DSH_QWEN_THINKING_BUDGET': '8192'})
    assert rc == 0, payload
    assert any(call['purpose'] == 'compaction' for call in payload['api_calls']), payload
    # The real provider must distinguish research from the native summary call.
    # Explicit summary settings must not leak into ordinary research requests.
    summary_request = requests[2]
    assert summary_request['max_tokens'] == 14336
    assert summary_request['chat_template_kwargs']['enable_thinking'] is True
    assert summary_request['chat_template_kwargs']['reasoning_effort'] == 'low'
    assert summary_request['thinking_token_budget'] == 4096
    assert summary_request.get('tool_choice') == 'none'
    instruction = summary_request['messages'][-1]['content']
    assert 'Reasoning and checkpoint together must finish within 14336 output tokens' in instruction
    assert 'do not reproduce entire files' in instruction
    assert 'authoritative file paths' in instruction
    assert summary_request['tools'] == requests[1]['tools']
    assert all(request.get('tool_choice') != 'none' for request in requests[3:])
    assert (tmp_path / 'workspace/outputs/after-summary.txt').read_text() == 'agent tools still work'
    assert not (tmp_path / 'workspace/outputs/unwanted-summary-tool.txt').exists()
    assert requests[-1]['max_tokens'] == 20480
    assert requests[-1]['chat_template_kwargs']['enable_thinking'] is True
    assert requests[-1]['chat_template_kwargs']['reasoning_effort'] == 'medium'
    assert requests[-1]['thinking_token_budget'] == 8192
    assert 'SUMMARY-PRIVATE-REASONING' not in json.dumps(requests[-1]['messages'])
    assert 'at most 900 English words' not in json.dumps(summary_request['messages'][-1])
    assert 'Checkpoint size requirement' not in json.dumps(requests[-1]['messages'])
    assert 'Checkpoint: keep private marker HISTORY-KEEP-123.' in json.dumps(requests[-1]['messages'])
    assert 'RECENT-KEEP-456' in json.dumps(requests[-1]['messages'])
    assert 'compaction/summary' in (tmp_path / 'result-2.events.jsonl').read_text()


def test_capx_round_remaining_deadline_cancels_real_harness(tmp_path, model_server, monkeypatch):
    from types import SimpleNamespace
    from robolab.benchmark.harness_completion import query_harness_completion
    endpoint, requests, replies = model_server
    monkeypatch.setenv('CAPX_HARNESS_ROOT',str(tmp_path/'bounded'))
    monkeypatch.setenv('CAPX_QWEN_REQUEST_TIMEOUT_SECONDS','300')
    monkeypatch.setenv('CAPX_ROUND_DEADLINE_EPOCH',str(time.time()+2.5))
    replies.append({'delta':{'content':'late answer'},'delay':6})
    args=SimpleNamespace(model='qwen-test',server_url=endpoint,api_key=None,
        reasoning_effort='medium',max_tokens=20480,temperature=1.)
    start=time.monotonic()
    with pytest.raises(TimeoutError):
        query_harness_completion(args,[{'role':'system','content':'write code'}, {'role':'user','content':'test'}])
    assert time.monotonic()-start<9
    assert not adapter._CHILDREN


@pytest.mark.parametrize('slow', [False, True])
def test_admission_wait_does_not_consume_request_or_stage_budget(tmp_path, model_server, slow):
    from robolab.benchmark.harness_model_pool import ModelPools, make_server
    endpoint, requests, replies = model_server
    class QueuedPool(ModelPools):
        def acquire(self, pool, timeout=200, request_seconds=None, **kwargs):
            time.sleep(3)  # Longer than both inference and stage budgets.
            return super().acquire(pool, timeout, request_seconds, **kwargs)
    pools=QueuedPool({'test':[{'base_url':endpoint,'model':'qwen-test'}]})
    server=make_server(pools)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    workspace=tmp_path/'workspace';workspace.mkdir()
    if slow:
        replies.append({'delay':3,'delta':{'content':'Too late'}})
    else:
        replies.extend([tool('write_file',{'path':'outputs/proof.txt','content':'saved'}),
                        {'delay':.2,'delta':{'content':'Done'}}])
    try:
        rc,payload=adapter.run_deepseek_harness_agent(prompt='write proof',model='qwen-test',reasoning_effort='medium',
            workspace=workspace,role_root=tmp_path/'history',turn=1,session_id='admission-test',
            timeout_seconds=2,response_path=tmp_path/'result.json',log_path=tmp_path/'runtime.log',
            request_timeout_seconds=1.5,
            environment={'ASPIRE_DSH_BIN':os.environ['ASPIRE_DSH_BIN'],'ASPIRE_OPENAI_BASE_URL':endpoint,
                'DSH_MODEL_POOL_URL':f'http://127.0.0.1:{server.server_port}','DSH_MODEL_POOL_NAME':'test',
                'ASPIRE_REPORT_DEADLINE_EPOCH':str(time.time()+2)})
        assert bool(rc)==slow,payload
        assert len(requests)==(1 if slow else 2)
        assert payload['admission_excluded_seconds'] >= (3 if slow else 6)
        # Queueing is deliberately excluded from both budgets, so total wall
        # time cannot establish whether the admitted inference timed out.
        assert payload['terminal_reason'] == ('timeout' if slow else 'completed')
        if slow:
            assert 'Admitted model request deadline exceeded' in payload['result']
            assert 'Too late' not in payload['result']
            assert payload['admitted_requests'] == 1
        assert not pools.leases
        if not slow:assert (workspace/'outputs/proof.txt').read_text()=='saved'
    finally:
        server.shutdown();server.server_close()


def test_parallel_capx_completions_share_active_budget_without_charging_queue(tmp_path,model_server,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from types import SimpleNamespace
    from robolab.benchmark.active_budget import ActiveBudget
    from robolab.benchmark.harness_model_pool import ModelPools,make_server
    from robolab.benchmark.harness_completion import query_harness_completion
    endpoint,requests,replies=model_server
    class QueuedPool(ModelPools):
        def acquire(self,pool,timeout=200,request_seconds=None,**kwargs):
            time.sleep(3)
            return super().acquire(pool,timeout,request_seconds,**kwargs)
    pools=QueuedPool({'test':[{'base_url':endpoint,'model':'qwen-test'}]},per_backend=1)
    server=make_server(pools);threading.Thread(target=server.serve_forever,daemon=True).start()
    phase=ActiveBudget(tmp_path/'phase.json');phase.initialize(2)
    for key,value in {'CAPX_ACTIVE_BUDGET_FILE':str(phase.path),'CAPX_ROUND_DEADLINE_EPOCH':str(time.time()+2),
                      'CAPX_HARNESS_ROOT':str(tmp_path/'capx'),'CAPX_QWEN_REQUEST_TIMEOUT_SECONDS':'300',
                      'DSH_MODEL_POOL_URL':f'http://127.0.0.1:{server.server_port}','DSH_MODEL_POOL_NAME':'test'}.items():
        monkeypatch.setenv(key,value)
    replies.extend([{'delay':.2,'delta':{'content':'ok'}} for _ in range(2)])
    args=SimpleNamespace(model='qwen-test',server_url=endpoint,api_key=None,reasoning_effort='medium',max_tokens=20480,temperature=.2)
    def query(_):return query_harness_completion(args,[{'role':'system','content':'test system'},{'role':'user','content':'test'}])
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:results=list(executor.map(query,range(2)))
        assert len(results)==len(requests)==2
        state=phase.snapshot()
        assert state['started'] and state['used_seconds']<2 and not state['requests']
        assert not pools.leases
    finally:server.shutdown();server.server_close()


@pytest.mark.parametrize('effort', ['medium', 'low', 'off'])
def test_production_transmits_thinking_flags_and_usage_without_experiment(tmp_path, model_server, effort):
    endpoint, requests, replies = model_server
    replies.append({'delta': {'content': 'complete'}, 'reasoning_tokens': 7})
    rc, payload = run(tmp_path, endpoint, reasoning_effort=effort)
    assert rc == 0, payload
    (tmp_path / 'wire-request.json').write_text(json.dumps(requests[0], indent=2))
    assert requests[0]['chat_template_kwargs']['enable_thinking'] is (effort != 'off')
    assert requests[0]['chat_template_kwargs']['preserve_thinking'] is True
    if effort == 'off':
        assert 'reasoning_effort' not in requests[0]['chat_template_kwargs']
    else:
        assert requests[0]['chat_template_kwargs']['reasoning_effort'] == effort
    assert payload['api_calls'][0]['wire_usage']['completion_tokens_details']['reasoning_tokens'] == 7


def test_native_five_connection_retries_then_success(tmp_path,model_server):
    endpoint,requests,replies=model_server
    replies.extend([{'http_status':503,'error':{'message':'temporary unavailable','type':'server_error'}} for _ in range(5)])
    replies.append({'delta':{'content':'DONE'}})
    rc,payload=run(tmp_path,endpoint,timeout_seconds=None)
    assert rc==0,payload
    assert len(requests)==6 and payload['result']=='DONE'


def test_transport_usage_survives_independently_of_harness_api_summary(tmp_path, model_server):
    endpoint, _, replies = model_server
    replies.extend([tool('read_file', {'path': 'inputs/known.txt'}), {'delta': {'content': 'done'}}])
    inputs = tmp_path/'workspace/inputs'; inputs.mkdir(parents=True)
    (inputs/'known.txt').write_text('known')
    rc, payload = run(tmp_path, endpoint)
    assert rc == 0, payload
    ledger = payload['model_requests']
    assert len(ledger) == 2
    assert len({r['request_id'] for r in ledger}) == 2
    assert all(r['model_admitted_at'] and r['wire_usage']['completion_tokens'] == 20 for r in ledger)
    assert all(r['usage_status'] == 'reported' for r in ledger)
    from robolab.benchmark.aspire_reports import _usage_totals
    payload['api_calls'] = []  # consumer interruption must not discard received transport usage
    response = tmp_path/'transport-only.json'; response.write_text(json.dumps(payload))
    result = _usage_totals({'responses': {response}, 'prompts': set(), 'executions': set()})
    assert result['input_tokens'] == {'known_sum': 200, 'missing_measurements': 0}
    assert result['output_tokens_including_thinking'] == {'known_sum': 40, 'missing_measurements': 0}


def timed_run(tmp_path, endpoint, replies, *, analysis=10, closeout=20, required=None, cancel_event=None, closeout_thinking=None):
    from robolab.benchmark.agent_session import AgentSession
    ws = tmp_path/'workspace'; (ws/'inputs').mkdir(parents=True, exist_ok=True)
    (ws/'outputs').mkdir(exist_ok=True)
    (ws/'inputs/guide.md').write_text('Deliver the declared files.')
    model={'name':'qwen-test','reasoning_effort':'medium',
           'time_budget':{'analysis_seconds':analysis,'closeout_seconds':closeout}}
    if closeout_thinking is not None:model['closeout_thinking_token_budget']=closeout_thinking
    policy = AgentSession(model, tmp_path/'session', ws).request_policy(
        {'read_paths': ['inputs/guide.md'], 'read_trees': [], 'write_paths': [],
         'write_trees': ['outputs'], 'required_files': required or ['outputs/code.py']})
    return adapter.run_deepseek_harness_agent(prompt='Write required files, then report.', model='qwen-test',
        reasoning_effort='medium', workspace=ws, role_root=tmp_path/'role', turn=1,
        session_id='time-only', timeout_seconds=None, response_path=tmp_path/'response.json',
        log_path=tmp_path/'runtime.log', cancel_event=cancel_event,
        environment={'ASPIRE_DSH_BIN': os.environ['ASPIRE_DSH_BIN'], 'ASPIRE_OPENAI_BASE_URL': endpoint},
        request_policy=policy)


def test_time_budget_allows_more_than_forty_requests(tmp_path, model_server):
    endpoint, requests, replies = model_server
    replies.extend(tool('read_file', {'path': 'inputs/guide.md'}) for _ in range(41))
    replies.extend([tool('write_file', {'path': 'outputs/code.py', 'content': 'RESULT = False\n'}),
                    {'delta': {'content': 'done'}}])
    rc, result = timed_run(tmp_path, endpoint, replies, analysis=30, closeout=15)
    assert rc == 0, result
    assert result['request_usage']['used'] == 43
    assert 'limit' not in result['request_policy']
    assert result['delivery']['complete']
    assert not result['time_budget']['expired']


@pytest.mark.parametrize('budget',[2048,4096])
def test_time_closeout_thinking_reaches_wire_and_next_stage_resets(tmp_path,model_server,budget):
    endpoint,requests,replies=model_server
    first=tool('read_file',{'path':'inputs/guide.md'});first['stream_delay']=3
    replies.extend([first,tool('write_file',{'path':'outputs/code.py','content':'RESULT=False\n'}),
                    {'delta':{'content':'saved'}}])
    rc,result=timed_run(tmp_path,endpoint,replies,analysis=2,closeout=20,closeout_thinking=budget)
    assert rc==0,result
    assert [b['thinking_token_budget'] for b in requests]==[8192,budget,budget]
    assert 'scratch access will be disabled' in json.dumps(requests[0]['messages'])
    assert all(b['max_tokens']==20480 for b in requests)
    assert all(b['chat_template_kwargs']['reasoning_effort']=='medium' for b in requests)
    assert 'limit' not in result['request_policy']
    next_policy=dict(result['request_policy'])
    next_policy['deadline_at']=time.time()+60
    replies.append({'delta':{'content':'next stage'}})
    rc,next_result=adapter.run_deepseek_harness_agent(prompt='Continue next stage.',model='qwen-test',
        reasoning_effort='medium',workspace=tmp_path/'workspace',role_root=tmp_path/'role',turn=2,
        session_id='time-only',timeout_seconds=None,response_path=tmp_path/'next.json',log_path=tmp_path/'next.log',
        environment={'ASPIRE_DSH_BIN':os.environ['ASPIRE_DSH_BIN'],'ASPIRE_OPENAI_BASE_URL':endpoint},
        request_policy=next_policy)
    assert rc==0,next_result
    assert requests[-1]['thinking_token_budget']==8192


def test_time_closeout_rejects_late_exploration_and_repairs_missing_delivery(tmp_path, model_server):
    endpoint, requests, replies = model_server
    first = tool('bash', {'command': 'echo should-not-run'})
    first['stream_delay'] = 3
    replies.extend([first, {'delta': {'content': 'done'}}])
    def repair(body):
        assert {t['function']['name'] for t in body['tools']} == {'read_file','write_file','edit_file','move_file','copy_file'}
        messages = json.dumps(body['messages'])
        assert 'has not delivered' in messages
        assert 'Current unresolved required-file checks' in messages
        assert 'outputs/code.py' in messages
        return tool('write_file', {'path': 'outputs/code.py', 'content': 'RESULT = False\n'})
    def finish(body):
        assert 'Current mechanical file checks pass' in json.dumps(body['messages'])
        return {'delta': {'content': 'saved'}}
    replies.extend([repair, finish])
    rc, result = timed_run(tmp_path, endpoint, replies, analysis=2, closeout=15)
    assert rc == 0, result
    assert result['request_usage']['closeout_active']
    assert result['tool_calls'][0]['is_error']
    assert result['delivery']['complete']
    assert len(requests) == 4


def test_time_closeout_reports_reused_required_file_until_current_stage_updates_it(
        tmp_path, model_server, monkeypatch):
    from robolab.benchmark.agent_session import AgentSession
    endpoint, requests, replies = model_server
    for key in ('DSH_MODEL_POOL_NAME', 'DSH_MODEL_POOL_URL', 'DSH_POOL_AFFINITY'):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv('HARNESS_BASE_URL', endpoint)
    ws = tmp_path/'workspace'; (ws/'outputs').mkdir(parents=True)
    target = ws/'outputs/task_analysis.md'; target.write_text('previous stage\n')
    first = tool('read_file', {'path': 'outputs/task_analysis.md'}); first['stream_delay'] = 2
    replies.append(first)
    def update(body):
        messages = json.dumps(body['messages'])
        assert 'file is unchanged since this stage began' in messages
        return tool('edit_file', {'path': 'outputs/task_analysis.md',
            'old_text': 'previous stage\n', 'new_text': 'previous stage\ncurrent stage\n'})
    replies.extend([update, {'delta': {'content': 'saved'}}])
    session = AgentSession({'name': 'qwen-test', 'reasoning_effort': 'medium',
        'time_budget': {'analysis_seconds': 1, 'closeout_seconds': 15}}, tmp_path/'actor', ws)
    policy = session.request_policy({'read_paths': ['outputs/task_analysis.md'], 'read_trees': [],
        'write_paths': ['outputs/task_analysis.md'], 'write_trees': [],
        'required_files': ['outputs/task_analysis.md'],
        'required_updates': ['outputs/task_analysis.md']})
    result = session.run('update_analysis', 'Update the existing analysis for this stage.', request_policy=policy)
    assert result['delivery']['complete'] and not result['is_error']
    baseline = session.state['stages']['update_analysis']['required_file_baselines']
    assert baseline['outputs/task_analysis.md']
    assert result['request_policy']['required_file_baselines'] == baseline
    assert target.read_text() == 'previous stage\ncurrent stage\n'


def test_time_deadline_interrupts_stream_without_partial_file_write(tmp_path, model_server):
    endpoint, _, replies = model_server
    ws = tmp_path/'workspace'; (ws/'outputs').mkdir(parents=True)
    (ws/'outputs/code.py').write_text('RESULT = False\n')
    reply = tool('write_file', {'path': 'outputs/code.py', 'content': 'RESULT = True\n'})
    reply['stream_delay'] = 8
    replies.append(reply)
    began = time.monotonic()
    rc, result = timed_run(tmp_path, endpoint, replies, analysis=2, closeout=2)
    assert rc == 1 and result['terminal_reason'] == 'stage_time_exhausted', result
    assert time.monotonic() - began < 8
    assert (ws/'outputs/code.py').read_text() == 'RESULT = False\n'
    assert not result['tool_calls']


def test_time_deadline_accepts_required_files_written_before_final_reply(tmp_path, model_server):
    endpoint, _, replies = model_server
    replies.append(tool('write_file', {'path': 'outputs/code.py', 'content': 'RESULT = True\n'}))
    replies.append({'delta': {'content': 'final reply arrives too late'}, 'stream_delay': 8})
    rc, result = timed_run(tmp_path, endpoint, replies, analysis=2, closeout=2)
    assert rc == 0, result
    assert result['terminal_reason'] == 'completed'
    assert result['completion_basis'] == 'required_files_at_deadline'
    assert result['time_budget']['expired']
    assert result['delivery'] == {'complete': True, 'problems': []}
    assert (tmp_path/'workspace/outputs/code.py').read_text() == 'RESULT = True\n'


def test_time_deadline_completed_delivery_advances_agent_session(tmp_path, model_server, monkeypatch):
    from robolab.benchmark.agent_session import AgentSession
    endpoint, _, replies = model_server
    for key in ('DSH_MODEL_POOL_NAME', 'DSH_MODEL_POOL_URL', 'DSH_POOL_AFFINITY'):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv('HARNESS_BASE_URL', endpoint)
    ws = tmp_path/'workspace'; (ws/'outputs').mkdir(parents=True)
    session = AgentSession({'name': 'qwen-test', 'reasoning_effort': 'medium',
        'time_budget': {'analysis_seconds': 2, 'closeout_seconds': 2}}, tmp_path/'actor', ws)
    policy = session.request_policy({'read_paths': [], 'read_trees': [],
        'write_paths': ['outputs/code.py'], 'write_trees': [],
        'required_files': ['outputs/code.py']})
    replies.extend([tool('write_file', {'path': 'outputs/code.py', 'content': 'RESULT = True\n'}),
                    {'delta': {'content': 'late final'}, 'stream_delay': 8}])
    result = session.run('generate', 'Write the code.', request_policy=policy)
    assert result['completion_basis'] == 'required_files_at_deadline'
    assert session.state['stages']['generate']['status'] == 'complete'
    assert session.run('generate', 'Write the code.', request_policy=policy) == result


def test_timed_out_candidate_stage_closes_without_delivery_retry(tmp_path, model_server, monkeypatch):
    from robolab.benchmark.agent_session import AgentSession
    endpoint, requests, replies = model_server
    for key in ('DSH_MODEL_POOL_NAME', 'DSH_MODEL_POOL_URL', 'DSH_POOL_AFFINITY'):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv('HARNESS_BASE_URL', endpoint)
    ws = tmp_path/'workspace'
    a = ws/'outputs/iter_00/candidate_A/code.py'
    b = ws/'outputs/iter_00/candidate_B/code.py'
    analysis = ws/'outputs/task_analysis.md'
    a.parent.mkdir(parents=True); b.parent.mkdir(parents=True)
    a.write_text('RESULT = 1\n'); b.write_text('RESULT=1  # duplicate\n')
    analysis.write_text('old analysis\n')
    session = AgentSession({'name': 'qwen-test', 'reasoning_effort': 'medium',
        'time_budget': {'analysis_seconds': 1, 'closeout_seconds': 1}}, tmp_path/'actor', ws)
    candidate_names = [str(path.relative_to(ws)) for path in (a,b)]
    policy = session.request_policy({'read_paths': [str(analysis.relative_to(ws)), *candidate_names],
        'read_trees': [], 'write_paths': [str(analysis.relative_to(ws)), *candidate_names],
        'write_trees': [], 'required_files': [str(analysis.relative_to(ws)), *candidate_names],
        'required_updates': [str(analysis.relative_to(ws))], 'distinct_files': candidate_names,
        'delivery_extension_seconds': 30, 'max_delivery_extensions': 1})
    replies.extend([
        {'delta': {'content': 'original deadline expires before this answer'}, 'stream_delay': 6},
        tool('edit_file', {'path': candidate_names[1], 'old_text': 'RESULT=1  # duplicate\n',
                           'new_text': 'RESULT = 2\n'}),
        tool('write_file', {'path': str(analysis.relative_to(ws)), 'content': 'updated analysis\n'}),
        {'delta': {'content': 'All required files were saved.'}},
    ])
    result = session.run('iter_00', 'Deliver distinct candidate code and updated analysis.', request_policy=policy)
    assert result['terminal_reason'] == 'stage_time_exhausted', result
    assert not result['delivery']['complete']
    assert session.state['stages']['iter_00']['status'] == 'timeout'
    assert session.state['stages']['iter_00'].get('extensions_used', 0) == 0
    responses = session.state['stages']['iter_00']['responses']
    assert len(responses) == 1
    first = json.loads(Path(responses[0]).read_text())
    assert first['terminal_reason'] == 'stage_time_exhausted'
    assert first['delivery']['complete'] is False
    assert first['session_id'] == result['session_id']
    assert b.read_text() == 'RESULT=1  # duplicate\n'
    assert analysis.read_text() == 'old analysis\n'
    assert len(requests) == 1


def test_previous_process_timeout_is_not_replayed_on_resume(tmp_path, model_server, monkeypatch):
    from robolab.benchmark.agent_session import AgentSession
    endpoint, requests, replies = model_server
    for key in ('DSH_MODEL_POOL_NAME', 'DSH_MODEL_POOL_URL', 'DSH_POOL_AFFINITY'):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv('HARNESS_BASE_URL', endpoint)
    ws = tmp_path/'workspace'
    a = ws/'outputs/iter_01/candidate_A/code.py'
    b = ws/'outputs/iter_01/candidate_B/code.py'
    a.parent.mkdir(parents=True); b.parent.mkdir(parents=True)
    a.write_text('RESULT = 1\n'); b.write_text('RESULT=1\n')
    model = {'name': 'qwen-test', 'reasoning_effort': 'medium',
             'time_budget': {'analysis_seconds': 1, 'closeout_seconds': 1}}
    root = tmp_path/'actor'
    first_session = AgentSession(model, root, ws)
    names = [str(path.relative_to(ws)) for path in (a,b)]
    scope = {'read_paths': names, 'read_trees': [], 'write_paths': names, 'write_trees': [],
             'required_files': names, 'distinct_files': names}
    replies.append({'delta': {'content': 'original turn misses deadline'}, 'stream_delay': 6})
    first_result = first_session.run('iter_01', 'Deliver two different code files.',
        request_policy=first_session.request_policy(scope))
    assert first_result['terminal_reason'] == 'stage_time_exhausted'
    first_path = first_session.state['stages']['iter_01']['response']
    first_payload = json.loads(Path(first_path).read_text())
    assert first_payload['delivery']['complete'] is False

    # This new Python object represents a fresh campaign invocation with the
    # same on-disk Harness session and stage output directory.
    resumed = AgentSession(model, root, ws)
    replies.extend([tool('edit_file', {'path': names[1], 'old_text': 'RESULT=1\n',
                                       'new_text': 'RESULT = 2\n'}),
                    {'delta': {'content': 'The saved candidates are distinct.'}}])
    policy = resumed.request_policy({**scope, 'delivery_extension_seconds': 30,
                                     'max_delivery_extensions': 1})
    result = resumed.run('iter_01', 'Deliver two different code files.', request_policy=policy)
    assert result['terminal_reason'] == 'stage_time_exhausted'
    assert not result['delivery']['complete']
    assert resumed.state['stages']['iter_01']['responses'][0] == first_path
    assert resumed.state['stages']['iter_01']['status'] == 'timeout'
    assert json.loads(Path(first_path).read_text()) == first_payload
    assert len(requests) == 1


def test_time_budget_resume_keeps_deadline_and_next_stage_gets_its_own(tmp_path, model_server, monkeypatch):
    from robolab.benchmark.agent_session import AgentSession
    endpoint, requests, replies = model_server
    for key in ('DSH_MODEL_POOL_NAME','DSH_MODEL_POOL_URL','DSH_POOL_AFFINITY'): monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv('HARNESS_BASE_URL', endpoint)
    ws = tmp_path/'workspace'; (ws/'outputs').mkdir(parents=True)
    session = AgentSession({'name':'qwen-test','reasoning_effort':'medium',
                            'time_budget':{'analysis_seconds':15,'closeout_seconds':15}},tmp_path/'actor',ws)
    policy = session.request_policy({'read_paths':[], 'read_trees':[], 'write_paths':['outputs/code.py'],
        'write_trees':[], 'required_files':['outputs/code.py']})
    cancel = threading.Event()
    def interrupted(body):
        threading.Timer(.1,cancel.set).start()
        return {'delta':{'content':'not delivered'},'stream_delay':1}
    replies.append(interrupted)
    with pytest.raises(RuntimeError, match='cancelled'):
        session.run('one','write code',request_policy=policy,cancel_event=cancel)
    deadline = session.state['stages']['one']['deadline_at']
    replies.extend([tool('write_file',{'path':'outputs/code.py','content':'RESULT=False\n'}),{'delta':{'content':'done'}}])
    result = session.run('one','write code',request_policy=policy)
    assert result['delivery']['complete']
    assert session.state['stages']['one']['deadline_at'] == deadline
    replies.append({'delta':{'content':'already exists'}})
    session.run('two','report existing file',request_policy=policy)
    assert session.state['stages']['two']['deadline_at'] > deadline
    before = len(requests)
    # An interrupted stage cannot reset its deadline on automatic resume.
    session.state['stages']['expired'] = {'deadline_at':time.time()-1,'response':str(tmp_path/'absent.json')}
    with pytest.raises(RuntimeError, match='stage_time_exhausted'):
        session.run('expired','do not send',request_policy=policy)
    assert len(requests) == before


@pytest.mark.parametrize('overwrite', [False, True])
def test_time_closeout_can_copy_allowed_source_and_edit_without_rewriting(tmp_path, model_server, overwrite):
    endpoint, requests, replies = model_server
    if overwrite:
        outputs = tmp_path/'workspace/outputs'
        outputs.mkdir(parents=True)
        (outputs/'code.py').write_text('previous scaffold')
    first = tool('read_file', {'path': 'inputs/guide.md'}); first['stream_delay'] = 2
    replies.extend([first, tool('copy_file', {'source':'inputs/guide.md','destination':'outputs/code.py',
                                           **({'overwrite': True} if overwrite else {})}),
        tool('edit_file', {'path':'outputs/code.py','old_text':'Deliver the declared files.','new_text':'RESULT = False\n'}),
        {'delta': {'content':'done'}}])
    rc, result = timed_run(tmp_path, endpoint, replies, analysis=1, closeout=20)
    assert rc == 0, result
    assert result['delivery']['complete'] and result['request_usage']['closeout_active']
    assert not any(c['is_error'] for c in result['tool_calls'])
    assert (tmp_path/'workspace/inputs/guide.md').read_text() == 'Deliver the declared files.'
    assert 'copy_file' in {t['function']['name'] for t in requests[1]['tools']}
    schema = next(t['function'] for t in requests[1]['tools'] if t['function']['name'] == 'copy_file')
    assert schema['parameters']['properties']['overwrite']['type'] == 'boolean'


def test_time_closeout_copy_edits_failure_then_same_session_correction(tmp_path, model_server):
    endpoint, requests, replies = model_server
    first = tool('read_file', {'path':'inputs/guide.md'}); first['stream_delay'] = 2
    bad = {'source':'inputs/guide.md', 'destination':'outputs/code.py', 'edits':[
        {'old_text':'Deliver the declared files.', 'new_text':'RESULT = False\n'},
        {'old_text':'RESULT = True', 'new_text':'RESULT = None'}]}
    replies.extend([first, tool('copy_file',bad)])
    def correct(body):
        assert not (tmp_path/'workspace/outputs/code.py').exists()
        messages=json.dumps(body['messages'])
        assert 'failed_edit_index' in messages and 'No edits were saved' in messages
        assert 'no per-file order is imposed' in messages
        schema=next(t['function'] for t in body['tools'] if t['function']['name']=='copy_file')
        assert 'edits' in schema['parameters']['properties']
        return tool('copy_file', {**bad,'edits':bad['edits'][:1]})
    replies.extend([correct, {'delta':{'content':'saved requested change'}}])
    rc,result=timed_run(tmp_path,endpoint,replies,analysis=1,closeout=25)
    assert rc==0,result
    assert result['request_usage']['used']==4
    assert result['delivery']['complete'] and result['request_usage']['closeout_active']
    assert (tmp_path/'workspace/outputs/code.py').read_text()=='RESULT = False\n'
    assert (tmp_path/'workspace/inputs/guide.md').read_text()=='Deliver the declared files.'


def test_time_deadline_does_not_commit_truncated_copy_edits(tmp_path, model_server):
    endpoint, _, replies = model_server
    reply=tool('copy_file',{'source':'inputs/guide.md','destination':'outputs/code.py',
        'edits':[{'old_text':'Deliver the declared files.','new_text':'RESULT = False\n'}]})
    reply['stream_delay']=8; replies.append(reply)
    rc,result=timed_run(tmp_path,endpoint,replies,analysis=2,closeout=2)
    assert rc==1 and result['terminal_reason']=='stage_time_exhausted',result
    assert not (tmp_path/'workspace/outputs/code.py').exists()
    assert (tmp_path/'workspace/inputs/guide.md').read_text()=='Deliver the declared files.'


@pytest.mark.skipif(not os.environ.get('QWEN_TEST_ENDPOINT'), reason='explicit deployed-model validation opt-in')
@pytest.mark.parametrize('failure', ['edit', 'truncation', 'syntax', 'schema'])
def test_deployed_qwen_copy_edits_recovers_without_partial_destination(tmp_path, model_server, failure):
    """Common file-tool recovery, independent of ASPIRE candidate selection."""
    from robolab.benchmark.agent_session import AgentSession
    endpoint, requests, replies=model_server
    ws=tmp_path/'workspace'; (ws/'inputs').mkdir(parents=True); (ws/'outputs').mkdir()
    original='RETRIES = 2\nTIMEOUT = 5\nLABEL = "杯子"\n'
    (ws/'inputs/settings.py').write_text(original)
    policy=AgentSession({'name':'Qwen3.8-27B-FP8'},tmp_path/'session',ws).request_policy({
        'read_paths':['inputs/settings.py'],'read_trees':[],
        'write_paths':['outputs/settings.py'],'write_trees':[],
        'required_files':['outputs/settings.py']})
    policy['deadline_at']=time.time()+300
    first=tool('copy_file',{'source':'inputs/settings.py','destination':'outputs/settings.py',
        'edits':[{'old_text':'RETRIES = 2','new_text':'RETRIES = 3'},
                 {'old_text':'TIMEOUT = 10','new_text':'TIMEOUT = 8'}]})
    if failure=='schema':
        first=tool('copy_file',{'source':'inputs/settings.py','destination':'outputs/settings.py',
            'edits':[{'unexpected-runtime-marker':{},'old_text':'RETRIES = 2','new_text':'RETRIES = 3'}]})
    if failure=='truncation': first['finish']='length'
    if failure=='syntax': first=tool('copy_file',{'source':'inputs/settings.py','destination':'outputs/settings.py',
        'edits':[{'old_text':'TIMEOUT = 5','new_text':'TIMEOUT = 8oops'}]})
    replies.append(first)
    def real_correction(body):
        assert (ws/'outputs/settings.py').exists()==(failure=='syntax')
        expected={'edit':'failed_edit_index','truncation':'Do not resend the same oversized response',
                  'syntax':'Python cannot compile it','schema':'unexpected_fields'}[failure]
        assert expected in json.dumps(body['messages'])
        return {'forward_to':os.environ['QWEN_TEST_ENDPOINT']}
    replies.extend([real_correction]+[{'forward_to':os.environ['QWEN_TEST_ENDPOINT']}]*30)
    env={**os.environ,'HARNESS_BASE_URL':endpoint}
    for key in ('DSH_MODEL_POOL_NAME','DSH_MODEL_POOL_URL','DSH_POOL_AFFINITY'):env.pop(key,None)
    rc,result=adapter.run_deepseek_harness_agent(
        prompt='Create outputs/settings.py from inputs/settings.py with RETRIES=3 and TIMEOUT=8. Preserve LABEL and the source. Use the exact source text to correct failed operations. Report saved work.',
        model='Qwen3.8-27B-FP8',reasoning_effort='medium',workspace=ws,role_root=tmp_path/'role',
        turn=1,session_id='shared-copy-edit-recovery',timeout_seconds=None,
        response_path=tmp_path/'response.json',log_path=tmp_path/'runtime.log',environment=env,
        request_policy=policy)
    assert rc==0,result
    assert (ws/'inputs/settings.py').read_text()==original
    assert (ws/'outputs/settings.py').read_text()==original.replace('RETRIES = 2','RETRIES = 3').replace('TIMEOUT = 5','TIMEOUT = 8')
    assert result['delivery']['complete'] and not result['time_budget']['expired']
    assert 'limit' not in result['request_policy']
    assert all(body['thinking_token_budget'] == 4096 for body in requests)


@pytest.mark.parametrize('slow',[False, True])
def test_common_model_deadline_covers_simple_completion_without_changing_contract(tmp_path, model_server, slow):
    endpoint,requests,replies=model_server
    ws=tmp_path/'workspace';ws.mkdir()
    replies.append({'delta':{'content':'{"answer":42}'},'stream_delay':10 if slow else 0})
    env={'ASPIRE_DSH_BIN':os.environ['ASPIRE_DSH_BIN'],'ASPIRE_OPENAI_BASE_URL':endpoint,
         'HARNESS_MODEL_POLICY':json.dumps({'time_budget':{'analysis_seconds':5,'closeout_seconds':3},
                                           'closeout_thinking_token_budget':2048})}
    rc,result=adapter.run_deepseek_harness_agent(prompt='',model='qwen-test',reasoning_effort='medium',
        workspace=ws,role_root=tmp_path/'role',turn=1,session_id='shared-completion',
        timeout_seconds=None,request_timeout_seconds=None,response_path=tmp_path/'response.json',
        log_path=tmp_path/'runtime.log',environment=env,
        completion_contract={'system_prompt':'Return JSON only.','content':[{'type':'text','text':'Compute 6*7.'}],'temperature':0})
    assert len(requests)==1
    assert 'tools' not in requests[0]
    assert requests[0].get('tool_choice') in (None,'none')
    wire=json.dumps(requests[0]['messages'])
    assert 'Compute 6*7.' in wire and 'Required files' not in wire
    assert result['request_policy']['time_budget']=={'analysis_seconds':5,'closeout_seconds':3}
    assert 'limit' not in result['request_policy']
    if slow:
        assert rc!=0 and result['terminal_reason']=='stage_time_exhausted'
    else:
        assert rc==0 and result['result']=='{"answer":42}'
        assert requests[0]['thinking_token_budget']==8192


def test_common_policy_reaches_ours_stage(tmp_path, monkeypatch):
    from policies.ours.agent import OursAgent
    from robolab.benchmark import agent_session
    captured=[]
    def fake(**kwargs):
        captured.append(kwargs)
        return 0,{'terminal_reason':'completed','result':'done'}
    monkeypatch.setattr(agent_session,'run_deepseek_harness_agent',fake)
    ws=tmp_path/'workspace';ws.mkdir()
    actor=OursAgent({'model':{'name':'qwen-test','reasoning_effort':'medium'}},tmp_path/'actor',ws,'test')
    actor.run('test','rules.md',{'output':'outputs/result','allowed_write_files':['result.json']})
    policy=captured[0]['request_policy']
    assert policy['time_budget']=={'analysis_seconds':1800,'closeout_seconds':1200}
    assert policy['closeout_thinking_token_budget']==4096 and 'limit' not in policy
    assert policy['write_paths']==['outputs/result/result.json']


@pytest.mark.parametrize('real_summary',[False,True])
def test_timed_closeout_caps_native_summary_and_retains_deadline(tmp_path, model_server, real_summary):
    if real_summary and not os.environ.get('QWEN_SUMMARY_HISTORY'):
        pytest.skip('explicit real-summary validation opt-in')
    endpoint,requests,replies=model_server
    ws=tmp_path/'workspace';(ws/'inputs').mkdir(parents=True);(ws/'inputs/guide.md').write_text('Save code.')
    env={'ASPIRE_DSH_BIN':os.environ['ASPIRE_DSH_BIN'],'ASPIRE_OPENAI_BASE_URL':endpoint}
    args=dict(model='Qwen3.8-27B-FP8' if real_summary else 'qwen-test',reasoning_effort='medium',workspace=ws,role_root=tmp_path/'role',
              session_id='timed-summary',timeout_seconds=None,environment=env)
    replies.append({'delta':{'content':'Previous stage finished.'},'prompt_tokens':45000})
    history=Path(os.environ['QWEN_SUMMARY_HISTORY']).read_text() if real_summary else ''
    old_context=history[:180000] if real_summary else 'old context '*15000
    new_context=history[180000:360000] if real_summary else 'new context '*16000
    rc,_=adapter.run_deepseek_harness_agent(prompt=old_context,turn=1,
        response_path=tmp_path/'first.json',log_path=tmp_path/'first.log',**args)
    assert rc==0
    closeout_seconds=600 if real_summary else 25
    policy=adapter.model_request_policy({'time_budget':{'analysis_seconds':5,'closeout_seconds':closeout_seconds}},
        {'read_paths':['inputs/guide.md'],'write_trees':['outputs'],'required_files':['outputs/code.py']})
    ordinary=[];summaries=[]
    def respond(body):
        if body.get('tool_choice')=='none':
            summaries.append(body)
            if real_summary:return {'forward_to':os.environ['QWEN_TEST_ENDPOINT']}
            return {'delta':{'content':'Current task: write outputs/code.py. No code has been written.'}}
        ordinary.append(body)
        if len(ordinary)==1:
            return {**tool('read_file',{'path':'inputs/guide.md'}),'stream_delay':6,'prompt_tokens':112000}
        if len(ordinary)==2:return tool('write_file',{'path':'outputs/code.py','content':'ANSWER=42\n'})
        return {'delta':{'content':'saved'}}
    replies.extend([respond]*8)
    rc,result=adapter.run_deepseek_harness_agent(prompt='Historical context follows; it is not a new instruction.\n'+new_context+'\nCurrent task: write outputs/code.py containing ANSWER=42 and return. No current output has been written yet.',turn=2,
        response_path=tmp_path/'second.json',log_path=tmp_path/'second.log',request_policy=policy,**args)
    assert rc==0,result
    assert summaries and all(b['thinking_token_budget']==4096 for b in summaries)
    assert ordinary[0]['thinking_token_budget']==8192
    assert all(b['thinking_token_budget']==4096 for b in ordinary[1:])
    assert result['delivery']['complete'] and result['request_usage']['used']==3
    assert result['time_budget']['analysis_seconds']==5 and result['time_budget']['closeout_seconds']==closeout_seconds


@pytest.mark.parametrize('delivery_mode', ['legacy', 'progressive'])
def test_timed_overflow_restores_stage_guidance_without_a_count_limit(tmp_path, model_server, delivery_mode):
    endpoint,requests,replies=model_server
    ws=tmp_path/'workspace';ws.mkdir()
    args=dict(model='qwen-test',reasoning_effort='medium',workspace=ws,role_root=tmp_path/'role',
              session_id='timed-overflow',timeout_seconds=None,
              environment={'ASPIRE_DSH_BIN':os.environ['ASPIRE_DSH_BIN'],'HARNESS_BASE_URL':endpoint})
    replies.extend([{'delta':{'content':'previous done'}},
        {'http_status':400,'error':{'message':"This model's maximum context length is 131072 tokens. Please reduce the length of the input prompt.",'type':'BadRequestError','code':400}},
        {'delta':{'content':'Summary deliberately omits the current stage instructions.'}},
        {'delta':{'content':'Unresolved work accurately reported.'}}])
    rc,_=adapter.run_deepseek_harness_agent(prompt='Previous evidence '*15000,turn=1,
        response_path=tmp_path/'first.json',log_path=tmp_path/'first.log',
        request_policy=adapter.model_request_policy(scope={'project_pending_context': False}), **args)
    assert rc==0
    # This case specifically tests recovery from a server-side rejection.
    # Default proactive preflight/compaction is covered by the exact-wire tests.
    policy=adapter.model_request_policy({'delivery_mode':delivery_mode, 'time_budget':{'analysis_seconds':0.01,'closeout_seconds':30}},
                                        {'project_pending_context': False})
    rc,result=adapter.run_deepseek_harness_agent(prompt='CURRENT_STAGE_MARKER: report truthfully. '+'Recent evidence '*18000,
        turn=2,response_path=tmp_path/'second.json',log_path=tmp_path/'second.log',request_policy=policy,**args)
    assert rc==0,result
    assert len(requests)==4
    latest=json.dumps(requests[-1]['messages'])
    assert 'CURRENT_STAGE_MARKER' in latest
    if delivery_mode == 'legacy':
        assert 'Current stage instructions, restored verbatim' in latest
        assert requests[-1]['thinking_token_budget']==4096
        assert {t['function']['name'] for t in requests[-1]['tools']}=={'read_file','write_file','edit_file','move_file','copy_file'}
    else:
        assert latest.count('CURRENT_STAGE_MARKER') == 1
        assert requests[-1]['thinking_token_budget'] == 8192
        assert len(requests[-1]['tools']) == 8


def test_capx_shared_deadline_preserves_timeout_exception_contract(tmp_path, model_server, monkeypatch):
    from types import SimpleNamespace
    from robolab.benchmark.harness_completion import query_harness_completion
    endpoint,requests,replies=model_server
    for key in ('DSH_MODEL_POOL_NAME','DSH_MODEL_POOL_URL','DSH_POOL_AFFINITY','CAPX_ACTIVE_BUDGET_FILE','CAPX_ROUND_DEADLINE_EPOCH'):
        monkeypatch.delenv(key,raising=False)
    monkeypatch.setenv('CAPX_HARNESS_ROOT',str(tmp_path/'capx'))
    monkeypatch.setenv('HARNESS_MODEL_POLICY',json.dumps({'time_budget':{'analysis_seconds':5,'closeout_seconds':3}}))
    monkeypatch.setenv('CAPX_QWEN_REQUEST_TIMEOUT_SECONDS','400')
    replies.append({'delta':{'content':'unfinished'},'stream_delay':10})
    args=SimpleNamespace(model='qwen-test',server_url=endpoint,api_key=None,reasoning_effort='medium',max_tokens=20480,temperature=0.2)
    with pytest.raises(TimeoutError,match='Harness timeout'):
        query_harness_completion(args,[{'role':'system','content':'Return code only.'},{'role':'user','content':'Print 42.'}])
    assert len(requests)==1 and 'tools' not in requests[0]
    response=json.loads(next((tmp_path/'capx').glob('*/response.json')).read_text())
    assert response['terminal_reason']=='stage_time_exhausted'


@pytest.mark.parametrize('delivery_mode', ['legacy', 'progressive'])
def test_six_timed_sessions_keep_independent_deadlines_and_deliveries(tmp_path,model_server,monkeypatch,delivery_mode):
    import re
    from concurrent.futures import ThreadPoolExecutor
    from robolab.benchmark.agent_session import AgentSession
    endpoint,requests,replies=model_server
    for key in ('DSH_MODEL_POOL_NAME','DSH_MODEL_POOL_URL','DSH_POOL_AFFINITY'):
        monkeypatch.delenv(key,raising=False)
    monkeypatch.setenv('HARNESS_BASE_URL',endpoint)
    def respond(body):
        lane=int(re.search(r'LANE_ID=(\d+)',json.dumps(body['messages'])).group(1))
        steps=sum(m['role']=='tool' for m in body['messages'])
        if steps==0:return {**tool('read_file',{'path':'inputs/guide.md'}),'stream_delay':6}
        if steps==1:return tool('write_file',{'path':'outputs/code.py','content':f'LANE={lane}\n'})
        return {'delta':{'content':f'delivered lane {lane}'}}
    replies.extend([respond]*18)
    def lane_run(lane):
        root=tmp_path/f'lane{lane}';ws=root/'workspace';(ws/'inputs').mkdir(parents=True)
        (ws/'inputs/guide.md').write_text('Deliver this lane only.')
        session=AgentSession({'name':'qwen-test','reasoning_effort':'medium','delivery_mode':delivery_mode,
            'time_budget':{'analysis_seconds':5,'closeout_seconds':30}},root/'actor',ws)
        policy=session.request_policy({'read_paths':['inputs/guide.md'],'write_paths':['outputs/code.py'],
            'required_files':['outputs/code.py']})
        result=session.run('delivery',f'LANE_ID={lane}; save outputs/code.py and return.',request_policy=policy)
        assert result['delivery']['complete']
        assert result['request_usage']['closeout_active'] == (delivery_mode == 'legacy')
        assert result['request_usage']['used']==3
        assert (ws/'outputs/code.py').read_text()==f'LANE={lane}\n'
        assert not result['time_budget']['expired']
        return result['session_id']
    with ThreadPoolExecutor(max_workers=6) as pool: ids=list(pool.map(lane_run,range(6)))
    assert len(set(ids))==6 and len(requests)==18


@pytest.mark.parametrize('enabled',[False,True])
@pytest.mark.parametrize('guidance_mode',['per_request','stage_events'])
def test_pending_stage_messages_compact_before_request(tmp_path,model_server,enabled,guidance_mode):
 endpoint,requests,replies=model_server
 replies.append({'delta':{'content':'FIRST_TURN_NOTED'},'prompt_tokens':104600})
 if enabled:replies.append({'delta':{'content':'Checkpoint: retain OLD_CONTEXT_MARKER and continue the next stage.'}})
 replies.append({'delta':{'content':'SECOND_TURN_COMPLETE'}})
 ws=tmp_path/'workspace';ws.mkdir()
 def run(turn,prompt):
  policy=adapter.model_request_policy({'time_budget':{'analysis_seconds':120,'closeout_seconds':30}})
  policy['project_pending_context']=enabled
  return adapter.run_deepseek_harness_agent(prompt=prompt,model='qwen-test',reasoning_effort='medium',workspace=ws,
   role_root=tmp_path/'history',turn=turn,session_id='pending-context-fixture',timeout_seconds=90,
   response_path=tmp_path/f'result-{turn}.json',log_path=tmp_path/'runtime.log',
   environment={'ASPIRE_DSH_BIN':os.environ['ASPIRE_DSH_BIN'],'ASPIRE_OPENAI_BASE_URL':endpoint,'ASPIRE_OPENAI_API_KEY':'local',
                'DSH_BUDGET_GUIDANCE_MODE':guidance_mode,
                'DSH_WORKSPACE_INSTRUCTION_CHANNEL':'system' if guidance_mode=='stage_events' else 'user'},request_policy=policy,workspace_instructions='Canonical Ours stage rules: current public inputs only.')
 rc,payload=run(1,'OLD_CONTEXT_MARKER '+'recorded old evidence '*1500);assert rc==0,payload
 rc,payload=run(2,'NEW_STAGE_MARKER '+'new incoming stage evidence '*1200);assert rc==0,payload
 assert payload['result']=='SECOND_TURN_COMPLETE'
 assert len(requests)==(3 if enabled else 2)
 assert requests[-1]['max_tokens']==20480
 assert 'NEW_STAGE_MARKER' in json.dumps(requests[-1]['messages'])
 assert ('pending_context_compaction' in (tmp_path/'result-2.events.jsonl').read_text())==enabled
 if enabled:
  assert payload['api_calls'][0]['purpose']=='compaction'
  assert requests[1]['max_tokens']==14336
  assert 'NEW_STAGE_MARKER' not in json.dumps(requests[1]['messages'])
  assert 'Checkpoint: retain OLD_CONTEXT_MARKER' in json.dumps(requests[-1]['messages'])
  assert all(c['status']=='completed' for c in payload['api_calls'])
  if guidance_mode=='stage_events':
   wire=json.dumps(requests[-1]['messages'])
   assert 'Current stage requirements, restored verbatim after context compaction' in wire
   assert 'Canonical Ours stage rules' in str(next(m['content']for m in requests[-1]['messages']if m['role']=='system'))
 else:assert all(c['purpose']!='compaction' for c in payload['api_calls'])

def test_pending_compaction_refreshes_phase_after_crossing_closeout(tmp_path,model_server):
 import time
 endpoint,requests,replies=model_server
 clock={}
 def summarize(body):
  clock['summary_started']=time.monotonic()
  return {'delta':{'content':'Checkpoint: OLD_CONTEXT_MARKER is retained.'},'delay':10}
 replies.extend([{'delta':{'content':'FIRST'},'prompt_tokens':104600},summarize,{'delta':{'content':'SECOND'}}])
 ws=tmp_path/'workspace';ws.mkdir()
 def invoke(turn,analysis,prompt):
  policy=adapter.model_request_policy({'time_budget':{'analysis_seconds':analysis,'closeout_seconds':30}})
  policy['project_pending_context']=True
  return adapter.run_deepseek_harness_agent(prompt=prompt,model='qwen-test',reasoning_effort='medium',workspace=ws,
   role_root=tmp_path/'history',turn=turn,session_id='pending-phase-fixture',timeout_seconds=90,
   response_path=tmp_path/f'result-{turn}.json',log_path=tmp_path/'runtime.log',
   environment={'ASPIRE_DSH_BIN':os.environ['ASPIRE_DSH_BIN'],'ASPIRE_OPENAI_BASE_URL':endpoint,'ASPIRE_OPENAI_API_KEY':'local'},request_policy=policy,workspace_instructions='Canonical Ours stage rules: current public inputs only.')
 rc,payload=invoke(1,120,'OLD_CONTEXT_MARKER '+'old context '*1500);assert rc==0,payload
 clock['stage_started']=time.monotonic()
 rc,payload=invoke(2,8,'NEW_STAGE_MARKER '+'new incoming context '*1200);assert rc==0,payload
 assert clock['summary_started']-clock['stage_started']<8
 assert len(requests)==3
 last_user=next(m['content'] for m in reversed(requests[-1]['messages']) if m['role']=='user')
 assert 'Current closeout is enforced' in last_user or 'Closeout is enforced' in last_user,last_user
 assert 'NEW_STAGE_MARKER' in json.dumps(requests[-1]['messages'])
 assert payload['request_policy']['time_budget']=={'analysis_seconds':8,'closeout_seconds':30}
 assert requests[-1]['max_tokens']==20480


@pytest.mark.parametrize('enabled,count,expected_status,chat_calls',[(False,90,200,1),(True,80,200,1),(True,81,400,0)])
def test_final_wire_context_admission(enabled,count,expected_status,chat_calls):
 import subprocess
 script="""
import {installModelPoolTransport} from TRANSPORT_MODULE;
delete process.env.DSH_MODEL_POOL_URL;delete process.env.DSH_MODEL_POOL_NAME;
const events=[],requests=[];
globalThis.fetch=async(input,init)=>{const url=String(input);requests.push({url,body:JSON.parse(init.body),headers:Object.fromEntries(new Headers(init.headers))});return new Response(JSON.stringify(url.endsWith('/tokenize')?{count:COUNT,max_model_len:100}:{ok:true}),{status:200,headers:{'content-type':'application/json'}});};
const stream=installModelPoolTransport(x=>events.push(x));let result;
async function* next(){const response=await fetch('http://local/v1/chat/completions',{method:'POST',headers:new Headers({'content-type':'application/json',authorization:'Bearer test-canary'}),body:JSON.stringify({model:'qwen-test',messages:[{role:'user',content:'dense payload'}],tools:[],max_tokens:20})});result={status:response.status,body:await response.text()};yield {type:'done'};}
for await(const _ of stream({model:'qwen-test',maxTokens:20,exactContextPreflight:ENABLED},next)){}
process.stdout.write(JSON.stringify({events,requests,result}));
""".replace('COUNT',str(count)).replace('ENABLED',str(enabled).lower()).replace('TRANSPORT_MODULE',json.dumps(str(adapter.DRIVER.with_name('harness_transport.mjs'))))
 p=subprocess.run(['node','--input-type=module','-e',script],text=True,capture_output=True,timeout=20);assert p.returncode==0,p.stderr;d=json.loads(p.stdout)
 assert d['result']['status']==expected_status
 assert sum(x['url'].endswith('/chat/completions')for x in d['requests'])==chat_calls
 assert sum(x['url'].endswith('/tokenize')for x in d['requests'])==int(enabled)
 if enabled:
  q=next(q for q in d['events']if q['type']=='exact_context_preflight');assert q['input_tokens']==count and q['max_output_tokens']==20
  assert q['within_budget']==(expected_status==200)
  assert d['requests'][0]['body']['messages']==[{'role':'user','content':'dense payload'}]
  assert d['requests'][0]['headers']['authorization']=='Bearer test-canary'
 if expected_status==400:assert 'context_preflight_overflow'in str(d['events'])

def test_exact_wire_guard_recovers_density_miss_with_native_compaction(tmp_path,model_server,monkeypatch):
 endpoint,requests,replies=model_server
 replies.extend([{'delta':{'content':'FIRST_COMPLETE'},'prompt_tokens':91000},{'delta':{'content':'Checkpoint: retain OLD_MARKER, its facts remain in immutable inputs.'}},{'delta':{'content':'SECOND_COMPLETE'}}])
 ws=tmp_path/'workspace';ws.mkdir()
 def run(turn,prompt):
  policy=adapter.model_request_policy({'time_budget':{'analysis_seconds':120,'closeout_seconds':30}});policy['project_pending_context']=True
  return adapter.run_deepseek_harness_agent(prompt=prompt,model='qwen-test',reasoning_effort='medium',workspace=ws,role_root=tmp_path/'history',turn=turn,session_id='exact-context-fixture',timeout_seconds=90,response_path=tmp_path/f'result-{turn}.json',log_path=tmp_path/'runtime.log',environment={'ASPIRE_DSH_BIN':os.environ['ASPIRE_DSH_BIN'],'ASPIRE_OPENAI_BASE_URL':endpoint,'ASPIRE_OPENAI_API_KEY':'local'},request_policy=policy,workspace_instructions='Use the current stage requirements.')
 rc,p=run(1,'OLD_MARKER '+'甲'*90000);assert rc==0,p
 rc,p=run(2,'NEW_MARKER '+'乙'*25000);assert rc==0,p
 assert p['result']=='SECOND_COMPLETE'
 assert len(requests)==3 # rejected request never reaches chat inference
 events=[json.loads(z)for z in(tmp_path/'result-2.events.jsonl').read_text().splitlines()]
 guards=[q for q in events if q.get('type')=='exact_context_preflight'];assert all(q['within_budget']for q in guards)
 assert any(q.get('type')=='pending_context_compaction'and q['pending_tokens']>25000 for q in events)
 assert any(c['purpose']=='compaction'and c['status']=='completed'for c in p['api_calls'])
 assert all(q.get('status')!='http_error'for q in events if q.get('type')=='model_request_end')
 assert requests[-1]['max_tokens']==20480
 assert 'NEW_MARKER'in json.dumps(requests[-1]['messages'])
 assert p['request_policy']['time_budget']=={'analysis_seconds':120,'closeout_seconds':30}

def test_exact_wire_guard_recovers_oversized_tool_output(tmp_path,model_server,monkeypatch):
 endpoint,requests,replies=model_server
 second=tool('read_file',{'path':'inputs/dense2.txt'});second['delta']['tool_calls'][0]['id']='call-2'
 replies.extend([tool('read_file',{'path':'inputs/dense.txt'}),second,{'delta':{'content':'Checkpoint CURRENT_STAGE_MARKER: the dense data remains in inputs/dense.txt and inputs/dense2.txt; inspect portions.'}},{'delta':{'content':'COMPLETE'}}])
 ws=tmp_path/'workspace';(ws/'inputs').mkdir(parents=True);(ws/'inputs/dense.txt').write_text('甲'*56000);(ws/'inputs/dense2.txt').write_text('乙'*56000)
 policy=adapter.model_request_policy({'time_budget':{'analysis_seconds':120,'closeout_seconds':30}});policy['project_pending_context']=True
 rc,p=adapter.run_deepseek_harness_agent(prompt='Inspect inputs/dense.txt, then finish. Keep CURRENT_STAGE_MARKER.',model='qwen-test',reasoning_effort='medium',workspace=ws,role_root=tmp_path/'history',turn=1,session_id='exact-tool-output-fixture',timeout_seconds=90,response_path=tmp_path/'result.json',log_path=tmp_path/'runtime.log',environment={'ASPIRE_DSH_BIN':os.environ['ASPIRE_DSH_BIN'],'ASPIRE_OPENAI_BASE_URL':endpoint,'ASPIRE_OPENAI_API_KEY':'local'},request_policy=policy,workspace_instructions='Use the current stage requirements.')
 assert rc==0,p
 assert p['result']=='COMPLETE'and len(requests)==4
 events=[json.loads(z)for z in(tmp_path/'result.events.jsonl').read_text().splitlines()]
 assert any(q.get('type')=='exact_context_preflight'and not q['within_budget']for q in events)
 assert any(c['purpose']=='compaction'and c['status']=='completed'for c in p['api_calls'])
 assert all(q.get('status')!='http_error'for q in events if q.get('type')=='model_request_end')
 assert all(q['max_tokens']==20480 for q in requests if q.get('tool_choice')!='none')
 assert 'CURRENT_STAGE_MARKER'in json.dumps(requests[-1]['messages'])


@pytest.mark.parametrize('defect', ['parent', 'missing_manifest'])
def test_inner_batch_error_reopens_real_harness_delivery(tmp_path, model_server, defect):
    endpoint, requests, replies = model_server
    workspace = tmp_path / 'workspace'
    root = workspace / 'outputs/batch'
    (root / 'c001/tools').mkdir(parents=True)
    (root / 'c001/tools/t001.py').write_text('def run(inputs): return inputs\n')
    batch = {'candidates': [{'slot': 1, 'parent_version': 'wrong',
             'hypothesis': 'Handle missing inputs.', 'evidence_refs': ['execution-1']}]}
    if defect == 'parent':
        (root / 'batch.json').write_text(json.dumps(batch))
    batch['candidates'][0]['parent_version'] = 'baseline'
    replies.extend([{'delta': {'content': 'DONE'}},
        tool('write_file', {'path': 'outputs/batch/batch.json', 'content': json.dumps(batch)}),
        {'delta': {'content': 'FIXED'}}])
    policy = adapter.model_request_policy(scope={'inner_batch_check': {
        'directory': 'outputs/batch', 'parents': ['baseline'], 'maximum': 5,
        'evidence_refs': ['execution-1'], 'tool_id': 't001', 'optimization': {}}})
    rc, payload = adapter.run_deepseek_harness_agent(prompt='Finish the offline batch.',
        model='qwen-test', reasoning_effort='medium', workspace=workspace,
        role_root=tmp_path / 'history', turn=1, session_id='inner-parent-feedback', timeout_seconds=40,
        request_policy=policy, response_path=tmp_path / 'response.json', log_path=tmp_path / 'runtime.log',
        environment={'ASPIRE_DSH_BIN': os.environ['ASPIRE_DSH_BIN'],
                     'ASPIRE_OPENAI_BASE_URL': endpoint, 'DSH_BUDGET_GUIDANCE_MODE': 'stage_events'})
    assert rc == 0, payload
    assert len(requests) == 3
    expected = "allowed=['baseline']" if defect == 'parent' else 'expected regular package file: batch.json'
    assert expected in json.dumps(requests[1]['messages'])
    assert payload['delivery']['complete']
    assert payload['result'] == 'FIXED'


def test_progressive_delivery_keeps_validation_tools_and_repairs_metadata(tmp_path, model_server):
    """Cross consolidation, use task scratch/Bash, and repair an early DONE."""
    endpoint, requests, replies = model_server
    ws = tmp_path/'workspace'
    (ws/'outputs').mkdir(parents=True)
    first = tool('bash', {'command': "printf 42 > /tmp/progressive_value"})
    first['stream_delay'] = 4
    def validate(body):
        names = {t['function']['name'] for t in body['tools']}
        assert {'bash', 'glob_files', 'grep_files'} <= names
        assert 'Current delivery gaps' in json.dumps(body['messages'])
        return tool('bash', {'command': "python -c \"from pathlib import Path; v=int(Path('/tmp/progressive_value').read_text()); p=Path('outputs/code.py'); p.write_text('RESULT = '+str(v)+'\\n'); compile(p.read_text(),str(p),'exec')\""})
    def repair(body):
        assert 'outputs/result.json' in json.dumps(body['messages'])
        assert 'has not delivered' in json.dumps(body['messages'])
        return tool('write_file', {'path': 'outputs/result.json', 'content': '{"saved": true}'})
    replies.extend([first, validate, {'delta': {'content': 'DONE'}}, repair,
                    {'delta': {'content': 'Saved and checked.'}}])
    policy = adapter.model_request_policy({'delivery_mode': 'progressive',
        'time_budget': {'analysis_seconds': 3, 'closeout_seconds': 30}},
        {'required_files': ['outputs/code.py', 'outputs/result.json']})
    rc, result = adapter.run_deepseek_harness_agent(prompt='Save code and result metadata, validate code.',
        model='qwen-test', reasoning_effort='medium', workspace=ws, role_root=tmp_path/'actor',
        turn=1, session_id='progressive', timeout_seconds=None, request_policy=policy,
        response_path=tmp_path/'response.json', log_path=tmp_path/'runtime.log',
        environment={'ASPIRE_DSH_BIN': os.environ['ASPIRE_DSH_BIN'], 'ASPIRE_OPENAI_BASE_URL': endpoint,
                     'DSH_QWEN_THINKING_BUDGET': '0', 'DSH_QWEN_PRESERVE_THINKING': '1',
                     'DSH_RESEARCH_TEMPERATURE': '1.0',
                     'DSH_BUDGET_GUIDANCE_MODE': 'stage_events'})
    assert rc == 0, result
    assert result['delivery']['complete'] and not result['time_budget']['expired']
    assert (ws/'outputs/code.py').read_text() == 'RESULT = 42\n'
    assert not any(t['is_error'] for t in result['tool_calls'])
    assert len(requests) == 5
    assert all('thinking_token_budget' not in r for r in requests)
    assert all(r['temperature'] == 1.0 for r in requests)
    assert all(r['chat_template_kwargs'] == {'enable_thinking': True,
        'preserve_thinking': True, 'reasoning_effort': 'medium'} for r in requests)
    events = [json.loads(l) for l in (tmp_path/'response.events.jsonl').read_text().splitlines()]
    checkpoints = [e for e in events if e.get('type') == 'delivery_checkpoint']
    assert len(checkpoints) == 1  # No analysis/closeout transition reminder.
    assert not any(e.get('type') == 'closeout_start' for e in events)
    assert result['runtime_policy']['tool_result_pruning'] is False
    assert 'outputs/code.py' in json.dumps(checkpoints[0]['problems'])


def test_progressive_only_warns_near_deadline_and_keeps_full_tools(tmp_path, model_server):
    endpoint, requests, replies = model_server
    ws = tmp_path/'workspace'; ws.mkdir()
    first = tool('write_file', {'path': 'outputs/code.py', 'content': 'ANSWER = 42\n'})
    first['stream_delay'] = 17
    replies.extend([first, {'delta': {'content': 'Saved.'}}])
    policy = adapter.model_request_policy({'delivery_mode': 'progressive',
        'time_budget': {'analysis_seconds': 1, 'closeout_seconds': 19}},
        {'required_files': ['outputs/code.py']})
    rc, result = adapter.run_deepseek_harness_agent(prompt='Save code.', model='qwen-test',
        reasoning_effort='medium', workspace=ws, role_root=tmp_path/'actor', turn=1,
        session_id='progressive-late-warning', timeout_seconds=None, request_policy=policy,
        response_path=tmp_path/'response.json', log_path=tmp_path/'runtime.log',
        environment={'ASPIRE_DSH_BIN': os.environ['ASPIRE_DSH_BIN'], 'ASPIRE_OPENAI_BASE_URL': endpoint})
    assert rc == 0, result
    events = [json.loads(l) for l in (tmp_path/'response.events.jsonl').read_text().splitlines()]
    checkpoints = [e for e in events if e.get('type') == 'delivery_checkpoint']
    assert [e['milestone'] for e in checkpoints] == [0, 1]
    assert len(requests) == 2
    assert all(len(r['tools']) == 8 for r in requests)
    assert all(r['thinking_token_budget'] == 8192 for r in requests)
    assert not any(e.get('type') == 'closeout_start' for e in events)


def test_progressive_delivery_hard_deadline_still_cancels_generation(tmp_path, model_server):
    endpoint, requests, replies = model_server
    ws = tmp_path/'workspace'; ws.mkdir()
    replies.append({'delta': {'content': 'Too late'}, 'stream_delay': 10})
    policy = adapter.model_request_policy({'delivery_mode': 'progressive',
        'time_budget': {'analysis_seconds': 1, 'closeout_seconds': 1}},
        {'required_files': ['outputs/code.py']})
    rc, result = adapter.run_deepseek_harness_agent(prompt='Save required code.', model='qwen-test',
        reasoning_effort='medium', workspace=ws, role_root=tmp_path/'actor', turn=1,
        session_id='progressive-deadline', timeout_seconds=None, request_policy=policy,
        response_path=tmp_path/'response.json', log_path=tmp_path/'runtime.log',
        environment={'ASPIRE_DSH_BIN': os.environ['ASPIRE_DSH_BIN'], 'ASPIRE_OPENAI_BASE_URL': endpoint,
                     'DSH_QWEN_THINKING_BUDGET': '0'})
    assert rc != 0 and result['terminal_reason'] == 'stage_time_exhausted', result
    assert result['time_budget']['expired'] and not result['delivery']['complete']
    assert len(requests) == 1


@pytest.mark.parametrize('publish', [True, False])
def test_progressive_deadline_accepts_only_new_valid_inner_manifest(tmp_path, model_server, publish):
    endpoint, requests, replies = model_server
    ws = tmp_path/'workspace'; root = ws/'outputs/batch'
    (root/'c001/tools').mkdir(parents=True)
    (root/'c001/tools/t001.py').write_text('def run(inputs): return inputs\n')
    (root/'c001/policy.py').write_text('def main(): pass\n')
    batch = json.dumps({'candidates': [{'slot': 1, 'parent_version': 'baseline',
        'hypothesis': 'Handle input.', 'evidence_refs': ['execution-1']}]})
    spec = {'directory': 'outputs/batch', 'parents': ['baseline'], 'maximum': 5,
        'evidence_refs': ['execution-1'], 'tool_id': 't001',
        'optimization': {'input_names': ['x'], 'output_names': ['y'], 'owned_decisions': []}}
    if publish:
        replies.append(tool('write_file', {'path': 'outputs/batch/batch.json', 'content': batch}))
    else:
        (root/'batch.json').write_text(batch)
    replies.append({'delta': {'content': 'Final prose still generating'}, 'stream_delay': 10})
    policy = adapter.model_request_policy({'delivery_mode': 'progressive',
        'time_budget': {'analysis_seconds': 2, 'closeout_seconds': 2}},
        {'required_files': [], 'inner_batch_check': spec})
    rc, result = adapter.run_deepseek_harness_agent(prompt='Submit the required tool batch.',
        model='qwen-test', reasoning_effort='medium', workspace=ws, role_root=tmp_path/'actor',
        turn=1, session_id='inner-deadline', timeout_seconds=None, request_policy=policy,
        response_path=tmp_path/'response.json', log_path=tmp_path/'runtime.log',
        environment={'ASPIRE_DSH_BIN': os.environ['ASPIRE_DSH_BIN'], 'ASPIRE_OPENAI_BASE_URL': endpoint,
                     'DSH_QWEN_THINKING_BUDGET': '0'})
    assert result['delivery']['complete']
    assert result['time_budget']['expired']
    if publish:
        assert rc == 0 and result['completion_basis'] == 'required_files_at_deadline', result
    else:
        assert rc != 0 and result['terminal_reason'] == 'stage_time_exhausted', result
