from test_tool_pool import tool_contract, critic_contract
"""Frozen required declarations and real CPU policy/tool interpreter ownership."""
from pathlib import Path
from types import SimpleNamespace
import json
import time
import unittest
from unittest.mock import patch

from test_tool_pool import work, write_program
from policies.ours.tool_pool.agent import DeliveryError
from policies.ours.tool_pool.builder import Builder
from policies.ours.tool_pool.delivery import tool_requirements
from policies.ours.tool_pool.monitor import Monitor
from policies.ours.tool_pool.pool import Pool
from policies.ours.tool_pool.storage import read_json
from robolab.benchmark.policy_execution import PolicyProcess, trial_monitor


class WorkerPreflight(unittest.TestCase):
    def bundle(self, policy, *, requirements=(), bad=False, nested=False, extras=0, dependency_code=None,source_code=None):
        root=work();pool=Pool(root/'library',[])
        prepare='def prepare_inputs(context): return {"value":2}\n'
        dep=pool.store_tool(dict(code=dependency_code or 'def run(x): return {"value":x["value"]+1}\n',prepare=prepare,public_dependencies=[],contract=tool_contract({})),{})
        source='calls=0\ndef run(x):\n global calls\n calls+=1\n return {"value":x["value"]*2,"runs":calls}\n'
        if nested:source=f'from tool_{dep} import run as dependency\ndef run(x): return dependency(x)\n'
        if source_code is not None:source=source_code.replace('DEPENDENCY',dep)
        if bad:source='raise ValueError("bad tool import")\ndef run(x):return x\n'
        version=pool.store_tool(dict(code=source,prepare=prepare,public_dependencies=[dep] if nested else [],contract=tool_contract({})),{})
        offered={v:dict(evaluation='ev',epoch_id='epoch',checkers=[],reference_profiles=[]) for v in (dep,version)}
        builder=Builder(root,pool,dict(public_api=[dict(tool_id='move@1',name='move')],dependency_lock_hash='lock'))
        draft=root/'draft';draft.mkdir();write_program(draft,policy,requirements)
        aliases=dict(candidate=version,other=dep)
        for i in range(extras):
            v=pool.store_tool(dict(code=f'def run(x): return {i}\n',prepare=prepare,public_dependencies=[],contract=tool_contract({})),{})
            aliases[f'extra_{i}']=v;offered[v]=dict(evaluation='ev',epoch_id='epoch',checkers=[],reference_profiles=[])
        bundle=builder.build(draft,offered,aliases)
        return root,builder,bundle,version

    def execute(self, bundle, *, cancel=False, expect_stopped=True):
        root=Path(bundle['code']).parent;workspace=root/'workspace';tmp=root/'policy-tmp';tmp.mkdir()
        actions=[];monitor=Monitor(root/'record',bundle,lambda *args:None)
        def move(value):
            if monitor.tool_preflight["worker_needed"]:
                self.assertEqual(monitor.tool_preflight["status"],"ready")
            actions.append(value)
        env=SimpleNamespace(execution_directory=workspace,import_directory=Path(bundle['files']['policy.py']).parent,
                            execution_task_tmp=tmp,_check_policy_execution=lambda:None)
        token=trial_monitor.set(monitor)
        policy=None;error=None
        try:
            policy=PolicyProcess(workspace,env.import_directory,task_tmp=tmp)
            policy.prepare(env._check_policy_execution)
            functions,obs,inputs=monitor.bind(dict(move=move),{}, {},env)
            if cancel:raise InterruptedError('controller cancellation')
            result=policy.execute(Path(bundle['code']).read_text(),obs,inputs,functions,env._check_policy_execution,{})
            if not result['ok']:error=RuntimeError(result['stderr'])
        except BaseException as exc:error=exc
        finally:
            monitor.begin_finalization();receipt=monitor.close_processes();trial_monitor.reset(token)
        self.assertEqual(receipt['process_tree_stopped'],expect_stopped,receipt)
        if expect_stopped:
            self.assertTrue(all(not p['reaper_pending'] and not p['resources_retained'] for p in receipt['processes']),receipt)
        from policies.ours.tool_pool.storage import publish
        publish(root/"cpu_preflight_receipt.json",dict(scope="real CPU policy/tool interpreters, no native simulation",
            cleanup=receipt,tool_preflight=monitor.tool_preflight,actions=actions,error=str(error) if error else None))
        return monitor,actions,error,receipt

    def test_no_tool_declarations_or_only_public_api_never_start_tool_worker(self):
        for source in ('def run_task(public,tools):\n marker="candidate"\n public.move(7)\n',
                       'def run_task(public,tools): pass\n'):
            _,_,bundle,_=self.bundle(source,extras=8)
            self.assertEqual(bundle['registry']['required_tool_sites'],[])
            monitor,actions,error,receipt=self.execute(bundle)
            self.assertIsNone(error);self.assertIsNone(monitor.worker)
            self.assertEqual([r['role'] for r in receipt['processes']],['policy'])
            self.assertEqual(len(bundle['registry']['aliases']),10)

    def test_preload_before_first_action_one_worker_and_nested_calls_preserved(self):
        source='def run_task(public,tools):\n with tools.effect({}) as scope:\n  result=scope.call("candidate")\n  public.move(result["value"])\n  scope.call("other",{"value":4})\n'
        _,_,bundle,version=self.bundle(source,nested=True,requirements=("candidate","other"))
        monitor,actions,error,receipt=self.execute(bundle)
        self.assertIsNone(error,error);self.assertEqual(actions,[3])
        self.assertEqual([r['role'] for r in receipt['processes']],['policy','tool'])
        self.assertEqual(monitor.tool_preflight['actual_calls'],2)
        self.assertEqual(monitor.tool_preflight['required_tool_count'],2)
        self.assertGreater(monitor.tool_preflight['preload_seconds'],0)
        self.assertEqual(len([c for c in monitor.calls.values() if c.get('parent_invocation')]),1)
        self.assertTrue(any(c['version']==version for c in monitor.calls.values()))
        child=next(c for c in monitor.calls.values() if c.get('parent_invocation'))
        parent=monitor.calls[child['parent_invocation']]
        self.assertLess(parent['started_seq'],child['started_seq'])
        self.assertLess(child['started_seq'],child['finished_seq'])
        self.assertLess(child['finished_seq'],parent['finished_seq'])
        self.assertNotIn('ours_critic_api.py',bundle['files'])
        monitor.seal()  # Validate the actual policy/tool-worker Host boundaries.

    def test_dependency_base_exception_reports_terminal_before_parent_recovers(self):
        source='''from tool_DEPENDENCY import run as dependency
def run(x):
    try:dependency(x)
    except KeyboardInterrupt:
        public.move(2)
    else:raise AssertionError('The child must raise the original KeyboardInterrupt')
    return {'value':3}
'''
        policy='def run_task(public,tools):\n with tools.effect({}) as scope:\n  value=scope.call("candidate")\n  public.move(value["value"])\n'
        _,_,bundle,version=self.bundle(policy,nested=True,requirements=('candidate',),
            dependency_code='def run(x): raise KeyboardInterrupt("actual dependency abort")\n',source_code=source)
        monitor,actions,error,receipt=self.execute(bundle)
        self.assertIsNone(error,error);self.assertEqual(actions,[2,3]);self.assertEqual(monitor.active,[])
        child=next(c for c in monitor.calls.values() if c['call_site'].startswith('dependency.'))
        parent=monitor.calls[child['parent_invocation']]
        self.assertEqual(child['status'],'raised');self.assertIsInstance(child['finished_seq'],int)
        public_calls=[c for c in monitor.calls.values() if c['call_site']=='move']
        self.assertEqual([c['parent_invocation'] for c in public_calls],[parent['invocation_id'],None])
        monitor.seal()

    def test_bootstrap_import_failure_policy_error_and_cancel_keep_stop_proof(self):
        source='def run_task(public,tools):\n public.move(9)\n with tools.effect({}) as scope: scope.call("candidate")\n'
        for bad,cancel in ((True,False),(False,True),(False,False)):
            body=source if bad or cancel else source+' raise ValueError("policy error")\n'
            _,_,bundle,_=self.bundle(body,bad=bad,requirements=("candidate",))
            monitor,actions,error,receipt=self.execute(bundle,cancel=cancel)
            self.assertIsNotNone(error)
            self.assertEqual(actions,[] if bad or cancel else [9])
            self.assertEqual(len(receipt['processes']),2)

    def test_explicit_requirements_validation_and_frozen_identity(self):
        self.assertEqual(tool_requirements({'aliases':['candidate']},{'candidate':'v'}),['v'])
        for value in ({},[],{'aliases':None},{'aliases':'candidate'},{'aliases':['candidate','candidate']},
                      {'aliases':[1]},{'aliases':['unknown']},{'aliases':[],'extra':True}):
            with self.assertRaises(ValueError):tool_requirements(value,{'candidate':'v'})
        root,builder,bundle,_=self.bundle('def run_task(public,tools): pass',requirements=('candidate',))
        self.assertEqual(len(bundle['registry']['aliases']),2)
        declaration=Path(bundle['files']['tool_requirements.json'])
        files={name:Path(path).read_bytes() for name,path in bundle['files'].items() if name not in ('registry.json','runtime.py')}
        with patch('policies.ours.tool_pool.builder.tool_requirements',return_value=[]):
            forged=builder.seal(files,bundle['registry'])
        with self.assertRaisesRegex(RuntimeError,'required tool sites'):Builder.verify(forged)
        from policies.ours.tool_pool.storage import identity
        legacy=dict(bundle,files={k:v for k,v in bundle['files'].items() if k!='tool_requirements.json'},
                    hashes={k:v for k,v in bundle['hashes'].items() if k!='tool_requirements.json'})
        legacy.update(program_id=identity(legacy['hashes']),program_hash=identity(legacy['hashes']))
        with self.assertRaisesRegex(RuntimeError,'incomplete frozen program'):Builder.verify(legacy)
        declaration.unlink();declaration.write_text('{"aliases":[]}')
        with self.assertRaisesRegex(RuntimeError,'frozen program changed'):Builder.verify(bundle)
        draft=root/'missing';draft.mkdir();(draft/'policy.py').write_text('def run_task(public,tools): pass')
        with self.assertRaisesRegex(DeliveryError,'tool_requirements.json'):builder.build(draft,{}, {})

    def test_single_tool_and_conditional_dynamic_calls_preload_before_actions(self):
        for requirements,code in [(('candidate',),'"candidate"'),
                                  (('candidate','other'),'"candidate" if True else "other"')]:
            source=('def run_task(public,tools):\n public.move(0)\n with tools.effect({}) as scope:\n'
                    f'  name={code}\n  invoke=getattr(scope,"call")\n  result=invoke(name)\n'
                    '  public.move(result["value"])\n  invoke(name,{"value":3})\n')
            _,_,bundle,_=self.bundle(source,requirements=requirements)
            monitor,actions,error,receipt=self.execute(bundle)
            self.assertIsNone(error,error);self.assertEqual(actions,[0,4])
            self.assertEqual([p['role'] for p in receipt['processes']],['policy','tool'])
            self.assertEqual(monitor.tool_preflight['actual_calls'],2)
            self.assertEqual(monitor.tool_preflight['required_tool_count'],len(requirements))
            calls=[c for c in monitor.calls.values() if c['version']==bundle['registry']['aliases']['candidate']]
            self.assertEqual([c['output']['runs'] for c in calls],[1,2])  # Preload never called run().

    def test_ordinary_call_is_not_a_generated_tool_declaration(self):
        source=('class Client:\n def call(self,name): return 6\n'
                'def run_task(public,tools):\n client=Client()\n public.move(client.call("ordinary_operation"))\n')
        _,_,bundle,_=self.bundle(source)
        monitor,actions,error,_=self.execute(bundle)
        self.assertIsNone(error,error);self.assertEqual(actions,[6]);self.assertIsNone(monitor.worker)

    def test_undeclared_calls_fail_at_policy_and_host_boundaries_without_starting_worker(self):
        for call in ('getattr(scope,"call")("candidate",{"value":1})',
                     'tools.invoke("tool",scope.identifier,tools.registry["aliases"]["candidate"],{"inputs":{},"subject_role":"output"})',
                     'tools.registry["required_tool_sites"].append(tools.registry["aliases"]["candidate"]); scope.call("candidate",{})'):
            source='def run_task(public,tools):\n public.move(9)\n with tools.effect({}) as scope:\n  '+call+'\n'
            _,_,bundle,_=self.bundle(source)
            monitor,actions,error,receipt=self.execute(bundle)
            self.assertIn('program dependency declaration error',str(error))
            self.assertEqual(actions,[9]);self.assertIsNone(monitor.worker)
            self.assertEqual(monitor.tool_preflight['actual_calls'],0)
            self.assertEqual([p['role'] for p in receipt['processes']],['policy'])
            self.assertFalse(any(c['version'] in bundle['registry']['tools'] for c in monitor.calls.values()))

    def test_prepare_failure_stops_registered_worker_before_actions(self):
        source='def run_task(public,tools):\n public.move(1)\n with tools.effect({}) as scope: scope.call("candidate")\n'
        _,_,bundle,_=self.bundle(source,requirements=("candidate",))
        prepare=PolicyProcess.prepare
        def fail_tool(process,check):
            if any(role=='tool' and p is process for role,p in trial_monitor.get().processes):
                raise RuntimeError('injected bootstrap failure')
            return prepare(process,check)
        with patch.object(PolicyProcess,'prepare',fail_tool):
            monitor,actions,error,receipt=self.execute(bundle,expect_stopped=False)
        self.assertEqual(actions,[]);self.assertIn('bootstrap failure',str(error))
        self.assertEqual(len(receipt['processes']),2)
        tool=next(p for p in receipt['processes'] if p['role']=='tool')
        self.assertFalse(tool['namespace_ready']);self.assertTrue(tool['resources_retained'])
        self.assertFalse(tool['process_tree_stopped'])  # Original owner must retire through its supervisor.
