"""Immutable execution content and snapshot-scoped Rebuffer publication.

Only frozen execution facts enter this module. Stage tasks and permissions are
assembled by TaskServices after publication.
"""
import hashlib
from collections import Counter
from fractions import Fraction
from pathlib import Path

from .ours_public_api import public_context

from .records import history, rng_for, statistics, goal_identity, condition_identity, TRACE_LIMIT
from .storage import encode, identity, locked, publish, read_json
from .views import direction_attachments, direction_trace, link_object, store_object
from .record_content import LAYOUT, CONTENT_POLICY, error_summary

SCHEMA = "ours-public-execution-v4-public-context"
SAMPLING = "ours-rebuffer-snapshot-scope-v1"
VIEW_REVISION = "ours-rebuffer-anchor-view-v2"
SUMMARY_REVISION = "program-usage-cohort-provenance-v1"


def public_trace(monitor, execution, monitor_sha256):
    """Keep recorded values and exact scope/capture relationships, without scoring."""
    calls = [dict(c, context=public_context(c["context"])) if "context" in c else dict(c)
             for c in monitor.get("calls", [])]
    contexts = {c["capture_id"]: public_context(c) for c in monitor.get("contexts", [])}
    scopes, unscoped = {}, []
    for call in calls:
        if "scope" in call:
            scopes.setdefault(call["scope"], []).append(call)
        else:
            unscoped.append(call)
    fragments = []
    for scope, members in scopes.items():
        events = {e["checkpoint"]: e for c in members for e in c.get("consumers", [])}
        operations = {op["capture_id"]: op for e in events.values() for op in e["operations"]}
        ids = {c.get("context", {}).get("capture_id") for c in members} | operations.keys()
        operation_calls = {op.get("invocation_id") for op in operations.values()}
        fragments.append(dict(scope_id=scope, calls=members + [c for c in unscoped if c["invocation_id"] in operation_calls],
            operations=list(operations.values()), consumer_events=list(events.values()),
            public_observations=[c for capture,c in contexts.items() if capture in ids], attachments=[]))
    for call in unscoped:
        capture = call.get("capture_id")
        fragments.append(dict(scope_id=None, calls=[call], operations=[], consumer_events=[],
            public_observations=[contexts[capture]] if capture in contexts else [], attachments=[]))
    used = {c["capture_id"] for f in fragments for c in f["public_observations"]}
    remaining = [c for key,c in contexts.items() if key not in used]
    if remaining:
        fragments.append(dict(scope_id=None, calls=[], operations=[], consumer_events=[],
                              public_observations=remaining, attachments=[]))
    for i, fragment in enumerate(fragments, 1):
        fragment["fragment_id"] = f"F{i:02d}"
    memberships = {}
    for fragment in fragments:
        for call in fragment["calls"]:
            memberships.setdefault(call["invocation_id"], []).append(fragment["fragment_id"])
    per_call_errors={}
    errors={}
    for call in calls:
        counts=monitor.get("error_summaries",{}).get(call["invocation_id"])
        if counts is None:
            counts=error_summary([call])
        if counts:
            per_call_errors[call["invocation_id"]]=counts
            for key,entry in counts.items():
                aggregate=errors.setdefault(key,dict(entry,count=0))
                aggregate["count"]+=entry["count"]
    timeline = [dict({k:c[k] for k in ("call_no", "tool_call_no", "invocation_id", "version", "call_site", "status", "scope", "parent_invocation", "capture_id", "started_seq", "finished_seq") if k in c},
                     fragment_ids=memberships[c["invocation_id"]],
                     **(dict(error_summary=per_call_errors[c["invocation_id"]]) if c["invocation_id"] in per_call_errors else {})) for c in calls]
    return dict(schema_version=SCHEMA, layout_revision=LAYOUT, content_policy=CONTENT_POLICY, execution=execution,
        **({"event_order_version":monitor["event_order_version"]} if "event_order_version" in monitor else {}),
        summary=dict(public_call_count=sum("scope" not in c for c in calls),
            generated_tool_call_count=sum("scope" in c for c in calls),
            call_status_counts=dict(Counter(c["status"] for c in calls)),
            recorded_error_counts=errors),
        timeline=timeline, fragments=fragments, context_order=list(contexts), source_binding=dict(monitor_sha256=monitor_sha256))


