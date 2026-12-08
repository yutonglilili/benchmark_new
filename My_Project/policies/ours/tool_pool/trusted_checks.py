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
    if capability["role"] == "A12":
        from .delivery import problem_entry
        problem = problem_entry(read_json(Path(submission) / "problems.json"), problem_id)
        prefix = "problems/" + problem_id + "/"
        sources = {prefix+n:h for n,h in manifest(Path(submission)/"problems"/problem_id).items()}
        issued = read_json(workspace.parent / "capability.json")
        stable = {name.removeprefix("inputs/") for name in issued["files"]
                  if name.startswith("inputs/") and not name.startswith("inputs/prepared/")}
        bundle_name = "prepared/" + problem_id + "/bundle.json"
        bundle = read_json(workspace / "inputs" / bundle_name)
        selected = stable | set(bundle["material_files"]) | {bundle_name}
        inputs = manifest(workspace / "inputs", names=selected)
    else:
        sources = manifest(submission)
        inputs = manifest(workspace / "inputs", excluded=("checks/",))
    return dict(stage=capability["stage"], role=capability["role"], problem_id=problem_id, problem=problem,
        sources=sources, inputs=inputs, validator_revision=revision,
        isolation=IsolatedCalls.semantic_identity(), python=capability["python"],
        dependency_lock=capability.get("dependency_lock"), environment_version=capability.get("environment_version"),
        resources=dict(execution_seconds=300, memory_mb=4096, max_bytes=32 * 1024 * 1024),
        rng_seed=0, mode={"A12":"critic_contract", "A3":"hard_smoke", "A4":"program_contract", "A5":"pool_format"}[capability["role"]])


def receipt_for(capability, submission, problem_id=None):
    expected = binding(capability, submission, problem_id)
    key = identity(expected)
    path = Path(capability["workspace"]).parent / "host_checks/receipts" / (key + ".json")
    if not path.is_file():
        raise ValueError("missing or stale Host self_test receipt; check the final bytes in the active stage")
    receipt = read_json(path)
    if receipt["binding"] != expected or receipt.get("passed") is not True or receipt.get("state") != "complete" or receipt.get("returncode") != 0:
        raise ValueError("Host self_test did not pass for the final bytes")
    return receipt


def require_receipts(capability, submission):
    if capability["role"] == "A12":
        from .delivery import problem_manifest
        for row in problem_manifest(read_json(Path(submission) / "problems.json")):
            receipt_for(capability, submission, row["id"])
    else:
        receipt_for(capability, submission)


