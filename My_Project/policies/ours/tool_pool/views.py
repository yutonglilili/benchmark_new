"""Project immutable case boundaries into stage-scoped, read-only mounts."""

import errno
import hashlib
import os
from itertools import count
from pathlib import Path
from .storage import encode, identity, publish_bytes, read_json


def store_object(store, data):
    src = store / hashlib.sha256(data).hexdigest()
    return publish_bytes(src, data)


def link_object(store, dst, value):
    if isinstance(value, Path) and value.parent == store:
        src = value
    else:
        src = store_object(store, value.read_bytes() if isinstance(value, Path) else value)
    dst.parent.mkdir(parents=True, exist_ok=True)
    source_inode = src
    for replica in count(1):
        try:
            os.link(source_inode, dst)
            return dst
        except OSError as exc:
            if exc.errno == errno.EEXIST or (exc.errno == errno.EMLINK and os.path.lexists(dst)):
                if dst.is_symlink() or not dst.samefile(source_inode) and dst.read_bytes() != src.read_bytes():
                    raise RuntimeError("stage object identity changed")
                return dst
            if exc.errno != errno.EMLINK:
                raise
        # Share the next immutable inode among writers after this one fills.
        source_inode = publish_bytes(store.parent / "link_replicas" / src.name / str(replica), src.read_bytes())


def evidence_ref(store, value, suffix="json"):
    src = store_object(store, encode(value) if suffix == "json" else value.encode())
    return {"file": f"payloads/{src.name}.{suffix}", "sha256": src.name}


def mount_ref(store, files, ref):
    digest = ref["sha256"]
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest) or ref["file"] not in (
        f"payloads/{digest}.json", f"payloads/{digest}.py"
    ):
        raise RuntimeError("invalid stored evidence reference")
    files[ref["file"]] = store / digest


def mount_result(shared, files, name, path):
    files[name] = path
    record = read_json(path)
    for key in ("inputs_ref", "output_ref", "measurements_ref", "error_ref", "traceback_ref"):
        if key in record:
            mount_ref(shared / "objects", files, record[key])


def bootstrap_summary(wave, contexts):
    """Public observation examples from the latest completed wave."""
    seeds, examples = [], {}
    for row in sorted(wave["rows"], key=lambda r: r["seed"]):
        seed = {k: row[k] for k in ("seed", "execution_id", "task_outcome", "progress")}
        seeds.append(seed)
        outcome = row["task_outcome"]
        if outcome not in examples:
            calls = row["calls"]
            examples[outcome] = dict(seed=seed["seed"], call_count=len(calls),
                                     last_calls=[{k: c[k] for k in ("call_no", "call_site", "status")}
                                                 for c in calls[-8:]])
    operations,example_bytes,sources = {},{},{}
    included = {row["execution_id"] for row in seeds}
    for c in contexts:
        if c["execution_id"] not in included:
            continue
        if hasattr(contexts, "load"):
            if c["operation"] in operations:
                continue
            c = contexts.load(c,sources=sources)
        ctx = c["context"]
        op = ctx.get("operation")
        if isinstance(op,str) and op not in example_bytes:example_bytes[op]=encode(ctx)
        if not isinstance(op, str) or "observation" not in ctx or op in operations:
            continue
        value = ctx["observation"]
        layout = {"type": type(value).__name__}
        if isinstance(value, dict):
            if "__ours_type__" in value:
                layout = {"type": value["__ours_type__"]}
            else:
                layout["field_count"] = len(value)
                layout["fields"] = sorted(value)[:12]
        elif isinstance(value, list):
            layout["length"] = len(value)
            layout["item_types"] = [v.get("__ours_type__", "dict") if isinstance(v, dict)
                                    else type(v).__name__ for v in value[:6]]
        operations[op] = dict(seed=c["seed"], capture_id=c["capture_id"], observation=layout,
                              context_fields=sorted(ctx),
                              positional_args=len(ctx["args"]) if isinstance(ctx.get("args"), list) else None,
                              keyword_names=sorted(ctx["kwargs"]) if isinstance(ctx.get("kwargs"), dict) else None)
    return dict(seeds=seeds, examples_by_task_outcome=examples, public_operations=operations),{op:data for op,data in example_bytes.items() if op in operations}


