"""Project immutable case boundaries into stage-scoped, read-only mounts."""

import errno
import hashlib
import os
from itertools import count
from pathlib import Path
from .ours_public_api import public_context
from .dependency_core import offline_capability

from .storage import encode, identity, publish_bytes, read_json


A2_GUIDES = {
    "design": ("a2_guide_design", "01_design_evaluation.md"),
    "prepare": ("a2_guide_prepare", "02_prepare_cases.md"),
    "critic": ("a2_guide_critic", "03_critic_verify.md"),
}


def a2_guide_entry(step):
    section, filename = A2_GUIDES[step]
    return dict(section=section, file="inputs/stage/a2_guides/"+filename, query=dict(sections=[section]))


def a2_guide_files():
    """Render once at issuance; the brief and Reader share these exact bytes."""
    import json
    from .authoring import reference_for_step
    files = {}
    steps = list(A2_GUIDES)
    for index, step in enumerate(steps):
        _, filename = A2_GUIDES[step]
        body = (Path(__file__).with_name("prompts")/"a2_guides"/filename).read_text()
        appendix = json.dumps(reference_for_step(step), ensure_ascii=False, indent=2)
        body += "\n## Authoritative format reference\n\n```json\n"+appendix+"\n```\n"
        if index+1 < len(steps):
            body += "\nDirect next-guide query (when entering that activity):\n```json\n"+json.dumps(a2_guide_entry(steps[index+1])["query"])+"\n```\n"
        files[a2_guide_entry(step)["file"].removeprefix("inputs/")] = body.encode()
    return files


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
        ctx = public_context(c["context"])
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
    return row, dict(calls=calls, contexts=contexts,
                     **({"event_order_version":monitor["event_order_version"]} if "event_order_version" in monitor else {})), points


def public_captures(monitor):
    return {c["invocation_id"]: c["capture_id"] for c in monitor.get("calls", []) if "capture_id" in c}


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
    paths, references, selected = {}, {}, []
    for record, call in zip(records, calls):
        capture = captures.get(call["invocation_id"])
        if capture not in points and call["invocation_id"] not in points:
            continue
        manifest = record["manifest"]
        pending, closure = [manifest], set()
        while pending:
            name = pending.pop()
            if name in closure:
                continue
            path = index.parent / name
            if Path(name).is_absolute() or ".." in Path(name).parts or str(path) not in native["files"]:
                continue
            closure.add(name)
            if name not in paths:
                content = native.read(path)
                references[name] = []
                if path.suffix == ".json":
                    original = json.loads(content)
                    data = observation_data(original)
                    # Preserve exact public bytes; private fields retain the original
                    # projection boundary and are identified as a public projection.
                    paths[name] = content if data == original else encode(data)
                    references[name] = list(dict.fromkeys(
                        [r["path"] for r in _walk_file_records(data)] + list(_walk_observation_references(data))))
                else:
                    paths[name] = store_object(store,content) if store else content
            pending.extend(references[name])
        selected.append(dict(invocation_id=call["invocation_id"],capture_id=capture,manifest=manifest,
            files=sorted(closure), references=[dict(source_file=name,original_reference=ref)
                for name in sorted(closure) for ref in references[name] if ref in closure],
            source_sha256={name:native["files"][str(index.parent/name)] for name in sorted(closure)}))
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
    from .delivery import problem_manifest_reference, a2_submission_reference, A2_PREPARED_FILES
    required = {
        "A1": ["problems.json"],
        "A2": ["submit.json"],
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
                required_submission_files=required[role],
                submission_rules=problem_manifest_reference() if role=="A1" else a2_submission_reference() if role=="A2" else None,
                conditional_submission_files=dict(when="submit.status is prepared", files=list(A2_PREPARED_FILES[1:])) if role=="A2" else None,
                entrypoints=paths, tools=tools, cases=cases,
                input_schemas={},
                input_schemas_file=packet.get("input_schemas_file") if case_field else None,
                note="Directory of this packet only; no conversation memory or test reports.")


