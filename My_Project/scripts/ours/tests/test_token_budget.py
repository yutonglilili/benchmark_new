import copy
import csv
import json
from pathlib import Path
import tempfile
import unittest

from scripts.ours.experiments.token_budget import audit_baseline, make_report


def config():
    return dict(target_multiples=[2, 3], minimum_observations_per_role=2, minimum_independent_repeats_per_role=2,
        current_version=dict(code_revision="frozen-revision", configuration_id="R128", input_cohort_id="frozen-samples"),
        budget_shares=dict(A1=.10, A2=.30, A3=.30, A4=.15, A5=.05, repair_reserve=.10),
        scenarios=[dict(task="task_12", name="reviewed", role_calls=dict(A1=1, A2=2, A3=3, A4=1, A5=1))])


def baseline():
    return dict(usage_complete=True, tasks={"task_12": dict(fix_total=100, evo_total=50, full_total=150)})


def observations():
    records = []
    for role in ("A1", "A2", "A3", "A4", "A5"):
        for repeat in (1, 2):
            records.append(dict(id=role + str(repeat), task="task_12", role=role,
                run_id="run-" + str(repeat), repeat_id="repeat-" + str(repeat),
                input_tokens=4, output_tokens=1, total_tokens=5, cached_input_tokens=3,
                reasoning_output_tokens=1, usage_complete=True, all_attempts_included=True,
                compaction_metering_complete=True, delivery="accepted", independent_quality_passed=True))
    return dict(compatible_with_evaluated_code=True, observed_version=copy.deepcopy(config()["current_version"]), records=records)


