"""Small factual projections of already authorized records; no model summaries."""


def tool_usage(waves, programs):
    rows = {}
    for pid, bundle in programs.items():
        rows[pid] = dict(program_id=pid, allowed_tools=sorted(bundle["registry"]["tools"]),
                         public_api=sorted(bundle["registry"].get("api", {})),
                         runtime=dict(actual_calls={}), output_quality={}, execution_effect={},
                         task_outcomes={}, executions=0, seeds=[])
    seen = set()
    for wave in waves[-3:]:
        for trial in wave["rows"]:
            key = trial["execution_id"], trial["program_id"]
            if key in seen:
                continue
            seen.add(key)
            row = rows[trial["program_id"]]
            row["executions"] += 1
            outcome = trial["task_outcome"]
            row["task_outcomes"][outcome] = row["task_outcomes"].get(outcome, 0) + 1
            row["seeds"].append(trial["seed"])
            for call in trial.get("calls", []):
                version = call["version"]
                item = row["runtime"]["actual_calls"].setdefault(version, dict(count=0, statuses={}, seeds=[]))
                item["count"] += 1
                status = call.get("status", "unknown")
                item["statuses"][status] = item["statuses"].get(status, 0) + 1
                item["seeds"] = sorted(set([*item["seeds"], trial["seed"]]))
            seen_effects = {}
            for effect in trial.get("effects", []):
                from .storage import identity
                eid = effect.get("effect_id",identity(effect))
                if eid in seen_effects:
                    if seen_effects[eid] != effect:
                        raise RuntimeError("conflicting effect record: " + eid)
                    continue
                seen_effects[eid] = effect
                checker = effect["checker_id"]
                key = identity([effect.get("goal_id"),checker,effect.get("contract_hash"),effect.get("epoch_id"),
                                effect.get("Q"),sorted({c["version"] for c in trial.get("calls",[]) if c["invocation_id"] in effect["subjects"]})])
                item = row[effect["goal_kind"]].setdefault(key, dict(checker_id=checker, goal_id=effect.get("goal_id"), contract_hash=effect.get("contract_hash"),
                                                                             joint_goal=effect.get("joint_goal", len(effect["subjects"]) > 1),
                                                                             goal_kind=effect["goal_kind"], reasons={}, error_domains={},
                                                                             epoch_id=effect.get("epoch_id"), Q=effect.get("Q"),
                                                                             count=0, outcomes={}, seeds=[]))
                item["count"] += 1
                status = effect["status"]
                item["outcomes"][status] = item["outcomes"].get(status, 0) + 1
                reason = effect["reason_code"]
                item["reasons"][reason] = item["reasons"].get(reason, 0) + 1
                domain = effect.get("error_domain")
                if domain:
                    item["error_domains"][domain] = item["error_domains"].get(domain, 0) + 1
                item["seeds"] = sorted(set([*item["seeds"], trial["seed"]]))
                item["subject_versions"] = sorted(set(item.get("subject_versions", [])) |
                    {c["version"] for c in trial.get("calls", []) if c["invocation_id"] in effect["subjects"]})
    for row in rows.values():
        row["seeds"] = sorted(set(row["seeds"]))
    return list(rows.values())


def facts(packet, material):
    """Only project what this packet already grants, including direction filters."""
    traces = [name for name in material if name.startswith(("traces/", "history/global/traces/"))
              and not name.endswith("_observations.json")]
    return dict(current_program=packet.get("current_program"), representative_traces=sorted(traces),
                execution_stats_file="details/execution_stats.json", trace_count=len(traces),
                context_examples_file=packet.get("execution_baseline_file"),
                data_files=sorted(name for name in material if name.startswith(("attachments/", "bootstrap/"))),
                scope="only current packet material; no additional evidence grants")


def result_observations(values, declared_fields=()):
    """Inspect scalar public results without loading encoded arrays/attachments."""
    from collections import Counter
    def mapping(value):
        if not isinstance(value,dict):return None
        if value.get("__ours_type__")=="dict":return value["items"]
        return value if "__ours_type__" not in value else None
    def kind(value):
        if value is None:return "null"
        if type(value) is bool:return "bool_true" if value else "bool_false"
        if type(value) in (int,float):return "number_zero" if value==0 else "number"
        if isinstance(value,str):return "string"
        if isinstance(value,list):return "empty_list" if not value else "list"
        if isinstance(value,dict):
            tag=value.get("__ours_type__")
            if tag in ("list","tuple"):return ("empty_" if not value["items"] else "")+tag
            if tag=="float":return "nonfinite_float"
            m=mapping(value)
            if m is not None:return "empty_dict" if not m else "mapping"
        return "unprojectable"
    root=Counter("not_recorded" if not recorded else kind(value) for recorded,value in values)
    names=set(declared_fields)
    for recorded,value in values:
        m=mapping(value) if recorded else None
        if m is not None:names.update(k for k,v in m.items() if type(v) is bool or v is None)
    fields={}
    for name in sorted(names):
        counts=Counter();literal=Counter()
        for recorded,value in values:
            m=mapping(value) if recorded else None
            label="not_recorded" if not recorded else "not_mapping" if m is None else "missing" if name not in m else kind(m[name])
            counts[label]+=1
            if m is not None and name in m and label in ("string","number","number_zero"):
                literal[__import__('json').dumps(m[name],allow_nan=False)]+=1
        fields[name]=dict(kinds=dict(counts),values=dict(literal))
    return dict(output_kinds=dict(root),result_fields=fields,
                meaning="Recorded return fields only; returned/boolean/zero/null/missing are distinct, not causal or task-success judgments.")