def stage_status(capability, problem_id=None):
    """Read-time A12 projection of existing freezes and Host receipts; no writes."""
    if capability.get("role") != "A12":
        raise ValueError("stage_status is available only to A12")
    allowed=("p01","p02","p03")
    if problem_id is not None and problem_id not in allowed:
        raise ValueError("invalid problem_id")
    workspace=Path(capability["workspace"]);submission=workspace/"outputs/submission"
    declaration=submission/"problems.json"
    from .agent import submission_json
    from .delivery import problem_entry, problem_manifest
    from .preparation import problem_capability, verify_prepared_request
    frozen_ids=sorted(p.parent.parent.name for p in Path(capability["root"]).glob("problems/p*/target_critic/prepared.json") if p.is_file())
    if any(pid not in allowed for pid in frozen_ids):
        raise RuntimeError("invalid Host frozen problem identity")
    if declaration.is_symlink() or submission.resolve()!=workspace.resolve()/"outputs/submission":
        raise ValueError("indirect submission file")
    present=declaration.exists()
    declared=submission_json(submission,"problems.json") if present else {}
    raw=declared.get("problems")
    manifest_valid,manifest_error=None,None
    if present:
        try:
            problem_manifest(declared)
            manifest_valid=True
        except ValueError as exc:
            manifest_valid=False
            manifest_error=dict(error_type=type(exc).__name__,error=str(exc))
    listed={p["id"] for p in raw if isinstance(p,dict) and isinstance(p.get("id"),str) and p["id"] in allowed} if isinstance(raw,list) else set()
    ids=[problem_id] if problem_id else sorted(listed | set(frozen_ids))
    rows=[]
    for pid in ids:
        row=dict(problem_id=pid,prepared=False,receipt_status="not_checked",
                 query=dict(sections=["stage_status"],problem_id=pid))
        matches=[p for p in raw if isinstance(p,dict) and p.get("id")==pid] if isinstance(raw,list) else []
        try:
            if not isinstance(raw,list):raise ValueError("problem declaration is missing")
            problem_entry(declared,pid)
        except ValueError as exc:
            frozen_path=Path(capability["root"])/"problems"/pid/"target_critic/prepared.json"
            if frozen_path.is_file():
                row.update(prepared=True,input_contract_frozen=True,preparation_version=read_json(frozen_path)["version"],receipt_status="invalid")
            rows.append(dict(row,status="declaration_invalid" if matches else "declaration_missing",
                             declaration_error=dict(error_type=type(exc).__name__,error=str(exc))))
            continue
        cfg=problem_capability(capability,workspace,pid)
        frozen_path=Path(cfg["root"])/"prepared.json"
        if not frozen_path.is_file():
            rows.append(dict(row,status="not_prepared"));continue
        row.update(prepared=True,preparation_version=read_json(frozen_path)["version"],
                   input_contract_frozen=True,prepared_query=dict(sections=["prepared"],fields=["version","preview","preparation_contract","summary"],problem_id=pid))
        try:
            verify_prepared_request(cfg,submission/"problems"/pid)
            expected=binding(capability,submission,pid)
        except (ValueError, FileNotFoundError, KeyError, SyntaxError) as exc:
            rows.append(dict(row,status="frozen_declaration_changed",receipt_status="invalid",
                             error_type=type(exc).__name__,error="frozen declaration or current input binding is invalid"));continue
        key=identity(expected);host=workspace.parent/"host_checks"
        receipts=[]
        for path in host.glob("runs/*/receipt.json"):
            receipt=read_json(path)
            if receipt.get("binding",{}).get("problem_id")==pid:
                receipts.append((path.stat().st_mtime_ns,receipt))
        current=[r for _,r in sorted(receipts,key=lambda item:item[0]) if r["binding"]==expected]
        try:
            receipt=receipt_for(capability,submission,pid)
        except ValueError:
            receipt=None
        if receipt is not None:
            row.update(status="checked_current_bytes",receipt_status="passed",not_tested=receipt["public"].get("not_tested",[]),
                       details_file=receipt["public"].get("details_file"))
        elif current:
            receipt=current[-1]
            row.update(status="check_failed" if receipt.get("state")=="complete" else "check_incomplete",
                       receipt_status="failed" if receipt.get("state")=="complete" else "incomplete",
                       details_file=receipt.get("public",{}).get("details_file"))
        elif any(r.get("passed") is True and r.get("state")=="complete" and r.get("returncode")==0 for _,r in receipts):
            row.update(status="changed_after_pass",receipt_status="stale")
        elif any(host.glob("runs/"+key+"_*")):
            row.update(status="check_incomplete",receipt_status="incomplete")
        else:
            row.update(status="prepared_no_valid_check",receipt_status="not_checked")
        rows.append(row)
    return dict(status="derived_from_existing_bindings" if present else "not_declared",problems=rows,
                manifest_valid=manifest_valid,manifest_error=manifest_error,
                problem_count=len(raw) if isinstance(raw,list) else None,
                frozen_problem_ids=frozen_ids, final_manifest_acceptance="not_performed_by_stage_status",
                unlisted_frozen_problem_ids=sorted(set(frozen_ids)-listed) if isinstance(raw,list) else None,
                zero_problem_route="submit manifest for Host acceptance; no scientific self_test" if manifest_valid is True and raw==[] and not frozen_ids else None,
                scope="Current declarations/frozen requests/Host receipts only. manifest_valid checks format, not final acceptance; checked_current_bytes applies only to that problem. No scoring or state transitions.")


def run(capability, workspace, arguments, cancelled=None):
    from robolab.benchmark.process_job import ProcessJobs, _process_identity
    from .views import link_object
    role = capability["role"]
    problem_id = arguments.get("problem_id")
    if role == "A12":
        from .preparation import problem_capability
        problem_capability(capability, workspace, problem_id)
        if set(arguments) != {"problem_id"}:
            raise ValueError("A12 self_test takes only problem_id and validates the complete submitted problem")
    elif arguments:
        raise ValueError(role + " self_test takes no arguments; A3 uses only frozen smoke_case_ids")
    workspace = Path(workspace)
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
        if role == "A12":
            # Only the current declaration is a scientific dependency. The
            # complete manifest is validated once when accepting the stage.
            publish(clone / "outputs/submission/problems.json", dict(problems=[expected["problem"]]))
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
        if role == "A12":
            args += ["--problem-id", problem_id]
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
            candidates=[{k:c[k] for k in ("candidate", "passed", "executed_cases", "cached", "case_count")}
                for c in summary.get("candidates", [])])
        if role == "A12":
            from collections import Counter
            public["case_coverage"] = dict(Counter(r["evaluation_status"] for r in summary.get("case_plan", [])))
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
