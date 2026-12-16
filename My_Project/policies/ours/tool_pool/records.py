"""Frozen history packets, exact version statistics and deterministic cohort selection."""

from collections import Counter, defaultdict
from fractions import Fraction
import random

from .scoring_core import aggregate, quantize
from .storage import identity, read_json

LABELS = ("improve", "regress", "tie", "error")


def rng_for(seed, *path):
    return random.Random(int(identity([seed, path]), 16))


def sample(rows, limit, labels, label, group, key, rng, counts=None, used=None):
    counts = Counter() if counts is None else counts
    used = defaultdict(Counter) if used is None else used
    buckets = defaultdict(lambda: defaultdict(list))
    for row in sorted(rows, key=key):
        bucket = label(row)
        if bucket in labels:
            buckets[bucket][group(row)].append(row)
    selected = []
    while buckets and len(selected) < limit:
        bucket = min(buckets, key=lambda b: (counts[b], labels.index(b)))
        groups = buckets[bucket]
        least = min(used[bucket][g] for g in groups)
        g = rng.choice(sorted(g for g in groups if used[bucket][g] == least))
        items = groups[g]
        selected.append(items.pop(rng.randrange(len(items))))
        counts[bucket] += 1
        used[bucket][g] += 1
        if not items:
            del groups[g]
        if not groups:
            del buckets[bucket]
    return selected


def effects_for(trace, q):
    actual = {c["invocation_id"] for c in trace["calls"]}
    return [e for e in trace["effects"] if e["Q"] == q and e["subjects"] and set(e["subjects"]) <= actual]


def verdict(effects):
    statuses = {e["status"] for e in effects}
    return next((s for s in ("fail", "unknown", "pass") if s in statuses), None)


TRACE_LIMIT = 36


def history(waves, q, rng, *, evaluations=None, include_results=True):
    counts, used, selected, linked = Counter(), defaultdict(Counter), [], {}
    for wave in reversed(waves[-3:]):
        rows = wave["fresh"]
        if q:
            pick = lambda r: verdict(effects_for(r, q))
            labels = ("fail", "unknown", "pass")
        else:
            pick = lambda r: r["task_outcome"]
            labels = ("success", "failure")
        selected.extend(
            sample(
                rows,
                TRACE_LIMIT - len(selected),
                labels,
                pick,
                lambda r: r["program_id"],
                lambda r: r["execution_id"],
                rng,
                counts,
                used,
            )
        )
        if len(selected) == TRACE_LIMIT:
            break
    if q is None or not include_results:
        return {"traces": [r["execution_id"] for r in selected]}
    final_evaluations = {}
    for trace in selected:
        ids = {i for e in effects_for(trace, q) for i in e["subjects"]}
        for c in trace["calls"]:
            if c["invocation_id"] not in ids:
                continue
            ref = c.get("evaluation_ref")
            if ref is None:
                continue
            else:
                if ref not in final_evaluations:
                    if not isinstance(ref, str) or len(ref) != 64 or any(ch not in "0123456789abcdef" for ch in ref):
                        raise ValueError("invalid final evaluation reference")
                    final = read_json(evaluations / (ref + ".json"))
                    if identity(final) != ref:
                        raise RuntimeError("final evaluation content changed")
                    final_evaluations[ref] = final
                final = final_evaluations[ref]
                if final["version"] != c["version"]:
                    raise RuntimeError("final evaluation belongs to another tool version")
                rows = final["rows"]
            for r in rows:
                if q in r["direction_Q"]:
                    linked[r["result_id"]] = r
    results = sample(
        linked.values(),
        72,
        LABELS,
        lambda r: r["label"],
        lambda r: (r["epoch_id"], r["version"]),
        lambda r: r["result_id"],
        rng,
    )
    return {"traces": [r["execution_id"] for r in selected], "results": [r["result_id"] for r in results]}



SELECTION_RULE = "ours-dev-success-progress-new-on-tie-v1"


def development_scores(rows, seeds):
    groups = defaultdict(list)
    for row in rows:
        groups[row["program_id"]].append(row)
    if not seeds or not groups or any(sorted(r["seed"] for r in g) != sorted(seeds) for g in groups.values()):
        raise ValueError("incomplete development matrix")
    scores = {}
    for pid, group in groups.items():
        try:
            if any(type(r["progress"]) not in (int, float, str) for r in group):
                raise ValueError("missing official progress")
            progress = [Fraction(str(r["progress"])) for r in group]
            if any(not 0 <= value <= 1 for value in progress):
                raise ValueError("invalid official progress")
        except (KeyError, ValueError, ZeroDivisionError) as exc:
            raise ValueError("missing or invalid official progress") from exc
        scores[pid] = (Fraction(sum(r["task_outcome"] == "success" for r in group), len(group)),
                       sum(progress) / len(group))
    return scores


