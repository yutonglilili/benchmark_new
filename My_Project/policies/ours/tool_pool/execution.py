"""Execution identity and complete-cohort views over the shared executor.

Research artifacts never contribute to the physical execution cache identity.
Records without verifiable original identity cannot be promoted into this cache.
"""

from pathlib import Path
import hashlib

from .storage import experiment_root, identity, locked, publish, read_json

EXECUTION_FIELDS = (
    "task_id",
    "seed",
    "policy_bytes_hash",
    "bound_tool_bytes_hashes",
    "contracts_hash",
    "public_runtime_hash",
    "dependency_lock_hash",
    "assets_hash",
    "environment_version",
    "simulator_version",
    "scorer_version",
    "execution_config_hash",
    "execution_rng_policy",
    "execution_protocol_hash",
)


def execution_key(manifest):
    if any(field not in manifest or manifest[field] is None for field in EXECUTION_FIELDS):
        raise ValueError("execution identity is incomplete; never synthesize missing historical fields")
    return identity({field: manifest[field] for field in EXECUTION_FIELDS})


def cache_match(record, manifest, verify_trace):
    """verify_trace verifies checksum plus protocol-required trace contents."""
    try:
        expected = execution_key(manifest)
        return (
            record["execution_key"] == expected
            and execution_key(record["original_execution_manifest"]) == expected
            and record["terminal_label"] in ("S", "F")
            and record.get("trusted_terminal") is True
            and bool(record["execution_id"])
            and verify_trace(record)
        )
    except (KeyError, ValueError):
        return False


def earliest_trusted(records):
    """A failed trusted outcome closes a trial just as a successful one does."""
    completed = [r for r in records if r["terminal_label"] in ("S", "F") and r["trusted_terminal"]]
    return min(completed, key=lambda r: (r["attempt_sequence"], r["execution_id"])) if completed else None


def complete_cohort(program_hash, seeds, records):
    if not seeds or len(seeds) != len(set(seeds)):
        raise ValueError("invalid cohort")
    results = {}
    for seed in seeds:
        matched = [
            r
            for r in records
            if r.get("view_program_hash", r["source_program_hash"]) == program_hash and r["seed_id"] == seed
        ]
        result = earliest_trusted(matched)
        if result is not None:
            results[seed] = result
    return {
        "program_hash": program_hash,
        "complete": len(results) == len(seeds),
        "results": results,
        "missing_seeds": [seed for seed in seeds if seed not in results],
    }


def verify_trace(record):
    """Require original checksummed trace files, including the sealed call index."""
    try:
        manifest = read_json(record["trace_ref"])
        if hashlib.sha256(Path(record["trace_ref"]).read_bytes()).hexdigest() != record["trace_checksum"]:
            return False
        for name, expected in manifest["files"].items():
            path = Path(name)
            if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                return False
        return manifest["tool_call_index"] == record["tool_call_index"] and manifest["complete"] is True
    except (OSError, ValueError, KeyError, TypeError):
        return False