class TokenBudget(unittest.TestCase):
    def report(self, cfg=None, obs=None, ref=None):
        return make_report(cfg or config(), obs or observations(), ref or baseline())["scenarios"]

    def test_shared_fix_budget_subtracts_same_old_cost_once(self):
        full, evo = self.report()
        self.assertEqual(full["preferred_total_tokens"], 300)
        self.assertEqual(full["preferred_evolution_budget_tokens"], 200)
        self.assertEqual(full["ceiling_evolution_budget_tokens"], 350)
        self.assertEqual(evo["preferred_evolution_budget_tokens"], 100)
        self.assertEqual(full["mean_projection"]["total_tokens"], 140)
        self.assertTrue(full["qualified_for_full_test"])

    def test_candidate_count_is_not_an_agent_stage_multiplier(self):
        cfg = config()
        cfg["candidate_count_per_a3"] = 3
        first = self.report(cfg)
        cfg["candidate_count_per_a3"] = 99
        self.assertEqual(first, self.report(cfg))
        self.assertEqual(first[0]["roles"]["A3"]["calls"], 3)

    def test_cache_reasoning_and_compaction_not_added_twice(self):
        obs = observations()
        for row in obs["records"]:
            row.update(compactions=1, compaction_input_tokens=2, compaction_output_tokens=1)
        self.assertEqual(self.report(obs=obs)[0]["mean_projection"]["total_tokens"], 140)

    def test_failed_stage_is_charged_and_prevents_quality_pass(self):
        obs = observations()
        obs["records"][2].update(delivery="rejected", input_tokens=40, output_tokens=10, total_tokens=50, job_count=2)
        row = self.report(obs=obs)[0]
        self.assertEqual(row["roles"]["A2"]["mean_stage_tokens"], 27.5)
        self.assertEqual(row["roles"]["A2"]["charged_failed_or_repaired_stages"], 1)
        self.assertFalse(row["qualified_for_full_test"])

    def test_missing_role_is_unknown_not_zero_or_allocated_observation(self):
        obs = observations()
        obs["records"] = [r for r in obs["records"] if r["role"] != "A4"]
        row = self.report(obs=obs)[0]
        self.assertIsNone(row["roles"]["A4"]["mean_stage_tokens"])
        self.assertIsNone(row["mean_projection"]["total_tokens"])
        self.assertEqual(row["mean_projection"]["known_projected_lower_bound_tokens"], 135)
        self.assertEqual(row["mean_projection"]["budget_status"], "unknown")
        self.assertFalse(row["qualified_for_full_test"])

    def test_missing_usage_or_compaction_receipt_invalidates_numeric_pass(self):
        for update in (dict(usage_complete=False), dict(compaction_metering_complete=False), dict(input_tokens=None, total_tokens=None)):
            with self.subTest(update=update):
                obs = observations()
                obs["records"][2].update(update)
                row = self.report(obs=obs)[0]
                self.assertIsNone(row["roles"]["A2"]["mean_stage_tokens"])
                self.assertIsNone(row["mean_projection"]["total_tokens"])
                self.assertFalse(row["qualified_for_full_test"])

    def test_partial_input_or_output_remains_in_known_lower_bound(self):
        for input_tokens, output_tokens in ((4, None), (None, 1)):
            obs = observations()
            obs["records"][2].update(input_tokens=input_tokens, output_tokens=output_tokens, total_tokens=None)
            row = self.report(obs=obs)[0]
            self.assertIsNone(row["roles"]["A2"]["mean_stage_tokens"])
            self.assertEqual(row["roles"]["A2"]["known_mean_stage_lower_bound"], ((input_tokens or 0) + (output_tokens or 0) + 5) / 2)
            self.assertEqual(row["mean_projection"]["known_projected_lower_bound_tokens"], 135 + (input_tokens or 0) + (output_tokens or 0))

    def test_code_configuration_or_input_mismatch_cannot_qualify(self):
        for key in ("code_revision", "configuration_id", "input_cohort_id"):
            obs = observations()
            obs["observed_version"][key] = "other"
            row = self.report(obs=obs)[0]
            self.assertFalse(row["qualified_for_full_test"])
            self.assertFalse(row["enough_repeats"])
        obs.pop("observed_version")
        self.assertFalse(self.report(obs=obs)[0]["qualified_for_full_test"])

    def test_two_stages_in_one_run_are_observations_not_independent_repeats(self):
        obs = observations()
        for row in obs["records"]:
            row.update(run_id="one-run", repeat_id="one-repeat")
        row = self.report(obs=obs)[0]
        self.assertTrue(row["enough_observations"])
        self.assertFalse(row["enough_repeats"])
        self.assertEqual(row["roles"]["A3"]["independent_repeat_count"], 1)
        self.assertFalse(row["qualified_for_full_test"])

    def test_missing_or_conflicting_repeat_identities_do_not_qualify(self):
        for change in ({"run_id": None}, {"repeat_id": ""}, {"run_id": "run-1"}, {"repeat_id": "repeat-1"}):
            with self.subTest(change=change):
                obs = observations()
                obs["records"][1].update(change)
                row = self.report(obs=obs)[0]
                self.assertTrue(row["enough_observations"])
                self.assertFalse(row["enough_repeats"])
                self.assertFalse(row["qualified_for_full_test"])

    def test_distinct_declared_runs_and_repeats_qualify_with_same_version(self):
        row = self.report()[0]
        self.assertTrue(row["enough_observations"])
        self.assertTrue(row["enough_repeats"])
        self.assertEqual(row["roles"]["A2"]["independent_repeat_count"], 2)
        self.assertTrue(row["qualified_for_full_test"])

    def test_nonfinite_or_boolean_target_multiples_are_rejected(self):
        for values in ([2, float("inf")], [float("nan"), 3], [float("-inf"), 3], [True, 3], [2, False], [2, "3"]):
            with self.subTest(values=values):
                cfg = config()
                cfg["target_multiples"] = values
                with self.assertRaisesRegex(ValueError, "finite numbers"):
                    self.report(cfg=cfg)

    def test_unknown_other_roles_cannot_hide_a_known_overrun(self):
        obs = observations()
        obs["records"] = [r for r in obs["records"] if r["role"] == "A2"]
        for row in obs["records"]:
            row.update(input_tokens=300, output_tokens=10, total_tokens=310)
        row = self.report(obs=obs)[0]
        self.assertEqual(row["mean_projection"]["budget_status"], "over_ceiling_known_lower_bound")
        self.assertIsNone(row["mean_projection"]["total_tokens"])

    def test_old_revision_single_run_or_quality_failure_cannot_qualify(self):
        for kind in ("old", "single", "quality"):
            obs = observations()
            if kind == "old":
                obs["compatible_with_evaluated_code"] = False
            elif kind == "single":
                obs["records"].pop()
            else:
                obs["records"][0]["independent_quality_passed"] = False
            self.assertFalse(self.report(obs=obs)[0]["qualified_for_full_test"])

    def test_worst_observed_stage_overrun_is_not_hidden_by_mean(self):
        obs = observations()
        a2 = [r for r in obs["records"] if r["role"] == "A2"]
        a2[0].update(input_tokens=0, output_tokens=0, total_tokens=0, cached_input_tokens=0, reasoning_output_tokens=0)
        a2[1].update(input_tokens=70, output_tokens=0, total_tokens=70, cached_input_tokens=0, reasoning_output_tokens=0)
        row = self.report(obs=obs)[0]
        self.assertEqual(row["roles"]["A2"]["mean_cost_status"], "within_ceiling")
        self.assertEqual(row["roles"]["A2"]["max_observed_cost_status"], "over_ceiling")
        self.assertFalse(row["qualified_for_full_test"])

    def test_invalid_ledger_or_unreviewable_allocation_rejected(self):
        for kind in ("duplicate", "missing_attempts", "double_count", "bad_share", "negative_calls"):
            cfg, obs = config(), observations()
            if kind == "duplicate":
                obs["records"].append(copy.deepcopy(obs["records"][0]))
            elif kind == "missing_attempts":
                obs["records"][0]["all_attempts_included"] = False
            elif kind == "double_count":
                obs["records"][0]["total_tokens"] = 9
            elif kind == "bad_share":
                cfg["budget_shares"]["A2"] = .9
            else:
                cfg["scenarios"][0]["role_calls"]["A3"] = -1
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                self.report(cfg=cfg, obs=obs)

    def test_missing_baseline_completeness_prevents_pass(self):
        ref = baseline()
        ref["usage_complete"] = False
        row = self.report(ref=ref)[0]
        self.assertFalse(row["qualified_for_full_test"])
        self.assertEqual(row["roles"]["A2"]["mean_cost_status"], "unknown")


