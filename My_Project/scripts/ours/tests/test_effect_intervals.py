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


class MonitorEffectIntervals(unittest.TestCase):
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

    def two_outputs(self):
        m,public,bundle,service,payloads=self.monitor()
        scope=m.invoke('scope',None,None,{})
        m.invoke('tool',scope,'v',dict(inputs={'value':'A'},subject_role='output'))
        public['move'](1)
        m.invoke('tool',scope,'v',dict(inputs={'value':'B'},subject_role='output'))
        public['move'](2)
        m.invoke('close',scope,None,dict(completed=True))
        calls,effects=self.classify_monitor(m,bundle,service)
        return m,payloads,effects

    def test_later_output_cannot_consume_earlier_action(self):
        m,payloads,effects=self.two_outputs()
        b=next(c for c in m.calls.values() if c.get('output')=={'value':'B'})
        moves=[c for c in m.calls.values() if c['call_site']=='move']
        self.assertEqual([e['checkpoint_ref'] for e in effects if e['subjects']==[b['invocation_id']]],
                         [moves[1]['capture_id']])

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
        from policies.ours.tool_pool.monitor import load_monitor,EVENT_ORDER_VERSION
        from policies.ours.tool_pool.rebuffer import public_trace,public_monitor,get_packet
        from policies.ours.tool_pool.storage import read_json
        m,public,bundle,service,payloads=self.monitor()
        scope=m.invoke('scope',None,None,{})
        m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'));public['move'](2)
        m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'))
        m.invoke('close',scope,None,dict(completed=True))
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
