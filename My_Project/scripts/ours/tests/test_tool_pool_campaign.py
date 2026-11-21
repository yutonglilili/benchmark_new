"""Exercise development, maintenance and independent selection through the campaign entry."""

from collections import Counter
from pathlib import Path
import threading
import unittest
from unittest.mock import patch
from robolab.benchmark.unified import resolve
from policies.ours.campaign import OursCampaign
from policies.ours.tool_pool.execution import execution_key, EXECUTION_FIELDS
from policies.ours.tool_pool.native import sha_file
from policies.ours.tool_pool.services import TaskServices
from policies.ours.tool_pool.storage import identity, publish, read_json
from test_tool_pool import work, API


class TestCampaign(unittest.TestCase):
    def test_complete_waves_restart_and_sequential_inheritance(self):
        root = work()
        cfg = resolve(
            Path("configs/benchmark/ours24_single_skill_fix_node4.yaml"), "ours", tasks=["task_01", "task_02"]
        )
        order = ["task_02", "task_01"]
        cfg["ours"]["development_task_order"] = order
        cfg["seeds"]["validation"] = [13, 14]
        cfg["seeds"]["evaluation"] = [25]
        phases = Counter()
        stages = Counter()
        lock = threading.Lock()
        fix = root / "fixture.py"
        fix.write_text("# synthetic policy for test\n")
        manifests = {}
        for tid in order:
            manifests[tid] = {k: "fixture" for k in EXECUTION_FIELDS} | dict(
                task_id=tid,
                dev_seeds=list(range(1, 13)),
                public_api=API,
                task_instruction="Use public observation.",
                initial=dict(path=str(fix), sha256=sha_file(fix)),
            )
        source = root / "manifest.json"
        publish(source, {"tasks": manifests})

        class FixtureService(TaskServices):
            def __init__(self, *args):
                super().__init__(*args)
                self.stages.run = self.deliver
                self.cache.run_trial = self.native.run = self.trial

            def deliver(self, stage, role, packet, material):
                stages[role] += 1
                directory = self.root / "deliveries" / stage
                if self.task["task_id"] == order[0]:
                    if self.outer == 1 and role == "A4":
                        publish(directory / "programs.json", [])
                        return directory
                    if self.outer == 2 and role == "A4":
                        assert "programs.json" in packet["previous_delivery_errors"][0]
                    if self.outer == 2 and role == "A5":
                        publish(directory / "pool_update.json", {"action":"propose", "reason":"fixture", "operations":[None]})
                        return directory
                    if self.outer == 3 and role == "A5":
                        assert "operations" in packet["previous_delivery_error"]
                if role == "A1":
                    publish(
                        directory / "target.json",
                        dict(action="defer", reason="no compatible target", maintenance_request_dispositions=[]),
                    )
                elif role == "A4":
                    publish(
                        directory / "programs.json",
                        dict(
                            action="submit",
                            programs=[
                                dict(
                                    program_name="p",
                                    policy_file="p/policy.py",
                                    entry="run_task",
                                    fixtures=["p/f.json"],
                                )
                            ],
                            deployment_manifest="deployment.json",
                            coverage_map="cov.json",
                            integration_plan="sites.json",
                        ),
                    )
                    publish(
                        directory / "deployment.json",
                        dict(
                            pool_snapshot_ref=packet["pool_snapshot_ref"],
                            candidate_bundle_ref=packet["candidate_bundle_ref"],
                            programs=[dict(program_name="p", tool_bindings=[])],
                        ),
                    )
                    publish(directory / "cov.json", {"selected_candidate_tool_version_ids": [], "coverage": []})
                    publish(directory / "sites.json", {"programs": [dict(program_name="p", sites=[])]})
                    publish(directory / "p/f.json", {"obs": {}, "api_results": {}})
                    (directory / "p/policy.py").write_text(
                        f"# submitted in round {self.outer}\ndef local_helper(x): return x\ndef run_task(public,runtime): return local_helper(public.obs)\n"
                    )
                elif role == "A5":
                    refkeys = (
                        "candidate_bundle_ref",
                        "evidence_wave_id",
                        "H_g_post_ref",
                        "execution_stats_report_ref",
                        "base_pool_ref",
                    )
                    publish(
                        directory / "pool_update.json",
                        {k: packet[k] for k in refkeys}
                        | dict(
                            action="propose",
                            reason="Preserve observed pool",
                            operations=[],
                            pending_requests=[],
                        ),
                    )
                else:
                    self.fail("unexpected role " + role)
                return directory

            def trial(self, b, m, d, seq, phase="ours_development"):
                with lock:
                    phases[(self.task["task_id"], phase)] += 1
                key = execution_key(m)
                pid = b["program_id"]
                seed = m["seed"]
                ok = "policy.py" in b["files"]
                if ok and self.task["task_id"] == order[0] and self.outer == 2 and seed == 1:
                    ok = False
                trace = d / "trace.json"
                publish(trace, {"complete": True, "files": {}, "tool_call_index": []})
                return dict(
                    execution_key=key,
                    attempt_sequence=seq,
                    task_id=self.task["task_id"],
                    seed_id=seed,
                    source_program_hash=pid,
                    original_execution_manifest=m,
                    terminal_label="S" if ok else "F",
                    trusted_terminal=True,
                    execution_id=identity([phase, key]),
                    origin="real_execution",
                    progress=float(ok),
                    tool_call_index=[],
                    trace_ref=str(trace),
                    trace_checksum=sha_file(trace),
                    native_trial=dict(
                        instance_id=seed,
                        status="complete",
                        task_completed=ok,
                        reward=float(ok),
                        execution_success=True,
                        execution_wall_seconds=1,
                    ),
                )

        with patch("policies.ours.campaign.verify_task_manifest"):
            for _ in range(2):
                campaign = OursCampaign(cfg, root / "experiment", task_manifests=source, services_type=FixtureService)
                rc = campaign.run()
                if rc:
                    errors = [read_json(f) for f in (root / "experiment/tasks").glob("*/interruption.json")]
                    self.fail(str(errors))
        self.assertEqual(stages, {"A1": 20, "A4": 4, "A5": 3})
        for tid in order:
            self.assertEqual(phases[tid, "ours_development"], 36 if tid == order[0] else 24)
            self.assertEqual(phases[tid, "ours_validation"], 4)
            self.assertEqual(phases[tid, "ours_heldout"], 1)
            report = read_json(root / "experiment/tasks" / tid / "final/report.json")
            self.assertEqual(report["evaluation"]["winner"], report["final"])
        first = root / "experiment/tasks" / order[0]
        failed_build = read_json(first / "outer_01/outer_receipt.json")
        self.assertEqual((failed_build["wave"], failed_build["stop"], failed_build["reason"]), (None, False, "PROGRAM_BUILD_BLOCKED"))
        failed_update = read_json(first / "outer_02/outer_receipt.json")
        self.assertEqual(failed_update["reason"], "MAINTENANCE_FAILED")
        self.assertEqual(failed_update["before"], failed_update["after"])
        self.assertTrue(failed_update["wave"])
        self.assertEqual(read_json(first / "outer_03/outer_receipt.json")["reason"], "PUBLISHED")
        second = root / "experiment/tasks" / order[1]
        self.assertEqual(read_json(first / "pool_end.json"), read_json(second / "pool_start.json"))
        self.assertNotEqual(read_json(first / "pool_end.json"), read_json(first / "pool_start.json"))