class BaselineReceipts(unittest.TestCase):
    def fixture(self, root):
        stages, roles = [], []
        for phase, role, inp in (("fix", "fix", 20), ("evo", "evo", 10), ("evo", "coordinator", 5)):
            prefix = root / (phase + role)
            native = dict(usage_unknown=False, provider_response_ids=[role], usage=dict(input_tokens=inp, output_tokens=1),
                usage_accounting=dict(complete=True, estimated=False, attempts=[dict(turn=role, usage_reported=True)]))
            native_path = prefix.with_suffix(".native.json")
            native_path.write_text(json.dumps(native))
            wrapper = dict(native, native_responses=[str(native_path)])
            wrapper_path = prefix.with_suffix(".wrapper.json")
            wrapper_path.write_text(json.dumps(wrapper))
            row = dict(task="task_12", phase=phase, role=role, input_tokens=inp, output_tokens=1,
                total_tokens=inp + 1, responses=1, cache_hit_input_tokens=2, cache_miss_input_tokens=inp - 2,
                reasoning_output_tokens=1, other_output_tokens=0)
            roles.append(dict(row, stages=1))
            stages.append(dict(row, source=str(wrapper_path)))
        tasks = [dict(task="task_12", fix_total=21, evo_actor=11, evo_coordinator=6, evo_total=17, full_total=38)]
        paths = []
        for name, rows in (("tasks", tasks), ("roles", roles), ("stages", stages)):
            path = root / (name + ".csv")
            with path.open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
            paths.append(path)
        return paths

    def test_reconciles_original_wrappers_and_keeps_missing_receipts_unknown(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = self.fixture(root)
            report = audit_baseline(*paths)
            self.assertTrue(report["usage_complete"])
            self.assertEqual(report["native_control_turn_count"], 3)
            (root / "fixfix.wrapper.json").unlink()
            report = audit_baseline(*paths)
            self.assertFalse(report["usage_complete"])
            self.assertEqual(len(report["missing_or_unknown"]), 1)

    def test_conflicting_archived_totals_and_reused_turn_are_rejected(self):
        for kind in ("totals", "turn"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                paths = self.fixture(root)
                if kind == "totals":
                    paths[0].write_text(paths[0].read_text().replace(",38", ",39"))
                else:
                    path = root / "evoevo.native.json"
                    wrapper = json.loads(path.read_text())
                    wrapper["usage_accounting"]["attempts"][0]["turn"] = "fix"
                    path.write_text(json.dumps(wrapper))
                with self.assertRaises(ValueError):
                    audit_baseline(*paths)

    def test_missing_native_file_remains_unknown(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = self.fixture(root)
            (root / "fixfix.native.json").unlink()
            self.assertFalse(audit_baseline(*paths)["usage_complete"])

    def test_missing_empty_or_unidentified_native_attempts_remain_unknown(self):
        for attempts in (None, [], {}, [dict(usage_reported=True)], [dict(turn=" ", usage_reported=True)]):
            with self.subTest(attempts=attempts), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                paths = self.fixture(root)
                path = root / "fixfix.native.json"
                value = json.loads(path.read_text())
                if attempts is None:
                    value["usage_accounting"].pop("attempts")
                else:
                    value["usage_accounting"]["attempts"] = attempts
                path.write_text(json.dumps(value))
                self.assertFalse(audit_baseline(*paths)["usage_complete"])

    def test_native_file_cannot_be_charged_again_through_an_alias(self):
        for alias_type in ("same", "relative", "symlink", "same_wrapper"):
            with self.subTest(alias_type=alias_type), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                paths = self.fixture(root)
                original = root / "fixfix.native.json"
                # Missing turn IDs cannot defeat duplicate source-file detection.
                native = json.loads(original.read_text())
                native["usage_accounting"].pop("attempts")
                original.write_text(json.dumps(native))
                alias = original
                if alias_type == "relative":
                    alias = root / "another" / ".." / original.name
                elif alias_type == "symlink":
                    alias = root / "alias.native.json"
                    alias.symlink_to(original)
                path = root / ("fixfix.wrapper.json" if alias_type == "same_wrapper" else "evoevo.wrapper.json")
                value = json.loads(path.read_text())
                value["native_responses"] = [str(original), str(original)] if alias_type == "same_wrapper" else [str(alias)]
                path.write_text(json.dumps(value))
                with self.assertRaisesRegex(ValueError, "receipt file charged twice"):
                    audit_baseline(*paths)

    def test_local_notification_ids_can_repeat_between_distinct_native_turns(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = self.fixture(root)
            for path in root.glob("*.json"):
                value = json.loads(path.read_text())
                value["provider_response_ids"] = ["1", "2"]
                path.write_text(json.dumps(value))
            self.assertTrue(audit_baseline(*paths)["usage_complete"])

    def test_canonical_turn_counts_are_checked_and_issues_preserve_unknown(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = self.fixture(root)
            with paths[2].open() as stream:
                rows = list(csv.DictReader(stream))
            entries = [dict(turn=row["role"], counts={k: int(row[k]) for k in
                ("input_tokens", "output_tokens", "total_tokens", "responses", "cache_hit_input_tokens",
                 "cache_miss_input_tokens", "reasoning_output_tokens", "other_output_tokens")}) for row in rows]
            canonical = root / "canonical.json"
            value = dict(aspire_selected_turns=entries, aspire_ledger_issues={})
            canonical.write_text(json.dumps(value))
            self.assertTrue(audit_baseline(*paths, canonical)["usage_complete"])
            value["aspire_ledger_issues"] = {"missing": 1}
            canonical.write_text(json.dumps(value))
            self.assertFalse(audit_baseline(*paths, canonical)["usage_complete"])
            entries[0]["counts"]["input_tokens"] += 1
            canonical.write_text(json.dumps(value))
            with self.assertRaises(ValueError):
                audit_baseline(*paths, canonical)


if __name__ == "__main__":
    unittest.main()
