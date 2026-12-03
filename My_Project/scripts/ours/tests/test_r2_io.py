"""R2 regression coverage for accessed-evidence checks and shared assembly."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_tool_pool import work, trace_row, PYTHON
from test_a12_demand_protocol import setup_stage
from policies.ours.tool_pool.agent import Stages
from policies.ours.tool_pool.context_index import merge_contexts, write_contexts
from policies.ours.tool_pool.execution import verify_trace
from policies.ours.tool_pool.preparation import prepare
from policies.ours.tool_pool.records import history, rng_for
from policies.ours.tool_pool.services import TaskServices
from policies.ours.tool_pool.pool import Pool
from policies.ours.tool_pool.storage import publish, read_json
from scripts.ours.benchmark_r2_cpu import make_fixture


class R2IO(unittest.TestCase):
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
            target.write_text(json.dumps(dict(objective='value',context_operations=operations)))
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
        import policies.ours.tool_pool.services as services
        with patch.object(svc,'offered_tools',wraps=svc.offered_tools) as offered, \
             patch.object(svc,'describe',wraps=svc.describe) as describe, \
             patch.object(svc,'stats',wraps=svc.stats) as stats, \
             patch.object(services,'load_trace',wraps=services.load_trace) as load:
            packet,material=svc.analysis_packet(waves,data['bundle'])
        self.assertEqual((offered.call_count,describe.call_count,stats.call_count),(1,1,1))
        self.assertEqual(load.call_count,4)
        self.assertEqual(packet['history'],history(waves,None,rng_for(0,'fixture-task',1,None,'A12'),evaluations=svc.shared/'evaluations'))
        for q,entry in packet['direction_packages'].items():
            qp=json.loads(material[entry['file']])
            self.assertEqual(qp['history'],history(waves,q,rng_for(0,'fixture-task',1,q,'A12'),evaluations=svc.shared/'evaluations'))
            self.assertNotIn('formal_tools',qp);self.assertNotIn('execution_stats',qp)
            for eid in qp['history']['traces']:
                row=json.loads(material[f'history/directions/{q}/traces/{eid}.json'])
                self.assertIn(row['program_file'],material)
        stages=Stages(root/'ours/tasks/task',{},30,None)
        def backend(job,*,workspace,**kwargs):
            context=read_json(workspace/'inputs/stage_context.json')
            for e in context['direction_packages'].values():
                qp=read_json(workspace/'inputs'/e['file'])
                catalog=read_json(workspace/'inputs'/qp['formal_tools_file'])
                self.assertEqual(set(catalog),set(data['offered']))
                self.assertTrue((workspace/'inputs'/qp['execution_stats_file']).is_file())
            return dict(process_stop_cause='returned',process_tree_stopped=True)
        with patch.object(stages.backend,'run',side_effect=backend):stages.run('outer_01/analysis','A12',packet,material)

    def test_removed_roles_rejected_without_model_or_partial_stage(self):
        stages=Stages(work()/'ours/tasks/task',{},30,None)
        for role in ('A1','A2'):
            with patch.object(stages.backend,'run') as model:
                with self.assertRaisesRegex(ValueError,'unknown Ours role'):stages.run('outer_01/analysis',role,{})
                model.assert_not_called()
        self.assertFalse((stages.root/'stages').exists())
