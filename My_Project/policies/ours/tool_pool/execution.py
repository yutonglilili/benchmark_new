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
FINALIZATION_RETRIES = 2


def execution_key(manifest):
    if any(field not in manifest or manifest[field] is None for field in EXECUTION_FIELDS):
        raise ValueError("execution identity is incomplete; never synthesize missing historical fields")
    return identity({field: manifest[field] for field in EXECUTION_FIELDS})


def cache_match(record, manifest, verify_trace):
    """Match the execution and its trace index. Payloads are read on demand."""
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


class TrustedTrace(dict):
    """An original-digest trace; every consumed file returns verified bytes."""
    def read(self,path):
        path=Path(path)
        expected=self['files'].get(str(path))
        if expected is None or path.is_symlink():raise RuntimeError('unsealed evidence file: '+str(path))
        data=path.read_bytes()
        if hashlib.sha256(data).hexdigest()!=expected:raise RuntimeError('evidence file changed: '+str(path))
        return data


def load_trace(record, *, verify_files=True):
    import json
    original=record.get('execution_record',record)
    if 'execution_record' in record:
        required={'execution_id','task_id','seed_id','source_program_hash','phase','execution_key',
                  'original_execution_manifest','tool_call_index','trace_ref','trace_checksum'}
        if not required<=original.keys():raise RuntimeError('incomplete original native evidence projection')
        manifest=original['original_execution_manifest']
        if (execution_key(manifest)!=original['execution_key'] or manifest['seed']!=original['seed_id']
                or manifest['task_id']!=original['task_id']):
            raise RuntimeError('original execution manifest binding mismatch')
    for key,other in (('execution_id','execution_id'),('task_id','task_id'),('seed','seed_id')):
        if key in record and other in original and record[key]!=original[other]:
            raise RuntimeError('wave/native evidence binding mismatch: '+key)
    data=Path(original['trace_ref']).read_bytes()
    if hashlib.sha256(data).hexdigest()!=original['trace_checksum']:
        raise RuntimeError('original trace checksum mismatch')
    source=TrustedTrace(json.loads(data))
    if source.get('complete') is not True or source['tool_call_index']!=original['tool_call_index']:
        raise RuntimeError('incomplete or mismatched original call index')
    if verify_files:
        for name in source['files']:source.read(name)
    return source


def verify_trace(record):
    """Check the index once. TrustedTrace.read checks only files actually consumed."""
    try:
        load_trace(record, verify_files=False)
        return True
    except (OSError,ValueError,KeyError,TypeError,RuntimeError):return False