def externalize(value, assets, store, prefix="assets", *, payload=False):
    """Publish the final reachable plan through the existing object store."""
    from .record_content import Projector
    from .storage import publish_bytes
    projector = Projector()
    body = projector.finish(projector.payload(value) if payload or isinstance(value,dict) and "__ours_type__" in value else projector.structure(value))
    for sha, raw in projector.assets.items():
        assets[prefix + "/" + sha + ".json"] = publish_bytes(store / sha, raw)
    def paths(v):
        if isinstance(v, list):
            return [paths(x) for x in v]
        if isinstance(v, dict):
            if v.get("__ours_record_asset__") is True:
                return dict(v, file=v.get("file",prefix + "/" + v["sha256"] + ".json"))
            return {k:paths(x) for k,x in v.items()}
        return v
    return paths(body)


def snapshot_identity(waves):
    # Window advancement and fresh membership remain significant on cache-only waves.
    return identity(dict(sampling_version=SAMPLING, waves=[dict(wave_id=w["wave_id"],
        interpretation_revision=w["interpretation_revision"],
        rows=[dict(execution_id=r["execution_id"], view_program_id=r["program_id"],
                   trace_checksum=r["trace_checksum"], classification_ref=r["classification_ref"],
                   registry_id=r["registry_id"], calls=r["calls"], effects=r["effects"],
                   task_outcome=r["task_outcome"], progress=r["progress"]) for r in w["rows"]],
        fresh=[r["execution_id"] for r in w["fresh"]]) for w in waves[-3:]]))


def select(waves, q, seed, task_id):
    snapshot = snapshot_identity(waves)
    return snapshot, rng_for(seed, SAMPLING, task_id, snapshot, "direction/" + q if q else "global")


def complete_calls(body):
    return list({c["invocation_id"]:c for f in body["fragments"] for c in f["calls"]}.values())


def public_monitor(body):
    """Recover recorded relation order from the producer, without loading L3 values."""
    calls={c["invocation_id"]:c for c in complete_calls(body)}
    contexts={c["capture_id"]:c for f in body["fragments"] for c in f["public_observations"]}
    return dict(calls=[calls[c["invocation_id"]] for c in body["timeline"]],
        **({"event_order_version":body["event_order_version"]} if "event_order_version" in body else {}),
        contexts=[contexts[capture] for capture in body["context_order"]],
        error_summaries={c["invocation_id"]:c["error_summary"] for c in body["timeline"] if "error_summary" in c})


