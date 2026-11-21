"""V2.2 protocol checks with real isolated tool, critic, fixture and policy interpreters."""

import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from uuid import uuid4

from policies.ours.tool_pool.agent import DeliveryError
from policies.ours.tool_pool.builder import Builder
from policies.ours.tool_pool.config import DEFAULTS, DIRECTIONS
from policies.ours.tool_pool.execution import bundle_execution_manifest, EXECUTION_FIELDS, execution_key
from policies.ours.tool_pool.monitor import Monitor
from policies.ours.tool_pool.pool import Pool
from policies.ours.tool_pool.records import allocate, history, rng_for, statistics
from policies.ours.tool_pool.robot_job import prepare_program
from policies.ours.tool_pool.sandbox import IsolatedCalls
from policies.ours.tool_pool.search import Direction
from policies.ours.tool_pool.storage import identity, publish, read_json
from robolab.benchmark.read_receipts import ReadReceipts

PYTHON = "/home/lyt/miniconda3/envs/lyt_isaac50/bin/python"
ROOT = Path(os.environ.get("OURS_TEST_OUTPUT", "/data-training/lyt/outputs/ours_tool_pool_protocol_checks"))
API = [dict(tool_id="lift2.move@1", name="move")]
Q = DIRECTIONS[0]
GOAL = dict(
    goal_id="located",
    Q=Q,
    goal_kind="output_quality",
    subject_role="center",
    target_binding="context.target_entity",
    checkpoint="subject_output_available",
)
CHECK = dict(GOAL, checker_id="loc.v1", consumer_contract_id="use.v1", availability="available", reference_ids=[])
SCHEMA = {
    "type": "object",
    "required": ["x"],
    "additionalProperties": False,
    "properties": {"x": {"type": "number"}},
}
CONTRACT = dict(
    primary_Q=Q,
    Q=[Q],
    tool_key="location",
    objective="locate",
    local_goals=[GOAL],
    primary_goal_ids=["located"],
    consumer_contract=dict(consumer_contract_id="use.v1"),
    input_schema=SCHEMA,
    output_schema=SCHEMA,
)
PREPARE = "def prepare_inputs(ctx): return {'x':ctx['x']}\n"
CODE = "def run(inputs): return {'x':inputs['x']}\n"
CRITIC = """def evaluate(out,case,reference_api):
    return {'measurements':{'x':out['x']},'score':float(out['x']==case.inputs['x'])}
def check_effect(effect,reference_api):
    return {'measurements':{},'status':'pass','reason':'fixture'}
"""


def work():
    path = ROOT / uuid4().hex
    path.mkdir(parents=True)
    return path


def proposal(root, version):
    program = {
        "program_name": "p",
        "policy_file": "p/policy.py",
        "entry": "run_task",
        "fixtures": ["p/fixture.json"],
    }
    bindings = [
        dict(
            binding_id="b",
            tool_version_id=version,
            tool_artifact_ref=version,
            evaluation_epoch_id="epoch",
            final_evaluation_ref="view",
        )
    ]
    site = dict(
        call_site="estimate",
        binding_id="b",
        subject_role="center",
        scope_key="attempt",
        consumer="p.policy.consume",
        consumer_contract_id="use.v1",
        goal_bindings=[
            dict(
                goal_id="located",
                checker_id="loc.v1",
                target_binding=GOAL["target_binding"],
                checkpoint=GOAL["checkpoint"],
            )
        ],
    )
    publish(root / "p/fixture.json", {"obs": {"x": 3, "target_entity": "fixture"}, "api_results": {"move": [7]}})
    code = f"""def consume(public,output,context):
    return public.move(output['x'])
def run_task(public,runtime):
    ctx=public.obs
    with runtime.effect_scope('attempt',ctx) as scope:
        inputs=runtime.prepare_inputs({version!r},ctx)
        value,ref=runtime.call_tool({version!r},inputs,'estimate',scope)
        assert runtime.consume('p.policy.consume',value,ctx,[ref],scope)==7
"""
    (root / "p/policy.py").write_text(code)
    return program, bindings, [site]


