"""Regression checks for Host-owned reads and delivery, without model calls."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from policies.ours.tool_pool.authoring import example_files
from policies.ours.tool_pool.packet_reader import Reader
from policies.ours.tool_pool.scripted_stage import (
    delivery_files, handle_action, materialize_delivery, read_bundle, resource_catalog,
)


def a2_payload():
    files = example_files()
    return dict(target=files["target.json"], prepare_inputs=files["prepare_inputs.py"],
                critic=files["critic.json"], critic_code=files["critic.py"],
                self_test_cases=files["self_test_cases.json"])


class ScriptedStageTests(unittest.TestCase):
    def test_observed_summary_deduplicates_fragments_without_cohort_inference(self):
        from policies.ours.tool_pool.scripted_stage import observed_call_facts, summarize_observed_calls
        call = dict(invocation_id='call_4',call_site='measure',status='returned',
                    inputs={'start_gap':10,'command':{'gap_public_calls':10}},
                    output={'distance':None,'verdict':'unknown'})
        resource=lambda ref: {'execution_records':{ref:{'value':{'fragment':{'calls':[call]}}}}}
        facts=observed_call_facts({'one':resource('global:T01:F01'),'two':resource('global:T01:F02')})
        self.assertEqual(len(facts),1)
        facts.update(observed_call_facts({'three':resource('global:T02:F01')}))
        result=summarize_observed_calls(facts)['operations']['measure']
        self.assertEqual(result['unique_calls'],2)
        self.assertEqual(result['null_output_counts'],{'distance':2})
        self.assertEqual(result['numeric_index_comparisons'],{'/command/gap_public_calls versus /start_gap':{'equal':2}})
        self.assertEqual(observed_call_facts({'partial':{'execution_records':{'global:T01':{'value':{'status':'returned'}}}}}),{})

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.inputs = self.root / "inputs"
        self.inputs.mkdir()
        source = b"def consume(x):\n    return x\n"
        (self.inputs / "public.py").write_bytes(source)
        self.packet = dict(role="A2", stage="example", source_version="frozen",
                           available_sections=["objective", "contract"], tool_definitions={},
                           facts={"objective": dict(value={"unit": "rad", "missing": "unknown"}, source="problem"),
                                  "contract": dict(value={"enum": [str(i) for i in range(9000)], "required": ["last"]}, source="public")},
                           sources={"consumer": dict(file="public.py", sha256=hashlib.sha256(source).hexdigest())})
        self.save_packet()
        self.catalog = resource_catalog(self.packet)

    def save_packet(self):
        (self.inputs / "task_packet.json").write_text(json.dumps(self.packet))

    def test_complete_batch_keeps_last_contract_field_without_model_pagination(self):
        legacy = Reader(self.inputs).query({"sections": ["contract"]})
        self.assertFalse(legacy["displayed_complete"])
        self.assertIsNotNone(legacy["next_query"])
        bundle = read_bundle(self.inputs, self.catalog, ["fact:objective", "fact:contract", "source:consumer"])
        self.assertEqual(bundle["resources"]["fact:contract"]["sections"]["contract"], self.packet["facts"]["contract"]["value"])
        self.assertEqual(bundle["resources"]["fact:objective"]["sections"]["objective"]["unit"], "rad")
        self.assertIn("return x", bundle["resources"]["source:consumer"]["source"]["files"]["consumer"]["source"])

    def test_read_has_no_historical_workspace_writes(self):
        before = sorted(self.root.rglob("*"))
        read_bundle(self.inputs, self.catalog, ["fact:contract"])
        self.assertEqual(before, sorted(self.root.rglob("*")))

    def test_duplicate_resources_are_not_repeated(self):
        self.catalog["same-objective"] = self.catalog["fact:objective"]
        bundle = read_bundle(self.inputs, self.catalog, ["fact:objective", "fact:objective", "same-objective"])
        self.assertEqual(bundle["audit"]["unique_queries"], 1)
        self.assertEqual(bundle["resources"]["same-objective"], {"same_as": "fact:objective"})

    def test_oversize_read_does_not_silently_truncate(self):
        with self.assertRaisesRegex(ValueError, "select fewer"):
            read_bundle(self.inputs, self.catalog, ["fact:contract"], max_bytes=50)

    def test_reader_preserves_source_hash_and_path_boundaries(self):
        (self.inputs / "public.py").write_text("changed")
        with self.assertRaisesRegex(ValueError, "changed"):
            read_bundle(self.inputs, self.catalog, ["source:consumer"])
        self.packet["sources"]["consumer"]["file"] = "../secret.py"
        self.save_packet()
        with self.assertRaisesRegex(ValueError, "unregistered"):
            read_bundle(self.inputs, self.catalog, ["source:consumer"])

    def test_unknown_resources_and_model_paths_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "registered"):
            read_bundle(self.inputs, self.catalog, ["/etc/passwd"])
        payload = a2_payload() | {"path": "../elsewhere"}
        with self.assertRaisesRegex(ValueError, "payload fields"):
            materialize_delivery("A2", payload, self.root / "delivery")
        self.assertFalse((self.root / "delivery").exists())

    def test_role_capability_not_weakened_by_batching(self):
        with self.assertRaisesRegex(ValueError, "role differs"):
            read_bundle(self.inputs, self.catalog, ["fact:objective"], capability={"role": "A3"})
        self.catalog["unauthorized-material"] = {"materials": {"operations": ["observe"]}}
        with self.assertRaises(ValueError):
            read_bundle(self.inputs, self.catalog, ["unauthorized-material"])

    def test_file_ref_hash_verified(self):
        path = self.inputs / "contract.json"
        path.write_text('{"unit":"m"}')
        self.packet["facts"]["contract"] = dict(file_ref={"file": "contract.json", "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
        self.save_packet()
        got = read_bundle(self.inputs, self.catalog, ["fact:contract"])
        self.assertEqual(got["resources"]["fact:contract"]["sections"]["contract"], {"unit": "m"})
        path.write_text('{"unit":"cm"}')
        with self.assertRaisesRegex(ValueError, "changed"):
            read_bundle(self.inputs, self.catalog, ["fact:contract"])

    def test_host_fills_only_fixed_scoring_metadata(self):
        payload = a2_payload()
        del payload["critic"]["scoring"]["direction"]
        del payload["critic"]["scoring"]["aggregation"]
        original = copy.deepcopy(payload)
        files = delivery_files("A2", payload)
        scoring = json.loads(files["critic.json"])["scoring"]
        self.assertEqual(scoring["ready_threshold"], payload["critic"]["scoring"]["ready_threshold"])
        self.assertEqual(scoring["direction"], "higher_is_better")
        self.assertEqual(payload, original)
        del payload["critic"]["scoring"]["ready_threshold"]
        with self.assertRaises(ValueError):
            delivery_files("A2", payload)

    def test_empty_optional_history_roles_need_no_model_repair(self):
        payload = a2_payload()
        payload['target']['context_bindings'] = {}
        files = delivery_files('A2', payload)
        self.assertNotIn('context_bindings', json.loads(files['target.json']))
        self.assertEqual(payload['target']['context_bindings'], {})

    def test_named_binding_list_normalizes_losslessly_but_missing_science_still_fails(self):
        payload=a2_payload()
        row=dict(role='previous',operation='read_value',required=False,max_public_calls=4,invalidated_by=[])
        payload['target']['context_bindings']=[row]
        files=delivery_files('A2',payload)
        got=json.loads(files['target.json'])['context_bindings']['previous']
        self.assertEqual(got,{k:v for k,v in row.items() if k!='role'})
        del payload['target']['context_bindings'][0]['invalidated_by']
        with self.assertRaises(ValueError):delivery_files('A2',payload)

    def test_evidence_alias_uses_exact_issued_mapping_not_prefix_substitution(self):
        from policies.ours.tool_pool.scripted_stage import CompleteReader
        self.packet['facts']['evidence_mapping'] = {'value': [dict(source_ref='global:T01:F01',
            current_queries=['direction:motion:T03:F01', 'direction:motion:T03:F49'])]}
        self.save_packet()
        def query(reader, arguments):
            self.assertEqual(arguments['records'], ['direction:motion:T03:F01', 'direction:motion:T03:F49'])
            return {'execution_records': {}}
        with patch.object(Reader, 'query', query):
            result = CompleteReader(self.inputs).query({'records': ['global:T01:F01']})
        self.assertEqual(result['resolved_record_aliases']['global:T01:F01'][0], 'direction:motion:T03:F01')

    def test_default_large_index_is_explicit_summary_and_named_fields_stay_complete(self):
        self.packet['facts']['prepared'] = {'value': {}}
        self.save_packet()
        value = dict(version='v', summary={'cases': 48}, preview=[{'case_ref':'p:1'}], input_schemas={},
                     cases=list(range(100000)), target={'description':'entire specification'})
        from policies.ours.tool_pool.scripted_stage import CompleteReader
        with patch.object(Reader, 'read_sections', side_effect=lambda *args: {'prepared': {'value': copy.deepcopy(value)}}):
            result=CompleteReader(self.inputs).read_sections(['prepared'])['prepared']['value']
            self.assertNotIn('cases',result)
            self.assertIn('cases',result['host_selection']['omitted_fields'])
            complete=CompleteReader(self.inputs).read_sections(['prepared'],fields=['cases'])['prepared']['value']
            self.assertEqual(complete['cases'][-1],99999)

    def test_conflicting_fixed_field_and_bad_examples_still_fail(self):
        payload = a2_payload()
        payload["critic"]["scoring"]["direction"] = "lower_is_better"
        with self.assertRaisesRegex(ValueError, "incompatible"):
            delivery_files("A2", payload)
        payload = a2_payload()
        payload["self_test_cases"][0] = {"case_ref": "unknown", "output": {}}
        with self.assertRaisesRegex(ValueError, "prepared preview"):
            delivery_files("A2", payload)

    def test_design_step_and_complete_delivery_do_not_claim_acceptance(self):
        payload = a2_payload()
        design = {k: payload[k] for k in ("target", "prepare_inputs")}
        receipt = materialize_delivery("A2", design, self.root / "design", phase="design")
        self.assertFalse(receipt["accepted"])
        self.assertEqual(set(receipt["files"]), {"target.json", "prepare_inputs.py"})
        receipt = materialize_delivery("A2", payload, self.root / "complete")
        self.assertFalse(receipt["accepted"])
        for name, expected in example_files().items():
            actual = (self.root / "complete" / name).read_text()
            self.assertEqual(actual if name.endswith(".py") else json.loads(actual), expected)

    def test_failed_write_leaves_no_partial_delivery(self):
        original = Path.write_bytes
        def fail(path, value):
            if path.name == "critic.py":
                raise OSError("simulated disk failure")
            return original(path, value)
        with patch.object(Path, "write_bytes", fail), self.assertRaises(OSError):
            materialize_delivery("A2", a2_payload(), self.root / "delivery")
        self.assertFalse((self.root / "delivery").exists())
        self.assertEqual(list(self.root.glob(".scripted-*")), [])

    def test_existing_or_symlink_delivery_is_never_overwritten(self):
        destination = self.root / "existing"
        destination.mkdir()
        with self.assertRaises(FileExistsError):
            materialize_delivery("A2", a2_payload(), destination)
        (self.root / "link").symlink_to(destination, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "indirect"):
            materialize_delivery("A2", a2_payload(), self.root / "link" / "new")

    def test_three_a3_candidates_written_without_execution(self):
        payload = {"candidates": [{"code": "def run(inputs):\n    raise RuntimeError('never execute here')\n", "card": {"purpose": str(i)}} for i in range(3)]}
        receipt = materialize_delivery("A3", payload, self.root / "a3")
        self.assertEqual(len(receipt["files"]), 7)
        self.assertFalse(receipt["accepted"])
        payload["candidates"].pop()
        with self.assertRaisesRegex(ValueError, "three"):
            delivery_files("A3", payload)

    def test_invalid_code_and_size_guard_fail_before_publication(self):
        payload = a2_payload()
        payload["prepare_inputs"] = "def broken("
        with self.assertRaises(SyntaxError):
            materialize_delivery("A2", payload, self.root / "invalid")
        with self.assertRaisesRegex(ValueError, "size"):
            materialize_delivery("A2", a2_payload(), self.root / "large", max_file_bytes=10)
        self.assertFalse((self.root / "large").exists())

    def test_model_action_has_no_direct_filesystem_control(self):
        args = dict(role="A2", inputs_root=self.inputs, catalog=self.catalog, destination=self.root / "delivery")
        result = handle_action({"read": ["fact:objective"]}, **args)
        self.assertIn("fact:objective", result["resources"])
        result = handle_action({"deliver": a2_payload()}, **args)
        self.assertEqual(result["status"], "written_for_host_checks")
        for action in ({"exec": "anything"}, {"read": [], "deliver": {}}, {}):
            with self.assertRaises(ValueError):
                handle_action(action, **args)

    def test_action_rejects_wrong_host_role_before_read_or_write(self):
        args = dict(role="A3", inputs_root=self.inputs, catalog=self.catalog, destination=self.root / "wrong")
        with self.assertRaisesRegex(ValueError, "role differs"):
            handle_action({"read": ["fact:objective"]}, **args)
        with self.assertRaisesRegex(ValueError, "role differs"):
            handle_action({"deliver": {}}, **args)
        self.assertFalse((self.root / "wrong").exists())


if __name__ == "__main__":
    unittest.main()
