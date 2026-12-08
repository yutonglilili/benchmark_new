"""Exact reader continuations and stage-tool feedback; no model or GPU calls."""
import json
import time
import unittest
from unittest.mock import Mock, patch

import numpy as np

from test_tool_pool import work, PYTHON, packet_material
import test_public_authoring as public_authoring
from test_public_authoring import value
from test_offline_scoring import batch_workspace
from test_current_protocol import indexed
from policies.ours.runtime import encode
from policies.ours.tool_pool.packet_reader import Reader
from policies.ours.tool_pool.delivery import (
    candidate_delivery_reference, candidate_names, candidate_layout,
)
from policies.ours.tool_pool.storage import publish, read_json
from policies.ours.tool_pool.views import task_packet, render_brief
from robolab.benchmark.stage_tools import StageTools
from robolab.benchmark import codex_runtime as runtime


class ReaderContinuations(unittest.TestCase):
    def test_generated_queries_keep_selectors_projection_and_export_identity(self):
        reader, index = public_authoring.PublicReaderProjection().materials({'values':np.arange(18000, dtype=np.float64)})
        raw = __import__('pathlib').Path(index[0]['data_file']).read_bytes()
        query = dict(materials={'entry_ids':[index[0]['entry_id']]},
                     material_fields=['observation'], view='full')
        page = reader.query(query)
        self.assertNotEqual(page['source_version'], page['export_version'])
        self.assertTrue(page['exported_complete'])
        seen, count = [], 0
        while True:
            self.assertLessEqual(len(json.dumps(page, ensure_ascii=False, separators=(',', ':'))), 20000)
            seen.extend(page['records']);count += 1
            if page['complete']:
                self.assertIsNone(page['next_query']);break
            next_query = page['next_query']
            self.assertEqual(next_query, dict(query, offset=page['next_offset'], version=page['export_version']))
            page = reader.query(next_query)
        self.assertGreater(count, 1)
        self.assertEqual(len(seen), page['total_blocks'])
        self.assertTrue(page['displayed_complete'])
        self.assertEqual(__import__('pathlib').Path(index[0]['data_file']).read_bytes(), raw)

    def test_changed_projection_or_view_still_rejects_an_old_version(self):
        reader, _ = public_authoring.PublicReaderProjection().materials({'values':np.arange(6000)})
        query = dict(materials={'operations':['numeric_read']}, material_fields=['observation'], view='full')
        first = reader.query(query)
        for changed in (dict(query, view='summary'), dict(query, material_fields=['operation'])):
            with self.assertRaisesRegex(ValueError, 'different export version'):
                reader.query(dict(changed, version=first['export_version']))
        self.assertEqual(value(reader, dict(query, view='summary'))['materials']['matched_contexts'], 1)

    def test_catalog_and_summary_separate_entry_metadata_from_context_fields(self):
        reader, index = public_authoring.PublicReaderProjection().materials({'value':7})
        with patch.object(index, 'load', side_effect=AssertionError('catalog loaded evidence')):
            catalog = index.catalog(entries=True)
        self.assertEqual(catalog['material_projection']['return_value_field'], 'observation')
        self.assertIn('entry_id', catalog['entries'][0])
        result = value(reader, dict(materials={'operations':['numeric_read']}))['materials']['entries'][0]
        self.assertIn('observation', result['available_fields'])
        self.assertNotIn('entry_id', result['available_fields'])
        self.assertEqual(value(reader, result['full_query'])['materials']['entries'][0]['context']['observation'], {'value':7})

    def test_next_query_is_a_value_not_a_mutable_alias_of_caller_arguments(self):
        reader, _ = public_authoring.PublicReaderProjection().materials({'values':np.arange(18000)})
        query = dict(materials={'operations':['numeric_read']}, view='full')
        page = reader.query(query)
        page['next_query']['materials']['operations'].append('not_registered')
        self.assertEqual(query['materials']['operations'], ['numeric_read'])

    def test_large_explicit_batch_keeps_the_entire_envelope_within_transport_limit(self):
        reader, _ = public_authoring.PublicReaderProjection().materials({'value':7})
        root = work()
        contexts = [dict(context=dict(operation='numeric_read', observation=encode(np.arange(800))),
                         capture_id=str(i), execution_id='neutral_execution', seed=i+1,
                         outcome='failure', program='neutral_program', source={}) for i in range(48)]
        index = indexed(root, contexts)
        reader = Reader(reader.inputs_root, capability=dict(reader.capability,
            source_index=str(index.path), source_identity=index.digest))
        query = dict(materials={'entry_ids':[r['entry_id'] for r in index]},
                     material_fields=['observation'], view='full')
        page = reader.query(query)
        while True:
            self.assertLessEqual(len(json.dumps(page, ensure_ascii=False, separators=(',', ':'))), 20000)
            if page['complete']:
                break
            self.assertEqual(page['next_query']['materials'], query['materials'])
            page = reader.query(page['next_query'])


