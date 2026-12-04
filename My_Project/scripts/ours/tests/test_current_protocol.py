"""Regressions for fixed critics, evolutionary selection and minimal program delivery."""

from pathlib import Path
from types import SimpleNamespace
import json
import threading
import unittest
from unittest.mock import patch
from test_tool_pool import work, PYTHON, write_program
from policies.ours.tool_pool.agent import Stages, DeliveryError
from policies.ours.tool_pool.builder import Builder
from policies.ours.tool_pool.config import DEFAULTS
from policies.ours.tool_pool.records import history, rng_for
from policies.ours.tool_pool.pool import Pool
from policies.ours.tool_pool.sandbox import IsolatedCalls
from policies.ours.tool_pool.search import ProblemSearch
from policies.ours.tool_pool.storage import read_json
from policies.ours.tool_pool.services import TaskServices
from policies.ours.tool_pool.controller import run_task, _search_problems
from policies.ours.tool_pool.batch import merge_snapshots
from policies.ours.inner.snapshot import SnapshotScene
from policies.ours.tool_pool.execution import EXECUTION_FIELDS, ExecutionCache, bundle_execution_manifest, execution_key
from policies.ours.tool_pool.monitor import Monitor
from policies.ours.tool_pool.records import aggregate, quantize
from policies.ours.tool_pool.runtime_public import Runtime
from policies.ours.tool_pool.search import ProblemSearch, assessment
from policies.ours.tool_pool.storage import publish, read_json
from robolab.benchmark import cuda_mps, process_job
from test_tool_pool import work, PYTHON, sealed_bundle, stopped_attempt
from unittest.mock import MagicMock, patch
import os
import signal
import subprocess
import time


API = [dict(tool_id="lift2.move@1", name="move")]
PREPARE = 'def prepare_inputs(ctx): return {"value":ctx["observation"]["value"]}\n'
CRITIC = '''def evaluate(output,case,api):
    return {"score":float(output['value']),"measurements":{},"ready":False}
def check_effect(event,api):
    return {"status":"pass","reason":"observed output","measurements":{}}
'''


def indexed(root, contexts):
    from policies.ours.tool_pool.context_index import write_contexts, ContextIndex, VERSION
    from policies.ours.tool_pool.storage import publish, identity
    rows=[]
    for i,c in enumerate(contexts):
        entry=write_contexts(root/f"source{i}", [dict(c["context"],capture_id=c["capture_id"])])["entries"][0]
        source=root/f"source{i}/trace.json";publish(source,c["source"])
        rows.append(dict(entry, data_file=str(root/f"source{i}/contexts.jsonl"), trace_ref=str(source), trace_sha256=__import__("hashlib").sha256(source.read_bytes()).hexdigest(),
                         entry_id=identity([c["execution_id"],c["capture_id"]]),
                         **{k:c[k] for k in ("seed","outcome","program","execution_id")}))
    path=root/"context-index.json";publish(path,dict(version=VERSION,entries=rows))
    return ContextIndex(path)


