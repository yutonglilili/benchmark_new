"""L1/L2/L3 behavior against production projection, packet and Reader paths."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from policies.ours.runtime import encode as codec
from policies.ours.tool_pool.record_content import Projector, encoded, L2_VALUE_MAX_BYTES
from policies.ours.tool_pool.rebuffer import get_packet, public_trace, SAMPLING, snapshot_identity
from policies.ours.tool_pool.packet_reader import Reader, ProjectionError
from policies.ours.tool_pool.storage import encode, publish, read_json
from test_execution_packages import recorded_wave


def project(value):
    p=Projector();result=p.finish(p.payload(value));return result,p.assets


def fixture(root, output=None, error=None):
    wave,monitor=recorded_wave(root)
    if output is not None:monitor['calls'][0]['output']=output
    if error is not None:monitor['calls'][1]['error']=error
    path=root/'native/monitor.json';path.chmod(0o644);path.write_bytes(encode(monitor))
    trace=root/'native/trace.json';data=read_json(trace)
    data['files'][str(path)]=hashlib.sha256(path.read_bytes()).hexdigest()
    trace.chmod(0o644);trace.write_bytes(encode(data))
    row=wave['rows'][0];row['trace_checksum']=hashlib.sha256(trace.read_bytes()).hexdigest()
    row['execution_record']['trace_checksum']=row['trace_checksum']
    return wave,monitor


def mount(root,wave,q=None,cache=None):
    manifest,summary,files=get_packet(root,root/'library',[wave],q,0,'task')
    inputs=root/'workspace/inputs';scope='directions/'+q if q else 'global'
    prefix='rebuffer/'+scope+'/'
    for name,source in files.items():
        dst=inputs/prefix/name;dst.parent.mkdir(parents=True,exist_ok=True);dst.write_bytes(source.read_bytes())
    binding={k:manifest[k] for k in ('packet_id','snapshot_id','scope','records','files')}
    binding.update(root='inputs/'+prefix,manifest_sha256=hashlib.sha256(encode(manifest)).hexdigest())
    publish(inputs/'task_packet.json',dict(role='A3' if q else 'A4',stage='test',source_version='stage-v1',
        facts={},record_binding=binding,tool_definitions={}))
    return Reader(inputs,export_cache=cache),manifest,summary,files


class ContentProjection(unittest.TestCase):
    def test_summary_revision_republishes_without_resampling_or_mutating_old_packet(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);wave,_=fixture(root)
            first=get_packet(root,root/'library',[wave],None,3,'task')
            old_bytes={name:path.read_bytes() for name,path in first[2].items()}
            with patch('policies.ours.tool_pool.rebuffer.SUMMARY_REVISION','next-summary'):
                second=get_packet(root,root/'library',[wave],None,3,'task')
            self.assertNotEqual(first[0]['packet_id'],second[0]['packet_id'])
            self.assertEqual(first[0]['snapshot_id'],second[0]['snapshot_id'])
            self.assertEqual(first[0]['traces'],second[0]['traces'])
            self.assertEqual(first[0]['records'],second[0]['records'])
            self.assertEqual(old_bytes,{name:path.read_bytes() for name,path in first[2].items()})

    def test_program_statistics_deduplicate_fragments_and_preserve_nested_invocations(self):
        from policies.ours.tool_pool.rebuffer import record_statistics,trace_body
        from policies.ours.tool_pool.execution import load_trace
        with TemporaryDirectory() as tmp:
            root=Path(tmp);wave,_=fixture(root)
            body,row=trace_body(wave['rows'][0],load_trace(wave['rows'][0]),None,None,{},root/'objects')
            from copy import deepcopy
            body['fragments'].append(deepcopy(body['fragments'][0]))
            details=record_statistics({'T01':body},[wave],[row])
            stats=details['sampled_program_statistics'][0]
            self.assertEqual(stats['generated_tool_calls'],2)
            self.assertEqual(stats['executions'],1)
            self.assertEqual({t['tool_version']:t['calls'] for t in stats['tools']},{'v1':1,'v2':1})
            self.assertTrue(all(t['executions_with_calls']==1 for t in stats['tools']))

    def test_small_arrays_tuples_complex_and_missing_values_are_complete(self):
        value=codec(dict(position=np.array([.125,-.5,1.75],dtype=np.float32),
            matrix=np.eye(4),pair=(0,False,None),empty=np.empty((0,3)),z=np.array([1+2j,complex(np.nan,np.inf)])))
        shown,assets=project(value)
        self.assertFalse(assets)
        self.assertEqual(shown['position'],dict(__ours_array__=True,dtype='float32',shape=[3],items=[.125,-.5,1.75]))
        self.assertEqual(shown['matrix']['items'],np.eye(4).tolist())
        self.assertEqual(shown['pair'],{'__ours_tuple__':[0,False,None]})
        self.assertEqual(shown['empty']['shape'],[0,3]);self.assertEqual(shown['empty']['items'],[])
        self.assertIn('__ours_complex__',shown['z']['items'][0])
        self.assertNotIn('npy',json.dumps(shown))

    def test_boundaries_and_readable_expansion(self):
        self.assertEqual(project('x'*8190)[0],'x'*8190)
        self.assertTrue(project('x'*8191)[0]['__ours_record_asset__'])
        self.assertEqual(L2_VALUE_MAX_BYTES,8192)
        self.assertFalse(project(codec(np.zeros(256)))[1])
        with patch('numpy.load',side_effect=AssertionError('must not decode L3 arrays')):
            self.assertTrue(project(codec(np.zeros(257)))[1])
        self.assertTrue(project(codec(np.full(256,1.123456789+2.123456789j)))[1])

    def test_aggregate_large_dict_list_tuple_unicode_and_deep_tree(self):
        examples=[['x'*2000]*2048,{str(i):'x'*200 for i in range(2048)},codec(tuple(['x'*2000]*2048)),
                  {'root':{'branches':[{str(i):'a'*100} for i in range(2048)]}},'汉'*10000]
        for value in examples:
            with self.subTest(kind=type(value).__name__):
                shown,assets=project(value)
                self.assertEqual(len(assets),1)
                self.assertEqual(json.loads(next(iter(assets.values()))),value["root"]["branches"] if isinstance(value,dict) and "root" in value else value)
                self.assertTrue((shown['root']['branches'] if isinstance(value,dict) and 'root' in value else shown)['__ours_record_asset__'])
                self.assertLess(len(encoded(shown)),1000)

    def test_parent_replacement_prunes_unreachable_children_but_keeps_shared_values(self):
        child=codec(np.zeros(1000));parent={str(i):'x'*200 for i in range(100)};parent['array']=child
        p=Projector();planned=p.payload(parent);out=p.finish(planned)
        self.assertEqual(len(p.assets),1)
        self.assertNotIn('__ours_record_asset__',next(iter(p.assets.values())).decode())
        p=Projector();a=p.payload(parent);b=p.payload(child);p.finish([a,b])
        self.assertEqual(len(p.assets),2)
        shown,assets=project([child]*3000)
        self.assertIsInstance(shown,list);self.assertEqual(len(assets),1)
        self.assertEqual(len({v['sha256'] for v in shown}),1)

    def test_long_error_summary_keys_stay_short_and_timeline_is_light(self):
        error='汉'*10000
        monitor=dict(calls=[dict(invocation_id='call1',version='v',status='raised',error=error,inputs={},call_no=1)],contexts=[])
        content=public_trace(monitor,{},'sha')
        self.assertNotIn('error',content['timeline'][0])
        self.assertNotIn('inputs',content['timeline'][0])
        self.assertEqual(content['fragments'][0]['calls'][0]['error'],error)
        counts=content['summary']['recorded_error_counts']
        self.assertTrue(all(len(key)<100 for key in counts))
        self.assertEqual(next(iter(counts.values()))['preview'],error[:160])
        self.assertFalse(next(iter(counts.values()))['preview_complete'])


class ThreeLevelReader(unittest.TestCase):
    def test_l1_is_compact_and_l2_small_values_do_not_load_l3(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);wave,_=fixture(root,dict(pose=codec(np.eye(4)),points=codec(np.zeros((10000,3)))))
            reader,manifest,summary,files=mount(root,wave)
            self.assertNotIn('recorded_progress',json.dumps(summary));self.assertNotIn('conditions',json.dumps(summary))
            self.assertTrue(summary['tools']);self.assertIn('statistics.json',files)
            with patch('numpy.load',side_effect=AssertionError('L2 must not decode L3')):
                body=reader.read_records(['global:T01:F01'])['global:T01:F01']['value']
                full=reader.query(dict(records=['global:T01:F01'],view='full'))
            self.assertEqual(body['fragment']['calls'][0]['output']['pose']['items'],np.eye(4).tolist())
            asset=body['fragment']['calls'][0]['output']['points']
            self.assertIn(asset['asset_id'],manifest['assets']);self.assertIn('full_query',asset)
            self.assertEqual(reader.read_record_assets([asset['asset_id']])[asset['asset_id']]['delivery'],'description')
            self.assertTrue(full['source_version'])
            with patch('numpy.load',side_effect=AssertionError('huge L3 must be delivered as a file')):
                delivered=reader.read_record_assets([asset['asset_id']],True)[asset['asset_id']]
            self.assertEqual(delivered['delivery'],'file');self.assertFalse(delivered['original_displayed'])

    def test_l3_text_full_scope_and_tampering(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);wave,_=fixture(root,codec(np.arange(257)))
            reader,manifest,_,_=mount(root,wave)
            asset_id=next(iter(manifest['assets']))
            value=reader.read_record_assets([asset_id],True)[asset_id]
            self.assertEqual(value['delivery'],'text');self.assertEqual(value['value']['items'],list(range(257)))
            with self.assertRaises(ValueError):reader.read_record_assets([asset_id.replace('global:','direction:manipulation:')],True)
            file=reader.authorized_path(value['file']);file.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'changed'):reader.read_record_assets([asset_id],True)

    def test_exact_version_fragment_dedup_and_pointer_projection(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);wave,_=fixture(root,{'a/b':{'~value':[0,False,None]}})
            reader,manifest,_,_=mount(root,wave)
            tool=reader.read_records(['global:tool:v1'])['global:tool:v1']['value']
            self.assertEqual(tool['statistics']['runtime']['attempted'],1)
            self.assertEqual(len(tool['fragments']),1)
            missing=reader.read_records(['global:tool:not-a-version'])['global:tool:not-a-version']['value']
            self.assertEqual(missing['coverage']['matched_fragments'],0)
            mixed=reader.read_records(['global:T01','global:T01:F01','global:tool:v1','global:tool:v2'])
            self.assertIn('selection_ref',mixed['global:T01:F01']['value']['fragment'])
            projected=reader.read_records(['global:T01:F01'],['/fragment/calls/0/output/a~1b/~0value/1'])['global:T01:F01']['value']
            self.assertIs(projected['fields'][0]['value'],False)
            self.assertTrue(projected['projection_complete']);self.assertFalse(projected['record_complete'])
            with self.assertRaises(ProjectionError):reader.read_records(['global:T01:F01'],['/fragment/calls/99'])
            with self.assertRaises(ValueError):reader.read_records(['global:T01:F01'],['/fragment/~bad'])
            self.assertEqual(reader.read_records(['global:statistics'])['global:statistics']['value']['history_records']['denominator'],1)

    def test_pure_continuation_reuses_export_and_mixed_queries_rebuild(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);wave,_=fixture(root,{str(i):'x'*100 for i in range(50)})
            cache={};reader,_,_,_=mount(root,wave,cache=cache)
            # Repeat valid selectors to form a long L2 export without adding physical facts.
            body=reader.record_value('global:T01',*reader.record_manifest())
            body['padding']=[dict(note='z'*1000,index=n) for n in range(30)]
            path=reader.authorized_path('inputs/rebuffer/global/traces/T01.json')
            path.write_bytes(encode(body))
            manifest=read_json(reader.authorized_path('inputs/rebuffer/global/manifest.json'))
            manifest['files']['traces/T01.json']=hashlib.sha256(path.read_bytes()).hexdigest()
            reader.authorized_path('inputs/rebuffer/global/manifest.json').write_bytes(encode(manifest))
            issued=reader.packet();issued['facts']['objective']=dict(value='test');issued['record_binding']['files']=manifest['files']
            issued['record_binding']['manifest_sha256']=hashlib.sha256(encode(manifest)).hexdigest()
            packet_file=reader.inputs_root/'task_packet.json';packet_file.chmod(0o644);packet_file.write_bytes(encode(issued))
            first=reader.query(dict(records=['global:T01']))
            self.assertFalse(first['complete']);self.assertTrue(cache)
            with patch.object(Reader,'read_records',side_effect=AssertionError('must reuse frozen export')):
                page=Reader(reader.inputs_root,export_cache=cache).query(first['next_query'])
            self.assertEqual(page['export_version'],first['export_version'])
            export=reader.inputs_root.parent/first['export_file'];export.chmod(0o644);export.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'identity changed'):
                Reader(reader.inputs_root,export_cache=cache).query(first['next_query'])
            # Adding a stage section bypasses this immutable-only cache.
            with patch.object(Reader,'read_records',side_effect=RuntimeError('recomputed')):
                with self.assertRaisesRegex(RuntimeError,'recomputed'):
                    Reader(reader.inputs_root,export_cache=cache).query(dict(records=['global:T01'],sections=['objective']))


if __name__=='__main__':unittest.main()

class StageIntegration(unittest.TestCase):
    def test_metric_denominator_and_previous_inner_comparison(self):
        from policies.ours.tool_pool.validation import metric_statistics
        from policies.ours.tool_pool.views import feedback_brief
        plan=[dict(case_id=str(n),evaluation_status='quality' if n<3 else 'unscorable') for n in range(4)]
        rows=[dict(case_id='0',evaluation_status='scored',measurements=dict(error=0)),
              dict(case_id='1',evaluation_status='scored',measurements={}),
              dict(case_id='2',evaluation_status='error',measurements={}),
              dict(case_id='3',evaluation_status='scored',measurements=dict(error=999))]
        metric=metric_statistics(rows,plan,[dict(name='error',scopes=['quality'])])['error']
        self.assertEqual((metric['denominator'],metric['present_n'],metric['missing_n'],metric['mean']),(2,1,1,0))
        feedback=dict(epoch_id='epoch',candidate_summaries=[dict(version=f'v{i}',inner=(i-1)//3+1,champion=i==1) for i in range(1,10)],delivery_attempts=[])
        displayed=feedback_brief(feedback)
        self.assertEqual([r['version'] for r in displayed['candidate_summaries']],['v1','v7','v8','v9'])
        feedback['delivery_attempts']=[dict(inner=4,error='group rolled back')]
        displayed=feedback_brief(feedback)
        self.assertEqual([r['version'] for r in displayed['candidate_summaries']],['v1'])
        self.assertEqual(displayed['delivery_attempts'],feedback['delivery_attempts'])

    def test_short_handoff_and_successful_pool_delta(self):
        from types import SimpleNamespace
        from policies.ours.tool_pool.controller import delivery_summaries
        from policies.ours.tool_pool.pool import pool_delta
        with TemporaryDirectory() as tmp:
            root=Path(tmp);folder=root/'outer_01/problems/p01'
            publish(folder/'problem_state.json',dict(problem=dict(id='p01',use_plan='consume'),target=dict(objective='objective'),
                epoch_id='epoch',source_contexts=[['e','c']],judgments=dict(known_issues=['recorded limitation'])))
            publish(folder/'search_exit.json',dict(stop_reason='MAX_ROUNDS'))
            summary=delivery_summaries(SimpleNamespace(root=root),1,{'v':dict(epoch_id='epoch',ranking=dict(coverage={}))})[0]
            self.assertEqual(summary['known_issues'],['recorded limitation']);self.assertEqual(summary['stop_reason'],'MAX_ROUNDS')
            before=dict(tools=dict(old={},existing={}),lineage={})
            after=dict(tools=dict(existing={},new={}),lineage=dict(existing=['old'],new=['old']))
            delta=pool_delta(before,after)
            self.assertEqual(delta['add'],['new']);self.assertEqual(delta['remove'],['old'])
            self.assertEqual({r['new'] for r in delta['replace']},{'existing','new'})

    def test_historical_sources_have_exact_program_groups_without_role_expansion(self):
        from policies.ours.tool_pool.views import task_packet
        from test_tool_pool import packet_material
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            materials={f'history/{pid}/policy.py':f'def run_task(public,tools): return {n}\n'.encode() for n,pid in enumerate(('old1','old2'))}
            histories={pid:dict(program_id=pid,file=f'history/{pid}/policy.py',business_files={'policy.py':f'history/{pid}/policy.py'}) for pid in ('old1','old2')}
            for role in ('A3','A5','A4','A12'):
                files=packet_material(role,materials)
                packet=task_packet('stage',role,dict(historical_programs=histories),{},files)
                if role in ('A3','A5'):
                    self.assertEqual(set(packet['source_groups']),{'history:old1','history:old2'})
                    inputs=root/role/'inputs';inputs.mkdir(parents=True)
                    for name,data in files.items():
                        path=inputs/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
                    publish(inputs/'task_packet.json',packet)
                    one=Reader(inputs).source('history:old1');two=Reader(inputs).source('history:old2')
                    self.assertNotEqual(one['files'],two['files'])
                else:self.assertEqual(packet['source_groups'],{})

    def test_candidate_sources_and_physical_call_coverage(self):
        from policies.ours.tool_pool.services import TaskServices,candidate_associations
        with TemporaryDirectory() as tmp:
            root=Path(tmp);wave,_=fixture(root)
            svc=TaskServices.__new__(TaskServices);svc.root=root;svc.shared=root/'library';svc.seed=0;svc.task=dict(task_id='task')
            binding,summary,materials=svc.record_packet([wave])
            packet=dict(record_binding=binding,problem_summaries=[dict(epoch_id='epoch',source_contexts=[['exec1','capture_1'],['outside','capture']])])
            candidates={'v1':dict(epoch_id='epoch',problem_id='p01',use_plan='use'),'new':dict(epoch_id='epoch',problem_id='p01',use_plan='use')}
            reused=dict(wave,wave_id='cache-wave',fresh=[])
            results=candidate_associations([wave,reused],candidates,packet,materials)
            self.assertEqual(results[0]['history']['status'],'in_packet');self.assertEqual(results[0]['history']['recorded_calls'],1)
            self.assertEqual(results[1]['history']['status'],'no_recorded_calls')
            self.assertEqual([s['status'] for s in results[0]['problem_sources']],['in_packet','outside_sample'])
            binding,_,materials=svc.record_packet([wave],'navigation');packet['record_binding']=binding
            results=candidate_associations([wave],candidates,packet,materials)
            self.assertEqual(results[0]['history']['status'],'outside_sample')

    def test_rejected_program_receipt_keeps_original_index(self):
        from test_problem_evolution import service_fixture
        from test_tool_pool import write_program,work
        svc,_,_=service_fixture();draft=work()
        for name in ('program_01','program_02'):(draft/name).mkdir()
        write_program(draft/'program_01','def broken(:',aliases=[])
        write_program(draft/'program_02','def run_task(public,tools): return 2',aliases=[])
        with patch('policies.ours.tool_pool.trusted_checks.receipt_for',return_value=None):
            programs=svc.programs(draft,{}, {},svc.pool.initial)
        self.assertEqual([p['candidate_index'] for p in programs.values()],[2])
        rejected=read_json(svc.root/'outer_01/rejected_programs/program_01.json')
        self.assertEqual((rejected['candidate_index'],rejected['candidate_name']),(1,'program_01'))

class PublicationIO(unittest.TestCase):
    def test_twenty_references_publish_and_read_one_asset_without_global_monitor_rebuild(self):
        from policies.ours.tool_pool.rebuffer import externalize,SCHEMA
        from policies.ours.tool_pool.execution import TrustedTrace
        with TemporaryDirectory() as tmp:
            root=Path(tmp);large=codec(np.zeros((10000,3)));wave,monitor=fixture(root,{str(i):large for i in range(20)})
            native_assets={}
            with patch('policies.ours.tool_pool.record_content.encoded',wraps=encoded) as encoder:
                body=externalize(public_trace(monitor,{},'sha'),native_assets,root/'library/objects','public_assets')
            self.assertEqual(sum(call.args[0] is large for call in encoder.call_args_list),1)
            public=root/'native/public_trace.json';public.write_bytes(encode(body))
            trace=root/'native/trace.json';sealed=read_json(trace)
            sealed['public_trace_ref']=str(public);sealed['files'][str(public)]=hashlib.sha256(public.read_bytes()).hexdigest()
            for name,source in native_assets.items():
                path=root/'native'/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(source.read_bytes())
                sealed['files'][str(path)]=hashlib.sha256(path.read_bytes()).hexdigest()
            trace.write_bytes(encode(sealed));sha=hashlib.sha256(trace.read_bytes()).hexdigest()
            wave['rows'][0]['trace_checksum']=sha;wave['rows'][0]['execution_record']['trace_checksum']=sha
            calls={};original=TrustedTrace.read
            def read(source,path):
                calls[str(path)]=calls.get(str(path),0)+1;return original(source,path)
            with patch.object(TrustedTrace,'read',read),patch('policies.ours.tool_pool.monitor.load_monitor',side_effect=AssertionError('global must use public content')):
                manifest,_,files=get_packet(root/'package',root/'library',[wave],None,0,'task')
            self.assertEqual(body['schema_version'],SCHEMA)
            self.assertEqual(len(native_assets),1);self.assertEqual(len(manifest['assets']),1)
            for name in native_assets:self.assertEqual(calls[str(root/'native'/name)],1)
            self.assertNotIn(str(root/'native/monitor.json'),calls)
            record=read_json(files['traces/T01.json'])
            refs=record['fragments'][0]['calls'][0]['output']
            self.assertEqual(len({entry['asset_id'] for entry in refs.values()}),1)
            asset=next(iter(manifest['assets'].values()))
            self.assertEqual(asset['sources'][0]['invocation_id'],'tool1')

    def test_binary_asset_is_a_file_and_root_projection_is_lossless(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);wave,_=fixture(root,dict(binary=codec(b'pixels'),empty=None))
            reader,manifest,_,_=mount(root,wave)
            asset_id=next(iter(manifest['assets']))
            self.assertEqual(reader.read_record_assets([asset_id],True)[asset_id]['delivery'],'file')
            projected=reader.query(dict(records=['global:T01:F01'],record_fields=['']))
            self.assertTrue(projected['complete'])
            body=reader.read_records(['global:T01','global:T01:F01'],[''])
            self.assertIn('selection_ref',body['global:T01:F01']['value']['fields'][0]['value']['fragment'])
            for condition in manifest['conditions'].values():self.assertEqual(condition,['global:T01:F01'])
