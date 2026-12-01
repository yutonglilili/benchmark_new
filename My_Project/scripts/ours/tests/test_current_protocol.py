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
from policies.ours.tool_pool.records import allocate, history, rng_for
from policies.ours.tool_pool.pool import Pool
from policies.ours.tool_pool.sandbox import IsolatedCalls
from policies.ours.tool_pool.search import Direction
from policies.ours.tool_pool.storage import read_json
from policies.ours.tool_pool.services import TaskServices
from policies.ours.tool_pool.controller import run_task, _search_directions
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
    def test_zero_budget_skips_agent_and_failed_a2_still_delivers_all_handoffs(self):
        from policies.ours.tool_pool.config import DIRECTIONS
        root=work()
        service=SimpleNamespace(root=root,contexts=lambda waves:[],
            packet=lambda *args:(dict(history=dict(traces=['trace']),formal_tools={}),{}))
        budget={q:dict(inner_cap=0) for q in DIRECTIONS}
        self.assertEqual(_search_directions(service,1,[],None,{},budget),{})
        self.assertEqual(len(list((root/'outer_01').glob('*/handoff.json'))),5)
        budget['perception']['inner_cap']=3
        class Failed:
            role='A2'
            def __init__(self,*args):pass
            def run(self):raise DeliveryError('critic.py is missing')
        with patch('policies.ours.tool_pool.controller.Direction',Failed):
            self.assertEqual(_search_directions(service,2,[],None,{},budget),{})
        self.assertEqual(read_json(root/'outer_02/perception/invalid_delivery.json')['stage'],'A2')
        self.assertEqual(len(list((root/'outer_02').glob('*/handoff.json'))),5)

    def test_failed_a3_round_consumes_round_and_later_candidates_still_deliver(self):
        root=work(); pool=Pool(root/'library',API)
        calls=IsolatedCalls(root/'offline',python=PYTHON)
        seen=[]
        class Deliver:
            def run(self,stage,role,packet,files,*,accept,host_tools=None):
                seen.append((role,packet.get('inner')))
                draft=Path(host_tools["workspace"])/"outputs/submission" if role=="A12" else root/"delivery"/stage; draft.mkdir(parents=True)
                if role=='A12':
                    (draft/'target.json').write_text('{"objective":"estimate"}')
                    (draft/'prepare_inputs.py').write_text(PREPARE)
                    from policies.ours.tool_pool.preparation import prepare
                    prepare(host_tools,Path(host_tools['workspace']),None)
                    (draft/'critic.json').write_text('{}')
                    (draft/'critic.py').write_text(CRITIC)
                else:
                    if packet['inner']==1:raise DeliveryError('missing submit.json')
                    (draft/'submit.json').write_text('{"candidates":["candidate"]}')
                    folder=draft/'candidate';folder.mkdir()
                    (folder/'tool.py').write_text(f'def run(inputs): return {{"value":{packet["inner"]}}}\n')
                    (folder/'card.json').write_text('{}')
                return accept(draft)
        service=SimpleNamespace(root=root/'task',shared=root/'library',pool=pool,calls=calls,
            stages=Deliver(),seed=0,formal=pool.load(pool.initial),manifest=dict(public_api=API),
            offline_bindings=lambda *args:{},dependency_files=lambda ids:{})
        contexts=[dict(context=dict(operation='observe',observation=dict(value=1)),seed=1,
            execution_id='one',capture_id='capture_1',source={},outcome='failure',program='fix')]
        direction=Direction(service,1,'perception',3,dict(formal_tools={}),{},indexed(root,contexts),{})
        result=direction.run()
        self.assertEqual(len(result),1)
        self.assertEqual(seen,[('A12',None),('A3',1),('A3',2),('A3',3)])
        self.assertEqual(read_json(direction.root/'search_exit.json')['inner_used'],3)
        self.assertEqual(len(direction.critic['effect_checkers']),1)

    def test_direction_three_rounds_one_critic_and_global_history_has_no_results(self):
        root = work()
        pool = Pool(root/'library', API)
        calls = IsolatedCalls(root/'offline', python=PYTHON)
        seen = []
        class Deliver:
            def run(self, stage, role, packet, files, *, accept, host_tools=None):
                seen.append(role)
                draft = Path(host_tools["workspace"])/"outputs/submission" if role=="A12" else root/"delivery"/stage
                draft.mkdir(parents=True)
                if role == 'A12':
                    (draft/'target.json').write_text(json.dumps(dict(objective='estimate value')))
                    (draft/'prepare_inputs.py').write_text(PREPARE)
                    from policies.ours.tool_pool.preparation import prepare
                    prepare(host_tools,Path(host_tools['workspace']),None)
                    (draft/'critic.json').write_text(json.dumps(dict(effects=[dict(name='value')],references=[])))
                    (draft/'critic.py').write_text(CRITIC.replace('    return {"score":',
                        '    if case.inputs["value"] == 2: raise ValueError("controlled reference error")\n    return {"score":',1))
                else:
                    number=packet['inner']
                    if number > 1:
                        self_test_alias=f'dependencies/tool_round_{number-1:02d}_tool_01.py'
                        if self_test_alias not in files:
                            raise AssertionError('missing previous-inner self-test module '+self_test_alias)
                    (draft/'submit.json').write_text('{"candidates":["estimate"]}')
                    folder=draft/'estimate';folder.mkdir()
                    code=('def run(inputs): return {"value":1}\n' if number==1 else
                          f'from tool_round_{number-1:02d}_tool_01 import run as previous\n'
                          'def run(inputs):\n    value=previous(inputs)\n    value["value"]+=1\n    return value\n')
                    (folder/'tool.py').write_text(code)
                    (folder/'card.json').write_text('{"name":"estimate"}')
                return accept(draft)
        service=SimpleNamespace(root=root/'task',shared=root/'library',pool=pool,calls=calls,
            stages=Deliver(),seed=0,formal=pool.load(pool.initial),manifest=dict(public_api=API),
            offline_bindings=lambda *args:{},dependency_files=lambda ids:{})
        service.manifest=dict(public_api=API)
        service.dependency_files=lambda ids:TaskServices.dependency_files(service,ids)
        service.offline_bindings=lambda ids,context:TaskServices.offline_bindings(service,ids,context)
        contexts=[dict(context=dict(operation='observe',observation=dict(value=2 if seed==12 else 1)),seed=seed,
            execution_id=str(seed),capture_id='capture_1',source={},outcome='failure',program='fix') for seed in range(1,13)]
        direction=Direction(service,1,'perception',3,dict(formal_tools={}),{},indexed(root,contexts),{})
        result=direction.run()
        self.assertEqual(seen,['A12','A3','A3','A3'])
        self.assertEqual(len(result),1)
        self.assertEqual(list(result),direction.ranked()[:1])
        winner=next(iter(result))
        dependencies=service.dependency_files(pool.artifact(winner)["implementation"]["public_dependencies"])
        self.assertEqual(len(dependencies),2)
        self.assertTrue(all(name.startswith("tool_") for name in dependencies))
        self.assertTrue(all(sum('score' in r for r in rows)==11 for rows in direction.result_rows.values()))
        self.assertTrue(all(r['label']=='error' for rows in direction.result_rows.values() for r in rows if r['seed']==12))
        self.assertEqual(read_json(direction.root/'search_exit.json')['inner_used'],3)
        self.assertEqual(len(list((root/'library/epochs').glob('*.json'))),1)
        selected=history([dict(fresh=[dict(execution_id='one',program_id='p',task_outcome='failure',calls=[dict(evaluation_ref='not-readable')])])],None,rng_for(0))
        self.assertEqual(selected,dict(traces=['one']))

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
                stages.run('outer_01/perception/target','A1',{},accept=lambda draft: (_ for _ in ()).throw(ValueError('missing required function')))
            self.assertEqual(events,['business','infrastructure_recovery'] if disconnect else ['business'])
            self.assertFalse(list((root/'stages').rglob('read_plan.json')))

    def test_zero_or_one_allocation(self):
        good=dict(Q='motion',status='pass',subjects=['call'])
        wave=dict(fresh=[dict(seed=i,execution_id=str(i),calls=[dict(invocation_id='call')],effects=[good]) for i in range(1,13)])
        result=allocate(wave,list(range(1,13)),DEFAULTS['direction_round_allocation'])
        self.assertEqual(result['motion']['inner_cap'],0)
        self.assertEqual(result['perception']['inner_cap'],1)
        wave['fresh'][0]['effects']=[dict(good,status='fail')]
        wave['fresh'][1]['effects']=[dict(good,status='fail')]
        self.assertEqual(allocate(wave,list(range(1,13)),DEFAULTS['direction_round_allocation'])['motion']['inner_cap'],1)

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

    def test_first_evolution_winner_excludes_fix_then_retains_evolution_incumbent(self):
        root=work()
        programs={name:dict(program_id=name,program_hash=name,registry=dict(tools={})) for name in ['fix','e1','e2','e3']}
        matrix_calls=[];references=[];stage_roles=[]
        rates=dict(fix=8,e1=2,e2=0,e3=4)
        def execute(new,incumbent,manifest,seeds,cache,**kwargs):
            ids=[p['program_id'] for p in new]+([incumbent['program_id']] if incumbent else [])
            matrix_calls.append(ids)
            rows=[dict(program_id=pid,seed=seed,execution_id=f'{pid}_{seed}',task_outcome='success' if seed<=rates[pid] else 'failure',progress=float(seed<=rates[pid]),calls=[],effects=[]) for pid in ids for seed in seeds]
            return dict(complete=True,rows=rows)
        def wave(matrix,programs,incumbent,outer,**kwargs):
            return dict(outer=outer,wave_id=str(outer),rows=matrix['rows'],fresh=matrix['rows'])
        def packet(waves,q,role,reference):
            references.append((role,None if reference is None else reference['program_id']))
            return dict(formal_tools={},history=dict(traces=[])),{}
        def stage(name,role,packet,materials,**kwargs):
            stage_roles.append(role)
            if role=='A4':
                pid='e'+name.split('/')[0][-1]
                return {pid:programs[pid]}
            if name.startswith('outer_02/'):
                raise DeliveryError('invalid pool update')
            return 'pool'
        evaluated=[]
        svc=SimpleNamespace(root=root,method=dict(DEFAULTS,max_outer_rounds=3),
            builder=SimpleNamespace(initial=lambda:programs['fix']),
            pool=SimpleNamespace(load=lambda ref:dict(tools={})),
            stages=SimpleNamespace(run=stage),manifest={},seeds=list(range(1,13)),cache=None,
            task=dict(task_file='single_skill_tasks/task.py'),shared=root/'library',
            program=lambda pid:programs[pid],wave=wave,offered_tools=lambda:{},packet=packet,
            describe=lambda *args:{},tool_choices=TaskServices.tool_choices,matrix_scores=lambda waves:[],stats=lambda *args:{},
            evaluate_frozen=lambda initial,final,freeze:(evaluated.append((initial['program_id'],final['program_id'])) or dict(status='complete')))
        with patch('policies.ours.tool_pool.controller.execute_wave',side_effect=execute),patch('policies.ours.tool_pool.controller._search_directions',return_value={}):
            result,poolref=run_task(svc,'pool')
        self.assertEqual(matrix_calls,[['fix'],['e1'],['e2','e1'],['e3','e1']])
        self.assertEqual([v for role,v in references if role=='A4'],['fix','e1','e1'])
        self.assertEqual(evaluated,[('fix','e3')])
        self.assertEqual(read_json(root/'outer_01/outer_receipt.json')['winner'],'e1')
        self.assertEqual(read_json(root/'outer_02/outer_receipt.json')['winner'],'e1')
        self.assertEqual(stage_roles,['A4','A5']*3)
        self.assertTrue((root/'outer_02/maintenance_failed.json').is_file())
        self.assertEqual(result['status'],'complete')

    def test_no_valid_a4_program_consumes_outer_rounds_then_evaluates_fix(self):
        root=work(); initial=dict(program_id='fix',program_hash='fix')
        invoked=[]; evaluated=[]
        def stage(name,role,packet,materials,**kwargs):
            invoked.append((name,role,packet['current_program']))
            raise DeliveryError('no runnable policy')
        row=dict(program_id='fix',seed=1,execution_id='fix_1',task_outcome='failure',progress=0.,calls=[],effects=[])
        svc=SimpleNamespace(root=root,method=dict(DEFAULTS,max_outer_rounds=3),
            builder=SimpleNamespace(initial=lambda:initial),
            pool=SimpleNamespace(load=lambda ref:dict(tools={})),
            stages=SimpleNamespace(run=stage),manifest={},seeds=[1],cache=None,
            task=dict(task_file='single_skill_tasks/task.py'),shared=root/'library',
            wave=lambda *args,**kwargs:dict(wave_id='w0',rows=[row],fresh=[row]),
            offered_tools=lambda:{},packet=lambda w,q,r,p:(dict(current_program=p),{}),
            describe=lambda *args:{},matrix_scores=lambda waves:[],stats=lambda *args:{},
            evaluate_frozen=lambda first,final,state:(evaluated.append(final) or dict(status='complete')))
        with patch('policies.ours.tool_pool.controller.execute_wave',return_value=dict(complete=True)), \
                patch('policies.ours.tool_pool.controller._search_directions',return_value={}):
            run_task(svc,'pool')
        self.assertEqual(len(invoked),3)
        self.assertEqual([p for _,_,p in invoked],[initial,None,None])
        self.assertEqual(evaluated,[None])
        self.assertEqual(len(list(root.glob('outer_*/outer_receipt.json'))),3)
        self.assertIsNone(read_json(root/'freeze.json')['final'])
        svc.root=work()
        row['task_outcome']='success'
        with patch('policies.ours.tool_pool.controller.execute_wave',return_value=dict(complete=True)):
            run_task(svc,'pool')
        self.assertEqual(len(invoked),3, 'a fully successful W0 must not call an agent')
        self.assertEqual(read_json(svc.root/'freeze.json')['reason'],'DEVELOPMENT_ALL_SUCCESS')
