"""Stage-local Host receipts over frozen bytes and the injected shared checker.

Receipts and successful candidate caches live outside the Agent workspace. Local
CLI reports are diagnostics only. No score, Pool admission or repair turn here.
"""
import hashlib
import json
import os
from pathlib import Path

from .storage import identity, locked, publish, read_json


def manifest(directory, *, excluded=(), names=None):
    directory = Path(directory)
    if directory.is_symlink():
        raise ValueError("indirect check directory")
    paths = []
    resolved = directory.resolve()
    candidates = directory.rglob("*") if names is None else (directory / name for name in names)
    for path in sorted(candidates):
        if path.resolve() != resolved / path.relative_to(directory):
            raise ValueError("indirect check source or path outside issued directory")
        if any(str(path.relative_to(directory)).startswith(prefix) for prefix in excluded):
            continue
        if path.is_symlink():
            raise ValueError("indirect check source: " + str(path.relative_to(directory)))
        if path.is_file():
            paths.append(path)
        elif names is not None:
            raise ValueError("registered check input is missing: " + str(path.relative_to(directory)))
    from .checksums import FileDigests
    digests, result = {}, {}
    for path in paths:
        stat = path.stat()
        inode = stat.st_dev, stat.st_ino
        if inode not in digests:
            digests[inode] = FileDigests()(path)
        result[str(path.relative_to(directory))] = digests[inode]
    # Verification hashes actual content. Concurrent read-only hardlink
    # publication changes ctime/nlink, and must not be mistaken for a write.
    # This memo exists only for this read; final verification hashes again.
    return result


def binding(capability, submission, problem_id=None):
    from .agent import stage_runtime_revision
    from .sandbox import IsolatedCalls
    revision = stage_runtime_revision()
    if "validator_revision" in capability and capability["validator_revision"] != revision:
        raise RuntimeError("issued validator changed; use the original stage runtime")
    workspace = Path(capability["workspace"])
    # Published diagnostics are not scientific inputs to another check.
    problem = None
    if capability["role"] == "A2":
        from .preparation import problem_capability, verify_prepared_request
        cfg = problem_capability(capability, workspace, problem_id)
        problem = cfg["problem"]
        problem_id = problem["id"]
        _, prepared = verify_prepared_request(cfg, Path(submission))
        from .delivery import a2_submission, A2_PREPARED_FILES
        if a2_submission(read_json(Path(submission) / "submit.json"))["status"] != "prepared":
            raise ValueError("self_test requires submit.json prepared")
        names = list(A2_PREPARED_FILES)
        if (Path(submission) / "direction_notes.json").exists():
            names.append("direction_notes.json")
        sources = manifest(submission, names=names)
        issued = read_json(workspace.parent / "capability.json")
        stable = {name.removeprefix("inputs/") for name in issued["files"]
                  if name.startswith("inputs/") and not name.startswith("inputs/prepared/")}
        bundle_name = prepared["bundle"] if cfg.get("preparation_version") else cfg["bundle_path"]
        bundle = read_json(workspace / "inputs" / bundle_name)
        selected = stable | set(bundle["material_files"])
        inputs = manifest(workspace / "inputs", names=selected)
        inputs[cfg["bundle_path"]] = manifest(workspace / "inputs", names=[bundle_name])[bundle_name]
    else:
        sources = manifest(submission)
        inputs = manifest(workspace / "inputs", excluded=("checks/",))
    return dict(stage=capability["stage"], role=capability["role"], problem_id=problem_id, problem=problem,
        preparation_version=prepared["version"] if problem else None,
        problem_identity=capability.get("problem_identity"), source_identity=capability.get("source_identity"),
        sources=sources, inputs=inputs, validator_revision=revision,
        isolation=IsolatedCalls.semantic_identity(), python=capability["python"],
        dependency_lock=capability.get("dependency_lock"), environment_version=capability.get("environment_version"),
        resources=dict(execution_seconds=300, memory_mb=4096, max_bytes=32 * 1024 * 1024),
        rng_seed=0, mode={"A2":"critic_contract", "A3":"hard_smoke", "A4":"program_contract", "A5":"pool_format"}[capability["role"]])


