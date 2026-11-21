"""Evaluate frozen checker functions against the observed public path and native facts."""

from .facts import resolve
from .storage import identity, read_json


def valid_verdict(value):
    return (
        isinstance(value, dict)
        and value.get("status") in ("pass", "fail", "unknown")
        and isinstance(value.get("measurements"), dict)
        and isinstance(value.get("reason"), str)
    )


def classify(service, record, bundle):
    source = read_json(record["trace_ref"])
    from .monitor import call_index, checkpoints

    calls = read_json(source["monitor_ref"])["calls"] if source.get("monitor_ref") else source["tool_call_index"]
    sites = {s["call_site"]: s for s in bundle["registry"]["sites"]}
    actual = {c["invocation_id"]: c for c in calls if "invocation_id" in c}
    effects = {}
    for c in actual.values():
        site = sites.get(c["call_site"])
        if site is None or "scope" not in c:
            continue
        v = c["version"]
        if site["version"] != v:
            raise RuntimeError("unbound tool invocation")
        final = read_json(service.shared / "evaluations" / (site["evaluation"] + ".json"))
        if (identity(final) != site["evaluation"] or final["version"] != v
                or final["epoch_id"] != site.get("epoch_id", final["epoch_id"])):
            raise RuntimeError("version/epoch mismatch")
        c["final_rows"] = final["rows"]
        epoch = read_json(service.shared / "epochs" / (final["epoch_id"] + ".json"))
        critic = epoch["critic"]
        context = c["context"]
        for spec in critic["effect_checkers"]:
            key = spec["goal_id"]
            events = [e for e in c["consumers"] if e["consumer"] == site["consumer"]]
            points = []
            if spec["goal_kind"] == "execution_effect":
                points = [(e, point) for e in events for point in checkpoints(e, spec["checkpoint"])]
            elif len(spec.get("subject_roles") or []) > 1:
                # The consumer's actual uses identify the group. Its final tool return
                # is the first checkpoint at which all of those outputs existed.
                for event in events:
                    last = max((actual[i] for i in event["uses"]), key=lambda row: row["call_no"])
                    points.append((event, last["invocation_id"]))
            if not points:
                points = [(None, c["invocation_id"])]
            for event, checkpoint in points:
                subjects = [actual[i] for i in event["uses"]] if event and spec.get("subject_roles") else [c]
                ids = sorted(t["invocation_id"] for t in subjects)
                eid = identity([record["execution_id"], ids, c["scope"], key, spec["checker_id"], checkpoint])
                if eid in effects:
                    continue
                result = dict(
                    effect_id=eid,
                    goal_id=key,
                    Q=spec["Q"],
                    subjects=ids,
                    checker_id=spec["checker_id"],
                    contract_hash=identity(epoch["contract"]),
                    goal_kind=spec["goal_kind"],
                    checkpoint_ref=checkpoint,
                    joint_goal=bool(spec.get("subject_roles") and len(spec["subject_roles"]) > 1),
                    scope_id=c["scope"],
                    consumer_event_ids=[event["checkpoint"]] if event else [],
                    status="unknown",
                    measurements={},
                    reason="checkpoint or subject unavailable",
                )
                effects[eid] = result
                if spec.get("availability") != "available" or c["status"] != "returned":
                    continue
                roles = [sites[t["call_site"]]["subject_role"] for t in subjects]
                if sorted(roles) != sorted((spec.get("subject_roles") or [spec.get("subject_role")])):
                    continue
                if spec["goal_kind"] == "execution_effect":
                    if not event:
                        continue
                # Different physical checkpoints can only be checked when emitted by the declared consumer.
                if spec["checkpoint"] != "subject_output_available" and not event:
                    continue
                entity = context.get(spec["target_binding"].removeprefix("context."))
                if not isinstance(entity, str) or not entity:
                    continue
                refs = {
                    r["id"]: resolve(r, context, source, checkpoint, "after")
                    for r in critic["references"]
                    if r["id"] in spec["reference_ids"]
                }
                if any(not r["available"] for r in refs.values()):
                    result["reason"] = "missing same-checkpoint reference"
                    continue
                bindings = spec.get("parameter_bindings", {})
                if any(ref not in epoch["thresholds"] for ref in bindings.values()):
                    result["reason"] = "unavailable checker parameter"
                    continue
                args = dict(
                    checker_id=spec["checker_id"],
                    goal_kind=spec["goal_kind"],
                    public_context=context,
                    checkpoint=dict(reached=True, event=spec["checkpoint"]),
                    subjects=[
                        {"invocation_id": t["invocation_id"], "subject_role": sites[t["call_site"]]["subject_role"],
                         "output": t["output"], "inputs": t["inputs"]}
                        for t in subjects
                    ],
                )
                out = service.calls.execute(
                    "effect",
                    epoch["code"],
                    dict(
                        inputs=args,
                        references=refs,
                        parameters={k: epoch["thresholds"][ref]["value"] for k, ref in bindings.items()},
                    ),
                )
                verdict = out.get("assessment", {})
                if valid_verdict(verdict):
                    result.update({k: verdict[k] for k in ("status", "measurements", "reason")})
                else:
                    result["reason"] = "effect checker error: " + str(out.get("error", "invalid return"))
    return call_index(actual.values()), list(effects.values())
