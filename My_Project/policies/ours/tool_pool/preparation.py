"""A2 host capability: frozen requests, resumable sampling and read-only publication."""
import hashlib
import time
from collections import Counter
from pathlib import Path

from .ours_public_api import public_context

from .storage import encode, identity, locked, publish, read_json
from .context_index import ContextIndex, ordered_entries, load_source

SAMPLER = "balanced-outcome-program-demand-v1"


def preparation_error(reason_code, message, *, domain="preparer"):
    error = ValueError(message)
    error.reason_code, error.error_domain = reason_code, domain
    return error


def problem_capability(capability, workspace, problem_id=None, *, submission=None):
    """Use only the single immutable problem issued by the Host."""
    from .delivery import problem_entry
    if capability.get("role") != "A2":
        raise ValueError("problem preparation requires A2")
    row = read_json(Path(workspace) / "inputs/problem.json")
    row = problem_entry(dict(problems=[row]), row["id"])
    if row != capability["problem"] or problem_id not in (None, row["id"]):
        raise ValueError("issued problem identity changed")
    return capability


def preparation_revision():
    return identity({name:hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                     for name in ("preparation.py","context_index.py")})


def draft(root, stage, q, *, public_operations=None):
    from .validation import authoring_preflight
    authoring_preflight(root, ('target.json','prepare_inputs.py'))
    from .agent import regular_file, submission_json, DeliveryError
    from .delivery import python_entries, text_list
    target = submission_json(root, "target.json")
    from .validation import io_contract, context_binding_contract
    if "input_delivery" in target:
        raise DeliveryError("/input_delivery: Host-derived contract field must not be declared in target")
    if "context_bindings" in target:
        try:
            context_binding_contract(target["context_bindings"], public_operations)
        except ValueError as exc:
            exc.reason_code, exc.error_domain = "input_binding_invalid", "input_binding"
            raise
    try:
        io = io_contract(target)
    except ValueError as exc:
        exc.reason_code, exc.error_domain = "goal_contract_invalid", "target"
        raise
    if target.get("defer") or not isinstance(target.get("objective"), str) or not target["objective"].strip():
        raise preparation_error("goal_contract_invalid", "target.json needs an objective", domain="target")
    target = {k:v for k,v in target.items() if k not in ("Q", "primary_Q", "target_id")}
    target["context_operations"] = text_list(target.get("context_operations"), "context_operations")
    if not target["context_operations"] or any(not op.strip() for op in target["context_operations"]):
        raise DeliveryError("context_operations must list nonempty exact recorded operation names")
    prepare = regular_file(root, "prepare_inputs.py").read_text()
    try:
        python_entries(prepare, ("prepare_inputs",))
    except ValueError as exc:
        exc.reason_code, exc.error_domain = "preparer_validation_error", "preparer"
        raise
    contract = dict(primary_Q=q, Q=[q], objective=target["objective"], **io)
    if "context_bindings" in target:
        contract["input_delivery"] = "explicit"
    target = dict(target, target_id=identity([stage, target]), primary_Q=q, Q=[q])
    return dict(target=target, prepare=prepare, contract=contract)


def bound_context(index, anchor, declarations):
    """Assemble one anchor and its Host-selected public bindings once."""
    value = index.load(anchor, source=False)
    if "public_bindings" in value["context"]:
        raise ValueError("anchor context already contains reserved public_bindings")
    bindings, manifest = {}, dict(anchor=dict(index.public_entry(anchor),
        trace_ref=anchor["trace_ref"], trace_sha256=anchor["trace_sha256"]), bindings={})
    loaded = {anchor["entry_id"]:value["context"]}
    for role, resolved in index.resolve_bindings(anchor, declarations).items():
        entry = resolved["entry"]
        public = {k:v for k,v in resolved.items() if k!="entry"}
        if resolved["status"]=="available" and entry["entry_id"] not in loaded:
            loaded[entry["entry_id"]] = index.load(entry, source=False)["context"]
        public["context"] = loaded[entry["entry_id"]] if resolved["status"]=="available" else None
        bindings[role] = public
        manifest["bindings"][role] = dict({k:v for k,v in resolved.items() if k!="entry"},
            entry=dict(index.public_entry(entry),trace_ref=entry["trace_ref"],trace_sha256=entry["trace_sha256"])
                if entry is not None else None)
    return dict(value, context=dict(value["context"], public_bindings=bindings)), manifest