def receipt_for(capability, submission, problem_id=None):
    expected = binding(capability, submission, problem_id)
    key = identity(expected)
    path = Path(capability["workspace"]).parent / "host_checks/receipts" / (key + ".json")
    if not path.is_file():
        if capability.get("preparation_version"):
            raise RuntimeError("original fixed-version Host self_test receipt is missing")
        error = ValueError("missing or stale Host self_test receipt; check the final bytes in the active stage")
        error.reason_code, error.error_domain = "receipt_required", "critic"
        raise error
    receipt = read_json(path)
    if receipt["binding"] != expected or receipt.get("passed") is not True or receipt.get("state") != "complete" or receipt.get("returncode") != 0:
        raise RuntimeError("Host self_test receipt is inconsistent with the final bytes")
    return receipt


def delivery_capability(capability, submission):
    """Pin final acceptance to the original passing receipt, never a mutable head."""
    submission=Path(submission)
    delivery=read_json(submission.parent / "delivery.json")
    from .delivery import A2_PREPARED_FILES
    names=set(A2_PREPARED_FILES)
    if "direction_notes.json" in delivery["files"]:names.add("direction_notes.json")
    sources={name:delivery["files"][name] for name in names}
    matches=[]
    for path in (Path(capability["workspace"]).parent / "host_checks/receipts").glob("*.json"):
        receipt=read_json(path);bound=receipt["binding"]
        if (bound["stage"]==capability["stage"] and bound["sources"]==sources and
                bound["problem_identity"]==capability["problem_identity"] and
                bound["source_identity"]==capability["source_identity"]):
            matches.append(bound["preparation_version"])
    if len(set(matches))!=1:
        raise ValueError("missing or ambiguous current-byte receipt for the original delivery")
    return dict(capability,preparation_version=matches[0])


def require_receipts(capability, submission):
    if capability["role"] == "A1":
        return
    if capability["role"] == "A2":
        from .delivery import a2_submission
        if a2_submission(read_json(Path(submission) / "submit.json"))["status"] == "blocked":
            return
        if (Path(submission).parent / "delivery.json").is_file():
            capability=delivery_capability(capability, submission)
    receipt_for(capability, submission)


def stage_status(capability, problem_id=None):
    """A read-only projection; publication repair requires explicit prepare_cases."""
    if capability.get("role") != "A2":
        raise ValueError("stage_status requires A2")
    from .preparation import problem_capability, verify_prepared_request
    from .agent import final_stage_delivery
    cfg = problem_capability(capability, capability["workspace"], problem_id)
    result = dict(problem_id=cfg["problem"]["id"], prepared=False, input_contract_frozen=False,
        receipt_status="not_checked", status="not_prepared", stage_closed=False)
    final = final_stage_delivery(Path(cfg["workspace"]).parent)
    if final is not None:
        result.update(stage_closed=True, status=final["status"])
        if final["status"] != "accepted":
            return result
        from .delivery import a2_submission
        status = a2_submission(read_json(final["submission"] / "submit.json"))["status"]
        if status == "blocked":
            return dict(result, status="accepted_blocked")
        fixed = delivery_capability(cfg, final["submission"])
        receipt = receipt_for(fixed, final["submission"])
        return dict(result, status="accepted_prepared", prepared=True, input_contract_frozen=True,
            preparation_version=fixed["preparation_version"], receipt_status="passed",
            details_file=receipt["public"].get("details_file"))
    submission = Path(cfg["workspace"]) / "outputs/submission"
    try:
        _, prepared = verify_prepared_request(cfg, submission)
    except ValueError as exc:
        code = getattr(exc, "reason_code", None)
        if code not in ("publication_incomplete", "preparation_stale", "preparation_required"):
            raise
        return dict(result, status="not_prepared" if code == "preparation_required" else code,
            reason_code=code, error_domain=exc.error_domain, error=str(exc))
    result.update(prepared=True, preparation_version=prepared["version"], status="prepared_no_valid_check")
    from .delivery import a2_submission
    if not (submission / "submit.json").is_file() or a2_submission(read_json(submission / "submit.json"))["status"] != "prepared":
        return result
    try:
        receipt = receipt_for(cfg, submission)
    except ValueError as exc:
        if getattr(exc, "reason_code", None) != "receipt_required":
            raise
        return result
    return dict(result, status="checked_current_bytes", receipt_status="passed", details_file=receipt["public"].get("details_file"))


