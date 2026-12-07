"""Immutable execution content and snapshot-scoped Rebuffer publication.

Only frozen execution facts enter this module. Stage tasks and permissions are
assembled by TaskServices after publication.
"""
import hashlib
from collections import Counter
from fractions import Fraction
from pathlib import Path

from .records import history, rng_for, statistics
from .storage import encode, identity, locked, publish, read_json
from .views import direction_attachments, direction_trace, link_object, store_object, value_schema

SCHEMA = "ours-public-execution-v1"
SAMPLING = "ours-rebuffer-snapshot-scope-v1"


def public_trace(monitor, execution, monitor_sha256):
    """Keep recorded values and exact scope/capture relationships, without scoring."""
    calls = monitor.get("calls", [])
    contexts = {c["capture_id"]: c for c in monitor.get("contexts", [])}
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
    return dict(schema_version=SCHEMA, execution=execution,
        summary=dict(public_call_count=sum("scope" not in c for c in calls),
            generated_tool_call_count=sum("scope" in c for c in calls),
            call_status_counts=dict(Counter(c["status"] for c in calls)),
            recorded_error_counts=dict(Counter(str(c["error"]) for c in calls if "error" in c))),
        timeline=calls, fragments=fragments, source_binding=dict(monitor_sha256=monitor_sha256))


def externalize(value, assets, store, prefix="assets", *, payload=False):
    """Move large codec payloads once; ordinary small values stay in the body."""
    large = (isinstance(value, dict) and value.get("__ours_type__") in ("ndarray", "bytes")
             or isinstance(value, str) and len(value) > 16000
             or payload and isinstance(value, list) and len(value) > 2048)
    if large:
        raw = encode(value)
        if len(raw) > 16000:
            src = store_object(store, raw)
            file = prefix + "/" + src.name + ".json"
            assets[file] = src
            return dict(__ours_record_asset__=True, attachment=dict(file=file, sha256=src.name, encoding="public_codec_json",
                                        complete=True, **value_schema(value)))
    if isinstance(value, dict):
        return {k:externalize(v, assets, store, prefix, payload=payload or k in
                    ("inputs", "output", "observation", "context", "measurements")) for k,v in value.items()}
    if isinstance(value, list):
        return [externalize(v, assets, store, prefix, payload=payload) for v in value]
    return value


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


def trace_body(row, native, monitor, q, assets, store):
    selected = monitor
    if q:
        selected_row, selected, points = direction_trace(row, q, monitor)
        effects = selected_row["effects"]
    else:
        effects = row["effects"]
        points = {c["invocation_id"] for c in monitor.get("calls", [])}
        points.update(c["capture_id"] for c in monitor.get("contexts", []))
    original = row["execution_record"]
    execution = dict(execution_id=row["execution_id"], source_program_hash=original["source_program_hash"],
        view_program_id=row["program_id"], task_id=row["task_id"], seed=row["seed"], terminal_status="complete",
        task_outcome=row["task_outcome"], progress=row["progress"])
    prefix = "assets/" + row["execution_id"]
    if q is None and native.get("public_trace_ref"):
        import json
        body = json.loads(native.read(native["public_trace_ref"]))
        def mount_assets(value):
            if isinstance(value, list):
                return [mount_assets(v) for v in value]
            if isinstance(value, dict):
                value = {k:mount_assets(v) for k,v in value.items()}
                if value.get("__ours_record_asset__") is True:
                    ref = value["attachment"]
                    if ref["file"] != "public_assets/" + ref["sha256"] + ".json":
                        raise RuntimeError("invalid public content asset")
                    source = Path(native["public_trace_ref"]).parent / ref["file"]
                    name = prefix + "/" + Path(ref["file"]).name
                    assets[name] = store_object(store, native.read(source))
                    value["attachment"] = dict(ref, file=name)
                return value
            return value
        body = mount_assets(body)
        body["execution"] = execution
    else:
        body = public_trace(selected, execution, native["files"].get(native.get("monitor_ref")))
    body["source_binding"].update(trace_sha256=row["trace_checksum"],
        classification_ref=row["classification_ref"], interpretation_revision=row["interpretation_revision"],
        registry_id=row["registry_id"])
    # classification contains public checker measurements, never private reference values.
    body["effects"] = list({e["effect_id"]:e for e in effects}.values())
    body["tool_summary"] = statistics([dict(rows=[dict(row, effects=body["effects"],
        calls=[c for c in row["calls"] if c["invocation_id"] in {v["invocation_id"] for v in selected.get("calls", [])}])])], [])
    attachments, operations = direction_attachments(native, monitor, points, store=store)
    for fragment in body["fragments"]:
        ids = {c["invocation_id"] for c in fragment["calls"]}
        captures = {c["capture_id"] for c in fragment["public_observations"]}
        fragment["effects"] = [e for e in body["effects"] if set(e["subjects"]) <= ids]
        fragment["attachments"] = [dict(op, file=prefix + "/" + op["manifest"]) for op in operations
                                   if op["invocation_id"] in ids or op["capture_id"] in captures]
    assets.update({prefix + "/" + name:data for name,data in attachments.items()})
    body["attachments"] = dict(root=prefix, operations=operations)
    return externalize(body, assets, store, prefix)


