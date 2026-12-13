"""A4/A5 Host transport preserves order/content and rejects unsafe writes."""
import json
import tempfile
import unittest
from pathlib import Path
from policies.ours.tool_pool.scripted_stage import delivery_files, materialize_delivery
from policies.ours.tool_pool.delivery import pool_proposal, program_folders
from policies.ours.tool_pool.scripted_workflow import payload_schema, business_reference


class ProgramDeliveryTests(unittest.TestCase):
    def program(self):
        return dict(code='from helpers.helper import act\ndef run_task(public, tools):\n    return act(public)\n',
                    aliases=['frozen_v1'], helpers={'helper.py':'def act(public):\n    return None\n'})

    def test_program_order_bytes_and_helpers(self):
        first = self.program()
        second = dict(code='def run_task(public, tools):\n    pass\n', aliases=[])
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)/'submission'
            receipt = materialize_delivery('A4', dict(programs=[first, second]), target)
            self.assertFalse(receipt['accepted'])
            self.assertEqual([p.name for _, p in program_folders(target)], ['program_01','program_02'])
            self.assertEqual((target/'program_01/helpers/helper.py').read_text(), first['helpers']['helper.py'])
            self.assertEqual(json.loads((target/'program_02/tool_requirements.json').read_text()), {'aliases':[]})

    def test_unsafe_or_colliding_helper_rejected_before_writing(self):
        for name in ('../escape.py','/escape.py','a/../../escape.py','nested/helper.py','a\\b.py','a//b.py'):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                row = self.program(); row['helpers'] = {name:'pass\n'}
                target = Path(tmp)/'submission'
                with self.assertRaises(ValueError):
                    materialize_delivery('A4',dict(programs=[row]),target)
                self.assertFalse(target.exists())

    def test_duplicate_alias_and_incomplete_program_rejected(self):
        for row in (dict(code='def run_task(public, tools): pass', aliases=['x','x']),
                    dict(code='def other(): pass', aliases=[])):
            with self.assertRaises(ValueError):
                delivery_files('A4',dict(programs=[row]))

    def test_pool_operations_and_warning_semantics_unchanged(self):
        value = dict(add=['new'],remove=['old'],replace=[],notes={'new':42},groups={})
        actual = json.loads(delivery_files('A5',value)['pool_update.json'])
        self.assertEqual(actual,value)
        self.assertEqual(pool_proposal(actual),pool_proposal(value))
        self.assertTrue(pool_proposal(actual)[1])

    def test_a5_prior_annotation_is_on_demand_and_current_counts_stay_exact(self):
        from policies.ours.tool_pool.scripted_workflow import initial_brief
        from policies.ours.tool_pool.packet_reader import Reader
        with tempfile.TemporaryDirectory() as tmp:
            workspace=Path(tmp);inputs=workspace/'inputs';inputs.mkdir()
            evidence=[dict(alias='tool_1',current_wave={'runtime':{'attempted':0}},
                deduplicated_history={'runtime':{'attempted':56}},contract={'objective':'check','input_schema':{},'output_schema':{}})]
            old={'v1':'this wave 32 attempted; old fragment T01'}
            packet=dict(role='A5',sources={},tool_definitions={},available_sections=['maintenance_evidence','pool_notes'],
                facts={'maintenance_evidence':{'value':evidence},'pool_notes':{'value':old}})
            (inputs/'task_packet.json').write_text(json.dumps(packet))
            brief=json.loads(initial_brief(workspace,dict(role='A5')))
            self.assertNotIn('pool_notes',brief['facts'])
            self.assertNotIn('this wave 32',json.dumps(brief))
            self.assertEqual(brief['facts']['maintenance_evidence'][0]['current_wave'],evidence[0]['current_wave'])
            self.assertEqual(Reader(inputs).read_sections(['pool_notes'])['pool_notes']['value'],old)
            self.assertEqual(brief['facts']['historical_annotations']['query'],{'sections':['pool_notes']})
            from policies.ours.tool_pool.scripted_stage import CompleteReader
            packet['tool_definitions']={'current_alias':{'version':'v1'}}
            (inputs/'task_packet.json').write_text(json.dumps(packet))
            displayed=CompleteReader(inputs).read_sections(['pool_notes'])['pool_notes']['value']
            self.assertEqual(displayed['entries'],[dict(version='v1',current_aliases=['current_alias'],historical_annotation=old['v1'])])
            self.assertIn('Historical',displayed['scope'])
            packet['facts']['analysis_summary']={'value':{'kind':'agent_judgment','text':'current sample seen by A1'}}
            packet['available_sections'].append('analysis_summary')
            (inputs/'task_packet.json').write_text(json.dumps(packet))
            judgment=CompleteReader(inputs).read_sections(['analysis_summary'])['analysis_summary']['value']
            self.assertEqual(judgment['prior_judgment'],packet['facts']['analysis_summary']['value'])
            self.assertIn('before',judgment['scope'])

    def test_chunk_delivery_is_idempotent_and_only_complete_installs_programs(self):
        import hashlib
        from unittest.mock import patch
        from policies.ours.tool_pool.scripted_workflow import execute
        with tempfile.TemporaryDirectory() as tmp:
            stage=Path(tmp);workspace=stage/'workspace';inputs=workspace/'inputs';inputs.mkdir(parents=True)
            (workspace/'outputs').mkdir()
            (inputs/'task_packet.json').write_text(json.dumps({'role':'A4'}))
            (inputs/'stage_context.json').write_text('{}')
            issued={key:hashlib.sha256((inputs/name).read_bytes()).hexdigest() for key,name in
                    [('packet_sha256','task_packet.json'),('stage_context_sha256','stage_context.json')]}
            (stage/'capability.json').write_text(json.dumps(issued))
            cap=dict(role='A4',workspace=str(workspace))
            source=dict(phase='source',payload={'content':'def run_task(public, tools):\n    pass\n'})
            with patch('policies.ours.tool_pool.agent.require_active_stage'):
                first=execute(workspace,cap,'stage_deliver',source)
                self.assertEqual(first,execute(workspace,cap,'stage_deliver',source))
                self.assertFalse(first['ready_for_acceptance'])
                # A completely received call already fits the provider limit.
                # Do not make the model resend valid source to count characters.
                oversized_hint=execute(workspace,cap,'stage_deliver',dict(phase='source',payload={'content':'pass\n'*4000}))
                self.assertTrue(oversized_hint['ok'])
                self.assertEqual(oversized_hint['characters'],20000)
                self.assertFalse((workspace/'outputs/submission').exists())
                result=execute(workspace,cap,'stage_deliver',dict(phase='complete',payload=dict(programs=[dict(
                    code={'parts':[first['source_ref']]},aliases=[])])))
            self.assertTrue(result['ready_for_acceptance'])
            self.assertEqual((workspace/'outputs/submission/program_01/policy.py').read_text(),source['payload']['content'])

    def test_reuse_verifies_issued_bytes_and_unique_replacements(self):
        import hashlib
        from policies.ours.tool_pool.scripted_workflow import resolve_program_sources
        from policies.ours.tool_pool.packet_reader import Reader
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source='LIMIT = 3\ndef run_task(public, tools):\n    return LIMIT\n'
            (root/'policy.py').write_text(source)
            packet=dict(role='A4',sources={'program:policy.py':dict(file='policy.py',sha256=hashlib.sha256(source.encode()).hexdigest())})
            (root/'task_packet.json').write_text(json.dumps(packet))
            reader=Reader(root)
            def resolve(edits):
                return resolve_program_sources(dict(programs=[dict(code={'source':'program:policy.py','replacements':edits},aliases=[])]),root,reader=reader)['programs'][0]['code']
            self.assertEqual(resolve([]),source)
            self.assertEqual(resolve([dict(old='LIMIT = 3',new='LIMIT = 4')]),source.replace('LIMIT = 3','LIMIT = 4'))
            for old in ('LIMIT','absent'):
                with self.assertRaisesRegex(ValueError,'expected exactly one'):resolve([dict(old=old,new='x')])
            (root/'policy.py').write_text(source+'# changed\n')
            with self.assertRaisesRegex(ValueError,'source changed'):resolve([])

    def test_source_parts_preserve_exact_bytes_and_reject_foreign_refs(self):
        import hashlib
        from policies.ours.tool_pool.scripted_workflow import resolve_program_sources
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);parts=['def run_task(public, tools):\n', '    return None\n']
            refs=[]
            for part in parts:
                ref=hashlib.sha256(part.encode()).hexdigest();refs.append(ref)
                (root/(ref+'.txt')).write_text(part)
            value=resolve_program_sources(dict(programs=[dict(code={'parts':refs},aliases=[])]),root)
            self.assertEqual(value['programs'][0]['code'],''.join(parts))
            with self.assertRaises(ValueError):
                resolve_program_sources(dict(programs=[dict(code={'parts':['../escape']},aliases=[])]),root)
            (root/(refs[0]+'.txt')).write_text('tampered')
            with self.assertRaisesRegex(ValueError,'integrity'):
                resolve_program_sources(dict(programs=[dict(code={'parts':refs},aliases=[])]),root)

    def test_shared_helpers_copied_into_every_independent_program(self):
        row=dict(code='from helpers.core import act\ndef run_task(public, tools): return act(public)\n',aliases=[])
        files=delivery_files('A4',dict(programs=[row,row],shared_helpers={'core.py':'def act(public): return None\n'}))
        self.assertEqual(files['program_01/helpers/core.py'],files['program_02/helpers/core.py'])
        self.assertNotIn('program_01/core.py',files)
        initialized=delivery_files('A4',dict(programs=[row],shared_helpers={'__init__.py':'PACKAGE_NAME = "helpers"\n','core.py':'def act(public): return None\n'}))
        self.assertEqual(initialized['program_01/helpers/__init__.py'],b'PACKAGE_NAME = "helpers"\n')

    def test_new_role_contracts_do_not_fall_through_to_a2(self):
        for role, key in [('A4','programs'),('A5','add')]:
            schema=payload_schema(role)
            self.assertIn(key,(schema['oneOf'][0] if role=='A4' else schema)['properties'])
            self.assertIn(key,business_reference(role)['payload'])
