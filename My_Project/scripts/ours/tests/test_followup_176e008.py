"""OURS-176e008-FOLLOWUP-v1: bounded CPU fixtures, never model/GPU dispatch."""
from contextlib import contextmanager
from copy import deepcopy
import hashlib
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import io
import json
from pathlib import Path
import subprocess
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_tool_pool import work,PYTHON,sealed_bundle
from policies.ours.tool_pool.storage import publish,read_json,identity,encode
from policies.ours.tool_pool.execution import ExecutionCache,EXECUTION_FIELDS,execution_key,NativeExecutionError
from policies.ours.tool_pool.native import NativeTrials,sha_file
from policies.ours.tool_pool.resident_slots import ResidentSlots
from policies.ours.tool_pool.agent import Stages
from policies.ours.tool_pool.services import TaskServices
from policies.ours.tool_pool.pool import Pool
from policies.ours.tool_pool.views import link_object
from robolab.benchmark.process_job import ProcessJobs,_fingerprint
from robolab.benchmark import codex_runtime as runtime


class ReceiptJobs(ProcessJobs):
    """Replace simulator service creation only; query reads actual frozen receipts."""
    def __init__(self,root,fault=None):
        super().__init__(root);self.services={};self.submissions=0;self.fault=fault
    def submit(self,job,spec):
        self.submissions+=1;self.services[job]=Path(spec['argv'][-1]).parent
        publish(self.directory(job)/'request.json',dict(job_id=job,request=spec))
    def query(self,job):
        return super().query(job) if (self.directory(job)/'result.json').exists() else dict(state='running')
    def wait(self,job,**kwargs):
        state=self.query(job)
        if state['state']!='running' or kwargs.get('observe_seconds')!=.2:return state
        service=self.services[job]
        for entry in (service/'requests').glob('*.json'):
            request_path=Path(read_json(entry)['request']);request=read_json(request_path)
            from test_resident_protocol import mock_finish
            finish=mock_finish(request_path,request)
            token=identity([str(request_path),request])
            if self.fault=='success':
                monitor=request_path.parent/'monitor.json';monitor.unlink();publish(monitor,dict(trial_finish=finish,calls=[]))
                native=request_path.parent/'raw.json'
                publish(native,dict(architectures=dict(ours=dict(protocols={request['phase']:dict(tasks=dict(task=dict(trials=[
                    dict(instance_id=request['seed'],executed_code_sha256=request['bundle']['hashes']['code.py'])])))}))))
                publish(request_path.parent/'native-response.json',dict(resident_request_id=token,trial_finish=finish,task_tmp=request['policy_tmp'],
                    trial=dict(status='complete',native_result=str(native),task_completed=False,started_at=1,execution_wall_seconds=.1,artifact_dir=str(request_path.parent/'raw'))))
                publish(service/'completed'/entry.name,dict(identity=token,reusable=True,trial_finish=finish))
                return self.cancel(job)
            publish(request_path.parent/'native-response.json',dict(resident_request_id=token,trial_finish=finish,
                task_tmp='wrong policy path',trial=dict(status='complete')))
            publish(service/'completed'/entry.name,dict(identity=token,reusable=True,trial_finish=finish))
        return state
    def cancel(self,job):
        spec=read_json(self.directory(job)/'request.json')
        terminal=dict(job_id=job,request_identity=_fingerprint(spec),stop_scope='subreaper_owned_descendants_v2',
            process_stop_cause='cancelled',process_tree_stopped=self.fault!='stop_false',error=None,process_owners=[])
        if self.fault=='job':terminal['job_id']='another job'
        if self.fault=='request':terminal['request_identity']='another request'
        publish(self.directory(job)/'result.json',terminal)
        return self.query(job)