def run(capability, workspace, arguments, cancelled=None):
    from robolab.benchmark.process_job import ProcessJobs, _process_identity
    from .views import link_object
    role = capability["role"]
    if role == "A1":
        raise ValueError("A1 has no scientific self_test")
    problem_id = capability.get("problem", {}).get("id")
    if arguments:
        raise ValueError(role + " self_test takes no arguments; A3 uses only frozen smoke_case_ids")
    workspace = Path(workspace)
    if role == "A2":
        from .agent import require_active_stage
        require_active_stage(workspace.parent)
    source = workspace / "outputs/submission"
    expected = binding(capability, source, problem_id)
    key = identity(expected)
    host = workspace.parent / "host_checks"
    store = host / "objects"
    path = host / "receipts" / (key + ".json")
    with locked(host / "check.lock"):
        if path.is_file():
            receipt = receipt_for(capability, source, problem_id)
            return dict(receipt["public"], cached=True)
        # Unique attempt: failed/cancelled/incomplete calls are never cached as pass.
        from uuid import uuid4
        root = host / "runs" / (key + "_" + uuid4().hex[:8])
        clone = root / "workspace"
        for field, origin in (("inputs", workspace / "inputs"), ("outputs/submission", source)):
            names = expected["inputs"] if field == "inputs" else expected["sources"]
            for name, digest in names.items():
                if field == "inputs":
                    # Already read-only issued objects: share their immutable
                    # inode rather than copying case arrays into another store.
                    target = clone / field / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    os.link(origin / name, target)
                    continue
                data = (origin / name).read_bytes()
                if hashlib.sha256(data).hexdigest() != digest:
                    raise RuntimeError("self_test source changed while freezing")
                link_object(store, clone / field / name, data)
        from .agent import checker_runtime_files
        for name, file in checker_runtime_files().items():
            link_object(store, clone / "inputs" / name, file)
        cache, cache_keys = {}, {}
        if role == "A3":
            from .delivery import candidate_names
            names = candidate_names(read_json(source / "submit.json")["candidates"])
            for name in names:
                candidate_binding = dict(expected, sources={n:h for n,h in expected["sources"].items()
                    if n.startswith(name + "/") and n != name + "/card.json"})
                candidate_key = cache_keys[name] = identity(candidate_binding)
                prior = host / "candidate_cache" / (candidate_key + ".json")
                if prior.is_file():
                    old = read_json(prior)
                    if old["binding"] != candidate_binding or old["result"].get("passed") is not True:
                        raise RuntimeError("invalid Host candidate check cache")
                    cache[name] = old["result"]
            publish(clone / "inputs/trusted_check_cache.json", cache)
        args = [capability["python"], "-B", "inputs/self_test.py", role, "outputs/submission", "--out", "outputs/self_test/check"]
        from robolab.benchmark.readonly_evidence import bind_task_tmp
        bind_task_tmp(clone, root / "scratch")
        (root / "jail").mkdir()
        launcher = Path(__file__).resolve().parents[3] / "robolab/benchmark/landlock_exec.py"
        # The local checker assumes the same enclosing PID/network/mount jail
        # as Agent Bash. Host execution must establish that boundary too.
        args = [capability["python"], "-B", str(launcher), "--root", str(clone),
                "--sandbox-root", str(root / "jail"), "--", *args]
        from robolab.benchmark.workspace_tools import _tool_environment
        environment = _tool_environment(clone, temporary_directory=root / "scratch")
        environment.update(HOME=str(root / "home"), PYTHONDONTWRITEBYTECODE="1",
                           OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")
        jobs = ProcessJobs(root / "jobs")
        request = dict(argv=args, cwd=str(clone), budget_owner="stage_subtask", resource_seconds=600,
            parent_owner=_process_identity(os.getpid()), parent_budget_path=capability["parent_budget_path"],
            inherit_environment=False, environment=environment)
        for folder in ("home", "scratch"):
            (root / folder).mkdir(parents=True, exist_ok=True)
        jobs.submit(key, request)
        while True:
            state = jobs.wait(key, cancelled=cancelled, observe_seconds=30)
            if state["state"] == "running":
                continue
            if state["state"] != "terminal":
                raise RuntimeError("Host self_test supervisor did not reach terminal")
            terminal = state["result"]
            break
        if not terminal["process_tree_stopped"]:
            raise RuntimeError("Host self_test process cleanup unconfirmed")
        if terminal["process_stop_cause"] == "cancelled":
            raise InterruptedError("Host self_test cancelled")
        summary_path = clone / "outputs/self_test/check/summary.json"
        summary = read_json(summary_path) if summary_path.is_file() else dict(state="incomplete", passed=False,
            failures=[dict(message="checker produced no complete summary")])
        passed = terminal.get("returncode") == 0 and terminal["process_stop_cause"] == "returned" and summary.get("state") == "complete" and summary.get("passed") is True
        if binding(capability, source, problem_id) != expected:
            raise RuntimeError("submission or fixed inputs changed during self_test")
        detail = "checks/" + root.name + ".json"
        # The full report is read-only published evidence, not the trusted receipt.
        diagnostics = []
        detail_paths = sorted(summary_path.parent.glob("check_*.json"))
        for p in detail_paths:
            diagnostics.append(read_json(p))
        link_object(store, workspace / "inputs" / detail, __import__("json").dumps(dict(summary=summary, details=diagnostics), allow_nan=False).encode())
        failures = []
        for failure in summary.get("failures", [])[:5]:
            failure = dict(failure)
            old_detail = failure.pop("detail_file", None)
            if old_detail:
                failure["details_pointer"] = "/details/" + str(next(i for i,p in enumerate(detail_paths) if str(p) == old_detail))
            failure["details_file"] = "inputs/" + detail
            failures.append(failure)
        public = dict(passed=passed, state=summary["state"], returncode=terminal.get("returncode"),
            source_version=key, checked_sources=expected["sources"],
            cached=False, mode=expected["mode"], details_file="inputs/" + detail,
            failures=failures, not_tested=summary.get("not_tested", []),
            not_run=dict(count=len(summary.get("not_run", [])), checks=summary.get("not_run", [])[:8]),
            candidates=[{k:c[k] for k in ("candidate", "passed", "executed_cases", "cached", "case_count")}
                for c in summary.get("candidates", [])])
        if role == "A2":
            from collections import Counter
            public["case_coverage"] = dict(Counter(r["evaluation_status"] for r in summary.get("case_plan", [])))
            public["preparation_version"] = expected["preparation_version"]
            public["functional_calibration"] = summary.get("functional_calibration", [])
        receipt = dict(binding=expected, passed=passed, state=summary["state"], returncode=terminal.get("returncode"),
            terminal=terminal, summary=summary, public=public)
        publish(root / "receipt.json", receipt)
        if passed:
            publish(path, receipt)
        if role == "A3" and summary.get("state") == "complete":
            for candidate in summary.get("candidates", []):
                if candidate["passed"]:
                    name = candidate["candidate"]
                    cb = dict(expected, sources={n:h for n,h in expected["sources"].items() if n.startswith(name + "/") and n != name + "/card.json"})
                    cached_path = host / "candidate_cache" / (cache_keys[name] + ".json")
                    if not cached_path.exists():
                        publish(cached_path, dict(binding=cb, result=candidate))
        return public
