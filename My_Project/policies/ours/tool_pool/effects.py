"""Evaluate frozen checker functions against the observed public path and native facts."""

from .reference_bindings import resolve
from .storage import identity, read_json
from .ours_critic_api import valid_verdict


def classify(service, record, bundle):
    from .execution import load_trace
    from .facts import SealedEvidence
    source = load_trace(record,verify_files=False)
    evidence=SealedEvidence(source)
    from .monitor import call_index, checkpoints, observation_data,load_monitor

    calls = observation_data(load_monitor(source["monitor_ref"],data=source.read(source["monitor_ref"]),read=source.read)["calls"] if source.get("monitor_ref") else source["tool_call_index"])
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
        epoch = read_json(service.shared / "epochs" / (final["epoch_id"] + ".json"))
        critic = epoch["critic"]
        context = c["context"]
        for spec in critic["effect_checkers"]:
            key = spec["goal_id"]
            events = c["consumers"]
            points = []
            if spec["goal_kind"] == "execution_effect":
                points = [(e, point) for e in events for point in checkpoints(e, spec["checkpoint"])]
            elif len(spec.get("subject_roles") or []) > 1:
                # The consumer's actual uses identify the group. Its final tool return
                # is the first checkpoint at which all of those outputs existed.
                for event in events:
                    selected = [actual[i] for i in event["uses"]
                                if actual[i].get("subject_role", "output") in spec["subject_roles"]]
                    if selected:
                        last = max(selected, key=lambda row: row["call_no"])
                        points.append((event, last["invocation_id"]))
            if not points:
                points = [(None, c["invocation_id"])]
            for event, checkpoint in points:
                subjects = ([actual[i] for i in event["uses"]
                             if actual[i].get("subject_role", "output") in spec["subject_roles"]]
                            if event and spec.get("subject_roles") else [c])
                ids = sorted(t["invocation_id"] for t in subjects)
                eid = identity([record["execution_id"], final["epoch_id"], ids, c["scope"], key, spec["checker_id"], checkpoint])
                if eid in effects:
                    continue
                result = dict(
                    effect_id=eid,
                    goal_id=key,
                    epoch_id=final["epoch_id"],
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
                    reason_code="checkpoint_unreached",
                    error_domain=None,
                    evaluation_complete=True,
                    measurements={},
                    reason="checkpoint or subject unavailable",
                )
                effects[eid] = result
                if any(t["status"] != "returned" for t in subjects):
                    result["reason"] = "subject invocation did not return"
                    result["error_domain"] = "candidate"
                    continue
                roles = [t.get("subject_role", "output") for t in subjects]
                required_roles = spec.get("subject_roles") or [spec.get("subject_role")]
                if sorted(roles) != sorted(required_roles):
                    result["reason"] = f"required invocation roles {sorted(required_roles)}, observed {sorted(roles)}"
                    result["reason_code"] = "binding_error"
                    result["error_domain"] = "binding"
                    continue
                if spec["goal_kind"] == "execution_effect":
                    if not event:
                        continue
                # Different physical checkpoints can only be checked when emitted by the declared consumer.
                if spec["checkpoint"] != "subject_output_available" and not event:
                    continue
                refs = {
                    r["id"]: resolve(r, context, source, checkpoint, "after",evidence=evidence)
                    for r in critic["references"]
                    if r["id"] in spec["reference_ids"]
                }
                result["reference_availability"] = {rid:{k:r.get(k) for k in ("available", "reason", "reason_code", "frame", "unit", "capture_id", "phase")}
                    for rid,r in refs.items()}
                if any(not r["available"] for r in refs.values()):
                    result["reason"] = "missing same-checkpoint reference"
                    result["missing_references"] = {rid: r.get("reason", "unavailable") for rid, r in refs.items()
                                                    if not r["available"]}
                    result["reason_code"] = "binding_error" if any(r.get("reason_code") == "binding_error" for r in refs.values() if not r["available"]) else "reference_unavailable"
                    result["error_domain"] = "binding" if result["reason_code"] == "binding_error" else "reference"
                    continue
                args = dict(
                    checker_id=spec["checker_id"],
                    goal_kind=spec["goal_kind"],
                    public_context=context,
                    checkpoint=dict(reached=True, event=spec["checkpoint"], operations=[dict(operation,
                        **({k:actual[operation["invocation_id"]][k] for k in ("inputs", "output", "status")}
                           if operation.get("invocation_id") in actual else {"unavailable_reason":"public invocation identity unavailable"}))
                        for operation in event["operations"]] if event else []),
                    subjects=[
                        {"invocation_id": t["invocation_id"], "subject_role": t.get("subject_role", "output"),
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
                        parameters=critic["parameters"],
                    ),
                )
                verdict = out.get("assessment", {})
                if out.get("status") == "ok" and valid_verdict(verdict):
                    from .validation import validate_metrics
                    try:
                        validate_metrics(verdict, critic["metrics"], scope=spec["goal_kind"],
                            output=subjects[0]["output"] if len(subjects) == 1 else None)
                    except ValueError as exc:
                        out = dict(status="error", error=str(exc))
                if out.get("status") == "ok" and valid_verdict(verdict):
                    result.update(status=verdict["status"], measurements=verdict.get("measurements", {}),
                                  reason=verdict.get("reason", ""), reason_code="criterion_observed" if verdict["status"] != "unknown" else "checker_unknown")
                else:
                    result["error_domain"] = "checker"
                    result["reason_code"] = "checker_error"
                    result["evaluation_complete"] = False
                    result["reason"] = "effect checker error: " + str(out.get("error", "invalid return"))
    calls = call_index(actual.values())
    for call in calls:
        if "scope" in call and call["call_site"] in sites:
            call["evaluation_ref"] = sites[call["call_site"]]["evaluation"]
    return calls, list(effects.values())
