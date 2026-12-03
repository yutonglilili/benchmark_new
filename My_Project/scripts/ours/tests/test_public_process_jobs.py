"""Real subprocess tests for the public service; all job evidence is retained."""
from pathlib import Path
import sys
import time
import unittest
from uuid import uuid4

from robolab.benchmark.process_job import ProcessJobs, _process_identity


class PublicJobTests(unittest.TestCase):
    def setUp(self):
        from test_tool_pool import work
        self.root = work()
        self.jobs = ProcessJobs(self.root/'jobs')

    def request(self, code, *, seconds=5, purpose='business'):
        return dict(argv=[sys.executable, '-B', '-c', code], cwd=str(Path.cwd()),
            budget_path=str(self.root/'budget.json'), budget_id='stage', seconds=seconds,
            purpose=purpose, inherit_environment=False)

    def terminal(self, job_id):
        state = self.jobs.wait(job_id, observe_seconds=10)
        self.assertEqual(state['state'], 'terminal', state)
        self.assertTrue(state['result']['process_tree_stopped'])
        return state['result']

    def test_reconnect_to_live_supervisor_does_not_dispatch_again(self):
        request = self.request('import time; time.sleep(.3); print("done")')
        first = self.jobs.submit('business', request)
        self.assertEqual(first['state'], 'running')
        reconnected = ProcessJobs(self.root/'jobs')
        second = reconnected.submit('business', request)
        if second['state'] == 'running':
            self.assertEqual(first['owner'], second['owner'])
        result = self.terminal('business')
        self.assertEqual(result['process_stop_cause'], 'returned')
        self.assertEqual(self.jobs.submit('business', request)['state'], 'terminal')
        with self.assertRaises(ValueError):
            self.jobs.submit('business', self.request('print("different")'))

    def test_timeout_stops_actual_worker_and_spends_original_budget(self):
        self.jobs.submit('business', self.request('import time; time.sleep(20)', seconds=.3))
        result = self.terminal('business')
        self.assertEqual(result['process_stop_cause'], 'timeout')
        self.assertEqual(result['remaining_seconds'], 0)
        worker = self.jobs.directory('business')/'worker.json'
        import json
        owner = json.loads(worker.read_text())['owner']
        self.assertIsNone(_process_identity(owner['pid']))

    def test_orphan_new_session_grandchild_cannot_keep_writing(self):
        child_pid = self.root/'child_pid'
        child_code = f'import os,time; open({str(child_pid)!r},"w").write(str(os.getpid())); time.sleep(20)'
        code = ('import subprocess,sys,time\n'
                f'subprocess.Popen([sys.executable,"-c",{child_code!r}],start_new_session=True)\n'
                'time.sleep(.2)\n')
        self.jobs.submit('business', self.request(code))
        result = self.terminal('business')
        self.assertEqual(result['process_stop_cause'], 'returned')
        self.assertTrue(child_pid.exists())
        self.assertIsNone(_process_identity(int(child_pid.read_text())))

    def test_cancel_is_terminal_and_not_a_local_fallback(self):
        self.jobs.submit('business', self.request('import time; time.sleep(20)'))
        self.jobs.cancel('business')
        result = self.terminal('business')
        self.assertEqual(result['process_stop_cause'], 'cancelled')

    def test_native_executor_owns_its_timing_without_a_second_wall_budget(self):
        request = dict(argv=[sys.executable, '-B', '-c', 'import time; time.sleep(.2)'],
                       cwd=str(Path.cwd()), budget_owner='native_executor', inherit_environment=False)
        self.jobs.submit('native', request)
        result = self.terminal('native')
        self.assertEqual(result['process_stop_cause'], 'returned')
        self.assertEqual(result['budget_owner'], 'native_executor')
        self.assertIsNone(result['remaining_seconds'])


if __name__ == '__main__':
    unittest.main()


class WaiterOwnership(unittest.TestCase):
    def test_real_supervisor_waiter_has_instance_owner_and_reap_receipt(self):
        import json
        from test_tool_pool import work
        jobs=ProcessJobs(work()/'jobs')
        jobs.submit('owned',dict(argv=[sys.executable,'-c','import time;time.sleep(.3)'],cwd=str(Path.cwd()),
                                budget_owner='native_executor',inherit_environment=False))
        with jobs._waiters_lock:waiter=jobs._waiters['owned']
        waiter.join(timeout=5)
        self.assertFalse(waiter.is_alive())
        record=json.loads((jobs.directory('owned')/'supervisor_reaped.json').read_text())
        self.assertEqual(record['job_id'],'owned');self.assertIsNone(_process_identity(record['pid']))
        self.assertEqual(jobs.query('owned')['state'],'terminal')
        self.assertEqual(jobs._waiters,{})
