"""Stage-local identity and native start/resume branches; provider transport mocked."""

import io
import threading
import time
import unittest
from unittest.mock import MagicMock, patch
from pathlib import Path
from test_tool_pool import work
from policies.ours.tool_pool.agent import Stages
from policies.ours.tool_pool.storage import identity, publish, read_json
from robolab.benchmark.codex_cli_agent import _CodexAppServerSession
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from policies.ours.tool_pool.native import NativeTrials,sha_file
from policies.ours.tool_pool.storage import publish,read_json,identity,encode
from robolab.benchmark import codex_runtime as runtime
from robolab.benchmark import process_job, codex_cli_agent as cli, codex_runtime as runtime, cuda_mps
from test_tool_pool import work, PYTHON, sealed_bundle, stopped_attempt, trace_row
from test_tool_pool import work, PYTHON, sealed_bundle, trace_row
from test_tool_pool import work,PYTHON,sealed_bundle
from unittest.mock import patch
import json
import os
import sys
import yaml
from test_offline_scoring import batch_workspace


class StageSessions(unittest.TestCase):
    def test_runtime_does_not_resume_first_stage_placeholder_but_does_resume_recovery(self):
        from robolab.benchmark.codex_runtime import run_codex_task
        root = work()
        for turn, session_id, expected in ((1, "logical-placeholder", None), (2, "real-native", "real-native")):
            with self.subTest(turn=turn), \
                 patch("robolab.benchmark.codex_runtime.run_codex_cli_agent",
                       return_value=(0, {"session_id": "real-native", "usage_unknown": False})) as native, \
                 patch("robolab.benchmark.codex_runtime.finish_workspace_jobs"), \
                 patch("robolab.benchmark.codex_runtime.close_codex_cli_session"):
                run_codex_task(model_config={"max_tokens": 100, "executable": "unused"}, prompt="fixture",
                    model="fixture", reasoning_effort="low", workspace=root, role_root=root/"conversation",
                    turn=turn, session_id=session_id, response_path=root/f"response_{turn}.json",
                    log_path=root/f"runtime_{turn}.log", environment={},
                    request_policy={"time_budget": {"stage_seconds": 30}, "deadline_at": time.time()+30,
                                    "required_files": []})
                self.assertEqual(native.call_count, 1)
                self.assertEqual(native.call_args.kwargs["session_id"], expected)

    def test_native_constructor_uses_start_and_resume_branches(self):
        # Execute the actual constructor branches; no Codex/model process starts.
        root = work()
        for thread in (None, "native-thread"):
            with self.subTest(thread=thread):
                process = MagicMock(stderr=io.BytesIO())
                with patch("robolab.benchmark.codex_cli_agent.subprocess.Popen", return_value=process), \
                     patch("robolab.benchmark.codex_cli_agent.shutil.which", return_value="/usr/bin/true"), \
                     patch.object(_CodexAppServerSession, "_drain_stderr"), \
                     patch.object(_CodexAppServerSession, "_notify"), \
                     patch.object(_CodexAppServerSession, "_request",
                                  return_value={"thread": {"id": "native-thread"}}) as request:
                    session = _CodexAppServerSession(
                        workspace=root, private_home=root, temp_dir=root, model="fixture",
                        reasoning_effort="low", executable="/usr/bin/true", environment={},
                        thread_id=thread, disable_builtin_tools=True,
                    )
                    session._stderr_thread.join()
                methods = [call.args[0] for call in request.call_args_list]
                self.assertEqual(methods, ["initialize", "thread/resume" if thread else "thread/start"])
                self.assertEqual(session.thread_id, "native-thread")

    def test_stage_reconnect_preserves_thread_files_scratch_and_remaining_budget(self):
        stages = Stages(work()/"ours/tasks/fixture", {}, 3000, threading.Event())
        calls, now = [], [100.]
        def backend(job, *, workspace, budget, conversation, purpose, **kwargs):
            budget.clock = lambda: now[0]
            turn = stages.backend.conversation_turn(conversation, job)
            calls.append((turn, budget.snapshot(), workspace))
            budget.reserve(job, input_hash=job, purpose=purpose)
            budget.start(job)
            if purpose == "business":
                (workspace/"outputs/submission/file.py").write_text("# unfinished")
                scratch = stages.root/"stages"/conversation/"scratch"
                (scratch/"marker").write_text("same stage")
                publish(Path(turn["conversation_root"])/"native_thread.json",
                        {"session_id": "real-native"})
                publish(stages.backend.root/"calls"/identity(job)/"response.json",
                        {"payload": {"session_id": "real-native"}})
                now[0] += 5
                budget.finish(job, stopped_at=now[0], process_tree_stopped=True)
                return dict(process_stop_cause="worker_error", process_tree_stopped=True,
                    model_response={"payload": {"session_id": "real-native", "terminal_reason": "api_error"}})
            self.assertEqual(turn["session_id"], "real-native")
            self.assertEqual(budget.snapshot()["remaining_seconds"], 2995)
            self.assertEqual((workspace/"outputs/submission/file.py").read_text(), "# unfinished")
            self.assertEqual((stages.root/"stages"/conversation/"scratch/marker").read_text(), "same stage")
            (workspace/"outputs/submission/file.py").write_text("pass")
            now[0] += 2
            budget.finish(job, stopped_at=now[0], process_tree_stopped=True)
            return dict(process_stop_cause="returned", process_tree_stopped=True)
        with patch.object(stages.backend, "run", side_effect=backend):
            for _ in range(2):
                stages.run("outer_01/analysis", "A12", {})
        self.assertEqual(len(calls), 2)
        self.assertEqual([x[0]["turn"] for x in calls], [1,2])
        self.assertEqual(calls[0][2], calls[1][2])

    def test_legacy_frozen_input_is_not_migrated_to_new_conversation(self):
        stages = Stages(work()/"ours/tasks/fixture", {}, 30, None)
        stage = "outer_01/analysis"
        base = stages.root/"stages"/stage
        workspace = base/"workspace/inputs";workspace.mkdir(parents=True)
        publish(workspace/"stage_context.json", {})
        (base/"prompt.txt").write_text("original")
        publish(base/"capability.json", dict(stage=stage, role="A12", files={}))
        with patch.object(stages.backend, "run") as run:
            with self.assertRaisesRegex(RuntimeError, "incompatible issued stage runtime"):
                stages.run(stage, "A12", {})
            run.assert_not_called()
        self.assertNotIn("conversation", read_json(base/"capability.json"))
        self.assertFalse((base/"budget.json").exists())

