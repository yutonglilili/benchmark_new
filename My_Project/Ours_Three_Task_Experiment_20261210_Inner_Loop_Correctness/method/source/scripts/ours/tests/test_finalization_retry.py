"""Bounded finalization recovery over original immutable native evidence."""
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_tool_pool import work, sealed_bundle, stopped_attempt
from policies.ours.tool_pool.execution import (
    EXECUTION_FIELDS, ExecutionCache, NativeExecutionError, execution_key, run_native_slots,
)
from policies.ours.tool_pool.robot_job import finalized_trial


class FinalizationRetry(unittest.TestCase):
    def fixture(self, *, failures, stopped=True, terminal="F"):
        root = work()
        bundle = sealed_bundle(root)
        manifest = dict.fromkeys(EXECUTION_FIELDS, "fixture") | dict(task_id="task", seed=1)
        calls = []

        def run(bundle, manifest, directory, sequence):
            calls.append(sequence)
            extra = stopped_attempt(root, directory, bundle, manifest, sequence, stopped=stopped)
            failed = sequence < failures
            return dict(extra, execution_key=execution_key(manifest), original_execution_manifest=manifest,
                attempt_sequence=sequence, task_id="task", seed_id=1, source_program_hash=bundle["program_hash"],
                terminal_label="UNKNOWN" if failed else terminal, trusted_terminal=not failed,
                failure_phase="finalization" if failed else None)

        def cache(resume=False):
            result = ExecutionCache(root, run_trial=run, trace_verifier=lambda row: True, resume=resume)
            result.workers, result.gpus = 1, [4]
            return result

        return root, bundle, manifest, calls, cache

    def test_two_finalization_retries_keep_unknown_and_reuse_trusted_failure(self):
        root, bundle, manifest, calls, make_cache = self.fixture(failures=2)
        cache = make_cache()
        with patch("robolab.benchmark.cuda_mps.quarantined_mps_gpus", return_value=[]):
            result = run_native_slots([("program", bundle, 1)], cache,
                                     lambda job: cache.ensure(job[1], manifest)[0])
        self.assertEqual(result[0]["terminal_label"], "F")
        self.assertEqual(calls, [0, 1, 2])
        records = cache.records(manifest)
        self.assertEqual([row["terminal_label"] for row in records], ["UNKNOWN", "UNKNOWN", "F"])
        before = [(path, path.read_bytes()) for path in root.glob("executions/*/attempts/*/record.json")]
        self.assertEqual(make_cache(resume=True).ensure(bundle, manifest)[0], result[0])
        self.assertEqual(calls, [0, 1, 2])
        self.assertTrue(all(path.read_bytes() == data for path, data in before))

    def test_three_failures_exhaust_budget_across_fresh_cache_objects(self):
        root, bundle, manifest, calls, make_cache = self.fixture(failures=99)
        for remaining in (2, 1, 0, 0):
            with self.assertRaises(NativeExecutionError) as caught:
                make_cache(resume=True).ensure(bundle, manifest)
            self.assertEqual(caught.exception.finalization_retries_remaining, remaining)
        self.assertEqual(calls, [0, 1, 2])
        self.assertEqual(len(list(root.glob("executions/*/attempts/*/record.json"))), 3)

    def test_each_seed_gets_two_retries_without_a_global_retry_loop(self):
        cache = SimpleNamespace(workers=1, gpus=[4], resume=False)
        calls, trusted, retired = Counter(), {}, []
        cache.retire_native = lambda: retired.append(True)

        def run(job):
            seed = job[2]
            if seed in trusted:
                return trusted[seed]
            calls[seed] += 1
            if calls[seed] < 3:
                raise NativeExecutionError("finalization", finalization_retries_remaining=3-calls[seed])
            trusted[seed] = seed
            return seed

        with patch("robolab.benchmark.cuda_mps.quarantined_mps_gpus", return_value=[]):
            self.assertEqual(run_native_slots([("p", None, s) for s in (1, 2)], cache, run), [1, 2])
        self.assertEqual(calls, {1: 3, 2: 3})
        self.assertEqual(len(retired), 4)

    def test_exhausted_finalization_stops_after_third_attempt(self):
        _, bundle, manifest, calls, make_cache = self.fixture(failures=99)
        cache = make_cache()
        with patch("robolab.benchmark.cuda_mps.quarantined_mps_gpus", return_value=[]):
            with self.assertRaises(NativeExecutionError) as caught:
                run_native_slots([("p", bundle, 1)], cache, lambda job: cache.ensure(bundle, manifest))
        self.assertEqual(caught.exception.finalization_retries_remaining, 0)
        self.assertEqual(calls, [0, 1, 2])

    def test_retry_never_bypasses_failed_original_owner_proof(self):
        _, bundle, manifest, calls, make_cache = self.fixture(failures=1, stopped=False)
        cache = make_cache()
        with self.assertRaises(NativeExecutionError):
            cache.ensure(bundle, manifest)
        with self.assertRaises(NativeExecutionError):
            make_cache(resume=True).ensure(bundle, manifest)
        self.assertEqual(calls, [0])

    def test_receipt_failure_preserves_timeout_cause_and_phase(self):
        for phase in ("startup", "execution", "finalization"):
            row = dict(status="infrastructure_error", error="original deadline", failure_phase=phase)
            with patch("policies.ours.tool_pool.monitor.load_trial_finish", side_effect=RuntimeError("bad receipt")):
                actual, finish = finalized_trial(row, Path("request.json"))
            self.assertEqual(actual["error"], "original deadline")
            self.assertEqual(actual["failure_phase"], phase)
            self.assertEqual(actual["receipt_error"], "bad receipt")
            self.assertIsNone(finish)

    def test_missing_receipt_classifies_only_completed_trial_as_finalization(self):
        for status, phase in (("complete", "finalization"), ("infrastructure_error", None)):
            with patch("policies.ours.tool_pool.monitor.load_trial_finish", side_effect=FileNotFoundError("missing")):
                row, _ = finalized_trial(dict(status=status), Path("request.json"))
            self.assertEqual(row["failure_phase"], phase)

    def test_trusted_receipt_is_unchanged(self):
        row = dict(status="complete", execution_success=False)
        finish = dict(reusable=True)
        with patch("policies.ours.tool_pool.monitor.load_trial_finish", return_value=finish):
            self.assertEqual(finalized_trial(row, Path("request.json")), (row, finish))


if __name__ == "__main__":
    unittest.main()
