"""Evaluate frozen checker functions against the observed public path and native facts."""

from .reference_bindings import resolve
from .storage import identity, read_json
from .ours_critic_api import valid_verdict
from .delivery import effect_checkpoint
from .ours_public_api import public_context
from .validation import effect_operation


def checkpoint_views(origin, events, actual, spec):
    """Project only returned outputs and their completed downstream operations."""
    checkpoint = effect_checkpoint(spec["goal_kind"],spec["checkpoint"])
    roles = spec.get("subject_roles")
    required = roles or [spec.get("subject_role")]
    def subjects(event, before=None):
        selected = ([actual[i] for i in event["uses"] if actual[i].get("scope") == origin["scope"]
                     and actual[i].get("subject_role", "output") in roles] if roles and event else [origin])
        if before is not None:
            selected = [c for c in selected if c["status"] == "returned" and c["finished_seq"] < before]
        return selected
    def complete(selected):
        return (any(c["invocation_id"] == origin["invocation_id"] for c in selected)
                and all(c["status"] == "returned" for c in selected)
                and sorted(c.get("subject_role", "output") for c in selected) == sorted(required))
    points = []
    output = checkpoint == "subject_output_available"
    for event in events or ([None] if output and not roles else []):
        if output:
            selected = subjects(event)
            if complete(selected):
                last = max(selected, key=lambda c:c["finished_seq"])
                points.append((selected, event, dict(reached=True, event=spec["checkpoint"],
                    ref=last["invocation_id"],seq=last["finished_seq"],operation_invocation_id=None,operations=[])))
            continue
        targets = [None] if checkpoint == "consumer_completed" else event["operations"]
        for target in targets:
            if target is not None and spec["checkpoint"] != "after_" + target["name"]:
                continue
            selected = subjects(event, target["started_seq"] if target else None)
            if not complete(selected):
                continue
            if target is None and (event["completed"] is not True or event.get("closed_seq") is None):
                continue
            lower = max(c["finished_seq"] for c in selected)
            upper = target["finished_seq"] if target else event["closed_seq"]
            operations = [dict(op, **{k:actual[op["invocation_id"]][k] for k in ("inputs", "output", "status")})
                          for op in event["operations"] if lower < op["started_seq"] and op["finished_seq"] <= upper]
            for index, operation in enumerate(operations):
                effect_operation(operation, pointer='/checkpoint/operations/'+str(index))
            if not operations:
                continue
            points.append((selected,event,dict(reached=True,event=spec["checkpoint"],
                ref=target["capture_id"] if target else event["checkpoint"],seq=upper,
                operation_invocation_id=target["invocation_id"] if target else None,operations=operations)))
    if points:
        return points
    # One placeholder per actual output/group, never one per impossible action.
    selected = subjects(events[0] if events else None)
    exact_group = complete(selected)
    last = max(selected,key=lambda c:c["finished_seq"]) if exact_group else origin
    return [(selected,None,dict(reached=False,event=spec["checkpoint"],ref=last["invocation_id"],
                               seq=last.get("finished_seq"),operation_invocation_id=None,operations=[]))]


def classify(service, record, bundle):
    from .execution import load_trace
    from .facts import SealedEvidence
    source = load_trace(record,verify_files=False)
    evidence=SealedEvidence(source)
    from .monitor import call_index, observation_data, load_monitor, validate_event_order

    monitor = load_monitor(source["monitor_ref"],data=source.read(source["monitor_ref"]),read=source.read) if source.get("monitor_ref") else dict(calls=source["tool_call_index"])
    calls = observation_data(monitor["calls"])
    sites = {s["call_site"]: s for s in bundle["registry"]["sites"]}
    actual = {c["invocation_id"]: c for c in calls if "invocation_id" in c}
    anchors = {c["capture_id"]: c for c in observation_data(monitor.get("contexts", []))}
    effects = {}
    order_checked = False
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
        anchor = anchors.get(context.get("capture_id"))
        for spec in critic["effect_checkers"]:
            effect_checkpoint(spec["goal_kind"],spec["checkpoint"],public_operations=bundle["registry"]["api"].values())
            if not order_checked:
                validate_event_order(monitor)
                order_checked = True
            if spec.get("subject_roles") and c.get("subject_role", "output") not in spec["subject_roles"]:
                continue
            key = spec["goal_id"]
            for subjects, event, checkpoint_view in checkpoint_views(c, c["consumers"], actual, spec):
                checkpoint = checkpoint_view["ref"]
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
                    reason="no observed downstream operation started after the selected outputs returned",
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
                if not checkpoint_view["reached"]:
                    continue
                refs = {
                    r["id"]: resolve(r, public_context(context), source, checkpoint, "after",
                                     evidence=evidence, anchor_context=anchor or {})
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
                    public_context=public_context(context),
                    checkpoint=checkpoint_view,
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
