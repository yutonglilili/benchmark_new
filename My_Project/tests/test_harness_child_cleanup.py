import signal
import subprocess
from types import SimpleNamespace

import pytest

from robolab.benchmark import deepseek_harness_agent as adapter


class Child:
    pid = 99999999

    def __init__(self, waits):
        self.waits = iter(waits)
        self.returncode = None

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        value = next(self.waits)
        if value is None:
            raise subprocess.TimeoutExpired('fake-child', timeout)
        self.returncode = value
        return value


@pytest.fixture(autouse=True)
def clear_children():
    yield
    adapter._CHILDREN.clear()


@pytest.mark.parametrize('waits,signals', [([0], [signal.SIGTERM]), ([None, -9], [signal.SIGTERM, signal.SIGKILL])])
def test_reap_after_term_or_kill(monkeypatch, waits, signals):
    child = Child(waits)
    adapter._CHILDREN.add(child)
    sent = []
    monkeypatch.setattr(adapter.os, 'killpg', lambda pid, sig: sent.append(sig))
    assert adapter.stop_child(child) is None
    assert sent == signals
    assert child not in adapter._CHILDREN


def test_exit_signal_race_is_reaped(monkeypatch):
    child = Child([0])
    adapter._CHILDREN.add(child)
    def disappeared(*args):
        raise ProcessLookupError()
    monkeypatch.setattr(adapter.os, 'killpg', disappeared)
    assert adapter.stop_child(child) is None
    assert child not in adapter._CHILDREN


def test_pending_reap_preserves_timeout_and_ownership(monkeypatch):
    child = Child([None, None, -9])
    adapter._CHILDREN.add(child)
    pending = []
    monkeypatch.setattr(adapter.os, 'killpg', lambda *args: None)
    def defer(**kwargs):
        assert kwargs['daemon'] is True
        pending.append(kwargs)
        return SimpleNamespace(start=lambda: None)
    monkeypatch.setattr(adapter.threading, 'Thread', defer)
    payload = {'is_error': True, 'terminal_reason': 'timeout', 'result': 'original timeout'}
    adapter._record_child_cleanup(child, payload)
    assert payload['terminal_reason'] == 'timeout'
    assert payload['result'] == 'original timeout'
    assert payload['child_cleanup']['status'] == 'reap_pending'
    assert child in adapter._CHILDREN
    pending[0]['target'](*pending[0]['args'])
    assert child not in adapter._CHILDREN


def test_cleanup_error_is_recorded_without_masking_original(monkeypatch):
    def denied(*args):
        raise PermissionError('signal denied')
    monkeypatch.setattr(adapter.os, 'killpg', denied)
    payload = {'is_error': True, 'terminal_reason': 'timeout', 'result': 'original'}
    adapter._record_child_cleanup(Child([]), payload)
    assert payload['result'] == 'original'
    assert payload['child_cleanup']['status'] == 'cleanup_error'


def test_unresolved_cleanup_cannot_report_success(monkeypatch):
    monkeypatch.setattr(adapter, 'stop_child', lambda child: {'status': 'reap_pending', 'error': 'pending'})
    payload = {'is_error': False, 'result': 'model output'}
    adapter._record_child_cleanup(Child([]), payload)
    assert payload['is_error'] is True
    assert payload['terminal_reason'] == 'adapter_error'


def test_real_process_is_terminated_and_reaped():
    import sys
    child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], start_new_session=True)
    adapter._CHILDREN.add(child)
    try:
        assert adapter.stop_child(child) is None
        assert child.poll() is not None
        assert child not in adapter._CHILDREN
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()


@pytest.mark.parametrize("release_failed", [False, True])
def test_full_adapter_preserves_error_saves_response_and_releases_lease(tmp_path, monkeypatch, release_failed):
    import io
    import json
    from contextlib import nullcontext
    child = Child([0])
    child.stdin = io.StringIO()
    events = [
        {'type': 'model_wait_start', 'request_id': 'request-1'},
        {'type': 'pool_route', 'request_id': 'request-1', 'lease_id': 'lease-1'},
        {'type': 'model_admitted', 'request_id': 'request-1'},
        {'type': 'final', 'payload': {'is_error': True, 'terminal_reason': 'timeout', 'result': 'original timeout'}},
    ]
    if release_failed:
        events.insert(-1, {'type': 'model_request_end', 'request_id': 'request-1', 'lease_released': False})
    child.stdout = io.StringIO(''.join(json.dumps(event) + '\n' for event in events))
    monkeypatch.setattr(adapter, 'runtime_paths', lambda env: (tmp_path / 'dsh', tmp_path / 'modules'))
    monkeypatch.setattr(adapter.subprocess, 'Popen', lambda *args, **kwargs: child)
    def failed_cleanup(child):
        raise subprocess.TimeoutExpired('fake-child', 5)
    monkeypatch.setattr(adapter, 'stop_child', failed_cleanup)
    released = []
    def release(request, timeout):
        released.append(json.loads(request.data))
        return nullcontext()
    monkeypatch.setattr(adapter.urllib.request, 'build_opener', lambda *args: SimpleNamespace(open=release))
    response = tmp_path / 'response.json'
    rc, payload = adapter.run_deepseek_harness_agent(
        prompt='test', model='qwen-test', reasoning_effort='medium', workspace=tmp_path,
        role_root=tmp_path / 'history', turn=1, session_id='cleanup-test', timeout_seconds=30,
        max_output_tokens=100, response_path=response, log_path=tmp_path / 'runtime.log',
        environment={'ASPIRE_OPENAI_BASE_URL': 'http://unused/v1', 'DSH_MODEL_POOL_URL': 'http://unused-pool'})
    assert rc == 1
    assert payload['terminal_reason'] == 'timeout'
    assert payload['result'] == 'original timeout'
    assert payload['child_cleanup']['status'] == 'cleanup_error'
    assert json.loads(response.read_text()) == payload
    assert released == [{'lease_id': 'lease-1', 'status': 'parent_cleanup'}]
    from robolab.benchmark.active_budget import ActiveBudget
    assert ActiveBudget(response.with_suffix('.active-budget.json')).snapshot()['paused'] is False