def task_packet(stage, role, packet, documents, material):
    """One fact object for machine consumption, reader and deterministic brief."""
    import ast
    import json
    overview = stage_overview(stage, role, packet, documents)
    facts = {}
    def add(name, value, source="inputs/stage_context.json", version=None):
        facts[name] = dict(value=value, source=source, scope=stage, version=version)
    def display_refs(value):
        if isinstance(value, list):
            return [display_refs(v) for v in value]
        if isinstance(value, dict):
            result = {k:display_refs(v) for k,v in value.items()}
            if isinstance(result.get("file"),str) and result["file"] in material:
                result["file"] = "inputs/"+result["file"]
            return result
        return value
    def document(name):
        ref = packet.get(name)
        path = ref.get("file") if isinstance(ref, dict) else ref
        if not path or path not in material:
            return None
        data = material[path]
        return display_refs(json.loads(data.read_bytes() if isinstance(data, Path) else data))
    add("objective", dict(task=packet.get("task_instruction"), problem=packet.get("problem"), target=documents.get("target")))
    if "contract" in documents:
        add("contract", documents["contract"], "inputs/" + packet["contract_file"], packet.get("evaluation_version", packet.get("preparation_version")))
    add("deliverables", overview["required_submission_files"], "Host stage contract")
    if role=="A2":
        add("conditional_deliverables", overview["conditional_submission_files"], "Host stage contract")
    if role in ("A1", "A2"):
        add("submission_contract", overview["submission_rules"], "Host delivery parser")
    add("feedback", document("current_feedback"))
    binding = packet.get("record_binding")
    if binding:
        add("record_summary", packet["record_summary"], binding["root"] + "summary.json", binding["packet_id"])
        add("record_binding", {k:v for k,v in binding.items() if k not in ("records", "files")})
    for name in ("program_selection", "previous_maintenance", "previous_analysis", "previous_preparation", "problem_preparation_summary", "evidence_mapping", "public_background", "analysis_summary", "pool_notes", "historical_evaluations", "candidate_associations"):
        if name in packet:
            add(name, packet[name])
    for name in ("execution_summary","context_catalog"):
        if name in packet:add(name,packet[name])
    if "details/public_execution_facts.json" in material:
        file="details/public_execution_facts.json"
        data=material[file]
        raw=data.read_bytes() if isinstance(data,Path) else data
        digest=hashlib.sha256(raw).hexdigest()
        add("execution_details", dict(available_on_request=True,query={"sections":["execution_details"]}),"inputs/"+file,digest)
        facts["execution_details"]["file_ref"]=dict(file="inputs/"+file,sha256=digest)
    if "matrix" in documents:
        matrix = documents["matrix"]
        add("results", matrix, "inputs/" + packet["matrix_file"])
        outcomes = {}
        for row in matrix[-1] if matrix else []:
            item = outcomes.setdefault(row["program_id"], dict(executions=0, outcomes={}))
            item["executions"] += 1
            status = row["task_outcome"]
            item["outcomes"][status] = item["outcomes"].get(status, 0) + 1
        add("program_results", outcomes, "inputs/" + packet["matrix_file"])
    definitions, tools, coordinates = {}, [], {}
    for kind in ("formal_tools", "candidates"):
        for version, entry in sorted(documents.get(kind, {}).items()):
            impl = entry.get("implementation", {})
            alias = entry.get("selection_name", entry.get("name", version))
            contract = impl.get("contract", entry.get("contract"))
            definition = dict(version=version, alias=alias, signature=entry.get("signature", "run(inputs)"),
                locked=entry.get("locked", False), offline=offline_capability(entry), contract=contract, card_judgment=entry.get("card", {}),
                use_plan=entry.get("use_plan"), dependencies=impl.get("public_dependencies", entry.get("dependencies", [])),
                code_file="inputs/"+impl["code_file"] if impl.get("code_file") else None,
                prepare_file="inputs/"+impl["prepare_file"] if impl.get("prepare_file") else None,
                source="inputs/"+packet[kind+"_file"])
            if "side_effect" in entry:
                definition["side_effect"] = entry["side_effect"]
            definitions[alias] = definition
            purpose = entry.get("summary") or entry.get("card", {}).get("name") or (contract or {}).get("description") or (contract or {}).get("returns")
            if role in ("A1", "A2") and isinstance(purpose, str):
                purpose = purpose[:400]
            interface={k:v for k,v in (contract or {}).items() if k not in ("input_schema","output_schema","coordinate_definition")}
            if "coordinate_ref" in (contract or {}):
                key=contract["coordinate_ref"];value=contract["coordinate_definition"]
                if key in coordinates and coordinates[key]!=value:raise ValueError("conflicting coordinate definition: "+key)
                coordinates[key]=value
            if role in ("A1", "A2"):
                interface={k:v for k,v in interface.items() if k in ("input_delivery","frame","quaternion","units","unit","reference_point","coordinate_ref","offset_translation")
                           or k.endswith(("_frame","_frame_id","_unit","_units","_quaternion"))}
            if role=="A4" and kind=="candidates":
                interface={k:v for k,v in interface.items() if k=="input_delivery"}
            tools.append(dict(alias=alias, version=version, signature=definition["signature"], purpose=purpose,
                              locked=definition["locked"], offline=definition["offline"], side_effect=entry.get("side_effect"),
                              interface=interface,
                              dependencies=definition["dependencies"], contract_query=dict(tools=[alias])))
    if coordinates:add("coordinate_definitions",coordinates,"Shared public coordinate contract")
    add("tools", tools, "Host authorized tool registry")
    if role == "A4":
        contracts=[]
        for v,e in sorted(documents.get("candidates",{}).items()):
            entry=definitions[e.get("selection_name",e.get("name",v))]
            contract=entry["contract"]
            contracts.append(dict(entry,contract={k:x for k,x in contract.items() if k!="coordinate_definition"} if contract else None))
        add("candidate_contracts",contracts,"Host immutable candidate contracts")
    current = packet.get("current_program")
    sources, source_texts, locations, program_source_ids = {}, {}, [], []
    source_files = {}
    def source_entry(source_id, file):
        if file in material:
            if file not in source_files:
                data = material[file]
                raw = data.read_bytes() if isinstance(data, Path) else data
                source_files[file] = hashlib.sha256(raw).hexdigest(),raw.decode()
            sha,text = source_files[file]
            sources[source_id] = dict(file="inputs/"+file,sha256=sha)
            source_texts[source_id] = text
            return text
    if current:
        text = source_entry("incumbent", current["file"])
        if text is not None:
            def symbols(nodes, prefix=""):
                for node in nodes:
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        locations.append(dict(name=prefix+node.name, line=node.lineno))
                        symbols(node.body, prefix+node.name+".")
            symbols(ast.parse(text).body)
        for name,file in current.get("business_files",{Path(current["file"]).name:current["file"]}).items():
            key="program:"+name
            source_entry(key,file)
            program_source_ids.append(key)
        if role=="A4":
            add("program_source",dict(program_id=current["program_id"],complete=True,
                files={key:dict(sources[key],source=source_texts[key]) for key in program_source_ids},
                query={"source":"incumbent"}),"Builder verified business source manifest")
        for name,file in current.get("support_files",{}).items():
            source_entry("runtime:"+name,file)
    source_groups={}
    if role in ("A1", "A2", "A4"):
        for source, entry in packet.get("sampled_programs", {}).items():
            group = "sample:" + source
            if source_entry(group, entry["file"]) is None:
                raise ValueError("missing sampled program source: " + source)
            members = []
            for name, file in entry["business_files"].items():
                member = group + ":" + name
                if source_entry(member, file) is None:
                    raise ValueError("missing sampled business source: " + member)
                members.append(member)
            source_groups[group] = members
        add("sampled_programs", [dict(source_program_hash=source,
            **{k:entry[k] for k in ("record_ids", "execution_ids", "view_program_ids")},
            source_query={"source":"sample:"+source}) for source,entry in packet.get("sampled_programs", {}).items()],
            "Builder verified executed business sources for selected records")
        add("trace_sources", [dict(**{k:t[k] for k in ("execution_id", "view_program_id", "source_program_hash")},
            record_id=t["query"]["records"][0], source_query={"source":"sample:"+t["source_program_hash"]})
            for t in packet.get("record_summary", {}).get("traces", [])])
    if role in ("A3","A5"):
        for pid,entry in packet.get("historical_programs",{}).items():
            group="history:"+pid
            source_entry(group,entry["file"])
            members=[]
            for name,file in entry.get("business_files",{Path(entry["file"]).name:entry["file"]}).items():
                key=group+":"+name
                source_entry(key,file)
                members.append(key)
            source_groups[group]=members
    for alias, entry in definitions.items():
        if entry["code_file"]:
            source_entry(alias, entry["code_file"].removeprefix("inputs/"))
    metadata = {k:v for k,v in (current or {}).items() if k not in ("business_files","support_files")}
    if current:metadata["file"]="inputs/"+current["file"]
    add("program", dict(entry=metadata if current else None,functions=locations,
        inherited_aliases=packet.get("inherited_aliases", (current or {}).get("inherited_aliases",{}))))
    if current and "record_summary" in packet:
        covered = any(p["source_program_hash"]==current["program_id"]
                      for p in packet["record_summary"]["sampled_program_statistics"])
        add("incumbent_sample_coverage", dict(source_program_hash=current["program_id"],
            status="sampled" if covered else "outside_sample"))
    if role == "A1":
        add("directions", packet.get("direction_overview", {}))
    if role == "A2":
        from .authoring import reference
        for name in ("authoring.py","critic_math.py","case_data.py"):
            if name not in material:
                raise ValueError("missing required A2 helper: " + name)
            source_entry("helper:"+name,name)
        add("authoring",reference(),"Host authoring/validator shared metadata")
        add("a2_guides",[a2_guide_entry(step) for step in A2_GUIDES],"Issued A2 stage instructions")
        for step in A2_GUIDES:
            entry = a2_guide_entry(step)
            file = entry["file"].removeprefix("inputs/")
            if file not in material:
                raise ValueError("missing required A2 guide: " + file)
            data = material[file]
            raw = data.read_bytes() if isinstance(data,Path) else data
            digest = hashlib.sha256(raw).hexdigest()
            add(entry["section"],raw.decode("utf-8") if step=="design" else dict(available_on_request=True,query=entry["query"]),entry["file"],digest)
            facts[entry["section"]].update(content_type="text/markdown",file_ref=dict(file=entry["file"],sha256=digest))
        add("stage_status",dict(query=dict(sections=["stage_status"]),dynamic=True),"Host current bindings")
        add("baseline", document("execution_baseline_file"))
        add("scene",{k:packet.get(k) for k in ("scene_entity_binding","scene_entity_names","scene_entity_validation")})
        add("directions", packet.get("direction_overview", {}))
        add("references", documents.get("reference_profiles", {}))
        add("reference_capabilities", [{"profile":name, **{k:value[k] for k in ("semantic", "frame", "unit", "subject_kind", "selectors") if k in value}}
            for name,value in sorted(documents.get("reference_profiles", {}).items())])
    if role == "A3":
        from .delivery import candidate_delivery_reference
        add("submission_contract", candidate_delivery_reference(), "Host shared candidate delivery validator")
        add("evaluation", packet.get("evaluation_description", {}), version=packet.get("evaluation_version"))
        add("cases", dict(registered=[dict(r,file="inputs/"+r["file"]) for r in overview["cases"]],
            input_schemas_kind="sample_structure_preview_not_contract", input_schemas=documents.get("input_schemas", {})),
            version=packet.get("preparation_version"))
    if role in ("A4","A5"):
        add("problem_summaries", packet.get("problem_summaries", []))
    if role == "A5":
        add("maintenance_evidence", packet.get("maintenance_evidence", []), "Host deduplicated wave statistics")
        add("tool_usage", document("tool_usage_file"))
    examples = dict(reader='packet_read('+json.dumps({"sections":[n for n in {"A1":["context_catalog"],"A2":["context_catalog"],"A3":["contract","feedback"],"A4":["tools"],"A5":["maintenance_evidence"]}[role] if n in facts] or ["objective"]})+')',
        tools='packet_read('+json.dumps(dict(tools=[next(iter(definitions))]))+')' if definitions else None,
        source='packet_read({"source":"incumbent"})' if "incumbent" in sources else None,
        self_test='self_test({}): 1–5 critic implementation examples' if role=="A2" else None)
    if role=="A2":
        examples.update(prepared_reader='packet_read({"sections":["prepared"],"fields":["version","summary","preview","preparation_contract"]})',status='packet_read({"sections":["stage_status"]})')
        examples.update(guide='packet_read('+json.dumps(a2_guide_entry("design")["query"])+')',
                        self_test_applicability="Only this issued problem can be prepared and checked. A2 alone checks 1–5 examples; formal classification and score-based READY are Host work. Final repair continues this session at most twice.")
    if role in ('A2','A3') and overview['cases']:
        row = overview['cases'][0]
        examples['case_reader'] = 'packet_read('+json.dumps(dict(cases=[row.get('case_ref',row.get('case_id'))],case_fields=['inputs','context']))+')'
    if role in ('A1','A2'):
        catalog = facts.get('context_catalog',{}).get('value',{})
        operations = catalog.get('operations',{}) if isinstance(catalog,dict) else {}
        if operations:
            first = next(iter(operations))
            if isinstance(first,dict): first=first.get('operation')
            if isinstance(first,str):
                examples['materials'] = 'packet_read('+json.dumps(dict(materials=dict(operations=[first]),view='summary'))+')'
    if binding:
        prefix = 'global:' if binding['scope']=='global' else 'direction:'+binding['scope'].split('/')[1]+':'
        examples['records'] = 'packet_read('+json.dumps(dict(records=[prefix+'statistics']))+')'
    if sources:
        examples['source'] = 'packet_read('+json.dumps(dict(source=next(iter(sources))))+')'

    if role == "A4":
        examples["integration"] = "context=tools.latest_observation()\nwith tools.effect(context) as scope:\n    value=scope.call(exact_alias) # or scope.call(exact_alias, inputs=declared_public_inputs)\n    # Consume normal/rejection by the frozen schema and output_handling."
    result = dict(stage=stage, role=role, record_binding=binding, source_groups=source_groups, facts=facts, tool_definitions=definitions, sources=sources, examples=examples,
        available_sections=sorted(facts),query_types=["sections","tools"]+(["records"] if binding else [])+(["source"] if sources else [])+(["cases"] if role in ("A2","A3") else [])+(["materials"] if role in ("A1","A2") else []),program_source_ids=program_source_ids,
        evaluation_version=packet.get("evaluation_version", packet.get("preparation_version")),
        stop_condition=("Submit only problems.json; no scientific self_test." if role=="A1" else "Submit prepared with a current passing receipt." if role=="A2" else
            "Submit the three candidates for formal Host evaluation; no self_test or local candidate execution. Preserve public semantics. Record a scoring conflict in existing card limitations; submit a legal candidate when possible. An impossible contract follows the existing delivery failure path; A3 cannot change evaluation. Only Host may authorize bounded original-A2 implementation repair; delivery/runtime repairs share two continuations and budget, with a new epoch and all-candidate re-evaluation. Low or tied scores never trigger repair." if role=="A3" else "Submit the final deliverables; Host checks their required structure."),
        path_convention="Registered content paths and diagnostic file locations are workspace relative, including inputs/. Recorded path strings inside public observations are data, not read grants. Case api=None for A3; A2 can resolve its own authorized references.")
    if binding:
        first = next(iter(binding["records"]), None)
        if first:
            record = ("global" if binding["scope"] == "global" else "direction:" + binding["scope"].split("/")[1]) + ":" + first
            examples["records"] = 'packet_read({"records":[' + json.dumps(record) + ']})'
    result["source_version"] = identity(result)
    return result