def direction_trace(trace, direction, monitor):
    from collections import Counter
    from .records import effects_for

    effects = effects_for(trace, direction)
    subjects = {i for effect in effects for i in effect["subjects"]}
    points = subjects | {e["checkpoint_ref"] for e in effects if e.get("checkpoint_ref")}
    raw_calls = monitor.get("calls", [])
    events = {i for e in effects for i in e.get("consumer_event_ids", [])}
    for c in raw_calls:
        if c["invocation_id"] in subjects:
            events.update(event["checkpoint"] for event in c.get("consumers", []))
    for c in raw_calls:
        for event in c.get("consumers", []):
            if event["checkpoint"] in events:
                points.add(event["checkpoint"])
                points.update(event["uses"])
                points.update(op["capture_id"] for op in event["operations"])

    for c in raw_calls:
        if c["invocation_id"] in points or c.get("parent_invocation") in points:
            points.add(c["invocation_id"])
            capture = c.get("context", {}).get("capture_id")
            if capture:
                points.add(capture)
    for invocation, capture in public_captures(monitor).items():
        if capture in points:
            points.add(invocation)
        elif invocation in points:
            points.add(capture)
    calls = [dict(c, consumers=[e for e in c.get("consumers", []) if e["checkpoint"] in events])
             for c in raw_calls if c["invocation_id"] in points]
    contexts = [c for c in monitor.get("contexts", []) if c["capture_id"] in points]
    row = {k: trace[k] for k in ("task_id", "program_id", "execution_id", "seed", "task_outcome", "progress")}
    row.update(total_calls=len(trace["calls"]), call_status_counts=dict(Counter(c["status"] for c in trace["calls"])),
               total_effects=len(trace["effects"]), effect_status_counts=dict(Counter(e["status"] for e in trace["effects"])),
               direction=direction, effects=effects,
               calls=[{k: v for k, v in c.items() if k != "evaluation_ref"}
                      for c in trace["calls"] if c["invocation_id"] in points])
    return row, dict(calls=calls, contexts=contexts), points


def public_captures(monitor):
    calls = [c for c in monitor.get("calls", []) if "scope" not in c and c["status"] == "returned"]
    contexts = [c for c in monitor.get("contexts", []) if c["operation"] != "initial_observation"]
    if [c["operation"] for c in contexts] != [c["call_site"] for c in calls]:
        return {}
    return {c["invocation_id"]: ctx["capture_id"] for c, ctx in zip(calls, contexts)}


def direction_attachments(native, monitor, points, *, store=None):
    """Join both complete ordered public-operation logs before granting any attachment."""
    import json
    from robolab.agent_tools.agent_evidence import _walk_file_records, _walk_observation_references
    from .monitor import observation_data

    entries = [Path(p) for p in native.get("files", {}) if p.endswith("/agent_evidence/evidence-index.jsonl")]
    if len(entries) != 1:
        return {}, []
    index = entries[0]
    records = [json.loads(line) for line in native.read(index).splitlines() if line.strip()]
    calls = [c for c in monitor.get("calls", []) if "scope" not in c]
    if [r["tool_id"] for r in records] != [c["version"] for c in calls]:
        return {}, []
    captures = public_captures(monitor)
    paths, selected = {}, []
    for record, call in zip(records, calls):
        capture = captures.get(call["invocation_id"])
        if capture not in points and call["invocation_id"] not in points:
            continue
        manifest = record["manifest"]
        selected.append(dict(invocation_id=call["invocation_id"], capture_id=capture, manifest=manifest))
        pending = [manifest]
        while pending:
            name = pending.pop()
            if name in paths:
                continue
            path = index.parent / name
            if Path(name).is_absolute() or ".." in Path(name).parts or str(path) not in native["files"]:
                continue
            content=native.read(path)
            if path.suffix != ".json":
                paths[name] = store_object(store,content) if store else content
                continue
            data = observation_data(json.loads(content))
            paths[name] = encode(data)
            pending.extend(r["path"] for r in _walk_file_records(data))
            pending.extend(_walk_observation_references(data))
    return paths, selected