class ExecutionCache:
    """Per-seed physical execution cache with no research identity fields.

    run_trial delegates to the existing public robot executor and returns a
    newly observed immutable record. It must isolate its old writer before
    returning UNKNOWN. An exception/cancellation is never a task failure.
    """

    def __init__(self, root, *, run_trial, trace_verifier=verify_trace, resume=False):
        self.root = experiment_root(root)
        self.run_trial, self.verify_trace = run_trial, trace_verifier
        self.workers = 1
        self.resume = resume

    def records(self, manifest):
        directory = self.root / "executions" / execution_key(manifest)
        records = [read_json(path) for path in sorted(directory.glob("attempts/*/record.json"))]
        for path in sorted(directory.glob("imports/*.json")):
            wrapper = read_json(path)
            records.append(wrapper["record"] | {"origin": "verified_fix_import", "import_source": wrapper["source"]})
        return records

    def import_initial(self, source, bundle, manifest):
        """Only already complete original identities may initialize wave zero."""
        source = Path(source)
        record = read_json(source)
        if (
            record.get("phase") != "development"
            or record.get("source_program_hash") != bundle["program_hash"]
            or record.get("task_id") != manifest["task_id"]
            or record.get("seed_id") != manifest["seed"]
            or not cache_match(record, manifest, self.verify_trace)
        ):
            return False
        required = (
            "execution_id",
            "execution_key",
            "original_execution_manifest",
            "original_occurred_at",
            "task_id",
            "seed_id",
            "terminal_label",
            "progress",
            "trace_ref",
            "trace_checksum",
            "tool_call_index",
            "failure_fingerprint",
            "regression_against_P",
            "attempt_sequence",
        )
        if any(key not in record for key in required):
            return False
        publish(
            self.root
            / "executions"
            / execution_key(manifest)
            / "imports"
            / (identity(record["execution_id"]) + ".json"),
            {
                "record": record,
                "source": str(source),
                "source_checksum": hashlib.sha256(source.read_bytes()).hexdigest(),
            },
        )
        return True

    def lookup(self, manifest):
        records = [r for r in self.records(manifest) if cache_match(r, manifest, self.verify_trace)]
        return earliest_trusted(records)

    @staticmethod
    def missing_new_capture(record, manifest):
        previous = record["original_execution_manifest"].get("capture_requirements", {})
        current = manifest.get("capture_requirements", {})
        if previous == current:
            return False
        from .facts import resolve
        from .monitor import checkpoints

        source = read_json(record["trace_ref"])
        actual = read_json(source["monitor_ref"])["calls"] if source.get("monitor_ref") else source["tool_call_index"]
        for c in actual:
            site = c["call_site"]
            for req in current.get(site, []):
                if req in previous.get(site, []) or c["status"] != "returned":
                    continue
                name = req["checkpoint"]
                points = (
                    [c["invocation_id"]]
                    if name == "subject_output_available"
                    else [checkpoint for x in c.get("consumers", []) for checkpoint in checkpoints(x, name)]
                )
                if any(
                    not resolve(req["reference"], c.get("context", {}), source, ref, "after")["available"]
                    for ref in points
                ):
                    return True
        return False

    def ensure(self, bundle, manifest, *, stage_id, outer):
        key = execution_key(manifest)
        directory = self.root / "executions" / key
        publish(directory / "identity.json", {field: manifest[field] for field in EXECUTION_FIELDS})
        # Task callbacks use the shared process service, so query/reattach of an
        # interrupted attempt occurs on its original immutable request identity.
        with locked(directory / "execution.lock"):
            cached = self.lookup(manifest)
            if cached is not None:
                if self.missing_new_capture(cached, manifest):
                    capture = dict(
                        manifest,
                        capture_replay_of=cached["execution_id"],
                        execution_protocol_hash=identity(
                            [manifest["execution_protocol_hash"], manifest["capture_requirements"]]
                        ),
                    )
                    updated, submitted = self.ensure(bundle, capture, stage_id=stage_id, outer=outer)
                    publish(
                        directory / "capture_adoptions" / (identity(manifest["capture_requirements"]) + ".json"),
                        dict(
                            previous=cached["execution_id"],
                            adopted=updated["execution_id"],
                            reason="missing_new_checkpoint",
                        ),
                    )
                    return updated, submitted
                return cached, []
            sequence = 0
            attempts = directory / "attempts"
            while (attempts / str(sequence) / "record.json").exists():
                prior = attempts / str(sequence) / "record.json"
                stopped = read_json(prior)
                if not (
                    self.resume and stopped["terminal_label"] == "UNKNOWN"
                    and stopped["trusted_terminal"] is False and stopped["process_tree_stopped"] is True
                    and stopped["execution_key"] == key and stopped["attempt_sequence"] == sequence
                    and stopped["task_id"] == manifest["task_id"] and stopped["seed_id"] == manifest["seed"]
                    and execution_key(stopped["original_execution_manifest"]) == key
                ):
                    raise RuntimeError("incomplete or inconsistent native record: " + str(prior))
                sequence += 1
            attempt = attempts / str(sequence)
            prior = attempt / "record.json"
            record = self.run_trial(bundle, manifest, attempt, sequence)
            if record["execution_key"] != key or record["attempt_sequence"] != sequence:
                raise ValueError("executor returned a mismatched execution identity")
            if (
                record["task_id"] != manifest["task_id"]
                or record["seed_id"] != manifest["seed"]
                or record["source_program_hash"] != bundle["program_hash"]
            ):
                raise ValueError("executor returned a mismatched task, seed or program")
            if execution_key(record["original_execution_manifest"]) != key:
                raise ValueError("executor did not preserve original frozen identity")
            if record["terminal_label"] not in ("S", "F", "UNKNOWN"):
                raise ValueError("invalid physical terminal label")
            if record["terminal_label"] in ("S", "F") and not cache_match(record, manifest, self.verify_trace):
                raise ValueError("executor claimed a trusted result without required trace evidence")
            record = publish(prior, record)
            if not record["trusted_terminal"]:
                raise RuntimeError("interrupted native job: " + str(prior))
            return record, [record["execution_id"]]