class OriginalReceipts(unittest.TestCase):
    def fixture(self,fault=None):
        root=work();bundle=sealed_bundle(root);cfg=dict(deployment=dict(python=PYTHON));task=dict(task_id='task')
        native=NativeTrials(root,cfg,task,[0],cancelled=threading.Event())
        jobs=ReceiptJobs(root/'native-jobs',fault);native.jobs=jobs
        native.residents=ResidentSlots(root/'resident-workers',jobs,PYTHON,native.cancelled)
        manifest=dict.fromkeys(EXECUTION_FIELDS,'fixed')|dict(task_id='task',seed=1)
        subsequent=[]
        def run(b,m,directory,sequence):
            if sequence==0:return native.run(b,m,directory,sequence)
            subsequent.append(sequence)  # No GPU/native dispatch is permitted here.
            trace=directory/'trace.json';publish(trace,dict(complete=True,files={},tool_call_index=[]))
            return dict(execution_id='counted-followup',execution_key=execution_key(m),original_execution_manifest=m,
                source_program_hash=b['program_hash'],task_id='task',seed_id=1,attempt_sequence=sequence,
                terminal_label='F',trusted_terminal=True,trace_ref=str(trace),trace_checksum=sha_file(trace),tool_call_index=[])
        return root,bundle,manifest,ExecutionCache(root,run_trial=run),jobs,subsequent

    def test_raw_supervisor_identity_survives_actual_native_slot_cache_chain(self):
        for missing in (False,True):
            with self.subTest(missing_record=missing):
                root,bundle,m,cache,jobs,next_calls=self.fixture()
                with self.assertRaises(NativeExecutionError):cache.ensure(bundle,m)
                attempt=root/'executions'/execution_key(m)/'attempts/0';record=read_json(attempt/'record.json')
                raw_path=jobs.directory(record['stop_evidence']['job_id'])/'result.json'
                raw=read_json(raw_path);old_raw=raw_path.read_bytes();old_unknown=(attempt/'record.json').read_bytes()
                self.assertEqual(record['stop_evidence']['terminal'],raw)
                self.assertEqual(record['stop_evidence']['terminal_identity'],identity(raw))
                self.assertIsNone(raw['error']);self.assertNotIn('service_process_tree_stopped',raw)
                self.assertIn('invalid trial finalization',record['diagnostics']['receipt_error'])
                if missing:(attempt/'record.json').unlink()  # This new fixture simulates the crash window.
                cache.resume=True;result,_=cache.ensure(bundle,m)
                self.assertTrue(result['trusted_terminal']);self.assertEqual(next_calls,[1]);self.assertEqual(jobs.submissions,1)
                self.assertEqual(raw_path.read_bytes(),old_raw)
                self.assertEqual(read_json(attempt/'record.json')['stop_evidence']['terminal'],raw)
                if not missing:self.assertEqual((attempt/'record.json').read_bytes(),old_unknown)

    def test_bad_scope_and_bound_identity_still_block_followup(self):
        for fault in ('stop_false','job','request','phase','missing_receipt'):
            with self.subTest(fault=fault):
                root,bundle,m,cache,jobs,next_calls=self.fixture(fault)
                with self.assertRaises(NativeExecutionError):cache.ensure(bundle,m)
                attempt=root/'executions'/execution_key(m)/'attempts/0';record=read_json(attempt/'record.json')
                if fault=='phase':
                    dispatch=read_json(attempt/'resident_dispatch.json');file=Path(dispatch['service']);data=read_json(file)
                    file.unlink();publish(file,dict(data,phase='ours_heldout'))
                if fault=='missing_receipt':(jobs.directory(record['stop_evidence']['job_id'])/'result.json').unlink()
                cache.resume=True
                with self.assertRaises((RuntimeError,OSError)):cache.ensure(bundle,m)
                self.assertEqual(next_calls,[]);self.assertEqual(jobs.submissions,1)

    def test_successful_native_record_reads_service_diagnostics_without_altering_receipt(self):
        root,bundle,m,cache,jobs,next_calls=self.fixture('success')
        record,_=cache.ensure(bundle,m)
        self.assertTrue(record['trusted_terminal']);self.assertTrue(record['service_process_tree_stopped'])
        self.assertEqual(jobs.submissions,1);self.assertEqual(next_calls,[])