def snapshot(source, capture, execution, *, evidence=None, store=None):
    index = source.get("private_fact_index")
    if not index:
        return {}
    path = Path(index)
    from .facts import SealedEvidence
    evidence=evidence or SealedEvidence(source)
    index_data = evidence.index
    row = index_data["calls"].get(identity(capture))
    if not row:
        return {}
    prefix = "snapshots/" + execution + "/" + capture
    files = {}
    facts = {"root": "inputs/" + prefix, "execution_id": execution, "call_id": capture,
             "entity_aliases": index_data.get("entity_aliases", {})}
    for phase in ("before", "after"):
        if phase not in row:
            continue
        sample = row[phase]
        facts[phase] = sample
        if "historical_ik" in sample:
            from .facts import ik_files

            files.update(
                {prefix + "/ik/" + name: src for name, src in ik_files(sample["historical_ik"], path, source,evidence=evidence).items()}
            )
        for q in sample["queries"]:
            if q["status"] != "ok":
                continue
            manifest = Path(q["manifest"])
            if manifest.is_absolute() or ".." in manifest.parts:
                raise RuntimeError("invalid snapshot path")
            for name, sha in q["files_sha256"].items():
                rel = manifest.parent / name
                src = path.parent / rel
                if (
                    not src.resolve().is_relative_to(path.parent.resolve())
                    or sha != source["files"].get(str(src))
                ):
                    raise RuntimeError("snapshot payload integrity error")
                data=evidence.bytes(src)
                files[prefix + "/" + str(rel)] = store_object(store,data) if store else data
    files[prefix + "/facts.json"] = encode(facts)
    root = Path(__file__).resolve().parent.parent
    for name, src in [
        ("snapshot", root / "inner/snapshot.py"),
        ("privileged_measurements", root / "inner/measurements.py"),
        ("pose_api", root / "pose_api.py"),
    ]:
        files[name + ".py"] = src
    return files