class NativeExecutionError(RuntimeError):
    """The physical attempt was preserved without a trusted task outcome."""
    def __init__(self, message, *, finalization_retries_remaining=None):
        super().__init__(message)
        self.finalization_retries_remaining = finalization_retries_remaining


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

    def _lookup(self, manifest):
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
        original=request.get("execution_manifest")
        if original is None or execution_key(original)!=key:
            raise NativeExecutionError("original attempt lacks matching frozen execution manifest")
        original_job="native_"+identity(dict(key=key,attempt=sequence,phase=request["phase"]))
        if (request["execution_id"]!=identity(dict(job_id=original_job,root=request["experiment_root"]))
                or request["task"]["task_id"]!=manifest["task_id"] or request["seed"]!=manifest["seed"]):
            raise RuntimeError("original attempt request identity mismatch")
        root = Path(request["experiment_root"])
        job_id = "native_" + identity(dict(key=key, attempt=sequence, phase=request["phase"]))
        jobs = ProcessJobs(root / "native-jobs")
        resident_dispatch = attempt / "resident_dispatch.json"
        if resident_dispatch.exists():
            from .resident_slots import bound_dispatch,confirm_original_stop
            binding = bound_dispatch(request_file)
            service = read_json(binding["service"])
            job_id = binding["job_id"]
            if service["job_id"] != job_id or binding["identity"] != identity([str(request_file), request]):
                raise RuntimeError("native resident dispatch identity changed")
            state = jobs.query(job_id)
            if state["state"] != "terminal":
                return  # Reattach to the original live service; never duplicate it.
            ack = Path(binding["service"]).parent / "completed" / (binding["identity"] + ".json")
            if ack.exists() and read_json(ack).get("reusable"):
                from .resident_slots import ResidentSlots
                try:
                    completed=ResidentSlots.completed_trial(request_file,request,job_id,binding["identity"],read_json(ack))
                except (RuntimeError,ValueError,KeyError,FileNotFoundError):completed=None
                if completed is not None:return  # Reconstruct this exact trial; no new dispatch.
            try:
                confirm_original_stop(state,attempt/"recovery_clearance.json",binding=dict(job_id=job_id,
                    request_identity=identity(request),execution_id=request["execution_id"],attempt=sequence))
            except RuntimeError as exc:raise NativeExecutionError(str(exc)) from exc
            response = read_json(attempt / "native-response.json") if (attempt / "native-response.json").exists() else {}
            publish(attempt / "record.json", dict(execution_id=request["execution_id"], execution_key=key,
                original_execution_manifest=manifest, task_id=manifest["task_id"], seed_id=manifest["seed"],
                source_program_hash=request["bundle"]["program_hash"], attempt_sequence=sequence, origin="real_execution",
                phase=request["phase"].removeprefix("ours_"), terminal_label="UNKNOWN", trusted_terminal=False,
                process_tree_stopped=True,stop_evidence=dict(request=str(request_file),request_identity=identity(request),job_id=job_id,
                    terminal=state["result"]),stop_receipt=str(jobs.directory(job_id)/"result.json"),
                failure_phase=response.get("trial", {}).get("failure_phase"), error="resident trial interrupted"))
            return
        state = jobs.query(job_id)
        if state["state"] != "terminal" or state["result"]["process_stop_cause"] != "cancelled":
            return
        job = jobs.directory(job_id)
        dispatch = read_json(job / "request.json")
        if (dispatch["job_id"] != job_id
                or dispatch["request"]["argv"][-1] != str(request_file)
                or request["execution_id"] != identity(dict(job_id=job_id, root=str(root)))
                or request["task"]["task_id"] != manifest["task_id"] or request["seed"] != manifest["seed"]
                ):
            raise RuntimeError("cancelled native attempt does not match its stopped supervisor")
        from .resident_slots import confirm_original_stop
        try:confirm_original_stop(state,attempt/"recovery_clearance.json",binding=dict(job_id=job_id,
            request_identity=identity(request),execution_id=request["execution_id"],attempt=sequence))
        except RuntimeError as exc:raise NativeExecutionError(str(exc)) from exc
        publish(attempt / "record.json", dict(execution_id=request["execution_id"], execution_key=key,
                original_execution_manifest=manifest, task_id=manifest["task_id"], seed_id=manifest["seed"],
                source_program_hash=request["bundle"]["program_hash"], attempt_sequence=sequence, origin="real_execution",
                phase=request["phase"].removeprefix("ours_"), terminal_label="UNKNOWN", trusted_terminal=False,
                process_tree_stopped=True, stop_evidence=dict(request=str(request_file),request_identity=identity(request),
                    job_id=job_id,terminal=state["result"]),
                stop_receipt=str(job / "result.json"), error="native job cancelled"))

    @staticmethod
    def missing_new_capture(record, manifest):
        previous = record["original_execution_manifest"].get("capture_requirements", {})
        current = manifest.get("capture_requirements", {})
        if previous == current:
            return False
        from .reference_bindings import resolve
        from .monitor import checkpoints

        source = load_trace(record,verify_files=False)
        from .monitor import load_monitor
        actual = load_monitor(source["monitor_ref"],data=source.read(source["monitor_ref"]),read=source.read)["calls"] if source.get("monitor_ref") else source["tool_call_index"]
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
            cached = self._lookup(manifest)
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
                isolated = False
                if stopped["terminal_label"] == "UNKNOWN" and self.resume:
                    from .resident_slots import confirm_original_stop,bound_dispatch
                    request_file=attempt/"request.json"
                    request=read_json(request_file) if request_file.exists() else None
                    evidence=stopped.get("stop_evidence",{})
                    if (request is None or evidence.get("request_identity")!=identity(request)
                            or stopped.get("execution_key")!=key or stopped.get("attempt_sequence")!=sequence
                            or stopped.get("task_id")!=manifest["task_id"] or stopped.get("seed_id")!=manifest["seed"]
                            or stopped["execution_id"]!=request["execution_id"]
                            or stopped["source_program_hash"]!=request["bundle"]["program_hash"]
                            or stopped["phase"]!=request["phase"].removeprefix("ours_")
                            or execution_key(request["execution_manifest"])!=key):
                        raise NativeExecutionError("original UNKNOWN request evidence incomplete or mismatched")
                    if (attempt/"resident_dispatch.json").exists():
                        dispatch=bound_dispatch(request_file)
                        if dispatch["job_id"]!=evidence.get("job_id"):raise NativeExecutionError("UNKNOWN service identity changed")
                    from robolab.benchmark.process_job import ProcessJobs,_fingerprint
                    jobs=ProcessJobs(Path(request["experiment_root"])/"native-jobs")
                    job_id=evidence.get("job_id")
                    original_spec=read_json(jobs.directory(job_id)/"request.json")
                    state=jobs.query(job_id)
                    terminal=state.get("result",{})
                    if (original_spec["job_id"]!=job_id or terminal.get("request_identity")!=_fingerprint(original_spec)
                            or evidence.get("terminal") and evidence["terminal"]!=terminal):
                        raise NativeExecutionError("original job/terminal evidence mismatch")
                    if not (attempt/"resident_dispatch.json").exists() and original_spec["request"]["argv"][-1]!=str(request_file):
                        raise NativeExecutionError("original single request dispatch mismatch")
                    try:
                        confirm_original_stop(state,attempt/"recovery_clearance.json",
                            binding=dict(job_id=evidence.get("job_id"),request_identity=identity(request),execution_id=stopped["execution_id"],
                                         attempt=sequence))
                        isolated=True
                    except RuntimeError as exc:raise NativeExecutionError(str(exc)) from exc
                if not (
                    self.resume and stopped["terminal_label"] == "UNKNOWN"
                    and stopped["trusted_terminal"] is False and isolated
                    and stopped["execution_key"] == key and stopped["attempt_sequence"] == sequence
                    and stopped["task_id"] == manifest["task_id"] and stopped["seed_id"] == manifest["seed"]
                    and execution_key(stopped["original_execution_manifest"]) == key
                ):
                    raise RuntimeError("incomplete or inconsistent native record: " + str(prior))
                sequence += 1
            finalization_failures = sum(r.get("failure_phase") == "finalization"
                and r["terminal_label"] == "UNKNOWN" for r in self.records(manifest))
            if finalization_failures > FINALIZATION_RETRIES:
                raise NativeExecutionError("finalization retry limit exhausted: " + str(directory),
                                           finalization_retries_remaining=0)
            attempt = attempts / str(sequence)
            prior = attempt / "record.json"
            original_request=read_json(attempt/"request.json") if (attempt/"request.json").exists() else None
            source_program=bundle["program_hash"]
            if original_request is not None:
                if execution_key(original_request['execution_manifest'])!=key:
                    raise NativeExecutionError('original pending request physical identity mismatch')
                source_program=original_request['bundle']['program_hash']
            record = self.run_trial(bundle, manifest, attempt, sequence)
            if record["execution_key"] != key or record["attempt_sequence"] != sequence:
                raise ValueError("executor returned a mismatched execution identity")
            if (
                record["task_id"] != manifest["task_id"]
                or record["seed_id"] != manifest["seed"]
                or record["source_program_hash"] != source_program
                or original_request is not None and record['execution_id']!=original_request['execution_id']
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
                remaining = (FINALIZATION_RETRIES-finalization_failures
                             if record.get("failure_phase") == "finalization" else None)
                raise NativeExecutionError("interrupted native job: " + str(prior),
                                           finalization_retries_remaining=remaining)
            return record, [record["execution_id"]]


def bundle_execution_manifest(bundle, task_manifest):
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
    return manifest


def run_native_slots(jobs, cache, run_seed):
    """Drain faults before recovery; finalization gets two retries per physical key."""
    from concurrent.futures import ThreadPoolExecutor
    from queue import Empty, Queue
    from threading import Event, Lock
    from robolab.benchmark.cuda_mps import MpsResourceUnavailable, quarantined_mps_gpus, recover_quarantined_mps

    def run_slot(slot):
        from .resident_slots import SLOT
        SLOT.set(slot)
        completed = []
        queue = queues[str(cache.gpus[slot])]
        while True:
            with dispatch:
                if stopping.is_set():
                    return completed, None
                try:
                    job = queue.get_nowait()
                except Empty:
                    return completed, None
            try:
                completed.append(run_seed(job))
            except BaseException as exc:
                with dispatch:
                    stopping.set()
                if isinstance(exc,(NativeExecutionError, MpsResourceUnavailable)):
                    return completed, exc
                raise

    general_recoveries = 0
    while True:
        stopping, dispatch = Event(), Lock()
        # Preserve each seed's GPU, while sharing its queue among that GPU's
        # workers. Fast slots can take remaining work from slow seed groups.
        queues = {str(gpu): Queue() for gpu in cache.gpus}
        for job in jobs:
            gpu = cache.gpus[(job[2] - 1) % cache.workers]
            queues[str(gpu)].put(job)
        results = []
        errors = []
        if cache.workers == 1:
            from .resident_slots import SLOT
            token = SLOT.set(0)
            try:
                completed,error = run_slot(0)
            finally:
                SLOT.reset(token)
            results.extend(completed)
            if error is not None:
                errors.append(error)
        else:
            with ThreadPoolExecutor(max_workers=cache.workers) as workers:
                for completed,error in workers.map(run_slot,range(cache.workers)):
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
        finalization_errors = [error for error in errors
            if getattr(error, "finalization_retries_remaining", None) is not None]
        exhausted = [error for error in finalization_errors if error.finalization_retries_remaining <= 0]
        if exhausted:
            raise exhausted[0]
        # Quarantine withdrawals share the finalization fault's coordinator;
        # they do not consume another seed's separate infrastructure allowance.
        general_errors = [error for error in errors if error not in finalization_errors
            and not (finalization_errors and isinstance(error, MpsResourceUnavailable))]
        if general_errors:
            if general_recoveries:
                raise general_errors[0]
            general_recoveries += 1
        # Join slots before coordinated recovery. Unconfirmed clients remain
        # quarantined; recovery must stop their original identities first.
        for gpu in gpus:
            recover_quarantined_mps(gpu)
        if retirement_error:
            retire()  # Require explicit stopped identities after MPS recovery.
        cache.resume = True


def execute_wave(programs, incumbent, task_manifest, seeds, cache, *, seen_execution_ids):
    """Return a full same-cohort view; incomplete outcomes cannot form a wave."""
    from .builder import Builder
    unique = {b["program_hash"]: b for b in ([incumbent] if incumbent else []) + list(programs)}
    unique = {key: Builder.verify(bundle) for key, bundle in unique.items()}
    manifests = {key: bundle_execution_manifest(bundle, task_manifest) for key, bundle in unique.items()}
    cohorts, records = {}, []

    def run_seed(job):
        key, bundle, seed = job
        manifest = dict(manifests[key], seed=seed)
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