def verify_binding_cases(index, cases, declarations):
    """Use the same selection and source checks for complete-cache and freeze reuse."""
    entries = {row["entry_id"]:row for row in index}
    for case in cases:
        anchor = entries[case["binding_manifest"]["anchor"]["entry_id"]]
        context, manifest = bound_context(index, anchor, declarations)
        if manifest != case["binding_manifest"] or identity(context["context"]) != identity(case["context"]):
            raise RuntimeError("frozen binding sources or public context changed")


def prepare(capability, workspace, cancelled):
    """No agent path/command arguments. All host addresses come from the issuer."""
    from .sandbox import IsolatedCalls
    from .views import evidence_ref, link_object, mount_ref, snapshot, value_schema
    began = time.monotonic()
    cfg = capability
    root, workspace = Path(cfg["root"]), Path(workspace)
    with locked(root / "prepare.lock"):
        from .agent import require_active_stage
        require_active_stage(workspace.parent)
        from .evaluation_repair import validate_frozen_draft
        validate_frozen_draft(workspace.parent,workspace/'outputs/submission')
        if cancelled is not None and cancelled.is_set():
            raise InterruptedError("A2 preparation cancelled")
        submission = workspace / "outputs/submission" / cfg.get("submission_relative", "")
        catalog = cfg.get("public_operations")
        request = draft(submission, cfg["direction_stage"], cfg["q"], public_operations=catalog)
        declarations = request["target"].get("context_bindings")
        if declarations is not None and catalog is None:
            raise ValueError("context_bindings preparation requires the complete public_operations catalog")
        if catalog is not None:
            request["public_operations"] = sorted(catalog)
        if "problem" in cfg:
            request["problem"] = cfg["problem"]
            request["problem_identity"] = cfg["problem_identity"]
        request["source_packet_identity"] = cfg.get("source_packet_identity")
        index = ContextIndex(cfg["source_index"])
        if index.digest != cfg["source_identity"]:
            raise RuntimeError("frozen source index changed")
        operations = {cfg["operation_aliases"].get(op, op) for op in request["target"]["context_operations"]}
        unknown = operations - {r["operation"] for r in index}
        if unknown:
            raise preparation_error("input_binding_invalid", "context_operations contains unknown recorded operations: " + ", ".join(sorted(unknown)))
        calls = IsolatedCalls(root / "offline", python=cfg["python"],
                              execution_seconds=cfg["execution_seconds"], cancelled=cancelled,
                              stage_subtask=True, parent_budget_path=cfg.get("parent_budget_path"))
        dependencies = calls.semantic_identity()
        request.update(source_identity=index.digest, preparation_revision=preparation_revision(), sampler=SAMPLER, sampling_seed=cfg["sampling_seed"],
                       limits=dict(python=cfg["python"], execution_seconds=cfg["execution_seconds"]),
                       stage=cfg["stage"], dependencies=dependencies)
        version = identity(request)
        frozen = root / "prepared.json"
        attempt = root / "versions" / version
        publish(attempt / "request.json", request)
        previous = read_json(attempt / "prepared.json") if (attempt / "prepared.json").is_file() else None
        alias = workspace / "inputs" / cfg.get("bundle_path", "prepared_bundle.json")
        if previous and frozen.is_file() and alias.is_file() and read_json(frozen) == previous and identity(read_json(alias)) == previous["bundle_identity"]:
            if declarations is not None:
                load_prepared(cfg, submission)
            return previous["summary"]
        complete = attempt / "complete.json"
        if complete.exists():
            result = read_json(complete)
            if declarations is not None:
                verify_binding_cases(index, result["cases"], declarations)
        else:
            entries = [r for r in index if r["operation"] in operations]
            cases, exclusions, accepted_ids = [], [], set()
            binding_counts = {role:Counter() for role in declarations or {}}
            sampler = ordered_entries(entries, sampling_seed=cfg["sampling_seed"], stage=cfg["stage"])
            row = next(sampler, None)
            while row is not None:
                context=None
                if cancelled is not None and cancelled.is_set():
                    raise InterruptedError("A2 preparation cancelled")
                progress = attempt / "progress" / (row["entry_id"] + ".json")
                binding_manifest = None
                if declarations is not None:
                    context, binding_manifest = bound_context(index, row, declarations)
                    for role, binding in context["context"]["public_bindings"].items():
                        binding_counts[role][binding["status"]] += 1
                if progress.exists():
                    trial = read_json(progress)
                    if declarations is not None and trial.get("binding_manifest") != binding_manifest:
                        raise RuntimeError("preparation binding sources changed")
                else:
                    if context is None:
                        context = index.load(row, source=False)
                    unavailable = [role+":"+binding["status"] for role,binding in
                        (context["context"]["public_bindings"] if declarations is not None else {}).items()
                        if declarations[role]["required"] and binding["status"]!="available"]
                    response = dict(status="input_unavailable",error="required public bindings unavailable: "+", ".join(unavailable)) if unavailable else calls.execute("prepare", request["prepare"], {"inputs": public_context(context["context"])})
                    if response["status"] == "ok" and (not isinstance(response["output"], dict) or response["output"].get("__ours_type__", "dict") != "dict"):
                        response = dict(status="error", error="prepare_inputs must return an input dictionary")
                    trial = publish(progress, dict(entry=row, response=response,
                        **(dict(binding_manifest=binding_manifest) if declarations is not None else {})))
                if trial["entry"] != row:
                    raise RuntimeError("preparation progress entry changed")
                response = trial["response"]
                ok = response["status"] == "ok"
                if ok:
                    from .validation import validate_input
                    try:
                        validate_input(response["output"], request["contract"]["input_schema"])
                    except ValueError as exc:
                        exc.reason_code, exc.error_domain = "preparer_input_invalid", "preparer"
                        raise
                elif response["status"] != "input_unavailable":
                    if response["status"] == "infrastructure_error":
                        raise RuntimeError("preparer infrastructure error: " + str(response.get("error")))
                    raise preparation_error("preparer_execution_error", "preparer execution error: " + str(response.get("error", response["status"])))
                if ok:
                    c = context if context is not None else index.load(row, source=False)
                    case_id = identity([version, row["entry_id"], binding_manifest, response["output"]]
                        if declarations is not None else [version, row["entry_id"], response["output"]])
                    if case_id in accepted_ids:
                        ok = False
                        exclusions.append(dict(entry_id=row["entry_id"], status="duplicate"))
                    else:
                        accepted_ids.add(case_id)
                        cases.append(dict(c, case_id=case_id, canonical_seed_id=c["seed"],
                                          source_context_ref=[c["execution_id"], c["capture_id"]], inputs=response["output"],
                                          **(dict(binding_manifest=binding_manifest) if declarations is not None else {}),
                                          source_ref=dict(file=row["trace_ref"], sha256=row["trace_sha256"])))
                else:
                    exclusions.append(dict(entry_id=row["entry_id"], status=response["status"], error=response.get("error"),
                                           traceback=response.get("traceback")))
                try:
                    row = sampler.send(ok)
                except StopIteration:
                    row = None
            result = dict(version=version, cases=cases, exclusions=exclusions, attempted=len(cases)+len(exclusions))
            if declarations is not None:
                result["binding_counts"] = {role:dict(counts) for role,counts in binding_counts.items()}
            publish(complete, result)
        store = Path(cfg["object_store"])
        files, preview, schemas, sources = {}, [], {}, {}
        prefix = cfg.get("publication_prefix", "prepared") + "/" + version
        evidence_key,evidence=None,None
        for n, c in enumerate(result["cases"], 1):
            record = {k: v for k, v in c.items() if k not in ("inputs", "context", "source_ref")}
            for field in ("inputs", "context"):
                record[field + "_ref"] = evidence_ref(store, public_context(c[field]) if field == "context" else c[field])
                mount_ref(store, files, record[field + "_ref"])
            ref = c["source_ref"]
            if ref["sha256"] not in sources:
                sources[ref["sha256"]] = load_source(ref)
            from .facts import SealedEvidence
            if evidence_key!=ref['sha256']:
                evidence_key,evidence=ref['sha256'],SealedEvidence(sources[ref['sha256']])
            snapshots = snapshot(sources[ref["sha256"]], c["capture_id"], c["execution_id"],evidence=evidence,store=store)
            fact = f"snapshots/{c['execution_id']}/{c['capture_id']}/facts.json"
            record["snapshot_file"] = fact if fact in snapshots else None
            files.update(snapshots)
            name = prefix + f"/case_{n:02d}.json"
            files[name] = encode(record)
            layout = value_schema(c["inputs"])
            sid = identity(layout)
            schemas[sid] = layout
            preview.append(dict(case_ref=f"case_{n:02d}", case_id=c["case_id"], file=name,
                                seed=c["seed"], operation=c["context"].get("operation"), input_schema=sid))
        seeds = sorted({c["seed"] for c in result["cases"]})
        source_seed_count = len({r["seed"] for r in index})
        public_summary = dict(ok=True, preparation_version=version, case_count=len(preview),
            seeds=seeds, seed_counts=dict(sorted(Counter(str(c["seed"]) for c in result["cases"]).items())),
            source_seed_count=source_seed_count, seed_coverage=len(seeds)/source_seed_count if len(index) else 0.,
            exclusion_counts=dict(sorted(Counter(e["status"] for e in result["exclusions"]).items())),
            attempted=result["attempted"], index_path="inputs/"+prefix+"/bundle.json",
            field_schemas_path="inputs/"+prefix+"/bundle.json", errors_path="inputs/"+prefix+"/errors.json")
        if declarations is not None:
            public_summary["binding_counts"] = result["binding_counts"]
            public_summary["binding_counts_scope"] = "attempted_sampling_entries"
            accepted_counts = {role:Counter() for role in declarations}
            same_capture = Counter()
            for case in result['cases']:
                groups = {}
                for role, bound in case['binding_manifest']['bindings'].items():
                    accepted_counts[role][bound['status']] += 1
                    entry = bound.get('entry')
                    if bound['status']=='available' and entry and entry.get('execution_id') and entry.get('capture_id'):
                        groups.setdefault((entry['execution_id'],entry['capture_id']),[]).append(role)
                for roles in groups.values():
                    if len(roles)>1:same_capture[','.join(sorted(roles))] += 1
            public_summary['accepted_bindings'] = dict(scope='accepted_cases',case_count=len(result['cases']),
                counts={r:dict(c) for r,c in accepted_counts.items()},same_capture_groups=dict(same_capture))
        bundle = dict(version=version, preview=preview, input_schemas=schemas, summary=public_summary,
                      input_schemas_kind="sample_structure_preview_not_contract",
                      material_files=sorted(files),
                      prepare_sha256=hashlib.sha256(request["prepare"].encode()).hexdigest(),
                      target=request["target"], preparation_contract=request["contract"])
        if "problem" in request:
            bundle["problem"] = request["problem"]
        files[prefix + "/bundle.json"] = encode(bundle)
        files[prefix + "/errors.json"] = encode(result["exclusions"])
        for name, data in files.items():
            link_object(store, workspace / "inputs" / name, data)
        timing_rows = [read_json(p) for p in (root/"offline/calls").glob("*/parent_timing.json")]
        summary = dict(public_summary, diagnostics=dict(elapsed_seconds=time.monotonic()-began,
                       filtered_context_count=sum(r["operation"] in operations for r in index),
                       isolated_call_count=len(timing_rows),
                       isolated_wall_seconds=sum(r["wall_seconds"] for r in timing_rows),
                       elapsed_scope="current successful invocation; frozen summary is reused"))
        # Empty inputs remain an explicit failed preparation, never a frozen preview.
        if preview:
            if previous:
                summary = previous["summary"]
            prepared = dict(version=version, request=request, result=str(complete),
                            result_identity=identity(result), summary=summary,
                            bundle=prefix + "/bundle.json", bundle_identity=identity(bundle))
            publish(attempt / "prepared.json", prepared)
            from robolab.benchmark.model_policy import _json
            alias = workspace / "inputs" / cfg.get("bundle_path", "prepared_bundle.json")
            if alias.is_symlink() or alias.resolve().parent != alias.parent.resolve() or any(p.is_symlink() for p in alias.parents):
                raise ValueError("indirect preparation publication")
            import os
            from uuid import uuid4
            pending = alias.with_name("." + alias.name + "." + uuid4().hex)
            os.link(workspace / "inputs" / prepared["bundle"], pending)
            try:
                os.replace(pending, alias)
                descriptor = os.open(alias.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(descriptor)
                finally:
                    os.close(descriptor)
            finally:
                if pending.exists():
                    pending.unlink()
            _json(frozen, prepared)
        elif any(e["status"] != "input_unavailable" for e in result["exclusions"]):
            return dict(summary, ok=False, error="no valid input; correct the draft and explicitly retry")
        else:
            from robolab.benchmark.model_policy import _json
            _json(root / "no_compatible.json", dict(version=version, summary=summary))
        return summary


def verify_prepared_request(capability, submission):
    """Original freeze checks without materializing any case/source trace."""
    cfg = capability
    fixed = cfg.get("preparation_version")
    root = Path(cfg["root"])
    alias = Path(cfg["workspace"]) / "inputs" / cfg.get("bundle_path", "prepared_bundle.json")
    head = root / ("versions/" + fixed + "/prepared.json" if fixed else "prepared.json")
    if not fixed and not head.exists():
        if alias.exists():
            raise preparation_error("publication_incomplete", "Preparation alias exists without its head; explicitly run prepare_cases.")
        raise preparation_error("preparation_required", "No preparation has been published; run prepare_cases first.")
    frozen = read_json(head)
    if fixed and frozen["version"] != fixed:
        raise RuntimeError("fixed preparation version identity changed")
    from .sandbox import IsolatedCalls
    if (frozen["request"]["dependencies"] != IsolatedCalls.semantic_identity()
            or frozen["request"]["preparation_revision"] != preparation_revision()):
        raise RuntimeError("prepared execution/helpers version changed; use the original runtime")
    if not fixed:
        version_file = root / "versions" / frozen["version"] / "prepared.json"
        if (not version_file.is_file() or read_json(version_file) != frozen or not alias.is_file()
                or identity(read_json(alias)) != frozen["bundle_identity"]):
            raise preparation_error("publication_incomplete", "Preparation head/alias publication is incomplete; explicitly run prepare_cases.")
    current = draft(submission, cfg["direction_stage"], cfg["q"], public_operations=cfg.get("public_operations"))
    if frozen["request"].get("public_operations") != (sorted(cfg["public_operations"]) if "public_operations" in cfg else None):
        raise ValueError("prepared public operation authorization changed")
    if "problem" in cfg and (frozen["request"].get("problem") != cfg["problem"]
            or frozen["request"].get("problem_identity") != cfg["problem_identity"]):
        raise ValueError("problem metadata differs from prepared version")
    if frozen["request"].get("source_packet_identity") != cfg.get("source_packet_identity"):
        if fixed:
            raise RuntimeError("fixed preparation source packet identity changed")
        raise preparation_error("preparation_stale", "Source packet identity changed; prepare the authorized current inputs.")
    if any(current[k] != frozen["request"][k] for k in ("target", "prepare", "contract")):
        if fixed:
            raise RuntimeError("fixed preparation target/preparer changed")
        raise preparation_error("preparation_stale", "Run prepare_cases for the current target/preparer.")
    if frozen["request"]["source_identity"] != cfg["source_identity"]:
        if fixed:
            raise RuntimeError("fixed preparation authorized source changed")
        raise preparation_error("preparation_stale", "Authorized source changed; prepare the current inputs.")
    return current, frozen


def load_prepared(capability, submission):
    current, frozen = verify_prepared_request(capability, submission)
    result = read_json(frozen["result"])
    if identity(result) != frozen["result_identity"]:
        raise RuntimeError("prepared result integrity failure")
    sources, cases = {}, []
    declarations = current["target"].get("context_bindings")
    if declarations is not None:
        index = ContextIndex(capability["source_index"])
        if index.digest != capability["source_identity"] or index.digest != frozen["request"]["source_identity"]:
            raise RuntimeError("frozen source index changed")
        verify_binding_cases(index, result["cases"], declarations)
    for case in result["cases"]:
        ref = case["source_ref"]
        if ref["sha256"] not in sources:
            sources[ref["sha256"]] = load_source(ref)
        cases.append({k:v for k,v in case.items() if k != "source_ref"} | {"source":sources[ref["sha256"]]})
    return current, cases, frozen["version"]
