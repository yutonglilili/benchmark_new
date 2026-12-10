"""Ordered public bindings through real monitor, preparation and CPU tool paths."""
import hashlib
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from test_tool_pool import work, PYTHON, tool_contract, critic_contract, write_program, packet_material
from policies.ours.runtime import restore_public, encode as codec
from policies.ours.tool_pool.builder import Builder
from policies.ours.tool_pool.delivery import normalize_critic
from policies.ours.tool_pool.context_index import merge_contexts
from policies.ours.tool_pool.execution import EXECUTION_FIELDS, execution_key
from policies.ours.tool_pool.manifest import public_tool_catalog
from policies.ours.tool_pool.monitor import Monitor, call_index
from policies.ours.tool_pool.preparation import prepare, load_prepared, draft
from policies.ours.tool_pool.storage import publish, read_json, identity

POSITION='get_robot_position'
JOINTS='get_current_joint_positions'
ANCHOR='get_env_observation'
MOVE='navigate_relative'
ABSENT='get_object_pose'
OPERATIONS=(POSITION,JOINTS,ANCHOR,MOVE,ABSENT)


def binding(operation=POSITION, **extra):
    return dict(operation=operation,required=True,max_public_calls=8,invalidated_by=[],**extra)


def recorded(root, *, execution='exec', seed=1, actions=None, legacy=False, builder=None, shape=(2,3)):
    """Use Monitor.bind/seal to produce ordered, sealed public evidence without physics."""
    root=Path(root)
    builder=builder or Builder(root/'builder',None,dict(dependency_lock_hash='fixture'))
    bundle=builder.seal({'code.py':'def run_task(public,tools): pass\n','tool_requirements.json':'{"aliases":[]}'},
        dict(tools={},aliases={},sites=[],api={'lift2.'+op+'@1':op for op in OPERATIONS}))
    monitor=Monitor(root/'native',bundle,lambda *args:None)
    count=[0]
    def position():
        count[0]+=1
        return dict(target_entity='item',value=np.full(shape,count[0],dtype=np.float32))
    functions={POSITION:position,JOINTS:lambda:codec((np.int64(7),None)),ANCHOR:lambda:{'value':0},MOVE:lambda:False,ABSENT:lambda:None}
    public,_,_=monitor.bind(functions,{'opening':True},{},SimpleNamespace())
    if actions is None:
        public[POSITION]();public[JOINTS]();public[ANCHOR]()
    else:
        actions(monitor,public)
    monitor.seal()
    path=monitor.root/'monitor.json'
    raw=read_json(path)
    if legacy:
        raw.pop('event_order_version');path.unlink();publish(path,raw)
    calls=call_index(raw['calls'])
    files={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in monitor.root.rglob('*') if p.is_file()}
    publish(monitor.root/'trace.json',dict(complete=True,files=files,monitor_ref=str(path),tool_call_index=calls))
    trace_path=monitor.root/'trace.json';sha=hashlib.sha256(trace_path.read_bytes()).hexdigest()
    physical=dict.fromkeys(EXECUTION_FIELDS,'fixture')|dict(task_id='fixture',seed=seed)
    original=dict(execution_id=execution,task_id='fixture',seed_id=seed,source_program_hash=bundle['program_id'],
        phase='development',execution_key=execution_key(physical),original_execution_manifest=physical,
        tool_call_index=calls,trace_ref=str(trace_path),trace_checksum=sha)
    row=dict(execution_id=execution,task_id='fixture',program_id=bundle['program_id'],seed=seed,calls=calls,effects=[],
        task_outcome='failure',progress=0.,trace_ref=str(trace_path),trace_checksum=sha,execution_record=original,
        classification_ref='classification',registry_id='registry',interpretation_revision='revision')
    return dict(wave_id='wave-'+execution,interpretation_revision='revision',rows=[row],fresh=[row]),bundle,monitor