def value_schema(value, depth=0):
    """Describe published values without displaying values or decoding array payloads."""
    import numpy as np

    if isinstance(value, np.ndarray):
        return dict(type="ndarray", shape=list(value.shape), dtype=str(value.dtype))
    if depth >= 5:
        return dict(type=value.get("__ours_type__", "dict") if isinstance(value, dict) else type(value).__name__, fields_omitted=True)
    if isinstance(value, dict):
        kind = value.get("__ours_type__")
        if kind == "ndarray":
            import ast
            import base64
            try:
                prefix = base64.b64decode(value["npy"][:24])
                version = prefix[6:8]
                start = 10 if version == b"\x01\x00" else 12
                length = int.from_bytes(prefix[8:start], "little")
                chars = ((start + length + 2) // 3) * 4
                header = base64.b64decode(value["npy"][:chars])[start:start + length]
                fields = ast.literal_eval(header.decode("utf-8" if version == b"\x03\x00" else "latin1"))
                return dict(type="ndarray", shape=list(fields["shape"]), dtype=str(np.dtype(fields["descr"])))
            except (ValueError, KeyError, TypeError, SyntaxError) as exc:
                return dict(type="ndarray", layout_unavailable=type(exc).__name__)
        if kind == "dict":
            return value_schema(value["items"], depth)
        if kind in ("list", "tuple"):
            result = value_schema(value["items"], depth)
            return dict(result, type=kind)
        if kind in ("bytes", "float"):
            return dict(type=kind)
        return dict(type=kind or "dict", fields={k: value_schema(v, depth + 1)
                    for k, v in sorted(value.items()) if k != "__ours_type__"})
    if isinstance(value, (list, tuple)):
        sample = value[:8]
        types = sorted({v.get("__ours_type__", "dict") if isinstance(v, dict) else type(v).__name__ for v in sample})
        return dict(type=type(value).__name__, length=len(value), item_types=types,
                    sampled_items=len(sample))
    return dict(type=type(value).__name__)


def stage_overview(stage, role, packet, documents):
    """Pure projection of this authorized packet, with no history interpretation."""
    required = {
        "A12": ["problems.json", "problems/pXX/target.json", "problems/pXX/prepare_inputs.py", "problems/pXX/critic.json", "problems/pXX/critic.py", "problems/pXX/critic_fixtures.jsonl"],
        "A3": ["submit.json", "<candidate>/tool.py", "<candidate>/card.json"],
        "A4": ["<program>/policy.py", "<program>/tool_requirements.json"],
        "A5": ["pool_update.json"],
    }
    paths = {}
    for key in ("current_program", "target_file", "contract_file", "prepare_source_ref", "critic_file",
                "critic_code_ref", "execution_stats_file", "current_feedback", "reference_profiles_file",
                "execution_baseline_file", "matrix_file", "dependency_graph_file", "formal_tools_file", "candidates_file", "global_package"):
        value = packet.get(key)
        if isinstance(value, str):
            paths[key] = value
        elif isinstance(value, dict) and isinstance(value.get("file"), str):
            paths[key] = value["file"]
    paths.update(packet.get("stage_interface", {}))
    tools = []
    for kind in ("formal_tools", "candidates"):
        for version, entry in sorted(documents.get(kind, {}).items()):
            impl = entry.get("implementation", {})
            contract = entry.get("contract", {})
            card = entry.get("card", {})
            short = dict(alias=entry.get("selection_name", entry.get("name", version)),
                         name=str(card.get("name", entry.get("name", "")))[:160],
                         signature=entry.get("signature", "run(inputs)" if not entry.get("locked") else None),
                         details_file=packet[kind + "_file"], details_key=version, kind=kind)
            if entry.get("selection_module_file"):
                short["module_file"] = entry["selection_module_file"]
            for key in ("unit", "frame"):
                if key in contract:
                    short[key] = contract[key]
            if impl.get("code_file"):
                short["code_file"] = impl["code_file"]
            tools.append(short)
    # Global roles never gain case access through the directory.
    case_field = "cases" if role == "A3" else None
    cases = [{key: row[key] for key in ("case_ref", "case_id", "file", "seed", "operation", "input_schema")
              if key in row} for row in packet.get(case_field, [])] if case_field else []
    return dict(stage=stage, role=role, direction=packet.get("primary_Q"),
                task_instruction=packet.get("task_instruction"), direction_overview=packet.get("direction_overview",{}),
                required_submission_files=required[role], entrypoints=paths, tools=tools, cases=cases,
                input_schemas={},
                input_schemas_file=packet.get("input_schemas_file") if case_field else None,
                note="Directory of this packet only; no conversation memory or test reports.")


def task_packet(stage, role, packet, documents, material):
    """One deterministic decision entry, strictly projecting already granted files."""
    import ast
    import json
    overview = stage_overview(stage, role, packet, documents)
    facts = {}
    def add(name, value, source, version=None):
        facts[name] = dict(value=value, source=source, scope=stage, version=version)
        if value is None:
            facts[name]["unavailable_reason"] = "not supplied in this authorized stage"
    def document(name):
        ref = packet.get(name)
        path = ref.get("file") if isinstance(ref, dict) else ref
        if not path or path not in material:
            return None
        data = material[path]
        return json.loads(data.read_bytes() if isinstance(data, Path) else data)
    add("objective", dict(task=packet.get("task_instruction"), problem=packet.get("problem"),
        target=documents.get("target"), contract=documents.get("contract")), "inputs/stage_context.json", packet.get("preparation_version"))
    add("deliverables", overview["required_submission_files"], "Host stage contract")
    add("results", documents.get("matrix", []), packet.get("matrix_file", "inputs/stage_context.json"))
    add("feedback", document("current_feedback"),
        packet.get("current_feedback", "inputs/stage_context.json"))
    matrix = documents.get("matrix", [])
    outcomes = {}
    for row in matrix[-1] if matrix else []:
        item = outcomes.setdefault(row["program_id"], dict(executions=0, outcomes={}))
        item["executions"] += 1
        status = row["task_outcome"]
        item["outcomes"][status] = item["outcomes"].get(status, 0) + 1
    add("program_results", outcomes, packet.get("matrix_file", "inputs/stage_context.json"))
    tools = []
    for kind in ("formal_tools", "candidates"):
        for version, entry in sorted(documents.get(kind, {}).items()):
            impl = entry.get("implementation", {})
            tools.append(dict(version=version, alias=entry.get("selection_name", entry.get("name")),
                signature=entry.get("signature", "run(inputs)"), locked=entry.get("locked", False),
                contract=impl.get("contract", entry.get("contract")), card_judgment=entry.get("card", {}),
                use_plan=entry.get("use_plan"), dependencies=impl.get("public_dependencies", []),
                code_file=impl.get("code_file"), prepare_file=impl.get("prepare_file"),
                source=packet[kind + "_file"]))
    add("tools", tools, "authorized formal_tools/candidates", [t["version"] for t in tools])
    current = packet.get("current_program")
    locations = []
    if current and current["file"] in material:
        data = material[current["file"]]
        source = data.read_bytes() if isinstance(data, Path) else data
        locations = [dict(name=n.name, line=n.lineno) for n in ast.walk(ast.parse(source))
                     if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    add("program", dict(entry=current, functions=locations, inherited_aliases=packet.get("inherited_aliases", {})),
        current["file"] if current else "inputs/stage_context.json", current.get("program_id") if current else None)
    add("baseline", document("execution_baseline_file"), packet.get("execution_baseline_file"))
    add("tool_usage", document("tool_usage_file"), packet.get("tool_usage_file"))
    add("problem_summaries", packet.get("problem_summaries", []), "inputs/stage_context.json")
    add("references", documents.get("reference_profiles", {}), packet.get("reference_profiles_file"))
    critic = documents.get("critic", {})
    add("critic", dict(interfaces=dict(classify_case="classify_case(case, api) -> {evaluation_status, reason}",
        evaluate="evaluate(output, case, api) -> {score, ready, measurements}",
        check_effect="check_effect(event, api) -> {status, measurements, reason}"),
        parameters=critic.get("parameters"), references=critic.get("references"), effect_checkers=critic.get("effect_checkers")),
        packet.get("critic_file", "inputs/critic_template.py"))
    add("directions", packet.get("direction_overview", {}), "inputs/stage_context.json")
    smoke_schemas = {r.get("input_schema") for r in overview["cases"] if r["case_id"] in packet.get("smoke_case_ids", [])}
    add("cases", dict(smoke_case_ids=packet.get("smoke_case_ids"),
        smoke_coverage=packet.get("smoke_coverage"), input_schemas={k:v for k,v in documents.get("input_schemas", {}).items() if k in smoke_schemas},
        case_plan=packet.get("case_plan"), registered=overview["cases"]), "inputs/stage_context.json", packet.get("preparation_version"))
    add("maintenance_evidence", packet.get("maintenance_evidence", []), "Host deduplicated wave statistics")
    examples = dict(reader="python inputs/packet_reader.py --sections objective results tools",
        self_test={"A12": 'self_test({"problem_id":"p01"})', "A3":"self_test({})", "A4":"self_test({})", "A5":"self_test({})"}[role])
    if role in ("A12", "A3"):
        args = "'case_01', problem_id='p01'" if role == "A12" else "'case_01'"
        examples["case_reader"] = "from packet_reader import read_case; r=read_case(" + args + "); case,api,diagnostics=r.case,r.api,r.diagnostics"
    if role == "A4":
        examples["integration"] = "context=tools.latest_observation()\nwith tools.effect(context) as scope:\n    value=scope.call(exact_alias)\n    # Consume value in real public actions inside this scope."
    if role == "A12":
        examples["output_schema"] = dict(normal={"type":"number"}, rejection={"type":"null"})
        examples["critic_fixture"] = dict(id="better", role="better", case_ref="case_01", output=1,
            expected=dict(score_min=1, ready=True))
    return dict(stage=stage, role=role, facts=facts, entrypoints=overview["entrypoints"], examples=examples,
        stop_condition="Current final bytes have a passed Host self_test receipt; submit and stop.",
        detail_scope="Only this packet's authorized evidence; raw files remain available by reference.")