class ProtocolTests(unittest.TestCase):


    def test_delivery_failure_has_no_agent_retry_but_connection_can_reconnect(self):
        for disconnect in (False,True):
            root=work();stages=Stages(root,{},3000,threading.Event())
            events=[]
            def call(job_id,**kwargs):
                events.append(kwargs['purpose'])
                if disconnect and len(events)==1:
                    return dict(process_stop_cause='worker_error',process_tree_stopped=True,
                        model_response=dict(payload=dict(terminal_reason='cli_error',session_id='known-thread')))
                (kwargs['workspace']/'outputs/submission/draft.json').write_text('{}')
                return dict(process_stop_cause='returned',process_tree_stopped=True)
            stages.backend.run=call
            with self.assertRaises(DeliveryError):
                stages.run('outer_01/analysis','A12',{},accept=lambda draft: (_ for _ in ()).throw(ValueError('missing required function')))
            self.assertEqual(events,['business','infrastructure_recovery'] if disconnect else ['business'])
            self.assertFalse(list((root/'stages').rglob('read_plan.json')))


    def test_pool_atomic_replacement_and_branch_conflicts(self):
        root=work();pool=Pool(root,API)
        versions=[]
        for n in (1,2,3):
            versions.append(pool.store_tool(dict(code=f'def run(x): return {n}',public_dependencies=[]),dict(name=str(n))))
        candidates={v:dict(evaluation='evaluation') for v in versions}
        choices=dict(zip(['one','two','three'],versions))
        first=pool.transaction(pool.initial,candidates,dict(add=['one']), 'wave','stats',selections=choices)
        ends={}
        for name in ('two','three'):
            ends[name]=pool.load(pool.transaction(first,candidates,dict(replace=[dict(old=['one'],new=[name])]),'wave2','stats2',selections=choices))
        merged,conflicts=merge_snapshots(pool.load(first),ends)
        self.assertIn(versions[0],merged['tools'])
        self.assertIn(API[0]['tool_id'],merged['tools'])
        self.assertTrue(conflicts)
        with self.assertRaises(DeliveryError):
            pool.transaction(first,candidates,dict(remove=[API[0]['tool_id']]),'wave','stats',selections=choices)
        self.assertIn(API[0]['tool_id'],pool.load(first)['tools'])

    def test_minimal_program_build_and_real_monitor_effect_interval(self):
        import importlib.util,sys
        from policies.ours.tool_pool.runtime_public import Runtime,dispatch
        from policies.ours.tool_pool.monitor import Monitor
        root=work();pool=Pool(root/'library',API)
        contract=dict(Q=['motion'],primary_Q='motion',primary_goal_ids=[],local_goals=[])
        v=pool.store_tool(dict(code='def run(x): return {"value": x["value"]+1}',prepare=PREPARE,contract=contract,public_dependencies=[]),dict(name='estimate'))
        draft=root/'draft';draft.mkdir()
        (draft/'helpers').mkdir()
        (draft/'helpers/runtime.py').write_text('def passthrough(value): return value\n')
        write_program((draft/'policy.py').parent, 'from helpers.runtime import passthrough\ndef run_task(public,tools):\n    with tools.effect({"observation":{"value":1}}) as scope:\n        output=scope.call("candidate_01")\n        public.move(passthrough(output["value"]))\n', aliases=['candidate_01'])
        offered={v:dict(evaluation='eval',epoch_id='epoch',checkers=[],reference_profiles=[])}
        bundle=Builder(root,pool,dict(public_api=API,dependency_lock_hash='lock')).build(draft,offered,dict(candidate_01=v))
        monitor=Monitor(root/'trace',bundle,lambda *args:None)
        movements=[]
        public=SimpleNamespace(move=lambda value: (movements.append(value),monitor.scopes[monitor.open_scopes[-1]]['event']['operations'].append(dict(name='move',capture_id='move_1'))))
        sys.path.insert(0,str(Path(bundle['files']['policy.py']).parent))
        loaded=[]
        try:
            for name,path in [('tool_'+v,bundle['files']['tool_'+v+'.py']),('prepare_'+v,bundle['files']['prepare_'+v+'.py']),('tested_policy',bundle['files']['policy.py'])]:
                spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec);sys.modules[name]=module;spec.loader.exec_module(module);loaded.append(name)
            monitor.dispatch=lambda site,value:dispatch(site,public,value,bundle['registry'])
            sys.modules['tested_policy'].run_task(public,Runtime(bundle['registry'],monitor.invoke))
        finally:
            sys.path.pop(0)
            for name in loaded:sys.modules.pop(name,None)
            for name in ('helpers.runtime','helpers'):sys.modules.pop(name,None)
        self.assertEqual(movements,[2])
        call=next(iter(monitor.calls.values()))
        self.assertEqual(call['output'],{'value':2})
        self.assertEqual(call['consumers'][0]['operations'][0]['name'],'move')
        self.assertEqual(call['consumers'][0]['uses'],[call['invocation_id']])