def trace_body(row, native, monitor, q, assets, store):
    import json
    from .storage import publish_bytes
    from .monitor import load_monitor
    content=json.loads(native.read(native["public_trace_ref"])) if native.get("public_trace_ref") else None
    published=content is not None and content.get("schema_version")==SCHEMA and "context_order" in content
    if published:
        monitor=public_monitor(content)
    elif monitor is None:
        monitor=load_monitor(native["monitor_ref"],data=native.read(native["monitor_ref"]),read=native.read)
    if q:
        selected_row,selected,points=direction_trace(row,q,monitor)
        selected["error_summaries"]=monitor.get("error_summaries",{})
        effects=selected_row["effects"]
    else:
        selected=monitor
        effects=row["effects"]
        points={c["invocation_id"] for c in monitor["calls"]}
        points.update(c["capture_id"] for c in monitor.get("contexts",[]))
    original=row["execution_record"]
    execution=dict(execution_id=row["execution_id"],source_program_hash=original["source_program_hash"],
        view_program_id=row["program_id"],task_id=row["task_id"],seed=row["seed"],terminal_status="complete",
        task_outcome=row["task_outcome"],progress=row["progress"])
    body=content if published and not q else public_trace(selected,execution,native["files"][native["monitor_ref"]])
    body["execution"]=execution
    if published:
        read_assets={}
        def mount(value):
            if isinstance(value,list):
                return [mount(child) for child in value]
            if isinstance(value,dict):
                if value.get("__ours_record_asset__") is True:
                    sha=value["sha256"]
                    if value["file"]!="public_assets/"+sha+".json":
                        raise RuntimeError("invalid public content asset")
                    if sha not in read_assets:
                        raw=native.read(Path(native["public_trace_ref"]).parent/value["file"])
                        read_assets[sha]=publish_bytes(store/sha,raw)
                    assets["assets/"+sha+".json"]=read_assets[sha]
                    return dict(value,file="assets/"+sha+".json")
                return {k:mount(child) for k,child in value.items()}
            return value
        body=mount(body)
    body["source_binding"].update(trace_sha256=row["trace_checksum"], classification_ref=row["classification_ref"],
        interpretation_revision=row["interpretation_revision"], registry_id=row["registry_id"])
    body["effects"] = list({e["effect_id"]:e for e in effects}.values())
    if published:
        body["effects"] = externalize(dict(effects=body["effects"]),assets,store)["effects"]
    attachments, operations = direction_attachments(native, monitor, points, store=store)
    attachment_refs = {}
    for name,data in attachments.items():
        raw = data.read_bytes() if isinstance(data,Path) else data
        sha = hashlib.sha256(raw).hexdigest()
        suffix = Path(name).suffix or ".bin"
        file = "assets/" + sha + suffix
        assets[file] = data
        source_sha=next(op["source_sha256"][name] for op in operations if name in op["source_sha256"])
        attachment_refs[name] = dict(__ours_record_asset__=True,file=file,sha256=sha,
            type="file",encoding="json" if suffix==".json" else "binary",encoded_nbytes=len(raw),
            value_inlined=False,original_file=name,source_sha256=source_sha,public_projection=sha!=source_sha)
    for fragment in body["fragments"]:
        ids = {c["invocation_id"] for c in fragment["calls"]}
        captures = {c["capture_id"] for c in fragment["public_observations"]}
        fragment["effects"] = [e for e in body["effects"] if set(e["subjects"]) <= ids]
        own_operations=[op for op in operations if op["invocation_id"] in ids or op["capture_id"] in captures]
        own_files={name for op in own_operations for name in op["files"]}
        fragment["attachments"]=[attachment_refs[name] for name in sorted(own_files)]
        fragment["attachment_operations"]=[dict(invocation_id=op["invocation_id"],capture_id=op["capture_id"],
            original_manifest=op["manifest"],manifest=attachment_refs[op["manifest"]],
            references=[dict(ref,asset=attachment_refs[ref["original_reference"]]) for ref in op["references"]])
            for op in own_operations if op["manifest"] in attachment_refs]
    if not published:
        body = externalize(body, assets, store)
    selected_ids = {c["invocation_id"] for c in complete_calls(body)}
    facts = dict(row, calls=[c for c in row["calls"] if c["invocation_id"] in selected_ids], effects=effects)
    return body, facts


