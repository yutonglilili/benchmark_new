from test_tool_pool import tool_contract, critic_contract
"""Actual outputs and operation checkpoints determine each effect's subjects."""
from types import SimpleNamespace
from copy import deepcopy
import hashlib
import unittest
from unittest.mock import patch

from test_tool_pool import work, PYTHON, trace_row
from policies.ours.tool_pool.effects import classify
from policies.ours.tool_pool.sandbox import IsolatedCalls
from policies.ours.tool_pool.storage import identity, publish


class EffectContracts(unittest.TestCase):
    def test_shared_kind_checkpoint_and_public_catalog_matrix(self):
        from policies.ours.tool_pool.delivery import effect_checkpoint,normalize_critic,critic_config
        self.assertEqual(effect_checkpoint('output_quality'),'subject_output_available')
        for kind,checkpoint in [('output_quality','subject_output_available'),('execution_effect','consumer_completed'),
                                 ('execution_effect','after_move'),('execution_effect','after_read_state')]:
            self.assertEqual(effect_checkpoint(kind,checkpoint),checkpoint)
        self.assertEqual(effect_checkpoint('execution_effect','after_move',public_operations={'move'}),'after_move')
        for known in (set(),{'move_arm'}):
            with self.assertRaises(ValueError):effect_checkpoint('execution_effect','after_move',public_operations=known)
        with self.assertRaises(ValueError):effect_checkpoint('execution_effect')
        for kind in (None,'other',False):
            with self.assertRaises(ValueError):effect_checkpoint(kind,'subject_output_available')
        for kind,checkpoint in [('execution_effect','subject_output_available'),('output_quality','consumer_completed'),('output_quality','after_move')]:
            with self.assertRaises(ValueError):effect_checkpoint(kind,checkpoint)
        for checkpoint in (None,'',True,0,' after_move','after_move ','consumer_complete','after_','after_move.typo','after_a/b','after_move@1'):
            with self.subTest(checkpoint=checkpoint),self.assertRaises(ValueError):effect_checkpoint('execution_effect',checkpoint)
        normal=normalize_critic({'metrics':[]},{},'motion')['effect_checkers'][0]
        self.assertEqual((normal['goal_kind'],normal['checkpoint']),('output_quality','subject_output_available'))
        with self.assertRaisesRegex(ValueError,r"effects\[1\].*second.*after_typo"):
            critic_config({'metrics':[],'effects':[{},dict(name='second',kind='execution_effect',checkpoint='after_typo')]},public_operations={'move'})

    def test_builder_checks_only_declared_tools_including_empty_references(self):
        from test_worker_preflight import WorkerPreflight
        from policies.ours.tool_pool.builder import Builder
        from test_tool_pool import write_program
        root,builder,bundle,version=WorkerPreflight().bundle('def run_task(public,tools):pass',requirements=())
        offered={v:dict(evaluation='ev',epoch_id='epoch',checkers=[],reference_profiles=[]) for v in bundle['registry']['aliases'].values()}
        offered[version]['checkers']=[dict(checker_id='bad',goal_kind='execution_effect',checkpoint='consumer_complete',reference_ids=[])]
        draft=root/'next';draft.mkdir();write_program(draft,'def run_task(public,tools):pass',aliases=[])
        unused=builder.build(draft,offered,bundle['registry']['aliases'])
        self.assertEqual(unused['registry']['required_tool_sites'],[])
        write_program(draft,'def run_task(public,tools):pass',aliases=['candidate'])
        with self.assertRaisesRegex(ValueError,version+'.*bad.*consumer_complete'):
            builder.build(draft,offered,bundle['registry']['aliases'])
        offered[version]['checkers'][0]['checkpoint']='after_move'
        valid=builder.build(draft,offered,bundle['registry']['aliases'])
        self.assertEqual(valid['registry']['required_tool_sites'],[version])

    def test_actual_classification_rejects_bad_frozen_contract_after_capture_cache_fast_path(self):
        from policies.ours.tool_pool.execution import ExecutionCache
        from policies.ours.tool_pool.services import TaskServices
        helper=MonitorEffectIntervals()
        for spec in ({'checkpoint':'consumer_complete'},{'goal_kind':'execution_effect','checkpoint':'subject_output_available'},
                     {'checkpoint':'after_typo'}):
            m,public,bundle,service,payloads=helper.monitor(spec)
            scope=m.invoke('scope',None,None,{})
            m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'));public['move'](2)
            m.invoke('close',scope,None,dict(completed=True))
            with patch('policies.ours.tool_pool.effects.resolve',side_effect=AssertionError('must not resolve')):
                with self.assertRaises(ValueError):helper.classify_monitor(m,bundle,service)
                native=dict(helper.record['execution_record'],terminal_label='F',progress=0)
                self.assertFalse(ExecutionCache.missing_new_capture(native,{'capture_requirements':{}}))
                service.root=service.shared/'task';service.task={'task_id':'fixture-task'}
                program=dict(program_id='p',registry=bundle['registry'])
                with self.assertRaises(ValueError):
                    TaskServices.wave(service,dict(records=[native],fresh_known_ids=[]),[program],None,0,bootstrap=True)
            self.assertEqual(payloads,[])
            self.assertEqual(list((service.shared/'classifications').glob('*.json')),[])

    def test_legal_public_checkpoint_does_not_require_observed_operation(self):
        helper=MonitorEffectIntervals()
        m,public,bundle,service,payloads=helper.monitor({'checkpoint':'after_read_state'})
        bundle['registry']['api']['read@1']='read_state'
        scope=m.invoke('scope',None,None,{})
        m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'));public['move'](2)
        m.invoke('close',scope,None,dict(completed=True))
        _,effects=helper.classify_monitor(m,bundle,service)
        self.assertEqual([e['status'] for e in effects],['unknown']);self.assertEqual(payloads,[])


