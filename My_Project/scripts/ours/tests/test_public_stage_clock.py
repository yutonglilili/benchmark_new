"""Permit waits never consume shared inference/tool or local-repair balance."""
import io
import json
from pathlib import Path
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from robolab.benchmark.budget_handle import BudgetHandle
from robolab.benchmark.codex_runtime import model_lease, StageStop, run_codex_task
from robolab.benchmark.process_job import ProcessJobs
from robolab.benchmark.stage_clock import StageClock


class StageClockTests(unittest.TestCase):
    def setUp(self):
        self.root = Path('/data-training/lyt/outputs/ours_evo_core_public_job_checks')/uuid4().hex
        self.root.mkdir(parents=True)

    def admission_timeout(self, deadline):
        with patch('urllib.request.build_opener') as opener, \
             patch('robolab.benchmark.codex_runtime.run_codex_cli_agent') as native, \
             patch('robolab.benchmark.codex_runtime.finish_workspace_jobs'), \
             patch('robolab.benchmark.codex_runtime.close_codex_cli_session'):
            opener.return_value.open.side_effect = TimeoutError('timed out')
            code,payload=run_codex_task(model_config={'max_tokens':100,'executable':'unused'},
                prompt='stage',model='model',reasoning_effort='medium',workspace=self.root,
                role_root=self.root/'conversation',turn=2,session_id='known-native-thread',
                response_path=self.root/'response.json',log_path=self.root/'runtime.log',
                environment={'DSH_MODEL_POOL_URL':'http://localhost'},
                request_policy={'time_budget':{'stage_seconds':3000},'deadline_at':deadline,
                                'required_files':[]})
            native.assert_not_called()
        self.assertEqual(code,1)
        return payload

    def test_admission_socket_timeout_does_not_exhaust_a_fresh_stage(self):
        payload=self.admission_timeout(time.time()+3000)
        self.assertEqual(payload['terminal_reason'],'api_error')
        self.assertFalse(payload['time_budget']['expired'])
        self.assertGreater(payload['time_budget']['remaining_seconds'],2990)
        self.assertEqual(payload['session_id'],'known-native-thread')
        self.assertEqual(payload['native_responses'],[])
        self.assertEqual(payload['usage'],{'input_tokens':0,'output_tokens':0})

    def test_real_stage_exhaustion_is_not_relabelled_as_connection_timeout(self):
        payload=self.admission_timeout(time.time()-1)
        self.assertEqual(payload['terminal_reason'],'stage_time_exhausted')
        self.assertTrue(payload['time_budget']['expired'])

    def test_overlap_duplicate_resume_and_repair_preserve_original_limit(self):
        now = [100.]
        budget = BudgetHandle(self.root/'budget.json', budget_id='s', seconds=20, clock=lambda: now[0])
        budget.reserve('business', input_hash='h', purpose='business')
        budget.start('business')
        now[0] = 105.
        budget.admission('business', 'r1', waiting=True)
        now[0] = 500.
        budget.admission('business', 'r1', waiting=True)
        budget.admission('business', 'r2', waiting=True)
        self.assertEqual(budget.snapshot()['remaining_seconds'], 15.)
        budget.admission('business', 'r1', waiting=False)
        self.assertTrue(budget.snapshot()['admission_waiting'])
        now[0] = 600.
        budget.admission('business', 'r2', waiting=False)
        self.assertEqual(budget.request_policy('business')['deadline_at'], 615.)
        budget.admission('business', 'r1', waiting=True)  # duplicate completed request
        self.assertFalse(budget.snapshot()['admission_waiting'])
        now[0] = 610.
        budget.finish('business', stopped_at=610., process_tree_stopped=True)
        budget.reserve('repair', input_hash='repair', purpose='repair')
        self.assertEqual(budget.start('repair')['deadline_at'], 615.)
        self.assertEqual(budget.snapshot()['remaining_seconds'], 5.)

    def test_cancel_while_waiting_settles_wait_without_new_budget(self):
        now = [10.]
        budget = BudgetHandle(self.root/'budget.json', budget_id='s', seconds=20, clock=lambda: now[0])
        budget.reserve('b', input_hash='h', purpose='business')
        budget.start('b')
        now[0] = 12.
        budget.admission('b', 'r', waiting=True)
        now[0] = 1000.
        budget.finish('b', stopped_at=1000., process_tree_stopped=True)
        self.assertEqual(budget.snapshot()['remaining_seconds'], 18.)

    def test_backend_clock_without_external_handle_excludes_only_queue(self):
        now = [10.]
        clock = StageClock({'deadline_at': 30.}, clock=lambda: now[0])
        clock.admission('r', waiting=True)
        now[0] = 100.
        self.assertEqual(clock.deadline, float('inf'))
        self.assertEqual(clock.remaining(), 20.)
        clock.admission('r', waiting=False)
        self.assertEqual(clock.deadline, 120.)
        now[0] = 105.
        self.assertEqual(clock.remaining(), 15.)

    def test_queue_cannot_revive_an_already_exhausted_stage(self):
        now = [10.]
        clock = StageClock({'deadline_at': 11.}, clock=lambda: now[0])
        now[0] = 12.
        clock.admission('late', waiting=True)
        self.assertLessEqual(clock.deadline, now[0])
        budget = BudgetHandle(self.root/'budget.json', budget_id='s', seconds=1, clock=lambda: now[0])
        budget.reserve('b', input_hash='h', purpose='business'); budget.start('b')
        now[0] = 14.
        budget.admission('b', 'late', waiting=True)
        self.assertFalse(budget.snapshot()['admission_waiting'])
        self.assertEqual(budget.snapshot()['remaining_seconds'], 0.)

    def test_supervisor_uses_updated_clock_across_real_worker(self):
        path = self.root/'budget.json'
        code = ('import time\nfrom robolab.benchmark.budget_handle import BudgetHandle\n'
                f'b=BudgetHandle({str(path)!r},budget_id="s",seconds=.5)\n'
                'b.admission("business","r",waiting=True)\n'
                'time.sleep(.65)\n'
                'b.admission("business","r",waiting=False)\n'
                'time.sleep(.05)\n')
        jobs = ProcessJobs(self.root/'jobs')
        jobs.submit('business', {'argv': [sys.executable, '-B', '-c', code], 'cwd': str(Path.cwd()),
            'budget_path': str(path), 'budget_id': 's', 'seconds': .5, 'inherit_environment': False})
        result = jobs.wait('business', observe_seconds=10)
        self.assertEqual(result['state'], 'terminal', result)
        self.assertEqual(result['result']['process_stop_cause'], 'returned')
        self.assertGreater(result['result']['remaining_seconds'], .1)
        (self.root/'assertions.json').write_text(json.dumps(result))

    def test_driver_pauses_its_own_timer_before_blocking_on_permit(self):
        module = (Path.cwd()/'robolab/benchmark/harness_stage_clock.mjs').as_uri()
        script = f'''import {{ createStageClock }} from {json.dumps(module)};
let now = 100, current, stops = [];
const clock = createStageClock(120, reason => stops.push(reason), {{
  now: () => now, schedule: (fn, ms) => (current = {{fn, ms}}), clear: () => {{current = null;}}
}});
clock.observe({{type:'model_wait_start', request_id:'a', time:105}});
if (current !== null) throw Error('queue retains wall timer');
now = 1000;
if (clock.remaining() !== 15) throw Error('queue spent budget');
clock.observe({{type:'model_admitted', request_id:'a', time:1000}});
if (clock.deadline() !== 1015 || current.ms !== 15000) throw Error('new budget granted');
current.fn();
if (stops.join() !== 'stage_time_exhausted') throw Error('deadline missing');
clock.close();
'''
        completed = subprocess.run(['node', '--input-type=module', '-e', script], capture_output=True, text=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)