def winner(rows, program_order, seeds):
    """Only this round's legal submissions compete, including cached programs."""
    scores = development_scores(rows, seeds)
    if not program_order:
        raise ValueError("no legal candidate")
    return max(program_order, key=lambda c: (*scores[c["program_id"]], -c["index"]))["program_id"]


def select_evolution(rows, program_order, best_before, seeds):
    scores = development_scores(rows, seeds)
    round_best = winner(rows, program_order, seeds)
    best_after = round_best if best_before is None or scores[round_best] >= scores[best_before] else best_before
    return dict(round_best=round_best, best_before=best_before, best_after=best_after,
                selection_rule=SELECTION_RULE)


def goal_identity(effect):
    return identity([effect["goal_id"],effect["checker_id"],effect.get("epoch_id"),effect["contract_hash"],effect["Q"]])


def condition_identity(effect):
    return identity([effect["status"],effect["reason"],sorted(effect["measurements"])])


def statistics(waves, versions):
    def dimension():
        return dict(requested=False, outcomes=Counter(), joint_outcomes=Counter(), reasons=Counter(),
            error_domains=Counter(), known_coverage=None, observed_pass_rate=None, status="not_requested")
    def empty():
        return dict(runtime=dict(attempted=0, statuses=Counter()), output_quality=dimension(),
            execution_effect=dimension(), task_outcomes={}, goals={}, joint_goals={})
    result, seen, effects_seen = {v:empty() for v in versions}, {}, {}
    for wave in waves:
        for t in wave["rows"]:
            eid = t["execution_id"]
            physical = [t["task_id"], t["task_outcome"], t.get("progress"),
                        [{k:v for k,v in c.items() if k != "evaluation_ref"} for c in t["calls"]]]
            first_execution = eid not in seen
            if not first_execution and seen[eid] != physical:
                raise RuntimeError("conflicting repeated physical execution evidence")
            seen[eid] = physical
            calls = {c["invocation_id"]:c for c in t["calls"]}
            for e in t["effects"]:
                key = e["effect_id"] if "effect_id" in e else identity(e)
                if key in effects_seen:
                    if effects_seen[key] != e:
                        raise RuntimeError("conflicting effect record: " + key)
                    continue
                effects_seen[key] = e
                subjects = set(e["subjects"])
                if not subjects or not subjects <= calls.keys():
                    raise RuntimeError("effect subject missing from actual invocation index")
                kind = e["goal_kind"]
                if kind not in ("output_quality", "execution_effect"):
                    raise RuntimeError("invalid observed goal_kind")
                joint = e.get("joint_goal", len(subjects) > 1)
                field = "joint_goals" if joint else "goals"
                for v in {calls[i]["version"] for i in subjects}:
                    entry = result.setdefault(v, empty())
                    dim = entry[kind]; dim["requested"] = True
                    dim["joint_outcomes" if joint else "outcomes"][e["status"]] += 1
                    dim["reasons"][e["reason_code"]] += 1
                    if e.get("error_domain"):
                        dim["error_domains"][e["error_domain"]] += 1
                    gid = goal_identity(e)
                    goal = entry[field].setdefault(gid, dict(goal_id=e["goal_id"], checker_id=e["checker_id"],
                        epoch_id=e.get("epoch_id"), contract_hash=e["contract_hash"], Q=e["Q"],
                        goal_kind=kind, outcomes=Counter(), reasons=Counter(), conditions={}))
                    goal["outcomes"][e["status"]] += 1
                    goal["reasons"][e["reason_code"]] += 1
                    condition = condition_identity(e)
                    bucket = goal["conditions"].setdefault(condition, dict(reason=e["reason"], reason_code=e["reason_code"],
                        status=e["status"], error_domain=e.get("error_domain"), measurement_names=sorted(e["measurements"]),
                        checkpoint_ref=e["checkpoint_ref"], reference_availability=e.get("reference_availability", {}),
                        condition_id=condition, count=0))
                    bucket["count"] += 1
            if not first_execution:
                continue
            for c in calls.values():
                entry = result.setdefault(c["version"], empty())
                entry["runtime"]["attempted"] += 1
                entry["runtime"]["statuses"][c["status"]] += 1
            for v in {c["version"] for c in calls.values()}:
                result[v]["task_outcomes"].setdefault(t["task_id"], Counter())[t["task_outcome"]] += 1
    for entry in result.values():
        for kind in ("output_quality", "execution_effect"):
            dim = entry[kind]
            counts = dim["outcomes"]
            joint = dim["joint_outcomes"]
            total = sum(counts.values())
            known = counts["pass"] + counts["fail"]
            dim.update(known_coverage=known / total if total else None,
                observed_pass_rate=counts["pass"] / known if known else None,
                status="observed" if total else "jointly_observed" if sum(joint.values()) else "not_requested")
        for field in ("goals", "joint_goals"):
            for g in entry[field].values():
                counts = g["outcomes"]
                g["known_coverage"] = (counts["pass"] + counts["fail"]) / sum(counts.values())
    return result