class MonitorEffectIntervals(unittest.TestCase):
    def test_four_fix_bad_kind_checkpoint_pair_is_rejected(self):
        from policies.ours.tool_pool.delivery import critic_config
        with self.assertRaises(ValueError):
            critic_config({'metrics':[],'effects':[{'kind':'execution_effect','checkpoint':'subject_output_available'}]})

    def test_four_fix_unknown_checkpoint_never_means_completed_scope(self):
        m,public,bundle,service,payloads=self.monitor({'checkpoint':'consumer_complete'})
        scope=m.invoke('scope',None,None,{})
        m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'));public['move'](2)
        m.invoke('close',scope,None,dict(completed=True))
        with self.assertRaises(ValueError):self.classify_monitor(m,bundle,service)
        self.assertEqual(payloads,[])

    def test_four_fix_abrupt_nested_worker_restores_active_before_fallback(self):
        m,public,bundle,service,payloads=self.monitor(stub_dispatch=False)
        def execute(code,observation,inputs,functions,*args):
            functions['_nested']('enter','child',{})
            functions['_nested']('enter','grandchild',{})
            raise RuntimeError('worker exited without callbacks')
        m.worker.execute=execute
        scope=m.invoke('scope',None,None,{})
        with self.assertRaisesRegex(RuntimeError,'worker exited'):
            m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'))
        self.assertEqual(m.active,[])
        public['move'](2)
        self.assertIsNone(list(m.calls.values())[-1]['parent_invocation'])
        self.classify_monitor(m,bundle,service)

    def test_four_fix_enter_collection_failure_can_be_caught_by_parent(self):
        m,public,bundle,service,payloads=self.monitor(stub_dispatch=False)
        def collect(ref,version,key,phase):
            if key=='dependency.child' and phase=='before':raise ValueError('child capture unavailable')
        m.collect=collect
        def execute(code,observation,inputs,functions,*args):
            try:functions['_nested']('enter','child',{})
            except ValueError:pass
            functions['move'](2)
            functions['_complete'](True,'',{})
            return dict(ok=True)
        m.worker.execute=execute
        scope=m.invoke('scope',None,None,{})
        m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'))
        parent,child,action=list(m.calls.values())
        self.assertEqual(action['parent_invocation'],parent['invocation_id'])
        self.assertEqual(m.active,[]);self.assertEqual(child['status'],'interrupted')
        self.assertIsNone(child['finished_seq']);m.seal()

    def test_enter_collection_failure_reaches_policy_with_clean_active_for_partial_fallback(self):
        m,public,bundle,service,payloads=self.monitor(stub_dispatch=False)
        def collect(ref,version,key,phase):
            if key=='dependency.child' and phase=='before':raise ValueError('entry capture failed')
        m.collect=collect
        def execute(code,observation,inputs,functions,*args):functions['_nested']('enter','child',{})
        m.worker.execute=execute
        scope=m.invoke('scope',None,None,{})
        with self.assertRaisesRegex(ValueError,'entry capture failed'):
            m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'))
        public['move'](2)
        parent,child,action=list(m.calls.values())
        self.assertEqual(parent['status'],'raised');self.assertEqual(child['status'],'interrupted')
        self.assertIsNone(child['finished_seq']);self.assertIsNone(action['parent_invocation']);self.assertEqual(m.active,[])
        _,effects=self.classify_monitor(m,bundle,service)
        self.assertEqual([e['status'] for e in effects],['unknown']);self.assertEqual(payloads,[])

    def test_four_fix_unclosed_scope_retains_real_after_action(self):
        m,public,bundle,service,payloads=self.monitor()
        scope=m.invoke('scope',None,None,{})
        m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'));public['move'](2)
        _,effects=self.classify_monitor(m,bundle,service)
        self.assertEqual([e['status'] for e in effects],['pass'])
        self.assertIsNone(m.scopes[scope]['event']['closed_seq'])
        self.assertFalse(m.scopes[scope]['event']['completed'])

    def monitor(self, spec=None, code=None, isolated=False, stub_dispatch=True, references=()):
        from policies.ours.tool_pool.monitor import Monitor
        root=work()
        spec=dict(goal_id='goal',checker_id='goal',Q='motion',goal_kind='execution_effect',
            checkpoint='after_move',subject_role='output',reference_ids=[]) | (spec or {})
        epoch=dict(critic=dict(metrics=[],effect_checkers=[spec],references=list(references),parameters={}),
                   code=code or 'def check_effect(event,api): return {"status":"pass"}\n',contract=tool_contract({}))
        epoch_id=identity(epoch);publish(root/'epochs'/(epoch_id+'.json'),epoch)
        final=dict(version='v',epoch_id=epoch_id);ev=identity(final)
        publish(root/'evaluations'/(ev+'.json'),final)
        bundle=dict(registry=dict(api={'move-v':'move'},sites=[dict(call_site='v',version='v',evaluation=ev,epoch_id=epoch_id)],required_tool_sites=['v']))
        monitor=Monitor(root/'native',bundle,lambda *args:None)
        # Only the generated algorithm is substituted; Host begin/return,
        # public wrappers, scopes, sealing and formal classify are production.
        monitor.worker=SimpleNamespace(ready=True)
        functions,_,_=monitor.bind({'move':lambda value:dict(success=value>1,value=value)}, {}, {}, SimpleNamespace(_check_policy_execution=lambda:None))
        if stub_dispatch:monitor.dispatch=lambda site,value:value
        payloads=[]
        def execute(mode,code,payload):
            payloads.append(payload['inputs'])
            return dict(status='ok',assessment=dict(status='pass'))
        service=SimpleNamespace(shared=root,calls=IsolatedCalls(root/'offline',python=PYTHON) if isolated else SimpleNamespace(execute=execute))
        return monitor,functions,bundle,service,payloads

    def classify_monitor(self, monitor, bundle, service):
        monitor.seal()
        files={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in monitor.root.rglob('*') if p.is_file()}
        trace=monitor.root/'trace.json';publish(trace,dict(monitor_ref=str(monitor.root/'monitor.json'),files=files))
        self.record=trace_row(trace,monitor.root/'monitor.json',execution='execution')
        return classify(service,self.record,bundle)

    def two_outputs(self, close=True):
        m,public,bundle,service,payloads=self.monitor()
        scope=m.invoke('scope',None,None,{})
        m.invoke('tool',scope,'v',dict(inputs={'value':'A'},subject_role='output'))
        public['move'](1)
        m.invoke('tool',scope,'v',dict(inputs={'value':'B'},subject_role='output'))
        public['move'](2)
        if close:m.invoke('close',scope,None,dict(completed=True))
        calls,effects=self.classify_monitor(m,bundle,service)
        return m,payloads,effects

    def test_later_output_cannot_consume_earlier_action(self):
        m,payloads,effects=self.two_outputs()
        b=next(c for c in m.calls.values() if c.get('output')=={'value':'B'})
        moves=[c for c in m.calls.values() if c['call_site']=='move']
        self.assertEqual([e['checkpoint_ref'] for e in effects if e['subjects']==[b['invocation_id']]],
                         [moves[1]['capture_id']])

    def test_unclosed_repeated_actions_keep_the_same_time_windows(self):
        m,payloads,effects=self.two_outputs(close=False)
        self.assertEqual([[op['output']['value'] for op in p['checkpoint']['operations']] for p in payloads],[[1],[1,2],[2]])
        self.assertEqual([e['checkpoint_ref'] for e in effects],['capture_2','capture_3','capture_3'])
        self.assertTrue(all(c['consumers']==[] for c in m.calls.values()))

    def test_nested_terminals_validate_key_parent_and_lifo_before_mutating(self):
        m,public,bundle,service,payloads=self.monitor(stub_dispatch=False)
        def execute(code,observation,inputs,functions,*args):
            nested=functions['_nested'];parent=m.active[-1]
            child=nested('enter','child',{});grand=nested('enter','grand',{})
            for op,key in [('return',parent),('return',child),('return','unknown'),('finish',grand)]:
                before=deepcopy(m.calls);active=m.active[:];seq=m._sequence
                with self.assertRaises(RuntimeError):nested(op,key,{})
                self.assertEqual(m.calls,before);self.assertEqual(m.active,active);self.assertEqual(m._sequence,seq)
            m.calls[grand]['parent_invocation']=parent
            with self.assertRaises(RuntimeError):nested('return',grand,{})
            self.assertEqual(m.active[-1],grand);self.assertIsNone(m.calls[grand]['finished_seq'])
            m.calls[grand]['parent_invocation']=child
            nested('raise',grand,'actual child exception')
            with self.assertRaises(RuntimeError):nested('raise',grand,'duplicate')
            nested('return',child,{})
            with self.assertRaises(RuntimeError):nested('return',parent,{})
            functions['_complete'](True,'',{});return dict(ok=True)
        m.worker.execute=execute
        scope=m.invoke('scope',None,None,{})
        m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'))
        self.assertEqual(m.active,[])
        parent,child,grand=list(m.calls.values())
        self.assertEqual([c['status'] for c in (parent,child,grand)],['returned','returned','raised'])
        self.assertLess(grand['finished_seq'],child['finished_seq']);self.assertLess(child['finished_seq'],parent['finished_seq'])
        m.seal()

    def test_nested_after_collection_failure_is_caught_with_parent_active(self):
        m,public,bundle,service,payloads=self.monitor(stub_dispatch=False)
        def collect(ref,version,key,phase):
            if key=='dependency.child' and phase=='after':raise ValueError('after capture failed')
        m.collect=collect
        def execute(code,observation,inputs,functions,*args):
            child=functions['_nested']('enter','child',{})
            try:functions['_nested']('return',child,{})
            except ValueError:pass
            seq=m.calls[child]['finished_seq']
            functions['move'](2)
            self.assertEqual(m.calls[child]['finished_seq'],seq)
            functions['_complete'](True,'',{});return dict(ok=True)
        m.worker.execute=execute
        scope=m.invoke('scope',None,None,{})
        m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'))
        parent,child,action=list(m.calls.values())
        self.assertEqual(child['status'],'returned');self.assertEqual(action['parent_invocation'],parent['invocation_id'])
        self.assertEqual(m.active,[]);m.seal()

    def test_abrupt_nested_base_exception_keeps_interrupted_and_restores_exact_prefix(self):
        m,public,bundle,service,payloads=self.monitor(stub_dispatch=False)
        depth=0
        def execute(code,observation,inputs,functions,*args):
            nonlocal depth
            depth+=1
            if depth==1:
                prefix=m.active[:]
                with self.assertRaises(KeyboardInterrupt):m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'))
                self.assertEqual(m.active,prefix)
                functions['move'](2);functions['_complete'](True,'',{});return dict(ok=True)
            functions['_nested']('enter','child',{})
            functions['_nested']('enter','grand',{})
            raise KeyboardInterrupt('abrupt worker without terminal callback')
        m.worker.execute=execute
        scope=m.invoke('scope',None,None,{})
        m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'))
        self.assertEqual(m.active,[])
        calls=list(m.calls.values());self.assertEqual(calls[-1]['parent_invocation'],calls[0]['invocation_id'])
        self.assertTrue(all(c['status']=='interrupted' and c['finished_seq'] is None for c in calls[1:4]))
        with self.assertRaisesRegex(RuntimeError,'active frame identity mismatch'):m._restore_active_frame((),'absent')
        m.seal()

    def test_seal_partial_scope_is_idempotent_and_does_not_mutate_or_collect(self):
        from policies.ours.tool_pool.monitor import load_monitor
        m,public,bundle,service,payloads=self.monitor()
        scope=m.invoke('scope',None,None,{})
        m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'));public['move'](2)
        before=deepcopy(m.calls);seq=m._sequence
        m.collect=lambda *args:(_ for _ in ()).throw(AssertionError('seal must not collect'))
        m.seal({'receipt':'same'})
        originals={p:p.read_bytes() for p in m.root.rglob('*') if p.is_file()}
        m.seal({'receipt':'same'})
        self.assertEqual(m.calls,before);self.assertEqual(m._sequence,seq)
        self.assertTrue(all(p.read_bytes()==raw for p,raw in originals.items()))
        sealed=load_monitor(m.root/'monitor.json');event=sealed['calls'][0]['consumers'][0]
        self.assertFalse(event['completed']);self.assertIsNone(event['closed_seq'])
        self.assertEqual(event['operations'][0]['capture_id'],'capture_2')
        with self.assertRaisesRegex(RuntimeError,'immutable file changed'):m.seal({'receipt':'changed'})
        self.assertTrue(all(p.read_bytes()==raw for p,raw in originals.items()))

    def test_seal_deduplicates_only_equal_consumer_events_and_rejects_wrong_subjects(self):
        from policies.ours.tool_pool.monitor import load_monitor
        m,public,bundle,service,payloads=self.monitor()
        scope=m.invoke('scope',None,None,{})
        m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'));public['move'](2)
        m.invoke('close',scope,None,dict(completed=True))
        row=next(iter(m.calls.values()));row['consumers'].append(deepcopy(row['consumers'][0]))
        m.seal();self.assertEqual(len(row['consumers']),2)
        self.assertEqual(len(load_monitor(m.root/'monitor.json')['calls'][0]['consumers']),1)
        row['consumers'][1]['completed']=False
        with self.assertRaisesRegex(RuntimeError,'conflicting scope event identity'):m.seal()
        row['consumers'].pop();row['scope']='other'
        with self.assertRaisesRegex(RuntimeError,'scope subject identity mismatch'):m.seal()

    def test_partial_scope_no_action_internal_action_and_unreturned_public_call_stay_unknown(self):
        for mode in ('none','internal','raised','interrupted','no_capture','consumer'):
            spec={'checkpoint':'consumer_completed'} if mode=='consumer' else {}
            m,public,bundle,service,payloads=self.monitor(spec)
            scope=m.invoke('scope',None,None,{})
            if mode=='internal':
                def dispatch(site,value):public['move'](2);return value
                m.dispatch=dispatch
            m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'))
            if mode in ('interrupted','raised'):
                error=KeyboardInterrupt('actual interruption') if mode=='interrupted' else ValueError('actual public failure')
                def fail(value):raise error
                public,_,_=m.bind({'move':fail},{},{},None)
                with self.assertRaises(type(error)):public['move'](2)
            if mode=='no_capture':
                def collect(*args):raise ValueError('capture not registered')
                m.collect=collect
                with self.assertRaises(ValueError):public['move'](2)
            if mode=='consumer':public['move'](2)
            _,effects=self.classify_monitor(m,bundle,service)
            self.assertEqual([e['status'] for e in effects],['unknown'],mode);self.assertEqual(payloads,[],mode)

    def test_partial_scope_references_use_actual_action_capture(self):
        m,public,bundle,service,payloads=self.monitor({'reference_ids':['ref']},references=[{'id':'ref'}])
        scope=m.invoke('scope',None,None,{})
        m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'));public['move'](2)
        with patch('policies.ours.tool_pool.effects.resolve',return_value=dict(available=True)) as resolve:
            self.classify_monitor(m,bundle,service)
        self.assertEqual(resolve.call_count,1);self.assertEqual(resolve.call_args.args[3:5],('capture_2','after'))
        self.assertIsNone(m.scopes[scope]['event']['closed_seq'])

    def test_partial_no_uses_keeps_public_calls_without_fabricating_effects(self):
        from policies.ours.tool_pool.monitor import load_monitor
        from policies.ours.tool_pool.rebuffer import public_trace
        m,public,bundle,service,payloads=self.monitor()
        m.invoke('scope',None,None,{});public['move'](2)
        calls,effects=self.classify_monitor(m,bundle,service)
        self.assertEqual(len(calls),1);self.assertEqual(effects,[])
        record=load_monitor(m.root/'monitor.json')
        self.assertNotIn('scope_events',record)
        body=public_trace(record,{},'fixture')
        self.assertEqual(len(body['timeline']),1);self.assertEqual(body['fragments'][0]['consumer_events'],[])

    def test_earlier_checkpoint_cannot_see_future_action(self):
        m,payloads,effects=self.two_outputs()
        a=next(c for c in m.calls.values() if c.get('output')=={'value':'A'})
        first=next(p for p in payloads if p['subjects'][0]['invocation_id']==a['invocation_id'])
        self.assertEqual([op['output']['value'] for op in first['checkpoint']['operations']],[1])

    def test_complete_windows_metadata_and_raw_record_are_distinct(self):
        from policies.ours.tool_pool.monitor import checkpoints,load_monitor,EVENT_ORDER_VERSION
        m,payloads,effects=self.two_outputs()
        self.assertEqual([[op['output']['value'] for op in p['checkpoint']['operations']] for p in payloads],[[1],[1,2],[2]])
        for p in payloads:
            checkpoint=p['checkpoint'];operations=checkpoint['operations']
            self.assertEqual(checkpoint['ref'],operations[-1]['capture_id'])
            self.assertEqual(checkpoint['operation_invocation_id'],operations[-1]['invocation_id'])
            self.assertEqual(checkpoint['seq'],operations[-1]['finished_seq'])
        record=load_monitor(m.root/'monitor.json')
        self.assertEqual(record['event_order_version'],EVENT_ORDER_VERSION)
        self.assertTrue(all(len(c['consumers'][0]['operations'])==2 for c in record['calls'] if 'scope' in c))
        self.assertEqual(checkpoints(next(iter(m.scopes.values()))['event'],'after_move'),['capture_2','capture_3'])

    def test_no_action_is_unknown_but_output_quality_remains_evaluable(self):
        for spec,expected in [({},'unknown'),({'checkpoint':'consumer_completed'},'unknown'),
                              ({'goal_kind':'output_quality','checkpoint':'subject_output_available'},'pass')]:
            with self.subTest(spec=spec):
                m,public,bundle,service,payloads=self.monitor(spec)
                scope=m.invoke('scope',None,None,{})
                m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'))
                m.invoke('close',scope,None,dict(completed=True))
                _,effects=self.classify_monitor(m,bundle,service)
                self.assertEqual([e['status'] for e in effects],[expected])
                self.assertEqual(len(payloads),int(expected=='pass'))
                if payloads:self.assertEqual(payloads[0]['checkpoint']['operations'],[])

    def test_tool_internal_action_is_not_its_downstream_consumption(self):
        for downstream in (False,True):
            with self.subTest(downstream=downstream):
                m,public,bundle,service,payloads=self.monitor()
                def dispatch(site,value):public['move'](1);return value
                m.dispatch=dispatch
                scope=m.invoke('scope',None,None,{})
                m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'))
                if downstream:public['move'](2)
                m.invoke('close',scope,None,dict(completed=True))
                _,effects=self.classify_monitor(m,bundle,service)
                self.assertEqual([e['status'] for e in effects],['pass' if downstream else 'unknown'])
                if downstream:self.assertEqual([op['output']['value'] for op in payloads[0]['checkpoint']['operations']],[2])
                else:self.assertEqual(payloads,[])

    def test_output_during_action_is_too_late_even_before_action_finishes(self):
        m,_,bundle,service,payloads=self.monitor()
        scope=m.invoke('scope',None,None,{})
        def action(value):
            m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'))
            return value
        public,_,_=m.bind({'move':action},{},{},None)
        m.dispatch=lambda site,value:value
        public['move'](1)
        m.invoke('close',scope,None,dict(completed=True))
        _,effects=self.classify_monitor(m,bundle,service)
        self.assertEqual([e['status'] for e in effects],['unknown']);self.assertEqual(payloads,[])

    def test_joint_roles_never_borrow_future_or_duplicate_outputs(self):
        for duplicate in (False,True):
            with self.subTest(duplicate=duplicate):
                m,public,bundle,service,payloads=self.monitor({'subject_roles':['a','b']})
                scope=m.invoke('scope',None,None,{})
                for role in (['a','a'] if duplicate else ['a']):
                    m.invoke('tool',scope,'v',dict(inputs={},subject_role=role))
                public['move'](1)
                m.invoke('tool',scope,'v',dict(inputs={},subject_role='b'))
                m.invoke('tool',scope,'v',dict(inputs={},subject_role='unrelated'))
                public['move'](2)
                m.invoke('close',scope,None,dict(completed=True))
                _,effects=self.classify_monitor(m,bundle,service)
                if duplicate:
                    self.assertTrue(all(e['reason_code']=='binding_error' for e in effects));self.assertEqual(payloads,[])
                else:
                    self.assertEqual(len(effects),1)
                    self.assertEqual([op['output']['value'] for op in payloads[0]['checkpoint']['operations']],[2])

    def test_joint_no_action_has_one_group_unknown(self):
        m,public,bundle,service,payloads=self.monitor({'subject_roles':['a','b']})
        scope=m.invoke('scope',None,None,{})
        for role in ('a','b'):m.invoke('tool',scope,'v',dict(inputs={},subject_role=role))
        m.invoke('close',scope,None,dict(completed=True))
        _,effects=self.classify_monitor(m,bundle,service)
        self.assertEqual(len(effects),1);self.assertEqual(effects[0]['status'],'unknown')
        self.assertEqual(effects[0]['checkpoint_ref'],'call_2');self.assertEqual(payloads,[])

    def test_nested_last_return_uses_finished_seq_not_call_no(self):
        m,public,bundle,service,payloads=self.monitor({'goal_kind':'output_quality','checkpoint':'subject_output_available',
            'subject_roles':['parent','output']},stub_dispatch=False)
        def execute(code,observation,inputs,functions,*args):
            ref=functions['_nested']('enter','v',{})
            functions['_nested']('return',ref,{'child':True})
            functions['_complete'](True,'',{'parent':True})
            return dict(ok=True)
        m.worker.execute=execute
        scope=m.invoke('scope',None,None,{})
        m.invoke('tool',scope,'v',dict(inputs={},subject_role='parent'))
        m.invoke('close',scope,None,dict(completed=True))
        _,effects=self.classify_monitor(m,bundle,service)
        parent,child=list(m.calls.values())
        self.assertLess(parent['started_seq'],child['started_seq']);self.assertLess(child['started_seq'],child['finished_seq'])
        self.assertLess(child['finished_seq'],parent['finished_seq'])
        self.assertEqual(effects[0]['checkpoint_ref'],parent['invocation_id'])
        self.assertEqual(payloads[0]['checkpoint']['seq'],parent['finished_seq']);self.assertEqual(payloads[0]['checkpoint']['operations'],[])

    def test_abnormal_scope_preserves_after_action_but_not_consumer_completed(self):
        for checkpoint,expected in [('after_move','pass'),('consumer_completed','unknown')]:
            m,public,bundle,service,payloads=self.monitor({'checkpoint':checkpoint})
            scope=m.invoke('scope',None,None,{})
            m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'));public['move'](2)
            m.invoke('close',scope,None,dict(completed=False))
            _,effects=self.classify_monitor(m,bundle,service)
            self.assertEqual([e['status'] for e in effects],[expected])

    def test_nested_scopes_share_action_boundaries_without_mixing_subjects(self):
        m,public,bundle,service,payloads=self.monitor({'subject_roles':['a','b']})
        outer=m.invoke('scope',None,None,{})
        m.invoke('tool',outer,'v',dict(inputs={},subject_role='a'))
        inner=m.invoke('scope',None,None,{})
        m.invoke('tool',inner,'v',dict(inputs={},subject_role='b'));public['move'](2)
        m.invoke('close',inner,None,dict(completed=True));m.invoke('close',outer,None,dict(completed=True))
        _,effects=self.classify_monitor(m,bundle,service)
        self.assertEqual(payloads,[]);self.assertTrue(all(e['status']=='unknown' for e in effects))

    def test_return_and_collection_failure_keep_original_terminal_boundaries(self):
        for target in ('public','tool','scope'):
            m,public,bundle,service,payloads=self.monitor()
            scope=m.invoke('scope',None,None,{})
            m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'))
            def collect(ref,version,key,phase):
                if (target=='public' and version=='public_api' or target=='tool' and version=='v' or target=='scope' and version=='scope') and phase=='after':
                    raise RuntimeError('actual collection failure')
            m.collect=collect
            with self.assertRaisesRegex(RuntimeError,'collection failure'):
                if target=='scope':m.invoke('close',scope,None,dict(completed=True))
                elif target=='tool':m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'))
                else:public['move'](1)
            if target=='scope':
                self.assertTrue(m.scopes[scope]['event']['completed']);self.assertIsInstance(m.scopes[scope]['event']['closed_seq'],int)
            else:
                row=list(m.calls.values())[-1];self.assertEqual(row['status'],'returned')
                self.assertEqual(row['finished_seq'],m._sequence)
                self.assertEqual(m.scopes[scope]['event']['operations'],[])
            m.seal()

    def test_raised_and_interrupted_calls_never_create_after_checkpoint(self):
        for error in (ValueError('candidate raised'),KeyboardInterrupt()):
            m,public,bundle,service,payloads=self.monitor()
            scope=m.invoke('scope',None,None,{})
            def fail(*args):raise error
            m.dispatch=fail
            with self.assertRaises(type(error)):m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'))
            m.invoke('close',scope,None,dict(completed=False))
            _,effects=self.classify_monitor(m,bundle,service)
            row=next(iter(m.calls.values()))
            self.assertEqual(row['status'],'interrupted' if isinstance(error,KeyboardInterrupt) else 'raised')
            self.assertEqual(row['finished_seq'] is None,isinstance(error,KeyboardInterrupt))
            self.assertEqual(payloads,[]);self.assertEqual(effects[0]['status'],'unknown')

    def test_legacy_and_corrupt_order_are_errors_only_when_effects_are_needed(self):
        from policies.ours.tool_pool.monitor import load_monitor,validate_event_order
        m,public,bundle,service,payloads=self.monitor()
        scope=m.invoke('scope',None,None,{})
        m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'));public['move'](2)
        m.invoke('close',scope,None,dict(completed=True))
        self.classify_monitor(m,bundle,service);record=load_monitor(m.root/'monitor.json')
        old=deepcopy(record);old.pop('event_order_version')
        with self.assertRaisesRegex(RuntimeError,'incompatible monitor event order'):validate_event_order(old)
        for change in ('missing','bool','reversed','operation','outside_scope','duplicate'):
            broken=deepcopy(record)
            if change=='missing':broken['calls'][0].pop('finished_seq')
            elif change=='bool':broken['calls'][0]['started_seq']=True
            elif change=='reversed':broken['calls'][0]['finished_seq']=broken['calls'][0]['started_seq']
            elif change=='operation':broken['calls'][0]['consumers'][0]['operations'][0]['finished_seq']+=100
            elif change=='outside_scope':broken['calls'][0]['finished_seq']=100
            else:broken['calls'][1]['started_seq']=broken['calls'][0]['started_seq']
            with self.subTest(change=change),self.assertRaisesRegex(RuntimeError,'integrity error'):validate_event_order(broken)
        # Ordinary Fix facts have no applicable registered effect and stay usable.
        with patch('policies.ours.tool_pool.monitor.load_monitor',return_value=old):
            calls,effects=classify(service,self.record,{'registry':{'sites':[]}})
        self.assertEqual(len(calls),2);self.assertEqual(effects,[])
        with patch('policies.ours.tool_pool.monitor.load_monitor',return_value=old):
            with self.assertRaisesRegex(RuntimeError,'incompatible monitor event order'):classify(service,self.record,bundle)
        with patch('policies.ours.tool_pool.monitor.load_monitor',return_value=broken):
            with self.assertRaisesRegex(RuntimeError,'integrity error'):classify(service,self.record,bundle)

    def test_public_raise_and_nested_collect_failure_are_distinct_from_function_return(self):
        m,public,bundle,service,payloads=self.monitor(stub_dispatch=False)
        def execute(code,observation,inputs,functions,*args):
            ref=functions['_nested']('enter','v',{})
            functions['_nested']('return',ref,{'child':True})
        def collect(ref,version,key,phase):
            if key=='dependency.v' and phase=='after':raise RuntimeError('nested evidence failed')
        m.worker.execute=execute;m.collect=collect
        scope=m.invoke('scope',None,None,{})
        with self.assertRaisesRegex(RuntimeError,'nested evidence failed'):
            m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'))
        parent,child=list(m.calls.values())
        self.assertEqual(parent['status'],'raised');self.assertEqual(child['status'],'returned')
        self.assertLess(child['finished_seq'],parent['finished_seq']);m.seal()
        def fail(value):raise ValueError('public call failed')
        public,_,_=m.bind({'move':fail},{},{},None)
        with self.assertRaisesRegex(ValueError,'public call failed'):public['move'](1)
        row=list(m.calls.values())[-1]
        self.assertEqual(row['status'],'raised');self.assertIsInstance(row['finished_seq'],int)
        self.assertNotIn('capture_id',row);self.assertEqual(m.scopes[scope]['event']['operations'],[])

    def test_record_packets_keep_full_history_order_and_derived_statistics(self):
        self.check_record_packets(closed=True)

    def test_partial_record_packets_keep_full_history_order_and_derived_statistics(self):
        self.check_record_packets(closed=False)

    def check_record_packets(self, closed):
        from policies.ours.tool_pool.monitor import load_monitor,EVENT_ORDER_VERSION
        from policies.ours.tool_pool.rebuffer import public_trace,public_monitor,get_packet
        from policies.ours.tool_pool.storage import read_json
        m,public,bundle,service,payloads=self.monitor()
        scope=m.invoke('scope',None,None,{})
        m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'));public['move'](2)
        m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'))
        if closed:m.invoke('close',scope,None,dict(completed=True))
        calls,effects=self.classify_monitor(m,bundle,service)
        self.assertEqual([e['status'] for e in effects],['pass','unknown'])
        self.assertEqual(effects[1]['reason_code'],'checkpoint_unreached')
        monitor=load_monitor(m.root/'monitor.json');body=public_trace(monitor,{},'probe')
        self.assertEqual(public_monitor(body)['event_order_version'],EVENT_ORDER_VERSION)
        for row in body['timeline']:
            self.assertEqual(row['started_seq'],m.calls[row['invocation_id']]['started_seq'])
            self.assertEqual(row['finished_seq'],m.calls[row['invocation_id']]['finished_seq'])
        row=dict(self.record,task_id='fixture-task',calls=calls,effects=effects,progress=0)
        wave=dict(wave_id='w1',interpretation_revision='test',rows=[row],fresh=[row])
        for direction in (None,'motion'):
            manifest,summary,files=get_packet(service.shared/'task',service.shared,[wave],direction,0,'fixture-task')
            trace=read_json(files['traces/T01.json'])
            self.assertEqual(trace['event_order_version'],EVENT_ORDER_VERSION)
            self.assertEqual(len(trace['fragments'][0]['calls']),3)
            self.assertEqual(len(trace['fragments'][0]['consumer_events'][0]['operations']),1)
            event=trace['fragments'][0]['consumer_events'][0]
            self.assertEqual(event['completed'],closed)
            self.assertEqual(event['closed_seq'] is None,not closed)
            stats=read_json(files['statistics.json'])['tool_statistics']['v']
            self.assertEqual(stats['runtime']['attempted'],2)
            self.assertEqual(stats['execution_effect']['outcomes'],{'pass':1,'unknown':1})

    def test_references_use_exact_eligible_checkpoint_without_future_resolution(self):
        m,public,bundle,service,payloads=self.monitor({'reference_ids':['ref']},references=[{'id':'ref'}])
        scope=m.invoke('scope',None,None,{})
        m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'));public['move'](2)
        m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'))
        m.invoke('close',scope,None,dict(completed=True))
        with patch('policies.ours.tool_pool.effects.resolve',return_value=dict(available=True)) as resolve:
            _,effects=self.classify_monitor(m,bundle,service)
        self.assertEqual(resolve.call_count,1)
        self.assertEqual(resolve.call_args.args[3:5],('capture_2','after'))
        self.assertEqual([e['status'] for e in effects],['pass','unknown'])

    def test_real_isolated_checker_gets_only_its_window(self):
        code='''def check_effect(event,api):
    assert event.checkpoint.ref and type(event.checkpoint.seq) is int
    assert event.checkpoint.operation_invocation_id
    assert len(event.checkpoint.operations)==1
    return {"status":"pass" if event.checkpoint.operations[0]["output"]["success"] else "fail"}
'''
        m,public,bundle,service,payloads=self.monitor(code=code,isolated=True)
        scope=m.invoke('scope',None,None,{})
        m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'));public['move'](1);public['move'](2)
        m.invoke('close',scope,None,dict(completed=True))
        # Only the first checkpoint has exactly one visible action. The second
        # sees both, so the checker's explicit assertion is a real checker error.
        _,effects=self.classify_monitor(m,bundle,service)
        self.assertEqual(effects[0]['status'],'fail');self.assertEqual(effects[0]['reason_code'],'criterion_observed')
        self.assertEqual(effects[1]['reason_code'],'checker_error')
