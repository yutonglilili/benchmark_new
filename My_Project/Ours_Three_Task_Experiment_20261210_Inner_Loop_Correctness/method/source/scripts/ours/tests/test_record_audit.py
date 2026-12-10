"""Regressions for audit 5886e76e. Real publication/Reader paths, synthetic CPU data."""
from copy import deepcopy
import hashlib
import itertools
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from policies.ours.runtime import encode as codec, restore_public
from policies.ours.tool_pool.monitor import call_index
from policies.ours.tool_pool.record_content import Projector, array_layout, encoded
from policies.ours.tool_pool.rebuffer import bind_assets, externalize, get_packet, public_trace, trace_body
from policies.ours.tool_pool.execution import load_trace
from policies.ours.tool_pool.packet_reader import Reader, ProjectionError
from policies.ours.tool_pool.storage import encode, read_json
from test_three_level_records import fixture, mount


def write(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():path.chmod(0o644)
    path.write_bytes(data)


def seal(root,wave,monitor,extra=None):
    path=root/'native/monitor.json';write(path,encode(monitor))
    trace=root/'native/trace.json';record=read_json(trace)
    record['files'][str(path)]=hashlib.sha256(path.read_bytes()).hexdigest()
    record['files'].update(extra or {})
    index=call_index(monitor['calls']);record['tool_call_index']=index
    write(trace,encode(record));row=wave['rows'][0]
    row['calls']=index;row['trace_checksum']=hashlib.sha256(trace.read_bytes()).hexdigest()
    row['execution_record'].update(trace_checksum=row['trace_checksum'],tool_call_index=index)


def evidence_fixture(root):
    wave,monitor=fixture(root)
    monitor['calls'].append(dict(invocation_id='public2',call_no=4,tool_call_no=1,version='observe-v2',
        call_site='observe',status='returned',capture_id='capture_3',parent_invocation=None,consumers=[],inputs={},output={}))
    monitor['contexts'].append(dict(capture_id='capture_3',operation='observe',observation={}))
    evidence=root/'native/agent_evidence';files={}
    for name,data in [('observations/o1/rgb.png',b'image-one'),('observations/o2/rgb.png',b'image-two'),('observations/shared.png',b'shared-image')]:
        path=evidence/name;write(path,data);files[str(path)]=hashlib.sha256(data).hexdigest()
    records=[]
    for n,version in ((1,'move-v1'),(2,'observe-v2')):
        manifest=f'operations/o{n}/manifest.json'
        image=f'observations/o{n}/rgb.png';shared='observations/shared.png'
        raw=json.dumps(dict(image=dict(path=image,sha256=files[str(evidence/image)]),
            shared=dict(path=shared,sha256=files[str(evidence/shared)])),indent=4).encode()+b'\n'
        path=evidence/manifest;write(path,raw);files[str(path)]=hashlib.sha256(raw).hexdigest()
        records.append(dict(tool_id=version,manifest=manifest))
    index=evidence/'evidence-index.jsonl';raw=b''.join(encode(r)+b'\n' for r in records);write(index,raw);files[str(index)]=hashlib.sha256(raw).hexdigest()
    wave['rows'][0]['effects'][0]['measurements']['cloud']=codec(np.zeros(1000))
    seal(root,wave,monitor,files)
    return wave,monitor,evidence


def walk(value):
    if isinstance(value,dict):
        yield value
        for child in value.values():yield from walk(child)
    elif isinstance(value,list):
        for child in value:yield from walk(child)


def resolve(value,pointer):
    for part in pointer[1:].split('/') if pointer else []:
        part=part.replace('~1','/').replace('~0','~')
        value=value[int(part)] if isinstance(value,list) else value[part]
    return value


def producer(root,wave,monitor):
    assets={};content=externalize(public_trace(monitor,{},'producer-monitor'),assets,root/'library/objects','public_assets')
    path=root/'native/public_trace.json';write(path,encode(content))
    trace=root/'native/trace.json';record=read_json(trace);record['public_trace_ref']=str(path)
    record['files'][str(path)]=hashlib.sha256(path.read_bytes()).hexdigest()
    for name,source in assets.items():
        target=root/'native'/name;write(target,source.read_bytes());record['files'][str(target)]=hashlib.sha256(target.read_bytes()).hexdigest()
    write(trace,encode(record));sha=hashlib.sha256(trace.read_bytes()).hexdigest()
    wave['rows'][0]['trace_checksum']=sha;wave['rows'][0]['execution_record']['trace_checksum']=sha


class AttachmentOwnership(unittest.TestCase):
    def test_fresh_reused_older_sample_and_empty_scopes_are_distinct(self):
        from policies.ours.tool_pool.rebuffer import record_statistics
        from policies.ours.tool_pool.storage import identity
        self.assertEqual(record_statistics({},[],[])['sampled_program_statistics'],[])
        with TemporaryDirectory() as tmp:
            root=Path(tmp);old,_=fixture(root/'old');new,_=fixture(root/'new')
            newrow=new['rows'][0];newrow['execution_id']='new-execution'
            newrow['execution_record']['execution_id']='new-execution'
            newrow['program_id']='new-view'
            latest=dict(new,wave_id='cache-wave',fresh=[])
            manifest,summary,_=get_packet(root/'packets',root/'library',[old,new,latest],None,0,'task')
            by_execution={r['execution_id']:r for r in summary['traces']}
            self.assertEqual(by_execution['exec1']['latest_cohort_membership'],'not_in_latest_cohort')
            self.assertEqual(by_execution['new-execution']['latest_cohort_membership'],'reused')
            self.assertEqual(summary['history_records']['executions'],2)
            self.assertEqual(summary['selected_execution_set_id'],identity(['exec1','new-execution']))
            program=summary['official_cohorts'][-1]['programs'][0]
            self.assertEqual((program['fresh_execution_n'],program['reused_execution_n'],program['denominator']),(0,1,1))
            newsummary=get_packet(root/'packets',root/'library',[old,new],None,0,'task')[1]
            self.assertEqual(next(t for t in newsummary['traces'] if t['execution_id']=='new-execution')['latest_cohort_membership'],'fresh')
    def test_binding_never_changes_shared_or_equal_input_descriptors(self):
        for shared in (True,False):
            with self.subTest(shared=shared):
                descriptor=dict(__ours_record_asset__=True,sha256='sha',encoding='json',file='assets/sha.json')
                second=descriptor if shared else deepcopy(descriptor)
                bodies={'T01':dict(execution=dict(execution_id='e'),effects=[dict(measurements=descriptor)],
                    fragments=[dict(fragment_id='F01',attachments=[descriptor]),dict(fragment_id='F02',attachments=[second])])}
                original=deepcopy(bodies)
                bound,_,assets=bind_assets(bodies,{}, {'assets/sha.json':b'{}'},'global:')
                self.assertEqual(bodies,original);self.assertEqual(descriptor['file'],'assets/sha.json')
                first=bound['T01']['fragments'][0]['attachments'][0];last=bound['T01']['fragments'][1]['attachments'][0]
                self.assertIsNot(first,last);self.assertEqual(first['file'],last['file'])
                self.assertEqual(first['source']['record'],'global:T01:F01');self.assertEqual(last['source']['record'],'global:T01:F02')
                self.assertEqual(len(next(iter(assets.values()))['sources']),3)

    def test_each_fragment_has_only_its_operation_closure_and_all_direct_paths_work(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);wave,_,evidence=evidence_fixture(root)
            reader,manifest,_,_=mount(root,wave)
            body=reader.read_records(['global:T01'])['global:T01']['value']
            fragments={f['fragment_id']:f for f in body['fragments']}
            for fid,number in [('F01',1),('F02',1),('F03',2)]:
                fragment=fragments[fid]
                names={d['original_file'] for d in fragment['attachments']}
                self.assertEqual(names,{f'operations/o{number}/manifest.json',f'observations/o{number}/rgb.png','observations/shared.png'})
                for descriptor in fragment['attachments']:
                    self.assertEqual(descriptor['source']['record'],'global:T01:'+fid)
                operation=fragment['attachment_operations'][0]
                self.assertEqual(operation['original_manifest'],f'operations/o{number}/manifest.json')
                self.assertEqual({r['original_reference'] for r in operation['references']},
                    {f'observations/o{number}/rgb.png','observations/shared.png'})
                for ref in operation['references']:
                    asset=ref['asset'];self.assertEqual((reader.inputs_root.parent/asset['file']).read_bytes(),(evidence/ref['original_reference']).read_bytes())
                self.assertEqual((reader.inputs_root.parent/operation['manifest']['file']).read_bytes(),(evidence/operation['original_manifest']).read_bytes())
            for descriptor in walk(body):
                if descriptor.get('__ours_record_asset__') is True:
                    raw=(reader.inputs_root.parent/descriptor['file']).read_bytes()
                    self.assertEqual(hashlib.sha256(raw).hexdigest(),descriptor['sha256'])
                    fetched=reader.read_record_assets([descriptor['asset_id']],True)[descriptor['asset_id']]
                    self.assertEqual(raw,(reader.inputs_root.parent/fetched['file']).read_bytes())
            top=body['effects'][0]['measurements']['cloud'];local=fragments['F01']['effects'][0]['measurements']['cloud']
            self.assertEqual(top['asset_id'],local['asset_id']);self.assertEqual(top['source']['record'],'global:T01')
            self.assertEqual(local['source']['record'],'global:T01:F01')
            self.assertTrue(all(not d['public_projection'] for d in fragments['F03']['attachments']))

    def test_direction_preserves_exact_closure_and_shared_image(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);wave,_,_=evidence_fixture(root)
            reader,_,_,_=mount(root,wave,'manipulation')
            body=reader.read_records(['direction:manipulation:T01'])['direction:manipulation:T01']['value']
            names={d['original_file'] for f in body['fragments'] for d in f['attachments']}
            self.assertEqual(names,{'operations/o1/manifest.json','observations/o1/rgb.png','observations/shared.png'})


class ProjectedReader(unittest.TestCase):
    def test_tool_trace_fragment_and_partial_projections_have_resolvable_unique_bodies(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);wave,_=fixture(root,dict(text='x'*3000));reader,_,_,_=mount(root,wave)
            for names in itertools.permutations(['global:tool:v1','global:tool:v2']):
                plain=reader.read_records(names)
                fields=reader.read_records(names,['/fragments'])
                for result in (plain,fields):
                    self.assertEqual(sum(d.get('fragment_id')=='F01' for d in walk(result)),1)
                    for d in walk(result):
                        if 'selection_ref' in d:self.assertTrue(resolve(dict(execution_records=result),d['selection_ref']))
                self.assertLess(len(encode(fields)),len(encode(plain)))
            for names in itertools.permutations(['global:T01','global:tool:v1','global:tool:v2']):
                result=reader.read_records(names,['/fragments'])
                self.assertEqual(sum(d.get('fragment_id')=='F01' for d in walk(result)),1)
            for names in itertools.permutations(['global:T01','global:T01:F01','global:tool:v1']):
                result=reader.read_records(names,[''])
                self.assertEqual(sum(d.get('fragment_id')=='F01' for d in walk(result)),1)
                for d in walk(result):
                    if 'selection_ref' in d:self.assertTrue(resolve(dict(execution_records=result),d['selection_ref']))
            result=reader.read_records(['global:T01:F01'],['/fragment/calls/0','/fragment/calls/0/output'])
            self.assertIn('selection_ref',result['global:T01:F01']['value']['fields'][1]['value'])
            for names in itertools.permutations(['global:tool:v1','global:tool:v2']):
                result=reader.read_records(names,['/fragments/0/fragment/calls/0/inputs','/fragments/0/fragment/calls/0/output'])
                self.assertEqual(sum('selection_ref' in d for d in walk(result)),2)
                for d in walk(result):
                    if 'selection_ref' in d:self.assertTrue(resolve(dict(execution_records=result),d['selection_ref']))

    def test_projected_pagination_refs_stay_in_one_export(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);wave,monitor=fixture(root,dict(text='x'*3000))
            for i in range(5):
                call=deepcopy(monitor['calls'][0]);call.update(invocation_id=f'extra{i}',scope=str(i+2),parent_invocation=None,call_no=4+i)
                call['consumers']=[];monitor['calls'].append(call)
            seal(root,wave,monitor);reader,_,_,_=mount(root,wave,cache={})
            query=dict(records=['global:T01','global:tool:v1'],record_fields=['/fragments'])
            first=reader.query(query);self.assertFalse(first['complete'])
            page=first
            while not page['complete']:
                page=reader.query(page['next_query']);self.assertEqual(page['export_version'],first['export_version'])
            export=read_json(reader.inputs_root.parent/first['export_file'])
            for d in walk(export):
                if 'selection_ref' in d:self.assertTrue(resolve(export,d['selection_ref']))

    def test_projection_error_identifies_parent_and_its_complete_read(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);wave,_=fixture(root,{str(i):i for i in range(25)});reader,_,_,_=mount(root,wave)
            with self.assertRaises(ProjectionError) as caught:
                reader.read_records(['global:T01:F01'],['/fragment/calls/0/output/missing'])
            error=caught.exception.details
            self.assertFalse(error['available_complete']);self.assertEqual(error['available_count'],25)
            self.assertEqual(error['parent_pointer'],'/fragment/calls/0/output')
            result=reader.query(error['parent_query']);self.assertTrue(result['complete'])
            with self.assertRaises(ProjectionError) as small:
                reader.read_records(['global:T01:F01'],['/execution/missing'])
            self.assertTrue(small.exception.details['available_complete'])


class TypesAndFeedback(unittest.TestCase):
    def test_extended_and_structured_types_are_lossless_original_file_assets(self):
        arrays=[np.array([0,1,np.nan,np.inf],dtype='float32'),np.eye(4),np.empty((0,3)),
                np.array(['2026-12-07','NaT'],dtype='datetime64[ns]'),
                np.zeros(2,dtype=[('count','i4'),('value','f8')]),
                np.zeros(2,dtype=[(('display count','count'),'i4'),('value','f8')])]
        if np.finfo(np.longdouble).nmant>np.finfo(np.float64).nmant:
            arrays.extend([np.array([np.longdouble('1.0000000000000000001')]),np.array([np.clongdouble(1)+np.clongdouble('0.0000000000000000001j')])])
        for n,array in enumerate(arrays):
            with self.subTest(dtype=str(array.dtype)),TemporaryDirectory() as tmp:
                root=Path(tmp);original=codec(array);p=Projector();shown=p.finish(p.payload(original))
                if array.dtype.kind in 'fc' and array.dtype.itemsize <= (16 if array.dtype.kind=='c' else 8):
                    self.assertIn('__ours_array__',shown);continue
                self.assertTrue(shown['__ours_record_asset__'])
                restored=restore_public(json.loads(p.assets[shown['sha256']]))
                np.testing.assert_array_equal(restored,array)
                wave,_=fixture(root,original);reader,manifest,_,_=mount(root,wave)
                asset_id=next(iter(manifest['assets']));fetched=reader.read_record_assets([asset_id],True)[asset_id]
                self.assertEqual(fetched['delivery'],'file')
                raw=read_json(reader.inputs_root.parent/fetched['file']);np.testing.assert_array_equal(restore_public(raw),array)

    def test_structured_metadata_is_short_and_exact(self):
        names=['field_'+str(i)+'_'*30 for i in range(200)]
        for titles in (False,True):
            with self.subTest(titles=titles):
                value=codec(np.zeros(1,dtype=[((('display '+name,name) if titles else name),'f8') for name in names]))
                layout=array_layout(value)
                self.assertFalse(layout['dtype_complete']);self.assertEqual(layout['field_count'],200)
                self.assertLess(len(encoded(layout)),1000)
                p=Projector();shown=p.finish(p.payload(value));self.assertLess(len(encoded(shown)),1500)

    def test_reference_is_explicit_without_reintroducing_history(self):
        from policies.ours.tool_pool.views import feedback_brief
        candidates=[dict(version='v1',inner=1,champion=False),dict(version='v4',inner=2,champion=True),dict(version='v7',inner=3,champion=False)]
        for ref in ('v1','v4',None):
            brief=feedback_brief(dict(candidate_summaries=candidates,delivery_attempts=[],U_ref=ref,diagnostics=[dict(version='v7',label='improve')]))
            self.assertEqual(brief['U_ref'],ref)
            self.assertEqual([r['version'] for r in brief['candidate_summaries']],['v4','v7'])
            self.assertIn('U_ref',brief['diagnostic_reference'])
            self.assertEqual(brief['reference_status'],'absent' if ref is None else 'recorded')
        self.assertIsNone(feedback_brief(None)['U_ref'])

    def test_metric_mean_does_not_overflow_finite_values(self):
        from policies.ours.tool_pool.validation import metric_statistics
        for values,expected in [([1e308,1e308],1e308),([-1e308,-1e308],-1e308),([1e308,-1e308],0),([0,1],.5),([],None)]:
            plan=[dict(case_id=str(n),evaluation_status='quality') for n in range(len(values))]
            rows=[dict(case_id=str(n),evaluation_status='scored',measurements=dict(metric=v)) for n,v in enumerate(values)]
            result=metric_statistics(rows,plan,[dict(name='metric',scopes=['quality'])])['metric']
            self.assertEqual(result['mean'],expected);self.assertEqual(result['present_n'],len(values));encoded(result)

    def test_a4_keeps_complete_use_plan_once_and_local_references(self):
        from policies.ours.tool_pool.views import task_packet,render_brief
        plan='a deliberate integration plan '*100
        candidate=dict(selection_name='candidate',use_plan=plan,implementation=dict(contract=dict(description='purpose')))
        summary=dict(problem=dict(id='p01',use_plan=plan),use_plan=plan,handoff=[dict(version='v')])
        packet=task_packet('stage','A4',dict(candidates_file='candidates.json',problem_summaries=[summary],
            candidate_associations=[dict(version='v',use_plan=plan)]),dict(candidates={'v':candidate}),{})
        brief=render_brief(packet)
        self.assertEqual(brief.count(plan),1);self.assertIn('candidate_contracts/0/use_plan',brief)


class DirectionRelations(unittest.TestCase):
    def test_producer_and_original_closure_are_equivalent_for_every_direction(self):
        from policies.ours.tool_pool.config import DIRECTIONS
        with TemporaryDirectory() as tmp:
            root=Path(tmp);wave,monitor,_=evidence_fixture(root)
            monitor['calls'][1]['error']='failure '*2000
            child=deepcopy(monitor['calls'][0]);child.update(invocation_id='nested',parent_invocation='tool1',call_no=5,version='v3',consumers=[])
            monitor['calls'].append(child)
            effects=wave['rows'][0]['effects'];original=deepcopy(effects[0])
            for n,q in enumerate(DIRECTIONS):
                if q=='manipulation':continue
                effect=deepcopy(original);subject='nested' if n%2 else 'public2'
                effect.update(effect_id='effect-'+q,Q=q,subjects=[subject],consumer_event_ids=[],checkpoint_ref=subject)
                effects.append(effect)
            seal(root,wave,monitor)
            producer(root,wave,monitor);row=wave['rows'][0];source=load_trace(row,verify_files=False)
            legacy=type(source)({k:v for k,v in source.items() if k!='public_trace_ref'})
            for q in DIRECTIONS:
                expected_assets={};actual_assets={}
                expected,expected_facts=trace_body(row,legacy,monitor,q,expected_assets,root/'legacy-objects')
                with patch('policies.ours.tool_pool.monitor.load_monitor',side_effect=AssertionError('must reuse producer relations')):
                    actual,facts=trace_body(row,source,None,q,actual_assets,root/'producer-objects')
                self.assertEqual(actual,expected,q);self.assertEqual(facts,expected_facts,q)
                self.assertTrue(actual['fragments'],q);self.assertEqual(set(actual_assets),set(expected_assets),q)
            with patch('policies.ours.tool_pool.monitor.load_monitor',side_effect=AssertionError('no monitor rebuild')):
                _,_,files=get_packet(root/'direction',root/'library',[wave],'manipulation',0,'task')
            body=read_json(files['traces/T01.json'])
            self.assertIn('nested',{c['invocation_id'] for f in body['fragments'] for c in f['calls']})

    def test_old_public_content_uses_original_sealed_monitor(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);wave,monitor,_=evidence_fixture(root);producer(root,wave,monitor)
            path=root/'native/public_trace.json';content=read_json(path)
            content['schema_version']='ours-public-execution-v2';content.pop('context_order')
            write(path,encode(content));seal(root,wave,monitor,{str(path):hashlib.sha256(path.read_bytes()).hexdigest()})
            row=wave['rows'][0];source=load_trace(row,verify_files=False)
            legacy=type(source)({k:v for k,v in source.items() if k!='public_trace_ref'})
            expected,_=trace_body(row,legacy,monitor,'manipulation',{},root/'expected')
            actual,_=trace_body(row,source,None,'manipulation',{},root/'actual')
            self.assertEqual(actual,expected)


if __name__=='__main__':unittest.main()