PROJECT = Path(__file__).resolve().parents[3]


class CodexConfiguration(unittest.TestCase):
    def test_workspace_python_imports_do_not_dirty_submission_with_bytecode(self):
        from robolab.benchmark.model_runtime import backend_environment
        from robolab.benchmark.readonly_evidence import bind_task_tmp
        from robolab.benchmark.workspace_tools import execute_workspace_tool
        root = work()
        workspace = root / "workspace"
        (workspace / "inputs").mkdir(parents=True)
        submission = workspace / "outputs/submission"
        submission.mkdir(parents=True)
        source = submission / "neutral_module.py"
        source.write_text("VALUE = 17\n")
        original = source.read_bytes()
        bind_task_tmp(workspace, root / "scratch")
        command = ("PYTHONPATH=outputs/submission python -c "
                   "'import sys, neutral_module; print(sys.dont_write_bytecode, neutral_module.VALUE)'")
        with patch.dict(os.environ, dict(backend_environment(dict(provider="codex_cli"), {}),
                                        PYTHONDONTWRITEBYTECODE="0")):
            for _ in range(2):
                result = json.loads(execute_workspace_tool(workspace, "bash", json.dumps(dict(command=command))))
                self.assertEqual(result["returncode"], 0, result)
                self.assertEqual(result["stdout"], "True 17\n")
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual([p.relative_to(submission).as_posix() for p in submission.rglob("*")],
                         ["neutral_module.py"])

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


