"""Independent CPU regressions for business contexts and local functional truth."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch
import numpy as np

from test_tool_pool import work, tool_contract
from policies.ours.runtime import encode, restore_public
from policies.ours.tool_pool.ours_public_api import public_context
from policies.ours.tool_pool.validation import canonical_value, fixture_preflight, FixtureError
from policies.ours.tool_pool.authoring import (classification_fixture, output_fixture, event_fixture,
                                               paired_output_quality_fixtures)
from policies.ours.tool_pool.delivery import normalize_critic

ANSWER = dict(kind='analytic_literal', explanation='Independent literal arithmetic and explicit branch answers supplied by this test.')

class BusinessContext(unittest.TestCase):
    def test_projection_codec_bindings_idempotence_and_original_leaves(self):
        a=np.arange(18,dtype=np.float32).reshape(6,3)
        original=dict(capture_id='c',capture_stamp={'step':9},input_frame=12,_reference_entity='private',
            operation='read',observation={'input_frame':23,'capture_stamp':'business','points':a},
            args=(a,None),kwargs={'input_frame':24},arm=1,empty=[],missing=None,
            public_bindings={'past':{'status':'available','gap':2,'context':{'input_frame':7,'observation':a}},
                             'absent':{'status':'missing','reason':'not recorded','context':None}})
        before=canonical_value(original);p=public_context(original)
        self.assertEqual(canonical_value(original),before)
        self.assertNotIn('input_frame',p);self.assertNotIn('capture_stamp',p);self.assertNotIn('_reference_entity',p)
        self.assertEqual(p['observation']['input_frame'],23);self.assertEqual(p['kwargs']['input_frame'],24)
        self.assertIs(p['observation']['points'],a);self.assertIsInstance(p['args'],tuple)
        self.assertNotIn('input_frame',p['public_bindings']['past']['context'])
        self.assertIsNone(p['public_bindings']['absent']['context'])
        self.assertEqual(canonical_value(p),canonical_value(public_context(p)))
        self.assertEqual(canonical_value(p),canonical_value(restore_public(encode(p))))

    def test_consumer_scope_call_and_dispatch_identical_across_collectors(self):
        from test_effect_intervals import MonitorEffectIntervals
        from policies.ours.tool_pool.runtime_public import Runtime
        results=[]
        for stamp in (dict(stamp={'step':4},camera_frames={'head_camera':8}),None,dict(stamp={'step':4},camera_frames={})):
            m,_,bundle,_,_=MonitorEffectIntervals().monitor()
            m.collect=lambda *args:stamp
            m.save_context('read',dict(value=17),kwargs={'arm':1})
            m.registry.update(aliases={'estimate':'v'},tools={'v':dict(contract={})})
            runtime=Runtime(m.registry,m.invoke)
            def prepare(ctx):
                self.assertFalse({'input_frame','capture_stamp','_reference_entity'} & ctx.keys())
                return dict(value=ctx['observation']['value'])
            with patch.dict(sys.modules,{'prepare_v':SimpleNamespace(prepare_inputs=prepare)}):
                ctx=runtime.latest_observation()
                with runtime.effect(ctx) as scope:result=scope.call('estimate')
            call=next(c for c in m.calls.values() if 'scope' in c)
            results.append((canonical_value(ctx),call['version'],call['inputs'],result))
        self.assertEqual(results[0],results[1]);self.assertEqual(results[1],results[2])

    def test_scope_binding_extensions_conflicts_and_no_id_pure_tools(self):
        from test_effect_intervals import MonitorEffectIntervals
        m,*_=MonitorEffectIntervals().monitor();m.collect=lambda *a:dict(stamp={'step':2},camera_frames={'cam':5})
        m.save_context('read',dict(input_camera='cam',value=3));ctx=m.invoke('observation',None,None,{})
        valid=m.invoke('scope',None,None,dict(ctx,arm=1));self.assertEqual(m.scopes[valid]['context']['arm'],1)
        self.assertNotIn('input_frame',m.scopes[valid]['context'])
        pure=m.invoke('scope',None,None,{'value':3});self.assertEqual(m.scopes[pure]['context'],{'value':3})
        for context in (dict(ctx,capture_id='other'),dict(ctx,capture_id=None),dict(ctx,input_frame=6),dict(ctx,capture_stamp={'step':9}),dict(ctx,_reference_entity='x')):
            with self.assertRaisesRegex(ValueError,'binding'):m.invoke('scope',None,None,context)

    def test_sealed_closed_and_interrupted_scopes_recover_original_anchor(self):
        from test_effect_intervals import MonitorEffectIntervals
        for closed,action in ((True,True),(False,True),(False,False)):
            helper=MonitorEffectIntervals();m,public,bundle,service,payloads=helper.monitor({'reference_ids':['ref']},references=[{'id':'ref'}])
            m.collect=lambda ref,version,site,phase:dict(stamp={'step':1},camera_frames={'cam':7 if site=='read' else 99})
            m.save_context('read',dict(input_camera='cam'));ctx=m.invoke('observation',None,None,{})
            scope=m.invoke('scope',None,None,dict(ctx,arm=1));m.invoke('tool',scope,'v',dict(inputs={},subject_role='output'))
            if action:public['move'](2)
            if closed:m.invoke('close',scope,None,dict(completed=True))
            m.seal();m.scopes.clear()
            def reference(*args,**kwargs):
                self.assertEqual(kwargs['anchor_context']['capture_id'],ctx['capture_id'])
                self.assertEqual(kwargs['anchor_context']['input_frame'],7)
                self.assertEqual(args[3],'capture_3')
                self.assertNotIn('input_frame',args[1])
                return {'available':True}
            with patch.object(m,'seal',return_value=None),patch('policies.ours.tool_pool.effects.resolve',side_effect=reference) as resolve:
                calls,effects=helper.classify_monitor(m,bundle,service)
            self.assertEqual([e['status'] for e in effects],['pass' if action else 'unknown'])
            self.assertEqual(resolve.call_count,int(action))
            for payload in payloads:self.assertNotIn('input_frame',payload['public_context'])
            from policies.ours.tool_pool.monitor import load_monitor
            record=load_monitor(m.root/'monitor.json');self.assertEqual(next(c for c in record['contexts'] if c['capture_id']==ctx['capture_id'])['input_frame'],7)
            self.assertNotIn('input_frame',record['calls'][0]['context'])

    def test_formal_and_published_camera_binding_use_same_anchor(self):
        from test_a12_critic_self_test import fixture
        from policies.ours.tool_pool.reference_bindings import resolve,reference_catalog
        from policies.ours.tool_pool.published_references import PublishedEvidence,resolve_published
        from policies.ours.tool_pool.views import snapshot
        root=work();source,_=fixture(root);inputs=root/'workspace/inputs';inputs.mkdir(parents=True)
        for name,data in snapshot(source,'capture_1','exec').items():
            p=inputs/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data.read_bytes() if isinstance(data,Path) else data)
        facts=json.loads((inputs/'snapshots/exec/capture_1/facts.json').read_text());evidence=PublishedEvidence(facts,inputs)
        context={'capture_id':'capture_1','target_entity':'item','input_camera':'cam'}
        for profile in ('camera_state','visible_geometry','visible_mask'):
            spec=dict(profile=profile,name='r',time_binding='context.input_frame',entity_id='cam' if profile=='camera_state' else 'item')
            if profile!='camera_state':spec['camera_binding']='context.input_camera'
            spec=normalize_critic({'metrics':[],'references':[spec]},reference_catalog(),'perception')['references'][0]
            a=resolve(spec,context,source,'capture_1','after');b=resolve_published(spec,context,evidence,'capture_1',{})
            self.assertTrue(a['available'],a);self.assertEqual(canonical_value(a),canonical_value(b))
            from policies.ours.tool_pool.reference_core import binding_context
            bound=binding_context(spec,context,facts['after'])
            self.assertEqual(bound['capture_stamp'],facts['after']['stamp'])
            self.assertFalse(resolve(spec,{k:v for k,v in context.items() if k!='capture_id'},source,'capture_1','after')['available'])
            for changed in (dict(spec,time_binding='context.custom_time'),dict(spec,unit='incompatible')):
                self.assertFalse(resolve(changed,context,source,'capture_1','after')['available'])
            bad=dict(context,observation={'input_frame':9})
            self.assertEqual(resolve(spec,bad,source,'capture_1','after')['reason_code'],'binding_error')
            self.assertEqual(resolve_published(spec,bad,evidence,'capture_1',{})['reason_code'],'binding_error')
        self.assertNotIn('input_frame',context)

    def test_case_publication_and_l3_clean_without_losing_original(self):
        from policies.ours.tool_pool.search import ProblemSearch
        from policies.ours.tool_pool.rebuffer import public_trace,externalize
        from policies.ours.tool_pool.ours_critic_api import public_case
        root=work();context=dict(capture_id='c',input_frame=8,capture_stamp={'step':1},observation=encode(np.ones((20000,3))))
        original=deepcopy(context)
        search=ProblemSearch.__new__(ProblemSearch);search.s=SimpleNamespace(shared=root);search.case_records={}
        case=dict(case_id='case',inputs={},context=context,source={},refs={},binding_manifest={'source':'private'})
        record=search.case_record(case);raw=json.loads((root/'objects'/record['context_ref']['sha256']).read_text())
        self.assertNotIn('input_frame',raw);self.assertNotIn('capture_stamp',raw)
        self.assertNotIn('binding_manifest',public_case(case));self.assertEqual(case['context'],original)
        body=public_trace(dict(contexts=[context],calls=[]),{},'raw-source');assets={}
        projected=externalize(body,assets,root/'objects')
        self.assertNotIn('input_frame',projected['fragments'][0]['public_observations'][0])
        self.assertTrue(assets);self.assertEqual(context,original)
        for path in assets.values():
            value=json.loads(path.read_text());self.assertNotIn('capture_stamp',value)

    def test_new_content_cache_identity_preserves_sampling_and_old_bytes(self):
        from test_three_level_records import fixture
        from policies.ours.tool_pool.rebuffer import get_packet
        root=work()
        from policies.ours.tool_pool.storage import publish
        def raw_public_contexts(path,data):
            if Path(path).name=='monitor.json':
                for context in data['contexts']:context.update(input_frame=11,capture_stamp={'step':1})
                for call in data['calls']:
                    if 'context' in call:call['context'].update(input_frame=11,capture_stamp={'step':1})
            return publish(path,data)
        with patch('test_execution_packages.publish',side_effect=raw_public_contexts):wave,_=fixture(root)
        with patch('policies.ours.tool_pool.rebuffer.SCHEMA','ours-public-execution-v3-audit'),patch('policies.ours.tool_pool.rebuffer.public_context',side_effect=lambda c:c):
            old=get_packet(root,root/'library',[wave],None,0,'task')
        original={k:p.read_bytes() for k,p in old[2].items()}
        new=get_packet(root,root/'library',[wave],None,0,'task')
        self.assertNotEqual(old[0]['packet_id'],new[0]['packet_id'])
        for key in ('snapshot_id','traces','records'):self.assertEqual(old[0][key],new[0][key])
        self.assertEqual(original,{k:p.read_bytes() for k,p in old[2].items()})
        self.assertIn(b'input_frame',original['traces/T01.json'])
        trace=json.loads(new[2]['traces/T01.json'].read_text())
        for fragment in trace['fragments']:
            for context in fragment['public_observations']:
                self.assertNotIn('input_frame',context);self.assertNotIn('capture_stamp',context)

class IndependentEffectAndDisplay(unittest.TestCase):
    def test_output_quality_pass_does_not_turn_failed_action_into_pass(self):
        from test_effect_intervals import MonitorEffectIntervals
        from test_tool_pool import PYTHON
        from policies.ours.tool_pool.storage import read_json,publish,identity
        helper=MonitorEffectIntervals()
        code="def check_effect(event,api):\n return {'status':'pass' if event.goal_kind=='output_quality' or event.checkpoint.operations[-1]['output']['success'] else 'fail','measurements':{}}\n"
        m,public,bundle,service,_=helper.monitor(code=code,isolated=True)
        site=bundle['registry']['sites'][0]
        final=read_json(service.shared/'evaluations'/(site['evaluation']+'.json'))
        epoch=read_json(service.shared/'epochs'/(final['epoch_id']+'.json'))
        action=epoch['critic']['effect_checkers'][0]
        quality=dict(action,goal_id='local',checker_id='local',goal_kind='output_quality',checkpoint='subject_output_available')
        epoch['critic']['effect_checkers']=[quality,action]
        eid=identity(epoch);publish(service.shared/'epochs'/(eid+'.json'),epoch)
        final=dict(final,epoch_id=eid);fid=identity(final);publish(service.shared/'evaluations'/(fid+'.json'),final)
        site.update(evaluation=fid,epoch_id=eid)
        scope=m.invoke('scope',None,None,{})
        m.invoke('tool',scope,'v',dict(inputs={'value':1},subject_role='output'))
        self.assertFalse(public['move'](0)['success'])
        m.invoke('close',scope,None,dict(completed=True))
        _,effects=helper.classify_monitor(m,bundle,service)
        self.assertEqual({x['goal_kind']:x['status'] for x in effects},{'output_quality':'pass','execution_effect':'fail'})

    def test_preparation_summary_precedes_large_preview_in_production_reader(self):
        from policies.ours.tool_pool.packet_reader import Reader,dumps
        root=work();inputs=root/'inputs';folder=inputs/'prepared/p01';folder.mkdir(parents=True)
        bundle=dict(version='test',preview=[{'case_ref':str(i)} for i in range(4000)],preparation_contract={},target={},
                    summary=dict(attempted=5000,case_count=4000,exclusion_counts={'input_unavailable':1000},seed_counts={'1':4000}))
        (folder/'bundle.json').write_text(json.dumps(bundle))
        reader=Reader(inputs);reader.packet=lambda:dict(role='A12',stage='test',facts={})
        prepared=reader.read_sections(['prepared'],problem_id='p01')['prepared']['value']
        self.assertEqual(list(prepared)[:5],['version','summary','preview','preparation_contract','target'])
        self.assertEqual(prepared['summary'],bundle['summary'])
        body=dumps(prepared);self.assertLess(body.index('"summary"'),body.index('"preview"'))


class FixtureConstruction(unittest.TestCase):
    def setUp(self):
        self.case={'inputs':{'value':7},'context':{'value':7}}
        self.config=normalize_critic({'metrics':[]},{},'perception');self.checker=self.config['effect_checkers'][0]
    def test_classification_flag_strict_and_only_for_classification(self):
        for bad in (1,0,None,'true'):
            with self.assertRaises(ValueError):classification_fixture(case=self.case,expected={'evaluation_status':'quality'},answer_source=ANSWER,prepare_from_context=bad)
        valid=classification_fixture(case=self.case,expected={'evaluation_status':'quality'},answer_source=ANSWER,prepare_from_context=True)
        self.assertTrue(valid['prepare_from_context'])
        for flag in (True,False):
            bad=output_fixture(case=self.case,output={},role='example',expected={'ready':False},answer_source=ANSWER);bad['prepare_from_context']=flag
            with self.assertRaisesRegex(FixtureError,'classification-only'):fixture_preflight([bad],tool_contract(),self.config,set())
    def test_declared_rejection_requires_independent_extraction_coverage(self):
        fixtures=[classification_fixture(case=self.case,expected={'evaluation_status':'quality'},answer_source=ANSWER,prepare_from_context=True)]
        for role,value in [('better',8),('worse',6),('boundary',7)]:
            fixtures.append(output_fixture(case=self.case,output={'value':value},role=role,pair_id='numeric',expected={'ready':False},answer_source=ANSWER))
        target=tool_contract({'output_schema':{'normal':{},'rejection':{'type':'object','required':['reject']}}})
        with self.assertRaisesRegex(FixtureError,'expected_rejection'):
            fixture_preflight(fixtures,target,self.config,set())

    def test_paired_records_copy_and_reference_subset(self):
        refs={'used':{'value':[1]},'offline_only':{'value':[2]}}
        checker=dict(self.checker,reference_ids=['used'])
        a,b=paired_output_quality_fixtures(case=self.case,output={'value':7},checker=checker,references=refs,
            output_expected={'ready':True},event_expected={'status':'pass'},answer_source=ANSWER)
        a={k:restore_public(v) for k,v in a.items()};b={k:restore_public(v) for k,v in b.items()}
        self.assertEqual(set(a['references']),set(refs));self.assertEqual(set(b['references']),{'used'})
        a['case']['inputs']['value']=99;self.assertEqual(b['event']['subjects'][0]['inputs']['value'],7)
        b['event']['subjects'][0]['output']['value']=8;self.assertEqual(a['output']['value'],7)
        self.assertEqual(self.case['inputs']['value'],7)
        for invalid in (dict(checker,subject_roles=['a','b']),dict(checker,goal_kind='execution_effect',checkpoint='consumer_completed')):
            with self.assertRaises(ValueError):paired_output_quality_fixtures(case=self.case,output={},checker=invalid,references=refs,output_expected={'ready':False},event_expected={'status':'fail'},answer_source=ANSWER)

ASSESS = '''def classify_case(case,api):
    return {'evaluation_status':'quality','reason':'synthetic integer input'}
def assess(inputs,output):
    done=output['value']==inputs['value']
    return {'score':100 if done else 0,'ready':done,'measurements':{}}
def evaluate(output,case,api):
    return assess(case.inputs,output)
def check_effect(event,api):
    s=event.subjects[0]
    return {'status':'pass' if assess(s.inputs,s.output)['ready'] else 'fail','measurements':{}}
'''

class NativeFunctionalAcceptance(unittest.TestCase):
    def package(self,code=ASSESS, **options):
        from test_a12_critic_self_test import A12CriticSelfTest
        helper=A12CriticSelfTest();w,*_=helper.package(config={},code=code,inputs={'value':7},context={'value':7}, **options)
        case={'inputs':{'value':7},'context':{'value':7}};checker=normalize_critic({'metrics':[]},{},'perception')['effect_checkers'][0]
        fixtures=[classification_fixture(case=case,expected={'evaluation_status':'quality'},answer_source=ANSWER,prepare_from_context=True)]
        for role,value,score,ready in [('better',7,100,True),('worse',6,0,False),('boundary',7,100,True),('example',70,0,False)]:
            fixtures.append(output_fixture(case=case,output={'value':value},role=role,pair_id='scalar',expected={'score_min':score,'score_max':score,'ready':ready},answer_source=ANSWER))
        for value,status in ((7,'pass'),(6,'fail')):
            pair=paired_output_quality_fixtures(case=case,output={'value':value},checker=checker,references={},
                output_expected={'ready':status=='pass'},event_expected={'status':status},answer_source=ANSWER)
            fixtures.extend(pair)
        path=w/'outputs/submission/problems/p01/critic_fixtures.jsonl';path.write_text(''.join(json.dumps(f)+'\n' for f in fixtures))
        return helper,w,path,fixtures
    def test_shared_assessment_and_independent_bad_function_rejections(self):
        variants={'correct':ASSESS,'wrong_ready':ASSESS.replace("'ready':done","'ready':True"),
                  'presence_only':ASSESS.replace("'pass' if assess(s.inputs,s.output)['ready'] else 'fail'","'pass'"),
                  'out_of_domain':ASSESS.replace("done=output['value']==inputs['value']","done=output['value']>=inputs['value']")}
        for kind,code in variants.items():
            with self.subTest(kind=kind):
                helper,w,_,_=self.package(code);result,summary=helper.run_cli(w,[])
                self.assertEqual(result.returncode==0,kind=='correct',summary)
    def test_label_cannot_improve_unchanged_numeric_output(self):
        for bad in (False,True):
            code=ASSESS.replace("'score':100 if done else 0","'score':(100 if done else 0)+output.get('label_bonus',0)") if bad else ASSESS
            helper,w,path,fixtures=self.package(code)
            fixtures.append(output_fixture(case={'inputs':{'value':7},'context':{'value':7}},output={'value':7,'label_bonus':5},
                role='example',expected={'score_min':100,'score_max':100,'ready':True},answer_source=ANSWER))
            path.write_text(''.join(json.dumps(f)+'\n' for f in fixtures));result,summary=helper.run_cli(w,[])
            self.assertEqual(result.returncode==0,not bad,summary)
    def test_actual_preparer_output_and_error_domain(self):
        for source,message in [("def prepare_inputs(c): return {'value':c['value']+1}\n",'independent expected inputs'),
                               ("def prepare_inputs(c): return {'value':(c['value'],)}\n",'independent expected inputs'),
                               ("from ours_public_api import InputUnavailable\ndef prepare_inputs(c): raise InputUnavailable('filtered')\n",'preparer_filtered_declared_case'),
                               ("def prepare_inputs(c): raise RuntimeError('implementation bug')\n",'implementation bug')]:
            helper,w,_,_=self.package();folder=w/'outputs/submission/problems/p01';(folder/'prepare_inputs.py').write_text(source)
            bundle=w/'inputs/prepared/p01/bundle.json';value=json.loads(bundle.read_text());value['prepare_sha256']=hashlib.sha256(source.encode()).hexdigest();bundle.unlink();bundle.write_text(json.dumps(value))
            result,summary=helper.run_cli(w,[]);self.assertNotEqual(result.returncode,0,summary);self.assertIn(message,json.dumps(summary))
    def test_independent_chain_cannot_be_replaced_by_case_ref_or_false_flag(self):
        for mode in ('absent','false','case_ref'):
            helper,w,path,fixtures=self.package();f=fixtures[0]
            if mode=='absent':f.pop('prepare_from_context')
            elif mode=='false':f['prepare_from_context']=False
            else:f.pop('case');f['case_ref']='case_01'
            path.write_text(''.join(json.dumps(f)+'\n' for f in fixtures));result,summary=helper.run_cli(w,[])
            self.assertNotEqual(result.returncode,0);self.assertIn('independent synthetic prepare_from_context',json.dumps(summary))


class PreparationAndSubgoals(unittest.TestCase):
    def test_legal_difficult_inputs_reach_original_sampler_and_public_disk_values(self):
        from test_a12_demand_protocol import setup_stage
        from test_current_protocol import indexed
        from policies.ours.tool_pool.preparation import prepare,load_prepared
        def with_host_metadata(root,contexts):
            return indexed(root,[dict(c,context=dict(c['context'],input_frame=11,capture_stamp={'step':1})) for c in contexts])
        with patch('test_a12_demand_protocol.indexed',side_effect=with_host_metadata):
            root,cfg,w,index=setup_stage(count=16)
        source_bytes=Path(cfg['source_index']).read_bytes()
        (w/'outputs/submission/prepare_inputs.py').write_text("def prepare_inputs(c):\n assert 'input_frame' not in c and 'capture_stamp' not in c\n return {'value':c['observation']['value'],'sufficient':False}\n")
        result=prepare(cfg,w,None);_,cases,_=load_prepared(cfg,w/'outputs/submission')
        self.assertEqual(result['case_count'],4);self.assertEqual(result['attempted'],4)
        self.assertEqual(result['exclusion_counts'],{})
        self.assertTrue(all(restore_public(c['inputs'])['sufficient'] is False for c in cases))
        self.assertTrue(all(c['context']['input_frame']==11 for c in cases))
        self.assertEqual(Path(cfg['source_index']).read_bytes(),source_bytes)
        bundle=json.loads((w/result['index_path']).read_text())
        for key in ('attempted','case_count','exclusion_counts','seed_counts','binding_counts','errors_path'):
            self.assertEqual(bundle['summary'].get(key),result.get(key))
        for row in bundle['preview']:
            record=json.loads((w/'inputs'/row['file']).read_text())
            context=json.loads((w/'inputs'/record['context_ref']['file']).read_text())
            self.assertNotIn('input_frame',context);self.assertNotIn('capture_stamp',context)

    def test_declared_rejection_chain_is_reachable_and_filtering_fails(self):
        code=ASSESS.replace("return {'evaluation_status':'quality','reason':'synthetic integer input'}",
            "return {'evaluation_status':'quality' if case.inputs['value']>=0 else 'expected_rejection','reason':'declared sign domain'}")
        code=code[:code.index('def check_effect')]+"""def check_effect(event,api):
    s=event.subjects[0]
    if 'reject' in s.output:
        correct=s.inputs['value']<0
    else:
        correct=s.inputs['value']>=0 and s.output['value']==s.inputs['value']
    return {'status':'pass' if correct else 'fail','measurements':{}}