def execution_facts(waves, contexts=None):
    """Public facts from bound monitor bytes; never decode historical attachments.

    A call links to a context only through an explicit recorded capture identity.
    Returned values describe observed structure, never inferred task benefit.
    """
    import json
    from collections import Counter
    from .execution import load_trace
    from .views import value_schema
    from .monitor import observation_data
    from robolab.agent_tools.contracts import load_public_contract
    contracts=load_public_contract()["tools"]
    rows, calls, seen, outputs = [], [], {}, {}
    context_rows = {(r["execution_id"],r["capture_id"]):r for r in contexts or ()}
    for wave in waves[-3:]:
        for row in wave["rows"]:
            eid=row["execution_id"]
            signature={k:row.get(k) for k in ("program_id","seed","task_outcome","execution_record")}
            if eid in seen:
                if seen[eid]!=signature:raise RuntimeError("conflicting public execution facts")
                continue
            seen[eid]=signature
            source=load_trace(row,verify_files=False)
            record=observation_data(json.loads(source.read(source["monitor_ref"]))) if source.get("monitor_ref") else {}
            rows.append(dict(execution_id=eid, program_id=row["program_id"],seed=row["seed"],
                task_outcome=row["task_outcome"],progress=row.get("progress"),
                public_call_evidence="recorded" if "calls" in record else "unknown",
                source_identity=row.get("execution_record",{}).get("trace_checksum")))
            links={}
            for call in record.get("calls",[]):
                for consumer in call.get("consumers",[]):
                    for op in consumer.get("operations",[]):
                        if "invocation_id" in op:links[op["invocation_id"]]=op["capture_id"]
            for call in record.get("calls",[]):
                # The registry's public call_site is the recorded operation.
                if call.get("scope") is not None or call.get("parent_invocation") is not None:continue
                outputs[(eid,call["invocation_id"])]=call.get("output")
                capture=call.get("capture_id",links.get(call["invocation_id"]))
                entry=context_rows.get((eid,capture))
                calls.append(dict(execution_id=eid,invocation_id=call["invocation_id"],
                    operation=call["call_site"],version=call["version"],status=call.get("status","unknown"),
                    error=call.get("error"),error_type=call.get("error_type","not_recorded"),
                    output_structure=value_schema(call["output"]) if "output" in call else None,
                    output_recorded="output" in call,
                    output_value=(call.get("output") if isinstance(call.get("output"),(bool,int,float,type(None))) else "structure_only") if "output" in call else "not_recorded",
                    capture_id=capture,entry_id=entry["entry_id"] if entry else None,
                    context_binding="verified" if entry else "not_recorded",
                    checkpoints=call.get("checkpoints","not_recorded")))
    def summary(executions):
        ids={r["execution_id"] for r in executions};cc=[c for c in calls if c["execution_id"] in ids]
        operations=[]
        for op in sorted({c["operation"] for c in cc}):
            rr=[c for c in cc if c["operation"]==op]
            errors=Counter(str(c["error"]) for c in rr if c["error"] is not None)
            contract=contracts.get(op,{})
            fields=set(contract.get("stable_fields",()))|set(contract.get("result_fields",{}))
            observations=result_observations([(c["output_recorded"],outputs[(c["execution_id"],c["invocation_id"])]) for c in rr],fields)
            operations.append(dict(operation=op,calls=len(rr),statuses=dict(Counter(c["status"] for c in rr)),
                linked_contexts=sum(c["entry_id"] is not None for c in rr),recorded_errors=dict(errors),
                **observations,details_query=dict(sections=["execution_details"],fields=["public_calls"])))
        return dict(executions=executions,execution_count=len(executions),outcomes=dict(Counter(r["task_outcome"] for r in executions)),
            seeds=sorted({r["seed"] for r in executions}),public_calls=len(cc),operations=operations,
            coverage=dict(monitors_recorded=sum(r["public_call_evidence"]=="recorded" for r in executions),
                linked_calls=sum(c["entry_id"] is not None for c in cc)),
            unit="distinct execution_id; public invocation per execution; no causal attribution")
    latest={r["execution_id"] for r in waves[-1]["rows"]} if waves else set()
    return dict(current_wave=summary([r for r in rows if r["execution_id"] in latest]),
        allowed_history=summary(rows),deduplication="execution_id in last three allowed waves",
        details_file="inputs/details/public_execution_facts.json"), dict(executions=rows,public_calls=calls)
