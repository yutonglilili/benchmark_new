from test_tool_pool import tool_contract, critic_contract
"""Domain regression tests using CPU fixtures; no model or GPU execution."""

from pathlib import Path
from policies.ours.tool_pool.agent import Stages
from policies.ours.tool_pool.context_index import merge_contexts, write_contexts
from policies.ours.tool_pool.execution import verify_trace
from policies.ours.tool_pool.native import NativeTrials,sha_file
from policies.ours.tool_pool.pool import Pool
from policies.ours.tool_pool.preparation import prepare
from policies.ours.tool_pool.records import history, rng_for
from policies.ours.tool_pool.services import TaskServices
from policies.ours.tool_pool.storage import publish, read_json
from policies.ours.tool_pool.storage import publish,read_json,identity,encode
from policies.ours.tool_pool.views import link_object
from scripts.ours.benchmark_r2_cpu import make_fixture
from test_a12_demand_protocol import setup_stage
from test_tool_pool import work, trace_row, PYTHON
from test_tool_pool import work,PYTHON,sealed_bundle
from unittest.mock import patch
import hashlib
import json
import unittest


class PacketAttachments(unittest.TestCase):
    def fixture(self):
        root=work();service=TaskServices.__new__(TaskServices)
        service.root=root/'task';service.shared=root/'library';service.pool=Pool(service.shared,[])
        service.formal=service.pool.load(service.pool.initial);service.prior_waves=[]
        service.task=dict(task_id='task');service.seed=0;service.outer=1
        service.manifest=dict(task_instruction='fixture',public_api=[])
        bundle=sealed_bundle(service.root);evidence=root/'capture/agent_evidence';evidence.mkdir(parents=True)
        files={};calls=[];contexts=[];index=[]
        for i,operation in enumerate(('get_object_pose','get_robot_state'),1):
            binary=evidence/f'rgb{i}.bin';binary.write_bytes(f'original-{i}'.encode())
            manifest=evidence/f'obs{i}.json';publish(manifest,dict(public_value=i,full_prompt=['private recipe'],
                image=dict(path=binary.name,sha256=sha_file(binary))))
            files.update({str(binary):sha_file(binary),str(manifest):sha_file(manifest)})
            calls.append(dict(invocation_id=f'invoke{i}',version=f'read{i}',call_site=operation,call_no=i,status='returned',
                consumers=[],capture_id=f'capture{i}',context=dict(capture_id=f'capture{i}')))
            contexts.append(dict(capture_id=f'capture{i}',operation=operation,observation={}))
            index.append(dict(tool_id=f'read{i}',manifest=manifest.name))
        index_file=evidence/'evidence-index.jsonl';index_file.write_bytes(b''.join(encode(r)+b'\n' for r in index))
        files[str(index_file)]=sha_file(index_file)
        monitor=root/'monitor.json';publish(monitor,dict(calls=calls,contexts=contexts));files[str(monitor)]=sha_file(monitor)
        trace=root/'trace.json';publish(trace,dict(complete=True,files=files,monitor_ref=str(monitor),tool_call_index=[]))
        row=dict(execution_id='execution',task_id='task',seed=1,seed_id=1,program_id=bundle['program_id'],task_outcome='failure',progress=0,
            trace_ref=str(trace),trace_checksum=sha_file(trace),tool_call_index=[],calls=calls,
            effects=[dict(effect_id='fixture-effect',goal_kind='output_quality',reason_code='criterion_observed',checkpoint_ref='invoke1',Q='perception',subjects=['invoke1'],status='fail',goal_id='goal',checker_id='goal',epoch_id='epoch',contract_hash='contract',reason='fixture',measurements={})])
        row.update(trace_row(trace,monitor,execution='execution',seed=1,program=bundle['program_id'],task_id='task'))
        return service,[dict(wave_id='fixture-wave',interpretation_revision='fixture',rows=[row],fresh=[row])],evidence

    def test_actual_a12_a4_a5_packets_reject_changed_index_json_and_binary(self):
        for role,q in (('A12','perception'),('A4',None),('A5',None)):
            for name in ('evidence-index.jsonl','obs1.json','rgb1.bin'):
                with self.subTest(role=role,attachment=name):
                    service,waves,evidence=self.fixture();file=evidence/name
                    file.unlink();file.write_bytes(b'changed')
                    with self.assertRaisesRegex(RuntimeError,'changed'):service.packet(waves,q,role,None)

    def test_verified_bytes_publish_after_original_paths_change_without_widening_direction(self):
        for role,q in (('A12','perception'),('A4',None),('A5',None)):
            service,waves,evidence=self.fixture();packet,materials=service.packet(waves,q,role,None)
            prefix='rebuffer/directions/perception/' if q else 'rebuffer/global/'
            manifest=read_json(materials[prefix+'manifest.json'])
            entries={e['original_file']:e for e in manifest['assets'].values() if 'original_file' in e}
            if q:
                self.assertEqual(set(entries),{'rgb1.bin','obs1.json'})
                projected=json.loads(materials[prefix+entries['obs1.json']['file']].read_bytes())
                self.assertNotIn('full_prompt',projected);self.assertEqual(projected['public_value'],1)
            else:self.assertEqual(len(entries),4)
            original=(evidence/'rgb1.bin').read_bytes();(evidence/'rgb1.bin').unlink();(evidence/'rgb1.bin').write_bytes(b'replaced after verification')
            dst=service.root/'publication/inputs/rgb.bin'
            link_object(service.shared/'objects',dst,materials[prefix+entries['rgb1.bin']['file']])
            self.assertEqual(dst.read_bytes(),original)