"""
        contract={'normal':{'type':'object','required':['value'],'properties':{'value':{'type':'integer'}},'additionalProperties':False},
                  'rejection':{'type':'object','required':['reject'],'properties':{'reject':{'const':True}},'additionalProperties':False}}
        for filtered in (False,True):
            source="from ours_public_api import InputUnavailable\ndef prepare_inputs(c):\n"+(
                " if c['value']<0: raise InputUnavailable('weak but legal input')\n" if filtered else '')+" return {'value':c['value']}\n"
            helper,w,path,fixtures=NativeFunctionalAcceptance().package(code,prepare_source=source,target_overrides={'output_schema':contract,
                'output_handling':{'normal':'consume value','rejection':'skip only when input is negative'}})
            fixtures.append(classification_fixture(case={'inputs':{'value':-1},'context':{'value':-1}},prepare_from_context=True,
                expected={'evaluation_status':'expected_rejection'},answer_source=ANSWER))
            checker=normalize_critic({'metrics':[]},{},'perception')['effect_checkers'][0]
            for value,status in ((-1,'pass'),(7,'fail')):
                fixtures.append(event_fixture(checker=checker,public_context={'value':value},subjects=[{'inputs':{'value':value},'output':{'reject':True},'subject_role':'output'}],
                    references={},reached=True,expected={'status':status},answer_source=ANSWER))
            path.write_text(''.join(json.dumps(f)+'\n' for f in fixtures));result,summary=helper.run_cli(w,[])
            self.assertEqual(result.returncode==0,not filtered,summary)
            if filtered:self.assertIn('preparer_filtered_declared_case',json.dumps(summary))

    def test_schema_guaranteed_subgoal_can_pass_without_overall_ready(self):
        code=ASSESS[:ASSESS.index('def check_effect')]+"""def check_effect(event,api):
    return {'status':'pass' if event.subjects[0].output['value']==int(event.subjects[0].output['value']) else 'fail','measurements':{}}
