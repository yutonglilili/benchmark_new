"""Report the metered Codex responses in a benchmark run. See the Ours specification §1.4."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
import json
from pathlib import Path


def load(path):
    return json.loads(path.read_bytes())


def instant(text):
    value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError("timestamp must include its UTC offset")
    return value


def price_table(rows):
    table = defaultdict(list)
    for row in rows:
        start, end = instant(row["from"]), instant(row["until"])
        rates = [Decimal(str(row[k])) for k in ("cache_hit", "cache_miss", "output")]
        if (end <= start or not row["source"] or not row["currency"] or not row["model"]
                or any(not n.is_finite() or n < 0 for n in rates)):
            raise ValueError("invalid tariff dates, source, currency, model or per-million prices")
        for left, right, *_ in table[row["model"]]:
            if left < end and start < right:
                raise ValueError("overlapping tariffs for the same model")
        table[row["model"]].append((start, end, row["currency"], rates))
    return table


def split_usage(u):
    inp, out = u["input_tokens"], u["output_tokens"]
    hit, reasoning = u.get("cached_input_tokens"), u.get("reasoning_output_tokens")
    write = u.get("cache_write_input_tokens")
    def integer(x):
        return type(x) is int and x >= 0
    if (not integer(inp) or not integer(out) or (hit is not None and (not integer(hit) or hit > inp))
            or (reasoning is not None and (not integer(reasoning) or reasoning > out))
            or (write is not None and not integer(write))
            or (u.get("total_tokens") is not None and u["total_tokens"] != inp + out)):
        raise ValueError("inconsistent usage")
    counts = Counter(input_tokens=inp, output_tokens=out, total_tokens=inp + out, responses=1)
    if hit is None:
        counts.update(unclassified_input_tokens=inp, missing_cache_split=1)
    else:
        counts.update(cache_hit_input_tokens=hit, cache_miss_input_tokens=inp-hit)
    if reasoning is None:
        counts.update(unclassified_output_tokens=out, missing_reasoning_split=1)
    else:
        counts.update(reasoning_output_tokens=reasoning, other_output_tokens=out-reasoning)
    if write:
        counts["reported_cache_write_tokens"] = write
    return counts


def summarize(run, tariffs=()):
    root = run / "runtime-storage/codex"
    files = sorted(root.glob("*/sessions/*/*/*/*.jsonl"))
    if not files:
        raise ValueError("no native Codex session logs in the selected run")
    price = price_table(tariffs)
    seen, contexts, conflicted = {}, {}, set()
    duplicates = 0
    issues = Counter()
    for path in files:
        with path.open("rb") as stream:
            for line in stream:
                if b'"turn_context"' not in line and b'"token_usage_record"' not in line:
                    if not line.endswith(b"\n"):
                        issues["partial_lines"] += 1
                    continue
                try:
                    event = json.loads(line)
                except ValueError:
                    issues["unreadable_events"] += 1
                    continue
                p = event.get("payload", {})
                if event["type"] == "turn_context":
                    contexts[p["turn_id"]] = (p.get("cwd"), p.get("model"))
                    continue
                if event["type"] != "token_usage_record":
                    continue
                rid = p.get("response_id")
                if not rid:
                    issues["receipts_without_id"] += 1
                    continue
                try:
                    counts = split_usage(p["usage"])
                    turn = p["turn_id"]
                    emitted = instant(event["timestamp"])
                except (KeyError, TypeError, ValueError):
                    conflicted.add(rid)
                    issues["invalid_receipts"] += 1
                    continue
                if rid in seen:
                    prior = seen[rid]
                    if (turn, counts) != prior[:2]:
                        conflicted.add(rid)
                    else:
                        duplicates += 1
                else:
                    seen[rid] = (turn, counts, emitted)

    # A wrapper identifies a submitted/repaired turn and possible missing usage.
    # It never supplies an additional token amount.
    owner = {}
    jobs = []
    for req in sorted(run.glob("ours/tasks/*/model/calls/*/request.json")):
        request = load(req)
        job = dict(task=req.parents[3].name, job=request["job_id"], workspace=request["workspace"],
                   purpose=request.get("purpose"))
        wrapper = req.with_name("response.json")
        if not wrapper.is_file():
            issues["jobs_without_terminal_wrapper"] += 1
            job["usage_status"] = "open_or_interrupted"
        else:
            payload = load(wrapper)["payload"]
            job["usage_status"] = "partial" if payload.get("usage_unknown", True) else "reported"
            if job["usage_status"] == "partial":
                issues["jobs_with_partial_usage"] += 1
            for rid in payload.get("provider_response_ids", []):
                if rid not in seen:
                    issues["wrapper_ids_without_receipt"] += 1
                elif rid in owner and owner[rid] != job["job"]:
                    issues["ambiguous_job_ownership"] += 1
                    owner[rid] = None
                else:
                    owner[rid] = job["job"]
        jobs.append(job)
    by_turn, totals = defaultdict(Counter), Counter()
    bucket_cost = defaultdict(lambda: defaultdict(Decimal))
    for rid, (turn, counts, emitted) in seen.items():
        if rid in conflicted:
            continue
        cwd, model = contexts.get(turn, (None, None))
        if not cwd:
            issues["responses_without_workspace"] += 1
        tariff = next((r for r in price.get(model, []) if r[0] <= emitted < r[1]), None)
        if tariff and not counts["missing_cache_split"] and not counts["reported_cache_write_tokens"]:
            _, _, currency, (hit, miss, out) = tariff
            amount = (counts["cache_hit_input_tokens"] * hit + counts["cache_miss_input_tokens"] * miss
                      + counts["output_tokens"] * out) / Decimal(1_000_000)
            bucket_cost[(turn, owner.get(rid))][currency] += amount
        else:
            counts["unpriced_responses"] = 1
        by_turn[(turn, owner.get(rid))].update(counts)
        totals.update(counts)
    issues["quarantined_response_ids"] = len(conflicted)
    costs = defaultdict(Decimal)
    for currencies in bucket_cost.values():
        for currency, amount in currencies.items():
            costs[currency] += amount
    task_counts, stage_counts = defaultdict(Counter), defaultdict(Counter)
    task_cost, stage_cost = defaultdict(lambda: defaultdict(Decimal)), defaultdict(lambda: defaultdict(Decimal))
    role_counts, role_cost = defaultdict(Counter), defaultdict(lambda: defaultdict(Decimal))
    preparation_stages = {}
    turn_rows = []
    counted_per_turn = Counter()
    for (turn, job), counts in by_turn.items():
        counted_per_turn[turn] += counts["responses"]
        cwd, model = contexts.get(turn, (None, None))
        parts = Path(cwd).parts if cwd else ()
        task, stage = "unattributed", cwd or "unattributed"
        if "tasks" in parts and parts.index("tasks") + 1 < len(parts):
            task = parts[parts.index("tasks") + 1]
        if "stages" in parts and parts[-1] == "workspace":
            stage = "/".join((task, *parts[parts.index("stages") + 1:-1]))
        task_counts[task].update(counts)
        stage_counts[stage].update(counts)
        issued = Path(cwd).parent / "capability.json" if cwd else None
        role = load(issued).get("role") if issued and issued.is_file() else None
        if role in ("A1", "A2", "A12"):
            role_counts[role].update(counts)
            preparation_stages[stage] = role
        for currency, cost in bucket_cost[(turn, job)].items():
            task_cost[task][currency] += cost
            stage_cost[stage][currency] += cost
            if role in ("A1", "A2", "A12"):
                role_cost[role][currency] += cost
        turn_rows.append(dict(turn=turn, workspace=cwd, model=model, job=job, counts=counts,
                              priced_subtotal={c:str(n) for c,n in bucket_cost[(turn,job)].items()} or None))

    transport_gaps = None
    monitor = (run.parent if run.name == "evolution" else run) / "monitoring/http_receipts.jsonl"
    if monitor.is_file():
        transports = defaultdict(set)
        for line in monitor.open():
            try:
                turn, status, transport = json.loads(line)
            except (ValueError, TypeError):
                issues["invalid_transport_lines"] += 1
                continue
            if str(status) == "200":
                transports[turn].add(transport)
        transport_gaps = {t:len(ids)-counted_per_turn[t] for t,ids in transports.items()
                          if len(ids) > counted_per_turn[t]}

    def groups(counts, costs):
        return {k:dict(counts=v, priced_subtotal={c:str(n) for c,n in costs[k].items()} or None)
                for k,v in counts.items()}
    combined = Counter(role_counts.get("A1", {}))
    combined.update(role_counts.get("A2", {}))
    preparation = dict(by_role=groups(role_counts, role_cost),
        per_a2_stage={k:v for k,v in groups(stage_counts,stage_cost).items() if preparation_stages.get(k)=="A2"},
        a1_plus_all_a2=dict(counts=combined),
        scope="Same deduplicated native responses, including compaction/recovery. Historical A12 retains its issued role. Compare A12 with A1 + all A2, not A1 alone.")
    return dict(ours_preparation=preparation, run=str(run), receipt_scope="known_native_responses", totals=totals,
                duplicates_ignored=duplicates, issues=issues, quarantined_ids=sorted(conflicted),
                tariffs=tariffs, priced_subtotal={k:str(v) for k,v in costs.items()} or None,
                http_200_excess_over_receipts_by_turn=transport_gaps,
                jobs=jobs, turns=turn_rows, tasks=groups(task_counts, task_cost), stages=groups(stage_counts, stage_cost))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="run directory containing runtime-storage/codex")
    parser.add_argument("--tariffs", type=Path, help="dated per-million prices for this run's provider and account")
    args = parser.parse_args()
    print(json.dumps(summarize(args.run.resolve(), load(args.tariffs) if args.tariffs else []),
                     ensure_ascii=False, indent=2))
