"""Regression cases for the stage and replay interfaces used by the door campaign."""
import importlib.util
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from policies.ours.runtime import encode, restore_public
from policies.ours.tool_pool.agent import Stages
from policies.ours.tool_pool.execution import EXECUTION_FIELDS, ExecutionCache, execution_key
from policies.ours.tool_pool.effects import classify
from policies.ours.tool_pool.facts import resolve
from policies.ours.tool_pool.sandbox import IsolatedCalls
from policies.ours.tool_pool.search import ready
from policies.ours.tool_pool.services import TaskServices
from policies.ours.tool_pool.native import sha_file
from policies.ours.tool_pool.monitor import Monitor
from policies.ours.tool_pool.pool import Pool
from policies.ours.tool_pool.storage import identity, publish, read_json
from test_tool_pool import PYTHON, work


class FlowInterfaces(TestCase):
    def test_version_replacement_merge_split_and_pending_requests_preserve_history(self):
        root = work()
        pool = Pool(root, [{"tool_id": "lift2.read@1", "name": "read", "signature": "()"}])
        publish(root / "patch.json", {"purpose": "Read geometry"})
        candidates = {}
        versions = []
        for i in range(6):
            v = pool.store_tool({"code": f"def run(inputs): return {i}", "public_dependencies": []}, {})
            final = {"version": v, "epoch_id": "epoch", "rows": [{"case_id": "real-case"}]}
            key = identity(final)
            publish(root / "evaluations" / (key + ".json"), final)
            candidates[v] = {"epoch_id": "epoch", "evaluation": key}
            versions.append(v)
        publish(root / "epochs/epoch.json", {})
        a, b, revised, merged, first, second = versions

        def commit(base, operations, requests=()):
            for i, op in enumerate(operations):
                op.update(op_id=str(i), reason="version lifecycle", evidence_refs=["current_wave"])
            proposal = dict(action="propose", reason="test", operations=operations, pending_requests=list(requests))
            return pool.transaction(base, candidates, proposal, root, "wave", "stats", {})

        def activate(op, parents, children):
            return dict(op=op, mode="activate_version", parent_tool_version_ids=parents,
                        replacement_tool_version_ids=children, card_patch_refs={v: "patch.json" for v in children})

        original = commit(pool.initial, [dict(op="add", tool_version_id=v, card_patch_ref="patch.json") for v in [a,b]])
        request = dict(request_id="split_later", op="split", primary_Q="perception", parent_tool_version_ids=[revised],
                       targets=[dict(name=n, purpose=n, input_spec="points", output_spec="center") for n in ["left", "right"]],
                       reason="inspect two roles", evidence_refs=["current_wave"])
        updated = commit(original, [activate("modify", [a], [revised])], [request])
        combined = commit(updated, [activate("merge", [revised, b], [merged])])
        divided = commit(combined, [activate("split", [merged], [first, second])])
        final = commit(divided, [dict(op="update_metadata", tool_version_id=first, card_patch_ref="patch.json"),
                                 dict(op="retire", tool_version_id=second, replacement_version_ids=[first])])
        snapshot = pool.load(final)
        self.assertEqual(set(snapshot["tools"]), {"lift2.read@1", first})
        self.assertEqual(snapshot["lineage"][first], [merged])
        self.assertEqual(snapshot["pending"]["split_later"]["status"], "pending")
        self.assertIn(a, pool.load(original)["tools"])
        for v in versions:
            self.assertEqual(pool.artifact(v)["version"], v)

    def test_capture_projection_and_distinct_non_action_consumer_checkpoints(self):
        site = dict(scope_key="pair", call_site="estimate", version="v", consumer="use")
        monitor = Monitor(work(), {"registry": {"sites": [site]}}, lambda *args: None)
        monitor.dispatch = lambda *args: 0
        observation = np.asfortranarray([[1., np.nan], [2., 3.]])
        monitor.save_context("get_object_pose", observation, ["door"])
        ctx = monitor.invoke("observation", None, None, {})
        # The native policy RPC transmits arrays in C order.
        ctx["observation"] = np.ascontiguousarray(ctx["observation"])
        with self.assertRaisesRegex(ValueError, "altered field"):
            monitor.invoke("scope", None, "pair", dict(ctx, observation=[0, 0]))
        scope = monitor.invoke("scope", None, "pair", dict(ctx, arm=0))
        supplied = dict(ctx, arm=0)
        checkpoints = []
        for _ in range(2):
            row = monitor.begin("v", "estimate", {}, scope=scope)
            row.update(status="returned", output=1)
            monitor.invoke("consumer", scope, "use", dict(uses=[row["invocation_id"]], context=supplied, output=1))
            checkpoints.append(row["consumers"][0]["checkpoint"])
        self.assertNotEqual(*checkpoints)

    def test_joint_outputs_are_bound_once_at_the_last_actual_return(self):
        root = work()
        template = dict(goal_id="pair", checker_id="pair", Q="perception", goal_kind="output_quality",
                        checkpoint="subject_output_available", subject_roles=["left", "right"],
                        target_binding="context.target_entity", availability="available", reference_ids=[])
        publish(root / "epochs/epoch.json", dict(contract={}, code="", critic={"effect_checkers": [template], "references": []},
                                                thresholds={}))
        evaluation = dict(version="v", epoch_id="epoch", rows=[])
        ev = identity(evaluation)
        publish(root / "evaluations" / (ev + ".json"), evaluation)
        sites = [dict(version="v", call_site=role, subject_role=role, consumer="combine", evaluation=ev)
                 for role in ("left", "right")]
        event = dict(consumer="combine", uses=["call_1", "call_2"], operations=[], checkpoint="consumer_1", completed=True)
        calls = [dict(version="v", invocation_id=f"call_{n}", call_no=n, call_site=s["call_site"], scope="scope",
                      status="returned", context={"target_entity": "door"}, consumers=[event], inputs={}, output=n)
                 for n, s in enumerate(sites, 1)]
        publish(root / "trace.json", {"tool_call_index": calls})

        def check(mode, code, args):
            self.assertEqual([s["subject_role"] for s in args["inputs"]["subjects"]], ["left", "right"])
            return {"assessment": {"status": "pass", "measurements": {}, "reason": "paired"}}

        service = SimpleNamespace(shared=root, calls=SimpleNamespace(execute=check))
        _, effects = classify(service, {"trace_ref": str(root / "trace.json"), "execution_id": "x"},
                              {"registry": {"sites": sites}})
        effect, = effects
        self.assertEqual((effect["status"], effect["checkpoint_ref"], effect["subjects"]),
                         ("pass", "call_2", ["call_1", "call_2"]))

    def test_door_threshold_includes_fully_closed_aperture_boundary(self):
        import yaml

        root = Path(__file__).resolve().parents[3]
        tasks = yaml.safe_load((root / "configs/benchmark/single_skill_tasks.yaml").read_text())["tasks"]
        thresholds = next(t["thresholds"] for t in tasks if t["task_id"] == "task_12")
        name = "task.door_open_min_deg"
        common = (root / "robolab/tasks/single_skill_tasks/common.py").read_text()
        constants = {n.targets[0].id: n.value for n in ast.parse(common).body
                     if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)}
        limit = ast.literal_eval(constants["REVOLUTE_OPEN_DEG"])
        self.assertEqual(thresholds[name]["value"], limit)
        test = dict(measurement="angle", operator=thresholds[name]["operator"], threshold_ref=name)
        critic = {"readiness": {"mode": "predicates", "coverage_profile_ref": "fixture", "all": [test]}}
        coverage = {"fixture": {"min_cases_per_required_seed": 1, "required_seed_ids": [1]}}
        for angle, expected in [(limit - 0.01, False), (limit, True), (limit + 0.01, True)]:
            self.assertEqual(ready([{"seed": 1, "measurements": {"angle": angle}}], critic, coverage, thresholds), expected)

    def test_declared_native_dependencies_replay_only_same_capture_and_arguments(self):
        root = work()
        service = TaskServices.__new__(TaskServices)
        service.manifest = {"public_api": [{"tool_id": "read@1", "name": "get_object_pose"},
                                           {"tool_id": "act@1", "name": "open_gripper"}]}
        service.pool = SimpleNamespace(artifact=lambda version: {"implementation": {"public_dependencies": ["read@1"]}})
        calls = IsolatedCalls(root / "offline", python=PYTHON)
        context = {"operation": "get_object_pose", "args": ["cabinet door"], "kwargs": {}, "observation": [1., 2., 3.]}
        contract = {"input_schema": {"type": "object"}, "output_schema": {"type": "object"}}
        deps = service.offline_bindings(["inner", "act@1"], context)
        code = "from tool_inner import run as locate\ndef run(inputs): return locate(inputs)\n"
        helper = {"tool_inner.py": "def run(inputs): return {'center':get_object_pose(inputs['target'])}\n"}
        request = dict(inputs={"target": "cabinet door"}, contract=contract, **deps)
        actual = calls.execute("tool", code, request, helper)
        self.assertEqual(restore_public(actual["output"]), {"center": [1., 2., 3.]})
        wrong = calls.execute("tool", code, dict(request, inputs={"target": "door handle"}), helper)
        self.assertEqual(wrong["status"], "input_unavailable")
        action = calls.execute("tool", "def run(inputs): open_gripper(); return {}\n", request, helper)
        self.assertEqual(action["status"], "input_unavailable")

    def test_one_bad_a4_site_does_not_discard_other_valid_programs(self):
        root = work()
        service = TaskServices.__new__(TaskServices)
        service.root, service.outer = root, 1
        service.builder = SimpleNamespace(build=lambda *args: {"program_id": "accepted", "registry": {"sites": []}})
        publish(root / "programs.json", dict(action="submit", programs=[{}, {"program_name": "good"}, {"program_name": "bad"}],
                deployment_manifest="d.json", integration_plan="i.json", coverage_map="c.json"))
        publish(root / "d.json", {"programs": [dict(program_name=x, tool_bindings=[]) for x in ["good", "bad"]]})
        publish(root / "i.json", {"programs": [dict(program_name="good", sites=[]), dict(program_name="bad", sites=[{}])]})
        publish(root / "c.json", dict(selected_candidate_tool_version_ids=[], coverage=[]))
        accepted = service.programs(root, {"v": {}}, {"v": {}}, "base")
        self.assertEqual(list(accepted), ["accepted"])
        self.assertTrue((root / "outer_01/rejected_programs/bad.json").exists())
        self.assertEqual(read_json(root / "outer_01/coverage_receipt.json")["unselected"], ["v"])

    def test_public_geometry_keeps_numeric_fields_in_nested_inputs(self):
        box = {"__ours_type__": "oriented_box", "center": encode(np.ones(3)),
               "R": encode(np.eye(3)), "extent": encode(np.arange(3)), "color": encode(np.zeros(3))}
        context = {"observation": [None, None, None, encode(np.ones((4, 3))), box]}
        with patch.dict("sys.modules", {"open3d": None}):
            obs = restore_public(context)["observation"]
        np.testing.assert_array_equal(obs[4]["R"], np.eye(3))
        np.testing.assert_array_equal(obs[3], np.ones((4, 3)))

    def test_model_stage_audits_optional_reads_without_rejecting_delivery(self):
        root = work() / "ours/tasks/flow"
        stages = Stages(root, {}, 30, None)

        def run(job, *, workspace, **kwargs):
            spec = importlib.util.spec_from_file_location("evidence", workspace / "inputs/read_evidence.py")
            reader = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(reader)
            if "unread" not in workspace.parts:
                reader.read("stage_context.json")
            if "partial" in workspace.parts or "budget" in workspace.parts:
                with (workspace / "inputs/traces/sample.json").open("rb") as stream:
                    stream.read(1)
            elif "whole" in workspace.parts:
                self.assertEqual(len(reader.read("traces/sample.json")), 65536)
            publish(workspace / "outputs/submission/target.json", {"action": "defer", "reason": "fixture"})
            if "budget" in workspace.parts or "outage" in workspace.parts:
                reason = "stage_time_exhausted" if "budget" in workspace.parts else "api_error"
                return {"process_stop_cause": "worker_error", "process_tree_stopped": True,
                        "model_response": {"payload": {"terminal_reason": reason}}}
            return {"process_stop_cause": "returned", "process_tree_stopped": True}

        stages.backend.run = run
        material = {"traces/sample.json": b"x" * 65536}
        for stage in ("unread", "partial", "budget", "whole"):
            with self.subTest(stage=stage):
                archive = stages.run(stage, "A1", {}, material)
                self.assertEqual(read_json(archive / "target.json")["action"], "defer")
                reads = read_json(archive.parent / "terminal.json")["reads"]
                expected = [] if stage == "unread" else ["inputs/stage_context.json"]
                if stage == "whole":
                    expected.append("inputs/traces/sample.json")
                self.assertEqual(reads["read"], expected)
                self.assertEqual(set(reads["unconfirmed"]), set(["inputs/stage_context.json", "inputs/traces/sample.json"]) - set(expected))
        self.assertEqual(read_json(root / "stages/budget/terminal.json")["model_terminal_reason"], "stage_time_exhausted")
        with self.assertRaisesRegex(RuntimeError, "api_error"):
            stages.run("outage", "A1", {}, material)

    def test_explicit_retry_requires_stopped_unknown_and_reuses_success_or_failure(self):
        root = work()
        m = dict.fromkeys(EXECUTION_FIELDS, "fixed") | dict(task_id="door", seed=35, capture_requirements={})
        bundle = {"program_hash": "program"}
        seen = []

        def native(bundle, manifest, attempt, sequence):
            seen.append(sequence)
            return dict(execution_key=execution_key(m), execution_id=str(sequence), task_id="door", seed_id=35,
                        attempt_sequence=sequence, source_program_hash="program", original_execution_manifest=m,
                        trusted_terminal=bool(sequence), terminal_label="F" if sequence else "UNKNOWN",
                        process_tree_stopped=True)

        cache = ExecutionCache(root, run_trial=native, trace_verifier=lambda r: True)
        with self.assertRaisesRegex(RuntimeError, "interrupted native job"):
            cache.ensure(bundle, m, stage_id="dev", outer=0)
        with self.assertRaisesRegex(RuntimeError, "incomplete"):
            cache.ensure(bundle, m, stage_id="dev", outer=0)
        cache.resume = True
        result, _ = cache.ensure(bundle, m, stage_id="dev", outer=0)
        self.assertEqual(result["terminal_label"], "F")
        self.assertEqual(cache.ensure(bundle, m, stage_id="dev", outer=0)[1], [])
        self.assertEqual(seen, [0, 1])

    def test_joint_opening_uses_fixed_frame_and_preserves_decimal_boundary(self):
        import torch
        from robolab.tasks.single_skill_tasks.joint_opening import joint_measurement, multiply, rotate

        # Three cloned rooms have distinct origins and share a rotated cabinet.
        base_pos = torch.tensor([[1., 2., 3.], [4., 5., 6.], [-2., -1., 0.]])
        base_q = torch.tensor([[.5, .5, .5, .5]]).repeat(3, 1)
        axis = [1., 0., 0.]
        ref = dict(fixed="cabinet", opening_axis=axis, closed_quaternion=[1., 0., 0., 0.], revolute=True)
        half = torch.deg2rad(torch.tensor([30., 60., -65.])) / 2
        q = torch.stack((half.cos(), half.sin(), half*0, half*0), -1)
        poses = {"cabinet": (base_pos, base_q), "panel": (base_pos, multiply(base_q, q))}
        world = SimpleNamespace(get_pose=poses.__getitem__)
        angle, _ = joint_measurement(world, "panel", ref)
        self.assertEqual(angle.tolist(), [30., 60., -65.])
        ref.update(revolute=False, moving_anchor=[0., 0., 0.], closed_anchor=[0., 0., 0.])
        offset = torch.tensor([[.06, .4, 0.], [.12, 0., 0.], [-.2, 0., 0.]])
        poses["drawer"] = (base_pos + rotate(base_q, offset), base_q)
        travel, _ = joint_measurement(world, "drawer", ref)
        self.assertEqual(travel.tolist(), [.06, .12, -.2])
        self.assertEqual((travel >= .12).tolist(), [False, True, False])

    def test_opening_reference_is_bound_to_entity_unit_and_checkpoint(self):
        root = work()
        path = root / "index.json"
        sample = {"joint_openings": {"door": dict(value=60., unit="deg", joint="hinge", closed_side="lower")}}
        publish(path, dict(entity_aliases={"cabinet door":"door"}, calls={identity("action"): {"after": sample}}))
        source = {"private_fact_index":str(path), "files":{str(path):sha_file(path)}}
        name = "opening_angle_from_closed"
        spec = dict(profile=name, semantic=name, frame="joint", unit="deg", entity_binding="context.target")
        def value(entity, phase="after", **fields):
            return resolve(spec | fields, {"target":entity}, source, "action", phase)
        self.assertEqual(value("cabinet door")["value"], 60.)
        self.assertFalse(value("door handle")["available"])
        self.assertFalse(value("door", "before")["available"])
        self.assertFalse(value("door", unit="m")["available"])
        self.assertFalse(value("door", profile="opening_distance_from_closed", semantic="opening_distance_from_closed",
                               unit="m")["available"])
        self.assertFalse(value("door", profile="closed_angle_residual", semantic="closed_angle_residual")["available"])

    def test_joint_checker_measures_closure_and_slide_alignment_independently(self):
        import torch
        from robolab.tasks.combo_skill_tasks import evaluation
        from robolab.tasks.single_skill_tasks.joint_opening import joint_geometry

        q = torch.tensor([[1., 0., 0., 0.]], dtype=torch.float64).repeat(3, 1)
        base = torch.zeros(3, 3, dtype=q.dtype)
        pos = torch.tensor([[.18, .019999, 0.], [.18, .02, 0.], [.18, .020001, 0.]], dtype=q.dtype)
        poses = {"base": (base, q), "drawer": (pos, q)}
        world = SimpleNamespace(get_pose=poses.__getitem__)
        ref = dict(fixed="base", opening_axis=[1., 0., 0.], closed_quaternion=q[0].tolist(),
                   closed_anchor=[0.] * 3, moving_anchor=[0.] * 3, revolute=False)
        self.assertEqual(evaluation.joint_open(world, "drawer", "base", ref, .12).tolist(), [True, True, False])
        pos[:, 0] = 0.
        self.assertEqual(evaluation.joint_closed(world, "drawer", "base", ref, .02).tolist(), [True, True, False])
        half = torch.deg2rad(torch.tensor([9., 10., 11.], dtype=q.dtype)) / 2
        poses["door"] = (base, torch.stack((half.cos(), half*0, half.sin(), half*0), -1))
        ref["revolute"] = True
        geometry = joint_geometry(world, "door", ref)
        self.assertEqual(geometry.opening.tolist(), [0.] * 3)
        self.assertEqual(geometry.residual.tolist(), [9., 10., 11.])
        self.assertEqual(evaluation.joint_closed(world, "door", "base", ref, 10.).tolist(), [True, True, False])

    def test_rotation_requires_same_entity_and_step_zero_and_preserves_part_identity(self):
        root = work()
        capture = {"stamp": {"env_id": 0, "episode_step": 4}}
        start = {"stamp": {"env_id": 0, "episode_step": 0}}
        index = dict(calls={identity("capture_1"): {"after": start}, identity("end"): {"after": capture}},
                     entity_aliases={"cabinet door": "door"})
        spec = dict(profile="rotation_since_reset", semantic="rotation_since_reset", frame="world", unit="deg",
                    entity_binding="context.target_entity")

        def evaluate(q, first):
            path = root / (q.replace(" ", "_") + str(first) + ".json")
            start["stamp"]["episode_step"] = first
            publish(path, index)
            source = {"private_fact_index": str(path), "files": {str(path): sha_file(path)}}
            return resolve(spec, {"target_entity": q}, source, "end", "after")

        def pose(path, source, sample, method, entity, **kwargs):
            if entity != "door":
                return None
            angle = np.deg2rad(70 if sample["stamp"]["episode_step"] else 0)
            return dict(frame="world", prim_path="/scene/door",
                        quaternion_xyzw=[0, 0, np.sin(angle/2), np.cos(angle/2)])

        with patch("policies.ours.tool_pool.facts.sample_reading", side_effect=pose):
            self.assertAlmostEqual(evaluate("cabinet door", 0)["value"], 70)
            self.assertFalse(evaluate("door handle", 0)["available"])
            self.assertFalse(evaluate("door", 1)["available"])