"""
        contract={'normal':{'type':'object','required':['value'],'properties':{'value':{'type':'integer'}},'additionalProperties':False},'rejection':None}
        helper,w,path,fixtures=NativeFunctionalAcceptance().package(code,target_overrides={'output_schema':contract})
        for fixture in fixtures:
            if 'event' in fixture:fixture['expected']={'status':'pass'}
        checker=normalize_critic({'metrics':[]},{},'perception')['effect_checkers'][0]
        # JSON Schema integer also admits integral floats; keep the same contract.
        fixtures.extend(paired_output_quality_fixtures(case={'inputs':{'value':7},'context':{'value':7}},output={'value':7.0},
            checker=checker,references={},output_expected={'ready':True},event_expected={'status':'pass'},answer_source=ANSWER))
        fixtures.append(output_fixture(case={'inputs':{'value':7},'context':{'value':7}},output={'value':'invalid'},role='example',
            expected={'contract_error':True},answer_source=ANSWER))
        path.write_text(''.join(json.dumps(f)+'\n' for f in fixtures));result,summary=helper.run_cli(w,[])
        self.assertEqual(result.returncode,0,summary);self.assertTrue(summary['ready_false']);self.assertTrue(summary['effect_statuses']['pass'])

    def test_preparation_chain_preserves_array_dtype_tuple_and_bound_public_values(self):
        for wrong_dtype in (False,True):
            source="import numpy as np\ndef prepare_inputs(c):\n v=c['value']\n return {'value':v.astype(np.float64) if isinstance(v,np.ndarray) else v}\n" if wrong_dtype else "def prepare_inputs(c): return {'value':c['value']}\n"
            helper,w,path,fixtures=NativeFunctionalAcceptance().package(prepare_source=source)
            value=(np.array([1,2],dtype=np.float32),None,[])
            # An independent array extraction exercises dtype equality; the tuple
            # source/binding is retained through the same worker codec.
            case={'inputs':{'value':value[0]},'context':{'value':value[0],'history':value,
                'public_bindings':{'past':{'status':'available','context':{'observation':value}},'missing':{'status':'missing','context':None}}}}
            fixtures.append(classification_fixture(case=case,prepare_from_context=True,expected={'evaluation_status':'quality'},answer_source=ANSWER))
            path.write_text(''.join(json.dumps(f)+'\n' for f in fixtures));result,summary=helper.run_cli(w,[])
            self.assertEqual(result.returncode==0,not wrong_dtype,summary)
