"""CPU coverage of the publication barrier and the next batch's A5 inputs."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from policies.ours.campaign import OursCampaign
from policies.ours.tool_pool.batch import MERGE_POLICY, merge_snapshots
from policies.ours.tool_pool.config import PROTOCOL
from policies.ours.tool_pool.pool import Pool
from policies.ours.tool_pool.scripted_stage import read_bundle
from policies.ours.tool_pool.scripted_workflow import initial_brief
from policies.ours.tool_pool.services import TaskServices
from policies.ours.tool_pool.storage import identity, publish, read_json
from policies.ours.tool_pool.views import task_packet


class BatchPoolTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.registry = [dict(tool_id="public")]
        self.pool = Pool(self.root, self.registry)
        self.base = self.pool.load(self.pool.initial)
        self.base["tools"]["old"] = dict(locked=False, card={"method": "original"}, evaluation="original")

    def branch(self, name):
        return Pool(self.root, self.registry, branch=self.root / name)

    def test_parallel_duplicate_implementations_keep_both_evaluations_and_cards(self):
        branches = {}
        for tid in ("task_02", "task_01"):
            pool = self.branch(tid)
            v = pool.store_tool({"code": "same"}, {"method": tid})
            proposal = dict(add=["new"], remove=[], notes={"old": tid}, groups={"old": tid})
            ref = pool.transaction(pool.seal(self.base), {v: {"evaluation": tid}}, proposal, tid, "stats",
                                   selections={"new": v})
            branches[tid] = pool.load(ref)
        merged, conflicts = merge_snapshots(self.base, branches)
        again = merge_snapshots(self.base, dict(reversed(list(branches.items()))))
        self.assertEqual((merged, conflicts), again)
        self.assertNotIn("branch_retirements", merged)
        self.assertEqual(merged["tools"][v]["evaluation"], "task_01")
        for tid in branches:
            self.assertEqual(merged["contributions"][v][tid]["card"]["method"], tid)
            self.assertEqual(merged["contributions"][v][tid]["evaluation"], tid)
            self.assertIn(tid, merged["tools"]["old"]["card"]["experience"])
        self.assertEqual(conflicts[0]["reason"], "incompatible_groups")
        self.assertNotIn("experience", self.base["tools"]["old"]["card"])

    def test_unanimity_includes_noop_and_early_stop(self):
        removed = deepcopy(self.base)
        del removed["tools"]["old"]
        merged, conflicts = merge_snapshots(self.base, {"a": removed, "b": self.base})
        self.assertIn("old", merged["tools"])
        self.assertEqual(conflicts[0]["retained_by"], ["b"])
        merged, conflicts = merge_snapshots(self.base, {"a": removed, "b": removed})
        self.assertNotIn("old", merged["tools"])
        self.assertFalse(conflicts)
        del removed["tools"]["public"]
        with self.assertRaisesRegex(RuntimeError, "initial API"):
            merge_snapshots(self.base, {"a": self.base, "b": removed})

    def test_replacement_chains_and_stale_lineage(self):
        def replace(name, steps):
            pool = self.branch(name)
            ref, old = pool.seal(self.base), "old"
            for step in steps:
                new = pool.store_tool({"code": step}, {"method": step})
                ref = pool.transaction(ref, {new: {"evaluation": step}},
                                       dict(add=[], remove=[], replace=[dict(old=[old], new=[new])]),
                                       step, "stats", selections={})
                old = new
            return pool.load(ref), old

        a, v = replace("a", ["intermediate", "final"])
        b, other = replace("b", ["different"])
        merged, conflicts = merge_snapshots(self.base, {"a": a, "b": b})
        self.assertTrue({"old", v, other} <= merged["tools"].keys())
        self.assertEqual(conflicts[0]["retired_by"], {"a": [v], "b": [other]})
        c, _ = replace("c", ["final"])
        agreed, conflicts = merge_snapshots(self.base, {"a": a, "c": c})
        self.assertNotIn("old", agreed["tools"])
        self.assertIn(v, agreed["tools"])
        self.assertFalse(conflicts)
        # Existing replacement lineage must not turn a later removal into a replacement.
        pool = self.branch("later")
        ref = pool.transaction(pool.seal(merged), {}, dict(add=[], remove=["old"]), "wave", "stats", selections={})
        _, conflicts = merge_snapshots(merged, {"d": pool.load(ref), "e": merged})
        self.assertEqual(conflicts[0]["retired_by"], {"d": []})

    def test_inherited_cards_and_scoped_reads(self):
        pool = self.branch("later")
        contract = dict(primary_goal_ids=[], description="details" * 500)
        impl = dict(contract=contract, public_dependencies=[])
        inherited = self.branch("prior").store_tool(impl, {"method": "original draft"})
        candidate = pool.store_tool(dict(impl, code="different"), {"method": "new draft"})
        service = TaskServices.__new__(TaskServices)
        service.pool, service.prior_waves = pool, []
        tool = dict(locked=False, card={"method": "published", "experience": "prior note"})
        service.formal = {"tools": {inherited: tool}}
        candidates = {candidate: {"selection_name": "trial", "locked": False}}
        waves = [{"rows": []}]
        history = service.stats(waves, candidates)
        history["retired"] = {"runtime": {"attempted": 4}}
        with patch.object(service, "offered_tools", return_value={inherited: tool}):
            rows = service.maintenance_evidence(waves, candidates, history=history)
        self.assertEqual(len(rows), 2)
        by_id = {row["version"]: row for row in rows}
        self.assertEqual(by_id[inherited]["card_judgment"], tool["card"])
        self.assertEqual(by_id[candidate]["card_judgment"]["method"], "new draft")
        self.assertTrue(all(row["alias"] for row in rows))
        # Even a large pool must allow a complete read of just one version.
        for i in range(94):
            rows.append(dict(by_id[inherited], version=identity(i), alias=f"other_{i}"))
        packet = task_packet("test", "A5", dict(maintenance_evidence=rows, pool_notes={inherited: "prior note"}),
                             dict(execution_stats=history), {})
        inputs = self.root / "inputs"
        publish(inputs / "task_packet.json", packet)
        brief = json.loads(initial_brief(self.root, {"role": "A5"}))
        summary = {r["version"]: r for r in brief["facts"]["maintenance_evidence"]}
        self.assertEqual(len(summary), 96)
        self.assertNotIn("contract", summary[inherited])
        self.assertNotIn("deduplicated_history", summary[inherited])
        self.assertEqual(summary[candidate]["current_wave"]["runtime"]["attempted"], 0)
        query = dict(sections=["maintenance_evidence"], fields=[inherited])
        response = read_bundle(inputs, {"one": query}, ["one"], max_bytes=120000)
        self.assertEqual(response["resources"]["one"]["sections"]["maintenance_evidence"],
                         {inherited: by_id[inherited]})
        notes = dict(sections=["pool_notes"], fields=[inherited])
        result = read_bundle(inputs, {"notes": notes}, ["notes"])
        self.assertIn("Historical", result["resources"]["notes"]["sections"]["pool_notes"]["scope"])
        self.assertIn("retired", packet["facts"]["execution_stats"]["value"])


class CampaignBarrierTests(unittest.TestCase):
    def test_four_task_preset_checks_gpu_group_count(self):
        from robolab.benchmark.unified import ROOT, resolve, worker_gpu_ids

        path = ROOT / "configs/benchmark/ours24_scripted_4x4.yaml"
        with self.assertRaisesRegex(ValueError, "4 distinct GPU groups"):
            resolve(path, "ours", gpus=[[1], [4], [6, 7]])
        config = resolve(path, "ours", gpus=[[1], [4], [5, 6], [7]])
        self.assertEqual(len(config["selected_tasks"]), 24)
        self.assertEqual(worker_gpu_ids(config["runtime"], [5, 6]), [5, 5, 6, 6])
        method = config["ours"]
        self.assertEqual((method["task_batch_size"], method["max_outer_rounds"], method["max_inner_rounds"]),
                         (4, 5, 3))

    def test_resume_only_interrupted_branch_without_partial_publication(self):
        tasks = [dict(task_id=f"task_{i:02d}") for i in range(1, 9)]
        config = dict(selected_tasks=tasks, runtime=dict(gpu_groups=[[1], [4], [5, 6], [7]], workers_per_task=4),
                      ours=dict(protocol_id=PROTOCOL, development_task_order=[], task_batch_size=4, pool_scope_id="test"))
        gate = threading.Barrier(4, timeout=10)
        calls = []

        def service(config, task, root, manifest, pool, shared, gpus, cancelled):
            return SimpleNamespace(root=root, pool=pool, cache=SimpleNamespace(), gpus=gpus)

        def develop(s, start):
            tid = s.root.name
            calls.append(tid)
            first = tid <= "task_04"
            self.assertEqual(len(s.prior_waves), 0 if first else 4)
            self.assertEqual(len(s.gpus), 4)
            self.assertEqual(len(s.pool.load(start)["tools"]), 0 if first else 4)
            publish(s.root / "wave_00.json", dict(task=tid, rows=[]))
            version = s.pool.store_tool({"task": tid, "contract": {"primary_goal_ids": []}}, {"method": tid})
            ref = s.pool.transaction(start, {version: {"evaluation": tid}}, dict(add=[version], remove=[]),
                                     tid, "stats", selections={})
            if first and s.cache.resume:
                self.assertEqual(tid, "task_02")
                self.assertEqual(s.gpus, [4] * 4)
            else:
                gate.wait()
            self.assertEqual(len(s.pool.load(ref)["tools"]), 1 if first else 5)
            if tid == "task_02" and not s.cache.resume:
                raise RuntimeError("simulated interruption")
            report = dict(status="complete", freeze={"pool": ref})
            return publish(s.root / "final/report.json", report), ref

        with tempfile.TemporaryDirectory() as tmp, patch("policies.ours.campaign.experiment_root", Path), \
                patch("policies.ours.campaign.public_tool_catalog", return_value=[]), \
                patch.object(OursCampaign, "_manifest", return_value={}), \
                patch("policies.ours.campaign.run_task", develop):
            root = Path(tmp)
            library = root / "library"
            batch = library / "batches/batch_01"
            second = library / "batches/batch_02"
            self.assertEqual(OursCampaign(config, root, fix_source=root, services_type=service).run(), 1)
            self.assertFalse((batch / "merge.json").exists())
            self.assertFalse(second.exists())
            calls.clear()
            self.assertEqual(OursCampaign(config, root, fix_source=root, services_type=service, resume=True).run(), 0)
            self.assertEqual(sorted(calls), ["task_02", "task_05", "task_06", "task_07", "task_08"])
            calls.clear()
            with patch("policies.ours.campaign.merge_snapshots", side_effect=AssertionError("already merged")):
                self.assertEqual(OursCampaign(config, root, fix_source=root, services_type=service, resume=True).run(), 0)
            self.assertEqual(calls, [])
            self.assertEqual(read_json(library / "campaign.json")["merge_policy"], MERGE_POLICY)
            after = read_json(batch / "merge.json")["after"]
            self.assertEqual(read_json(second / "start.json")["pool"], after)
            self.assertEqual(len(Pool(library, []).load(read_json(second / "merge.json")["after"])["tools"]), 8)
