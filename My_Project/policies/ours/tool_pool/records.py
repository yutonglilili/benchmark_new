"""Frozen history packets, exact version statistics and deterministic cohort selection."""

from collections import Counter, defaultdict
from fractions import Fraction
import math
import random

from .config import DIRECTIONS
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


def history(waves, q, rng, *, evaluations=None):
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
                36 - len(selected),
                labels,
                pick,
                lambda r: r["program_id"],
                lambda r: r["execution_id"],
                rng,
                counts,
                used,
            )
        )
        if len(selected) == 36:
            break
    if q is None:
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


def allocate(wave, seeds, cfg):
    result = {}
    for q in DIRECTIONS:
        known, counts = set(), Counter({label: 0 for label in ("fail", "pass", "unknown")})
        seen = set()
        for trace in wave["fresh"]:
            if trace["execution_id"] in seen:
                continue
            seen.add(trace["execution_id"])
            if trace["seed"] not in seeds:
                raise ValueError("budget seed is not in the frozen cohort")
            label = verdict(effects_for(trace, q))
            if label:
                counts[label] += 1
                if label != "unknown":
                    known.add(trace["seed"])
        k = counts["fail"] + counts["pass"]
        r = Fraction(counts["fail"], k) if k else None
        c = Fraction(k, counts.total()) if counts.total() else None
        cap = 1
        rule = "INSUFFICIENT_OBSERVATION"
        if (
            len(known) >= math.ceil(len(seeds) * Fraction(str(cfg["min_known_seed_fraction"])))
            and c is not None
            and c >= Fraction(str(cfg["min_known_coverage"]))
            and r is not None
        ):
            rule = "OBSERVED_FAILURE"
            if r <= Fraction(str(cfg["low_failure_rate"])):
                cap = 0
                rule = "LOW_OBSERVED_FAILURE"
        result[q] = {
            "inner_cap": cap,
            "rule": rule,
            "counts": dict(counts),
            "known_seed_count": len(known),
            "failure_rate": float(r) if r is not None else None,
            "known_coverage": float(c) if c is not None else None,
        }
    return result


from .scoring_core import quantize, aggregate


def winner(rows, incumbent, seeds, *, progress_first=False):
    groups = defaultdict(list)
    for row in rows:
        groups[row["program_id"]].append(row)
    if not groups or any(sorted(r["seed"] for r in g) != sorted(seeds) for g in groups.values()):
        raise ValueError("incomplete development matrix")
    progress = all(r["progress"] is not None for r in rows)

    def rank(pid):
        g = groups[pid]
        success = -sum(r["task_outcome"] == "success" for r in g)
        score = -quantize(sum(Fraction(str(r["progress"])) for r in g) / len(g)) if progress else 0
        return (
            score if progress_first else success,
            success if progress_first else score,
            pid != incumbent,
            pid,
        )

    return min(groups, key=rank)


def goal_identity(effect):
    return identity([effect["goal_id"],effect["checker_id"],effect.get("epoch_id"),effect["contract_hash"],effect["Q"]])


def statistics(waves, versions):
    def empty():
        return dict(
            attempted=0,
            known_count=0,
            execution_status=Counter(),
            outcomes=Counter(),
            goals={},
            joint_goals={},
            tasks={},
            display_success_rate=0,
            observed_rate=None,
        )

    result = {v: empty() for v in versions}
    seen = set()
    for wave in waves:
        for t in wave["rows"]:
            if t["execution_id"] in seen:
                continue
            seen.add(t["execution_id"])
            calls = {c["invocation_id"]: c for c in t["calls"]}
            independent = defaultdict(list)
            effects_seen = {}
            for e in t["effects"]:
                eid = e.get("effect_id",identity(e))
                if eid in effects_seen:
                    if effects_seen[eid] != e:
                        raise RuntimeError("conflicting effect record: " + eid)
                    continue
                effects_seen[eid] = e
                subjects = set(e["subjects"])
                if not subjects or not subjects <= calls.keys():
                    raise RuntimeError("effect subject missing from actual invocation index")
                field = "joint_goals" if e.get("joint_goal", len(subjects) > 1) else "goals"
                if field == "goals":
                    independent[next(iter(subjects))].append(e)
                for v in {calls[i]["version"] for i in subjects}:
                    entry = result.setdefault(v, empty())
                    key = goal_identity(e)
                    goal = entry[field].setdefault(key, {"goal_id": e["goal_id"], "checker_id":e["checker_id"], "epoch_id":e.get("epoch_id"),
                                                               "contract_hash":e["contract_hash"], "Q": e["Q"], "outcomes": Counter()})
                    goal["outcomes"][e["status"]] += 1
                    condition = identity([e["status"], e["reason"], sorted(e["measurements"])])
                    bucket = goal.setdefault("conditions", {}).setdefault(
                        condition,
                        dict(
                            reason=e["reason"],
                            status=e["status"],
                            measurement_names=sorted(e["measurements"]),
                            count=0,
                        ),
                    )
                    bucket["count"] += 1
                    bucket["evidence_ref"] = "execution_stats/" + v + "/" + key + "/" + condition
                    goal.setdefault("task_outcomes", {}).setdefault(t["task_id"], Counter())[e["status"]] += 1
            for i, c in calls.items():
                entry = result.setdefault(c["version"], empty())
                entry["attempted"] += 1
                entry["execution_status"][c["status"]] += 1
                entry["outcomes"][verdict(independent[i]) or "unknown"] += 1
            for v in {c["version"] for c in calls.values()}:
                result[v]["tasks"].setdefault(t["task_id"], Counter())[t["task_outcome"]] += 1
    for entry in result.values():
        for key in ("goals", "joint_goals"):
            for g in entry[key].values():
                counts = g["outcomes"]
                g["expected_actual_alignment"] = (
                    "mixed"
                    if counts["pass"] and counts["fail"]
                    else "observed_consistent"
                    if counts["pass"]
                    else "observed_not_met"
                    if counts["fail"]
                    else "unknown"
                )
                g["known_coverage"] = (counts["pass"] + counts["fail"]) / sum(counts.values())
        counts = entry["outcomes"]
        k = counts["pass"] + counts["fail"]
        entry.update(
            known_count=k,
            observed_rate=counts["pass"] / k if k else None,
            display_success_rate=counts["pass"] / k if k else 0,
            status="observed"
            if k
            else "jointly_observed"
            if any(g["known_coverage"] for g in entry["joint_goals"].values())
            else "unknown"
            if entry["attempted"]
            else "not_observed",
        )
    return result