def bundle_execution_manifest(bundle, task_manifest, seed):
    """Only actual executable/dependency identities enter the physical key."""
    hashes = bundle["hashes"]
    manifest = {
        key: task_manifest[key]
        for key in EXECUTION_FIELDS
        if key
        not in (
            "seed",
            "policy_bytes_hash",
            "bound_tool_bytes_hashes",
            "contracts_hash",
            "public_runtime_hash",
        )
    }
    manifest |= {
        "seed": seed,
        "policy_bytes_hash": identity({k: hashes[k] for k in ("policy.py", "code.py") if k in hashes}),
        "bound_tool_bytes_hashes": {tid: hashes["tool_" + tid + ".py"] for tid in bundle["registry"]["tools"]},
        "contracts_hash": identity({tid: hashes["contracts/" + tid + ".json"] for tid in bundle["registry"]["tools"]}),
        "public_runtime_hash": identity(
            {
                "public_helpers": {
                    name: value
                    for name, value in hashes.items()
                    if name not in ("code.py", "policy.py", "registry.json", "dependency_lock.json")
                    and not name.startswith(("tool_", "contracts/"))
                },
                "benchmark_runtime": task_manifest["public_runtime_hash"],
            }
        ),
    }
    manifest["capture_requirements"] = {
        s["call_site"]: s.get("capture_requirements", []) for s in bundle["registry"]["sites"]
    }
    execution_key(manifest)
    return manifest


def execute_wave(programs, incumbent, task_manifest, seeds, cache, *, stage_id, outer, seen_execution_ids):
    """Return a full same-cohort view; incomplete outcomes cannot form a wave."""
    unique = {bundle["program_hash"]: bundle for bundle in [incumbent, *programs]}
    cohorts, records, fresh = {}, [], []
    from concurrent.futures import ThreadPoolExecutor

    def run_seed(job):
        key, bundle, seed = job
        manifest = bundle_execution_manifest(bundle, task_manifest, seed)
        record, _ = cache.ensure(bundle, manifest, stage_id=stage_id, outer=outer)
        return key, dict(record, view_program_hash=key)

    jobs = [(key, bundle, seed) for key, bundle in sorted(unique.items()) for seed in seeds]
    grouped = {key: [] for key in unique}

    def run_slot(slot):
        return [run_seed(job) for job in jobs if (job[2] - 1) % cache.workers == slot]

    with ThreadPoolExecutor(max_workers=cache.workers) as workers:
        for records_in_slot in workers.map(run_slot, range(cache.workers)):
            for key, record in records_in_slot:
                grouped[key].append(record)
    for key, selected in grouped.items():
        cohorts[key] = complete_cohort(key, seeds, selected)
        records.extend(selected)
    complete = all(c["complete"] for c in cohorts.values())
    if complete:
        baseline = cohorts[incumbent["program_hash"]]["results"]
        records = [
            r
            | {
                "regression_against_P": bool(
                    baseline[r["seed_id"]]["terminal_label"] == "S"
                    and r["terminal_label"] == "F"
                    and r["view_program_hash"] != incumbent["program_hash"]
                )
            }
            for r in records
        ]
        by_id = {(r["view_program_hash"], r["execution_id"]): r for r in records}
        for pid, cohort in cohorts.items():
            cohort["results"] = {seed: by_id[pid, row["execution_id"]] for seed, row in cohort["results"].items()}
    # A controller crash before wave commit must not turn real uncommitted
    # executions into ineligible "cache" records. Persistent seen, not which
    # Python process happened to launch the worker, defines fresh wave input.
    seen = set(seen_execution_ids)
    fresh = [
        r["execution_id"]
        for r in records
        if r["terminal_label"] in ("S", "F") and r["origin"] == "real_execution" and r["execution_id"] not in seen
    ]
    return {
        "complete": complete,
        "cohorts": cohorts,
        "records": records,
        "fresh_known_ids": sorted(set(fresh)),
        "incumbent_hash": incumbent["program_hash"],
        "program_hashes": sorted(unique),
        "outer": outer,
    }