def record_summary(bodies, window):
    traces = []
    rows = []
    for short, body in bodies.items():
        e = body["execution"]
        traces.append(dict(record_id=short, **e, calls=sum(body["summary"][k] for k in
            ("public_call_count", "generated_tool_call_count")), effects=len(body["effects"]),
            fragments=len(body["fragments"]), file="traces/" + short + ".json"))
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
    for b in bodies.values():
        rows.append(dict(execution_id=b["execution"]["execution_id"], task_id=b["execution"]["task_id"],
            task_outcome=b["execution"]["task_outcome"], calls=b["timeline"],
            effects=b["effects"]))
    return dict(sampled_records=outcomes(b["execution"] for b in bodies.values()),
        history_records=outcomes(unique.values()),
        official_cohorts=[dict(wave_id=w["wave_id"], programs=[dict(program_id=pid,
            **outcomes(r for r in w["rows"] if r["program_id"] == pid))
            for pid in sorted({r["program_id"] for r in w["rows"]})]) for w in window],
        tool_statistics=statistics([dict(rows=rows)], []), traces=traces,
        coverage="Selected traces only; absence from this sample does not establish absence of calls.",
        structure=dict(manifest="manifest.json", summary="summary.json", traces="traces/Txx.json", assets="assets/"))


def get_packet(root, shared, waves, q, seed, task_id):
    """Publish content first, manifest last; every consumer reuses these same bytes."""
    snapshot, rng = select(waves, q, seed, task_id)
    key = dict(schema_version=SCHEMA, sampling_version=SAMPLING, snapshot_id=snapshot,
               sampling_seed=seed, task_id=task_id, scope="direction/" + q if q else "global")
    directory = root / "rebuffer" / identity(key)
    with locked(directory.with_suffix(".lock")):
        manifest_path = directory / "manifest.json"
        if not manifest_path.exists():
            selection = history(waves, q, rng, evaluations=shared / "evaluations")
            from .execution import load_trace
            from .monitor import load_monitor
            by_id = {r["execution_id"]:r for w in waves[-3:] for r in w["fresh"]}
            bodies, files = {}, {}
            for n,eid in enumerate(selection["traces"], 1):
                row = by_id[eid]
                native = load_trace(row, verify_files=False)
                monitor = load_monitor(native["monitor_ref"], data=native.read(native["monitor_ref"]), read=native.read)
                bodies[f"T{n:02d}"] = trace_body(row, native, monitor, q, files, shared / "objects")
            for short,body in bodies.items():
                files["traces/" + short + ".json"] = encode(body)
            summary = dict(**key, source_waves=[w["wave_id"] for w in waves[-3:]],
                           **record_summary(bodies, waves[-3:]))
            packet_id = identity(dict(**key, traces=selection["traces"]))
            files["summary.json"] = encode(dict(summary, packet_id=packet_id))
            hashes = {}
            for name,data in files.items():
                target = link_object(shared / "objects", directory / name, data)
                hashes[name] = hashlib.sha256(target.read_bytes()).hexdigest()
            publish(manifest_path, dict(**key, packet_id=packet_id, traces=selection["traces"],
                records={short:dict(file="traces/" + short + ".json", execution_id=b["execution"]["execution_id"],
                    fragments=[f["fragment_id"] for f in b["fragments"]]) for short,b in bodies.items()}, files=hashes))
    manifest = read_json(manifest_path)
    if any(manifest[k] != v for k,v in key.items()):
        raise RuntimeError("record packet identity changed")
    # Verify at the publication/mount boundary, not on every navigation step.
    material = {}
    for name,sha in manifest["files"].items():
        path = directory / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
            raise RuntimeError("record packet content changed: " + name)
        material[name] = path
    material["manifest.json"] = manifest_path
    return manifest, read_json(directory / "summary.json"), material