def record_statistics(bodies, window, rows):
    traces = []
    latest = window[-1] if window else dict(rows=[], fresh=[])
    latest_ids = {r["execution_id"] for r in latest["rows"]}
    fresh_ids = {r["execution_id"] for r in latest["fresh"]}
    programs = {}
    for short, body in bodies.items():
        e = body["execution"]
        traces.append(dict(record_id=short, **e, calls=sum(body["summary"][k] for k in
            ("public_call_count", "generated_tool_call_count")), effects=len(body["effects"]),
            errors=sum(v["count"] for v in body["summary"]["recorded_error_counts"].values()),
            call_status_counts=body["summary"]["call_status_counts"],
            fragments=len(body["fragments"]), file="traces/" + short + ".json",
            latest_cohort_membership="not_in_latest_cohort" if e["execution_id"] not in latest_ids
                else "fresh" if e["execution_id"] in fresh_ids else "reused"))
        entry = programs.setdefault(e["source_program_hash"], dict(executions=set(), views=set(), records=[], tools={}))
        entry["executions"].add(e["execution_id"])
        entry["views"].add(e["view_program_id"])
        entry["records"].append(short)
        for call in complete_calls(body):
            if "scope" not in call:
                continue
            tool = entry["tools"].setdefault(call["version"], dict(calls=set(), executions=set(), fragments=set()))
            tool["calls"].add((e["execution_id"], call["invocation_id"]))
            tool["executions"].add(e["execution_id"])
            tool["fragments"].update(short+":"+f["fragment_id"] for f in body["fragments"]
                if any(c["invocation_id"] == call["invocation_id"] for c in f["calls"]))
    sampled_program_statistics = []
    for source, entry in sorted(programs.items()):
        stats = statistics([dict(rows=[r for r in rows if r["execution_id"] in entry["executions"]])], [])
        sampled_program_statistics.append(dict(source_program_hash=source, view_program_ids=sorted(entry["views"]),
            executions=len(entry["executions"]), record_ids=entry["records"],
            generated_tool_calls=sum(len(t["calls"]) for t in entry["tools"].values()),
            tools=[dict(tool_version=v, calls=len(t["calls"]), executions_with_calls=len(t["executions"]),
                **{k:stats[v][k] for k in ("runtime", "output_quality", "execution_effect")},
                records=sorted(t["fragments"])) for v,t in sorted(entry["tools"].items())],
            coverage="selected sample only"))
    unique = {}
    for w in window:
        for row in w["rows"]:
            unique.setdefault(row["execution_id"], row)
    def outcomes(values):
        values = list(values)
        progress = [Fraction(str(v["progress"])) for v in values if v["progress"] is not None]
        return dict(progress_present_n=len(progress), progress_missing_n=len(values)-len(progress),
                    mean_progress=float(sum(progress)/len(progress)) if progress else None,
                    mean_progress_exact=str(sum(progress)/len(progress)) if progress else None, executions=len(values), success_n=sum(v["task_outcome"] == "success" for v in values),
                    denominator=len(values), task_outcomes=dict(Counter(v["task_outcome"] for v in values)),
                    recorded_progress=[v["progress"] for v in values])
    cohorts = []
    for wave in window:
        fresh = {r["execution_id"] for r in wave["fresh"]}
        programs = []
        for pid in sorted({r["program_id"] for r in wave["rows"]}):
            cohort = [r for r in wave["rows"] if r["program_id"] == pid]
            fresh_n = sum(r["execution_id"] in fresh for r in cohort)
            programs.append(dict(program_id=pid, **outcomes(cohort), fresh_execution_n=fresh_n,
                reused_execution_n=len(cohort)-fresh_n,
                records=[{k:r[k] for k in ("execution_id","program_id","seed","task_outcome","progress")} |
                    dict(source_program_hash=r["execution_record"]["source_program_hash"]) for r in cohort]))
        cohorts.append(dict(wave_id=wave["wave_id"], programs=programs))
    sampled = {b["execution"]["execution_id"]:b["execution"] for b in bodies.values()}
    return dict(sampled_records=outcomes(sampled.values()),
        history_records=dict(outcomes(unique.values()), coverage="recent three waves, deduplicated by execution_id"),
        selected_execution_set_id=identity(sorted({b["execution"]["execution_id"] for b in bodies.values()})),
        sampled_program_statistics=sampled_program_statistics,
        official_cohorts=cohorts,
        tool_statistics=statistics([dict(rows=rows)], []), traces=traces,
        coverage="Selected traces only; absence from this sample does not establish absence of calls.",
        structure=dict(manifest="manifest.json", summary="summary.json", traces="traces/Txx.json", assets="assets/"))


def record_summary(details, prefix):
    def compact_outcome(v):
        return {k:x for k,x in v.items() if k not in ("recorded_progress","records")}
    def compact_tool(tool):
        return dict(tool_version=tool["tool_version"], calls=tool["calls"], executions_with_calls=tool["executions_with_calls"],
            runtime=tool["runtime"],
            **{kind:{k:tool[kind][k] for k in ("requested","status","outcomes","joint_outcomes","known_coverage")}
               for kind in ("output_quality","execution_effect")},
            query=dict(records=[prefix+r for r in tool["records"]]))
    tools = []
    for version, stats in sorted(details["tool_statistics"].items()):
        tools.append(dict(version=version, runtime=stats["runtime"],
            output_quality={k:stats["output_quality"][k] for k in ("outcomes", "joint_outcomes", "known_coverage")},
            execution_effect={k:stats["execution_effect"][k] for k in ("outcomes", "joint_outcomes", "known_coverage")},
            query=dict(records=[prefix + "tool:" + version])))
    return dict(sampled_records=compact_outcome(details["sampled_records"]),
        history_records=compact_outcome(details["history_records"]),
        selected_execution_set_id=details["selected_execution_set_id"],
        sampled_program_statistics=[dict(p, record_ids=[prefix+r for r in p["record_ids"]],
            tools=[compact_tool(t) for t in p["tools"]]) for p in details["sampled_program_statistics"]],
        official_cohorts=[dict(wave_id=w["wave_id"], programs=[compact_outcome(p) for p in w["programs"]]) for w in details["official_cohorts"]],
        traces=[dict(t, query=dict(records=[prefix+t["record_id"]])) for t in details["traces"]], tools=tools,
        coverage=details["coverage"], structure="L1 batch facts; L2 traces/fragments/statistics; L3 explicit registered assets.",
        statistics_query=dict(records=[prefix+"statistics"]))


