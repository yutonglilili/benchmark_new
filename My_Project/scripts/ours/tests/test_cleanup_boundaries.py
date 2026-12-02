"""2430fab cleanup: real identity/stop/report readers, CPU-only fault boundaries."""
from copy import deepcopy
from dataclasses import asdict
import hashlib
import importlib.util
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

import numpy as np
from test_tool_pool import work, PYTHON, sealed_bundle, stopped_attempt, trace_row
from policies.ours.tool_pool.storage import identity, publish, read_json
from policies.ours.tool_pool.builder import Builder
from policies.ours.tool_pool.execution import ExecutionCache, EXECUTION_FIELDS, execution_key, load_trace
from policies.ours.tool_pool.resident_slots import confirm_original_stop
from robolab.benchmark import process_job, codex_cli_agent as cli, codex_runtime as runtime, cuda_mps


def measure(name, values):
    from policies.ours.runtime import encode
    publish(work()/(name+'.json'),encode(values))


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
                        {'code.py':'pass','tool_v.py':'def run(x):return x','prepare_v.py':'def prepare_inputs(x):return x'},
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
        two=Builder(root,None,dict(dependency_lock_hash='fixture-lock')).seal({'code.py':'pass\n'},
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


class CodexBoundaries(unittest.TestCase):
    def test_cancel_while_waiting_for_conversation_cannot_submit_business_job(self):
        from policies.ours.tool_pool.agent import ModelCalls
        from robolab.benchmark.budget_handle import BudgetHandle
        root=work();event=threading.Event();calls=ModelCalls(root/'model',dict(provider='codex_cli'),cancelled=event)
        budget=BudgetHandle(root/'budget.json',budget_id='same-stage',seconds=30)
        def conversation(*args):event.set();return {}
        with patch.object(calls,'conversation_turn',side_effect=conversation),patch.object(calls.jobs,'submit') as submit:
            with self.assertRaisesRegex(InterruptedError,'conversation'):
                calls.run('one-business',workspace=root,prompt='original',budget=budget,purpose='business',conversation='outer_01/motion/target_critic')
        submit.assert_not_called()
        self.assertEqual(budget.snapshot()['jobs'],{})
        self.assertFalse((calls.root/'calls'/identity('one-business')/'request.json').exists())

    def test_prethread_bootstrap_recovery_keeps_prompt_workspace_and_budget(self):
        from policies.ours.tool_pool.agent import Stages, ModelCalls
        root=work();stage=Stages(root,dict(provider='codex_cli'),3000,None);seen=[]
        calls=ModelCalls(root/'model',dict(provider='codex_cli'))
        def run(job,*,workspace,prompt,budget,purpose,conversation,**kwargs):
            turn=calls.conversation_turn(conversation,job)
            before=budget.snapshot()
            budget.reserve(job,input_hash=job,purpose=purpose);budget.start(job)
            budget.finish(job,stopped_at=time.time(),process_tree_stopped=True)
            seen.append((purpose,prompt,workspace,budget.path,before['remaining_seconds'],turn))
            response=calls.root/'calls'/identity(job)/'response.json'
            payload=dict(terminal_reason='cli_error' if len(seen)==1 else 'completed',
                         native_turn_state='not_submitted' if len(seen)==1 else 'ended',
                         session_id=None if len(seen)==1 else 'first-real-thread')
            publish(response,dict(payload=payload))
            if len(seen)>1:(workspace/'outputs/submission/tool.py').write_text('pass')
            return dict(process_stop_cause='worker_error' if len(seen)==1 else 'returned',
                        process_tree_stopped=True,model_response=read_json(response),model_response_ref=str(response))
        with patch.object(stage.backend,'run',side_effect=run),patch.object(stage,'continue_stage') as gate:
            for _ in range(2):stage.run('outer_01/motion/target_critic','A12',{})
        self.assertEqual([r[0] for r in seen],['business','infrastructure_recovery'])
        self.assertEqual(seen[0][1:4],seen[1][1:4])
        self.assertIn('prepare_cases',seen[1][1])
        self.assertLess(seen[1][4],seen[0][4])
        self.assertEqual((seen[1][5]['turn'],seen[1][5]['session_id']),(2,None))
        self.assertEqual(gate.call_count,4)

    def test_missing_native_thread_is_not_a_bootstrap_recovery_without_proof(self):
        from policies.ours.tool_pool.agent import ModelCalls, Stages
        for state in ('unresolved','ended',None):
            with self.subTest(state=state):
                root=work();calls=ModelCalls(root/'model',dict(provider='codex_cli'))
                calls.conversation_turn('outer_01/motion/target_critic','first')
                publish(calls.root/'calls'/identity('first')/'response.json',
                        dict(payload=dict(native_turn_state=state,session_id=None)))
                with self.assertRaisesRegex(RuntimeError,'identity lost'):
                    calls.conversation_turn('outer_01/motion/target_critic','second')
        stage=Stages(work(),dict(provider='codex_cli'),3000,None)
        result=dict(process_stop_cause='worker_error',process_tree_stopped=True,
                    model_response=dict(payload=dict(terminal_reason='cli_error',native_turn_state='ended',session_id=None)))
        with patch.object(stage.backend,'run',return_value=result) as dispatch:
            with self.assertRaisesRegex(RuntimeError,'interrupted'):stage.run('outer_01/motion/target_critic','A12',{})
        self.assertEqual(dispatch.call_count,1)

    def test_reconciliation_does_not_reuse_earlier_terminal_for_last_unresolved_call(self):
        for fault in ('missing_rpc','missing_checkpoint','call','thread','turn','ack','terminal'):
            with self.subTest(last_call_evidence=fault):
                root=work();paths=[root/'codex_call_001/response.json',root/'codex_call_002/response.json']
                for number,path in enumerate(paths,1):
                    request=dict(call=str(path.resolve()),method='turn/start',write_state='ack_confirmed',thread_id='same-thread',turn_id=f'turn-{number}')
                    saved=dict(call=str(path.resolve()),thread_id='same-thread',turn_id=f'turn-{number}',terminal_seen=True)
                    if number==2:
                        if fault=='call':saved['call']=str(paths[0].resolve())
                        elif fault=='thread':saved['thread_id']='other-thread'
                        elif fault=='turn':saved['turn_id']='turn-1'
                        elif fault=='ack':request['write_state']='written_unacknowledged'
                        elif fault=='terminal':saved['terminal_seen']=False
                    if number==1 or fault!='missing_rpc':publish(path.with_suffix('.rpc.json'),request)
                    if number==1 or fault!='missing_checkpoint':publish(path.with_suffix('.usage.json'),saved)
                payload=dict(native_turn_state='unresolved',session_id='same-thread',native_responses=list(map(str,paths)))
                self.assertEqual(runtime.reconciled_turn_state(payload),'unresolved')
        self.assertEqual(runtime.reconciled_turn_state(dict(native_turn_state='unresolved',native_responses=[])),'unresolved')

    def test_reconciliation_accepts_last_call_bound_terminal_and_preserves_known_state(self):
        root=work();earlier=root/'codex_call_001/response.json';last=root/'codex_call_002/response.json'
        publish(earlier.with_suffix('.rpc.json'),dict(method='turn/start',write_state='written_unacknowledged'))
        publish(earlier.with_suffix('.usage.json'),dict(terminal_seen=False))
        publish(last.with_suffix('.rpc.json'),dict(call=str(last.resolve()),method='turn/start',write_state='ack_confirmed',thread_id='same-thread',turn_id='last-turn'))
        publish(last.with_suffix('.usage.json'),dict(call=str(last.resolve()),thread_id='same-thread',turn_id='last-turn',terminal_seen=True))
        payload=dict(native_turn_state='unresolved',session_id='same-thread',native_responses=[str(earlier),str(last)])
        self.assertEqual(runtime.reconciled_turn_state(payload),'ended')
        for state in ('ended','not_submitted'):
            self.assertEqual(runtime.reconciled_turn_state(dict(native_turn_state=state)),state)

    def test_rpc_send_ack_loss_and_thread_ack_persist_without_replay(self):
        root=work();session=cli._CodexAppServerSession.__new__(cli._CodexAppServerSession)
        session._next_id=1;session.thread_id=None;session.environment=dict(BENCHMARK_CODEX_CALL_PATH=str(root/'response.json'),BENCHMARK_CONVERSATION_ROOT=str(root/'conversation'))
        with patch.object(session,'_send') as send,patch.object(session,'_read_line',return_value=dict(id=1,result=dict(thread=dict(id='original-thread')))):
            session._request('thread/start',{},timeout=30)
        self.assertEqual(read_json(root/'conversation/native_thread.json')['session_id'],'original-thread')
        with patch.object(session,'_send') as send,patch.object(session,'_read_line',side_effect=cli.CodexWaitError('rpc_transport_timeout')):
            with self.assertRaises(cli.CodexWaitError) as failure:session._request('turn/start',{},timeout=30)
            self.assertEqual(send.call_count,1)
        self.assertEqual(failure.exception.codex_context['write_state'],'written_unacknowledged')
        self.assertEqual(runtime.reconciled_turn_state(dict(native_turn_state='unresolved',session_id='original-thread',native_responses=[str(root/'response.json')])),'unresolved')

    def test_exception_checkpoint_retains_only_current_turn_usage_and_receipt(self):
        for broken in (False,True):
            root=work();home=root/'home';home.mkdir();workspace=root/'workspace';workspace.mkdir()
            class Session:
                def __init__(self,**kwargs):
                    self.thread_id='thread';self.private_home=home;self.environment=kwargs['environment'];self.rpc_context={}
                    self.model='mock';self.dynamic_tools=[];self.disable_builtin_tools=True
                def close(self):pass
                def turn(self,*args,**kwargs):
                    checkpoint=dict(thread_id='thread',turn_id='turn',call=str((root/'response.json').resolve()),
                        usage_known=dict(input_tokens=100,output_tokens=10,thinking_tokens=2),terminal_seen=not broken)
                    if not broken:checkpoint['stage_execution_finished_at']=time.time()
                    self.last_turn_checkpoint=checkpoint;self.usage_checkpoint(checkpoint)
                    directory=home/'sessions/2026/12/01';directory.mkdir(parents=True)
                    receipt=dict(type='token_usage_record',payload=dict(thread_id='thread',turn_id='turn',response_id='response'))
                    (directory/'rollout-thread.jsonl').write_text(json.dumps(receipt)+'\n'+json.dumps(dict(receipt,payload=dict(thread_id='other',turn_id='turn',response_id='wrong')))+'\n')
                    if broken:raise BrokenPipeError('tool reply disconnected')
                    return dict(turn='turn',usage_known=checkpoint['usage_known'],usage_reported=True,terminal_status='completed',text='done',
                        shutdown=dict(terminal_seen=True),stage_execution_finished_at=checkpoint['stage_execution_finished_at'])
            with patch.object(cli,'_prepare_private_codex_home',return_value=home),patch.object(cli,'_acquire_provider_slot',return_value=None),patch.object(cli,'_CodexAppServerSession',Session):
                rc,payload=cli.run_codex_cli_agent(prompt='fixture',model='mock',reasoning_effort='low',workspace=workspace,
                    response_path=root/'response.json',log_path=root/'log',timeout_seconds=30,max_output_tokens=1000,
                    environment={},executable='unused',disable_builtin_tools=True,max_transient_attempts=1)
            self.assertEqual(payload['usage_known'],dict(input_tokens=100,output_tokens=10,thinking_tokens=2))
            self.assertEqual(payload['provider_response_ids'],['response'])
            self.assertEqual(payload['usage_unknown'],broken)
            self.assertEqual(payload['native_turn_state'],'unresolved' if broken else 'ended')
            self.assertEqual('stage_execution_finished_at' in payload,not broken)
            cli._SESSION_REGISTRY.pop(workspace,None)

    def test_stage_saves_acceptance_then_resumes_only_original_cleanup(self):
        from policies.ours.tool_pool.agent import Stages
        root=work();stages=Stages(root,dict(provider='codex_cli'),3000,None);dispatched=[];accepted=[]
        response=root/'business/response.json';cleanup=response.with_suffix('.cleanup.json')
        def backend(job,**kwargs):
            dispatched.append(job);(kwargs['workspace']/'outputs/submission/tool.py').write_text('pass')
            publish(cleanup,dict(call=str(response),pool_url='http://unused',lease_id='original-lease',confirmed=False,renewer_stopped=True,
                control_finalized=True,lease_lost=False,stop_reason=None,terminal_reason='completed',native_terminal_reason='completed',completion_basis=None))
            publish(response,dict(payload=dict(terminal_reason='completed',native_terminal_reason='completed',native_turn_state='ended',
                control_finalized=True,lease_lost=False,cleanup_ref=str(cleanup))))
            return dict(process_stop_cause='worker_error',process_tree_stopped=True,model_response_ref=str(response),model_response=read_json(response))
        def accept(path):accepted.append(path);return path
        def release(state):return dict(state,confirmed=False)
        with patch.object(stages.backend,'run',side_effect=backend),patch.object(runtime,'release_lease',side_effect=release),patch.object(runtime,'finish_workspace_jobs'):
            with self.assertRaisesRegex(RuntimeError,'paused'):stages.run('outer_01/motion/inner_01','A3',{},accept=accept)
        self.assertEqual(len(dispatched),1);self.assertEqual(len(accepted),1)
        self.assertTrue((root/'stages/outer_01/motion/inner_01/acceptance.json').exists())
        def confirm(state):state['confirmed']=True;return state
        with patch.object(stages.backend,'run',side_effect=AssertionError('no redispatch')),patch.object(runtime,'release_lease',side_effect=confirm),patch.object(runtime,'finish_workspace_jobs'):
            stages.run('outer_01/motion/inner_01','A3',{},accept=accept)
        self.assertEqual(len(accepted),2);self.assertEqual(accepted[0],accepted[1])

    def test_single_release_preserves_completed_model_and_usage(self):
        root=work();requests=[]
        def http(req,timeout):
            requests.append((req.full_url,json.loads(req.data),timeout))
            if req.full_url.endswith('/lease'):return io.BytesIO(json.dumps(dict(lease_id='lease',lease_seconds=60,renew_after_seconds=30,base_url='http://model')).encode())
            raise TimeoutError('release reply lost')
        payload=dict(session_id='thread',terminal_reason='completed',native_turn_state='ended',usage_unknown=False,
                     usage_known=dict(input_tokens=100,output_tokens=10,thinking_tokens=2))
        with patch('urllib.request.build_opener') as opener,patch.object(runtime,'run_codex_cli_agent',return_value=(0,payload)) as model,patch.object(runtime,'finish_workspace_jobs'):
            opener.return_value.open.side_effect=http
            rc,result=runtime.run_codex_task(model_config=dict(max_tokens=20480,executable='unused'),prompt='fixture',model='mock',reasoning_effort='low',
                workspace=root,role_root=root/'conversation',turn=1,session_id='logical',response_path=root/'response.json',log_path=root/'log',
                environment=dict(DSH_MODEL_POOL_URL='http://pool'),request_policy=dict(time_budget=dict(stage_seconds=30),deadline_at=time.time()+30,required_files=[]))
        self.assertEqual(rc,1);self.assertEqual(model.call_count,1);self.assertEqual(len(requests),2)
        self.assertEqual([q[1].get('lease_id') for q in requests[1:]],['lease'])
        self.assertEqual(result['terminal_reason'],'completed');self.assertEqual(result['usage_known']['input_tokens'],100)
        self.assertFalse(result['cleanup_confirmed']);self.assertFalse(result['max_tokens_enforced'])

    def test_deadline_delivery_does_not_invent_a_completed_native_turn(self):
        root=work();(root/'outputs/submission').mkdir(parents=True)
        def model(**kwargs):
            (root/'outputs/submission/tool.py').write_text('pass')
            time.sleep(.04)
            return 1,dict(terminal_reason='stage_time_exhausted',native_turn_state='unresolved',
                          session_id='original-thread',usage_unknown=True)
        with patch.object(runtime,'run_codex_cli_agent',side_effect=model) as dispatch,patch.object(runtime,'finish_workspace_jobs'),patch.object(runtime,'close_codex_cli_session'):
            rc,payload=runtime.run_codex_task(model_config=dict(max_tokens=20480,executable='unused'),prompt='fixture',model='mock',reasoning_effort='low',
                workspace=root,role_root=root/'conversation',turn=1,session_id='logical',response_path=root/'response.json',log_path=root/'log',environment={},
                request_policy=dict(time_budget=dict(stage_seconds=30),deadline_at=time.time()+.02,required_files=['outputs/submission/tool.py']))
        self.assertEqual(dispatch.call_count,1);self.assertEqual(rc,1)
        self.assertEqual(payload['terminal_reason'],'stage_time_exhausted')
        self.assertEqual(payload['completion_basis'],'required_files_at_deadline')
        self.assertEqual(payload['native_turn_state'],'unresolved')
        self.assertNotIn('stage_execution_finished_at',payload)

    def test_crash_before_stage_response_recovers_original_native_and_lease(self):
        root=work();response=root/'response.json';native=root/'codex_call_001/response.json'
        publish(response.with_suffix('.cleanup.json'),dict(call=str(response),lease_id='original',pool_url='http://pool',confirmed=False,renewer_stopped=True,
            control_finalized=True,lease_lost=False,stop_reason=None,terminal_reason='completed',native_terminal_reason='completed',completion_basis=None))
        publish(native,dict(session_id='original-thread',terminal_reason='completed',native_turn_state='ended',usage_unknown=False,
            usage_known=dict(input_tokens=100,output_tokens=10,thinking_tokens=2),provider_response_ids=['response']))
        value=runtime.recover_call_payload(response)
        self.assertEqual(value['native_turn_state'],'ended');self.assertEqual(value['terminal_reason'],'completed')
        self.assertEqual(value['usage_known']['input_tokens'],100);self.assertFalse(value['usage_unknown'])
        self.assertEqual(read_json(response.with_suffix('.cleanup.json'))['lease_id'],'original')
        native.unlink()
        publish(native.with_suffix('.rpc.json'),dict(call=str(native),method='turn/start',write_state='ack_confirmed',thread_id='original-thread',turn_id='original-turn'))
        publish(native.with_suffix('.usage.json'),dict(call=str(native),thread_id='original-thread',turn_id='original-turn',terminal_seen=False,
            usage_known=dict(input_tokens=100,output_tokens=10,thinking_tokens=2)))
        value=runtime.recover_call_payload(response)
        self.assertEqual(value['native_turn_state'],'unresolved');self.assertTrue(value['usage_unknown'])
        self.assertEqual(value['usage_known']['input_tokens'],100);self.assertNotIn('stage_execution_finished_at',value)

    def test_lost_lease_does_not_replay_an_already_completed_native_turn(self):
        from policies.ours.tool_pool.agent import Stages
        root=work()
        def native(**kwargs):
            kwargs['cancel_event'].failed.set()
            return 0,dict(terminal_reason='completed',native_turn_state='ended',session_id='thread',usage_unknown=False)
        with patch.object(runtime,'run_codex_cli_agent',side_effect=native),patch.object(runtime,'finish_workspace_jobs'),patch.object(runtime,'close_codex_cli_session'):
            _,payload=runtime.run_codex_task(model_config=dict(max_tokens=20480,executable='unused'),prompt='fixture',model='mock',reasoning_effort='low',
                workspace=root,role_root=root/'conversation',turn=1,session_id='logical',response_path=root/'response.json',log_path=root/'log',environment={},
                request_policy=dict(time_budget=dict(stage_seconds=30),deadline_at=time.time()+30,required_files=[]))
        self.assertEqual(payload['native_terminal_reason'],'completed');self.assertTrue(payload['lease_lost'])
        stages=Stages(root/'stage',dict(provider='codex_cli'),3000,None);dispatched=[]
        def backend(job,**kwargs):
            dispatched.append(job);(kwargs['workspace']/'outputs/submission/tool.py').write_text('pass')
            return dict(process_stop_cause='worker_error',process_tree_stopped=True,model_response=dict(payload=payload),model_response_ref=str(root/'response.json'))
        with patch.object(stages.backend,'run',side_effect=backend),patch.object(runtime,'finish_workspace_jobs'):
            for _ in range(2):
                with self.assertRaisesRegex(RuntimeError,'paused'):stages.run('outer_01/motion/inner_01','A3',{})
        self.assertEqual(len(dispatched),1)


class TrustedDataAndLocalWork(unittest.TestCase):
    def test_expanded_a12_prompt_uses_current_prepared_fields_and_path_bases(self):
        from policies.ours.tool_pool.agent import Stages
        from policies.ours.tool_pool.reference_bindings import reference_catalog
        root=work();stages=Stages(root,{},3000,None);prompts=[]
        def backend(job,**kwargs):
            prompts.append(kwargs['prompt'])
            (kwargs['workspace']/'outputs/submission/target.json').write_text('{"defer":true}')
            packet=read_json(kwargs['workspace']/'inputs/stage_context.json')
            self.assertTrue((kwargs['workspace']/'inputs'/packet['reference_profiles_file']).is_file())
            return dict(process_stop_cause='returned',process_tree_stopped=True)
        with patch.object(stages.backend,'run',side_effect=backend):
            stages.run('outer_01/perception/target_critic','A12',dict(primary_Q='perception',reference_profiles=reference_catalog()))
        prompt=prompts[0]
        self.assertEqual(prompt.count('## A12 goal'),1)
        for stale in ('target_file','contract_file','prepare_source_ref','Format only (unchanged)'):
            self.assertNotIn(stale,prompt)
        for current in ('preparation_contract','input_schemas','prepare_sha256','reference_profiles_file','NOT tested'):
            self.assertIn(current,prompt)

    def wave(self):
        root=work();monitor=root/'monitor.json';trace=root/'trace.json'
        publish(monitor,dict(contexts=[dict(capture_id='c',operation='observe',args=[],kwargs={},observation=dict(value=1))]))
        publish(trace,dict(monitor_ref=str(monitor)))
        return root,monitor,trace,trace_row(trace,monitor)

    def test_original_trace_projection_checked_before_new_and_cached_indexes(self):
        from policies.ours.tool_pool.context_index import merge_contexts
        from policies.ours.tool_pool.interpretation import validate_wave
        for damage in ('trace','monitor','index','missing-proof'):
            root,monitor,trace,row=self.wave();wave=dict(rows=[row,dict(row,program_id='legal-view')])
            original=trace.read_bytes();index=merge_contexts([wave],root/'merged')
            self.assertEqual(len(index),1);validate_wave(wave)
            if damage=='trace':trace.unlink();trace.write_text('{}')
            elif damage=='monitor':monitor.unlink();monitor.write_text('{}')
            elif damage=='index':
                value=read_json(index.path);value['entries'][0]['seed']=99;index.path.unlink();index.path.write_text(json.dumps(value))
            else:wave['rows']=[{k:v for k,v in row.items() if k!='execution_record'}]
            with self.assertRaises((RuntimeError,KeyError)):merge_contexts([wave],root/'merged')
            if damage!='trace':self.assertEqual(trace.read_bytes(),original)

    def test_bootstrap_one_pass_retains_distinct_example_and_summary_selection(self):
        from policies.ours.tool_pool.views import bootstrap_summary
        class Index(list):
            loads=0
            def load(self,row,**kwargs):self.loads+=1;return row
        contexts=Index([dict(execution_id='e',seed=1,capture_id=str(n),operation=op,
            context=dict(operation=op,args=[],kwargs={},**value)) for n,(op,value) in enumerate([
                ('first',{}),('second',dict(observation=2)),('first',dict(observation=1))])])
        wave=dict(rows=[dict(seed=1,execution_id='e',task_outcome='failure',progress=0,calls=[])])
        baseline,examples=bootstrap_summary(wave,contexts)
        self.assertEqual(list(examples),['first','second']);self.assertNotIn('observation',json.loads(examples['first']))
        self.assertEqual(baseline['public_operations']['first']['capture_id'],'2');self.assertEqual(contexts.loads,3)
        measure('bootstrap_counts',dict(new_loads=contexts.loads,old_five_direction_loads=25,summary=baseline))

    def test_zero_work_skips_contexts_and_active_packets_stay_parallel(self):
        from policies.ours.tool_pool.controller import _search_directions
        from policies.ours.tool_pool.config import DIRECTIONS
        root=work();service=SimpleNamespace(root=root,contexts=MagicMock(),packet=MagicMock())
        budgets={q:dict(inner_cap=0) for q in DIRECTIONS}
        self.assertEqual(_search_directions(service,1,[],None,{},budgets),{})
        service.contexts.assert_not_called();service.packet.assert_not_called()
        barrier=threading.Barrier(len(DIRECTIONS));entered=[]
        def packet(waves,q,*args):
            entered.append(q);barrier.wait(timeout=10)
            return dict(history=dict(traces=[{}]),formal_tools={}),{}
        service.packet.side_effect=packet
        budgets={q:dict(inner_cap=1) for q in DIRECTIONS}
        with patch('policies.ours.tool_pool.controller.Direction') as direction:
            direction.return_value.run.return_value={}
            _search_directions(service,2,[],None,{},budgets)
        self.assertEqual(set(entered),set(DIRECTIONS));service.contexts.assert_called_once()

    def test_demand_preparation_loads_each_success_once_and_restores_without_preparer(self):
        from test_a12_demand_protocol import setup_stage
        from policies.ours.tool_pool.preparation import prepare
        from policies.ours.tool_pool.context_index import ContextIndex
        from policies.ours.tool_pool.sandbox import IsolatedCalls
        root,cfg,workspace,index=setup_stage(count=12);original=ContextIndex.load;loads=[]
        def load(instance,row,**kwargs):loads.append(row['entry_id']);return original(instance,row,**kwargs)
        with patch.object(ContextIndex,'load',load),patch.object(IsolatedCalls,'execute',return_value=dict(status='ok',output=dict(value=1))) as execute:
            result=prepare(cfg,workspace,None)
            self.assertEqual(result['case_count'],4);self.assertEqual(len(loads),4);self.assertEqual(execute.call_count,4)
            prepare(cfg,workspace,None);self.assertEqual(len(loads),4);self.assertEqual(execute.call_count,4)
        measure('preparation_counts',dict(candidates=12,accepted=4,old_success_loads=8,new_success_loads=4,preparer_calls=4))

    def test_reference_payloads_reload_with_independent_values_and_light_index_reuse(self):
        from test_a2_self_test import fixture
        from policies.ours.tool_pool.facts import SealedEvidence
        from policies.ours.privileged import output
        root=work();source,sample=fixture(root)
        evidence=SealedEvidence(source);actual=output.np.load;count=[]
        self.assertIs(evidence.index,evidence.index)
        def decode(*args,**kwargs):count.append(1);return actual(*args,**kwargs)
        with patch.object(output.np,'load',side_effect=decode):
            first=evidence.read(sample,'get_body_velocity',['item'])
            first['linear_world_m_s']=np.array([99,99,99])
            second=evidence.read(sample,'get_body_velocity',['item'])
        self.assertEqual(second['linear_world_m_s'][0],1);self.assertEqual(len(count),2)
        self.assertTrue(np.array_equal(SealedEvidence(source).read(sample,'get_body_velocity',['item'])['linear_world_m_s'],second['linear_world_m_s']))
        query=next(q for q in sample['queries'] if q['method']=='get_body_velocity')
        path=Path(source['private_fact_index']).parent/query['manifest'];npz=path.parent/'arrays.npz'
        npz.unlink();npz.write_bytes(b'changed')
        with self.assertRaises(RuntimeError):evidence.read(sample,'get_body_velocity',['item'])
        with self.assertRaises(RuntimeError):SealedEvidence(source).read(sample,'get_body_velocity',['item'])
        measure('reference_counts',dict(repeated_queries=2,npz_loads=len(count),scope='no payload/array memo'))

    def test_trajectory_loads_colliders_once_and_matches_point_checks(self):
        from policies.ours.inner.measurements import candidate_trajectory_check,candidate_pose_check
        scene=SimpleNamespace(get_collision_geometry=MagicMock(return_value=SimpleNamespace(data=dict(shapes=[dict(prim_path='box',bounds_world=[[0,0,0],[1,1,1]])]))))
        points=np.array([[2,2,2],[.5,.5,.5],[3,3,3.]])
        result=candidate_trajectory_check(scene,points);self.assertEqual(result['first_violation_index'],1)
        scene.get_collision_geometry.assert_called_once()
        self.assertFalse(candidate_pose_check(scene,dict(position=points[1]))['collision_free_at_point'])
        measure('collider_counts',dict(points=3,old_loads=3,new_loads=1,result=result))

    def test_shared_npz_hashed_once_per_finalize_without_cross_batch_digest_cache(self):
        from test_capture_budget_resume import CaptureBudgetResume
        from policies.ours.tool_pool import checksums
        actual=hashlib.file_digest;hashed=[]
        def count(stream,*args,**kwargs):
            hashed.append(Path(stream.name));return actual(stream,*args,**kwargs)
        with patch.object(checksums.hashlib,'file_digest',side_effect=count):
            recorder,entries,arrays=CaptureBudgetResume().record(True)
        npz=[p for p in hashed if p.suffix=='.npz']
        self.assertEqual(len(npz),1);self.assertEqual([e['status'] for e in entries],['ok','ok'])
        path=npz[0];path.write_bytes(b'changed')
        self.assertNotEqual(checksums.FileDigests()(path),entries[0]['files_sha256']['arrays.npz'])
        measure('digest_counts',dict(readings=len(entries),old_npz_hashes=2,new_npz_hashes=1,hash_bytes=sum(p.stat().st_size for p in hashed)))

    def test_a12_infrastructure_stops_fixtures_draft_error_continues(self):
        from test_a2_self_test import A2SelfTest
        for status,expected,state in [('infrastructure_error',1,'incomplete'),('error',2,'complete')]:
            workspace,*_=A2SelfTest().package()
            fixtures=workspace/'outputs/fixtures.jsonl'
            fixtures.write_text(''.join(json.dumps(dict(case_ref='case_01',output=dict(score=n)))+'\n' for n in [1,2]))
            script='''import sys,json
sys.path.insert(0,'inputs')
import self_test as t
calls=[]
def invoke(mode,*args,**kwargs):
 calls.append(mode)
 if mode=='import':return {'status':'ok'}
 if len(calls)==2:return {'status':sys.argv[1],'error':'injected worker boundary'}
 return {'status':'ok','assessment':{'score':3,'ready':False}}
t.isolated_call=invoke
rc=t.run_a2_tests('outputs/submission',fixtures='outputs/fixtures.jsonl',out='outputs/self_test/fault')
open('outputs/calls.json','w').write(json.dumps(calls))
raise SystemExit(rc)
'''
            result=subprocess.run([PYTHON,'-B','-c',script,status],cwd=workspace,capture_output=True,text=True)
            summary=read_json(workspace/'outputs/self_test/fault/summary.json')
            self.assertEqual(summary['state'],state,result.stderr)
            self.assertEqual(read_json(workspace/'outputs/calls.json').count('critic'),expected)
            self.assertEqual(summary['counts']['error'],1)
            if state=='incomplete':self.assertGreater(summary['counts']['not_run'],0)

    def test_declared_helper_paths_do_not_walk_snapshots_and_all_roots_are_checked(self):
        from test_codex_fixes import batch_workspace
        workspace=batch_workspace(dict(one='def run(inputs):return {"score":2}'))
        script='''import sys,json
from pathlib import Path
sys.path.insert(0,'inputs')
import self_test as t
Path.rglob=lambda *args:(_ for _ in ()).throw(AssertionError('unexpected recursive scan'))
raise SystemExit(t.run_batch('A3','outputs/submission',out='outputs/self_test/no_scan'))
'''
        result=subprocess.run([PYTHON,'-B','-c',script],cwd=workspace,capture_output=True,text=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stderr+result.stdout)
        summary=json.loads(result.stdout);self.assertEqual(summary['candidates'][0]['score_q'],2000000)
        timing=list((workspace/'outputs/self_test/no_scan/calls').glob('*/parent_timing.json'))
        self.assertEqual(len(timing),3)
        self.assertTrue(all(read_json(p)['wall_seconds']>0 for p in timing))
        measure('cpu_worker_timing',dict(wall_seconds=sum(read_json(p)['wall_seconds'] for p in timing),
            overlapping_parent_timings=[read_json(p) for p in timing],scope='one import + one tool + one critic; real CPU isolation'))

    def test_worker_diagnostics_do_not_change_formal_result_or_call_identity(self):
        from policies.ours.tool_pool.sandbox import IsolatedCalls
        calls=IsolatedCalls(work(),python=PYTHON)
        values=[dict(status='error',error='submitted error',timing=dict(function_seconds=t)) for t in (1.,2.)]
        with patch.object(calls,'call',side_effect=values) as dispatch:
            first=calls.execute('tool','def run(inputs): raise ValueError()',dict(inputs={}))
            second=calls.execute('tool','def run(inputs): raise ValueError()',dict(inputs={}))
        self.assertEqual(first,second);self.assertNotIn('timing',first)
        self.assertEqual(dispatch.call_args_list[0].kwargs['call_id'],dispatch.call_args_list[1].kwargs['call_id'])


class EffectiveConfig(unittest.TestCase):
    def test_real_flock_checks_current_endpoint_and_gpu_after_owner_verification(self):
        import fcntl
        from scripts import benchmark
        root=work();lock=root/'active.lock'
        old=dict(model=dict(endpoints=['http://127.0.0.1:39001']),runtime=dict(gpu_groups=[[0]]),selected_tasks=[{}])
        current=dict(model=dict(endpoints=['http://127.0.0.1:39002']),runtime=dict(gpu_groups=[[1]]),selected_tasks=[{}])
        publish(root/'resolved.json',old);publish(root/'invocations/current/resolved.json',current)
        publish(root/'run.json',dict(status='running',pid=os.getpid(),process_start_ticks=benchmark.process_start_ticks(os.getpid()),
            gpu_groups=[[1]],resolved_config='invocations/current/resolved.json'))
        actual=Path.read_text
        with lock.open('a') as owner:
            fcntl.flock(owner,fcntl.LOCK_EX|fcntl.LOCK_NB)
            stat=os.fstat(owner.fileno())
            def proc_locks(path,*args,**kwargs):
                if str(path)=='/proc/locks':
                    return f'1: FLOCK ADVISORY WRITE {os.getpid()} {os.major(stat.st_dev):02x}:{os.minor(stat.st_dev):02x}:{stat.st_ino} 0 EOF\n'
                return actual(path,*args,**kwargs)
            with patch.object(Path,'read_text',proc_locks):
                disjoint=dict(model=old['model'],runtime=dict(gpu_groups=[[2]]),selected_tasks=[{}])
                with benchmark.benchmark_lease(disjoint,root,lock_path=lock,resource_dir=root/'resource-locks'):pass
                for config in (dict(disjoint,model=current['model']),dict(disjoint,runtime=current['runtime'])):
                    with self.assertRaisesRegex(RuntimeError,'overlap'):
                        with benchmark.benchmark_lease(config,root,lock_path=lock,resource_dir=root/'resource-locks'):pass

    def test_effective_pointer_controls_current_resources_with_strict_legacy_boundary(self):
        from scripts.benchmark import read_effective_run_config,resource_keys
        root=work();old=dict(model=dict(endpoints=['http://127.0.0.1:39001']),runtime=dict(gpu_groups=[[0]]),selected_tasks=[{}])
        new=dict(model=dict(endpoints=['http://127.0.0.1:39002']),runtime=dict(gpu_groups=[[1]]),selected_tasks=[{}])
        publish(root/'resolved.json',old);publish(root/'invocations/current/resolved.json',new)
        record=dict(resolved_config='invocations/current/resolved.json',gpu_groups=[[1]])
        actual=read_effective_run_config(root,record)
        self.assertEqual(actual,new);self.assertNotIn('model:127.0.0.1:39001',resource_keys(actual))
        self.assertIn('model:127.0.0.1:39002',resource_keys(actual));self.assertEqual(read_json(root/'resolved.json'),old)
        self.assertEqual(read_effective_run_config(root,dict(gpu_groups=[[2]]))['runtime']['gpu_groups'],[[2]])
        for value in ('',None,'../resolved.json','missing.json','invocations/missing/resolved.json'):
            with self.subTest(value=value),self.assertRaises((ValueError,OSError)):
                read_effective_run_config(root,dict(record,resolved_config=value))
        with self.assertRaises(ValueError):read_effective_run_config(root,dict(record,gpu_groups=[[0]]))