class RuntimeContracts(unittest.TestCase):
    def test_a4_published_self_test_checks_explicit_declarations(self):
        from robolab.benchmark.workspace_tools import execute_workspace_tool
        for declaration,valid in ((None,False),({'aliases':['unknown']},False),({'aliases':['available']},True),({'aliases':[]},True)):
            stage=Stages(work()/'task',{},30,threading.Event())
            def backend(job,*,workspace,**kwargs):
                folder=workspace/'outputs/submission/program';folder.mkdir()
                (folder/'policy.py').write_text('def run_task(public,tools): pass')
                if declaration is not None:(folder/'tool_requirements.json').write_text(json.dumps(declaration))
                result=json.loads(execute_workspace_tool(workspace,'bash',json.dumps(dict(command=f'{PYTHON} -B inputs/self_test.py A4 outputs/submission'))))
                self.assertEqual(result['returncode']==0,valid,result)
                if valid:self.assertIn('"format_ok": true',result['stdout'])
                else:self.assertIn('tool_requirements.json',result['stdout']+result['stderr'])
                return dict(process_stop_cause='returned',process_tree_stopped=True)
            with patch.object(stage.backend,'run',backend):
                stage.run('outer_01/programs','A4',dict(formal_tools={'v':dict(selection_name='available')}))

    def test_documented_public_codec_is_available_in_all_real_offline_modes(self):
        from policies.ours.tool_pool.sandbox import IsolatedCalls
        from policies.ours.runtime import restore_public
        calls=IsolatedCalls(work()/'offline',python=PYTHON)
        header='from public_codec import restore_public\n'
        for mode,code,request in [
            ('prepare', 'def prepare_inputs(context): return restore_public(context)\n',
             dict(inputs=dict(value=3))),
            ('tool', 'def run(inputs): return restore_public(inputs)\n',
             dict(inputs=dict(value=3))),
            ('critic', "def evaluate(output, case, api):\n    return {'score': restore_public(output)['value'], 'ready': False, 'measurements': {}}\n",
             dict(inputs=dict(inputs={},context={}),output=dict(value=3),references={},parameters={})),
            ('effect', 'def check_effect(event,api): return {"status":"pass","measurements":restore_public({})}\n',
             dict(inputs=dict(checker_id='check',goal_kind='output_quality',public_context={},
                              checkpoint=dict(reached=True,event={}),subjects=[]),references={},parameters={})),
        ]:
            with self.subTest(mode=mode):
                response=calls.execute(mode,header+code,request)
                self.assertEqual(response['status'],'ok',response)
                if mode in ('prepare','tool'):
                    self.assertEqual(restore_public(response['output']),dict(value=3))

    def test_built_tool_and_preparer_can_import_the_documented_public_codec(self):
        root=work();pool=Pool(root/'library',[])
        header='from public_codec import restore_public\n'
        v=pool.store_tool(dict(code=header+'def run(inputs): return restore_public(inputs)\n',
                              prepare=header+'def prepare_inputs(context): return restore_public(context)\n',
                              contract=dict(primary_Q='motion',Q=['motion'],primary_goal_ids=[],local_goals=[]),
                              public_dependencies=[]),{})
        draft=root/'draft';draft.mkdir()
        write_program((draft/'policy.py').parent, 'def run_task(public,tools):\n with tools.effect({"value":3}) as scope:\n  scope.call("candidate_01")\n', aliases=['candidate_01'])
        offered={v:dict(evaluation='eval',epoch_id='epoch',checkers=[],reference_profiles=[])}
        bundle=Builder(root,pool,dict(public_api=[],dependency_lock_hash='lock')).build(draft,offered,dict(candidate_01=v))
        self.assertIn('public_codec.py',bundle['files'])
        package=Path(bundle['files']['policy.py']).parent
        code=('import sys,importlib;sys.path.insert(0,sys.argv[1]);'
              'from runtime import Runtime;import policy;'
              'registry={"aliases":{"candidate_01":sys.argv[2]},"required_tool_sites":[sys.argv[2]]};'
              'invoke=lambda mode,scope,version,value: value;'
              'policy.run_task(None,Runtime(registry,invoke));'
              'assert importlib.import_module("tool_"+sys.argv[2]).run({"value":3})=={"value":3}')
        result=subprocess.run([PYTHON,'-I','-B','-c',code,str(package),v],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_camera_reference_reports_its_required_public_selectors_in_local_check(self):
        from policies.ours.tool_pool.delivery import critic_config
        from policies.ours.tool_pool.reference_bindings import reference_catalog
        ref=dict(profile='visible_geometry',entity_id='entity')
        with self.assertRaisesRegex(ValueError,'requires camera_binding'):
            critic_config(dict(references=[ref]))
        ref.update(camera_binding='context.input_camera',time_binding='context.input_frame')
        self.assertEqual(critic_config(dict(references=[ref]))['references'][0],ref)
        self.assertIn('required',reference_catalog()['visible_geometry']['selectors']['camera_binding'])

    def test_ordinary_dataclass_tool_imports_in_the_real_offline_worker(self):
        from policies.ours.tool_pool.sandbox import IsolatedCalls
        calls=IsolatedCalls(work()/'offline',python=PYTHON)
        code=('from __future__ import annotations\nfrom dataclasses import dataclass\n'
              '@dataclass\nclass Estimate:\n value: float\n'
              'def run(inputs): return {"value": Estimate(inputs["value"]).value}\n')
        response=calls.execute('tool',code,dict(inputs=dict(value=3)))
        self.assertEqual(response['status'],'ok',response)
        from policies.ours.runtime import restore_public
        self.assertEqual(restore_public(response['output']),dict(value=3))

    def test_a5_invalid_optional_annotations_do_not_abort_valid_pool_operations(self):
        root=work();pool=Pool(root/'library',[])
        v=pool.store_tool(dict(code='def run(x): return x',public_dependencies=[]),{})
        candidates={v:dict(evaluation='eval')}
        for notes in ([],['wrong container'],{'candidate_01':23}):
            result=pool.transaction(pool.initial,candidates,dict(add=['candidate_01'],notes=notes),
                                    'wave','stats',selections={'candidate_01':v})
            self.assertIn(v,pool.load(result)['tools'])
        self.assertTrue(list((root/'library/maintenance_warnings').glob('*.json')))
        with self.assertRaises(ValueError):
            pool.transaction(pool.initial,candidates,dict(add=1),'wave','stats',selections={})

    def test_a12_bad_consumed_field_is_a_delivery_error_before_real_execution(self):
        root=work(); stages=Stages(root,{},3000,threading.Event())
        direction=ProblemSearch.__new__(ProblemSearch)
        def backend(job,**kwargs):
            dst=kwargs['workspace']/'outputs/submission'
            (dst/'critic.json').write_text('{"effects":[{"subject_roles":1}]}')
            (dst/'critic.py').write_text("def evaluate(output, case, api):\n    return {'score': 1, 'ready': False, 'measurements': {}}\n\ndef check_effect(event, api):\n    return {'status': 'pass'}\n")
            return dict(process_stop_cause='returned',process_tree_stopped=True)
        stages.backend.run=backend
        with self.assertRaisesRegex(DeliveryError,'subject_roles must be a list'):
            stages.run('outer_01/analysis','A12',dict(primary_Q='motion'),accept=direction.accept_critic)
        self.assertTrue((root/'stages/outer_01/analysis/rejection.json').exists())

    def test_large_finite_scores_and_seed_means_do_not_use_decimal_context_precision(self):
        for score in (1e30,1e308,10**400):
            self.assertIsNotNone(assessment(dict(status='ok',assessment=dict(score=score,ready=False,measurements={}))))
            total=aggregate([dict(seed=1,score=score),dict(seed=1,score=score),dict(seed=2,score=score)])
            self.assertEqual(total,quantize(score))
        self.assertEqual(quantize('0.0000005'),1)
        self.assertEqual(quantize('-0.0000005'),-1)
        self.assertEqual(aggregate([dict(seed=1,score=2),dict(seed=2)]),1000000)
        self.assertIsNone(assessment(dict(status='ok',assessment=dict(score=float('inf')))))

    def bundles(self):
        root=work();pool=Pool(root/'library',[])
        impl=dict(code='def run(inputs): return inputs',prepare='def prepare_inputs(context): return context',
                  contract=dict(primary_Q='motion',Q=['motion'],local_goals=[],primary_goal_ids=[]),public_dependencies=[])
        version=pool.store_tool(impl,{})
        draft=root/'draft';draft.mkdir()
        write_program((draft/'policy.py').parent, 'def run_task(public,tools):\n name="candidate_"+str(1).zfill(2)\n with tools.effect({}) as scope: scope.call(name,{"value":2})\n', aliases=['candidate_01'])
        builder=Builder(root,pool,dict(public_api=[],dependency_lock_hash='lock'))
        offered={version:dict(evaluation='old',epoch_id='old',checkers=[],reference_profiles=[])}
        first=builder.build(draft,offered,{'candidate_01':version})
        second=builder.build(draft,{version:dict(offered[version],evaluation='new',epoch_id='new')},{'candidate_01':version})
        return root,version,first,second

    def test_dynamic_a4_tool_alias_resolves_and_records_actual_call(self):
        root,v,bundle,_=self.bundles()
        self.assertEqual(bundle['registry']['aliases']['candidate_01'],v)
        monitor=Monitor(root/'monitor',bundle,lambda *args:None)
        monitor.dispatch=lambda site,inputs: inputs
        namespace={};exec(Path(bundle['files']['policy.py']).read_text(),namespace)
        namespace['run_task'](SimpleNamespace(),Runtime(bundle['registry'],monitor.invoke))
        self.assertEqual(len(monitor.calls),1)
        self.assertEqual(next(iter(monitor.calls.values()))['output'],dict(value=2))
        self.assertNotIn('evaluation',repr(monitor.invoke('registry',None,None,{})))

    def test_only_evaluation_metadata_changes_reuse_physical_trial(self):
        root,v,one,two=self.bundles()
        self.assertNotEqual(one['program_hash'],two['program_hash'])
        self.assertEqual(one['hashes']['code.py'],two['hashes']['code.py'])
        task=dict.fromkeys(EXECUTION_FIELDS,'fixed')|dict(task_id='task')
        first=bundle_execution_manifest(one,task,1);second=bundle_execution_manifest(two,task,1)
        self.assertEqual(execution_key(first),execution_key(second))
        calls=[]
        def native(bundle,manifest,directory,sequence):
            calls.append(sequence)
            return dict(execution_key=execution_key(manifest),execution_id='execution',task_id='task',seed_id=1,
                original_execution_manifest=manifest,attempt_sequence=sequence,source_program_hash=bundle['program_hash'],
                trusted_terminal=True,terminal_label='F',process_tree_stopped=True)
        cache=ExecutionCache(root/'cache',run_trial=native,trace_verifier=lambda r:True)
        cache.ensure(one,first);cache.ensure(two,second)
        self.assertEqual(calls,[0])
        two_changed=dict(two,hashes=dict(two['hashes'],**{'policy.py':'changed action bytes'}))
        with self.assertRaisesRegex(RuntimeError,'identity mismatch'):
            bundle_execution_manifest(two_changed,task,1)
        changed=Builder(root,None,dict(dependency_lock_hash='lock')).seal(
            {name:Path(path).read_bytes() for name,path in two['files'].items()}|{'policy.py':'def run_task(public,tools): pass'},two['registry'])
        self.assertNotEqual(execution_key(first),execution_key(bundle_execution_manifest(changed,task,1)))

    def test_unknown_without_scope_proof_is_not_cleared_by_vanished_owners(self):
        root=work();manifest=dict.fromkeys(EXECUTION_FIELDS,'fixed')|dict(task_id='task',seed=1)
        bundle=sealed_bundle(root);calls=[]
        def native(bundle,manifest,directory,sequence):
            calls.append(sequence)
            return dict(execution_key=execution_key(manifest),execution_id=str(sequence),task_id='task',seed_id=1,
                original_execution_manifest=manifest,attempt_sequence=sequence,source_program_hash=bundle['program_hash'],
                trusted_terminal=bool(sequence),terminal_label='F' if sequence else 'UNKNOWN',
                process_tree_stopped=bool(sequence),
                process_owners=[dict(pid=999999999,started='original',boot_id='original')])
        cache=ExecutionCache(root,run_trial=native,trace_verifier=lambda r:True)
        with self.assertRaises(RuntimeError):cache.ensure(bundle,manifest)
        cache.resume=True
        with self.assertRaisesRegex(RuntimeError,'evidence incomplete'):cache.ensure(bundle,manifest)
        self.assertEqual(calls,[0])
        attempt=root/'executions'/execution_key(manifest)/'attempts/0'
        self.assertFalse(read_json(attempt/'record.json')['process_tree_stopped'])
        self.assertFalse((attempt/'recovery_clearance.json').exists())

    def test_snapshot_comparison_uses_execution_not_capture_directory(self):
        root=work()
        def scene(execution,capture):
            return SnapshotScene(dict(root=str(root/capture),execution_id=execution,call_id=capture,
                after=dict(stamp=dict(env_id=0,sim_step=1),queries=[])),phase='after')
        first,last=scene('same','capture_1'),scene('same','capture_2')
        self.assertEqual(last.get_state_transition(first)['entities'],{})
        with self.assertRaises(ValueError):
            scene('different','capture_3').get_state_transition(first)

    def test_supervisor_publishes_failure_without_unbounded_wait(self):
        root=work()
        publish(root/'request.json',dict(job_id='job',request=dict(budget_owner='native_executor',argv=['fake'],cwd=str(root))))
        publish(root/'cancel.json',dict(cancelled=True))
        process=MagicMock(pid=999999);previous={sig:signal.getsignal(sig) for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP)}
        try:
            with patch.object(process_job.ctypes,'CDLL') as libc,patch.object(process_job.subprocess,'Popen',return_value=process),patch.object(process_job,'_stop_tree',return_value=False):
                libc.return_value.prctl.return_value=0
                process_job.supervise(root)
        finally:
            for sig,handler in previous.items():signal.signal(sig,handler)
        process.wait.assert_not_called()
        self.assertFalse(read_json(root/'result.json')['process_tree_stopped'])
        self.assertEqual(read_json(root/'status.json')['phase'],'terminal')

    def test_launch_failure_remains_visible_when_cleanup_is_unconfirmed(self):
        root=work();publish(root/'request.json',dict(job_id='job',request=dict(budget_owner='native_executor',argv=['fake'],cwd=str(root))))
        previous={sig:signal.getsignal(sig) for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP)}
        try:
            with patch.object(process_job.ctypes,'CDLL') as libc,patch.object(process_job.subprocess,'Popen',side_effect=ValueError('original launch failure')),patch.object(process_job,'_stop_tree',return_value=False):
                libc.return_value.prctl.return_value=0;process_job.supervise(root)
        finally:
            for sig,handler in previous.items():signal.signal(sig,handler)
        result=read_json(root/'result.json')
        self.assertIn('original launch failure',result['error']);self.assertIn('could not be fully stopped',result['error'])
        self.assertFalse(result['process_tree_stopped'])

    def test_stalled_cleanup_is_visible_even_if_supervisor_is_alive(self):
        root=work();jobs=process_job.ProcessJobs(root)
        directory=jobs.directory('stalled')
        publish(directory/'owner.json',dict(owner=process_job._process_identity(os.getpid())))
        publish(directory/'status.json',dict(phase='cleanup',deadline_at=time.time()-10))
        state=jobs.query('stalled')
        self.assertEqual(state['state'],'stalled');self.assertIn('deadline',state['error'])

    def test_native_supervisor_never_signals_cuda_descendants_directly(self):
        root=work();live={100,101};signals=[];clock=[0.]
        def now():
            clock[0]+=.5
            return clock[0]
        def send(pid,sig):
            signals.append((pid,sig));live.discard(pid)
        with patch.object(process_job,'_descendants',side_effect=lambda pid:set(live)), \
                patch.object(process_job,'_process_identity',side_effect=lambda pid:dict(pid=pid) if pid in live else None), \
                patch.object(process_job.os,'waitpid',return_value=(0,0)), \
                patch.object(process_job.os,'kill',side_effect=send), \
                patch.object(process_job.time,'monotonic',side_effect=now), \
                patch.object(process_job.time,'sleep'):
            stopped=process_job._stop_tree(mps_record=dict(log=str(root)),worker_pid=100)
        self.assertFalse(stopped)
        self.assertEqual(signals,[(100,signal.SIGTERM)])
        self.assertIn(101,live)

    def test_mps_command_timeout_is_bounded_and_retains_outputs(self):
        root=work();start=time.monotonic()
        with self.assertRaises(subprocess.TimeoutExpired):
            cuda_mps._run([PYTHON,'-B','-c','import time; print("started",flush=True); time.sleep(20)'],dict(log=str(root)),timeout=.2)
        self.assertLess(time.monotonic()-start,3)
        status=read_json(next((root/'commands').glob('*/status.json')))
        self.assertEqual(status['status'],'timeout')
        self.assertIn('started',next((root/'commands').glob('*/stdout')).read_text())

    def test_four_worker_queue_allows_all_retirement_transactions(self):
        root=work();(root/'waiters').mkdir()
        owner=process_job._process_identity(os.getpid())
        for n in range(4):publish(root/'waiters'/f'{n}.json',dict(owner=owner))
        self.assertGreaterEqual(cuda_mps.coordination_seconds(dict(log=str(root))),4*75)

    def test_each_published_role_can_run_its_local_format_command_inside_jail(self):
        from robolab.benchmark.workspace_tools import execute_workspace_tool
        root=work();stages=Stages(root,{},3000,threading.Event());seen=[]
        def backend(job,**kwargs):
            workspace=kwargs['workspace'];dst=workspace/'outputs/submission'
            role=read_json(workspace/'inputs/stage_context.json')['package_stage']
            if role=='S02-S05':
                import hashlib
                folder=dst/'problems/p01';folder.mkdir(parents=True)
                target={'objective':'scalar','context_operations':['observe']}
                problem=dict(id='p01',Q='perception',problem='Observe a scalar',use_plan='Consume the observed scalar')
                publish(dst/'problems.json',dict(problems=[problem]))
                prepare='def prepare_inputs(context): return {}'
                (folder/'target.json').write_text(json.dumps(target));(folder/'prepare_inputs.py').write_text(prepare)
                (folder/'critic.json').write_text('{}')
                (folder/'critic.py').write_text("def evaluate(output, case, api):\n    return {'score': 1, 'ready': False, 'measurements': {}}\n\ndef check_effect(event, api):\n    return {'status': 'pass'}\n")
                publish(workspace/'inputs/prepared/p01/bundle.json',dict(target=target,problem=problem,prepare_sha256=hashlib.sha256(prepare.encode()).hexdigest(),preview=[]))
            elif role=='S06':
                (dst/'submit.json').write_text('{"candidates":["one","two","three"]}')
                for name in ('one','two','three'):
                    (dst/name).mkdir();(dst/name/'tool.py').write_text('def run(inputs): return inputs');(dst/name/'card.json').write_text('{}')
            elif role=='S09':
                (dst/'program').mkdir();write_program((dst/'program/policy.py').parent, 'def run_task(public,tools): pass', aliases=[])
            else:(dst/'pool_update.json').write_text('{}')
            agent_role={'S02-S05':'A12','S06':'A3','S09':'A4','S13':'A5'}[role]
            options=' --problem-id p01' if agent_role=='A12' else ''
            result=json.loads(execute_workspace_tool(workspace,'bash',json.dumps(dict(command=f'{PYTHON} -B inputs/self_test.py {agent_role} outputs/submission{options}'))))
            self.assertTrue(result['ok'],result)
            self.assertIn('"state": "complete"' if agent_role=="A12" else '"format_ok": true',result['stdout'])
            denied=json.loads(execute_workspace_tool(workspace,'write_file',json.dumps(dict(path='inputs/stage_context.json',content='overwrite'))))
            self.assertFalse(denied['ok'])
            denied=json.loads(execute_workspace_tool(workspace,'read_file',json.dumps(dict(path='/home/lyt/benchmark_new/My_Project/OURS_IMPLEMENTATION_PLAN_new.md'))))
            self.assertFalse(denied['ok'])
            for name in ('self_test.py','ours_delivery.py','ours_critic_api.py','tool_runtime.py'):
                self.assertTrue((workspace/'inputs'/name).is_file())
            seen.append(agent_role)
            return dict(process_stop_cause='returned',process_tree_stopped=True)
        stages.backend.run=backend
        for role in ('A12','A3','A4','A5'):
            stages.run('check/'+role,role,dict(primary_Q='motion',formal_tools={}))
        self.assertEqual(seen,['A12','A3','A4','A5'])
