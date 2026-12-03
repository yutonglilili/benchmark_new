"""CPU-only lifecycle/recording checks; these are not Isaac validation."""
import json
import os
from pathlib import Path
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch, MagicMock

import numpy as np
from test_tool_pool import work, PYTHON, sealed_bundle, trace_row
from policies.ours.tool_pool.storage import identity, publish, read_json
from policies.ours.tool_pool.resident_slots import ResidentSlots, SLOT


def mock_finish(path, request, *, reusable=True):
    # Simulated executor boundary only; real interpreter stop tests live separately.
    receipt=dict(revision="ours-trial-ownership-v1",request_id=identity([str(path),request]),
        execution_id=request["execution_id"],seed=request["seed"],phase=request["phase"],
        program_hash=request["bundle"]["program_hash"],policy_tmp=request["policy_tmp"],
        process_tree_stopped=True,evidence_complete=True,execution_complete=reusable,reusable=reusable,processes=[])
    publish(path.parent/"monitor.json",dict(trial_finish=receipt))
    return receipt


class FakeJobs:
    def __init__(self):
        self.states={};self.services={};self.submissions=0;self.active=0;self.maximum=0
        self.trace=[];self.unsafe=False

    def submit(self,job,spec):
        self.submissions+=1;self.states[job]=dict(state="running")
        self.services[job]=Path(spec["argv"][-1]).parent

    def wait(self,job,**kwargs):
        if self.states[job]["state"]!="running":return self.states[job]
        root=self.services[job]
        if (root/"stop.json").exists():
            self.cancel(job);return self.states[job]
        if kwargs.get("observe_seconds") != .2:return self.states[job]
        requests=[p for p in (root/"requests").glob("*.json") if not (root/"completed"/p.name).exists()]
        for file in requests:
            entry=read_json(file);request_path=Path(entry["request"]);request=read_json(request_path)
            self.active+=1;self.maximum=max(self.maximum,self.active);time.sleep(.01)
            self.trace.append((request["seed"],request["phase"],request["execution_id"]))
            reusable=request.get("ordinary_failure",True)
            finish=mock_finish(request_path,request,reusable=reusable)
            publish(request_path.parent/"native-response.json",dict(trial=dict(status="complete"),task_tmp=request["policy_tmp"],resident_request_id=entry["identity"],trial_finish=finish))
            publish(root/"completed"/file.name,dict(identity=entry["identity"],reusable=reusable,trial_finish=finish))
            self.active-=1
        return self.states[job]

    def cancel(self,job):
        self.states[job]=dict(state="terminal",result=dict(job_id=job,stop_scope="subreaper_owned_descendants_v2",process_tree_stopped=not self.unsafe,process_stop_cause="cancelled"))


