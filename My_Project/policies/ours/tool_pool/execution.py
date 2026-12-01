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


class NativeExecutionError(RuntimeError):
    """The physical attempt was preserved without a trusted task outcome."""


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
        self.gpus = []
        self.resume = resume

    def records(self, manifest):
        directory = self.root / "executions" / execution_key(manifest)
        records = [read_json(path) for path in sorted(directory.glob("attempts/*/record.json"))]
        return records

    def lookup(self, manifest):
        records = [r for r in self.records(manifest) if cache_match(r, manifest, self.verify_trace)]
        return earliest_trusted(records)

    def record_stopped_attempt(self, attempt, manifest, bundle, sequence):
        """Recover a native cancellation that stopped before the cache could publish its receipt."""
        from robolab.benchmark.process_job import ProcessJobs

        request_file = attempt / "request.json"
        if not request_file.is_file():
            return
        request = read_json(request_file)
        key = execution_key(manifest)
        root = Path(request["experiment_root"])
        job_id = "native_" + identity(dict(key=key, attempt=sequence, phase=request["phase"]))
        jobs = ProcessJobs(root / "native-jobs")
        resident_dispatch = attempt / "resident_dispatch.json"
        if resident_dispatch.exists():
            binding = read_json(resident_dispatch)
            service = read_json(binding["service"])
            job_id = binding["job_id"]
            if service["job_id"] != job_id or binding["identity"] != identity([str(request_file), request]):
                raise RuntimeError("native resident dispatch identity changed")
            state = jobs.query(job_id)
            if state["state"] != "terminal":
                return  # Reattach to the original live service; never duplicate it.
            if not state["result"]["process_tree_stopped"]:
                raise NativeExecutionError("old resident stop unconfirmed; cannot resume")
            ack = Path(binding["service"]).parent / "completed" / (binding["identity"] + ".json")
            if ack.exists() and read_json(ack).get("reusable"):
                from .monitor import load_trial_finish
                try:
                    finish = load_trial_finish(request_file)
                except (RuntimeError,FileNotFoundError):
                    finish = None
                if finish is not None and finish["reusable"] and read_json(ack).get("trial_finish") == finish:
                    return  # Reconstruct this exact completed, finalized trial.
            if request["task"]["task_id"] != manifest["task_id"] or request["seed"] != manifest["seed"] or request["bundle"]["program_hash"] != bundle["program_hash"]:
                raise RuntimeError("stopped resident trial identity mismatch")
            publish(attempt / "record.json", dict(execution_id=request["execution_id"], execution_key=key,
                original_execution_manifest=manifest, task_id=manifest["task_id"], seed_id=manifest["seed"],
                source_program_hash=bundle["program_hash"], attempt_sequence=sequence, origin="real_execution",
                phase=request["phase"].removeprefix("ours_"), terminal_label="UNKNOWN", trusted_terminal=False,
                process_tree_stopped=True, stop_receipt=str(jobs.directory(job_id)/"result.json"), error="resident trial interrupted"))
            return
        state = jobs.query(job_id)
        if state["state"] != "terminal" or state["result"]["process_stop_cause"] != "cancelled":
            return
        job = jobs.directory(job_id)
        dispatch = read_json(job / "request.json")
        if (not state["result"]["process_tree_stopped"] or dispatch["job_id"] != job_id
                or dispatch["request"]["argv"][-1] != str(request_file)
                or request["execution_id"] != identity(dict(job_id=job_id, root=str(root)))
                or request["task"]["task_id"] != manifest["task_id"] or request["seed"] != manifest["seed"]
                or request["bundle"]["program_hash"] != bundle["program_hash"]):
            raise RuntimeError("cancelled native attempt does not match its stopped supervisor")
        publish(attempt / "record.json", dict(execution_id=request["execution_id"], execution_key=key,
                original_execution_manifest=manifest, task_id=manifest["task_id"], seed_id=manifest["seed"],
                source_program_hash=bundle["program_hash"], attempt_sequence=sequence, origin="real_execution",
                phase=request["phase"].removeprefix("ours_"), terminal_label="UNKNOWN", trusted_terminal=False,
                process_tree_stopped=True, stop_receipt=str(job / "result.json"), error="native job cancelled"))

    @staticmethod
    def missing_new_capture(record, manifest):
        previous = record["original_execution_manifest"].get("capture_requirements", {})
        current = manifest.get("capture_requirements", {})
        if previous == current:
            return False
        from .reference_bindings import resolve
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

    def ensure(self, bundle, manifest):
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
                    updated, submitted = self.ensure(bundle, capture)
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
            while True:
                attempt = attempts / str(sequence)
                prior = attempt / "record.json"
                if self.resume and not prior.exists():
                    self.record_stopped_attempt(attempt, manifest, bundle, sequence)
                if not prior.exists():
                    break
                stopped = read_json(prior)
                isolated = stopped["process_tree_stopped"]
                if stopped["terminal_label"] == "UNKNOWN" and not stopped["process_tree_stopped"]:
                    from robolab.benchmark.process_job import _process_identity
                    import time
                    owners = [owner for owner in stopped.get("process_owners", []) if owner is not None]
                    if self.resume and owners:
                        until = time.monotonic()+10
                        while any(_process_identity(owner['pid']) == owner for owner in owners) and time.monotonic() < until:
                            time.sleep(.1)
                        isolated = all(_process_identity(owner['pid']) != owner for owner in owners)
                        clearance = attempt / "recovery_clearance.json"
                        if isolated and not clearance.exists():
                            publish(clearance, dict(process_owners=owners, stopped_at=time.time(),
                                                   reason="all original process identities have exited"))
                    if not isolated:
                        raise NativeExecutionError("old native process stop is unconfirmed; cannot redispatch: " + str(prior))
                if not (
                    self.resume and stopped["terminal_label"] == "UNKNOWN"
                    and stopped["trusted_terminal"] is False and isolated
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
                raise NativeExecutionError("interrupted native job: " + str(prior))
            return record, [record["execution_id"]]


def bundle_execution_manifest(bundle, task_manifest, seed):
    """Only actual executable/dependency identities enter the physical key."""
    from .builder import runtime_registry
    hashes = bundle["hashes"]
    manifest = {
        key: task_manifest[key]
        for key in EXECUTION_FIELDS
        if key
        not in (
            "seed",
            "policy_bytes_hash",
            "bound_tool_bytes_hashes",
            "public_runtime_hash",
        )
    }
    manifest |= {
        "seed": seed,
        "policy_bytes_hash": identity({k: hashes[k] for k in ("policy.py", "code.py") if k in hashes}),
        "bound_tool_bytes_hashes": {tid: hashes["tool_" + tid + ".py"] for tid in bundle["registry"]["tools"]},
        "public_runtime_hash": identity(
            {
                "public_helpers": {
                    name: value
                    for name, value in hashes.items()
                    if name not in ("code.py", "policy.py", "registry.json", "dependency_lock.json")
                    and not name.startswith("tool_")
                },
                "benchmark_runtime": task_manifest["public_runtime_hash"],
                "catalog": runtime_registry(bundle["registry"]),
            }
        ),
    }
    manifest["capture_requirements"] = {
        s["call_site"]: s.get("capture_requirements", []) for s in bundle["registry"]["sites"]
    }
    execution_key(manifest)
    return manifest


def run_native_slots(jobs, cache, run_seed):
    """Join slots, then retry one interrupted cohort using verified cache records."""
    from concurrent.futures import ThreadPoolExecutor
    from queue import Empty, Queue
    from robolab.benchmark.cuda_mps import MpsResourceUnavailable, quarantined_mps_gpus, recover_quarantined_mps

    def run_slot(slot):
        from .resident_slots import SLOT
        SLOT.set(slot)
        completed = []
        queue = queues[str(cache.gpus[slot])]
        while True:
            try:
                job = queue.get_nowait()
            except Empty:
                return completed, None
            try:
                completed.append(run_seed(job))
            except (NativeExecutionError, MpsResourceUnavailable) as exc:
                return completed, exc

    for recovery in range(2):
        # Preserve each seed's GPU, while sharing its queue among that GPU's
        # workers. Fast slots can take remaining work from slow seed groups.
        queues = {str(gpu): Queue() for gpu in cache.gpus}
        for job in jobs:
            gpu = cache.gpus[(job[2] - 1) % cache.workers]
            queues[str(gpu)].put(job)
        results = []
        errors = []
        with ThreadPoolExecutor(max_workers=cache.workers) as workers:
            for completed, error in workers.map(run_slot, range(cache.workers)):
                results.extend(completed)
                if error is not None:
                    errors.append(error)
        if not errors:
            return results
        retire = getattr(cache, "retire_native", None)
        native = getattr(getattr(cache, "run_trial", None), "__self__", None)
        retire = retire or getattr(native, "close", None)
        retirement_error = None
        if retire:
            try:
                retire()
            except RuntimeError as exc:
                retirement_error = exc
        gpus = quarantined_mps_gpus(cache.gpus)
        if retirement_error and not gpus:
            raise retirement_error
        if recovery:
            raise errors[0]
        # Join slots before coordinated recovery. Unconfirmed clients remain
        # quarantined; recovery must stop their original identities first.
        for gpu in gpus:
            recover_quarantined_mps(gpu)
        if retirement_error:
            retire()  # Require explicit stopped identities after MPS recovery.
        cache.resume = True


def execute_wave(programs, incumbent, task_manifest, seeds, cache, *, seen_execution_ids):
    """Return a full same-cohort view; incomplete outcomes cannot form a wave."""
    unique = {bundle["program_hash"]: bundle for bundle in ([incumbent] if incumbent else []) + list(programs)}
    cohorts, records = {}, []

    def run_seed(job):
        key, bundle, seed = job
        manifest = bundle_execution_manifest(bundle, task_manifest, seed)
        record, _ = cache.ensure(bundle, manifest)
        return key, dict(record, view_program_hash=key)

    jobs = [(key, bundle, seed) for key, bundle in sorted(unique.items()) for seed in seeds]
    grouped = {key: [] for key in unique}
    for key, record in run_native_slots(jobs, cache, run_seed):
        grouped[key].append(record)
    for key, selected in grouped.items():
        cohorts[key] = complete_cohort(key, seeds, selected)
        records.extend(selected)
    complete = all(c["complete"] for c in cohorts.values())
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
        "incumbent_hash": incumbent["program_hash"] if incumbent else None,
        "program_hashes": sorted(unique),
    }
