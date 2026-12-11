"""Offline, reviewable task token budgets. This module never launches a model.

Each observation is one logical stage with every attempt, repair and compaction
already included. Candidate implementations are not additional A3 stage calls.
Missing measurements stay unknown; allocations are not observations.
"""
import argparse
from collections import defaultdict
import csv
import hashlib
import json
import math
from pathlib import Path
import statistics


ROLES = ("A1", "A2", "A3", "A4", "A5")


def read_json(path):
    return json.loads(Path(path).read_text())


def identity(path):
    path = Path(path).resolve()
    return {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def integer(value, label):
    if type(value) is not int or value < 0:
        raise ValueError(label + " must be a nonnegative integer")
    return value


def csv_rows(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def audit_baseline(task_file, role_file, stage_file, turn_ledger_file=None):
    """Reconcile archived totals with original native wrappers, without text export."""
    task_rows, role_rows, stage_rows = map(csv_rows, (task_file, role_file, stage_file))
    tasks = {}
    for row in task_rows:
        task = row["task"]
        if task in tasks:
            raise ValueError("duplicate baseline task " + task)
        tasks[task] = {k: int(row[k]) for k in
                       ("fix_total", "evo_actor", "evo_coordinator", "evo_total", "full_total")}
    stage_groups = defaultdict(list)
    seen_sources, seen_native_sources, seen_turns = set(), set(), set()
    receipts, unknown = [], []
    canonical_turns = None
    if turn_ledger_file is not None:
        if Path(turn_ledger_file).is_file():
            canonical = read_json(turn_ledger_file)
            entries = canonical["aspire_selected_turns"]
            canonical_turns = {entry["turn"]: entry for entry in entries}
            if len(entries) != len(canonical_turns):
                raise ValueError("duplicate canonical ASPIRE turn")
            if any(canonical.get("aspire_ledger_issues", {}).values()):
                unknown.append(str(turn_ledger_file) + ":unresolved_ledger_issues")
        else:
            unknown.append(str(turn_ledger_file))
    for row in stage_rows:
        source = Path(row["source"]).resolve()
        if str(source) in seen_sources:
            raise ValueError("duplicate baseline stage source")
        seen_sources.add(str(source))
        stage_groups[(row["task"], row["phase"], row["role"])].append(row)
        inp, out = int(row["input_tokens"]), int(row["output_tokens"])
        if inp + out != int(row["total_tokens"]):
            raise ValueError("baseline stage input/output total mismatch")
        if int(row["cache_hit_input_tokens"]) + int(row["cache_miss_input_tokens"]) != inp:
            raise ValueError("baseline cache partitions do not reconcile")
        if not source.is_file():
            unknown.append(str(source))
            continue
        wrapper = read_json(source)
        if wrapper.get("usage_unknown") is not False or wrapper.get("usage_accounting", {}).get("complete") is not True:
            unknown.append(str(source))
        usage = wrapper.get("usage", {})
        if usage.get("input_tokens") != inp or usage.get("output_tokens") != out:
            raise ValueError("baseline wrapper differs from archived stage")
        ids = set(wrapper.get("provider_response_ids", []))
        if not ids:
            unknown.append(str(source) + ":response_ids_missing")
        # Historical provider_response_ids also contain local notification and
        # tool IDs. Deduplicate ownership by native control turn, not those IDs.
        native_files = list(wrapper.get("native_responses", []))
        if not native_files:
            unknown.append(str(source) + ":native_responses_missing")
        native_inputs, native_outputs, native_ids, stage_turns = [], [], set(), set()
        for native_path in native_files:
            native_path = str(Path(native_path).resolve())
            if native_path in seen_native_sources:
                raise ValueError("baseline native receipt file charged twice")
            seen_native_sources.add(native_path)
            if not Path(native_path).is_file():
                unknown.append(native_path)
                continue
            native = read_json(native_path)
            accounting = native.get("usage_accounting", {})
            if native.get("usage_unknown") is not False or accounting.get("complete") is not True or accounting.get("estimated") is not False:
                unknown.append(native_path)
            attempts = accounting.get("attempts")
            if not isinstance(attempts, list) or not attempts:
                unknown.append(native_path + ":attempts_missing_or_empty")
                attempts = []
            for attempt in attempts:
                if not isinstance(attempt, dict):
                    unknown.append(native_path + ":attempt_identity_invalid")
                    continue
                turn = attempt.get("turn")
                if attempt.get("usage_reported") is not True:
                    unknown.append(native_path + ":attempt_usage_unknown")
                if not isinstance(turn, str) or not turn.strip():
                    unknown.append(native_path + ":attempt_turn_missing")
                elif turn in seen_turns:
                    raise ValueError("baseline native turn charged twice")
                else:
                    seen_turns.add(turn)
                    stage_turns.add(turn)
            native_usage = native.get("usage", {})
            native_inputs.append(native_usage.get("input_tokens"))
            native_outputs.append(native_usage.get("output_tokens"))
            ids_here = set(native.get("provider_response_ids", []))
            native_ids.update(ids_here)
            receipts.append(identity(native_path))
        if len(native_inputs) == len(native_files) and native_inputs and all(v is not None for v in native_inputs + native_outputs):
            if sum(native_inputs) != inp or sum(native_outputs) != out or native_ids != ids:
                raise ValueError("baseline native receipts differ from wrapper")
        else:
            unknown.append(str(source) + ":native_usage_missing")
        if canonical_turns is not None:
            if not stage_turns <= canonical_turns.keys():
                raise ValueError("native turn absent from canonical ASPIRE usage ledger")
            if stage_turns and len(native_inputs) == len(native_files):
                for field in ("input_tokens", "output_tokens", "total_tokens", "responses",
                              "cache_hit_input_tokens", "cache_miss_input_tokens",
                              "reasoning_output_tokens", "other_output_tokens"):
                    if sum(canonical_turns[turn]["counts"][field] for turn in stage_turns) != int(row[field]):
                        raise ValueError("canonical native usage differs from stage: " + field)
        receipts.append(identity(source))
    groups = {}
    for row in role_rows:
        key = (row["task"], row["phase"], row["role"])
        if key in groups:
            raise ValueError("duplicate baseline role")
        stages = stage_groups.get(key, [])
        for field in ("input_tokens", "output_tokens", "total_tokens", "responses",
                      "cache_hit_input_tokens", "cache_miss_input_tokens",
                      "reasoning_output_tokens", "other_output_tokens"):
            if sum(int(stage[field]) for stage in stages) != int(row[field]):
                raise ValueError("baseline role does not reconcile: " + str(key))
        if len(stages) != int(row["stages"]):
            raise ValueError("baseline stage count does not reconcile")
        groups[key] = int(row["total_tokens"])
    if set(groups) != set(stage_groups):
        raise ValueError("baseline role coverage differs")
    if {key[0] for key in groups} != set(tasks):
        raise ValueError("baseline task coverage differs")
    for task, row in tasks.items():
        fix = sum(v for (t, phase, _), v in groups.items() if t == task and phase == "fix")
        actor = groups[(task, "evo", "evo")]
        coordinator = groups[(task, "evo", "coordinator")]
        if row != dict(fix_total=fix, evo_actor=actor, evo_coordinator=coordinator,
                       evo_total=actor + coordinator, full_total=fix + actor + coordinator):
            raise ValueError("baseline task total does not reconcile")
    if canonical_turns is not None and not unknown and seen_turns != set(canonical_turns):
        raise ValueError("canonical ASPIRE turns were omitted")
    source_files = [task_file, role_file, stage_file]
    if turn_ledger_file is not None and Path(turn_ledger_file).is_file():
        source_files.append(turn_ledger_file)
    return dict(tasks=tasks, usage_complete=not unknown, missing_or_unknown=unknown,
                stage_count=len(stage_rows), native_control_turn_count=len(seen_turns),
                reported_usage_response_count=sum(int(row["responses"]) for row in stage_rows),
                files=[identity(p) for p in source_files],
                original_receipts=receipts,
                scope="Main: shared historical Fix + task Evo actor and coordinator. "
                      "Robot perception/VLM, host analysis and money are outside this token ledger.")


def validate_config(config):
    if set(config.get("current_version", {})) != {"code_revision", "configuration_id", "input_cohort_id"}:
        raise ValueError("current_version must bind code, configuration and input cohort")
    if not all(isinstance(value, str) and value for value in config["current_version"].values()):
        raise ValueError("current_version identity values must be nonempty strings")
    shares = config["budget_shares"]
    if set(shares) != set(ROLES) | {"repair_reserve"}:
        raise ValueError("explicit A1-A5 and repair_reserve shares required")
    if any(type(v) not in (float, int) or not 0 <= v <= 1 for v in shares.values()):
        raise ValueError("budget shares must be fractions")
    if abs(sum(shares.values()) - 1) > 1e-9:
        raise ValueError("budget shares must sum to one")
    multiples = config["target_multiples"]
    if (not isinstance(multiples, (list, tuple)) or len(multiples) != 2
            or any(type(v) not in (int, float) or not math.isfinite(v) for v in multiples)):
        raise ValueError("target multiples must be two finite numbers, excluding bool")
    preferred, ceiling = multiples
    if not 0 < preferred <= ceiling:
        raise ValueError("invalid target multiples")
    if integer(config["minimum_observations_per_role"], "minimum observations") < 1:
        raise ValueError("at least one observation required")
    if integer(config["minimum_independent_repeats_per_role"], "minimum independent repeats") < 2:
        raise ValueError("at least two independent repetitions required")
    names = set()
    for scenario in config["scenarios"]:
        key = (scenario["task"], scenario["name"])
        if key in names:
            raise ValueError("duplicate task scenario")
        names.add(key)
        calls = scenario["role_calls"]
        if set(calls) != set(ROLES):
            raise ValueError("every scenario needs explicit A1-A5 logical stage calls")
        for role, count in calls.items():
            integer(count, role)


def stage_observations(records):
    """Count all outcomes; do not add cache, reasoning or compaction subsets twice."""
    grouped, seen = defaultdict(list), set()
    for record in records:
        if record["id"] in seen:
            raise ValueError("duplicate logical stage observation")
        seen.add(record["id"])
        if record["role"] not in ROLES:
            raise ValueError("unknown role")
        if record.get("all_attempts_included") is not True:
            raise ValueError("observations must cover failed and repaired attempts")
        values = [record.get("input_tokens"), record.get("output_tokens")]
        for value in values:
            if value is not None:
                integer(value, "usage")
        total = sum(values) if all(v is not None for v in values) else None
        if record.get("total_tokens") is not None and total is not None and record["total_tokens"] != total:
            raise ValueError("total must equal input plus output")
        for subset, parent in (("cached_input_tokens", values[0]), ("reasoning_output_tokens", values[1])):
            value = record.get(subset)
            if value is not None:
                integer(value, subset)
                if parent is not None and value > parent:
                    raise ValueError(subset + " exceeds containing token count")
        complete = (record.get("usage_complete") is True and total is not None
                    and record.get("compaction_metering_complete") is True)
        grouped[(record["task"], record["role"])].append(dict(record, counted_tokens=total,
            known_tokens=sum(value for value in values if value is not None), complete=complete))
    return grouped


def repeat_evidence(samples, minimum):
    """A second inner stage or repaired attempt is not an independent repetition."""
    identities = [(row.get("run_id"), row.get("repeat_id")) for row in samples]
    valid = [(run, repeat) for run, repeat in identities
             if all(isinstance(value, str) and value.strip() for value in (run, repeat))]
    complete = bool(samples) and len(valid) == len(samples)
    pairs = set(valid)
    # Independent repetitions use distinct run and repetition identities. A
    # renamed repeat within one run, or resumed runs for one repeat, cannot add
    # evidence of independence. Multiple stages may share the same valid pair.
    consistent = len(pairs) == len({run for run, _ in pairs}) == len({repeat for _, repeat in pairs})
    count = len(pairs) if consistent else None
    return dict(repeat_identity_complete=complete, repeat_identity_consistent=consistent,
                independent_repeat_count=count, enough_repeats=complete and consistent and count >= minimum)


def make_report(config, observations, baseline):
    validate_config(config)
    grouped = stage_observations(observations["records"])
    output = []
    preferred, ceiling = config["target_multiples"]
    same_version = (observations.get("compatible_with_evaluated_code") is True
                    and observations.get("observed_version") == config["current_version"])
    for scenario in config["scenarios"]:
        task = scenario["task"]
        reference = baseline["tasks"][task]
        for scope in ("shared_fix_full", "evo_only"):
            fix = reference["fix_total"] if scope == "shared_fix_full" else 0
            denominator = reference["evo_total"] + fix
            available = [multiple * denominator - fix for multiple in (preferred, ceiling)]
            role_rows = {}
            all_complete = all_sufficient = all_repeated = all_quality = True
            known_mean = known_peak = 0
            for role, calls in scenario["role_calls"].items():
                samples = grouped.get((task, role), [])
                complete = bool(samples) and all(r["complete"] for r in samples)
                sufficient = len(samples) >= config["minimum_observations_per_role"]
                repetitions = repeat_evidence(samples, config["minimum_independent_repeats_per_role"])
                repetitions["enough_repeats"] &= same_version
                quality = bool(samples) and all(r.get("delivery") == "accepted" and r.get("independent_quality_passed") is True for r in samples)
                known = [r["known_tokens"] for r in samples]
                # Unknown samples remain in the denominator: their known counts
                # are only a lower bound, never a complete mean or zero-cost run.
                known_average = statistics.mean(known) if samples else 0
                known_maximum = max(known, default=0)
                average = known_average if complete else None
                maximum = known_maximum if complete else None
                limits = [total * config["budget_shares"][role] / calls if calls else None for total in available]
                if calls:
                    all_complete &= complete
                    all_sufficient &= sufficient
                    all_repeated &= repetitions["enough_repeats"]
                    all_quality &= quality
                    known_mean += known_average * calls
                    known_peak += known_maximum * calls
                def cost_status(value):
                    if not calls:
                        return "not_scheduled"
                    if value is None or not baseline["usage_complete"]:
                        return "unknown"
                    return "within_preferred" if value <= limits[0] else "within_ceiling" if value <= limits[1] else "over_ceiling"
                role_rows[role] = dict(calls=calls, observation_count=len(samples), usage_complete=complete,
                    enough_observations=sufficient, **repetitions,
                    delivery_and_independent_quality_passed=quality,
                    mean_stage_tokens=average, max_observed_stage_tokens=maximum,
                    known_mean_stage_lower_bound=known_average if samples else None,
                    preferred_per_stage_tokens=limits[0], ceiling_per_stage_tokens=limits[1],
                    mean_cost_status=cost_status(average), max_observed_cost_status=cost_status(maximum),
                    charged_failed_or_repaired_stages=sum(r.get("delivery") != "accepted" or r.get("job_count", 1) > 1 for r in samples))
            complete = all_complete and baseline["usage_complete"]
            def projection(known):
                measured = fix + known
                # Reserve is a planning buffer on top of observed all-attempt
                # cost. It is never reported as measured repair expenditure.
                buffered = measured + available[1] * config["budget_shares"]["repair_reserve"]
                status = "unknown"
                if complete:
                    status = "within_ceiling" if buffered <= ceiling * denominator else "over_ceiling"
                elif buffered > ceiling * denominator:
                    status = "over_ceiling_known_lower_bound"
                return dict(total_tokens=measured if complete else None,
                    known_projected_lower_bound_tokens=measured,
                    ratio_to_aspire=measured / denominator if complete else None,
                    buffered_total_tokens=buffered if complete else None,
                    buffered_known_lower_bound_tokens=buffered, budget_status=status)
            mean_projection, peak_projection = projection(known_mean), projection(known_peak)
            qualified = (complete and all_sufficient and all_repeated and all_quality and same_version
                         and peak_projection["budget_status"] == "within_ceiling"
                         and all(r["max_observed_cost_status"] in ("within_preferred", "within_ceiling", "not_scheduled") for r in role_rows.values()))
            output.append(dict(task=task, scenario=scenario["name"], scope=scope,
                reference_tokens=denominator, shared_fix_tokens=fix,
                preferred_total_tokens=preferred * denominator, ceiling_total_tokens=ceiling * denominator,
                preferred_evolution_budget_tokens=available[0], ceiling_evolution_budget_tokens=available[1],
                ceiling_repair_reserve_tokens=available[1] * config["budget_shares"]["repair_reserve"],
                roles=role_rows, mean_projection=mean_projection, observed_max_projection=peak_projection,
                usage_complete=complete, enough_observations=all_sufficient, enough_repeats=all_repeated,
                delivery_and_independent_quality_passed=all_quality, compatible_with_evaluated_code=same_version,
                qualified_for_full_test=qualified))
    return dict(schema_version=2, baseline=baseline, assumptions=config,
                observation_source={k: v for k, v in observations.items() if k != "records"}, scenarios=output,
                accounting="total=input+output; cache/reasoning are subsets; failures, repairs and compaction included; missing stays unknown",
                projection_limits="Historical stage footprint and observed-max projections are planning scenarios, not probability bounds. "
                                  "A full-test qualification also requires complete same-version A1-A5 measurements, explicit independent run/repeat identities and independent quality. "
                                  "The shared Fix view allocates old costs equally; it does not measure a new end-to-end run.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--observations", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    config, observations = read_json(args.config), read_json(args.observations)
    root = args.config.resolve().parent
    paths = [root / config["baseline_files"][key] for key in ("task_totals", "role_totals", "agent_stages")]
    turn_ledger = config["baseline_files"].get("native_turn_ledger")
    result = make_report(config, observations, audit_baseline(*paths, root / turn_ledger if turn_ledger else None))
    result["input_files"] = [identity(args.config), identity(args.observations)]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"output": str(args.output), "scenarios": len(result["scenarios"]),
                      "qualified": sum(r["qualified_for_full_test"] for r in result["scenarios"])}))


if __name__ == "__main__":
    main()