class StageContracts(unittest.TestCase):
    def package(self, role):
        root = work();workspace = root/'workspace';(workspace/'inputs').mkdir(parents=True)
        publish(workspace/'inputs/task_packet.json', task_packet('stage', role, {}, {}, packet_material(role)))
        return workspace, StageTools(workspace, dict(role=role, workspace=str(workspace)))

    def test_a12_guides_through_codex_and_harness_transport_assembly(self):
        from types import SimpleNamespace
        from robolab.benchmark import deepseek_harness_agent as harness
        from policies.ours.tool_pool.views import a12_guide_entry
        workspace, tools = self.package('A12')
        for name, raw in packet_material('A12').items():
            path=workspace/'inputs'/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
        query=a12_guide_entry('design')['query']
        expected=json.loads(tools.execute('packet_read',query))['records']
        cap=dict(role='A12',workspace=str(workspace))
        def codex(**kwargs):
            schema=next(t for t in kwargs['dynamic_tools'] if t['name']=='packet_read')['inputSchema']
            self.assertIn('a12_guide_design',schema['properties']['sections']['items']['enum'])
            self.assertEqual(json.loads(kwargs['tool_handler']('packet_read',query))['records'],expected)
            return 0,dict(session_id='guide-fixture',usage_unknown=False,terminal_reason='completed',is_error=False)
        with patch.object(runtime,'run_codex_cli_agent',side_effect=codex), \
             patch.object(runtime,'finish_workspace_jobs'),patch.object(runtime,'close_codex_cli_session'):
            code,payload=runtime.run_codex_task(model_config=dict(max_tokens=100,executable='unused'),
                prompt='fixture',model='fixture',reasoning_effort='low',workspace=workspace,
                role_root=workspace.parent/'codex',turn=1,session_id=None,
                response_path=workspace.parent/'codex.json',log_path=workspace.parent/'codex.log',
                environment={},host_tools=cap,request_policy=dict(time_budget=dict(stage_seconds=30),required_files=[]))
        self.assertEqual(code,0,payload)
        self.assertFalse(payload['tool_calls'][0]['is_error'])
        # Replace only the external Harness/model process; run the actual
        # adapter's schema assembly and bidirectional tool dispatch over pipes.
        binary=workspace.parent/'harness_fixture'
        binary.write_text('#!'+PYTHON+'\n'+'''import json,sys
request=json.loads(sys.stdin.readline())
schema=next(t for t in request['tools'] if t['name']=='packet_read')['parameters']
assert 'a12_guide_design' in schema['properties']['sections']['items']['enum']
print(json.dumps(dict(type='tool',id='guide',name='packet_read',arguments=dict(sections=['a12_guide_design']))),flush=True)
response=json.loads(sys.stdin.readline())
assert response['type']=='tool_result' and response['id']=='guide'
print(json.dumps(dict(type='final',payload=dict(is_error=False,terminal_reason='completed',result=json.loads(response['result'])))),flush=True)
''')
        binary.chmod(0o700)
        native=SimpleNamespace(tools=[],sections=[],cleanup_history=[],close=lambda **kw:None)
        with patch.object(harness,'runtime_paths',return_value=(binary,workspace.parent)), \
             patch.object(harness,'NativeTools',return_value=native):
            code,payload=harness.run_deepseek_harness_agent(prompt='fixture',model='fixture',reasoning_effort='low',
                workspace=workspace,role_root=workspace.parent/'harness',turn=1,session_id='guide-fixture',
                timeout_seconds=30,response_path=workspace.parent/'harness.json',log_path=workspace.parent/'harness.log',
                environment=dict(HARNESS_BASE_URL='http://unused.invalid/v1'),host_tools=cap)
        self.assertEqual(code,0,payload)
        self.assertEqual(payload['result']['records'],expected)
        self.assertEqual(len(payload['tool_calls']),1)
        self.assertFalse(payload['tool_calls'][0]['is_error'])

    def test_guide_and_large_material_continuation_keeps_both_complete(self):
        reader,_=public_authoring.PublicReaderProjection().materials({'values':np.arange(18000,dtype=np.float64)})
        for name,raw in packet_material('A12').items():
            if name.startswith('stage/a12_guides/'):
                path=reader.inputs_root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
        query=dict(sections=['a12_guide_critic'],materials=dict(operations=['numeric_read']),material_fields=['observation'],view='full')
        page=reader.query(query);pages=1;guide=[]
        while True:
            guide.extend(r['value']['a12_guide_critic']['value'] for r in page['records'] if r.get('pointer')=='/sections')
            if page['complete']:break
            page=reader.query(page['next_query']);pages+=1
        self.assertGreater(pages,1)
        self.assertTrue(page['displayed_complete'])
        exported=read_json(reader.inputs_root.parent/page['export_file'])
        self.assertEqual(exported['sections']['a12_guide_critic']['value'],
                         (reader.inputs_root/'stage/a12_guides/04_critic_verify.md').read_text())
        self.assertEqual(guide,[exported['sections']['a12_guide_critic']['value']])

    def test_native_schema_only_advertises_role_authorized_queries(self):
        for role in ('A12', 'A3', 'A4', 'A5'):
            workspace, tools = self.package(role)
            properties = next(s for s in tools.schemas if s['name']=='packet_read')['parameters']['properties']
            sections = properties['sections']['items']['enum']
            self.assertEqual('problem_id' in properties, role=='A12')
            self.assertEqual('cases' in properties, role in ('A12', 'A3'))
            self.assertEqual('material_fields' in properties, role=='A12')
            self.assertEqual('stage_status' in sections, role=='A12')
            self.assertEqual('prepared' in sections, role=='A12')
            self.assertIn('export_version', properties['version']['description'])

    def test_a3_example_is_validated_and_injected_without_an_extra_read(self):
        workspace, tools = self.package('A3')
        ref = candidate_delivery_reference()
        names = candidate_names(ref['example']['candidates'])
        source = workspace/'outputs/submission';source.mkdir(parents=True)
        publish(source/'submit.json', ref['example'])
        for name in names:
            (source/name).mkdir()
            (source/name/'tool.py').write_text('def run(inputs): return inputs\n')
            publish(source/name/'card.json', {})
        candidate_layout(source, names)
        packet = read_json(workspace/'inputs/task_packet.json')
        self.assertEqual(packet['facts']['submission_contract']['value'], ref)
        self.assertIn('submission_contract', render_brief(packet))
        self.assertIn('"candidates"', render_brief(packet))

    def test_missing_a3_manifest_is_an_explicit_failed_check_not_a_receipt(self):
        workspace = batch_workspace({})
        (workspace/'outputs/submission/submit.json').unlink()
        cap = dict(role='A3', stage='stage', workspace=str(workspace), python=PYTHON,
                   parent_budget_path=str(workspace.parent/'budget.json'))
        tools = StageTools(workspace, cap)
        with self.assertRaises(FileNotFoundError) as raised:
            tools.execute('self_test', {})
        result = json.loads(tools.error_response('self_test', raised.exception))
        self.assertFalse(result['ok']);self.assertFalse(result['passed'])
        self.assertEqual(result['state'], 'incomplete');self.assertIsNone(result['returncode'])
        self.assertEqual(result['submission_contract'], candidate_delivery_reference())
        self.assertFalse(any((workspace.parent/'host_checks/receipts').glob('*.json')))


