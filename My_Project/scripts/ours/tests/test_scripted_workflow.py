"""Test structured-tool scheduling while retaining the production validators."""
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from policies.ours.tool_pool.authoring import example_files
from policies.ours.tool_pool.scripted_workflow import business_reference, execute, initial_brief, install_submission, preserve_frozen_bytes, payload_schema
from policies.ours.tool_pool.scripted_stage import delivery_files
from robolab.benchmark.stage_tools import StageTools


class ScriptedWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.stage = Path(self.temp.name)
        self.workspace = self.stage / 'workspace'
        self.inputs = self.workspace / 'inputs'
        self.inputs.mkdir(parents=True)
        (self.workspace / 'outputs/submission').mkdir(parents=True)
        self.cap = dict(role='A2', workspace=str(self.workspace), stage_workflow='scripted_v1',
                        bundle_path='prepared/p01/bundle.json')
        packet = dict(role='A2', source_version='v', available_sections=['objective'],
                      facts={'objective': {'value': {'capability': 'two public identities'}}}, tool_definitions={}, sources={})
        (self.inputs / 'task_packet.json').write_text(json.dumps(packet))
        (self.inputs / 'stage_context.json').write_text('{}')
        (self.stage / 'capability.json').write_text(json.dumps({key: hashlib.sha256((self.inputs / name).read_bytes()).hexdigest()
            for key, name in (('packet_sha256', 'task_packet.json'), ('stage_context_sha256', 'stage_context.json'))}))
        self.examples = example_files()

    def design(self):
        return dict(phase='design', payload=dict(target=self.examples['target.json'], prepare_inputs=self.examples['prepare_inputs.py']))

    def critic(self):
        return dict(phase='critic', payload=dict(critic=self.examples['critic.json'], critic_code=self.examples['critic.py'], self_test_cases=self.examples['self_test_cases.json']))

    def prepared(self, *args):
        path = self.inputs / self.cap['bundle_path']
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(dict(version='v1', preview=[], summary={'cases': 2}, input_schemas={})))
        return dict(ok=True, case_count=2)

    def lifecycle(self):
        stack = ExitStack()
        stack.enter_context(patch('policies.ours.tool_pool.agent.require_active_stage'))
        stack.enter_context(patch('policies.ours.tool_pool.evaluation_repair.validate_frozen_draft'))
        stack.enter_context(patch('policies.ours.tool_pool.preparation.verify_prepared_request', return_value=({}, {'bundle': self.cap['bundle_path']})))
        return stack

    def test_only_two_tools_and_no_model_pagination_or_manual_self_test(self):
        tools = StageTools(self.workspace, self.cap)
        self.assertEqual([s['name'] for s in tools.schemas], ['stage_read', 'stage_deliver'])
        props = tools.schemas[0]['parameters']['properties']['requests']['items']['properties']
        self.assertNotIn('offset', props)
        self.assertNotIn('version', props)
        from jsonschema import Draft202012Validator
        for schema in tools.schemas:
            Draft202012Validator.check_schema(schema['parameters'])

    def test_model_schema_exposes_missing_delivery_fields_before_a_call(self):
        from jsonschema import Draft202012Validator
        validator=Draft202012Validator(payload_schema('A2'))
        self.assertFalse(list(validator.iter_errors(self.design()['payload'])))
        bad=self.design()['payload'];bad['target'].pop('output_schema')
        self.assertTrue(list(validator.iter_errors(bad)))
        bad=self.design()['payload'];bad['target']['context_bindings']=[{'role':'start'}]
        self.assertTrue(list(validator.iter_errors(bad)))
        validator=Draft202012Validator(payload_schema('A3'))
        self.assertTrue(list(validator.iter_errors({'candidates':[{'code':'def run(inputs): pass','card':{}}]})))

    def test_single_provider_argument_wrapper_is_lossless_and_unambiguous(self):
        tools=StageTools(self.workspace,self.cap)
        args={'requests':[{'sections':['objective']}]}
        direct=json.loads(tools.execute('stage_read',args))
        wrapped=json.loads(tools.execute('stage_read',{'arguments':json.dumps(args)}))
        self.assertEqual(direct,wrapped)
        with self.assertRaisesRegex(ValueError,'duplicate JSON key'):
            tools.execute('stage_read',{'arguments':'{"requests":[],"requests":[]}'})
        with self.assertRaises(ValueError):
            tools.execute('stage_read',{'arguments':json.dumps(args),'extra':'never accepted'})

    def test_scripted_missing_preparation_refers_to_the_available_tool(self):
        tools=StageTools(self.workspace,self.cap)
        error=ValueError('run prepare_cases first');error.reason_code='preparation_required'
        reply=json.loads(tools.error_response('stage_read',error))
        self.assertIn('stage_deliver',reply['error'])
        self.assertNotIn('prepare_cases',reply['error'])

    def test_oversized_example_is_selectable_but_not_partially_inlined(self):
        from unittest.mock import Mock
        from policies.ours.tool_pool.scripted_workflow import design_response
        reader = Mock(inputs_root=self.inputs)
        (self.inputs/'case.json').write_text(json.dumps(dict(inputs_ref=dict(file='data.json'))))
        (self.inputs/'data.json').write_text(json.dumps({'key':'x'*20000}))
        bundle = dict(summary=dict(case_count=1, accepted_bindings=dict(counts=dict(history=dict(too_old=1)))),
                      preview=[dict(case_ref='case_01', file='case.json', input_schema='s', seed=1)],
                      input_schemas=dict(s=dict(fields=dict(key=dict(type='str')))))
        result = design_response(bundle, reader)
        self.assertEqual(result['evidence']['never_bound'], ['history'])
        self.assertNotIn('real_example', result['evidence'])
        reader.read_case.assert_not_called()
        self.assertEqual(result['read_examples'], dict(cases=['case_01'], case_fields=['inputs'], view='full'))

    def test_misplaced_design_fields_compile_identically_without_guessing_rejection(self):
        from copy import deepcopy
        original = self.design()['payload']
        target = original['target']
        target['output_schema']['rejection'] = target['output_handling']['rejection'] = None
        expected = delivery_files('A2', original, phase='design')
        nested = deepcopy(original)
        target = nested['target']
        target['prepare_inputs'] = nested.pop('prepare_inputs')
        target['output_schema'] = target['output_schema']['normal']
        for key in ('output_description', 'output_handling'):
            target['output_schema'][key] = target.pop(key)
        self.assertEqual(delivery_files('A2', nested, phase='design'), expected)
        with self.assertRaisesRegex(ValueError, 'duplicate design field'):
            delivery_files('A2', dict(nested, prepare_inputs='other'), phase='design')
        target['output_schema']['output_handling']['rejection'] = 'needs an actual branch'
        with self.assertRaisesRegex(ValueError, 'normal and rejection'):
            delivery_files('A2', nested, phase='design')

    def test_design_prepares_and_critic_automatically_checks_exact_written_content(self):
        with self.lifecycle(), patch('policies.ours.tool_pool.preparation.prepare', side_effect=self.prepared) as prep:
            result = execute(self.workspace, self.cap, 'stage_deliver', self.design())
            self.assertEqual(result['phase'], 'critic')
            self.assertIn('self_test_cases', result['delivery']['payload'])
            prep.assert_called_once()
            def checked(capability, workspace, args, cancelled):
                self.assertEqual((workspace / 'outputs/submission/critic.py').read_text(), self.examples['critic.py'])
                self.assertEqual(json.loads((workspace / 'outputs/submission/target.json').read_text()), self.examples['target.json'])
                return {'passed': True, 'state': 'complete'}
            with patch('policies.ours.tool_pool.trusted_checks.run', side_effect=checked) as check:
                result = execute(self.workspace, self.cap, 'stage_deliver', self.critic())
                check.assert_called_once()
            self.assertTrue(result['ready_for_acceptance'])
            self.assertNotIn('acceptance.json', [p.name for p in self.stage.iterdir()])

    def source_parts(self, text):
        refs = []
        for chunk in (text[:10], text[10:]):
            result = execute(self.workspace, self.cap, 'stage_deliver',
                             dict(phase='source', payload=dict(content=chunk)))
            self.assertFalse(result['ready_for_acceptance'])
            refs.append(result['source_ref'])
        return dict(parts=refs)

    def test_fragmented_design_and_critic_are_checked_after_assembly(self):
        with self.lifecycle(), patch('policies.ours.tool_pool.preparation.prepare', side_effect=self.prepared) as prep:
            design = self.design()
            design['payload']['prepare_inputs'] = self.source_parts(self.examples['prepare_inputs.py'])
            prep.assert_not_called()
            execute(self.workspace, self.cap, 'stage_deliver', design)
            prep.assert_called_once()
            critic = self.critic()
            critic['payload']['critic_code'] = self.source_parts(self.examples['critic.py'])
            with patch('policies.ours.tool_pool.trusted_checks.run', return_value={'passed': True}) as check:
                result = execute(self.workspace, self.cap, 'stage_deliver', critic)
                check.assert_called_once()
            self.assertTrue(result['ready_for_acceptance'])
            for name in ('critic.py', 'prepare_inputs.py'):
                self.assertEqual((self.workspace/'outputs/submission'/name).read_text(), self.examples[name])

    def test_fragmented_candidates_require_all_three_and_valid_hashes(self):
        self.cap['role'] = 'A3'
        packet = self.inputs/'task_packet.json'
        packet.write_text(json.dumps(dict(role='A3')))
        issued = self.stage/'capability.json'
        issued.write_text(json.dumps(dict(json.loads(issued.read_text()),
                                          packet_sha256=hashlib.sha256(packet.read_bytes()).hexdigest())))
        with patch('policies.ours.tool_pool.agent.require_active_stage'):
            codes = [f'def run(inputs):\n    return {i}\n' for i in range(3)]
            rows = [dict(code=self.source_parts(code), card={}) for code in codes]
            def submit(items):
                return execute(self.workspace, self.cap, 'stage_deliver',
                               dict(phase='complete', payload=dict(candidates=items)))
            with self.assertRaises(ValueError):
                submit(rows[:2])
            with self.assertRaises(ValueError):
                submit([*rows[:2], dict(code=dict(parts=['0'*64]), card={})])
            self.assertTrue(submit(rows)['ready_for_acceptance'])
            for i, code in enumerate(codes, 1):
                self.assertEqual((self.workspace/f'outputs/submission/candidate_{i:02}/tool.py').read_text(), code)

            shared = 'import math'
            result = execute(self.workspace, self.cap, 'stage_deliver',
                             dict(phase='complete', payload=dict(shared_code=self.source_parts(shared), candidates=rows)))
            self.assertTrue(result['ready_for_acceptance'])
            for i, code in enumerate(codes, 1):
                path = self.workspace/f'outputs/submission/candidate_{i:02}/tool.py'
                self.assertEqual(path.read_text(), shared + '\n' + code)

    def test_failed_check_returns_failure_and_keeps_design(self):
        with self.lifecycle(), patch('policies.ours.tool_pool.preparation.prepare', side_effect=self.prepared):
            execute(self.workspace, self.cap, 'stage_deliver', self.design())
            before = (self.workspace / 'outputs/submission/target.json').read_bytes()
            with patch('policies.ours.tool_pool.trusted_checks.run', return_value={'passed': False, 'state': 'incomplete'}):
                result = execute(self.workspace, self.cap, 'stage_deliver', self.critic())
            self.assertFalse(result['ready_for_acceptance'])
            self.assertEqual(before, (self.workspace / 'outputs/submission/target.json').read_bytes())

    def test_recipe_repair_reuses_comparison_and_rejects_silent_custom_bypass(self):
        from copy import deepcopy
        from jsonschema import Draft202012Validator
        recipe = business_reference('A2', 'critic')['expected_output_recipe']
        with self.lifecycle(), patch('policies.ours.tool_pool.preparation.prepare', side_effect=self.prepared):
            execute(self.workspace, self.cap, 'stage_deliver', self.design())
            with patch('policies.ours.tool_pool.trusted_checks.run', return_value={'passed': True, 'state': 'complete'}):
                execute(self.workspace, self.cap, 'stage_deliver', dict(phase='critic', payload=deepcopy(recipe)))
                path = self.workspace / 'outputs/submission/critic.json'
                original = path.read_bytes()
                repair = {k: deepcopy(recipe[k]) for k in ('expected_code', 'self_test_cases')}
                self.assertFalse(list(Draft202012Validator(payload_schema('A2')).iter_errors(repair)))
                result = execute(self.workspace, self.cap, 'stage_deliver', dict(phase='critic', payload=repair))
                self.assertTrue(result['ready_for_acceptance'])
                self.assertEqual(original, path.read_bytes())
                before = {p.name:p.read_bytes() for p in path.parent.iterdir()}
                bypass = dict(critic_code=self.examples['critic.py'], self_test_cases=recipe['self_test_cases'])
                with self.assertRaisesRegex(ValueError, 'uses Host comparison'):
                    execute(self.workspace, self.cap, 'stage_deliver', dict(phase='critic', payload=bypass))
                self.assertEqual(before, {p.name:p.read_bytes() for p in path.parent.iterdir()})

    def test_bad_critic_does_not_replace_previous_delivery(self):
        with self.lifecycle(), patch('policies.ours.tool_pool.preparation.prepare', side_effect=self.prepared):
            execute(self.workspace, self.cap, 'stage_deliver', self.design())
            before = {p.name: p.read_bytes() for p in (self.workspace / 'outputs/submission').iterdir()}
            bad = self.critic()
            bad['payload']['critic_code'] = 'def broken('
            with self.assertRaises(SyntaxError):
                execute(self.workspace, self.cap, 'stage_deliver', bad)
            self.assertEqual(before, {p.name: p.read_bytes() for p in (self.workspace / 'outputs/submission').iterdir()})

    def test_cancel_and_packet_tamper_stop_before_read(self):
        event = threading.Event(); event.set()
        with self.assertRaises(InterruptedError):
            execute(self.workspace, self.cap, 'stage_read', {'requests': [{'sections': ['objective']}]}, cancel_event=event)
        (self.inputs / 'stage_context.json').write_text('{"changed":true}')
        with self.assertRaisesRegex(RuntimeError, 'changed'):
            execute(self.workspace, self.cap, 'stage_read', {'requests': [{'sections': ['objective']}]})

    def test_reading_is_batched_without_mutating_issued_inputs(self):
        before = (self.inputs / 'task_packet.json').read_bytes()
        result = execute(self.workspace, self.cap, 'stage_read', {'requests': [{'sections': ['objective']}, {'sections': ['objective']}]})
        self.assertTrue(result['complete'])
        self.assertEqual(result['resources']['request_2'], {'same_as': 'request_1'})
        self.assertEqual(before, (self.inputs / 'task_packet.json').read_bytes())

    def test_a1_assigns_ids_without_changing_scientific_content(self):
        payload = business_reference('A1')['payload']
        files = delivery_files('A1', payload)
        row = json.loads(files['problems.json'])['problems'][0]
        self.assertEqual(row['id'], 'p01')
        self.assertNotIn('id', payload['problems'][0])
        self.assertEqual(row['tool_goal'], payload['problems'][0]['tool_goal'])
        with self.assertRaises(ValueError):
            delivery_files('A1', {'problems': []})

    def test_install_recovers_interrupted_rename(self):
        host = self.stage / 'scripted'; host.mkdir()
        active = self.workspace / 'outputs/submission'
        (active / 'old.json').write_text('{}')
        active.rename(host / 'previous_submission')
        new = self.stage / 'prepared'; new.mkdir()
        (new / 'new.json').write_text('{"valid":true}')
        install_submission(new, self.workspace, host)
        self.assertEqual([p.name for p in active.iterdir()], ['new.json'])
        self.assertFalse((host / 'previous_submission').exists())

    def test_initial_brief_supplies_business_schema_without_file_workflow(self):
        value = json.loads(initial_brief(self.workspace, self.cap))
        self.assertIn('target', value['delivery']['payload'])
        self.assertIn('prepare_inputs', value['delivery']['payload'])
        self.assertNotIn('next_query', value)

    def test_public_tool_descriptions_reach_both_prompts_without_truncation(self):
        from policies.ours.tool_pool.manifest import public_tool_catalog
        from policies.ours.tool_pool.packet_reader import Reader
        from policies.ours.tool_pool.views import render_brief, task_packet

        tools = {row["tool_id"]: dict(row, locked=True) for row in public_tool_catalog()}
        packet = task_packet("test", "A1", {"formal_tools_file": "details/formal_tools.json"},
                             {"formal_tools": tools}, {})
        (self.inputs / "task_packet.json").write_text(json.dumps(packet))
        regular = render_brief(packet)
        scripted = initial_brief(self.workspace, {"role": "A1"}, as_prompt=True)
        reader = Reader(self.inputs)
        for tool in tools.values():
            name = tool["name"]
            with self.subTest(tool=name):
                self.assertIn(tool["summary"], regular)
                self.assertIn(tool["summary"], scripted)
                self.assertEqual(tool["summary"], reader.read_tools([name])[name]["summary"])

    def test_prepared_status_before_critic_exists_is_a_status_not_an_error(self):
        from policies.ours.tool_pool.trusted_checks import stage_status
        with patch('policies.ours.tool_pool.preparation.problem_capability', return_value={**self.cap, 'problem': {'id':'p01'}}), \
             patch('policies.ours.tool_pool.preparation.verify_prepared_request', return_value=({}, {'version':'v'})), \
             patch('policies.ours.tool_pool.agent.a2_job_chain', return_value={'attempt':self.stage}), \
             patch('policies.ours.tool_pool.agent.final_stage_delivery', return_value=None), \
             patch('policies.ours.tool_pool.trusted_checks.receipt_for') as receipt:
            result=stage_status(self.cap)
        self.assertTrue(result['prepared'])
        self.assertFalse(result['input_contract_frozen'])
        self.assertEqual(result['receipt_status'],'not_checked')
        self.assertIn('critic.json',result['missing_delivery_files'])
        receipt.assert_not_called()

    def test_runtime_repair_reuses_exact_frozen_json_but_rejects_design_change(self):
        baseline=self.stage/'frozen/submission';baseline.mkdir(parents=True)
        raw=b'{"threshold":0.9,"unit":"m"}\n'
        (baseline/'critic.json').write_bytes(raw)
        (baseline.parent/'delivery.json').write_text(json.dumps({'files':{'critic.json':hashlib.sha256(raw).hexdigest()}}))
        target=self.stage/'new';target.mkdir()
        (target/'critic.json').write_text('{"unit":"m", "threshold":0.9}')
        with patch('policies.ours.tool_pool.evaluation_repair.active_repair',return_value={'baseline':str(baseline)}):
            preserve_frozen_bytes(self.stage,target)
            self.assertEqual((target/'critic.json').read_bytes(),raw)
            (target/'critic.json').write_text('{"unit":"m", "threshold":0.1}')
            with self.assertRaisesRegex(ValueError,'preserve critic.json'):
                preserve_frozen_bytes(self.stage,target)


if __name__ == '__main__':
    unittest.main()
