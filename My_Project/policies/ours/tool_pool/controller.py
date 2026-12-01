"""Develop an evolutionary program, then compare it with Fix on independent seeds."""
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import Future
from threading import Lock
from copy import deepcopy

from .agent import DeliveryError, submission_json
from .config import DIRECTIONS
from .execution import execute_wave
from .records import allocate, winner
from .search import Direction
from .storage import encode, identity, publish, read_json
from .views import bootstrap_summary


def _search_directions(s, outer, waves, reference, allowed, budgets):
    directory = s.root / f"outer_{outer:02d}"
    results,active={},[]
    for q in DIRECTIONS:
        path=directory/q/'handoff.json'
        if path.exists():results[q]=read_json(path)
        elif budgets[q]['inner_cap']==0:
            publish(directory/q/'search_exit.json',dict(stop_reason='ZERO_BUDGET',inner_used=0))
            results[q]=publish(path,{})
        else:active.append(q)
    if not active:
        return {version:tool for q in DIRECTIONS for version,tool in results[q].items()}
    contexts = s.contexts(waves)
    bootstrap,bootstrap_lock=Future(),Lock()
    def common_bootstrap():
        with bootstrap_lock:
            create=not bootstrap.done()
            if create:
                try:bootstrap.set_result(bootstrap_summary(waves[-1],contexts))
                except BaseException as exc:bootstrap.set_exception(exc)
        return bootstrap.result()
    def run_direction(q):
        path = directory / q / "handoff.json"
        packet, materials = s.packet(waves, q, "A12", reference)
        if not packet["history"]["traces"]:
            packet["execution_baseline_file"] = "details/execution_baseline.json"
            shared,examples=common_bootstrap()
            baseline=deepcopy(shared)
            for operation,data in examples.items():
                entry=baseline['public_operations'][operation]
                entry['example_file']=f'bootstrap/observation_{len(materials):03d}.json'
                materials[entry['example_file']]=data
            materials[packet["execution_baseline_file"]] = encode(baseline)
        direction = Direction(s, outer, q, budgets[q]["inner_cap"], packet, materials, contexts,
                              {v: allowed[v] for v in packet["formal_tools"]})
        try:
            result = direction.run()
        except DeliveryError as exc:
            publish(directory / q / "invalid_delivery.json", dict(stage=direction.role, error=str(exc)))
            result = {}
        return publish(path, result)
    candidates = {}
    with ThreadPoolExecutor(max_workers=5) as workers:
        for q,result in zip(active,workers.map(run_direction,active)):results[q]=result
    for q in DIRECTIONS:candidates.update(results[q])
    return candidates


def delivery_summaries(s, outer, candidates):
    result = []
    for q in DIRECTIONS:
        path = s.root / f"outer_{outer:02d}" / q / "direction_state.json"
        if path.exists():
            state = read_json(path)
            result.append(dict(direction=q, objective=state["target"]["objective"],
                epoch_id=state["epoch_id"],
                handoff=[dict(version=v, ranking=c["ranking"]) for v,c in candidates.items() if c["epoch_id"] == state["epoch_id"]]))
    return result


def run_task(s, start_pool):
    from .interpretation import check_waves
    check_waves(s.root, getattr(s, "prior_waves", ()))
    initial = s.builder.initial()
    evolution = None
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
            budgets = publish(directory / "direction_budget.json",
                allocate(waves[-1], s.seeds, s.method["direction_round_allocation"]))
            publish(directory / "budget_source.json", dict(stage="S01", wave=waves[-1]["wave_id"]))
            reference = initial if outer == 1 else evolution
            candidates = _search_directions(s, outer, waves, reference, allowed, budgets)
            publish(directory / "C_t.json", candidates)
            publish(directory / "direction_views.json", dict(stage="S08", directions={q: str(directory/q/"handoff.json") for q in DIRECTIONS}))
            packet, materials = s.packet(waves, None, "A4", reference)
            packet["direction_summaries"] = delivery_summaries(s, outer, candidates)
            packet.update(candidates=s.describe(candidates, materials, "candidate"),
                          matrix=s.matrix_scores(waves), execution_stats=s.stats(waves, candidates))
            try:
                programs = s.stages.run(f"outer_{outer:02d}/programs", "A4", packet, materials,
                    accept=lambda draft: s.programs(draft, allowed | candidates, candidates, pool_ref))
            except DeliveryError as exc:
                publish(directory / "invalid_program_set.json", dict(error=str(exc)))
                programs = {}
            if not programs:
                publish(end, dict(stage="S15", before=before, after=pool_ref,
                    winner=evolution["program_id"] if evolution else None, wave=None,
                    winner_all_success=False, stop=outer == s.method["max_outer_rounds"], reason="NO_VALID_PROGRAM"))
                continue
            result = matrix(list(programs.values()), evolution)
            w = s.wave(result, list(programs.values()), evolution, outer)
            selected = winner(w["rows"], evolution["program_id"] if evolution else None, s.seeds,
                              progress_first="combo_skill_tasks" in s.task["task_file"])
            evolution = s.program(selected)
            w = publish(wave_file, dict(w, winner=selected, before=before))
        waves.append(w)
        seen.update(r["execution_id"] for r in w["rows"])
        stats = s.stats(waves, candidates)
        stats_ref = identity(stats)
        publish(s.shared / "statistics" / (stats_ref + ".json"), stats)
        packet, materials = s.packet(waves, None, "A5", evolution)
        packet["direction_summaries"] = delivery_summaries(s, outer, candidates)
        packet.update(candidates=s.describe(candidates, materials, "candidate"),
                      execution_stats=stats, matrix=s.matrix_scores(waves))
        choices = s.tool_choices(allowed, "pool_tool") | s.tool_choices(candidates, "candidate")
        def maintain(draft):
            proposal = submission_json(draft, "pool_update.json")
            return s.pool.transaction(pool_ref, candidates, proposal, w["wave_id"], stats_ref, selections=choices)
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
