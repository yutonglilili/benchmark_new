"""Regression coverage for observed release loss and native worker stalls."""
import importlib.util
import json
from pathlib import Path
import subprocess
import threading
from types import SimpleNamespace
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def test_watchdog_records_before_kill_and_bounds_unreapable_child(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location('pilot_recovery_test', ROOT / 'scripts/run_capx_qwen_pilot_parallel.py')
    pilot = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pilot)
    class Child:
        pid = 123456789
        def wait(self, timeout=None):
            assert timeout == 5
            raise subprocess.TimeoutExpired('stalled', timeout)
    child = Child()
    pilot._ACTIVE_PROCESSES.add(child)
    def kill(pid, sig):
        assert json.loads((tmp_path / 'infrastructure-failure.json').read_text())['pid'] == pid
    monkeypatch.setattr(pilot.os, 'killpg', kill)
    deferred = []
    monkeypatch.setattr(pilot.threading, 'Thread', lambda **kw: SimpleNamespace(start=lambda: deferred.append(kw)))
    assert pilot._kill_stalled_process(child, tmp_path, {'phase': 'execution'}) == 124
    assert pilot._STOP_REQUESTED.is_set()
    assert child in pilot._ACTIVE_PROCESSES
    assert deferred[0]['daemon'] is True
    assert json.loads((tmp_path / 'infrastructure-failure.json').read_text())['cleanup'] == 'reap_pending_after_sigkill'


def test_release_ack_does_not_wait_for_event_disk(tmp_path, monkeypatch):
    from robolab.benchmark.harness_model_pool import ModelPools, make_server
    pools = ModelPools({'test': [{'base_url': 'http://unused/v1', 'model': 'test'}]}, per_backend=1)
    lease = pools.acquire('test')
    events = tmp_path / 'events.jsonl'
    original = Path.open
    entered, unblock = threading.Event(), threading.Event()
    def slow_open(path, *args, **kwargs):
        if path == events:
            entered.set()
            assert unblock.wait(5)
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'open', slow_open)
    server = make_server(pools, event_path=events)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        req = urllib.request.Request(f'http://127.0.0.1:{server.server_port}/release', data=json.dumps({'lease_id': lease['lease_id']}).encode())
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=1) as response:
            assert json.load(response)['ok']
        assert entered.wait(1)
        assert not pools.leases
        pools.release(lease['lease_id'])
        assert pools.metrics()['test']['finished']['completed'] == 1
    finally:
        unblock.set()
        server.shutdown()
        server.server_close()
        thread.join(2)


def test_transport_retries_release_and_reports_unacknowledged_lease(tmp_path):
    import shutil
    node = shutil.which('node') or '/home/lyt/.nvm/versions/node/v22.23.2/bin/node'
    transport = (ROOT / 'robolab/benchmark/harness_transport.mjs').as_uri()
    script = tmp_path / 'release.mjs'
    script.write_text('''
import assert from 'node:assert/strict';
import { installExplicitBudgetTransport } from ''' + json.dumps(transport) + ''';
process.env.DSH_MODEL_POOL_URL = 'http://pool';
process.env.DSH_MODEL_POOL_NAME = 'test';
const events = []; let calls = 0; let failAll = false;
globalThis.fetch = async (url) => {
  if (String(url).endsWith('/lease')) return Response.json({lease_id: 'lease', model: 'test', base_url: 'http://model/v1'});
  if (String(url).endsWith('/release')) {
    calls++;
    return failAll || calls === 1 ? Response.json({error:'busy'}, {status:503}) : Response.json({ok:true});
  }
  return new Response('model output');
};
const scoped = installExplicitBudgetTransport(e => events.push(e));
async function run() {
  async function* model() {
    const response = await fetch('http://model/v1/chat/completions', {body: JSON.stringify({model:'test',max_tokens:10})});
    yield await response.text();
  }
  for await (const text of scoped({model:'test',maxTokens:10}, model)) assert.equal(text, 'model output');
}
await run();
assert.equal(calls, 2);
assert.equal(events.filter(e=>e.type==='model_request_end').at(-1).lease_released, true);
failAll = true; calls = 0;
await run();
assert.equal(calls, 3);
assert.equal(events.filter(e=>e.type==='model_request_end').at(-1).lease_released, false);
''')
    subprocess.run([node, str(script)], check=True, capture_output=True, text=True, timeout=15)


def test_real_native_stall_is_killed_and_evidence_retained(tmp_path):
    import sys
    spec = importlib.util.spec_from_file_location('pilot_native_stall_test', ROOT / 'scripts/run_capx_qwen_pilot_parallel.py')
    pilot = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pilot)
    # PyDLL holds the GIL while blocked in native code; Python cannot unwind it.
    child = subprocess.Popen([sys.executable, '-c',
        "import ctypes; print('ready', flush=True); ctypes.PyDLL(None).sleep(60)"],
        stdout=subprocess.PIPE, text=True, start_new_session=True)
    try:
        assert child.stdout.readline().strip() == 'ready'
        assert pilot._kill_stalled_process(child, tmp_path, {'phase': 'execution', 'round': 6}) == -9
        assert child.poll() == -9
        assert json.loads((tmp_path / 'infrastructure-failure.json').read_text())['stage']['round'] == 6
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=5)
