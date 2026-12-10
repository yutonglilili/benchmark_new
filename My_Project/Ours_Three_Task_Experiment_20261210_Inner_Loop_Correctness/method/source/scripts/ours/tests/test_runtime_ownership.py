"""Owner-bound asynchronous cleanup and single-slot dispatch regression."""

from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from test_tool_pool import work
from policies.ours.tool_pool.execution import run_native_slots
from policies.ours.tool_pool.resident_slots import SLOT
from robolab.benchmark.aspire_execution import _defer_resident_cleanup
from robolab.benchmark.process_job import _process_identity
from copy import deepcopy
from policies.ours.tool_pool.builder import Builder
from policies.ours.tool_pool.execution import ExecutionCache, EXECUTION_FIELDS, execution_key, load_trace
from policies.ours.tool_pool.resident_slots import confirm_original_stop
from policies.ours.tool_pool.storage import encode, identity, publish, read_json
from policies.ours.tool_pool.storage import identity, publish, read_json
from robolab.benchmark import process_job, codex_cli_agent as cli, codex_runtime as runtime, cuda_mps
from test_tool_pool import work, PYTHON, sealed_bundle, stopped_attempt, trace_row
from test_tool_pool import work, PYTHON, sealed_bundle, trace_row
from unittest.mock import MagicMock, patch
import os
import threading