class CodexBoundaries(unittest.TestCase):
    def test_cancel_while_waiting_for_conversation_cannot_submit_business_job(self):
        from policies.ours.tool_pool.agent import ModelCalls
        from robolab.benchmark.budget_handle import BudgetHandle
        root=work();event=threading.Event();calls=ModelCalls(root/'model',dict(provider='codex_cli'),cancelled=event)
        budget=BudgetHandle(root/'budget.json',budget_id='same-stage',seconds=30)
        def conversation(*args):event.set();return {}
        with patch.object(calls,'conversation_turn',side_effect=conversation),patch.object(calls.jobs,'submit') as submit:
            with self.assertRaisesRegex(InterruptedError,'conversation'):
                calls.run('one-business',workspace=root,prompt='original',system_prompt='role instructions',budget=budget,purpose='business',conversation='outer_01/analysis')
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
            seen.append((purpose,prompt,workspace,budget.path,before['remaining_seconds'],turn,kwargs['system_prompt']))
            response=calls.root/'calls'/identity(job)/'response.json'
            payload=dict(terminal_reason='cli_error' if len(seen)==1 else 'completed',
                         native_turn_state='not_submitted' if len(seen)==1 else 'ended',
                         session_id=None if len(seen)==1 else 'first-real-thread')
            publish(response,dict(payload=payload))
            if len(seen)>1:(workspace/'outputs/submission/tool.py').write_text('pass')
            return dict(process_stop_cause='worker_error' if len(seen)==1 else 'returned',
                        process_tree_stopped=True,model_response=read_json(response),model_response_ref=str(response))
        with patch.object(stage.backend,'run',side_effect=run),patch.object(stage,'continue_stage') as gate:
            for _ in range(2):stage.run('outer_01/analysis','A12',{})
        self.assertEqual([r[0] for r in seen],['business','infrastructure_recovery'])
        self.assertEqual(seen[0][1:4],seen[1][1:4])
        self.assertEqual(seen[0][6],seen[1][6])
        self.assertIn('a12_guide_prepare',seen[1][6])
        self.assertLess(seen[1][4],seen[0][4])
        self.assertEqual((seen[1][5]['turn'],seen[1][5]['session_id']),(2,None))
        self.assertEqual(gate.call_count,4)

    def test_missing_native_thread_is_not_a_bootstrap_recovery_without_proof(self):
        from policies.ours.tool_pool.agent import ModelCalls, Stages
        for state in ('unresolved','ended',None):
            with self.subTest(state=state):
                root=work();calls=ModelCalls(root/'model',dict(provider='codex_cli'))
                calls.conversation_turn('outer_01/analysis','first')
                publish(calls.root/'calls'/identity('first')/'response.json',
                        dict(payload=dict(native_turn_state=state,session_id=None)))
                with self.assertRaisesRegex(RuntimeError,'identity lost'):
                    calls.conversation_turn('outer_01/analysis','second')
        stage=Stages(work(),dict(provider='codex_cli'),3000,None)
        result=dict(process_stop_cause='worker_error',process_tree_stopped=True,
                    model_response=dict(payload=dict(terminal_reason='cli_error',native_turn_state='ended',session_id=None)))
        with patch.object(stage.backend,'run',return_value=result) as dispatch:
            with self.assertRaisesRegex(RuntimeError,'interrupted'):stage.run('outer_01/analysis','A12',{})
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
            with self.assertRaisesRegex(RuntimeError,'paused'):stages.run('outer_01/problems/p01/inner_01','A3',{},accept=accept)
        self.assertEqual(len(dispatched),1);self.assertEqual(len(accepted),1)
        self.assertTrue((root/'stages/outer_01/problems/p01/inner_01/acceptance.json').exists())
        def confirm(state):state['confirmed']=True;return state
        with patch.object(stages.backend,'run',side_effect=AssertionError('no redispatch')),patch.object(runtime,'release_lease',side_effect=confirm),patch.object(runtime,'finish_workspace_jobs'):
            stages.run('outer_01/problems/p01/inner_01','A3',{},accept=accept)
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
                with self.assertRaisesRegex(RuntimeError,'paused'):stages.run('outer_01/problems/p01/inner_01','A3',{})
        self.assertEqual(len(dispatched),1)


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