def preparation_fixture(root=None, *, actions=None, declarations=None):
    root=root or work()
    wave,bundle,monitor=recorded(root/'source',actions=actions)
    index=merge_contexts([wave],root/'merged')
    workspace=root/'workspace';folder=workspace/'outputs/submission';folder.mkdir(parents=True)
    target=tool_contract(dict(objective='Combine measured public values',context_operations=[ANCHOR],
        context_bindings=declarations if declarations is not None else {'position':binding(), 'joints':binding(JOINTS)},
        output_schema={'normal':{},'rejection':None}))
    publish(folder/'target.json',target)
    (folder/'prepare_inputs.py').write_text("def prepare_inputs(context):\n    b=context['public_bindings']\n    return {'position':b['position']['context']['observation']['value'],'joints':b['joints']['context']['observation']}\n")
    cfg=dict(role='A12',workspace=str(workspace),root=str(root/'prepared'),stage='outer_01/analysis',
        direction_stage='outer_01/problems/p01',q='perception',source_index=str(index.path),source_identity=index.digest,
        sampling_seed=0,object_store=str(root/'objects'),python=PYTHON,execution_seconds=10,
        operation_aliases={},public_operations=list(OPERATIONS))
    return root,cfg,workspace,index,wave,bundle,monitor


class OrderedBindings(unittest.TestCase):
    def test_nearest_same_execution_strict_past_and_exact_entity(self):
        root=work()
        def actions(m,p):
            p[POSITION]();p[JOINTS]();p[POSITION]();p[ANCHOR]();p[POSITION]()
        wave,_,_=recorded(root/'one',actions=actions)
        other,_,_=recorded(root/'two',execution='other')
        index=merge_contexts([wave,other],root/'merged')
        anchor=next(r for r in index if r['execution_id']=='exec' and r['operation']==ANCHOR)
        result=index.resolve_bindings(anchor,{'position':dict(binding(),target_entity='item')})['position']
        self.assertEqual((result['status'],result['public_call_gap']),('available',1))
        self.assertEqual(result['entry']['execution_id'],'exec')
        self.assertEqual(restore_public(index.load(result['entry'],source=False)['context'])['observation']['value'][0,0],2)
        self.assertEqual(index.resolve_bindings(anchor,{'position':dict(binding(),target_entity='different')})['position']['status'],'missing')
        self.assertEqual(index.resolve_bindings(anchor,{'legal_absent':binding(ABSENT)})['legal_absent']['status'],'missing')
        def future(m,p):p[ANCHOR]();p[POSITION]()
        wave,_,_=recorded(root/'future',execution='future',actions=future)
        index=merge_contexts([wave,other],root/'future_merged')
        anchor=next(r for r in index if r['execution_id']=='future' and r['operation']==ANCHOR)
        self.assertEqual(index.resolve_bindings(anchor,{'position':binding()})['position']['status'],'missing')

    def test_gap_counts_public_invocations_and_never_falls_back(self):
        root=work()
        def actions(m,p):
            p[POSITION]();p[POSITION]();p[JOINTS]();p[ANCHOR]()
        wave,_,_=recorded(root,actions=actions)
        index=merge_contexts([wave],root/'merged');anchor=next(r for r in index if r['operation']==ANCHOR)
        result=index.resolve_bindings(anchor,{'position':dict(binding(),max_public_calls=1)})['position']
        self.assertEqual((result['status'],result['public_call_gap']),('too_old',2))
        self.assertEqual(result['entry']['capture_id'],'capture_3')

    def test_invalidating_return_raise_interrupt_overlap_and_anchor(self):
        for status in ('returned','raised','interrupted','overlap','anchor'):
            with self.subTest(status=status):
                root=work()
                def actions(m,p):
                    pending=m.begin('lift2.'+MOVE+'@1',MOVE,{}) if status=='overlap' else None
                    p[POSITION]();p[POSITION]()
                    if status=='returned':p[MOVE]()
                    elif status in ('raised','interrupted'):
                        call=m.begin('lift2.'+MOVE+'@1',MOVE,{})
                        if status=='raised':call.update(status='raised',finished_seq=m._next_seq(),error='failed after moving')
                    p[ANCHOR]()
                    if pending:pending.update(status='raised',finished_seq=m._next_seq(),error='overlap')
                wave,_,_=recorded(root,actions=actions)
                index=merge_contexts([wave],root/'merged');anchor=next(r for r in index if r['operation']==ANCHOR)
                invalid=ANCHOR if status=='anchor' else MOVE
                result=index.resolve_bindings(anchor,{'position':dict(binding(),invalidated_by=[invalid])})['position']
                self.assertEqual(result['status'],'invalidated')
                self.assertEqual(result['entry']['capture_id'],'capture_3')
                self.assertEqual(result['invalidating_operations'],[invalid])

    def test_reset_and_legacy_unknown_order_keep_single_capture_readable(self):
        for legacy in (False,True):
            root=work();wave,_,_=recorded(root,legacy=legacy)
            index=merge_contexts([wave],root/'merged')
            anchor=next(r for r in index if r['operation']==ANCHOR)
            initial=next(r for r in index if r['operation']=='initial_observation')
            self.assertEqual(index.load(anchor,source=False)['context']['observation'],{'value':0})
            bound=index.resolve_bindings(anchor,{'reset':binding('initial_observation')})['reset']
            self.assertEqual(bound['status'],'order_unavailable' if legacy else 'available')
            if not legacy:
                self.assertEqual((bound['order_kind'],bound['order_seq']),('reset',0))
                self.assertEqual(index.resolve_bindings(initial,{'position':binding()})['position']['status'],'missing')