class PackagePreparationIO(unittest.TestCase):
    def source(self, indexed=False):
        root=work();monitor=root/'monitor.json';trace=root/'trace.json'
        contexts=[dict(capture_id='c',operation='observe',args=[],kwargs={},observation={'value':1})]
        publish(monitor,dict(contexts=contexts))
        unused=root/'unused.bin';unused.write_bytes(b'original attachment')
        files={str(unused):hashlib.sha256(unused.read_bytes()).hexdigest()}
        if indexed:
            write_contexts(root/'context-index',contexts)
            for p in (root/'context-index').iterdir():files[str(p)]=hashlib.sha256(p.read_bytes()).hexdigest()
        publish(trace,dict(monitor_ref=str(monitor),files=files))
        return root,trace_row(trace,monitor),monitor,unused

    def test_unused_attachment_is_not_read_but_formal_validation_stays_strict(self):
        root,row,monitor,unused=self.source()
        unused.write_bytes(b'changed unused attachment')
        original=Path.read_bytes;opened=[]
        def read(p):opened.append(str(p));return original(p)
        with patch.object(Path,'read_bytes',new=read):
            index=merge_contexts([dict(rows=[row],fresh=[])],root/'merged')
        self.assertEqual(len(index),1)
        self.assertNotIn(str(unused),opened)
        self.assertIn(str(monitor),opened)
        self.assertFalse(verify_trace(row))
        self.assertEqual(index.load(index[0])['context']['observation'],{'value':1})

    def test_consumed_monitor_index_context_and_original_manifest_reject_tampering(self):
        for damage in ('monitor','index','context','manifest','trace'):
            with self.subTest(damage=damage):
                root,row,monitor,_=self.source(indexed=damage in ('index','context'))
                if damage=='context':
                    index=merge_contexts([dict(rows=[row])],root/'merged')
                    (root/'context-index/contexts.jsonl').chmod(0o644)
                    (root/'context-index/contexts.jsonl').write_bytes(b'tampered')
                    with self.assertRaisesRegex(RuntimeError,'checksum'):index.load(index[0])
                    continue
                if damage=='monitor':
                    monitor.chmod(0o644);monitor.write_bytes(b'tampered')
                elif damage=='index':
                    file=root/'context-index/index.json';file.chmod(0o644);file.write_bytes(b'{}')
                elif damage=='trace':
                    file=root/'trace.json';file.chmod(0o644);file.write_bytes(b'{}')
                else:
                    row['execution_record']=dict(row['execution_record'],execution_key='wrong')
                with self.assertRaises(RuntimeError):merge_contexts([dict(rows=[row])],root/'merged')

    def test_unknown_operations_rejected_before_any_isolated_execution(self):
        root,cfg,workspace,index=setup_stage(count=1)
        target=workspace/'outputs/submission/target.json'
        for operations in (None,[],[''],['unknown']):
            target.write_text(json.dumps(tool_contract(dict(objective='value',context_operations=operations,output_schema={'normal':{},'rejection':None}))))
            with patch('policies.ours.tool_pool.sandbox.IsolatedCalls.execute',side_effect=AssertionError('must not execute')):
                with self.assertRaisesRegex(ValueError,'context_operations'):prepare(cfg,workspace,None)

    def test_six_history_sets_shared_catalog_single_reads_and_stage_references(self):
        root=work()/'fixture';make_fixture(root,attachment_bytes=64)
        data=read_json(root/'fixture.json');waves=data['waves']
        svc=TaskServices.__new__(TaskServices)
        svc.root,svc.shared,svc.pool=root,root/'library',Pool(root/'library',[])
        svc.seed,svc.outer,svc.task,svc.manifest=0,1,dict(task_id='fixture-task'),dict(public_api=[],task_instruction='task')
        svc.formal=dict(tools=data['offered']);svc.prior_waves=[]
        svc.offered_tools=lambda:data['offered']
        with patch.object(svc,'offered_tools',wraps=svc.offered_tools) as offered, \
             patch.object(svc,'describe',wraps=svc.describe) as describe, \
             patch.object(svc,'stats',wraps=svc.stats) as stats:
            packet,material=svc.analysis_packet(waves,data['bundle'])
        self.assertEqual((offered.call_count,describe.call_count,stats.call_count),(1,1,1))
        self.assertTrue(any("rebuffer/global/traces/" in n for n in material))
        self.assertEqual(packet["record_summary"]["history_records"]["denominator"],4)
        from policies.ours.tool_pool.rebuffer import select
        _,rng=select(waves,None,0,'fixture-task')
        self.assertEqual(packet['record_summary']['sampled_records']['executions'],len(history(waves,None,rng,evaluations=svc.shared/'evaluations')['traces']))
        for q in packet['direction_overview']:
            qp,qm=svc.packet(waves,q,'A3',data['bundle'])
            _,rng=select(waves,q,0,'fixture-task')
            self.assertEqual(qp['record_summary']['sampled_records']['executions'],len(history(waves,q,rng,evaluations=svc.shared/'evaluations')['traces']))
            self.assertEqual(set(qp['formal_tools']),set(data['offered']))
            self.assertFalse(any(name.startswith(f'rebuffer/directions/{q}/results') for name in qm))
        stages=Stages(root/'ours/tasks/task',{},30,None)
        def backend(job,*,workspace,**kwargs):
            context=read_json(workspace/'inputs/stage_context.json')
            self.assertEqual(len(context['direction_overview']),5)
            self.assertFalse(any((workspace/'inputs/history/directions').glob('*')))
            catalog=read_json(workspace/'inputs'/context['formal_tools_file'])
            self.assertEqual(set(catalog),set(data['offered']))
            return dict(process_stop_cause='returned',process_tree_stopped=True)
        with patch.object(stages.backend,'run',side_effect=backend):stages.run('outer_01/analysis','A12',packet,material)

    def test_removed_roles_rejected_without_model_or_partial_stage(self):
        stages=Stages(work()/'ours/tasks/task',{},30,None)
        for role in ('A1','A2'):
            with patch.object(stages.backend,'run') as model:
                with self.assertRaisesRegex(ValueError,'unknown Ours role'):stages.run('outer_01/analysis',role,{})
                model.assert_not_called()
        self.assertFalse((stages.root/'stages').exists())


