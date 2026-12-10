"""Native startup configuration and original-owner teardown; CPU processes only."""
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from test_tool_pool import work, PYTHON
from robolab.benchmark import aspire_execution as execution
from robolab.benchmark.process_job import _process_identity


class NativeFinalization(unittest.TestCase):
    def test_post_policy_deadline_keeps_finalization_phase_after_other_events(self):
        root = work()
        script = root / 'finalization_stall.py'
        script.write_text('import json,sys,time,signal\n'
            'signal.signal(signal.SIGUSR1,signal.SIG_IGN)\n'
            'r=json.loads(sys.stdin.readline())\n'
            'for name in ("trial_started","policy_execution_started","policy_execution_finished","saving_evidence"):\n'
            ' print("__ROBOLAB_PERSISTENT_EVENT__="+json.dumps(dict(request_id=r["request_id"],event=name,policy_activity_events=True)),flush=True)\n'
            'time.sleep(30)\n')
        process = subprocess.Popen([PYTHON, '-B', str(script)], stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
        resident = execution.ResidentReplayExecutor(cwd=root, task_tmp=root/'tmp')
        resident.failure_phase = 'stale_previous_request'

        def close(*, force=False):
            self.assertTrue(force)
            if process.poll() is None:
                process.kill()
            process.communicate(timeout=5)

        try:
            with (root/'deadline.log').open('w') as log, \
                    patch.object(resident, '_start', return_value=process), \
                    patch.object(resident, 'close', side_effect=close), \
                    patch.object(execution, '_POLICY_RESULT_GRACE_SECONDS', .1):
                with self.assertRaises(execution.ResidentInfrastructureTimeout):
                    resident.run(['fixture'], log=log, timeout_seconds=30, startup_timeout_seconds=1)
            self.assertEqual(resident.failure_phase, 'finalization')
        finally:
            if process.poll() is None:
                process.kill()
            process.communicate(timeout=5)

    def test_sdk_startup_cannot_override_the_numeric_thread_contract(self):
        root=work()
        code='''import os,sys,types,json,signal
from robolab.eval.runtime_setup import evaluation_app_startup,NUMERIC_ENVIRONMENT
class SimulationApp:
    DEFAULT_LAUNCHER_CONFIG={'limit_cpu_threads':32,'renderer':'unchanged'}
sdk=types.ModuleType('isaacsim');sdk.SimulationApp=SimulationApp;sys.modules['isaacsim']=sdk
original=SimulationApp.DEFAULT_LAUNCHER_CONFIG
handlers={sig:signal.getsignal(sig) for sig in (signal.SIGINT,signal.SIGTERM)}
for fail in (False,True):
    try:
        with evaluation_app_startup():
            assert 'numpy' in sys.modules
            assert os.environ['OPENBLAS_NUM_THREADS']=='1'
            assert SimulationApp.DEFAULT_LAUNCHER_CONFIG['limit_cpu_threads']==4
            live_config=SimulationApp.DEFAULT_LAUNCHER_CONFIG
            os.environ['OPENBLAS_NUM_THREADS']='4'
            os.environ['PXR_WORK_THREAD_LIMIT']='4'
            for sig in handlers:signal.signal(sig,lambda *_:None)
            if fail:raise ValueError('constructor failed')
    except ValueError:assert fail
    assert SimulationApp.DEFAULT_LAUNCHER_CONFIG is original
    assert live_config['limit_cpu_threads']==4
    assert all(os.environ[k]==v for k,v in NUMERIC_ENVIRONMENT.items())
    assert all(signal.getsignal(sig)==handler for sig,handler in handlers.items())
try:
    os.kill(os.getpid(),signal.SIGINT)
except KeyboardInterrupt:
    pass
else:
    raise AssertionError('SDK retained cancellation ownership')
print(json.dumps({'numpy_loaded_before_sdk':True,'sdk_limit':4,'blas_environment':1,'exception_restored':True}))
'''
        result=subprocess.run([PYTHON,'-B','-c',code],cwd=Path(__file__).resolve().parents[3],
            env=dict(os.environ,OPENBLAS_NUM_THREADS='32'),capture_output=True,text=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertTrue(json.loads(result.stdout)['exception_restored'])

    def child(self, *, ignore_interrupt=False):
        root=work();script=root/'resident.py'
        script.write_text('import signal,time,sys\nfrom pathlib import Path\n'
            + ('signal.signal(signal.SIGINT,signal.SIG_IGN)\n' if ignore_interrupt else
               'def stop(*args):\n Path("native_closed").write_text("closed by original owner")\n raise SystemExit(0)\n'
               'signal.signal(signal.SIGINT,stop)\n')
            + 'Path("ready").write_text("ready")\nwhile True:time.sleep(.01)\n')
        process=subprocess.Popen([PYTHON,'-B',str(script)],cwd=root,stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
        until=time.monotonic()+5
        while not (root/'ready').exists():
            if time.monotonic()>until:
                process.kill();process.communicate();self.fail('child startup did not complete')
            time.sleep(.01)
        runtime=tempfile.TemporaryDirectory(dir=root)
        resident=execution.ResidentReplayExecutor(cwd=root,task_tmp=root/'tmp')
        resident.process=process
        execution._RESIDENT_PROCESSES[process]=execution.ResidentResources(runtime,{'scope':'fixture'})
        return root,resident,process,runtime

    def clean(self, process, runtime):
        execution._RESIDENT_PROCESSES.pop(process,None)
        if process.poll() is None:os.killpg(process.pid,signal.SIGKILL)
        process.communicate(timeout=5)
        for pipe in (process.stdin,process.stdout,process.stderr):
            if pipe is not None:pipe.close()
        runtime.cleanup()

    def test_forced_retirement_first_allows_the_native_owner_to_close(self):
        root,resident,process,runtime=self.child()
        try:
            with patch.object(execution,'terminate_mps_client',side_effect=AssertionError('live-context MPS retirement')):
                resident.close(force=True)
            self.assertTrue((root/'native_closed').is_file())
            self.assertIsNone(_process_identity(process.pid));self.assertIsNone(resident.process)
            self.assertNotIn(process,execution._RESIDENT_PROCESSES)
            self.assertFalse(Path(runtime.name).exists())
        finally:self.clean(process,runtime)

    def test_native_stop_timeout_still_requires_the_original_mps_retirement(self):
        _,resident,process,runtime=self.child(ignore_interrupt=True)
        original=process.communicate;calls=[]
        def communicate(*args,**kwargs):
            calls.append(kwargs.get('timeout'))
            if len(calls)==1:raise subprocess.TimeoutExpired(process.args,10)
            return original(*args,**kwargs)
        def retire(pid,record):
            self.assertEqual(pid,process.pid);self.assertIsNone(process.poll())
            self.assertEqual(calls,[10]);return {'status':'retired'}
        try:
            with patch.object(process,'communicate',side_effect=communicate),patch.object(execution,'terminate_mps_client',side_effect=retire) as retirement:
                resident.close(force=True)
            retirement.assert_called_once();self.assertIsNone(_process_identity(process.pid))
            self.assertFalse(Path(runtime.name).exists())
        finally:self.clean(process,runtime)

    def test_failed_mps_retirement_keeps_the_original_process_and_jail(self):
        _,resident,process,runtime=self.child(ignore_interrupt=True)
        try:
            with patch.object(process,'communicate',side_effect=subprocess.TimeoutExpired(process.args,10)),patch.object(execution,'terminate_mps_client',side_effect=execution.MpsClientTerminationError('unconfirmed')):
                with self.assertRaises(execution.MpsClientTerminationError):resident.close(force=True)
            self.assertIs(resident.process,process);self.assertTrue(resident._retirement_failed)
            self.assertIn(process,execution._RESIDENT_PROCESSES)
            self.assertTrue(Path(runtime.name).exists());self.assertIsNotNone(_process_identity(process.pid))
        finally:self.clean(process,runtime)