class CombinedPreparation(unittest.TestCase):
    def test_completed_unfrozen_result_revalidates_bound_payload_before_publication(self):
        import policies.ours.tool_pool.preparation as module
        root,cfg,w,index,*_=preparation_fixture()
        original=module.publish
        def interrupt(path,data):
            if Path(path)==Path(cfg['root'])/'prepared.json':raise InterruptedError('before final freeze')
            return original(path,data)
        with patch.object(module,'publish',side_effect=interrupt):
            with self.assertRaises(InterruptedError):prepare(cfg,w,None)
        self.assertTrue(list((Path(cfg['root'])/'versions').glob('*/complete.json')))
        stream=Path(next(r for r in index if r['operation']==POSITION)['data_file'])
        data=stream.read_bytes();stream.chmod(0o644)
        stream.write_bytes(data.replace(b'"target_entity":"item"',b'"target_entity":"xxxx"'))
        with self.assertRaisesRegex(RuntimeError,'checksum'):prepare(cfg,w,None)
        self.assertFalse((Path(cfg['root'])/'prepared.json').exists())

    def test_large_binding_reuses_each_selected_capture_and_does_not_expand_manifest(self):
        from policies.ours.tool_pool.preparation import bound_context
        root=work()
        def actions(m,p):p[POSITION]();p[ANCHOR]();p[ANCHOR]()
        wave,_,monitor=recorded(root,actions=actions,shape=(40000,3))
        index=merge_contexts([wave],root/'merged');anchors=[r for r in index if r['operation']==ANCHOR]
        declarations={'one':binding(),'two':binding()}
        reads=[];original=Path.read_bytes
        def read(path):reads.append(path);return original(path)
        with patch.object(Path,'read_bytes',read),patch.object(index,'load',wraps=index.load) as load:
            for anchor in anchors:
                context,manifest=bound_context(index,anchor,declarations)
                b=context['context']['public_bindings']
                self.assertIs(b['one']['context'],b['two']['context'])
                self.assertEqual(restore_public(b['one']['context'])['observation']['value'].shape,(40000,3))
                self.assertLess(len(json.dumps(manifest)),4000)
            self.assertEqual(load.call_count,4)
        self.assertEqual(reads.count(monitor.root/'monitor.json'),1)

    def test_bindings_do_not_expand_offline_recorded_read_permissions(self):
        from policies.ours.tool_pool.dependency_core import offline_bindings
        root,cfg,w,index,*_=preparation_fixture()
        from policies.ours.tool_pool.preparation import bound_context
        anchor=next(r for r in index if r['operation']==ANCHOR)
        context,_=bound_context(index,anchor,{'position':binding()})
        allowed=offline_bindings(['position'],context['context'],{'position':POSITION},lambda v:[],{POSITION,ANCHOR})
        self.assertNotIn('recorded_read',allowed)
        allowed=offline_bindings(['anchor'],context['context'],{'anchor':ANCHOR},lambda v:[],{POSITION,ANCHOR})
        self.assertEqual(allowed['recorded_read']['operation'],ANCHOR)
        self.assertNotIn('public_bindings',allowed['recorded_read'])

    def test_real_worker_roundtrip_freeze_hidden_transport_and_tamper(self):
        root,cfg,w,index,wave,bundle,monitor=preparation_fixture()
        from policies.ours.tool_pool.sandbox import IsolatedCalls
        actual=IsolatedCalls(root/'runner',python=PYTHON)
        with patch.object(IsolatedCalls,'execute',wraps=actual.execute) as execute:
            summary=prepare(cfg,w,None)
            self.assertEqual(execute.call_count,1)
            self.assertEqual(prepare(cfg,w,None),summary)
            self.assertEqual(execute.call_count,1)
        current,cases,version=load_prepared(cfg,w/'outputs/submission')
        self.assertEqual(current['contract']['input_delivery'],'explicit')
        c=cases[0];inputs=restore_public(c['inputs'])
        self.assertEqual(c['outcome'],'failure')  # Valid difficult evidence stays in the formal cases.
        self.assertEqual(inputs['position'].dtype,np.float32)
        self.assertIsInstance(inputs['joints'],tuple)
        self.assertEqual(inputs['joints'],(7,None))
        self.assertEqual(set(c['binding_manifest']['bindings']),{'position','joints'})
        self.assertEqual(summary['binding_counts'],{'position':{'available':1},'joints':{'available':1}})
        from policies.ours.tool_pool.ours_critic_api import public_case
        from policies.ours.tool_pool.case_data import public_case as published_case
        for project in (public_case,published_case):
            public=project(c)
            self.assertNotIn('binding_manifest',public);self.assertNotIn('source',public)
            self.assertEqual(public['context']['public_bindings']['position']['status'],'available')
        stream=Path(next(r for r in index if r['operation']==POSITION)['data_file'])
        raw=stream.read_bytes();stream.chmod(0o644);stream.write_bytes(raw.replace(b'"target_entity":"item"',b'"target_entity":"xxxx"'))
        with self.assertRaisesRegex(RuntimeError,'checksum'):load_prepared(cfg,w/'outputs/submission')
        with self.assertRaisesRegex(RuntimeError,'checksum'):prepare(cfg,w,None)

    def test_required_and_optional_missing_and_reserved_anchor_field(self):
        for required in (True,False):
            root,cfg,w,index,*_=preparation_fixture(declarations={'absent':dict(binding(ABSENT),required=required)})
            (w/'outputs/submission/prepare_inputs.py').write_text("def prepare_inputs(context):\n    b=context['public_bindings']['absent']\n    assert b['status']=='missing' and b['context'] is None\n    return {'value':0}\n")
            summary=prepare(cfg,w,None)
            self.assertEqual(summary['case_count'],0 if required else 1)
            self.assertEqual(summary['binding_counts'],{'absent':{'missing':1}})
        def reserved(m,p):
            p[POSITION]();p[JOINTS]();p[ANCHOR]()
            m.contexts[-1]['public_bindings']={'owned':'original'}
        root,cfg,w,*_=preparation_fixture(actions=reserved)
        with self.assertRaisesRegex(ValueError,'reserved public_bindings'):prepare(cfg,w,None)

    def test_resume_preserves_bound_inputs_identity_and_request_authorization(self):
        def two(m,p):
            p[POSITION]();p[JOINTS]();p[ANCHOR]();p[ANCHOR]()
        root,cfg,w,index,*_=preparation_fixture(actions=two)
        from policies.ours.tool_pool.sandbox import IsolatedCalls
        actual=IsolatedCalls(root/'runner',python=PYTHON);execute=actual.execute;calls=[]
        def interrupted(*args,**kwargs):
            calls.append(args)
            if len(calls)==2:raise InterruptedError('disconnect')
            return execute(*args,**kwargs)
        with patch.object(IsolatedCalls,'execute',side_effect=interrupted):
            with self.assertRaises(InterruptedError):prepare(cfg,w,None)
        before=list((Path(cfg['root'])/'versions').glob('*/progress/*.json'))
        saved=read_json(before[0])
        with patch.object(IsolatedCalls,'execute',wraps=execute) as resumed:
            summary=prepare(cfg,w,None);self.assertEqual(resumed.call_count,1)
        self.assertEqual(read_json(before[0]),saved)
        current,cases,_=load_prepared(cfg,w/'outputs/submission')
        self.assertEqual(len(cases),2)
        frozen=read_json(Path(cfg['root'])/'prepared.json')
        for c in cases:
            entry=c['binding_manifest']['anchor']['entry_id']
            self.assertEqual(c['case_id'],identity([frozen['version'],entry,c['binding_manifest'],c['inputs']]))
        with self.assertRaisesRegex(ValueError,'authorization changed'):
            load_prepared(dict(cfg,public_operations=[*OPERATIONS,'another_valid_read']),w/'outputs/submission')
        path=w/'outputs/submission/target.json';target=read_json(path);target['context_bindings']['position']['max_public_calls']=7
        path.unlink();publish(path,target)
        with self.assertRaisesRegex(ValueError,'frozen'):prepare(cfg,w,None)

    def test_host_delivery_field_rejected_in_target_but_preserved_in_io_contract(self):
        from policies.ours.tool_pool.validation import io_contract
        root,cfg,w,*_=preparation_fixture()
        target=read_json(w/'outputs/submission/target.json')
        self.assertNotIn('input_delivery',io_contract(target))
        for value in ('explicit','context_preparer'):
            self.assertEqual(io_contract(dict(target,input_delivery=value))['input_delivery'],value)
        for value in ('unknown',None,False):
            with self.assertRaises(ValueError):io_contract(dict(target,input_delivery=value))
        path=w/'outputs/submission/target.json';path.unlink();publish(path,dict(target,input_delivery='explicit'))
        with self.assertRaisesRegex(ValueError,'Host-derived'):draft(w/'outputs/submission','stage','perception')