class CodexLeaseTests(unittest.TestCase):
    def test_admission_transport_budget_is_separate_from_the_queue_poll(self):
        requests=[]
        def reply(request,timeout):
            requests.append((request.selector,timeout,json.loads(request.data)))
            value=(dict(lease_id='test',lease_seconds=10,renew_after_seconds=9)
                   if request.selector=='/lease' else dict(ok=True))
            return io.BytesIO(json.dumps(value).encode())
        with patch('urllib.request.build_opener') as opener:
            opener.return_value.open.side_effect=reply
            with model_lease({'DSH_MODEL_POOL_URL':'http://localhost'},StageStop(time.time()+3000),
                             'known-thread',lambda event:None):
                pass
        self.assertEqual(requests[0][0:2],('/lease',30))
        self.assertEqual(requests[0][2]['timeout_seconds'],1)
        self.assertEqual(requests[-1][0:2],('/release',3))

    def run_lease(self, renew, *, lease_seconds, until):
        stop = StageStop(time.time() + 3000)
        events = []
        requests = []

        def open_request(request, timeout):
            path = request.selector
            requests.append(path)
            if path == '/lease':
                reply = dict(lease_id='test', lease_seconds=lease_seconds, renew_after_seconds=.02)
            elif path == '/renew':
                reply = renew()
            else:
                self.assertEqual(path, '/release')
                reply = dict(ok=True)
            return io.BytesIO(json.dumps(reply).encode())

        with patch('urllib.request.build_opener') as build:
            build.return_value.open.side_effect = open_request
            with model_lease({'DSH_MODEL_POOL_URL': 'http://localhost'}, stop, 'session', events.append):
                self.assertTrue(until(stop).wait(5))
        self.assertEqual(requests.count('/lease'), 1)
        self.assertEqual(requests[-1], '/release')
        return stop, [item['type'] for item in events]

    def test_transient_renewal_keeps_the_running_turn(self):
        renewed = threading.Event()
        attempts = 0
        def renew():
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise TimeoutError('local model pool connection')
            renewed.set()
            return dict(ok=True)
        stop, events = self.run_lease(renew, lease_seconds=5, until=lambda stop: renewed)
        self.assertFalse(stop.is_set())
        self.assertEqual(events, ['model_lease_renew_retry'])

    def test_revocation_and_unconfirmed_expiry_are_transport_failures(self):
        def disconnected():
            raise ConnectionResetError()
        for renew in (lambda: dict(ok=False), disconnected):
            with self.subTest(renew=renew):
                stop, events = self.run_lease(renew, lease_seconds=.25, until=lambda stop: stop.failed)
                self.assertIn('model_lease_lost', events)
                self.assertTrue(stop.is_set())
                self.assertEqual(stop.stop_result('stopped')['terminal_reason'], 'api_error')
                self.assertGreater(stop.deadline, time.time())
        expired = StageStop(time.time() - 1)
        self.assertTrue(expired.is_set())
        self.assertEqual(expired.stop_result('stopped')['terminal_reason'], 'stage_time_exhausted')


if __name__ == '__main__': unittest.main()