class PacketAttachments(unittest.TestCase):
    def fixture(self):
        root=work();service=TaskServices.__new__(TaskServices)
        service.root=root/'task';service.shared=root/'library';service.pool=Pool(service.shared,[])
        service.formal=service.pool.load(service.pool.initial);service.prior_waves=[]
        service.task=dict(task_id='task');service.seed=0;service.outer=1
        service.manifest=dict(task_instruction='fixture',public_api=[])
        bundle=sealed_bundle(service.root);evidence=root/'capture/agent_evidence';evidence.mkdir(parents=True)
        files={};calls=[];contexts=[];index=[]
        for i,operation in enumerate(('get_object_pose','get_robot_state'),1):
            binary=evidence/f'rgb{i}.bin';binary.write_bytes(f'original-{i}'.encode())
            manifest=evidence/f'obs{i}.json';publish(manifest,dict(public_value=i,full_prompt=['private recipe'],
                image=dict(path=binary.name,sha256=sha_file(binary))))
            files.update({str(binary):sha_file(binary),str(manifest):sha_file(manifest)})
            calls.append(dict(invocation_id=f'invoke{i}',version=f'read{i}',call_site=operation,call_no=i,status='returned',
                consumers=[],context=dict(capture_id=f'capture{i}')))
            contexts.append(dict(capture_id=f'capture{i}',operation=operation,observation={}))
            index.append(dict(tool_id=f'read{i}',manifest=manifest.name))
        index_file=evidence/'evidence-index.jsonl';index_file.write_bytes(b''.join(encode(r)+b'\n' for r in index))
        files[str(index_file)]=sha_file(index_file)
        monitor=root/'monitor.json';publish(monitor,dict(calls=calls,contexts=contexts));files[str(monitor)]=sha_file(monitor)
        trace=root/'trace.json';publish(trace,dict(complete=True,files=files,monitor_ref=str(monitor),tool_call_index=[]))
        row=dict(execution_id='execution',task_id='task',seed=1,seed_id=1,program_id=bundle['program_id'],task_outcome='failure',progress=0,
            trace_ref=str(trace),trace_checksum=sha_file(trace),tool_call_index=[],calls=calls,
            effects=[dict(Q='perception',subjects=['invoke1'],status='fail',goal_id='goal',checker_id='goal',epoch_id='epoch',contract_hash='contract',reason='fixture',measurements={})])
        return service,[dict(rows=[row],fresh=[row])],evidence

    def test_actual_a12_a4_a5_packets_reject_changed_index_json_and_binary(self):
        for role,q in (('A12','perception'),('A4',None),('A5',None)):
            for name in ('evidence-index.jsonl','obs1.json','rgb1.bin'):
                with self.subTest(role=role,attachment=name):
                    service,waves,evidence=self.fixture();file=evidence/name
                    file.unlink();file.write_bytes(b'changed')
                    with self.assertRaisesRegex(RuntimeError,'changed'):service.packet(waves,q,role,None)

    def test_verified_bytes_publish_after_original_paths_change_without_widening_direction(self):
        for role,q in (('A12','perception'),('A4',None),('A5',None)):
            service,waves,evidence=self.fixture();packet,materials=service.packet(waves,q,role,None)
            names={name for name in materials if name.startswith('attachments/')}
            if q:
                self.assertEqual(names,{'attachments/execution/rgb1.bin','attachments/execution/obs1.json'})
                projected=json.loads(materials['attachments/execution/obs1.json'])
                self.assertNotIn('full_prompt',projected);self.assertEqual(projected['public_value'],1)
            else:self.assertEqual(len(names),5)
            original=(evidence/'rgb1.bin').read_bytes();(evidence/'rgb1.bin').unlink();(evidence/'rgb1.bin').write_bytes(b'replaced after verification')
            dst=service.root/'publication/inputs/rgb.bin'
            link_object(service.shared/'objects',dst,materials['attachments/execution/rgb1.bin'])
            self.assertEqual(dst.read_bytes(),original)


