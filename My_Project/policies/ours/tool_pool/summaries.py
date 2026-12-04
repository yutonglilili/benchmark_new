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