def preparation_brief(value, section):
    """Display only recorded preparation facts; absent statistics remain absent."""
    if not isinstance(value,dict) or 'problems' not in value:return value
    result={k:v for k,v in value.items() if k!='problems'}
    rows=[]
    for index,row in enumerate(value['problems']):
        problem=row.get('problem',{})
        short={k:row[k] for k in ('status','failure','known_issues','search_exit') if k in row}
        short['problem']={k:problem[k] for k in ('id','Q','problem','use_plan') if k in problem}
        goal=problem.get('tool_goal',{})
        if goal:short['function']={k:v for k,v in goal.items() if k not in ('input_schema','output_schema','input_description','output_description','output_handling')}
        short['known_issues_authority']='A2 author judgment, not Host verified function'
        short['candidate_judgment_count']=len(row.get('candidate_issues',[]))
        short['details_query']=dict(sections=[section],fields=['problems'])
        short['details_index']=index
        rows.append(short)
    return dict(result,problems=rows,display_projection=True,full_query=dict(sections=[section]))


def diagnostic_brief(rows):
    """Group published diagnostics without pretending their sample is the case denominator."""
    groups={}
    for index,row in enumerate(rows):
        # Distinct error messages remain distinct; do not merge semantically different failures.
        keys=('version','error_domain','reason_code','evaluation_status','label','json_pointer','error','reason')
        key=identity({k:row[k] for k in keys if k in row})
        if key not in groups:
            groups[key]=dict({k:row[k] for k in keys if k in row},published_diagnostic_count=0,
                representative={k:row[k] for k in ('case_id','result_id','score','actual','expected','measurements','file') if k in row})
        groups[key]['published_diagnostic_count']+=1
    return dict(groups=list(groups.values()),count_scope='published diagnostics only; full official counts are candidate_summaries',full_query=dict(sections=['feedback']))