@contextmanager
def local_pool(*,renew_ok=True,release_ok=True):
    counts=[];renewed=threading.Event()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_POST(self):
            body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            counts.append((self.path,body))
            if self.path=='/lease':value=dict(lease_id='original-lease',lease_seconds=30,renew_after_seconds=.01,base_url='http://model-not-used')
            elif self.path=='/renew':value=dict(ok=renew_ok);renewed.set()
            elif self.path=='/release':
                if not release_ok:
                    self.send_error(503,'fixture release failure');return
                value=dict(ok=True)
            else:raise AssertionError(self.path)
            data=json.dumps(value).encode();self.send_response(200);self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=threading.Thread(target=server.serve_forever);thread.start()
    try:yield f'http://127.0.0.1:{server.server_port}',counts,renewed
    finally:server.shutdown();thread.join();server.server_close()


class CodexControl(unittest.TestCase):
    def run_fixture(self,root,url=None,renewed=None,mode='completed'):
        model_calls=[]
        def model(**kwargs):
            model_calls.append(1)
            if renewed is not None:
                self.assertTrue(renewed.wait(2))
                until=time.monotonic()+2
                while not kwargs['cancel_event'].failed.is_set() and time.monotonic()<until:time.sleep(.005)
                self.assertTrue(kwargs['cancel_event'].failed.is_set())
            payload=dict(session_id='original-thread',terminal_reason=mode,native_turn_state='unresolved' if mode!='completed' else 'ended',
                usage_unknown=False,usage_known=dict(input_tokens=100,output_tokens=10,thinking_tokens=2))
            if mode=='stage_time_exhausted':
                (root/'outputs/submission/tool.py').write_text('pass')
                time.sleep(.04)
            publish(kwargs['response_path'],payload)
            return int(mode!='completed'),payload
        (root/'outputs/submission').mkdir(parents=True)
        deadline=time.time()+(.02 if mode=='stage_time_exhausted' else 30)
        with patch.object(runtime,'run_codex_cli_agent',side_effect=model),patch.object(runtime,'finish_workspace_jobs'),patch.object(runtime,'close_codex_cli_session'):
            code,payload=runtime.run_codex_task(model_config=dict(max_tokens=20480,executable='unused'),prompt='fixture',model='fixture',reasoning_effort='low',
                workspace=root,role_root=root/'conversation',turn=1,session_id='logical',response_path=root/'response.json',log_path=root/'runtime.log',
                environment=dict(DSH_MODEL_POOL_URL=url) if url else {},
                request_policy=dict(time_budget=dict(stage_seconds=30),deadline_at=deadline,
                    required_files=['outputs/submission/tool.py'] if mode=='stage_time_exhausted' else []))
        return code,payload,model_calls

    def gate(self,root,response,resume=False):
        terminal=dict(writer_stopped=True,response_ref=str(response),response_sha256=sha_file(response))
        with patch.object(runtime,'finish_workspace_jobs'):
            Stages.continue_stage(terminal,root,resume=resume)

    def test_same_original_evidence_has_same_gate_with_and_without_stage_response(self):
        for mode in ('completed','stage_time_exhausted','api_error'):
            root=work();_,normal,models=self.run_fixture(root,mode=mode)
            original=(root/'response.json').read_bytes();(root/'response.json').unlink()
            recovered=runtime.recover_call_payload(root/'response.json');publish(root/'recovered.json',recovered)
            for key in runtime.CONTROL_FIELDS:self.assertEqual(normal[key],recovered[key])
            self.assertEqual(normal['control_finalized'],recovered['control_finalized'])
            self.assertEqual(recovered['usage_known'],dict(input_tokens=100,output_tokens=10,thinking_tokens=2))
            publish(root/'response.json',json.loads(original))
            for response in (root/'response.json',root/'recovered.json'):
                if mode=='completed':self.gate(root,response)
                else:
                    with self.assertRaisesRegex(RuntimeError,'paused'):self.gate(root,response)
            if mode=='stage_time_exhausted':self.assertEqual(recovered['completion_basis'],'required_files_at_deadline')
            self.assertEqual(len(models),1)

    def test_real_local_renewal_rejection_survives_missing_final_response(self):
        root=work()
        with local_pool(renew_ok=False) as (url,counts,renewed):
            _,normal,models=self.run_fixture(root,url,renewed)
            self.assertTrue(normal['lease_lost']);self.assertEqual(normal['stop_reason'],'lease_lost')
            (root/'response.json').unlink();recovered=runtime.recover_call_payload(root/'response.json')
            publish(root/'normal.json',normal);publish(root/'recovered.json',recovered)
            for payload in (normal,recovered):
                self.assertEqual(payload['terminal_reason'],'api_error');self.assertEqual(payload['native_terminal_reason'],'completed')
                self.assertTrue(payload['lease_lost']);self.assertTrue(payload['control_finalized'])
            for response in (root/'normal.json',root/'recovered.json'):
                with self.assertRaisesRegex(RuntimeError,'paused'):self.gate(root,response,resume=True)
            self.assertEqual([path for path,_ in counts].count('/release'),1)
            self.assertEqual(len(models),1)

    def test_placeholder_or_unconfirmed_renewer_never_gains_final_facts_from_writer_stop(self):
        for finalized,renewer,missing in ((False,True,False),(True,False,False),(True,True,True)):
            root=work();self.run_fixture(root)
            cleanup=root/'response.cleanup.json';state=read_json(cleanup)
            state.update(control_finalized=finalized,renewer_stopped=renewer)
            if missing:state.pop('lease_lost')
            cleanup.write_text(json.dumps(state))
            recovered=runtime.recover_call_payload(root/'response.json');publish(root/'recovered.json',recovered)
            self.assertFalse(recovered['control_finalized']);self.assertIsNone(recovered['lease_lost'])
            for _ in range(2):
                with self.assertRaisesRegex(RuntimeError,'paused'):self.gate(root,root/'recovered.json',resume=True)
            self.assertEqual(read_json(cleanup)['renewer_stopped'],renewer)

    def test_one_exit_release_no_first_gate_release_and_one_per_resume(self):
        root=work()
        with local_pool(release_ok=False) as (url,counts,_):
            _,payload,models=self.run_fixture(root,url)
            releases=lambda:[body['lease_id'] for path,body in counts if path=='/release']
            self.assertEqual(releases(),['original-lease'])
            with self.assertRaisesRegex(RuntimeError,'paused'):self.gate(root,root/'response.json')
            self.assertEqual(releases(),['original-lease'])
            recovered=runtime.recover_call_payload(root/'response.json');publish(root/'recovered.json',recovered)
            with self.assertRaisesRegex(RuntimeError,'paused'):self.gate(root,root/'recovered.json')
            self.assertEqual(releases(),['original-lease'])
            with self.assertRaisesRegex(RuntimeError,'paused'):self.gate(root,root/'response.json',resume=True)
            self.assertEqual(releases(),['original-lease','original-lease']);self.assertEqual(len(models),1)
            self.assertEqual(payload['native_terminal_reason'],'completed')

    def test_single_final_response_owner_keeps_native_stage_job_layers(self):
        root=work();actual=runtime._json;writes=[]
        def write(path,value):writes.append(Path(path));return actual(path,value)
        with patch.object(runtime,'_json',side_effect=write):self.run_fixture(root)
        self.assertEqual(writes.count(root/'response.json'),1)
        self.assertTrue((root/'codex_call_001/response.json').exists())
        # model_job remains the envelope owner; no alternate response writer.
        from robolab.benchmark import model_job
        request=root/'job/request.json'
        publish(request,dict(budget_path=str(root/'budget.json'),budget_id='job',seconds=3000,job_id='model-job',
            conversation_root=str(root/'conversation'),turn=1,model=dict(name='fixture',reasoning_effort='low'),workspace=str(root),prompt='fixture',session_id='thread'))
        budget=model_job.BudgetHandle(root/'budget.json',budget_id='job',seconds=3000);budget.reserve('model-job',input_hash='fixture',purpose='business');budget.start('model-job')
        with patch.object(model_job,'run_model_agent',return_value=(0,read_json(root/'response.json'))),patch('sys.argv',['model_job',str(request)]),patch.dict(__import__('os').environ,{},clear=False):
            self.assertEqual(model_job.main(),0)
        self.assertEqual(read_json(root/'job/response.json')['returncode'],0)