class ResidentProtocol(unittest.TestCase):
    def test_inflight_cancel_retires_resident_before_executor_pool_join(self):
        from robolab.benchmark.aspire_execution import ResidentReplayExecutor
        from robolab.benchmark.cuda_mps import MpsClientTerminationError
        for cleanup_error in (None,MpsClientTerminationError('retirement not confirmed')):
            with self.subTest(cleanup_error=cleanup_error):
                event=threading.Event();resident=ResidentReplayExecutor(cwd=work(),task_tmp=work(),cancel_event=event)
                process=MagicMock();process.pid=12345;process.poll.return_value=None
                def start():event.set();return process
                def response(_fd,_size):
                    request=json.loads(process.stdin.write.call_args.args[0])
                    return ('__ROBOLAB_PERSISTENT_RESULT__='+json.dumps(dict(request_id=request['request_id'],
                        status='failed',returncode=1,fatal=True,error='KeyboardInterrupt: cancelled'))+'\n').encode()
                with patch.object(resident,'_start',side_effect=start),patch.object(resident,'close',side_effect=cleanup_error) as close,patch('robolab.benchmark.aspire_execution.selectors.DefaultSelector') as selector,patch('robolab.benchmark.aspire_execution.os.read',side_effect=response):
                    with self.assertRaises(MpsClientTerminationError if cleanup_error else InterruptedError):
                        resident.run(['fixture'],log=MagicMock(),timeout_seconds=300)
                close.assert_called_once_with(force=False)
                import signal
                process.send_signal.assert_called_once_with(signal.SIGINT)
                selector.return_value.select.assert_called_once()
                selector.return_value.close.assert_called_once()

    def test_original_finalized_trial_can_be_rebuilt_while_service_retirement_is_unconfirmed(self):
        root,jobs,slots=self.setup();path=self.request(root,1)
        first=slots.dispatch(path,{})
        jobs.unsafe=True;jobs.cancel(first['resident_job'])
        replay=slots.dispatch(path,{})
        self.assertTrue(replay['result']['process_tree_stopped'])
        self.assertFalse(replay['result']['service_process_tree_stopped'])
        self.assertEqual(len(jobs.trace),1)
        with self.assertRaisesRegex(RuntimeError,'stop unconfirmed'):slots.dispatch(self.request(root,2),{})
        self.assertEqual(len(jobs.trace),1)

    def setup(self):
        root=work();jobs=FakeJobs()
        services=ResidentSlots(root/"workers",jobs,PYTHON,threading.Event())
        return root,jobs,services

    def request(self,root,seed,phase="ours_development",**extra):
        path=root/("trial_"+str(seed)+"_"+str(time.time_ns()))/"request.json"
        publish(path,dict(config=dict(runtime=dict(execution_seconds={"one":1})),task=dict(tier="one"),
                         gpu=0,seed=seed,phase=phase,experiment_root=str(root),execution_id=identity(str(path)),
                         bundle=dict(program_hash="program"),policy_tmp=str(path.parent/"policy-tmp"),**extra))
        return path

    def test_a_b_a_reuses_service_and_keeps_requests_and_phases_separate(self):
        root,jobs,services=self.setup();paths=[]
        for seed in (1,2,1):
            path=self.request(root,seed);paths.append(path)
            result=services.dispatch(path,{})
            self.assertTrue(result["result"]["process_tree_stopped"])
        self.assertEqual(jobs.submissions,1)
        self.assertEqual([r[0] for r in jobs.trace],[1,2,1])
        self.assertEqual(len({r[2] for r in jobs.trace}),3)
        self.assertEqual(len(list((root/"workers").glob("*/slot_*/generation_*/completed/*.json"))),3)
        # Reconnect to an already completed request never repeats the trial.
        services.dispatch(paths[0],{})
        self.assertEqual(len(jobs.trace),3)
        services.close()
        services.dispatch(self.request(root,13,"ours_validation"),{})
        services.close()
        services.dispatch(self.request(root,25,"ours_heldout"),{})
        services.close()
        self.assertEqual(jobs.submissions,3)
        self.assertEqual({r[1] for r in jobs.trace},{"ours_development","ours_validation","ours_heldout"})
        self.assertTrue(all(s["result"]["process_tree_stopped"] for s in jobs.states.values()))

    def test_same_slot_serializes_concurrent_requests(self):
        from concurrent.futures import ThreadPoolExecutor
        root,jobs,services=self.setup()
        paths=[self.request(root,s) for s in (1,2)]
        with ThreadPoolExecutor(2) as pool:
            results=list(pool.map(lambda p:services.dispatch(p,{}),paths))
        self.assertEqual(jobs.maximum,1)
        self.assertEqual(jobs.submissions,1)
        services.close()

    def test_infrastructure_retirement_and_unconfirmed_stop_blocks_retry(self):
        root,jobs,services=self.setup()
        path=self.request(root,1,ordinary_failure=False)
        first=services.dispatch(path,{})
        self.assertEqual(first["state"],"terminal")
        self.assertTrue(first["result"]["process_tree_stopped"])
        services.dispatch(self.request(root,2),{})
        self.assertEqual(jobs.submissions,2)
        jobs.unsafe=True
        job=list(jobs.states)[-1];jobs.cancel(job)
        with self.assertRaisesRegex(RuntimeError,"unconfirmed"):
            services.dispatch(self.request(root,3),{})
        self.assertEqual(jobs.submissions,2)

    def test_cancel_waits_for_retirement(self):
        root,jobs,services=self.setup()
        class CancelledJobs(FakeJobs):
            def wait(self,job,**kwargs):
                if kwargs.get("cancelled") and kwargs["cancelled"].is_set():self.cancel(job)
                return super().wait(job,**kwargs)
        services.jobs=jobs=CancelledJobs();services.cancelled.set()
        with self.assertRaises(InterruptedError):services.dispatch(self.request(root,1),{})
        self.assertEqual(jobs.submissions,0)
        services.cancelled.clear();path=self.request(root,1);services.dispatch(path,{})
        services.cancelled.set();result=services.dispatch(path,{})
        self.assertEqual(result["result"]["process_stop_cause"],"cancelled")
        self.assertTrue(result["result"]["process_tree_stopped"])
        self.assertEqual(len(jobs.trace),1)

    def test_trial_request_is_per_command_not_inherited_environment(self):
        from policies.ours_family.execution import OursTrialExecutor
        root=work();code=root/"submitted/code.py";code.parent.mkdir();code.write_text("pass")
        request=root/"request.json";request.write_text("{}")
        executor=OursTrialExecutor.__new__(OursTrialExecutor)
        executor.config=dict(runtime=dict(record_video=False))
        with patch("robolab.benchmark.aspire_execution.TrialExecutor._command",return_value=["base"]):
            command=executor._command(code,1,root/"base","ours_development",False)
        self.assertEqual(command[-2:],["--ours-trial-request",str(request)])
        self.assertNotIn("LYT_OURS_TRIAL_REQUEST",os.environ)
        from robolab.benchmark.aspire_execution import TrialExecutor
        self.assertEqual(TrialExecutor.resident_module,"policies.aspire_family.persistent_evaluate")
        from policies.ours import resident
        task=root/"task.yaml";task.write_text("fixture")
        service=root/"services.yaml";service.write_text("fixture")
        original_parser=resident.shared.parse_frozen_command
        original_evaluator=resident.shared.ResidentLift2Evaluator
        def parse_once():
            command=[PYTHON,"run_frozen_program.py","--task-file",str(task),"--replay-code",str(code),
                     "--instance-ids","1","--output-dir",str(root/"run"),"--service-config",str(service),
                     "--ours-trial-request",str(request)]
            args,passthrough=resident.shared.parse_frozen_command(command)
            self.assertEqual(args.ours_trial_request,str(request))
            self.assertNotIn("--ours-trial-request",passthrough)
            self.assertNotIn(str(request),resident.shared.fingerprint(args,passthrough))
            return 0
        with patch.object(resident.shared,"main",side_effect=parse_once):
            try:self.assertEqual(resident.main(),0)
            finally:
                resident.shared.parse_frozen_command=original_parser
                resident.shared.ResidentLift2Evaluator=original_evaluator

    def test_service_reuses_one_executor_but_prepares_each_trial_directory(self):
        from policies.ours.tool_pool.robot_job import serve
        root=work();service=root/"service";observed=[];created=[]
        config=dict(runtime=dict(execution_seconds={"one":1}))
        cfg=dict(config=config,task=dict(tier="one"),gpu=0,phase="ours_development",experiment_root=str(root))
        publish(service/"service.json",dict(cfg,job_id="worker"))
        code=root/"bundle/code.py";code.parent.mkdir();code.write_text("pass\n")
        runtime=code.parent/"runtime.py";runtime.write_text("# public\n")
        (code.parent/"workspace").mkdir()
        class Executor:
            evaluation_phases=frozenset({"ours_validation","ours_heldout"})
            def __init__(self,*args,**kwargs):
                self.task_tmp=kwargs["task_tmp"];self.cancelled=threading.Event();created.append(self)
            def evaluate(self,codes,seeds,output,phase):
                [submitted]=codes.values()
                context=read_json(submitted.with_name("code.py.context.json"))
                observed.append((seeds[0],submitted,context["working_directory"],self.task_tmp))
                request_path=submitted.parent.parent/"request.json"
                mock_finish(request_path,read_json(request_path))
                return dict(candidates=[dict(trials=[dict(status="complete",task_completed=False)])])
            def close(self):self.closed=True
        # One outstanding request at a time, as the real slot client enforces.
        def producer():
            for i,seed in enumerate((1,2,1)):
                directory=root/f"trial{i}";path=directory/"request.json"
                request=dict(cfg,seed=seed,execution_id=f"execution{i}",policy_tmp=str(directory/"policy-tmp"),bundle=sealed_bundle(root/f"program{i}",code.read_text()))
                publish(path,request);token=identity([str(path),request])
                publish(service/"requests"/(token+".json"),dict(request=str(path),identity=token))
                until=time.monotonic()+10
                while not (service/"completed"/(token+".json")).exists():
                    if time.monotonic()>until:return
                    time.sleep(.01)
            publish(service/"stop.json",dict(stop=True))
        with patch.dict(os.environ,{"LYT_NAVIGATION_MAP_CACHE_DIR":str(root/"navigation-cache")}), \
             patch("robolab.benchmark.storage.prepare_storage",side_effect=lambda env:{}), \
             patch("robolab.benchmark.unified.environment",return_value={}), \
             patch("policies.ours_family.execution.OursTrialExecutor",Executor), \
             patch("policies.ours.tool_pool.robot_job.signal.signal"):
            thread=threading.Thread(target=producer);thread.start()
            serve(service/"service.json");thread.join()
        self.assertEqual(len(created),1)
        self.assertTrue(created[0].closed)
        self.assertEqual([row[0] for row in observed],[1,2,1])
        self.assertEqual(len({row[1] for row in observed}),3)
        self.assertEqual(len({row[2] for row in observed}),3)
        self.assertEqual(len({row[3] for row in observed}),1)

    def test_service_cancellation_cannot_interrupt_existing_executor_close(self):
        import signal
        from policies.ours.tool_pool.robot_job import serve
        for cancel_during_trial in (False,True):
            with self.subTest(cancel_during_trial=cancel_during_trial):
                root=work();service=root/'service';handlers={};closed=[]
                cfg=dict(config={},task={},gpu=0,phase='ours_development',experiment_root=str(root))
                publish(service/'service.json',cfg)
                if cancel_during_trial:
                    path=root/'trial/request.json'
                    request=dict(cfg,seed=1,execution_id='fixture',policy_tmp=str(path.parent/'policy-tmp'),bundle=sealed_bundle(root/'program'))
                    publish(path,request);token=identity([str(path),request])
                    publish(service/'requests'/(token+'.json'),dict(request=str(path),identity=token))
                else:publish(service/'stop.json',dict(stop=True))
                class Executor:
                    def __init__(self,*args,**kwargs):self.cancelled=threading.Event()
                    def evaluate(self,*args):handlers[signal.SIGTERM](signal.SIGTERM,None)
                    def close(self):
                        for sig in (signal.SIGTERM,signal.SIGINT,signal.SIGTERM):handlers[sig](sig,None)
                        closed.append(self.cancelled.is_set())
                with patch.dict(os.environ,{'LYT_NAVIGATION_MAP_CACHE_DIR':str(root/'navigation-cache')}), \
                     patch('robolab.benchmark.storage.prepare_storage',return_value={}), \
                     patch('robolab.benchmark.unified.environment',return_value={}), \
                     patch('policies.ours_family.execution.OursTrialExecutor',Executor), \
                     patch('policies.ours.tool_pool.robot_job.signal.signal',side_effect=lambda sig,handler:handlers.__setitem__(sig,handler)):
                    if cancel_during_trial:
                        with self.assertRaises(KeyboardInterrupt):serve(service/'service.json')
                    else:serve(service/'service.json')
                self.assertEqual(closed,[True])