def feedback_brief(feedback):
    if not feedback:
        return dict(status="no_formal_results",U_ref=None,reference_status="absent")
    candidates=feedback.get("candidate_summaries",[])
    attempts=feedback.get("delivery_attempts",[])
    latest=max([r["inner"] for r in candidates+attempts],default=0)
    selected=[r for r in candidates if r["inner"]==latest or r.get("champion")]
    return dict(evidence_complete_meaning="No unscorable items in the selected plan, not sufficient functional coverage. Inspect quality counts/seeds separately from rejection counts.", status="formal_comparison" if selected else "no_formal_results",epoch_id=feedback.get("epoch_id"),inner=latest,candidate_summaries=selected,
        U_ref=feedback.get("U_ref"),reference_status="recorded" if feedback.get("U_ref") is not None else "absent",
        diagnostic_reference="U_ref is a diagnostic reference among this problem's new candidates. improve/regress/tie compare only against it, not the original tool, current program or real task success; champion is the formal selection result and may differ.",
        delivery_attempts=[r for r in attempts if r["inner"]==latest],
        diagnostics=diagnostic_brief(feedback.get("diagnostics",[])),errors=diagnostic_brief(feedback.get("errors",[])),
        full_query=dict(sections=["feedback"]))


def render_brief(packet, *, context_window=None):
    """Display revision is separate from scientific preparation/epoch identity."""
    import json
    import re
    role = packet["role"]
    selected = {"A1":["program_results", "execution_summary", "context_catalog", "directions", "tools", "submission_contract"],
                "A2":["context_catalog", "evidence_mapping", "public_background", "submission_contract", "coordinate_definitions", "tools", "scene", "reference_capabilities", "a2_guides", A2_GUIDES["design"][0], "conditional_deliverables"],
                "A3":["objective", "contract", "evaluation", "feedback", "coordinate_definitions", "tools", "submission_contract"],
                "A4":["program_results", "execution_summary", "problem_summaries", "candidate_contracts", "coordinate_definitions", "tools"],
                "A5":["objective", "program_results", "execution_summary", "maintenance_evidence", "problem_summaries"]}[role]
    parts = ["# " + role + " stage brief", "Source version: " + packet["source_version"],
             "Evaluation version: " + str(packet["evaluation_version"]), packet["path_convention"]]
    selected = ["objective", "program", "record_binding", "record_summary", "incumbent_sample_coverage",
        "analysis_summary", "candidate_associations", "previous_analysis", "previous_preparation", "problem_preparation_summary", "previous_maintenance", "pool_notes",
        *selected, "program_selection", "program_source", "trace_sources", "sampled_programs"]
    selected = list(dict.fromkeys(selected))
    for name in selected:
        if name in packet["facts"]:
            value=packet["facts"][name]["value"]
            if role=="A2" and name==A2_GUIDES["design"][0]:
                parts.append(value)
                continue
            if name=="record_summary":
                value={k:value[k] for k in ("packet_id","snapshot_id","scope","schema_version","layout_revision","summary_revision","source_waves",
                    "selected_execution_set_id","sampled_records","history_records","official_cohorts",
                    "sampled_program_statistics","coverage","structure","statistics_query") if k in value}
            if name=="feedback":
                value=feedback_brief(value)
            if name in ('previous_preparation','problem_preparation_summary'):
                value=preparation_brief(value,name)
            if role=='A3' and name=='objective':
                problem=value.get('problem') or {}
                target=value.get('target') or {}
                value=dict(task=value.get('task'),problem={k:problem[k] for k in ('id','Q','problem','use_plan') if k in problem},function=target.get('objective'),final_contract_section='contract')
            if role=='A3' and name=='tools':
                value=[{k:row[k] for k in ('alias','version','purpose','signature','offline','contract_query') if k in row} for row in value]
                # The current target's explicit public read dependencies get full contracts once.
                target=packet['facts'].get('objective',{}).get('value',{}).get('target') or {}
                operations=set(target.get('context_operations',[]))
                needed={alias:entry for alias,entry in packet['tool_definitions'].items() if alias in operations or alias.split('@')[0].split('.')[-1] in operations}
                if needed:parts.extend(['## Required dependency contracts',json.dumps(needed,ensure_ascii=False)])
            if role=="A4" and name in ("problem_summaries","candidate_associations"):
                contracts=packet["facts"].get("candidate_contracts",{}).get("value",[])
                refs={c["version"]:"candidate_contracts/"+str(i)+"/use_plan" for i,c in enumerate(contracts)}
                if name=="candidate_associations":
                    value=[dict({k:v for k,v in p.items() if k!="use_plan"},use_plan_ref=refs.get(p["version"])) for p in value]
                else:
                    value=[dict({k:v for k,v in p.items() if k not in ("source_contexts","use_plan","problem")},
                        problem={k:v for k,v in p.get("problem",{}).items() if k!="use_plan"},
                        use_plan_refs=[refs[h["version"]] for h in p.get("handoff",[]) if h["version"] in refs]) for p in value]
            elif name=="problem_summaries":
                value=[{k:v for k,v in p.items() if k!="source_contexts"} for p in value]
            if name=="execution_summary" and value.get("current_wave")==value.get("allowed_history"):
                history=dict(value["allowed_history"])
                for field in ("executions","operations"):
                    history[field]=dict(same_as="current_wave."+field)
                value=dict(value,allowed_history=history,
                    display_note="Observed scopes are identical here. Their counts remain separate; identical execution/operation details are displayed once. packet_read returns the complete original facts.")
            bodies=[]
            if name=="program_source":
                bodies=[(key,entry["source"]) for key,entry in value["files"].items() if "source" in entry]
                value=dict(value,files={key:{field:v for field,v in entry.items() if field!="source"}
                                       for key,entry in value["files"].items()})
            parts.extend(["## " + name, json.dumps(value, ensure_ascii=False, allow_nan=False)])
            for source_id,source in bodies:
                fence="`"*(max([2]+[len(m) for m in re.findall(r"`+",source)])+1)
                parts.extend(["### "+json.dumps(source_id,ensure_ascii=False),fence+"python\n"+source+"\n"+fence])
    parts.extend(["## Available materials",json.dumps(dict(available_sections=packet["available_sections"],sources=list(dict.fromkeys([s for s in packet["sources"] if not s.startswith(("history:","sample:"))]+list(packet.get("source_groups",{})))),query_types=packet["query_types"]),ensure_ascii=False),"## Deliver and check", json.dumps(packet["facts"]["deliverables"]["value"], ensure_ascii=False),
                  json.dumps(packet["examples"], ensure_ascii=False, indent=2), packet["stop_condition"],
                  "Use native packet_read for the current activity's issued stage guide or a concrete needed fact; combine related evidence when useful. If incomplete, call the returned next_query unchanged. source_version identifies the issued packet; version for pagination must equal export_version. Changing selectors, fields or summary/full view starts a fresh query without offset/version. Records return full selected L2, including ordinary values and L3 descriptions. Explicit record_assets with full reads only selected assets as text or verified files. Cases/materials keep their original summary/full semantics. An export is distinct from fully displaying it."])
    return "\n\n".join(parts) + "\n"