class ProductionChain(unittest.TestCase):
    def test_monitor_prepare_native_self_test_a3_registry_scope_and_source_queries(self):
        from test_problem_evolution import service_fixture, problem
        from test_current_protocol import CRITIC
        from policies.ours.tool_pool.pool import Pool
        from policies.ours.tool_pool.services import TaskServices,candidate_associations
        from policies.ours.tool_pool.controller import _search_problems,delivery_summaries
        from policies.ours.tool_pool.packet_reader import Reader
        from policies.ours.tool_pool.views import task_packet
        from robolab.benchmark.stage_tools import StageTools
        svc,roles,_=service_fixture()
        catalog=public_tool_catalog(['lift2.'+op+'@1' for op in OPERATIONS])
        svc.manifest['public_api']=catalog
        svc.pool=Pool(svc.shared,catalog);svc.formal=svc.pool.load(svc.pool.initial)
        svc.builder=Builder(svc.root,svc.pool,svc.manifest,python=PYTHON)
        wave,bundle,monitor=recorded(svc.root/'source',builder=svc.builder)
        for name in ('packet','lightweight_packet','analysis_packet','contexts'):
            setattr(svc,name,getattr(TaskServices,name).__get__(svc))
        def backend(job,*,workspace,host_tools=None,**kwargs):
            packet=read_json(workspace/'inputs/stage_context.json');role=read_json(workspace.parent/'capability.json')['role']
            roles.append((role,str(workspace)));folder=workspace/'outputs/submission'
            if role=='A12':
                publish(folder/'problems.json',dict(problems=[problem()]))
                folder=folder/'problems/p01';folder.mkdir(parents=True)
                target=tool_contract(dict(objective='Combine public measurements',context_operations=[ANCHOR],
                    input_schema={'type':'object','required':['position','joints']},
                    context_bindings={'position':binding(),'joints':binding(JOINTS)},output_schema={'normal':{},'rejection':None}))
                publish(folder/'target.json',target)
                (folder/'prepare_inputs.py').write_text("def prepare_inputs(context):\n    b=context['public_bindings']\n    return {'position':b['position']['context']['observation']['value'],'joints':b['joints']['context']['observation']}\n")
                host=StageTools(workspace,host_tools);result=json.loads(host.execute('prepare_cases',{'problem_id':'p01'}))
                self.assertTrue(result.get('input_contract_frozen'),result)
                publish(folder/'critic.json',critic_contract({}))
                (folder/'critic.py').write_text(CRITIC.replace('"ready":False','"ready":True'))
                fixtures=[dict(id=role,role=role,pair_id='scalar',case_ref='case_01',output=dict(value=n),
                    expected=dict(score_min=n,score_max=n,ready=True),answer_source=dict(kind='analytic_literal',explanation='The independent scalar output itself is the score; no physical claim.'))
                    for role,n in [('better',2),('worse',0),('boundary',1)]]
                from policies.ours.tool_pool.authoring import classification_fixture,event_fixture
                answer=dict(kind='analytic_literal',explanation='Independent synthetic public context extraction and scalar fixture answer.')
                context=dict(public_bindings={
                    'position':dict(status='available',context=dict(observation=dict(value=np.array([.2,.3,.4],dtype=np.float32)))),
                    'joints':dict(status='available',context=dict(observation=(1.,2.)))})
                fixtures.append(classification_fixture(case=dict(inputs=dict(position=np.array([.2,.3,.4],dtype=np.float32),joints=(1.,2.)),context=context),
                    prepare_from_context=True,expected=dict(evaluation_status='quality'),answer_source=answer))
                checker=normalize_critic({'metrics':[]},{},'perception')['effect_checkers'][0]
                fixtures.append(event_fixture(checker=checker,public_context={},subjects=[dict(inputs={},output={},subject_role='output')],
                    reached=True,references={},expected=dict(status='pass'),answer_source=answer))
                (folder/'critic_fixtures.jsonl').write_text('\n'.join(json.dumps(f) for f in fixtures)+'\n')
                self.assertTrue(json.loads(host.execute('self_test',{'problem_id':'p01'})).get('passed'))
            else:
                self.assertEqual(role,'A3');self.assertEqual(read_json(workspace/'inputs'/packet['contract_file'])['input_delivery'],'explicit')
                publish(folder/'submit.json',dict(candidates=['one','two','three']))
                for n,name in enumerate(('one','two','three'),1):
                    candidate=folder/name;candidate.mkdir()
                    (candidate/'tool.py').write_text(f"def run(inputs):\n    assert inputs['position'].dtype.name=='float32'\n    assert isinstance(inputs['joints'],tuple)\n    return {{'value':{n}}}\n")
                    publish(candidate/'card.json',dict(name='combined public input',purpose='CPU data transport fixture'))
                self.assertTrue(json.loads(StageTools(workspace,host_tools).execute('self_test',{})).get('passed'))
            return dict(process_stop_cause='returned',process_tree_stopped=True)
        svc.stages.backend.run=backend
        candidates=_search_problems(svc,1,[wave],bundle,{})
        self.assertEqual([r for r,_ in roles],['A12','A3'])
        version=next(iter(candidates));artifact=svc.pool.artifact(version)
        self.assertEqual(artifact['implementation']['contract']['input_delivery'],'explicit')
        state=read_json(svc.root/'outer_01/problems/p01/problem_state.json')
        self.assertEqual(len(state['source_contexts']),3)
        packet,files=svc.lightweight_packet([wave],bundle,'A4')
        packet['problem_summaries']=delivery_summaries(svc,1,candidates)
        links=candidate_associations([wave],candidates,packet,files)
        self.assertTrue(all(r['status']=='in_packet' for r in links[0]['problem_sources']))
        alias=candidates[version]['selection_name'];offered=svc.describe(candidates,files)
        packet['candidates_file']='candidates.json'
        view=task_packet('outer_01/programs','A4',packet,{'candidates':offered},packet_material('A4',files))
        self.assertEqual(view['tool_definitions'][alias]['contract']['input_delivery'],'explicit')
        inputs=work()/'inputs';inputs.mkdir()
        for name,data in files.items():
            target=inputs/name;target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(data.read_bytes() if isinstance(data,Path) else data)
        publish(inputs/'task_packet.json',view)
        source=Reader(inputs).source('sample:'+bundle['program_id'])
        self.assertIn('run_task',next(iter(source['files'].values()))['source'])
        directory=work();write_program(directory,f'def run_task(public,tools):\n    with tools.effect({{}}) as scope:\n        return scope.call({alias!r},inputs={{}})\n',[alias])
        frozen=svc.builder.build(directory,candidates,{alias:version})
        self.assertEqual(frozen['registry']['tools'][version]['contract']['input_delivery'],'explicit')
        script="""import json
from types import SimpleNamespace
import numpy as np
from runtime import Runtime,dispatch
registry=json.load(open('../../../registry.json'))
def forbidden(*args,**kwargs):raise AssertionError('unexpected public call during explicit computation')
public=SimpleNamespace(**{name:forbidden for name in registry['api'].values()})
def invoke(op,scope,key,payload):
    if op=='tool':return dispatch({'version':key},public,payload['inputs'],registry)
    return 'scope'
runtime=Runtime(registry,invoke)
with runtime.effect({}) as scope:
    try:scope.call(ALIAS)
    except ValueError as exc:assert 'requires scope.call' in str(exc)
    else:raise AssertionError('default explicit call was accepted')
    try:scope.call(ALIAS,inputs={})
    except ValueError as exc:assert 'input_contract_error' in str(exc)
    else:raise AssertionError('invalid explicit inputs were accepted')
    result=scope.call(ALIAS,inputs={'position':np.ones((2,3),dtype=np.float32),'joints':(7,None)})
    assert result['value'] in (1,2,3)
print('explicit CPU call passed')
""".replace('ALIAS',repr(alias))
        result=subprocess.run([PYTHON,'-B','-c',script],cwd=Path(frozen['files']['policy.py']).parent,capture_output=True,text=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stderr)
        pool_id=svc.pool.transaction(svc.formal['pool_id'] if 'pool_id' in svc.formal else svc.pool.initial,candidates,
            dict(add=[alias]),'wave','stats',selections={alias:version})
        svc.formal=svc.pool.load(pool_id)
        packet,files=svc.analysis_packet([wave],bundle)
        docs={'formal_tools':packet['formal_tools']}
        follow=task_packet('outer_02/analysis','A12',dict(packet,formal_tools_file='formal.json'),docs,packet_material('A12',files))
        tool=next(t for t in follow['facts']['tools']['value'] if t['version']==version)
        self.assertEqual(tool['interface']['input_delivery'],'explicit')
