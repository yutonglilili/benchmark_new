"""MPS cleanup acknowledgement and serialization across native worker processes."""
import json
from contextlib import contextmanager
import multiprocessing
import os
from pathlib import Path
import subprocess
import time
import unittest
from unittest.mock import patch

from robolab.benchmark import cuda_mps
from test_tool_pool import work


def retire_in_process(record, barrier):
    pid = os.getpid()

    def control(argv, record, *, input, **kwargs):
        with (Path(record['log']) / 'commands.jsonl').open('a') as stream:
            stream.write(json.dumps([pid, input.strip().split()[0]]) + '\n')
        time.sleep(.15)
        output = f'PID ID SERVER\n{pid} 1 123\n' if input == 'ps\n' else '0\n'
        return subprocess.CompletedProcess(argv, 0, stdout=output, stderr='')

    barrier.wait(timeout=10)
    with patch.object(cuda_mps, '_run', side_effect=control):
        cuda_mps.terminate_mps_client(pid, record)


class MpsRetirement(unittest.TestCase):
    def setUp(self):
        root = work()
        (root / 'pipe').mkdir()
        (root / 'log').mkdir()
        self.record = dict(uuid='GPU-test', pipe=str(root / 'pipe'), log=str(root / 'log'))
        self.listed = f'PID ID SERVER\n{os.getpid()} 1 123\n'

    @staticmethod
    def response(output):
        return subprocess.CompletedProcess(['nvidia-cuda-mps-control'], 0, stdout=output, stderr='')

    def test_success_keeps_one_bounded_termination_request(self):
        with patch.object(cuda_mps, '_run', side_effect=[self.response(self.listed), self.response('0\n')]) as run:
            result = cuda_mps.terminate_mps_client(os.getpid(), self.record)
        self.assertEqual(result['status'], 'retired')
        self.assertEqual(len(run.call_args_list), 2)
        self.assertEqual(run.call_args_list[-1].kwargs['timeout'], 60)
        self.assertFalse((Path(self.record['log']) / 'client-retirement-failure.json').exists())

    def test_valid_fourteen_second_client_query_does_not_quarantine(self):
        def delayed_query(argv, record, *, input, timeout):
            # Real control.log showed valid rows spanning 13.869 seconds.
            if input == 'ps\n' and timeout < 14:
                raise subprocess.TimeoutExpired(argv, timeout)
            return self.response(self.listed if input == 'ps\n' else '0\n')
        with patch.object(cuda_mps, '_run', side_effect=delayed_query):
            result = cuda_mps.terminate_mps_client(os.getpid(), self.record)
        self.assertEqual(result['status'], 'retired')
        self.assertFalse((Path(self.record['log']) / 'client-retirement-failure.json').exists())

    def test_coordination_budget_covers_slow_queries_for_four_waiters(self):
        waiters = Path(self.record['log'])/'waiters'
        waiters.mkdir()
        for index in range(4):
            (waiters/f'{index}.json').write_text(json.dumps(dict(owner=cuda_mps._process_identity(os.getpid()))))
        transaction = 2*cuda_mps._CLIENT_QUERY_SECONDS+cuda_mps._CLIENT_RETIREMENT_SECONDS
        self.assertGreaterEqual(cuda_mps.coordination_seconds(self.record), 5*transaction)

    def test_late_acknowledgement_requires_fresh_absent_client_listing(self):
        replies = [self.response(self.listed), subprocess.TimeoutExpired('control', 60), self.response('PID ID SERVER\n')]
        with patch.object(cuda_mps, '_run', side_effect=replies) as run:
            result = cuda_mps.terminate_mps_client(os.getpid(), self.record)
        self.assertEqual(result['status'], 'retired_after_timeout')
        self.assertEqual(result['acknowledgement_timeouts'], [123])
        self.assertEqual([call.kwargs['input'].split()[0] for call in run.call_args_list], ['ps', 'terminate_client', 'ps'])
        self.assertFalse((Path(self.record['log']) / 'client-retirement-failure.json').exists())

    def test_still_connected_client_after_timeout_remains_quarantined(self):
        replies = [self.response(self.listed), subprocess.TimeoutExpired('control', 60), self.response(self.listed)]
        with patch.object(cuda_mps, '_run', side_effect=replies):
            with self.assertRaises(cuda_mps.MpsClientTerminationError):
                cuda_mps.terminate_mps_client(os.getpid(), self.record)
        marker = json.loads((Path(self.record['log']) / 'client-retirement-failure.json').read_text())
        self.assertEqual(marker['status'], 'failed')

    def test_invalid_listing_after_timeout_cannot_authorize_cleanup(self):
        replies = [self.response(self.listed), subprocess.TimeoutExpired('control', 60), self.response('unrecognized output')]
        with patch.object(cuda_mps, '_run', side_effect=replies):
            with self.assertRaisesRegex(cuda_mps.MpsClientTerminationError, 'Invalid MPS client listing'):
                cuda_mps.terminate_mps_client(os.getpid(), self.record)
        self.assertTrue((Path(self.record['log']) / 'client-retirement-failure.json').exists())

    def test_native_processes_serialize_whole_control_transactions(self):
        ctx = multiprocessing.get_context('fork')
        barrier = ctx.Barrier(4)
        processes = [ctx.Process(target=retire_in_process, args=(self.record, barrier)) for _ in range(4)]
        try:
            for process in processes:
                process.start()
            for process in processes:
                process.join(10)
                self.assertEqual(process.exitcode, 0)
        finally:
            for process in processes:
                if process.is_alive():
                    process.kill()
                    process.join()
        events = [json.loads(row) for row in (Path(self.record['log']) / 'commands.jsonl').read_text().splitlines()]
        self.assertEqual([command for _, command in events], ['ps', 'terminate_client']*4)
        for offset in range(0,8,2):
            self.assertEqual(events[offset][0],events[offset+1][0])
        self.assertEqual(len({events[offset][0] for offset in range(0,8,2)}),4)

    def test_quarantined_service_does_not_repeat_control_queries(self):
        marker = Path(self.record['log'])/'client-retirement-failure.json'
        marker.write_text(json.dumps(dict(status='failed', error='original failure')))
        with patch.object(cuda_mps, '_run') as run, patch.object(cuda_mps, '_service_lock') as lock:
            with self.assertRaisesRegex(cuda_mps.MpsClientTerminationError, 'quarantined'):
                cuda_mps.terminate_mps_client(os.getpid(), self.record)
        run.assert_not_called()
        lock.assert_not_called()
        self.assertEqual(json.loads(marker.read_text())['error'], 'original failure')

    def test_quarantine_while_waiting_does_not_query_failed_service(self):
        @contextmanager
        def queued(record, phase):
            (Path(record['log'])/'client-retirement-failure.json').write_text(json.dumps(dict(status='failed')))
            yield
        with patch.object(cuda_mps, '_service_lock', side_effect=queued), patch.object(cuda_mps, '_run') as run:
            with self.assertRaisesRegex(cuda_mps.MpsClientTerminationError, 'quarantined while waiting'):
                cuda_mps.terminate_mps_client(os.getpid(), self.record)
        run.assert_not_called()
