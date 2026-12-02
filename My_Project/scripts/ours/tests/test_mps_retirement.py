"""MPS cleanup acknowledgement and serialization across native worker processes."""
import json
from contextlib import contextmanager
import multiprocessing
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

from robolab.benchmark import cuda_mps
from test_tool_pool import work


class MpsProcessScope(unittest.TestCase):
    def scan(self, entries, *, controllers=False, denied=()):
        import io
        from robolab.benchmark import process_job
        root=work();proc=root/'proc';proc.mkdir()
        for pid,values in entries.items():
            directory=proc/str(pid);directory.mkdir()
            for name,value in values.items():
                path=directory/name
                if name=='exe':path.symlink_to(value)
                else:path.write_bytes(value.encode() if isinstance(value,str) else value)
        read_bytes,read_text,readlink=Path.read_bytes,Path.read_text,Path.readlink
        def guarded(original):
            def read(path,*args,**kwargs):
                if (int(path.parent.name),path.name) in denied:raise PermissionError('protected fixture '+str(path))
                return original(path,*args,**kwargs)
            return read
        query=dict(gpu='6',uuid='GPU-test',pipe='/owned/pipe',log='/owned/log',controllers=controllers,
                   process_cgroup='0::/experiment.scope\n',module_root=str(Path(cuda_mps.__file__).resolve().parents[2]))
        output=io.StringIO()
        with patch.object(Path,'iterdir',return_value=[proc/str(pid) for pid in entries]), \
             patch.object(Path,'read_bytes',guarded(read_bytes)),patch.object(Path,'read_text',guarded(read_text)), \
             patch.object(Path,'readlink',guarded(readlink)),patch.object(process_job,'_process_identity',return_value={'pid':'alive'}), \
             patch.object(sys,'argv',['scan',json.dumps(query)]),patch.object(sys,'path',list(sys.path)),patch('sys.stdout',output):
            exec(compile(cuda_mps._SCAN,'mps-process-scan','exec'),{})
        return json.loads(output.getvalue())

    def test_controller_scan_skips_protected_non_mps_but_checks_real_candidates(self):
        entries={1:dict(comm='(sd-pam)\n'),2:dict(comm='nvidia-cuda-mps\n',exe='/usr/bin/nvidia-cuda-mps-control',
                     environ=b'CUDA_VISIBLE_DEVICES=6\0'),
                 3:dict(comm='nvidia-cuda-mps\n',exe='/usr/bin/nvidia-cuda-mps-control',environ=b'CUDA_VISIBLE_DEVICES=1\0')}
        self.assertEqual(self.scan(entries,controllers=True,denied={(1,'exe'),(1,'environ')}),[2])
        for field in ('comm','exe','environ'):
            with self.subTest(protected_candidate=field),self.assertRaises(PermissionError):
                self.scan(entries,controllers=True,denied={(2,field)})

    def test_owned_scan_uses_original_cgroup_including_children_and_keeps_unknown_strict(self):
        env=b'CUDA_MPS_PIPE_DIRECTORY=/owned/pipe\0CUDA_MPS_LOG_DIRECTORY=/owned/log\0'
        entries={1:dict(cgroup='0::/system.scope\n'),2:dict(cgroup='0::/experiment.scope\n',environ=env),
                 3:dict(cgroup='0::/experiment.scope/child\n',environ=env),
                 4:dict(cgroup='0::/experiment.scope-other\n',environ=env),
                 5:dict(cgroup='0::/experiment.scope\n',environ=b'CUDA_MPS_PIPE_DIRECTORY=/foreign\0')}
        self.assertEqual(self.scan(entries,denied={(1,'environ')}),[2,3])
        for pid,field in ((1,'cgroup'),(2,'environ'),(3,'environ')):
            with self.subTest(unknown_scope_or_owned=(pid,field)),self.assertRaises(PermissionError):
                self.scan(entries,denied={(pid,field)})

    def test_missing_original_cgroup_cannot_be_substituted_during_cleanup(self):
        with patch.object(cuda_mps,'_run') as run:
            with self.assertRaisesRegex(cuda_mps.MpsClientTerminationError,'original process cgroup'):
                cuda_mps._processes(dict(pipe='/p',log='/l'))
        run.assert_not_called()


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
