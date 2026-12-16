import json, threading, unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from policies.ours.tool_pool.agent import Stages, A2RepairableError, DeliveryError, final_stage_delivery, require_active_stage, a2_job_chain
from policies.ours.tool_pool.delivery import A2_PREPARED_FILES
from policies.ours.tool_pool.storage import publish, read_json, identity

class A2Repair(unittest.TestCase):
 def run_stage(self, tmp, failures=0, provider='deepseek_harness', missing='submit.json', exhaust=False, interrupt_repair=False, native_session=True, cleanup_error=False, crash_before_repair=False, output_limits=0, deadline_cancel=False):
  root=Path(tmp)/'execution/ours/tasks/test';stages=Stages(root,{'provider':provider},100,threading.Event())
  stage='outer_01/problems/p01/target_critic';path=root/'stages'/stage
  calls=[]
  crash_pending=[crash_before_repair]
  def backend(job,workspace,budget,purpose,conversation,prompt,parent_job,repair_index,**kwargs):
   require_active_stage(path)
   if purpose=="repair" and crash_pending[0]:
    crash_pending[0]=False
    raise RuntimeError("simulated crash before repair dispatch")
   if exhaust:budget.clock=lambda:100.
   turn=stages.backend.conversation_turn(conversation,job)
   calls.append(dict(job=job,purpose=purpose,conversation=conversation,prompt=prompt,workspace=workspace,
                     budget_id=budget.snapshot()['budget_id'],repair_index=repair_index,session=turn['session_id']))
   budget.reserve(job,input_hash=job,purpose=purpose);budget.start(job)
   submission=workspace/'outputs/submission'
   for name in A2_PREPARED_FILES:(submission/name).write_text('{}' if name.endswith('.json') else '# test')
   (submission/'submit.json').write_text('{"status":"prepared"}')
   if missing=='notes':
    (submission/'direction_notes.json').write_text(json.dumps({'known_issues':42 if repair_index < failures else ['fixed']}))
   elif repair_index < failures:
    if missing=='blocked':(submission/'submit.json').write_text('{"status":"blocked"}')
    elif missing=='receipt':pass
    else:(submission/missing).unlink()
   native='original-native-session'
   if native_session:publish(Path(turn['conversation_root'])/'native_thread.json',dict(session_id=native))
   response=stages.backend.root/'calls'/identity(job)/'response.json'
   payload={'session_id':native if native_session else None,'terminal_reason':'api_error' if interrupt_repair and purpose=='repair' else 'completed'}
   if len(calls)<=output_limits:
    payload.update(terminal_reason='cli_error', result='Incomplete response returned, reason: max_output_tokens')
   if deadline_cancel:payload['terminal_reason']='cancelled'
   publish(response,dict(payload=payload))
   if exhaust:budget.clock=lambda:200.
   budget.finish(job,stopped_at=budget.clock(),process_tree_stopped=True)
   return dict(process_stop_cause='timeout' if deadline_cancel else 'worker_error' if payload['terminal_reason']!='completed' else 'completed',process_tree_stopped=True,
    model_response={'payload':payload},model_response_ref=str(response))
  stages.backend.run=backend
  accepted=[]
  def accept(archive):accepted.append(archive);return archive
  def receipts(cap,archive):
   if missing=='receipt' and len(calls)<=failures:raise A2RepairableError('missing receipt',reason_code='receipt_required')
  contexts=[patch('policies.ours.tool_pool.agent.stage_runtime_revision',return_value='revision'),
            patch('policies.ours.tool_pool.trusted_checks.require_receipts',side_effect=receipts),
            patch.object(stages,'continue_stage',side_effect=RuntimeError('cleanup unconfirmed') if cleanup_error else None)]
  import contextlib
  with contextlib.ExitStack() as stack:
   for c in contexts:stack.enter_context(c)
   try:result=stages.run(stage,'A2',{},accept=accept,host_tools={'role':'A2','stage':stage,'root':str(path/'preparation')})
   except DeliveryError as e:result=e
   except RuntimeError as e:
    if not crash_before_repair:raise
    result=e
   return stages,path,calls,result,accepted
 def test_cancelled_at_supervisor_deadline_fails_only_this_problem(self):
  from policies.ours.tool_pool.evaluation_repair import verify_problem_failure
  with TemporaryDirectory(dir="/data-training/lyt/outputs") as tmp:
   for expected in (1,0):
    _,path,calls,error,accepted=self.run_stage(tmp,provider='codex_cli',exhaust=True,deadline_cancel=True)
    self.assertEqual(len(calls),expected)
    self.assertFalse(accepted)
    self.assertEqual(verify_problem_failure(path,error)['final_reason'],'stage_time_exhausted')
 def test_initial_and_two_same_session_repairs_both_providers(self):
  for provider in ['codex_cli','deepseek_harness']:
   for failures in [0,1,2]:
    with self.subTest(provider=provider,failures=failures),TemporaryDirectory(dir="/data-training/lyt/outputs",prefix="ours-score-ready-test-") as tmp:
     stages,path,calls,result,accepted=self.run_stage(tmp,failures,provider)
     self.assertNotIsInstance(result,Exception);self.assertEqual(len(calls),failures+1)
     self.assertEqual([c['repair_index'] for c in calls],list(range(failures+1)))
     self.assertEqual(len({c['budget_id'] for c in calls}),1);self.assertEqual(len({c['workspace'] for c in calls}),1)
     for c in calls[1:]:
      self.assertEqual(c['session'],'original-native-session');self.assertLess(len(c['prompt']),1800);self.assertNotIn('##',c['prompt'])
     final=final_stage_delivery(path,accepted_only=True);self.assertEqual(final['job'],calls[-1]['job'])
     with self.assertRaises(DeliveryError):require_active_stage(path)
 def test_missing_files_blocked_and_receipt_enter_repair(self):
  for missing in ['submit.json','critic.py','blocked','receipt']:
   with self.subTest(missing=missing),TemporaryDirectory(dir="/data-training/lyt/outputs",prefix="ours-score-ready-test-") as tmp:
    stages,path,calls,result,accepted=self.run_stage(tmp,1,missing=missing)
    self.assertEqual(len(calls),2);self.assertEqual(len(accepted),1);self.assertNotIsInstance(result,Exception)
 def test_exhaustion_and_restart_never_dispatches_repair3(self):
  with TemporaryDirectory(dir="/data-training/lyt/outputs",prefix="ours-score-ready-test-") as tmp:
   stages,path,calls,result,accepted=self.run_stage(tmp,3)
   self.assertIsInstance(result,DeliveryError);self.assertIn('a2_repair_exhausted',str(result));self.assertEqual(len(calls),3);self.assertEqual(accepted,[])
   self.assertEqual(a2_job_chain(path)['repair_index'],2)
   with patch('policies.ours.tool_pool.agent.stage_runtime_revision',return_value='revision'),patch.object(stages.backend,'run') as run:
    with self.assertRaisesRegex(DeliveryError,'a2_repair_exhausted'):
     stages.run('outer_01/problems/p01/target_critic','A2',{},host_tools={'role':'A2','stage':'outer_01/problems/p01/target_critic','root':str(path/'preparation')})
    run.assert_not_called()
 def test_chain_forks_tampering_and_seal_change_rejected(self):
  with TemporaryDirectory(dir="/data-training/lyt/outputs",prefix="ours-score-ready-test-") as tmp:
   stages,path,calls,result,accepted=self.run_stage(tmp,2)
   rogue=path/'attempts/orphan';rogue.mkdir()
   with self.assertRaisesRegex(RuntimeError,'orphan'):a2_job_chain(path)
   rogue.rmdir()
   rejection=path/'rejection.json';original=read_json(rejection);bad=dict(original,repair=dict(original['repair'],index=2));rejection.chmod(0o644);rejection.write_text(json.dumps(bad))
   with self.assertRaises(RuntimeError):a2_job_chain(path)
   rejection.write_text(json.dumps(original))
   (result/'critic.py').chmod(0o644);(result/'critic.py').write_text('changed')
   with self.assertRaisesRegex(RuntimeError,'bytes'):final_stage_delivery(path)

 def test_budget_exhaustion_no_new_repair(self):
  with TemporaryDirectory(dir="/data-training/lyt/outputs",prefix="ours-score-ready-test-") as tmp:
   _,_,calls,result,accepted=self.run_stage(tmp,1,exhaust=True)
   self.assertEqual(len(calls),1);self.assertIsInstance(result,DeliveryError);self.assertIn('stage_time_exhausted',str(result))
 def test_infrastructure_recovery_keeps_repair_index(self):
  with TemporaryDirectory(dir="/data-training/lyt/outputs",prefix="ours-score-ready-test-") as tmp:
   _,path,calls,result,_=self.run_stage(tmp,1,interrupt_repair=True)
   self.assertEqual([c['purpose'] for c in calls],['business','repair','infrastructure_recovery'])
   self.assertEqual([c['repair_index'] for c in calls],[0,1,1]);self.assertEqual(a2_job_chain(path)['reconnects'],1)
 def test_output_limit_retries_in_same_budget_without_using_repair_rounds(self):
  with TemporaryDirectory(dir="/data-training/lyt/outputs",prefix="ours-score-ready-test-") as tmp:
   _,path,calls,result,_=self.run_stage(tmp,provider='codex_cli',output_limits=2)
   self.assertNotIsInstance(result,Exception)
   self.assertEqual([c['purpose'] for c in calls],['business','infrastructure_recovery','infrastructure_recovery'])
   self.assertEqual({c['repair_index'] for c in calls},{0})
   self.assertEqual(len({c['budget_id'] for c in calls}),1)
   self.assertEqual({c['session'] for c in calls[1:]},{'original-native-session'})
   self.assertEqual(a2_job_chain(path)['reconnects'],2)
 def test_missing_native_session_and_cleanup_do_not_dispatch_repair(self):
  for options in [dict(native_session=False),dict(provider='codex_cli',cleanup_error=True)]:
   with self.subTest(options=options),TemporaryDirectory(dir="/data-training/lyt/outputs",prefix="ours-score-ready-test-") as tmp:
    with self.assertRaisesRegex(RuntimeError,'identity lost|cleanup unconfirmed'):
     self.run_stage(tmp,1,**options)
 def test_terminal_before_seal_and_publish_recovery(self):
  for remove_seal in [True,False]:
   with self.subTest(remove_seal=remove_seal),TemporaryDirectory(dir="/data-training/lyt/outputs",prefix="ours-score-ready-test-") as tmp:
    stages,path,calls,result,_=self.run_stage(tmp)
    (path/'acceptance.json').unlink()
    if remove_seal:
     (path/'delivery.json').unlink()
     import shutil
     shutil.rmtree(path/'sealed_submission')
    with self.assertRaises(DeliveryError):require_active_stage(path)
    with patch('policies.ours.tool_pool.agent.stage_runtime_revision',return_value='revision'),patch('policies.ours.tool_pool.trusted_checks.require_receipts'),patch.object(stages.backend,'run') as run:
     value=stages.run('outer_01/problems/p01/target_critic','A2',{},host_tools={'role':'A2','stage':'outer_01/problems/p01/target_critic','root':str(path/'preparation')},accept=lambda p:p)
     run.assert_not_called();self.assertEqual(value,path/'sealed_submission')
    self.assertEqual(final_stage_delivery(path)['status'],'accepted')
 def test_codex_native_constructor_resumes_thread(self):
  import io
  from unittest.mock import MagicMock
  from robolab.benchmark.codex_cli_agent import _CodexAppServerSession
  with TemporaryDirectory() as tmp:
   root=Path(tmp)
   for thread in [None,'native-thread']:
    child=MagicMock(stderr=io.BytesIO())
    with patch('robolab.benchmark.codex_cli_agent.subprocess.Popen',return_value=child),patch('robolab.benchmark.codex_cli_agent.shutil.which',return_value='/usr/bin/true'),patch.object(_CodexAppServerSession,'_drain_stderr'),patch.object(_CodexAppServerSession,'_notify'),patch.object(_CodexAppServerSession,'_request',return_value={'thread':{'id':'native-thread'}}) as request:
     session=_CodexAppServerSession(workspace=root,private_home=root,temp_dir=root,model='fixture',reasoning_effort='low',executable='/usr/bin/true',environment={},thread_id=thread,disable_builtin_tools=True)
     session._stderr_thread.join()
    self.assertEqual([c.args[0] for c in request.call_args_list],['initialize','thread/resume' if thread else 'thread/start'])
 def test_harness_adapter_keeps_binding_and_short_resume_prompt(self):
  import io
  from unittest.mock import MagicMock
  from robolab.benchmark import deepseek_harness_agent as h
  with TemporaryDirectory() as tmp:
   root=Path(tmp);run_messages=[]
   for turn,prompt in [(1,'initial packet'),(2,'short repair feedback'),(3,'short second repair feedback')]:
    child=MagicMock(stdin=io.StringIO(),stdout=io.StringIO(json.dumps({'type':'final','payload':{'is_error':False,'terminal_reason':'completed','result':'done'}})+'\n'))
    child.poll.return_value=0;child.wait.return_value=0
    with patch.object(h,'runtime_paths',return_value=(root/'unused',root/'modules')),patch.object(h,'build_patch',return_value={}),patch.object(h.subprocess,'Popen',return_value=child),patch.object(h,'_record_child_cleanup'):
     rc,payload=h.run_deepseek_harness_agent(prompt=prompt,model='fixture',reasoning_effort='low',workspace=root,role_root=root/'stage',turn=turn,session_id='native-harness-session',timeout_seconds=None,response_path=root/f'response{turn}.json',log_path=root/'adapter.log',environment={'HARNESS_BASE_URL':'http://unused.invalid'},completion_contract={'system_prompt':'stable system'},request_policy={})
    self.assertEqual(rc,0,payload.get('result'))
    message=json.loads(child.stdin.getvalue().splitlines()[0]);run_messages.append(message)
   self.assertEqual([m['resume'] for m in run_messages],[False,True,True]);self.assertEqual([m['prompt'] for m in run_messages],['initial packet','short repair feedback','short second repair feedback'])
 def test_problem_failure_does_not_return_candidates_to_A4(self):
  from types import SimpleNamespace
  from policies.ours.tool_pool import controller
  with TemporaryDirectory() as tmp:
   s=SimpleNamespace(root=Path(tmp),contexts=lambda waves:None,analysis_packet=lambda *args:({},{}),matrix_scores=lambda waves:{},problem_packet=lambda *args:({}, {},None))
   analysis=dict(summary={'manifest_identity':'manifest'},problems=[{'id':'p01'},{'id':'p02'}],anchors={'p01':[],'p02':[]},source_packet={})
   with patch.object(controller,'Analysis') as A,patch.object(controller,'ProblemSearch') as P:
    A.return_value.run.return_value=analysis;P.return_value.prepare_evaluation.side_effect=DeliveryError('a2_repair_exhausted')
    with self.assertRaisesRegex(DeliveryError,'a2_repair_exhausted'):controller._search_problems(s,1,[],None,{})
   analysis['problems']=[]
   with patch.object(controller,'Analysis') as A,patch.object(controller,'preparation_summary',return_value={'problems':[]}),patch.object(controller,'ProblemSearch') as P:
    A.return_value.run.return_value=analysis
    self.assertEqual(controller._search_problems(s,1,[],None,{}),{});P.assert_not_called()

 def test_authorized_but_undispatched_repair_resumes_same_job(self):
  with TemporaryDirectory(dir="/data-training/lyt/outputs",prefix="ours-score-ready-test-") as tmp:
   stages,path,calls,result,_=self.run_stage(tmp,1,crash_before_repair=True)
   self.assertIsInstance(result,RuntimeError);self.assertEqual(len(calls),1)
   authorization=read_json(path/'rejection.json')['repair'];require_active_stage(path)
   with patch('policies.ours.tool_pool.agent.stage_runtime_revision',return_value='revision'),patch('policies.ours.tool_pool.trusted_checks.require_receipts'):
    stages.run('outer_01/problems/p01/target_critic','A2',{},host_tools={'role':'A2','stage':'outer_01/problems/p01/target_critic','root':str(path/'preparation')},accept=lambda p:p)
   self.assertEqual(len(calls),2);self.assertEqual(calls[-1]['job'],authorization['next_job']);self.assertEqual(calls[-1]['repair_index'],1)

 def test_invalid_notes_use_existing_two_repairs_and_preserve_seals(self):
  for failures in [1,2,3]:
   with self.subTest(failures=failures),TemporaryDirectory(dir='/data-training/lyt/outputs',prefix='ours-score-ready-test-') as tmp:
    stages,path,calls,result,accepted=self.run_stage(tmp,failures,missing='notes')
    self.assertEqual(len(calls),min(failures+1,3))
    rejection=read_json(path/'rejection.json')
    self.assertEqual(rejection['reason_code'],'direction_notes_invalid');self.assertEqual(rejection['location']['json_pointer'],'/known_issues')
    self.assertEqual(read_json(path/'sealed_submission/direction_notes.json'),{'known_issues':42})
    if failures<3:
     self.assertNotIsInstance(result,Exception);self.assertEqual(read_json(result/'direction_notes.json'),{'known_issues':['fixed']})
     self.assertEqual(len(accepted),1);self.assertEqual(calls[-1]['session'],'original-native-session')
    else:
     self.assertIsInstance(result,DeliveryError);self.assertEqual(accepted,[])
     with patch('policies.ours.tool_pool.agent.stage_runtime_revision',return_value='revision'),patch.object(stages.backend,'run') as run:
      with self.assertRaisesRegex(DeliveryError,'a2_repair_exhausted'):
       stages.run('outer_01/problems/p01/target_critic','A2',{},host_tools={'role':'A2','stage':'outer_01/problems/p01/target_critic','root':str(path/'preparation')})
      run.assert_not_called()

 def test_notes_seal_errors_precede_receipts_without_hiding_integrity(self):
  from policies.ours.tool_pool.agent import validate_a2_seal
  for raw in ['null','[]','{bad','{"known_issues":42}']:
   for has_receipt in [False,True]:
    with self.subTest(raw=raw,receipt=has_receipt),TemporaryDirectory() as tmp:
     root=Path(tmp);workspace=root/'workspace';sub=workspace/'outputs/submission';sub.mkdir(parents=True)
     for name in A2_PREPARED_FILES:(sub/name).write_text('{"status":"prepared"}' if name=='submit.json' else '{}')
     (sub/'direction_notes.json').write_text(raw);seal=Stages.seal_submission(workspace,root/'attempt','job')
     with patch('policies.ours.tool_pool.trusted_checks.require_receipts',return_value={} if has_receipt else None) as receipts:
      with self.assertRaises(A2RepairableError) as caught:validate_a2_seal(seal.parent,{})
      self.assertEqual(caught.exception.reason_code,'direction_notes_invalid');receipts.assert_not_called()
     notes=seal/'direction_notes.json';notes.chmod(0o644);notes.write_text('{}')
     with self.assertRaises(RuntimeError):validate_a2_seal(seal.parent,{})
     notes.unlink()
     with self.assertRaises(DeliveryError) as caught:validate_a2_seal(seal.parent,{})
     self.assertNotIsInstance(caught.exception,A2RepairableError)
