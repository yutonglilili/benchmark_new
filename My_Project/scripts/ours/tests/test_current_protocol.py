"""Regressions for fixed critics, evolutionary selection and minimal program delivery."""
from pathlib import Path
from types import SimpleNamespace
import json
import threading
import unittest
from unittest.mock import patch

from test_tool_pool import work, PYTHON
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
                stages.run('outer_01/analysis','A1',{},accept=lambda draft: (_ for _ in ()).throw(ValueError('missing required function')))
            self.assertEqual(events,['business','infrastructure_recovery'] if disconnect else ['business'])
            self.assertFalse(list((root/'stages').rglob('read_plan.json')))


    def test_pool_atomic_replacement_and_branch_conflicts(self):
        root=work();pool=Pool(root,API)
        versions=[]
        for n in (1,2,3):
            versions.append(pool.store_tool(dict(code=f'def run(x): return {n}',public_dependencies=[]),dict(name=str(n))))
        candidates={v:dict(evaluation='evaluation') for v in versions}
        choices=dict(zip(['one','two','three'],versions))
        first=pool.transaction(pool.initial,candidates,dict(add=['one']), 'wave','stats',selections=choices,eligibility={v:dict(version=v,wave_id='wave',actual_calls=1,primary_effects={"pass":1},eligible=True) for v in candidates})
        ends={}
        for name in ('two','three'):
            ends[name]=pool.load(pool.transaction(first,candidates,dict(replace=[dict(old=['one'],new=[name])]),'wave2','stats2',selections=choices,eligibility={v:dict(version=v,wave_id='wave2',actual_calls=1,primary_effects={"pass":1},eligible=True) for v in candidates}))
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
        (draft/'policy.py').write_text('from helpers.runtime import passthrough\ndef run_task(public,tools):\n    with tools.effect({"observation":{"value":1}}) as scope:\n        output=scope.call("candidate_01")\n        public.move(passthrough(output["value"]))\n')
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
