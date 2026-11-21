import unittest
from types import SimpleNamespace
from policies.ours.tool_pool.effects import classify
from policies.ours.tool_pool.execution import ExecutionCache
from policies.ours.tool_pool.native import sha_file
from policies.ours.tool_pool.search import ready
from policies.ours.tool_pool.sandbox import IsolatedCalls
from policies.ours.tool_pool.storage import identity, publish
from test_tool_pool import work, PYTHON, Q


class TestEffectEvidence(unittest.TestCase):
    def test_same_camera_frame_output_and_post_action_ownership(self):
        root = work()
        goals = []

        def checker(name, kind, checkpoint, ref):
            goal = dict(
                goal_id=name,
                checker_id=name,
                goal_kind=kind,
                checkpoint=checkpoint,
                subject_role="proposal",
                Q=Q,
                target_binding="context.target_entity",
                availability="available",
                reference_ids=[ref],
            )
            goals.append(goal)

        checker("center", "output_quality", "subject_output_available", "p")
        checker("grasp", "execution_effect", "after_close", "h")
        checker("released", "execution_effect", "after_open", "h")
        checker("lift", "execution_effect", "after_lift", "h")
        p = dict(
            id="p",
            profile="visible_geometry",
            entity_binding="context.target_entity",
            camera_binding="context.input_camera",
            time_binding="context.input_frame",
            semantic="visible_obb_center",
            frame="world",
            unit="m",
        )
        h = dict(
            id="h",
            profile="held_target",
            semantic="native_target_held",
            entity_binding="context.target_entity",
            frame="robot",
            unit="bool",
        )
        code = """def check_effect(ctx,api):
    ref=api.resolve('p' if ctx.checker_id=='center' else 'h')
    ok=(ctx.subjects[0].output==ref.value) if ctx.checker_id=='center' else ref.value
    return dict(status='pass' if ok else 'fail',measurements={'ok':bool(ok)},reason='same-checkpoint measurement')
"""
        final = dict(epoch_id="epoch", version="v", rows=[])
        publish(root / "evaluations" / (identity(final) + ".json"), final)
        publish(
            root / "epochs/epoch.json",
            dict(contract={}, critic=dict(effect_checkers=goals, references=[p, h]), code=code, thresholds={}),
        )
        service = SimpleNamespace(shared=root, calls=IsolatedCalls(root / "worker", python=PYTHON))
        bundle = {
            "registry": {
                "sites": [
                    dict(
                        call_site="proposal",
                        version="v",
                        subject_role="proposal",
                        consumer="close",
                        evaluation=identity(final),
                    )
                ]
            }
        }
        context = dict(target_entity="cup", arm=0, input_camera="head", input_frame=5)
        calls = [
            dict(
                call_site="proposal",
                version="v",
                scope=1,
                invocation_id="c1",
                status="returned",
                context=context,
                inputs={},
                output=[1, 2, 3],
                consumers=[
                    dict(
                        consumer="close",
                        uses=["c1"],
                        operations=[dict(name="close", capture_id="closed"), dict(name="open", capture_id="opened")],
                        completed=True,
                        checkpoint="k",
                    )
                ],
            )
        ]
        sample = dict(
            visible_geometry={"cup": dict(center=[1, 2, 3], camera="head", frame=5)},
            catalog={"entities": {"cup": "/cup"}},
            native_held_object={"0": "cup"},
            queries=[],
        )
        index = root / "facts/index.json"
        publish(
            index,
            {
                "calls": {
                    identity("c1"): {"after": sample},
                    identity("closed"): {"after": sample},
                    identity("opened"): {"after": dict(sample, native_held_object={"0": None})},
                    identity("k"): {"after": dict(sample, native_held_object={"0": None})},
                }
            },
        )
        for frame in [5, 6]:
            context["input_frame"] = frame
            trace = root / f"trace_{frame}.json"
            publish(
                trace,
                dict(tool_call_index=calls, private_fact_index=str(index), files={str(index): sha_file(index)}),
            )
            record = dict(
                trace_ref=str(trace),
                execution_id="native",
                original_execution_manifest={"capture_requirements": {}},
            )
            _, effects = classify(service, record, bundle)
            self.assertEqual(
                {e["goal_id"]: e["status"] for e in effects},
                {"center": "pass" if frame == 5 else "unknown", "grasp": "pass", "released": "fail", "lift": "unknown"},
            )
            requested = {
                "capture_requirements": {"proposal": [dict(checkpoint="subject_output_available", reference=p)]}
            }
            self.assertEqual(ExecutionCache.missing_new_capture(record, requested), frame == 6)

    def test_ready_requires_all_declared_coverage(self):
        spec = {
            "readiness": dict(
                mode="predicates",
                all=[dict(measurement="e", operator="<=", threshold_ref="d")],
                coverage_profile_ref="profile",
            )
        }
        profile = {"profile": dict(min_cases_per_required_seed=1, required_seed_ids=[1, 2])}
        rows = [dict(seed=1, measurements={"e": 0})]
        self.assertFalse(ready(rows, spec, profile, {"d": {"value": 1}}))
        self.assertTrue(ready(rows + [dict(seed=2, measurements={"e": 1})], spec, profile, {"d": {"value": 1}}))