class RecordingIntegrity(unittest.TestCase):
    def test_monitor_stores_context_once_and_publishes_same_authorized_view(self):
        from policies.ours.tool_pool.monitor import Monitor, load_monitor
        from policies.ours.tool_pool.context_index import merge_contexts
        import hashlib
        root=work();monitor=Monitor(root,dict(registry=dict(sites=[])),lambda *args:None)
        monitor.contexts=[dict(capture_id="capture_1",operation="initial_observation",args=[],kwargs={},
                               observation={"values":[1,2,3]})]
        monitor.finish()
        sealed=read_json(root/"monitor.json")
        self.assertNotIn("contexts",sealed)
        self.assertEqual(load_monitor(root/"monitor.json")["contexts"],monitor.contexts)
        paths=[root/"monitor.json",*list((root/"context-index").glob("*"))]
        source=root/"trace.json"
        publish(source,dict(monitor_ref=str(root/"monitor.json"),
                            files={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}))
        index=merge_contexts([dict(rows=[trace_row(source,root/"monitor.json")])],root/"merged")
        [entry]=index
        self.assertEqual(index.load(entry)["context"],monitor.contexts[0])

    def test_lossless_arrays_stamp_dtype_shape_status_and_corruption(self):
        from test_a12_critic_self_test import fixture
        from policies.ours.inner.snapshot import SnapshotScene
        from policies.ours.tool_pool.views import snapshot
        root=work();source,sample=fixture(root)
        files=snapshot(source,"capture_1","execution")
        inputs=root/"workspace/inputs";inputs.mkdir(parents=True)
        for name,data in files.items():
            file=inputs/name;file.parent.mkdir(parents=True,exist_ok=True)
            file.write_bytes(data.read_bytes() if isinstance(data,Path) else data)
        facts=read_json(inputs/"snapshots/execution/capture_1/facts.json")
        facts["root"]=str(inputs/"snapshots/execution/capture_1")
        scene=SnapshotScene(facts,phase="after")
        reading=scene.get_visible_mask("item","cam")
        self.assertEqual(reading.data["mask"].shape,(2,3))
        self.assertEqual(reading.data["mask"].dtype,np.dtype(bool))
        self.assertEqual(reading.stamp,sample["stamp"])
        self.assertEqual(scene.available_queries()["queries"][0]["status"],"ok")
        q=next(q for q in facts["after"]["queries"] if q["method"]=="get_visible_mask")
        data=Path(facts["root"])/Path(q["manifest"]).parent/"arrays.npz"
        original=data.read_bytes();data.write_bytes(original[:-4]+b"bad!")
        with self.assertRaisesRegex(ValueError,"integrity"):
            scene.get_visible_mask("item","cam")

    def test_hash_dedup_does_not_hide_mutation(self):
        from policies.ours.tool_pool.checksums import FileDigests
        root=work();a=root/"a";b=root/"b";a.write_bytes(b"evidence");os.link(a,b)
        digests=FileDigests()
        with patch("hashlib.file_digest",wraps=__import__("hashlib").file_digest) as digest:
            values=digests.batch([a,b])
            self.assertEqual(values[str(a)],values[str(b)])
            self.assertEqual(digest.call_count,1)
        old=digests(a);b.write_bytes(b"modified")
        self.assertNotEqual(digests(a),old)