class FixedA12Materials(unittest.TestCase):
    def workspace(self):
        from test_a2_self_test import A2SelfTest
        workspace,*_=A2SelfTest().package()
        (workspace/'outputs/submission/problems/p01').mkdir(parents=True)
        import shutil
        for name in ('critic.py','critic.json'):
            shutil.copyfile(workspace/'outputs/submission'/name,workspace/'outputs/submission/problems/p01'/name)
        target=dict(objective='fixture');prepare='def prepare_inputs(context): return context\n'
        (workspace/'outputs/submission/problems/p01/target.json').write_text(json.dumps(target))
        (workspace/'outputs/submission/problems/p01/prepare_inputs.py').write_text(prepare)
        packet=read_json(workspace/'inputs/stage_context.json')
        publish(workspace/'inputs/prepared/p01/bundle.json',dict(target=dict(target,primary_Q=packet['primary_Q']),prepare_sha256=hashlib.sha256(prepare.encode()).hexdigest(),
            preview=packet['preview'],input_schemas={}))
        fixture=workspace/'outputs/samples.jsonl';fixture.write_text(''.join(json.dumps(dict(case_ref='case_01',output=dict(score=n)))+'\n' for n in (1,2,3)))
        return workspace
    def run_cli(self,workspace,name,extra=()):
        result=subprocess.run([PYTHON,'-B','inputs/self_test.py','A12','outputs/submission','--problem-id','p01','--fixtures','outputs/samples.jsonl',
            '--out','outputs/self_test/'+name,*extra],cwd=workspace,capture_output=True,text=True,timeout=30)
        (workspace/'outputs'/f'{name}.stdout').write_text(result.stdout);(workspace/'outputs'/f'{name}.stderr').write_text(result.stderr)
        self.assertTrue(result.stdout,result.stderr)
        return result,json.loads(result.stdout.splitlines()[-1])
    def test_fixed_packet_profiles_prepared_and_snapshot_identity_abort_first_binding(self):
        for damage in ('stage_context','reference_profiles','facts_identity','prepared'):
            with self.subTest(damage=damage):
                workspace=self.workspace();inputs=workspace/'inputs';packet=read_json(inputs/'stage_context.json')
                if damage=='stage_context':file=inputs/'stage_context.json';content='{bad json'
                elif damage=='reference_profiles':file=inputs/packet['reference_profiles_file'];content='{bad json'
                elif damage=='prepared':file=inputs/'prepared/p01/bundle.json';content='{bad json'
                else:
                    file=inputs/'snapshots/exec/capture_1/facts.json';value=read_json(file);del value['execution_id'];content=json.dumps(value)
                file.unlink();file.write_text(content)
                result,summary=self.run_cli(workspace,'fixed')
                self.assertEqual(result.returncode,1);self.assertEqual(summary['state'],'incomplete')
                self.assertEqual(summary['error_types'],dict(DependencyError=1));self.assertEqual(summary['counts']['error'],1)
                if damage!='prepared':
                    self.assertGreater(summary['counts']['not_run'],1)
                    self.assertEqual(len(list((workspace/'outputs/self_test/fixed/calls').iterdir())),1)
    def test_draft_bad_case_and_fixture_keep_user_error_classification(self):
        for damage in ('draft','case_ref','fixture'):
            workspace=self.workspace()
            if damage=='draft':(workspace/'outputs/submission/problems/p01/critic.json').write_text('{"references":[{"profile":"unknown_profile","name":"origin","entity_binding":"context.target_entity"}]}')
            elif damage=='case_ref':(workspace/'outputs/samples.jsonl').write_text('{"case_ref":"unknown_case","output":{"score":2}}\n')
            else:(workspace/'outputs/samples.jsonl').write_text('{invalid fixture\n')
            result,summary=self.run_cli(workspace,'user')
            self.assertEqual(result.returncode,1);self.assertNotIn('DependencyError',summary['error_types'])
            self.assertEqual(summary['state'],'incomplete' if damage=='fixture' else 'complete')