def bind_assets(bodies, details, files, prefix):
    """Bind immutable content once, and create an independent descriptor per occurrence."""
    def descriptors(value):
        if isinstance(value,dict):
            if value.get("__ours_record_asset__") is True:
                yield value
            else:
                for child in value.values():
                    yield from descriptors(child)
        elif isinstance(value,list):
            for child in value:
                yield from descriptors(child)
    all_descriptors=list(descriptors(bodies))+list(descriptors(details))
    keys=sorted({(d["sha256"],d["encoding"]) for d in all_descriptors})
    ids={key:prefix+f"A{n:02d}" for n,key in enumerate(keys,1)}
    reachable={d["file"] for d in all_descriptors}
    workspace="inputs/rebuffer/"+("global/" if prefix=="global:" else "directions/"+prefix.split(":")[1]+"/")
    assets={}
    def bind(value,record,pointer="",context=None):
        context=dict(context or {})
        if isinstance(value,list):
            return [bind(child,record,pointer+"/"+str(n),context) for n,child in enumerate(value)]
        if not isinstance(value,dict):
            return value
        for key in ("invocation_id","capture_id"):
            if key in value:
                context[key]=value[key]
        if isinstance(value.get("context"),dict) and "capture_id" in value["context"]:
            context["capture_id"]=value["context"]["capture_id"]
        if "fragment_id" in value:
            record=record+":"+value["fragment_id"]
            pointer="/fragment"
        if value.get("__ours_record_asset__") is True:
            asset_id=ids[value["sha256"],value["encoding"]]
            relative=value["file"]
            source=dict(record=record,field=pointer,**context)
            entry=assets.setdefault(asset_id,dict(value,sources=[]))
            if source not in entry["sources"]:
                entry["sources"].append(source)
            return dict(value,asset_id=asset_id,file=workspace+relative,source=source,
                        full_query=dict(record_assets=[asset_id],view="full"))
        return {k:bind(child,record,pointer+"/"+str(k).replace("~","~0").replace("/","~1"),context)
                for k,child in value.items()}
    bound_bodies={short:bind(body,prefix+short,context=dict(execution_id=body["execution"]["execution_id"]))
                  for short,body in bodies.items()}
    bound_details=bind(details,prefix+"statistics")
    for name in list(files):
        if name.startswith("assets/") and name not in reachable:
            del files[name]
    return bound_bodies,bound_details,assets