class LightweightPublicFacts(unittest.TestCase):
    def test_t02_w0_zero_effects_preserves_public_failures_without_decoding_contexts(self):
        from policies.ours.tool_pool.summaries import execution_facts
        root=work()/'fixture';make_fixture(root,attachment_bytes=1024)
        data=read_json(root/'fixture.json');waves=data['w0_waves'];index=merge_contexts(waves,root/'merged')
        with patch.object(index,'load',side_effect=AssertionError('no default raw context read')):
            summary,details=execution_facts(waves,index)
        self.assertEqual(summary['current_wave']['outcomes'],{'failure':4})
        self.assertEqual(summary['allowed_history']['public_calls'],12)
        calls=details['public_calls'];self.assertEqual(sum(c['status']=='raised' for c in calls),4)
        self.assertEqual(sum(c['output_value'] is False for c in calls),4)
        self.assertEqual(sum(c['context_binding']=='verified' for c in calls),4)
        self.assertEqual(sum(c['context_binding']=='not_recorded' for c in calls),8)
        self.assertTrue(all(c['checkpoints']=='not_recorded' for c in calls))
        self.assertFalse(any(r['effects'] for r in waves[0]['rows']))

    def test_display_shares_identical_scopes_but_native_sections_keep_full_facts(self):
        from policies.ours.tool_pool.summaries import execution_facts
        from policies.ours.tool_pool.views import task_packet,render_brief
        from policies.ours.tool_pool.packet_reader import Reader
        root=work()/'fixture';make_fixture(root,attachment_bytes=32)
        data=read_json(root/'fixture.json');index=merge_contexts(data['w0_waves'],root/'merged')
        summary,details=execution_facts(data['w0_waves'],index)
        from test_tool_pool import packet_material
        material=packet_material('A12',{'details/public_execution_facts.json':encode(details)})
        packet=task_packet('outer_01/analysis','A12',dict(execution_summary=summary,
            scene_entity_binding='verified-scene-v1',scene_entity_names={'cup':'registered_cup'},scene_entity_validation={'cup':['registered_cup','cup_prim']}),{},material)
        self.assertNotIn('public_calls',packet['facts']['execution_details']['value'])
        before=json.loads(json.dumps(packet));brief=render_brief(packet)
        displayed=json.loads(brief.split('## execution_summary\n\n',1)[1].split('\n\n##',1)[0])
        self.assertEqual(displayed['allowed_history']['operations'],{'same_as':'current_wave.operations'})
        self.assertEqual(packet,before)
        workspace=work();(workspace/'inputs/details').mkdir(parents=True)
        publish(workspace/'inputs/task_packet.json',packet)
        publish(workspace/'inputs/details/public_execution_facts.json',details)
        reader=Reader(workspace/'inputs',capability={'role':'A12'})
        self.assertEqual(reader.read_sections(['execution_summary'])['execution_summary']['value'],summary)
        self.assertEqual(reader.read_sections(['execution_details'])['execution_details']['value'],details)
        scene=reader.read_sections(['scene'])['scene']['value']
        self.assertEqual(scene['scene_entity_binding'],'verified-scene-v1')
        self.assertEqual(scene['scene_entity_names'],{'cup':'registered_cup'})
        target=workspace/'inputs/details/public_execution_facts.json';target.unlink();target.write_text('{"forged":true}')
        with self.assertRaisesRegex(ValueError,'section changed'):reader.read_sections(['execution_details'])