class ProtocolTests(unittest.TestCase):
    def test_budgets_history_joint_and_zero(self):
        def trace(i, label):
            call = dict(invocation_id="i", version="one", status="returned")
            effect = dict(
                Q=Q,
                subjects=["i"],
                status=label,
                checker_id="g",
                contract_hash="h",
                goal_id="g",
                reason="measured",
                measurements={},
            )
            return dict(
                execution_id=str(i),
                task_id="t",
                seed=i % 12,
                task_outcome="success",
                program_id="p",
                calls=[call],
                effects=[effect],
            )

        for fail, cap in ((1, 1), (2, 3), (3, 5)):
            rows = [trace(i, "fail" if i < fail else "pass") for i in range(10)]
            wave = dict(rows=rows, fresh=rows)
            self.assertEqual(
                allocate(wave, list(range(12)), DEFAULTS["direction_round_allocation"])[Q]["inner_cap"], cap
            )
        rows = [trace(i, "pass") for i in range(100)]
        rows[0]["effects"][0].update(subjects=["i", "j"], status="fail")
        rows[0]["calls"].append(dict(invocation_id="j", version="two", status="returned"))
        wave = dict(rows=rows, fresh=rows)
        stats = statistics([wave, wave], {"new"})
        self.assertEqual(stats["new"]["display_success_rate"], 0)
        self.assertEqual(stats["new"]["status"], "not_observed")
        self.assertEqual(stats["two"]["status"], "jointly_observed")
        self.assertEqual(stats["one"]["attempted"], 100)
        self.assertEqual(len(history([wave], Q, rng_for(0))["traces"]), 36)

    def test_atomic_pool(self):
        root = work()
        pool = Pool(root, API)
        version = pool.store_tool(dict(contract=CONTRACT, code=CODE, prepare=PREPARE, public_dependencies=[]),
                                  {"subclass_id": "perception/proposed"})
        publish(root / "patch.json", {})
        add = dict(
            op_id="a",
            op="add",
            tool_version_id=version,
            card_patch_ref="patch.json",
            evidence_refs=["stats"],
            reason="unobserved",
        )
        base = dict(
            base_pool_ref=pool.initial,
            evidence_wave_id="wave",
            reason="test",
            action="propose",
            operations=[add],
            pending_requests=[],
        )
        view = dict(version=version, epoch_id="epoch", rows=[{"case_id": "case"}])
        publish(root / "evaluations" / (identity(view) + ".json"), view)
        publish(root / "epochs/epoch.json", {})
        proposed = {version: {"evaluation": identity(view), "epoch_id": "epoch"}}
        accepted = pool.load(pool.transaction(pool.initial, proposed, base, root, "wave", "stats", {}))
        self.assertIsNone(accepted["tools"][version]["card"].get("subclass_id"))
        self.assertEqual(pool.artifact(version)["card"]["subclass_id"], "perception/proposed")
        publish(root / "explicit.json", {"subclass_id": "perception/unregistered"})
        with self.assertRaisesRegex(DeliveryError, "unknown subclass"):
            pool.transaction(pool.initial, proposed, dict(base, operations=[dict(add, card_patch_ref="explicit.json")]),
                             root, "wave", "stats", {})
        named = dict(base, operations=[dict(add, tool_version_id="candidate_01", evidence_refs=["result_01"])])
        authorized = dict(selections={"candidate_01": version}, history_evidence_names={"result_01": "observed"})
        self.assertIn(version, pool.load(pool.transaction(
            pool.initial, proposed, named, root, "wave", "stats", {}, evidence={"observed"}, **authorized
        ))["tools"])
        with self.assertRaisesRegex(DeliveryError, "unavailable maintenance evidence"):
            pool.transaction(pool.initial, proposed, named, root, "wave", "stats", {}, **authorized)
        base["operations"].append(
            dict(op_id="b", op="retire", tool_version_id=API[0]["tool_id"], reason="x", evidence_refs=["stats"])
        )
        with self.assertRaises(DeliveryError):
            pool.transaction(pool.initial, proposed, base, root, "wave", "stats", {})
        self.assertNotIn(version, pool.load(pool.initial)["tools"])

    def test_smoke_rejects_an_executed_consumer_that_ignores_the_argument(self):
        from policies.ours.tool_pool.runtime_public import smoke_consumer, consumer_input

        def consume(public, output, context):
            if context["use"]:
                return sum(output)
            return 0

        values = consumer_input([1, 2])
        self.assertEqual(smoke_consumer(consume, None, values, {"use": True}), 3)
        with self.assertRaisesRegex(ValueError, "discarded"):
            smoke_consumer(consume, None, values, {"use": False})

    def test_fix_local_dependencies_and_private_registry(self):
        from policies.ours.tool_pool.manifest import frozen_fix

        root = work()
        modules = root / "workspace/outputs"
        modules.mkdir(parents=True)
        entry = root / "fix.py"
        entry.write_text("from helpers import read_value")
        (modules / "helpers.py").write_text("from sub.value import read_value")
        (modules / "sub").mkdir()
        (modules / "sub/__init__.py").write_text("")
        (modules / "sub/value.py").write_text("def read_value(): return 3")
        publish(
            root / "fix.py.context.json", dict(working_directory=str(modules.parent), import_directory=str(modules))
        )
        info = frozen_fix(entry)
        self.assertEqual(set(info["public_files"]), {"helpers.py", "sub/__init__.py", "sub/value.py"})
        b = Builder(root, None, {"initial": info, "dependency_lock_hash": "locked", "public_api": []}, None)
        bundle = b.verify(b.initial())
        self.assertFalse(
            Path(bundle["files"]["registry.json"]).is_relative_to(Path(bundle["code"]).parent / "workspace")
        )
        with self.assertRaises(ValueError):
            b.verify(dict(bundle, registry={"sites": []}))
        (modules / "sub/value.py").write_text("def read_value(): return 4")
        with self.assertRaisesRegex(ValueError, "dependency changed"):
            b.initial()

    def test_stage_read_receipt(self):
        root = work()
        publish(root / "one.json", 1)
        publish(root / "two.json", 2)
        t = ReadReceipts(root, ["one.json", "two.json"])
        read_json(root / "two.json")
        self.assertEqual(t.finish(), {"read": ["two.json"], "missing": ["one.json"]})

    def test_revision_and_errors_use_original_budget(self):
        root = work()
        pool = Pool(root / "library", [])
        calls = IsolatedCalls(root / "offline", python=PYTHON)
        stage_names = []
        readiness = {"mode": "unavailable"}

        def run(stage, role, packet, material):
            d = root / stage
            d.mkdir(parents=True)
            stage_names.append(stage.split("/")[-1])
            if role == "A1":
                publish(
                    d / "target.json",
                    dict(
                        CONTRACT,
                        action="define",
                        target_id="t",
                        direction_id="outer_01/" + Q,
                        public_dependencies=[],
                        input_schema="s.json",
                        output_schema="s.json",
                        source_tool_version_ids=[],
                        fixtures=["fixture.json"],
                        evidence_ids=[],
                    ),
                )
                publish(d / "s.json", SCHEMA)
                publish(d / "fixture.json", {"x": 1})
                (d / "prepare_inputs.py").write_text(PREPARE)
            elif role == "A2":
                publish(
                    d / "critic.json",
                    dict(
                        action="ready",
                        target_id="t",
                        critic_file="critic.py",
                        readiness=readiness,
                        measurements=[dict(id="x", atom="equal")],
                        references=[],
                        parameters={},
                        effect_checkers=[CHECK],
                        calibration_pairs=[
                            dict(
                                public_case_ref=packet["preview"][0]["case_id"],
                                better_output={"x": 1},
                                worse_output={"x": 0},
                                expected_relation=">",
                                reason="exact value",
                            )
                        ],
                    ),
                )
                (d / "critic.py").write_text(CRITIC + ("\n# revised\n" if "request" in packet else ""))
            elif packet["inner"] == 4:
                (d / "submit.json").write_text("not json")
            elif packet["inner"] == 3 and packet["allow_revision_request"]:
                publish(
                    d / "submit.json",
                    dict(
                        action="request_critic_revision",
                        target_id="t",
                        epoch_id=packet["epoch_id"],
                        reason="review prior output",
                        evidence_ids=[packet["current_feedback"]["diagnostics"][0]["result_id"]],
                    ),
                )
            else:
                if packet["inner"] == 5:
                    self.assertIn("submit.json", packet["previous_delivery_error"])
                publish(d / "submit.json", dict(action="propose", target_id="t", candidates=["c"]))
                publish(
                    d / "c/candidate.json",
                    dict(
                        target_id="t",
                        Q=[Q],
                        entry="run",
                        tool_file="tool.py",
                        card_file="tool_card.json",
                        public_dependencies=[],
                    ),
                )
                publish(d / "c/tool_card.json", {})
                (d / "c/tool.py").write_text(
                    CODE if packet["inner"] != 2 else "def run(inputs): raise ValueError('unavailable')\n"
                )
            return d

        svc = SimpleNamespace(
            seed=3,
            root=root,
            shared=root / "library",
            calls=calls,
            pool=pool,
            formal=pool.load(pool.initial),
            stages=SimpleNamespace(run=run),
            coverage={},
            thresholds={},
            dependency_files=lambda deps: {},
        )
        c = dict(
            context={"x": 1},
            seed=1,
            capture_id="capture_1",
            source={},
            execution_id="e",
            outcome="failure",
            program="p",
        )
        direction = Direction(svc, 1, Q, 5, {}, {}, [c], {})
        candidates = direction.run()
        self.assertEqual(len(candidates), 1)
        self.assertEqual(
            stage_names,
            [
                "target",
                "critic",
                "inner_01",
                "inner_02",
                "inner_03",
                "inner_03_critic",
                "inner_03_revised",
                "inner_04",
                "inner_05",
            ],
        )
        self.assertEqual(len(list((svc.shared / "epochs").glob("*.json"))), 2)
        invalid = read_json(direction.root / "inner_04/receipt.json")
        self.assertEqual((invalid["inner_used"], invalid["status"]), (4, "invalid_delivery"))
        self.assertEqual(read_json(direction.root / "search_exit.json")["inner_used"], 5)
        self.assertEqual(len(direction.outputs), 2)
        row = next(iter(candidates.values()))
        self.assertEqual(row["epoch_id"], direction.epoch)
        self.assertTrue(any(r.get("error_domain") == "tool" for rows in direction.result_rows.values() for r in rows))

        # A different direction run reaches READY on its first completed round.
        # The controller must return its sealed candidate without a revision call.
        root = work()
        svc.root = root
        stage_names.clear()
        readiness = dict(mode="predicates", coverage_profile_ref="single",
                         all=[dict(measurement="x", operator=">=", threshold_ref="minimum")])
        svc.coverage = {"single": {"min_cases_per_required_seed": 1, "required_seed_ids": [1]}}
        svc.thresholds = {"minimum": {"value": 0}}
        early = Direction(svc, 1, Q, 5, {}, {}, [c], {})
        self.assertEqual(len(early.run()), 1)
        self.assertEqual(stage_names, ["target", "critic", "inner_01"])
        self.assertEqual(read_json(early.root / "search_exit.json")["stop_reason"], "READY")

    def test_sealed_native_program_path(self):
        from robolab.benchmark.policy_execution import PolicyProcess
        from robolab.benchmark.storage import prepare_storage, storage_environment

        root = work()
        os.environ.update(prepare_storage(dict(os.environ) | storage_environment(root)))
        pool = Pool(root / "library", API)
        v = pool.store_tool(dict(code=CODE, prepare=PREPARE, contract=CONTRACT, public_dependencies=[]), {})
        builder = Builder(
            root,
            pool,
            {"dependency_lock_hash": "lock", "public_api": API},
            IsolatedCalls(root / "offline", python=PYTHON),
        )
        p, bindings, sites = proposal(root / "submission", v)
        bundle = builder.build(
            root / "submission",
            p,
            bindings,
            sites,
            {v: dict(epoch_id="epoch", evaluation="view", checkers=[CHECK])},
        )
        self.assertEqual(len(pool.load(pool.initial)["tools"]), 1)
        physical = bundle_execution_manifest(bundle, {k: "original" for k in EXECUTION_FIELDS}, 1)
        self.assertTrue(execution_key(physical))
        for run in ["first", "second"]:
            code, workspace, tmp, name = prepare_program(bundle, root / run, identity(run))
            env = SimpleNamespace(
                execution_directory=tmp / name,
                import_directory=Path(bundle["files"]["runtime.py"]).parent,
                execution_task_tmp=tmp,
                _check_policy_execution=lambda: None,
            )
            monitor = Monitor(root / run, bundle, lambda *args: None)
            process = PolicyProcess(env.execution_directory, env.import_directory, task_tmp=tmp)
            try:
                obs = {"x": 3, "target_entity": "fixture"}
                received = []

                def move(x):
                    received.append(x)
                    return 7

                functions = monitor.bind({"move": move}, obs, env)
                result = process.execute(code.read_text(), obs, {}, functions, lambda: None, {})
                self.assertTrue(result["ok"], result)
                self.assertEqual(received, [3])
            finally:
                process.close()
                monitor.finish()
            rows = read_json(root / run / "monitor.json")["calls"]
            self.assertEqual([r["version"] for r in rows], [v, API[0]["tool_id"]])
            self.assertEqual([op["name"] for op in rows[0]["consumers"][0]["operations"]], ["move"])
        self.assertEqual(Builder.verify(bundle)["program_id"], bundle["program_id"])


if __name__ == "__main__":
    unittest.main()