def get_packet(root, shared, waves, q, seed, task_id, *, anchors=(), source_packet=None):
    """Publish L1/L2/L3 once; keep the existing snapshot sampling identity."""
    from .checksums import FileDigests
    snapshot, rng = select(waves, q, seed, task_id)
    key = dict(schema_version=SCHEMA, layout_revision=LAYOUT, summary_revision=SUMMARY_REVISION, view_revision=VIEW_REVISION, content_policy=CONTENT_POLICY, sampling_version=SAMPLING, snapshot_id=snapshot,
               sampling_seed=seed, task_id=task_id, scope="direction/"+q if q else "global")
    anchors = sorted(anchors, key=identity)
    if anchors:
        key.update(anchors=anchors, source_packet=source_packet)
    prefix = "direction:"+q+":" if q else "global:"
    directory = root / "rebuffer" / identity(key)
    created = False
    with locked(directory.with_suffix(".lock")):
        manifest_path = directory / "manifest.json"
        if not manifest_path.exists():
            selection = history(waves,q,rng,include_results=False)
            original_ids = set(selection["traces"])
            anchor_ids = sorted({r["execution_id"] for r in anchors})
            if len(anchor_ids) > TRACE_LIMIT:
                raise ValueError("required evidence anchors exceed trace limit")
            selection["traces"] = (anchor_ids + [eid for eid in selection["traces"] if eid not in anchor_ids])[:TRACE_LIMIT]
            from .execution import load_trace
            by_id = {r["execution_id"]:r for w in waves[-3:] for r in w["fresh"]}
            bodies, files, facts = {}, {}, []
            for n,eid in enumerate(selection["traces"],1):
                row = by_id[eid]
                native = load_trace(row,verify_files=False)
                body, fact = trace_body(row,native,None,q,files,shared/"objects")
                if eid in anchor_ids:
                    background, _ = trace_body(row,native,None,None,files,shared/"objects")
                    if eid in original_ids:
                        allowed_effects = {e["effect_id"] for e in fact["effects"]}
                        for fragment in background["fragments"]:
                            fragment["effects"] = [e for e in fragment["effects"] if e["effect_id"] in allowed_effects]
                        body["fragments"].extend(background["fragments"])
                    else:
                        body = background
                        body["effects"] = []
                        for fragment in body["fragments"]:
                            fragment["effects"] = []
                        fact = dict(row, calls=[], effects=[])
                    for i, fragment in enumerate(body["fragments"],1):
                        fragment["fragment_id"] = f"F{i:02d}"
                    body["timeline"] = background["timeline"]
                    for call in body["timeline"]:
                        call["fragment_ids"] = [f["fragment_id"] for f in body["fragments"]
                            if any(c["invocation_id"] == call["invocation_id"] for c in f["calls"])]
                    body["context_order"] = background["context_order"]
                    body["summary"] = background["summary"]
                    selected_calls = {c["invocation_id"] for c in complete_calls(body)}
                    fact = dict(row, calls=[c for c in row["calls"] if c["invocation_id"] in selected_calls], effects=fact["effects"])
                body["selection_provenance"] = dict(q_selected=eid in original_ids, evidence_anchor=eid in anchor_ids)
                bodies[f"T{n:02d}"] = body
                facts.append(fact)
            details = record_statistics(bodies,waves[-3:],facts)
            details = externalize(details,files,shared/"objects")
            bodies,details,assets = bind_assets(bodies,details,files,prefix)
            tools, invocations, captures, effects, conditions = {}, {}, {}, {}, {}
            original_effects={e["effect_id"]:e for row in facts for e in row["effects"]}
            for short,body in bodies.items():
                for fragment in body["fragments"]:
                    ref = prefix+short+":"+fragment["fragment_id"]
                    for c in fragment["calls"]:
                        tools.setdefault(c["version"],set()).add(ref)
                        invocations.setdefault(body["execution"]["execution_id"]+":"+c["invocation_id"],set()).add(ref)
                    for c in fragment["public_observations"]:
                        captures.setdefault(body["execution"]["execution_id"]+":"+c["capture_id"],set()).add(ref)
                    for e in fragment["effects"]:
                        effects.setdefault(e["effect_id"],set()).add(ref)
                        original=original_effects.get(e["effect_id"])
                        if original is None:
                            continue
                        versions={c["version"] for c in fragment["calls"] if c["invocation_id"] in e["subjects"]}
                        for version in versions:
                            key_condition=version+":"+goal_identity(original)+":"+condition_identity(original)
                            conditions.setdefault(key_condition,set()).add(ref)
                files["traces/"+short+".json"] = encode(body)
            for version,stats in details["tool_statistics"].items():
                for field in ("goals","joint_goals"):
                    for goal_id,goal in stats[field].items():
                        for condition_id,condition in goal["conditions"].items():
                            refs=conditions.get(version+":"+goal_id+":"+condition_id,set())
                            condition["record_query"]=dict(records=sorted(refs))
            packet_id = identity(dict(**key,traces=selection["traces"]))
            summary = dict(**key,packet_id=packet_id,source_waves=[w["wave_id"] for w in waves[-3:]],**record_summary(details,prefix))
            files.update({"summary.json":encode(summary),"statistics.json":encode(details)})
            hashes = {}
            for name,data in files.items():
                source = data if isinstance(data,Path) else store_object(shared/"objects",data)
                link_object(shared/"objects",directory/name,source)
                hashes[name] = source.name
            publish(manifest_path,dict(**key,packet_id=packet_id,traces=selection["traces"],assets=assets,
                tools={k:sorted(v) for k,v in tools.items()}, invocations={k:sorted(v) for k,v in invocations.items()},
                captures={k:sorted(v) for k,v in captures.items()}, effects={k:sorted(v) for k,v in effects.items()},
                conditions={k:sorted(v) for k,v in conditions.items()},
                records={short:dict(file="traces/"+short+".json",execution_id=b["execution"]["execution_id"],
                    fragments=[f["fragment_id"] for f in b["fragments"]]) for short,b in bodies.items()},files=hashes))
            created = True
    manifest = read_json(manifest_path)
    if any(manifest[k]!=v for k,v in key.items()):
        raise RuntimeError("record packet identity changed")
    if not created:
        paths = [directory/name for name in manifest["files"]]
        actual = {str(Path(name).relative_to(directory)):sha for name,sha in FileDigests().batch(paths).items()}
        if actual != manifest["files"]:
            raise RuntimeError("record packet content changed")
    return manifest, read_json(directory/"summary.json"), {**{name:directory/name for name in manifest["files"]},"manifest.json":manifest_path}