class RuntimeOwnership(unittest.TestCase):
    def test_scope_preserves_legacy_preparer_and_enforces_explicit_delivery(self):
        from policies.ours.tool_pool.runtime_public import Runtime
        calls=[]
        module=SimpleNamespace(prepare_inputs=lambda context:dict(value=context['value']))
        registry=dict(aliases={'estimate':'v'},required_tool_sites=['v'],tools={'v':dict(contract={})})
        runtime=Runtime(registry,lambda op,scope,key,payload:calls.append((op,payload)) or 'scope')
        with patch.dict(sys.modules,{'prepare_v':module}):
            with runtime.effect({'value':7}) as scope:
                scope.call('estimate')
                self.assertEqual(calls[-1][1]['inputs'],{'value':7})
                registry['tools']['v']['contract']['input_delivery']='explicit'
                with self.assertRaisesRegex(ValueError,'requires scope.call'):scope.call('estimate')
                scope.call('estimate',inputs={'value':8})
                self.assertEqual(calls[-1][1]['inputs'],{'value':8})
                registry['tools']['v']['contract']['input_delivery']='unknown'
                with self.assertRaisesRegex(ValueError,'invalid input_delivery'):scope.call('estimate',inputs={})
    def test_existing_startup_watchdog_bounds_preflight_before_policy_activity(self):
        import json
        import os
        import signal
        import time
        from robolab.benchmark.aspire_execution import ResidentReplayExecutor, ResidentInfrastructureTimeout
        root=work();script=root/'preflight_stall.py'
        script.write_text('import json,sys,time\nr=json.loads(sys.stdin.readline())\n'
            'print("__ROBOLAB_PERSISTENT_EVENT__="+json.dumps(dict(request_id=r["request_id"],event="trial_started",policy_activity_events=True)),flush=True)\n'
            'time.sleep(30)\n')
        process=subprocess.Popen([sys.executable,'-B',str(script)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
        resident=ResidentReplayExecutor(cwd=root,task_tmp=root/'tmp');stops=[]
        def close(*,force=False):
            stops.append(force)
            if process.poll() is None:os.killpg(process.pid,signal.SIGKILL)
            process.communicate(timeout=5)
        began=time.monotonic()
        try:
            with (root/'watchdog.log').open('w') as log,patch.object(resident,'_start',return_value=process),patch.object(resident,'close',close):
                with self.assertRaises(ResidentInfrastructureTimeout):resident.run(['fixture'],log=log,timeout_seconds=30,startup_timeout_seconds=1)
            self.assertLess(time.monotonic()-began,5);self.assertEqual(stops,[True])
            text=(root/'watchdog.log').read_text()
            self.assertIn('supervisor_infrastructure_deadline',text)
            self.assertNotIn('supervisor_policy_cancel_requested',text)
            self.assertIsNone(_process_identity(process.pid))
        finally:
            if process.poll() is None:close(force=True)

    def test_swallowed_worker_bootstrap_error_cannot_become_trusted_task_failure(self):
        from policies.ours.resident import PrivilegedResident, shared
        from policies.ours.tool_pool.storage import publish, read_json
        from test_tool_pool import sealed_bundle
        from robolab.benchmark.policy_execution import trial_monitor
        root=work();bundle=sealed_bundle(root);code=Path(bundle['code'])
        request=dict(seed=1,phase='ours_validation',execution_id='e',policy_tmp=str(root/'policy-tmp'),bundle=bundle)
        publish(root/'request.json',request)
        resident=PrivilegedResident.__new__(PrivilegedResident);resident._capture_privileged=False
        frozen=SimpleNamespace(protocol='ours_validation',instance_ids=[1],replay_code=code,ours_trial_request=str(root/'request.json'))
        def swallowed(*args,**kwargs):
            trial_monitor.get().tool_preflight.update(status='preparing',error='bootstrap error')
            return dict(task_completed=False)
        with patch.object(shared.ResidentLift2Evaluator,'run',swallowed):
            with self.assertRaisesRegex(RuntimeError,'preflight did not complete'):
                resident.run(frozen,[],request_id='transport')
        receipt=read_json(root/'monitor.json')['trial_finish']
        self.assertFalse(receipt['execution_complete']);self.assertFalse(receipt['reusable'])

    def test_deferred_resident_cleanup_retains_jail_until_actual_wait(self):
        root=work();runtime=tempfile.TemporaryDirectory(dir=root)
        process=subprocess.Popen([sys.executable,'-c','import time;time.sleep(.3)'],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        state=_defer_resident_cleanup(process,runtime)
        self.assertTrue(state['pending']);self.assertTrue(Path(runtime.name).exists())
        process._resident_cleanup_thread.join(timeout=5)
        self.assertFalse(process._resident_cleanup_thread.is_alive())
        self.assertFalse(state['pending']);self.assertTrue(state['resources_released'])
        self.assertFalse(Path(runtime.name).exists());self.assertIsNone(_process_identity(process.pid))
        self.assertTrue((root/'resident-cleanup'/f'{process.pid}.json').is_file())

    def test_failed_cleanup_retains_resources_and_error(self):
        root=work();runtime=tempfile.TemporaryDirectory(dir=root)
        process=subprocess.Popen([sys.executable,'-c','import time;time.sleep(.1)'],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        try:
            with patch('robolab.benchmark.aspire_execution._release_resident_resources',side_effect=OSError('release failure')):
                state=_defer_resident_cleanup(process,runtime)
                process._resident_cleanup_thread.join(timeout=5)
            self.assertFalse(state['resources_released']);self.assertIn('release failure',state['error'])
            self.assertTrue(Path(runtime.name).exists());self.assertIsNone(_process_identity(process.pid))
        finally:
            process.terminate();process.wait();process.stdout.close();process.stderr.close();runtime.cleanup()

    def test_broken_pipe_still_waits_for_exit_before_releasing_runtime(self):
        root=work();runtime=tempfile.TemporaryDirectory(dir=root)
        process=subprocess.Popen([sys.executable,'-c','import time;time.sleep(.4)'],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        with patch.object(process,'communicate',side_effect=OSError('pipe failure')):
            state=_defer_resident_cleanup(process,runtime)
            self.assertTrue(state['pending']);self.assertTrue(Path(runtime.name).exists())
            process._resident_cleanup_thread.join(timeout=5)
        self.assertFalse(state['pending']);self.assertTrue(state['resources_released'])
        self.assertIn('pipe failure',state['error']);self.assertIsNone(_process_identity(process.pid))

    def test_single_slot_runs_synchronously_and_restores_owner_context(self):
        cache=SimpleNamespace(workers=1,gpus=[0])
        token=SLOT.set('original')
        try:
            with patch('concurrent.futures.ThreadPoolExecutor',side_effect=AssertionError('redundant executor')):
                self.assertEqual(run_native_slots([('p',None,1)],cache,lambda job:(SLOT.get(),job[2])),[(0,1)])
            self.assertEqual(SLOT.get(),'original')
        finally:SLOT.reset(token)

PROJECT = Path(__file__).resolve().parents[3]

class TrialOwnership(unittest.TestCase):
    def test_partial_scope_seals_only_after_writers_stop_and_preserves_trial_trust(self):
        from test_worker_preflight import WorkerPreflight
        from policies.ours.resident import PrivilegedResident,shared
        from robolab.benchmark.policy_execution import trial_monitor
        from policies.ours.tool_pool.monitor import Monitor,load_monitor,load_trial_finish
        from policies.ours.tool_pool.robot_job import finalized_trial
        for outcome in ('F','S','UNKNOWN','writer_not_stopped'):
            root=work();_,_,bundle,version=WorkerPreflight().bundle('def run_task(public,tools):pass',requirements=('candidate',))
            request=dict(seed=1,phase='ours_validation',execution_id='partial',policy_tmp=str(root/'policy-tmp'),bundle=bundle)
            publish(root/'request.json',request)
            frozen=SimpleNamespace(protocol='ours_validation',instance_ids=[1],replay_code=Path(bundle['code']),ours_trial_request=str(root/'request.json'))
            resident=PrivilegedResident.__new__(PrivilegedResident);resident._capture_privileged=False
            events=[];held={};process=MagicMock()
            def stopped(**kwargs):
                events.append('writers stopped');return dict(process_tree_stopped=outcome!='writer_not_stopped')
            process.wait_stopped.side_effect=stopped
            def run(instance,frozen,passthrough,**kwargs):
                monitor=trial_monitor.get();held['monitor']=monitor
                monitor.register_process(process,'policy');monitor.worker=SimpleNamespace(ready=True)
                public,_,_=monitor.bind({'move':lambda value:dict(success=True)},{},{},None)
                monitor.dispatch=lambda site,value:value
                scope=monitor.invoke('scope',None,None,{})
                monitor.invoke('tool',scope,version,dict(inputs={},subject_role='output'));public['move'](2)
                if outcome=='UNKNOWN':raise RuntimeError('original infrastructure failure')
                return dict(policy_timed_out=outcome=='F',success=outcome=='S')
            original_seal=Monitor.seal
            def seal(monitor,receipt):
                self.assertEqual(events,['writers stopped']);self.assertTrue(receipt['process_tree_stopped'])
                events.append('seal');return original_seal(monitor,receipt)
            with patch.object(shared.ResidentLift2Evaluator,'run',run),patch.object(Monitor,'seal',autospec=True,side_effect=seal):
                if outcome in ('UNKNOWN','writer_not_stopped'):
                    with self.assertRaises(RuntimeError):resident.run(frozen,[],request_id='fixture')
                else:
                    result=resident.run(frozen,[],request_id='fixture');self.assertEqual(result['success'],outcome=='S')
            if outcome=='writer_not_stopped':
                self.assertFalse((root/'monitor.json').exists());self.assertEqual(events,['writers stopped']);continue
            record=load_monitor(root/'monitor.json');event=record['calls'][0]['consumers'][0]
            self.assertIsNone(event['closed_seq']);self.assertFalse(event['completed']);self.assertEqual(len(event['operations']),1)
            self.assertEqual(held['monitor'].calls[record['calls'][0]['invocation_id']]['consumers'],[])
            receipt=load_trial_finish(root/'request.json');self.assertEqual(receipt['reusable'],outcome!='UNKNOWN')
            row,finish=finalized_trial(dict(status='complete',success=outcome=='S'),root/'request.json')
            self.assertEqual(row['status'],'infrastructure_error' if outcome=='UNKNOWN' else 'complete')
            self.assertEqual(row['success'],outcome=='S')

    def test_acceptance_script_issues_three_requests_without_execution_cache(self):
        from scripts.ours.accept_resident import main
        root=work();bundle=root/"bundle.json";publish(bundle,dict(code=str(root/"code.py")))
        config=dict(seeds=dict(development=[1,2]),selected_tasks=[dict(task_id="task")],runtime=dict(cuda_mps=True))
        native=MagicMock();native.run.side_effect=lambda b,m,d,s:dict(execution_id=str(s),trusted_terminal=True,
            process_tree_stopped=True,resident_job="one-service",trial_finish=dict(simulator_identity=dict(process={"pid":123,"started":"1","boot_id":"fixture"},application_instance="same-app")))
        order=[];native.close.side_effect=lambda:order.append("native")
        mps=MagicMock();mps.environment.side_effect=lambda env:env;mps.close.side_effect=lambda:order.append("mps")
        with patch("robolab.benchmark.unified.resolve",return_value=config),patch("robolab.benchmark.unified.environment",return_value={}), \
             patch("robolab.benchmark.storage.prepare_storage",side_effect=lambda env:env), \
             patch("robolab.benchmark.cuda_mps.MpsPool",return_value=mps), \
             patch("policies.ours.tool_pool.manifest.make_task_manifest",return_value={}), \
             patch("policies.ours.tool_pool.builder.Builder.verify",side_effect=lambda bundle:bundle), \
             patch("policies.ours.tool_pool.execution.bundle_execution_manifest",side_effect=lambda b,m,seed:dict(seed=seed)), \
             patch("policies.ours.tool_pool.native.NativeTrials",return_value=native), \
             patch("policies.ours.tool_pool.execution.ExecutionCache") as cache:
            self.assertEqual(main(["--task-id","task","--bundle",str(bundle),"--seeds","1","2","--gpu","0","--output",str(root/"new")]),0)
            cache.assert_not_called()
        self.assertEqual([c.args[1]["seed"] for c in native.run.call_args_list],[1,2,1])
        self.assertEqual(len({c.args[2] for c in native.run.call_args_list}),3)
        self.assertEqual(order,["native","mps"])
        self.assertEqual(len(read_json(root/"new/records.json")),3)

    def test_native_reader_requires_bound_receipt_for_normal_task_failure(self):
        from policies.ours.tool_pool.native import NativeTrials,sha_file
        from policies.ours.tool_pool.execution import EXECUTION_FIELDS
        from test_resident_protocol import mock_finish
        root=work();code=root/"code.py";code.write_text("pass")
        native=NativeTrials.__new__(NativeTrials);native.root=root;native.config={"deployment":{"python":PYTHON}}
        native.task={"task_id":"task"};native.gpus=[0];native.cancelled=None
        from robolab.benchmark.process_job import ProcessJobs
        native.jobs=ProcessJobs(root/"native-jobs")
        manifest=dict.fromkeys(EXECUTION_FIELDS,"frozen");manifest.update(task_id="task",seed=1)
        bundle=sealed_bundle(root,code.read_text())
        for corrupt in (False,True):
            directory=root/("corrupt" if corrupt else "complete")
            def dispatch(path,spec):
                request=read_json(path);finish=mock_finish(path,request)
                monitor=dict(calls=[],trial_finish=finish)
                if corrupt:monitor["trial_finish"]=dict(finish,execution_id="wrong")
                file=path.parent/"monitor.json";file.unlink();file.write_bytes(encode(monitor))
                resultfile=path.parent/"raw.json"
                publish(resultfile,dict(architectures=dict(ours=dict(protocols=dict(ours_development=dict(tasks=dict(task=dict(trials=[
                    dict(instance_id=1,executed_code_sha256=sha_file(code))]))))))))
                publish(path.parent/"native-response.json",dict(task_tmp=request["policy_tmp"],trial_finish=finish,
                    trial=dict(status="complete",native_result=str(resultfile),task_completed=False,
                               started_at=1,execution_wall_seconds=.1,artifact_dir=str(path.parent/"raw"))))
                return dict(state="terminal",resident_job="service",result=dict(process_stop_cause="returned",
                    process_tree_stopped=True,service_process_tree_stopped=False))
            native.residents=SimpleNamespace(dispatch=dispatch)
            with patch("robolab.benchmark.cuda_mps.ensure_mps_available"):
                record=native.run(bundle,manifest,directory,0)
            self.assertEqual(record["trusted_terminal"],not corrupt)
            self.assertEqual(record["terminal_label"],"UNKNOWN" if corrupt else "F")
            self.assertEqual(record["process_tree_stopped"],not corrupt)
            if not corrupt:self.assertFalse(record["service_process_tree_stopped"])

    def test_receipt_mismatch_retires_service_before_any_next_trial(self):
        from test_resident_protocol import ResidentProtocol,FakeJobs
        from policies.ours.tool_pool.resident_slots import ResidentSlots
        class CorruptJobs(FakeJobs):
            def wait(self,job,**kwargs):
                state=super().wait(job,**kwargs)
                if kwargs.get("observe_seconds")==.2 and state["state"]=="running":
                    for file in (self.services[job]/"requests").glob("*.json"):
                        request=Path(read_json(file)["request"])
                        monitor=read_json(request.parent/"monitor.json")
                        monitor["trial_finish"]["execution_id"]="old execution"
                        file=request.parent/"monitor.json";file.unlink();file.write_bytes(encode(monitor))
                return state
        root=work();jobs=CorruptJobs();slots=ResidentSlots(root/"workers",jobs,PYTHON,threading.Event())
        path=ResidentProtocol().request(root,1)
        result=slots.dispatch(path,{})
        self.assertTrue(result["diagnostics"]["service_process_tree_stopped"])
        self.assertIn("invalid trial finalization",result["diagnostics"]["receipt_error"])
        self.assertEqual(len(jobs.trace),1)
        slots.dispatch(path,{})  # recovery observes the retired original, never repeats it
        self.assertEqual(len(jobs.trace),1)

    def test_real_namespace_stop_and_trial_tmp_isolation(self):
        # Run outside the test interpreter: numerical imports and namespace
        # setup retain the same order as real PolicyProcess bootstrap.
        root=work();script=root/"probe.py"
        script.write_text('''from pathlib import Path
import json,time
from robolab.benchmark.policy_execution import PolicyProcess,trial_monitor
from policies.ours.tool_pool.monitor import Monitor
root=Path(__import__('sys').argv[1])
receipts=[]
for i in (1,2,1):
    number=len(receipts)
    tmp=root/f'policy_{number}';tmp.mkdir()
    workspace=tmp/'program';workspace.mkdir()
    for name in ('inputs','outputs','evidence'):(workspace/name).mkdir()
    monitor=Monitor(root/f'record_{number}',dict(registry=dict(sites=[],required_tool_sites=[])),lambda *args:None)
    token=trial_monitor.set(monitor)
    try:
        main=PolicyProcess(workspace,None,task_tmp=tmp)
        tool=PolicyProcess(workspace,None,task_tmp=tmp,owner_role='tool')
        deadline=time.monotonic()+20
        def check():
            if time.monotonic()>deadline:raise TimeoutError('CPU policy probe')
        main.prepare(check);tool.prepare(check)
        code="from pathlib import Path\\nassert not Path('/tmp/scratch/prior').exists()\\nPath('/tmp/scratch/prior').write_text('this trial')\\n"
        if number==0:
            code+="import signal,threading,time\\nsignal.signal(signal.SIGTERM,signal.SIG_IGN)\\nthreading.Thread(target=lambda: time.sleep(300),daemon=False).start()\\n"
            code+="import subprocess,sys,time\\nsubprocess.Popen([sys.executable,'-c',\\\"from pathlib import Path;import time; p=Path('/tmp/scratch/writer');[(p.write_text(str(i)),time.sleep(.02)) for i in range(500)]\\\"],start_new_session=True)\\ntime.sleep(.1)\\n"
        else:
            code+="import atexit\\natexit.register(lambda: Path('/tmp/scratch/graceful_exit').write_text('EOF finalization'))\\n"
        result=main.execute(code,{}, {},{},check,{})
        assert result['ok'],result
        result=main.execute("assert Path('/tmp/scratch/prior').read_text()=='this trial'",{}, {},{},check,{})
        assert result['ok'],result  # ASPIRE/CAP-X keep globals/scratch within a trial.
        if number:
            forbidden=str(root/'policy_0/scratch/prior')
            result=tool.execute("from pathlib import Path\\ntry: Path("+repr(forbidden)+").read_text()\\nexcept OSError: pass\\nelse: raise AssertionError('previous trial exposed')",{}, {},{},check,{})
            assert result['ok'],result
        if number:
            send=main.process.send_signal
            def delayed_signal(sig):
                time.sleep(.1)  # Host scheduling delay must not expose EOF first.
                send(sig)
            main.process.send_signal=delayed_signal
        proof=monitor.close_processes()
        assert proof['process_tree_stopped'],proof
        assert {p['role'] for p in proof['processes']}=={'policy','tool'}
        if number==0:
            policy=next(p for p in proof['processes'] if p['role']=='policy')
            assert policy['namespace_kill_requested'],policy
            assert not policy['forced_launcher_kill'],policy
        assert main.close()['process_tree_stopped']
        receipts.append(proof)
        if number==0:
            writer=tmp/'scratch/writer';before=writer.read_bytes();time.sleep(.15);assert writer.read_bytes()==before
        else:
            assert not (tmp/'scratch/graceful_exit').exists(),'RPC EOF started interpreter finalization before termination'
    finally:trial_monitor.reset(token)
(root/'receipts.json').write_text(json.dumps(receipts))
''')
        result=subprocess.run([PYTHON,"-B",str(script),str(root)],cwd=PROJECT,env=dict(os.environ,PYTHONPATH=str(PROJECT)),capture_output=True,text=True,timeout=80)
        (root/"probe.stdout").write_text(result.stdout);(root/"probe.stderr").write_text(result.stderr)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(len(read_json(root/"receipts.json")),3)

    def test_close_gives_namespace_exit_the_existing_wait_without_python_finalizers(self):
        from robolab.benchmark.policy_execution import PolicyProcess
        from robolab.benchmark.landlock_exec import NAMESPACE_KILL_SIGNAL
        p=PolicyProcess.__new__(PolicyProcess)
        p._closing=False;p._started=True;p._forced=False;p._stopped=threading.Event();p._confirmed=False
        p._namespace_kill_requested=False;p._reaper=None;p._returncode=None;p._launcher_pid=123
        p._close_error=None;p.ready=True;p.channel=None
        p.sandbox=MagicMock();p.empty_workspace=p.owned_tmp=None
        process=p.process=MagicMock();process.poll.return_value=None
        events=[]
        process.send_signal.side_effect=lambda sig:events.append(("namespace",sig))
        def wait(timeout=None):
            events.append(("wait",timeout))
            # Two seconds of kernel namespace teardown fit the existing first
            # wait, but not the old one-second wait after Python finalization.
            if ("namespace",NAMESPACE_KILL_SIGNAL) in events and (timeout is None or timeout>=2):return 137
            raise subprocess.TimeoutExpired("namespace teardown",timeout)
        process.wait.side_effect=wait
        receipt=p.close()
        self.assertTrue(receipt["process_tree_stopped"],receipt)
        self.assertEqual(events[:2],[("namespace",NAMESPACE_KILL_SIGNAL),("wait",5)])
        process.terminate.assert_not_called();process.kill.assert_not_called()
        p.sandbox.cleanup.assert_called_once()
        self.assertTrue(p.close()["process_tree_stopped"])
        process.send_signal.assert_called_once_with(NAMESPACE_KILL_SIGNAL)

    def test_close_keeps_rpc_open_until_stop_wait_settles(self):
        from robolab.benchmark.policy_execution import PolicyProcess
        p=PolicyProcess.__new__(PolicyProcess)
        p._closing=False;p._started=True;p._forced=False;p._stopped=threading.Event();p._confirmed=False
        p._namespace_kill_requested=False;p._reaper=None;p._returncode=None;p._launcher_pid=123
        p._close_error=None;p.ready=True;p.channel=channel=MagicMock()
        p.sandbox=MagicMock();p.empty_workspace=p.owned_tmp=None
        process=p.process=MagicMock();process.poll.return_value=None
        def wait(timeout=None):
            channel.connection.close.assert_not_called()
            return 137
        process.wait.side_effect=wait
        self.assertTrue(p.close()['process_tree_stopped'])
        channel.connection.close.assert_called_once();self.assertIsNone(p.channel)
        self.assertTrue(p.close()['process_tree_stopped'])
        channel.connection.close.assert_called_once()

    def test_close_retains_unconfirmed_handle_and_other_processes_still_close(self):
        from robolab.benchmark.policy_execution import PolicyProcess
        from policies.ours.tool_pool.monitor import Monitor
        p=PolicyProcess.__new__(PolicyProcess)
        p._closing=False;p._started=True;p._forced=False;p._stopped=threading.Event();p._confirmed=False
        p._namespace_kill_requested=False
        p._reaper=None;p._returncode=None;p._launcher_pid=123;p._close_error=None;p.ready=True;p.channel=None
        p.sandbox=MagicMock();p.empty_workspace=p.owned_tmp=None
        process=p.process=MagicMock();process.poll.return_value=None
        done=threading.Event()
        def wait(timeout=None):
            if timeout is not None:raise subprocess.TimeoutExpired("policy",timeout)
            done.wait(2);return -9
        process.wait.side_effect=wait
        try:
            receipt=p.close();self.assertFalse(receipt["process_tree_stopped"])
            self.assertIs(p.process,process);self.assertTrue(receipt["reaper_pending"])
            p.close();process.kill.assert_not_called();p.sandbox.cleanup.assert_not_called()
        finally:done.set()
        self.assertFalse(p.wait_stopped(2)["process_tree_stopped"])
        monitor=Monitor(work(),dict(registry=dict(sites=[],required_tool_sites=[])),lambda *args:None)
        first=MagicMock();first.close.side_effect=RuntimeError("close failure");first.wait_stopped.return_value=dict(process_tree_stopped=False)
        second=MagicMock();second.wait_stopped.return_value=dict(process_tree_stopped=True)
        monitor.register_process(first,"policy");monitor.register_process(second,"tool")
        receipt=monitor.close_processes();second.close.assert_called_once();self.assertFalse(receipt["process_tree_stopped"])
        self.assertEqual(len(receipt["processes"]),2)
        first.wait_stopped.assert_called_once_with(timeout=0)
        second.wait_stopped.assert_called_once_with(timeout=0)

    def test_delayed_namespace_exit_retains_original_launcher_and_eventual_proof(self):
        from robolab.benchmark.policy_execution import PolicyProcess
        p=PolicyProcess.__new__(PolicyProcess)
        p._closing=False;p._started=True;p._forced=False;p._stopped=threading.Event();p._confirmed=False
        p._namespace_kill_requested=False;p._reaper=None;p._returncode=None;p._launcher_pid=123
        p._close_error=None;p.ready=True;p.channel=channel=MagicMock()
        p.sandbox=MagicMock();p.empty_workspace=p.owned_tmp=None
        process=p.process=MagicMock();process.poll.return_value=None
        done=threading.Event()
        def wait(timeout=None):
            if timeout is not None:raise subprocess.TimeoutExpired('kernel namespace exit',timeout)
            if not done.wait(2):raise RuntimeError('test exit was not released')
            return 137
        process.wait.side_effect=wait
        try:
            receipt=p.close();self.assertFalse(receipt['process_tree_stopped'])
            self.assertTrue(receipt['reaper_pending']);self.assertFalse(receipt['forced_launcher_kill'])
            self.assertIs(p.process,process);process.kill.assert_not_called()
            channel.connection.close.assert_not_called();p.sandbox.cleanup.assert_not_called()
        finally:done.set()
        self.assertTrue(p.wait_stopped(2)['process_tree_stopped'])
        self.assertIsNone(p.process);channel.connection.close.assert_called_once()
        p.sandbox.cleanup.assert_called_once()

    def test_trial_owner_stops_all_writers_then_shares_remaining_result_grace(self):
        from policies.ours.tool_pool.monitor import Monitor
        monitor=Monitor(work(),dict(registry=dict(sites=[],required_tool_sites=[])),lambda *args:None)
        clock={'now':10.};events=[];waits=[]
        first,second=MagicMock(),MagicMock()
        first.close.side_effect=lambda:events.append('close policy')
        second.close.side_effect=lambda:events.append('close tool')
        def wait_one(timeout):
            self.assertEqual(events,['close policy','close tool'])
            waits.append(timeout);clock['now']=80.
            return dict(process_tree_stopped=True)
        def wait_two(timeout):
            waits.append(timeout);return dict(process_tree_stopped=True)
        first.wait_stopped.side_effect=wait_one;second.wait_stopped.side_effect=wait_two
        monitor.register_process(first,'policy');monitor.register_process(second,'tool')
        with patch('policies.ours.tool_pool.monitor.time.monotonic',side_effect=lambda:clock['now']):
            monitor.begin_finalization();clock['now']=30.
            monitor.begin_finalization()  # Repeated stop cannot renew the interval.
            receipt=monitor.close_processes()
        self.assertTrue(receipt['process_tree_stopped']);self.assertEqual(waits,[580.,530.])
        self.assertIs(monitor.close_processes(),receipt)
        first.close.assert_called_once();second.close.assert_called_once()

    def test_policy_completion_begins_existing_finalization_before_finished_event(self):
        from robolab.benchmark.policy_execution import PublicPolicyExecutionMixin,trial_monitor
        for outcome in ('complete','policy_error','setup_error'):
            events=[];process=MagicMock();monitor=MagicMock()
            monitor.bind.side_effect=lambda functions,observation,inputs,env:(functions,observation,inputs)
            monitor.begin_finalization.side_effect=lambda:events.append('begin finalization')
            env=PublicPolicyExecutionMixin()
            env._policy_process=process;env._apis={};env._exec_globals=dict(INPUTS={})
            env._check_policy_execution=lambda:None;env._get_observation=lambda:{}
            env.low_level_env=MagicMock()
            env.policy_execution_activity=lambda active:events.append(('activity',active))
            if outcome=='setup_error':process.prepare.side_effect=ValueError('setup')
            elif outcome=='policy_error':process.execute.side_effect=RuntimeError('policy')
            else:process.execute.return_value=dict(ok=True)
            token=trial_monitor.set(monitor)
            try:
                if outcome=='complete':self.assertEqual(env._exec_user_code('pass'),dict(ok=True))
                else:
                    with self.assertRaises(ValueError if outcome=='setup_error' else RuntimeError):env._exec_user_code('pass')
            finally:trial_monitor.reset(token)
            self.assertEqual(events,[] if outcome=='setup_error' else [('activity',True),'begin finalization',('activity',False)])

    def test_resident_owns_process_even_if_env_reference_is_cleared(self):
        from policies.ours.resident import PrivilegedResident,shared
        from robolab.benchmark.policy_execution import trial_monitor
        from policies.ours.tool_pool.monitor import load_trial_finish
        for failure in (False,True):
            root=work();code=root/"code.py";code.write_text("pass")
            request=dict(seed=1,phase="ours_validation",execution_id="execution",policy_tmp=str(root/"policy-tmp"),bundle=sealed_bundle(root,code.read_text()))
            publish(root/"request.json",request)
            resident=PrivilegedResident.__new__(PrivilegedResident);resident._capture_privileged=False
            process=MagicMock();process.wait_stopped.return_value=dict(process_tree_stopped=True)
            def run(instance,frozen,passthrough,**kwargs):
                self.assertEqual(kwargs["policy_task_tmp"],root/"policy-tmp")
                trial_monitor.get().register_process(process,"policy")
                instance.env=SimpleNamespace(_policy_process=None)
                if failure:raise RuntimeError("reset failed")
                return dict(policy_timed_out=True)
            frozen=SimpleNamespace(protocol="ours_validation",instance_ids=[1],replay_code=code,ours_trial_request=str(root/"request.json"))
            with patch.object(shared.ResidentLift2Evaluator,"run",run):
                if failure:
                    with self.assertRaisesRegex(RuntimeError,"reset failed"):resident.run(frozen,[],request_id="transport")
                else:resident.run(frozen,[],request_id="transport")
            process.close.assert_called_once()
            receipt=load_trial_finish(root/"request.json")
            self.assertTrue(receipt["process_tree_stopped"]);self.assertEqual(receipt["reusable"],not failure)

    def test_seal_failure_preserves_original_error_and_cannot_be_reused(self):
        from policies.ours.resident import PrivilegedResident,shared
        root=work();code=root/"code.py";code.write_text("pass")
        publish(root/"request.json",dict(seed=1,phase="ours_validation",execution_id="e",policy_tmp=str(root/"policy-tmp"),
            bundle=sealed_bundle(root,code.read_text())))
        frozen=SimpleNamespace(protocol="ours_validation",instance_ids=[1],replay_code=code,ours_trial_request=str(root/"request.json"))
        resident=PrivilegedResident.__new__(PrivilegedResident);resident._capture_privileged=False
        with patch.object(shared.ResidentLift2Evaluator,"run",side_effect=RuntimeError("original reset")), \
             patch("policies.ours.tool_pool.monitor.Monitor.seal",side_effect=OSError("evidence disk")):
            with self.assertRaisesRegex(RuntimeError,"original reset") as caught:resident.run(frozen,[],request_id="t")
        self.assertIn("evidence disk",str(caught.exception.__notes__))
        self.assertFalse((root/"monitor.json").exists())

    def test_independent_evaluation_closes_native_before_mps_on_every_exit(self):
        from policies.ours_family import evaluate
        for failure in (None,RuntimeError("failure"),KeyboardInterrupt("cancel")):
            root=work();code=root/"code.py";code.write_text("pass");taskfile=root/"task.yaml";taskfile.write_text("fixture")
            cfg=dict(selected_tasks=[dict(task_id="task",task_file=str(taskfile))],runtime=dict(gpu_groups=[[0]],workers_per_task=1,cuda_mps=True))
            order=[];native=MagicMock();native.close.side_effect=lambda:order.append("native")
            mps=MagicMock();mps.close.side_effect=lambda:order.append("mps");mps.environment.side_effect=lambda env:env
            result=dict(candidates=[dict(trials=[])])
            with patch.object(evaluate,"resolve",return_value=cfg),patch.object(evaluate,"make_task_manifest",return_value={}), \
                 patch.object(evaluate,"Builder") as builder,patch.object(evaluate,"MpsPool",return_value=mps), \
                 patch.object(evaluate,"NativeTrials",return_value=native),patch.object(evaluate,"environment",return_value={}), \
                 patch.object(evaluate,"prepare_storage",side_effect=lambda env:env), \
                 patch.object(evaluate,"evaluate_programs",side_effect=failure if failure else lambda *a,**k:result):
                builder.return_value.initial.return_value=dict(program_id="p")
                args=["--task-file",str(taskfile),"--replay-code",str(code),"--instance-ids","25","--output-dir",str(root/"out")]
                if failure:
                    with self.assertRaises(type(failure)):evaluate.main(args)
                else:
                    with patch("robolab.eval.benchmark_results.single_task_document",return_value={}):evaluate.main(args)
            self.assertEqual(order,["native","mps"])


class IdentityAndOwnership(unittest.TestCase):
    def test_every_bundle_admission_precedes_a_cache_hit(self):
        for mutation in ('entry','registry','files','hashes','pid','symlink','helper','escape','missing-dependency'):
            with self.subTest(mutation=mutation):
                root=work();bundle=sealed_bundle(root)
                if mutation=='entry':Path(bundle['code']).unlink();Path(bundle['code']).write_text('other')
                elif mutation=='registry':bundle=deepcopy(bundle);bundle['registry']['api']['new']='bad'
                elif mutation=='files':bundle=dict(bundle,files={k:v for k,v in bundle['files'].items() if k!='runtime.py'})
                elif mutation=='hashes':bundle=dict(bundle,hashes=dict(bundle['hashes'],extra='fake'))
                elif mutation=='pid':bundle=dict(bundle,program_id='other')
                elif mutation=='symlink':
                    path=Path(bundle['code']);path.unlink();path.symlink_to(bundle['files']['code.py'])
                elif mutation=='helper':
                    p=Path(bundle['files']['runtime.py']);p.unlink();p.write_text('changed helper')
                elif mutation=='escape':bundle=dict(bundle,files=dict(bundle['files'],**{'code.py':bundle['code']}))
                else:
                    bundle=Builder(root,None,dict(dependency_lock_hash='fixture-lock')).seal(
                        {'code.py':'pass','tool_requirements.json':'{"aliases":[]}', 'tool_v.py':'def run(x):return x','prepare_v.py':'def prepare_inputs(x):return x'},
                        dict(tools={'v':dict(module='tool_v',dependencies=['missing'])},aliases={},api={},sites=[]))
                cache=ExecutionCache(root/'cache',run_trial=MagicMock())
                with patch.object(cache,'_lookup') as lookup:
                    with self.assertRaises((RuntimeError,OSError)):cache.ensure(bundle,{})
                    lookup.assert_not_called();cache.run_trial.assert_not_called()

    def test_verified_entry_bytes_are_the_only_publication_input(self):
        from policies.ours.tool_pool.robot_job import prepare_program
        root=work();bundle=sealed_bundle(root,'original=1\n')
        verified,data=Builder.verify(bundle,contents=True)
        Path(bundle['code']).unlink();Path(bundle['code']).write_text('replacement=2\n')
        submitted,*_=prepare_program(verified,root/'trial','execution',data)
        self.assertEqual(submitted.read_bytes(),b'original=1\n')
        with self.assertRaises(RuntimeError):Builder.verify(bundle)

    def test_existing_final_report_does_not_bypass_bundle_admission(self):
        from policies.ours.tool_pool.services import TaskServices
        root=work();bundle=sealed_bundle(root);service=TaskServices.__new__(TaskServices);service.root=root
        publish(root/'final/report.json',dict(status='complete'))
        self.assertEqual(service.evaluate_frozen(bundle,None,{}),dict(status='complete'))
        Path(bundle['code']).unlink();Path(bundle['code']).write_text('changed')
        with self.assertRaisesRegex(RuntimeError,'entry changed'):service.evaluate_frozen(bundle,None,{})

    def test_pending_execution_keeps_original_source_when_current_view_changes(self):
        root=work();one=sealed_bundle(root)
        two=Builder(root,None,dict(dependency_lock_hash='fixture-lock')).seal({'code.py':'pass\n','tool_requirements.json':'{"aliases":[]}'},
            dict(tools={},aliases={},api={},sites=[],study='another research view'))
        self.assertNotEqual(one['program_hash'],two['program_hash'])
        m=dict.fromkeys(EXECUTION_FIELDS,'fixture')|dict(task_id='task',seed=1)
        attempt=root/'executions'/execution_key(m)/'attempts/0'
        original=stopped_attempt(root,attempt,one,m,0)
        def native(bundle,manifest,directory,sequence):
            return dict(execution_id=original['execution_id'],execution_key=execution_key(m),original_execution_manifest=m,
                task_id='task',seed_id=1,source_program_hash=one['program_hash'],attempt_sequence=sequence,
                trusted_terminal=True,terminal_label='F')
        cache=ExecutionCache(root,run_trial=native,trace_verifier=lambda r:True)
        record,_=cache.ensure(two,m)
        self.assertEqual(record['source_program_hash'],one['program_hash'])
        self.assertEqual(cache.ensure(two,m)[1],[])

    def test_replay_descriptor_binds_declared_path_before_manifest_or_gpu(self):
        from policies.ours_family import evaluate
        root=work();bundle=sealed_bundle(root);declared=Path(bundle['code'])
        requested=declared.parent/'requested.py';requested.write_bytes(declared.read_bytes())
        task=root/'task.yaml';task.write_text('fixture')
        cfg=dict(selected_tasks=[dict(task_file=str(task))])
        for resume in (False,True):
            with patch.object(evaluate,'resolve',return_value=cfg),patch.object(evaluate,'make_task_manifest') as manifest,patch.object(evaluate,'MpsPool') as mps:
                args=['--task-file',str(task),'--replay-code',str(requested),'--instance-ids','25','--output-dir',str(root/'result')]
                if resume:args+=['--resume']
                with self.assertRaisesRegex(ValueError,'requested=.*descriptor=.*declared='):evaluate.main(args)
                manifest.assert_not_called();mps.assert_not_called()

    def test_process_inspection_unknown_never_becomes_exit(self):
        pid=os.getpid();real=Path.read_text
        def denied(path,*args,**kwargs):
            if str(path)==f'/proc/{pid}/stat':raise PermissionError('fault injected')
            return real(path,*args,**kwargs)
        with patch.object(Path,'read_text',denied):
            with self.assertRaises(process_job.ProcessInspectionError):process_job._process_identity(pid)
        self.assertIsNone(process_job._process_identity(999999999))
        with patch.object(Path,'iterdir',side_effect=PermissionError('children denied')):
            with self.assertRaises(process_job.ProcessInspectionError):process_job._descendants(pid)
        for state in (dict(state='unknown'),dict(state='terminal',result=dict(process_tree_stopped=False)),
                      dict(state='terminal',result=dict(process_tree_stopped=True))):
            with self.assertRaises(RuntimeError):confirm_original_stop(state)
        good=dict(state='terminal',result=dict(job_id='original',process_tree_stopped=True,stop_scope='subreaper_owned_descendants_v2'))
        confirm_original_stop(good,binding=dict(job_id='original'))
        with self.assertRaises(RuntimeError):confirm_original_stop(good,binding=dict(job_id='other'))

    def test_proc_esrch_requires_pid_disappearance_and_preserves_live_unknown(self):
        read=Path.read_text
        for pid,gone in ((999999999,True),(os.getpid(),False)):
            def lookup_error(path,*args,**kwargs):
                if str(path)==f'/proc/{pid}/stat':raise ProcessLookupError(3,'No such process')
                return read(path,*args,**kwargs)
            with self.subTest(pid_gone=gone),patch.object(Path,'read_text',lookup_error):
                if gone:self.assertIsNone(process_job._process_identity(pid))
                else:
                    with self.assertRaises(process_job.ProcessInspectionError):process_job._process_identity(pid)

    def test_empty_proc_sample_is_not_proof_while_subreaper_still_owns_children(self):
        clock=iter(range(0,1000,2))
        with patch.object(process_job,'_descendants',return_value=set()),patch.object(process_job.os,'waitpid',return_value=(0,0)), \
             patch.object(process_job.time,'monotonic',side_effect=lambda:next(clock)),patch.object(process_job.time,'sleep'):
            self.assertFalse(process_job._stop_tree())
        with patch.object(process_job,'_descendants',return_value=set()),patch.object(process_job.os,'waitpid',side_effect=ChildProcessError):
            self.assertTrue(process_job._stop_tree())

    def test_bound_whole_job_stop_allows_one_retry_without_rewriting_unknown(self):
        root=work();bundle=sealed_bundle(root);m=dict.fromkeys(EXECUTION_FIELDS,'fixture')|dict(task_id='task',seed=1)
        calls=[]
        def run(b,manifest,directory,sequence):
            calls.append(sequence)
            extra=stopped_attempt(root,directory,b,manifest,sequence)
            return dict(extra,execution_key=execution_key(manifest),original_execution_manifest=manifest,
                attempt_sequence=sequence,task_id='task',seed_id=1,source_program_hash=b['program_hash'],
                terminal_label='UNKNOWN' if sequence==0 else 'F',trusted_terminal=bool(sequence),process_tree_stopped=True)
        cache=ExecutionCache(root,run_trial=run,trace_verifier=lambda r:True)
        with self.assertRaises(RuntimeError):cache.ensure(bundle,m)
        original=root/'executions'/execution_key(m)/'attempts/0/record.json';data=original.read_bytes()
        cache.resume=True
        result,_=cache.ensure(bundle,m);self.assertEqual(result['terminal_label'],'F')
        cache.ensure(bundle,m);self.assertEqual(calls,[0,1]);self.assertEqual(original.read_bytes(),data)

    def test_mps_all_owned_services_attempted_and_primary_error_preserved(self):
        root=work();pool=cuda_mps.MpsPool.__new__(cuda_mps.MpsPool)
        pool._owned=[];pool.records={};pool._atexit_close=lambda:None
        for n in range(2):
            record=dict(gpu=n,log=str(root/str(n)),pipe=str(root/f'pipe{n}'))
            pool._owned.append((record,MagicMock(),root/f'owner{n}'))
        tried=[]
        def stop(record,**kwargs):tried.append(record['gpu']);raise RuntimeError('cannot stop')
        with patch.object(cuda_mps,'_stop_service',side_effect=stop),patch.object(cuda_mps,'quarantine_mps'),patch.object(cuda_mps,'_service_lock'),patch.object(cuda_mps,'_event'):
            with self.assertRaises(cuda_mps.MpsClientTerminationError):pool.close()
        self.assertEqual(tried,[1,0]);self.assertEqual(len(pool._owned),2)
        with self.assertRaisesRegex(ValueError,'business') as caught:
            with cuda_mps.cleanup_on_exit(lambda:(_ for _ in ()).throw(RuntimeError('cleanup'))):
                raise ValueError('business')
        self.assertIn('cleanup',str(caught.exception.__notes__))
