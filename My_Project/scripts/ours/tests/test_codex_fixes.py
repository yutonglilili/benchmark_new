"""Codex/Ours contract regressions. No provider requests or simulator startup."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

import yaml
from test_tool_pool import work, PYTHON, sealed_bundle, trace_row
from policies.ours.tool_pool.storage import encode, identity, publish, read_json

PROJECT = Path(__file__).resolve().parents[3]


class CodexConfiguration(unittest.TestCase):
    def test_codex_uses_original_gnu_ls_for_chained_namespace_commands(self):
        from robolab.benchmark.model_runtime import backend_environment
        from robolab.benchmark.readonly_evidence import bind_task_tmp
        from robolab.benchmark.workspace_tools import _dispatch_tool
        root=work();workspace=root/'workspace';workspace.mkdir()
        (workspace/'inputs').mkdir();(workspace/'outputs').mkdir()
        bind_task_tmp(workspace,root/'scratch')
        with patch.dict(os.environ,backend_environment(dict(provider='codex_cli'),{})):
            result=json.loads(_dispatch_tool(workspace,'bash',dict(command='ls -d inputs && echo after-ls')))
        self.assertEqual(result['returncode'],0,result)
        self.assertEqual(result['stdout'],'inputs\nafter-ls\n')

    def test_shared_gnu_bytes_enter_stage_runtime_identity(self):
        from robolab.benchmark.model_runtime import NATIVE_LS
        from policies.ours.tool_pool.agent import stage_runtime_revision
        before=stage_runtime_revision(dict(provider='codex_cli'));read=Path.read_bytes
        def changed(path,*args,**kwargs):
            data=read(path,*args,**kwargs)
            return data+b'changed' if path==PROJECT/NATIVE_LS else data
        with patch.object(Path,'read_bytes',changed):
            after=stage_runtime_revision(dict(provider='codex_cli'))
        self.assertNotEqual(before,after)

    def test_default_resources_and_model_precedence(self):
        from robolab.benchmark.model_runtime import resolve_model
        default=yaml.safe_load((PROJECT/"configs/benchmark/default.yaml").read_text())
        ours=yaml.safe_load((PROJECT/"configs/benchmark/ours_default.yaml").read_text())
        for field in ("tasks","runtime","services","deployment"):
            self.assertEqual(ours[field],default[field])
        self.assertNotIn("capx",ours);self.assertNotIn("aspire",ours)
        model=resolve_model(ours["model"])
        self.assertEqual(model["provider"],"codex_cli")
        self.assertEqual(model["endpoints"],["https://api.deepseek.com"])
        self.assertEqual(model["time_budget"],dict(stage_seconds=3000))
        self.assertEqual(model["context_window"],131072)
        chosen=resolve_model(dict(profile="codex_deepseek",overrides={"codex_deepseek":{"temperature":.1},"harness_qwen":{"temperature":.9}},temperature=.2))
        self.assertEqual(chosen["temperature"],.2)
        node=yaml.safe_load((PROJECT/"configs/benchmark/ours24_single_skill_fix_node4.yaml").read_text())
        self.assertEqual(node["model"],dict(profile="codex_deepseek"))
        self.assertEqual(node["services"]["sam3"],"http://127.0.0.1:8114")

    def test_cli_default_explicit_and_status(self):
        from scripts import benchmark
        for architecture,expected in (("ours","ours_default.yaml"),("aspire","default.yaml"),("capx","default.yaml")):
            with patch.object(benchmark,"resolve",return_value={}) as resolve,patch("sys.stdout",io.StringIO()):
                self.assertEqual(benchmark.main(["plan","--architecture",architecture]),0)
                self.assertEqual(resolve.call_args.args[0].name,expected)
        explicit=work()/"explicit.yaml"
        with patch.object(benchmark,"resolve",return_value={}) as resolve,patch("sys.stdout",io.StringIO()):
            benchmark.main(["plan","--architecture","ours","--config",str(explicit)])
            self.assertEqual(resolve.call_args.args[0],explicit)
        with patch.object(benchmark,"resolve") as resolve,patch.object(benchmark,"run_status",return_value={}),patch("sys.stdout",io.StringIO()):
            benchmark.main(["status","--output",str(work())]);resolve.assert_not_called()

    def test_codex_resolve_environment_and_cleanup_without_harness_installed(self):
        from robolab.benchmark.unified import resolve,environment
        from robolab.benchmark.model_runtime import close_model_runtimes
        original=Path.read_bytes
        def guarded(path,*args,**kwargs):
            name=str(path)
            shared_gnu = name in {str(PROJECT / path) for path in ("configs/harness/native/coreutils/ls", "configs/harness/native/coreutils/manifest.json")}
            if not shared_gnu and any(token in name for token in ("configs/harness/","configs/qwen/","node_modules/","deepseek_harness_agent.py","harness_native_tools.py")):
                raise AssertionError("unselected backend accessed: "+name)
            return original(path,*args,**kwargs)
        with patch.object(Path,"read_bytes",guarded):
            cfg=resolve(PROJECT/"configs/benchmark/ours_default.yaml","ours")
            cfg["deployment"].pop("dsh")
            env=environment(cfg,work())
        self.assertEqual(env["ROBOLAB_NATIVE_LS"],str(PROJECT/"configs/harness/native/coreutils/ls"))
        self.assertNotIn("/usr/bin/ls",cfg["source_sha256"])
        self.assertIn("configs/harness/native/coreutils/ls",cfg["source_sha256"])
        self.assertIn("DSH_MODEL_POOL_NAME",env)
        self.assertIn("robolab/benchmark/harness_model_pool.py",cfg["source_sha256"])
        self.assertNotIn("robolab/benchmark/deepseek_harness_agent.py",cfg["source_sha256"])
        codex=MagicMock();harness=MagicMock()
        with patch.dict(sys.modules,{"robolab.benchmark.codex_cli_agent":codex,"robolab.benchmark.deepseek_harness_agent":harness}):
            close_model_runtimes(cfg["model"])
        codex.close_codex_cli_sessions.assert_called_once();harness.close_harness_children.assert_not_called()

    def test_missing_selected_source_fails_and_preflight_only_checks_codex(self):
        from robolab.benchmark.unified import resolve
        from robolab.benchmark.model_runtime import check_model_runtime
        original=Path.read_bytes
        def missing(path,*args,**kwargs):
            if str(path).endswith("robolab/benchmark/codex_runtime.py"):raise FileNotFoundError(path)
            return original(path,*args,**kwargs)
        with patch.object(Path,"read_bytes",missing):
            with self.assertRaises(FileNotFoundError):resolve(PROJECT/"configs/benchmark/ours_default.yaml","ours")
        with patch("robolab.benchmark.model_runtime.verified_codex",return_value=("codex","0.170.0")) as check:
            check_model_runtime(dict(provider="codex_cli",api_key_env="TEST_CODEX_KEY"),{"TEST_CODEX_KEY":"redacted"})
            check.assert_called_once()

    def test_old_stage_and_harness_provider_cannot_silently_resume(self):
        from policies.ours.tool_pool.agent import Stages
        workspace=batch_workspace({})
        stages=Stages(workspace.parents[5],{},30,None)
        with patch("policies.ours.tool_pool.agent.stage_runtime_revision",return_value="changed"),patch.object(stages.backend,"run") as model:
            with self.assertRaisesRegex(RuntimeError,"original runtime"):
                stages.run("outer_01/problems/p01/inner_01","A3",{})
            model.assert_not_called()
        from scripts.benchmark import validate_resume_config
        from robolab.benchmark.unified import resolve
        import copy
        current=resolve(PROJECT/"configs/benchmark/ours_default.yaml","ours")
        previous=copy.deepcopy(current);previous["model"]["provider"]="deepseek_harness"
        with self.assertRaisesRegex(RuntimeError,"new run"):validate_resume_config(previous,current)


class TrialOwnership(unittest.TestCase):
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
    monitor=Monitor(root/f'record_{number}',dict(registry=dict(sites=[])),lambda *args:None)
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
        monitor=Monitor(work(),dict(registry=dict(sites=[])),lambda *args:None)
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
        monitor=Monitor(work(),dict(registry=dict(sites=[])),lambda *args:None)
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
        self.assertTrue(receipt['process_tree_stopped']);self.assertEqual(waits,[100.,50.])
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


def batch_workspace(candidates, *, tools=None, pool=None, values=None, critic=None):
    candidates=dict(candidates)
    while len(candidates)<3:
        candidates[f"extra_{len(candidates)}"] = 'def run(x): return {"score":0}\n'
    from policies.ours.tool_pool.agent import Stages
    from policies.ours.tool_pool.pool import Pool
    from policies.ours.tool_pool.services import TaskServices
    from policies.ours.tool_pool.delivery import normalize_critic
    from policies.ours.tool_pool.reference_bindings import reference_catalog
    from policies.ours.tool_pool.views import evidence_ref,mount_ref
    from policies.ours.runtime import encode as public_encode
    root=work();pool=pool or Pool(root/"ours/library",[])
    service=TaskServices.__new__(TaskServices);service.pool=pool;service.manifest=dict(public_api=[])
    material={};catalog=TaskServices.describe(service,tools or {},material)
    packet=dict(formal_tools=catalog,dependency_graph_file="details/dependency_graph.json",cases=[],
                critic=normalize_critic({},reference_catalog(),"perception"))
    code=critic or 'def evaluate(output,case,api): return {"score":output["score"],"ready":False}\ndef check_effect(event,api): return {"status":"unknown"}\n'
    packet["critic_code_ref"]=evidence_ref(pool.root/"objects",code,"py");mount_ref(pool.root/"objects",material,packet["critic_code_ref"])
    for n,(seed,value) in enumerate(values or [(1,1)],1):
        record=dict(seed=seed,case_id=f"case{n}",execution_id="e",capture_id=str(n))
        for field,data in (("inputs",dict(value=value)),("context",{}),("references",{})):
            ref=evidence_ref(pool.root/"objects",public_encode(data) if field!="references" else data)
            record[field+"_ref"]=ref;mount_ref(pool.root/"objects",material,ref)
        file=f"cases/case{n}.json";material[file]=encode(record)
        packet["cases"].append(dict(case_ref=f"case_{n:02d}",case_id=record["case_id"],file=file,seed=seed))
    stages=Stages(root/"ours/tasks/fixture",{},30,None);saved=[]
    def backend(job,*,workspace,**kwargs):
        submission=workspace/"outputs/submission"
        (submission/"submit.json").write_text(json.dumps(dict(candidates=list(candidates))))
        for name,source in candidates.items():
            folder=submission/name;folder.mkdir();(folder/"tool.py").write_text(source);(folder/"card.json").write_text('{}')
        saved.append(workspace)
        return dict(process_stop_cause="returned",process_tree_stopped=True)
    with patch.object(stages.backend,"run",side_effect=backend):stages.run("outer_01/problems/p01/inner_01","A3",packet,material)
    return saved[0]


def run_batch_cli(workspace, name, *extra):
    result=subprocess.run([PYTHON,"-B","inputs/self_test.py","A3","outputs/submission","--cases","all",
                           "--out","outputs/self_test/"+name,*extra],cwd=workspace,capture_output=True,text=True,timeout=40)
    (workspace/"outputs"/(name+".stdout")).write_text(result.stdout)
    (workspace/"outputs"/(name+".stderr")).write_text(result.stderr)
    if not result.stdout:raise AssertionError(result.stderr)
    return result,json.loads(result.stdout.splitlines()[-1])


class DependencyAndScoring(unittest.TestCase):
    def test_deferred_a12_needs_no_critic_and_timer_state_is_restored(self):
        workspace=batch_workspace({})
        (workspace/"outputs/submission/target.json").write_text('{"defer":true}')
        result=subprocess.run([PYTHON,"-B","inputs/self_test.py","A12","outputs/submission","--out","outputs/self_test/defer"],
                              cwd=workspace,capture_output=True,text=True,timeout=10)
        self.assertNotEqual(result.returncode,0)
        self.assertIn("requires --problem-id",result.stderr)
        probe='''import signal,sys
sys.path.insert(0,'inputs')
from self_test import install_stop_handlers,restore_stop_handlers
handler=lambda *args: None
signal.signal(signal.SIGALRM,handler)
signal.setitimer(signal.ITIMER_REAL,20)
try:
    try:install_stop_handlers(-1,handler)
    except ValueError:pass
    else:raise AssertionError('accepted nonpositive timeout')
    assert signal.getsignal(signal.SIGALRM) is handler
    saved=install_stop_handlers(1,lambda *args: None)
    restore_stop_handlers(saved)
    assert signal.getsignal(signal.SIGALRM) is handler
    assert 10<signal.getitimer(signal.ITIMER_REAL)[0]<=20
finally:signal.setitimer(signal.ITIMER_REAL,0)
'''
        result=subprocess.run([PYTHON,"-B","-c",probe],cwd=workspace,capture_output=True,text=True,timeout=10)
        (workspace/"outputs/timer.stderr").write_text(result.stderr)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_independent_import_error_deep_traceback_and_fixed_file_corruption(self):
        candidates={"bad_import":"import missing_candidate_module\ndef run(x): return {}\n",
                    "deep":'def level6(): raise RuntimeError("actual deepest failure")\n'+
                        ''.join(f'def level{i}(): return level{i+1}()\n' for i in range(5,0,-1))+
                        'def run(x): return level1()\n',
                    "good":'def run(x): return {"score":0}\n'}
        workspace=batch_workspace(candidates)
        result,summary=run_batch_cli(workspace,"deep")
        self.assertEqual(result.returncode,1);self.assertEqual(summary["state"],"complete")
        self.assertTrue(summary["candidates"][2]["valid"]);self.assertEqual(summary["candidates"][2]["score_q"],0)
        from policies.ours.runtime import restore_public
        detail=next(restore_public(read_json(r["detail_file"])) for r in read_json(workspace/"outputs/self_test/deep/index.json")["records"]
                    if r.get("candidate")=="deep" and r["status"]=="error")
        self.assertIn("level6",detail["call_response"]["traceback"])
        self.assertIn("actual deepest failure",detail["call_response"]["traceback"])
        self.assertEqual(detail["case_ref"],"case_01")
        case=read_json(workspace/"inputs/cases/case1.json")
        path=workspace/"inputs"/case["inputs_ref"]["file"];path.unlink();path.write_text('{}')
        result,summary=run_batch_cli(workspace,"corrupted_case")
        self.assertEqual(summary["state"],"incomplete")
        self.assertTrue(all(c["score_q"] is None for c in summary["candidates"]))

    def test_interrupted_batch_keeps_partial_rows_without_comparable_total(self):
        workspace=batch_workspace({"one":'def run(x):\n import time\n if x["value"]==2: time.sleep(10)\n return {"score":1}\n'},values=[(1,1),(2,2)])
        out=workspace/"outputs/self_test/cancel"
        child=subprocess.Popen([PYTHON,"-B","inputs/self_test.py","A3","outputs/submission","--cases","all","--out","outputs/self_test/cancel"],
                               cwd=workspace,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        import signal
        try:
            until=time.monotonic()+15
            while time.monotonic()<until:
                if (out/"summary.json").exists():
                    current=read_json(out/"summary.json")
                    if current["ready_false"]==1 and (current.get("active_check") or {}).get("case_ref")=="case_02":break
                time.sleep(.03)
            else:self.fail("second case never became active")
            child.send_signal(signal.SIGINT)
            stdout,stderr=child.communicate(timeout=10)
        finally:
            if child.poll() is None:child.kill();child.wait()
        (workspace/"outputs/cancel.stdout").write_text(stdout);(workspace/"outputs/cancel.stderr").write_text(stderr)
        summary=json.loads(stdout.splitlines()[-1]);candidate=summary["candidates"][0]
        self.assertEqual(summary["state"],"interrupted");self.assertEqual(child.returncode,1)
        self.assertEqual(candidate["executed_cases"],1);self.assertIsNone(candidate["score_q"])
        self.assertFalse(candidate["formal_comparable"]);self.assertEqual(summary["counts"]["interrupted"],1)

    def test_pool_replace_keeps_hidden_closure_without_direct_selection(self):
        from policies.ours.tool_pool.pool import Pool
        from policies.ours.tool_pool.services import TaskServices
        from policies.ours.tool_pool.dependency_core import tool_dependencies
        from policies.ours.tool_pool.sandbox import IsolatedCalls
        root=work();pool=Pool(root/"library",[])
        contract=dict(primary_Q="perception",Q=["perception"],primary_goal_ids=[],local_goals=[])
        a=pool.store_tool(dict(code='def run(x): return {"score":2}\n',prepare='def prepare_inputs(c): return {}',contract=contract,public_dependencies=[]),{})
        b=pool.store_tool(dict(code=f'from tool_{a} import run as previous\ndef run(x): return previous(x)\n',prepare='def prepare_inputs(c): return {}',contract=contract,public_dependencies=[a]),{})
        first=pool.transaction(pool.initial,{a:dict(evaluation="a")},dict(add=["a"]),"wave1","stats",selections={"a":a},eligibility={a:dict(version=a,wave_id="wave1",actual_calls=1,primary_effects={"pass":1},eligible=True)})
        second=pool.transaction(first,{b:dict(evaluation="b")},dict(replace=[dict(old=["a"],new=["b"])]),"wave2","stats",selections={"a":a,"b":b},eligibility={b:dict(version=b,wave_id="wave2",actual_calls=1,primary_effects={"pass":1},eligible=True)})
        self.assertNotIn(a,pool.load(second)["tools"])
        workspace=batch_workspace({"bad":"this is (", "good":"from tool_pool_tool_01 import run as previous\ndef run(x): return previous(x)\n"},tools={b:dict(evaluation="b")},pool=pool)
        result,summary=run_batch_cli(workspace,"replacement")
        self.assertEqual(result.returncode,1);self.assertEqual(summary["state"],"complete")
        good=summary["candidates"][1];self.assertEqual(good["score_q"],2000000)
        self.assertTrue(good["valid"])
        with self.assertRaisesRegex(ValueError,"unauthorized"):
            tool_dependencies(f'from tool_{a} import run', {b:{}},{"pool_tool_01":b})
        service=SimpleNamespace(pool=pool,manifest=dict(public_api=[]))
        code,deps=tool_dependencies('from tool_pool_tool_01 import run',{b:{}},{"pool_tool_01":b})
        response=IsolatedCalls(root/"formal",python=PYTHON).execute("tool",code,dict(inputs={}),TaskServices.dependency_files(service,deps))
        from policies.ours.runtime import restore_public
        self.assertEqual(restore_public(response["output"])["score"],good["score"])
        # The frozen graph includes the replaced A; removing it is a package fault.
        index=workspace/"inputs/details/dependency_graph.json";graph=read_json(index);graph.pop(a);index.unlink();index.write_text(json.dumps(graph))
        result,summary=run_batch_cli(workspace,"broken_graph")
        self.assertEqual(summary["state"],"incomplete");self.assertEqual(result.returncode,1)
        self.assertIn("DependencyError",summary["error_types"])

    def test_seed_equal_weight_and_partial_all_error_validity(self):
        from policies.ours.tool_pool.records import aggregate
        candidates={"A":'def run(x): return {"score":x["value"]}\n',"B":'def run(x): return {"score":3}\n'}
        values=[(1,0)]*4+[(2,10)]
        workspace=batch_workspace(candidates,values=values)
        result,summary=run_batch_cli(workspace,"scores")
        self.assertEqual(result.returncode,0,result.stderr)
        a,b=summary["candidates"][:2];self.assertEqual((a["score"],b["score"]),(5,3))
        self.assertEqual(a["score_q"],aggregate([dict(seed=seed,score=value) for seed,value in values]))
        self.assertEqual(summary["ready_false"],15)
        result,summary=run_batch_cli(workspace,"subset","--cases","case_01")
        self.assertFalse(summary["candidates"][0]["formal_comparable"])
        workspace=batch_workspace({"partial":'def run(x):\n if x["value"]==0: raise ValueError("case error")\n return {"score":10}\n',
                                   "all_error":'def run(x): raise RuntimeError("all error")\n'},values=values)
        result,summary=run_batch_cli(workspace,"errors")
        self.assertEqual(summary["state"],"complete");self.assertEqual(result.returncode,1)
        a,b=summary["candidates"][:2];self.assertEqual(a["score"],5);self.assertTrue(a["valid"])
        self.assertFalse(b["valid"]);self.assertIsNone(b["score_q"])

    def test_setup_timeout_and_unfinished_json_never_claim_success(self):
        workspace=batch_workspace({"one":'def run(x): return {"score":1}\n'},critic='import time\ntime.sleep(5)\ndef evaluate(o,c,a): return {"score":1}\ndef check_effect(e,a): return {"status":"unknown"}\n')
        result,summary=run_batch_cli(workspace,"import_timeout","--timeout-seconds","0.2")
        self.assertEqual(result.returncode,1);self.assertEqual(summary["state"],"timeout")
        self.assertTrue(summary["counts"]["not_run"]);self.assertIsNone(summary["candidates"][0]["score_q"])
        result,summary=run_batch_cli(workspace,"bad_timeout","--timeout-seconds","-1")
        self.assertEqual(summary["state"],"incomplete");self.assertIn("ValueError",summary["error_types"])
        self.assertIsNone(summary["planned_checks"])
        submit=workspace/"outputs/submission/submit.json";submit.write_text('{bad')
        result,summary=run_batch_cli(workspace,"bad_setup")
        self.assertEqual(summary["state"],"incomplete");self.assertEqual(summary["counts"]["error"],1)


class StructuralAndSummary(unittest.TestCase):
    def test_references_duplicate_ids_and_default_contract(self):
        from policies.ours.tool_pool.delivery import normalize_critic
        from policies.ours.tool_pool.reference_bindings import reference_catalog
        catalog=reference_catalog()
        ref=dict(name="origin",profile="entity_origin",entity_binding="context.target_entity")
        for config in (dict(references=[ref,ref]),dict(effects=[dict(name="same"),dict(name="same")]),dict(effects=[dict(references=["missing"])])):
            with self.assertRaises(ValueError):normalize_critic(config,catalog,"perception")
        self.assertEqual(len(normalize_critic({},catalog,"perception")["effect_checkers"]),1)

    def test_operations_null_and_execution_views_and_conflicts(self):
        from policies.ours.tool_pool.preparation import draft
        from policies.ours.tool_pool.context_index import merge_contexts
        root=work();sub=root/"submission";sub.mkdir();(sub/"prepare_inputs.py").write_text('def prepare_inputs(c): return {}')
        values=[]
        for extra in ({},{"context_operations":None},{"context_operations":[]}):
            (sub/"target.json").write_text(json.dumps(dict(objective="same",**extra)));values.append(draft(sub,"stage","perception"))
        self.assertEqual(values[0],values[1]);self.assertEqual(values[1],values[2])
        (sub/"target.json").write_text('{"objective":"same","context_operations":"observe"}')
        with self.assertRaises(ValueError):draft(sub,"stage","perception")
        monitor=root/"monitor.json";publish(monitor,dict(contexts=[dict(capture_id="c",operation="observe",observation={})]))
        trace=root/"trace.json";publish(trace,dict(monitor_ref=str(monitor)))
        row=trace_row(trace,monitor,program="a");original=row["execution_record"]
        index=merge_contexts([dict(rows=[row,dict(row,program_id="b")])],root/"merged")
        self.assertEqual(len(index),1)
        other=root/"other_trace.json";publish(other,dict(monitor_ref=str(monitor),conflict=True))
        with self.assertRaisesRegex(RuntimeError,"conflicting"):
            merge_contexts([dict(rows=[row,dict(row,trace_ref=str(other),execution_record=dict(original,trace_ref=str(other)))])],root/"conflict")
        with self.assertRaisesRegex(RuntimeError,"conflicting"):
            merge_contexts([dict(rows=[row,dict(row,seed=2)])],root/"conflicting_seed")

    def test_same_names_preserve_epoch_contract_and_joint_counts(self):
        from policies.ours.tool_pool.summaries import tool_usage
        calls=[dict(invocation_id="one",version="a",status="returned"),dict(invocation_id="two",version="b",status="returned")]
        effects=[dict(effect_id=str(i),goal_id="goal_1",checker_id="goal_1",epoch_id=str(i),contract_hash=str(i),Q="motion",status="pass",subjects=[c["invocation_id"]]) for i,c in enumerate(calls)]
        joint=dict(effects[0],effect_id="joint",subjects=["one","two"])
        trial=dict(execution_id="e",program_id="p",seed=1,calls=calls,effects=[*effects,joint,joint])
        [usage]=tool_usage([dict(rows=[trial])],{"p":dict(registry=dict(tools={"a":{},"b":{}}))})
        self.assertEqual(len(usage["effect_checks"]),3)
        self.assertEqual(sum(v["count"] for v in usage["effect_checks"].values()),3)
        self.assertEqual({v["epoch_id"] for v in usage["effect_checks"].values()},{"0","1"})
