"""Develop an evolutionary program, then compare it with Fix on independent seeds."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

from .agent import DeliveryError, submission_json
from .config import DIRECTIONS
from .execution import execute_wave
from .records import winner
from .search import Analysis, ProblemSearch
from .storage import encode, identity, publish, read_json
from .views import bootstrap_summary


def _route_packet(packet, material, prefix):
    """Prefix file references, including references embedded in JSON evidence."""
    import json
    names = {name:(name if name.startswith(("payloads/", "dependencies/", "snapshots/")) else prefix + "/" + name) for name in material}
    def routed(value):
        if isinstance(value, str):
            return names.get(value, value)
        if isinstance(value, list):
            return [routed(v) for v in value]
        if isinstance(value, dict):
            return {k:routed(v) for k,v in value.items()}
        return value
    files = {}
    for name, value in material.items():
        if name.endswith(".json"):
            data = value.read_bytes() if hasattr(value,"read_bytes") else value
            try:
                value = encode(routed(json.loads(data)))
            except (ValueError, TypeError, UnicodeDecodeError):
                pass
        files[names[name]] = value
    return routed(packet), files


def _search_problems(s, outer, waves, reference, allowed):
    directory = s.root / f"outer_{outer:02d}"
    contexts = s.contexts(waves)
    packet, materials = s.packet(waves,None,"A12",reference)
    packet, materials = _route_packet(packet,materials,"history/global")
    materials["history/global/packet.json"] = encode(packet)
    packet["global_package"] = dict(file="history/global/packet.json",trace_count=len(packet["history"]["traces"]))
    entries = {}
    for q in DIRECTIONS:
        qp, qm = s.packet(waves,q,"A12",reference)
        qp, qm = _route_packet(qp,qm,"history/directions/"+q)
        entry = "history/directions/" + q + "/packet.json"
        materials.update(qm)
        materials[entry] = encode(qp)
        entries[q] = dict(file=entry,trace_count=len(qp["history"]["traces"]))
    packet["direction_packages"] = entries
    packet["matrix"] = s.matrix_scores(waves)
    # W0 public examples are independent of checker-labelled direction traces.
    baseline, examples = bootstrap_summary(waves[-1], contexts)
    packet["execution_baseline_file"] = "bootstrap/execution_baseline.json"
    for n,(operation,data) in enumerate(examples.items(),1):
        file = f"bootstrap/observation_{n:03d}.json"
        baseline["public_operations"][operation]["example_file"] = file
        materials[file] = data
    materials[packet["execution_baseline_file"]] = encode(baseline)
    states = Analysis(s,outer,packet,materials,contexts,allowed).run()
    def run_problem(state):
        problem = state["problem"]
        path = directory/"problems"/problem["id"]/"handoff.json"
        if path.exists():
            return read_json(path)
        pp, pm = s.packet(waves,problem["Q"],"A3",reference)
        search = ProblemSearch(s,outer,problem,pp,pm,contexts,allowed)
        search.load_state(state)
        result = search.run()
        return publish(path,result)
    candidates = {}
    with ThreadPoolExecutor(max_workers=len(states)) as workers:
        for result in workers.map(run_problem,states):
            candidates.update(result)
    if not candidates:
        raise DeliveryError("all problem searches failed to produce a valid Top1")
    return candidates


def delivery_summaries(s, outer, candidates):
    result = []
    for path in sorted((s.root / f"outer_{outer:02d}" / "problems").glob("p*/problem_state.json")):
        state = read_json(path)
        result.append(dict(problem=state["problem"], objective=state["target"]["objective"],
            epoch_id=state["epoch_id"],
            handoff=[dict(version=v,ranking=c["ranking"]) for v,c in candidates.items() if c["epoch_id"]==state["epoch_id"]]))
    return result


def run_task(s, start_pool):
    from .interpretation import check_waves
    check_waves(s.root, getattr(s, "prior_waves", ()))
    initial = s.builder.initial()
    evolution = initial
    waves, seen = [], set()
    pool_ref = start_pool
    def matrix(programs, incumbent):
        result = execute_wave(programs, incumbent, s.manifest, s.seeds, s.cache,
            seen_execution_ids=seen)
        if not result["complete"]:
            raise RuntimeError("native matrix has no complete trusted cohort")
        return result
    path = s.root / "wave_00.json"
    w0 = read_json(path) if path.exists() else publish(path, s.wave(matrix([initial], None), [initial], None, 0, bootstrap=True))
    waves.append(w0)
    seen.update(r["execution_id"] for r in w0["rows"])
    success = all(r["task_outcome"] == "success" for r in w0["rows"])
    for outer in range(1, s.method["max_outer_rounds"] + 1):
        if success:
            break
        s.outer = outer
        directory = s.root / f"outer_{outer:02d}"
        end = directory / "outer_receipt.json"
        if end.exists():
            receipt = read_json(end)
            pool_ref = receipt["after"]
            evolution = s.program(receipt["winner"]) if receipt["winner"] else None
            if receipt["wave"]:
                w = read_json(directory / "wave.json")
                waves.append(w)
                seen.update(r["execution_id"] for r in w["rows"])
            success = receipt["winner_all_success"]
            continue
        before = pool_ref
        s.formal = s.pool.load(pool_ref)
        allowed = s.offered_tools()
        wave_file = directory / "wave.json"
        if wave_file.exists():
            w = read_json(wave_file)
            candidates = read_json(directory / "C_t.json")
            evolution = s.program(w["winner"])
        else:
            reference = evolution
            candidates = _search_problems(s, outer, waves, reference, allowed)
            publish(directory / "C_t.json", candidates)
            packet, materials = s.packet(waves, None, "A4", reference)
            offered, aliases = s.program_tools(allowed | candidates, candidates, reference)
            packet["formal_tools"] = s.describe({v:t for v,t in offered.items() if v not in candidates}, materials)
            packet["inherited_aliases"] = reference["registry"]["aliases"]
            packet["problem_summaries"] = delivery_summaries(s, outer, candidates)
            packet.update(candidates=s.describe(candidates, materials, "candidate"),
                          matrix=s.matrix_scores(waves), execution_stats=s.stats(waves, candidates))
            try:
                programs = s.stages.run(f"outer_{outer:02d}/programs", "A4", packet, materials,
                    accept=lambda draft: s.programs(draft, allowed | candidates, candidates, pool_ref, incumbent=reference))
            except DeliveryError as exc:
                publish(directory / "invalid_program_set.json", dict(error=str(exc)))
                programs = {}
            if not programs:
                raise DeliveryError("A4 produced no valid programs; outer round failed")
            result = matrix(list(programs.values()), evolution)
            w = s.wave(result, list(programs.values()), evolution, outer)
            selected = winner(w["rows"], evolution["program_id"] if evolution else None, s.seeds,
                              progress_first="combo_skill_tasks" in s.task["task_file"])
            evolution = s.program(selected)
            w = publish(wave_file, dict(w, winner=selected, before=before))
        waves.append(w)
        seen.update(r["execution_id"] for r in w["rows"])
        comparison = s.trial_report(w, candidates)
        publish(directory / "trial_report.json", comparison)
        stats = s.stats(waves, candidates)
        stats_ref = identity(stats)
        publish(s.shared / "statistics" / (stats_ref + ".json"), stats)
        packet, materials = s.packet(waves, None, "A5", evolution)
        packet["problem_summaries"] = delivery_summaries(s, outer, candidates)
        packet.update(candidates=s.describe(candidates, materials, "candidate"),
                      execution_stats=stats, matrix=s.matrix_scores(waves))
        packet["trial_report"] = comparison
        choices = s.tool_choices(allowed, "pool_tool") | s.tool_choices(candidates, "candidate")
        def maintain(draft):
            proposal = submission_json(draft, "pool_update.json")
            return s.pool.transaction(pool_ref, candidates, proposal, w["wave_id"], stats_ref, selections=choices, eligibility=comparison["eligibility"])
        try:
            pool_ref = s.stages.run(f"outer_{outer:02d}/maintenance", "A5", packet, materials, accept=maintain)
            reason = "PUBLISHED"
        except DeliveryError as exc:
            publish(directory / "maintenance_failed.json", dict(error=str(exc)))
            reason = "MAINTENANCE_FAILED"
        publish(directory / "maintenance_receipt.json", dict(stage="S14", before=before, after=pool_ref,
                winner=evolution["program_id"], wave=w["wave_id"], statistics=stats_ref, reason=reason))
        selected_rows = [r for r in w["rows"] if r["program_id"] == evolution["program_id"]]
        success = all(r["task_outcome"] == "success" for r in selected_rows)
        publish(end, dict(stage="S15", before=before, after=pool_ref, winner=evolution["program_id"],
                wave=w["wave_id"], winner_all_success=success,
                stop=success or outer == s.method["max_outer_rounds"], reason=reason))
    freeze = publish(s.root / "freeze.json", dict(stage="S16", reason="DEVELOPMENT_ALL_SUCCESS" if success else "MAX_OUTER_ROUNDS",
        initial=initial["program_id"], final=evolution["program_id"] if evolution else None, pool=pool_ref))
    return s.evaluate_frozen(initial, evolution, freeze), pool_ref