class ToolAccounting(unittest.TestCase):
    def test_structured_failure_is_counted_without_raising_or_retrying(self):
        calls, events = [], []
        response = json.dumps(dict(ok=False, error_type='ValueError', error='invalid query'))
        execute = Mock(return_value=response)
        self.assertEqual(runtime._recorded_tool_call('packet_read', execute, calls, events.append), response)
        execute.assert_called_once_with()
        self.assertTrue(calls[0]['is_error']);self.assertEqual(calls[0]['error_type'], 'ValueError')
        self.assertEqual(len(events), 1)

    def test_error_and_cancellation_are_recorded_once_and_still_propagate(self):
        for error in (ValueError('query rejected'), InterruptedError('cancelled')):
            calls, events = [], []
            execute = Mock(side_effect=error)
            with self.assertRaises(type(error)):
                runtime._recorded_tool_call('packet_read', execute, calls, events.append)
            execute.assert_called_once_with()
            self.assertEqual(len(calls), 1);self.assertEqual(len(events), 1)
            self.assertTrue(calls[0]['is_error'])
            self.assertEqual(calls[0]['error_type'], type(error).__name__)
            self.assertGreaterEqual(calls[0]['seconds'], 0)

    def test_transport_returns_structured_query_error_and_records_it_without_reinvocation(self):
        workspace, tools = StageContracts().package('A4')
        cap = dict(role='A4', workspace=str(workspace))
        def native(**kwargs):
            result = json.loads(kwargs['tool_handler']('packet_read',
                dict(sections=['objective'], version='not_the_export_version')))
            self.assertFalse(result['ok'])
            self.assertEqual(result['error_type'], 'ValueError')
            self.assertIn('next_query', result['query_hint'])
            return 0, dict(session_id='native-fixture', usage_unknown=False)
        with patch.object(runtime, 'run_codex_cli_agent', side_effect=native) as call, \
             patch.object(runtime, 'finish_workspace_jobs'), \
             patch.object(runtime, 'close_codex_cli_session'):
            _, payload = runtime.run_codex_task(model_config=dict(max_tokens=100, executable='unused'),
                prompt='fixture', model='fixture', reasoning_effort='low', workspace=workspace,
                role_root=workspace.parent/'conversation', turn=1, session_id=None,
                response_path=workspace.parent/'response.json', log_path=workspace.parent/'model.log',
                environment={}, host_tools=cap,
                request_policy=dict(time_budget=dict(stage_seconds=30), deadline_at=time.time()+30, required_files=[]))
        self.assertEqual(call.call_count, 1)
        self.assertEqual(len(payload['tool_calls']), 1)
        self.assertTrue(payload['tool_calls'][0]['is_error'])


if __name__ == '__main__':
    unittest.main()
