"""Develop an evolutionary program, then compare it with Fix on independent seeds."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

from .agent import DeliveryError, A2PreparationFailed, submission_json
from .execution import execute_wave
from .records import SELECTION_RULE, development_scores, select_evolution
from .search import Analysis, ProblemSearch, read_analysis_summary, preparation_summary, current_evaluation
from .storage import identity, publish, read_json


def _search_problems(s, outer, waves, reference, allowed):
    directory = s.root / f"outer_{outer:02d}"
    contexts = s.contexts(waves)
    packet, materials = s.analysis_packet(waves, reference, contexts)
    packet["matrix"] = s.matrix_scores(waves)
    analysis = Analysis(s,outer,packet,materials,contexts,allowed).run()
    publish(directory / "analysis_summary.json", analysis["summary"])
    problems = analysis["problems"]
    def run_problem(problem):
        failure_path = directory/'problems'/problem['id']/'problem_failure.json'
        def failed(error):
            from .evaluation_repair import verify_problem_failure
            fact=verify_problem_failure(s.root/'stages'/f'outer_{outer:02d}/problems'/problem['id']/'target_critic',error)
            publish(failure_path,dict(problem=problem,**fact))
            return {}, False
        if failure_path.is_file():
            value=read_json(failure_path)
            if value['problem'] != problem:
                raise RuntimeError('persisted failure differs from A1 problem')
            return failed(A2PreparationFailed(value['final_reason'],value['record']))
        pp, pm, subset = s.problem_packet(waves, reference, problem,
            analysis["anchors"][problem["id"]], analysis["source_packet"], contexts)
        pp["problem_identity"] = identity([analysis["summary"]["manifest_identity"], problem])
        search = ProblemSearch(s, outer, problem, pp, pm, subset, allowed)
        try:
            prepared = search.prepare_evaluation()
        except A2PreparationFailed as exc:
            return failed(exc)
        state = prepared["state"]
        search.load_state(state)
        path = directory / "problems" / problem["id"] / "handoff.json"
        if path.is_file():
            result = read_json(path)
            exit_state = read_json(path.parent / "search_exit.json")
            if (exit_state["epoch_id"] != state["epoch_id"] or
                    any(v != c["version"] or c["epoch_id"] != state["epoch_id"] or c["problem_id"] != problem["id"] for v,c in result.items())
                    or (next(iter(result), None) != exit_state["top1"])):
                raise RuntimeError("handoff does not match accepted evaluation and search exit")
            return result, True
        try:
            return publish(path, search.run()), True
        except A2PreparationFailed as exc:
            return failed(exc)
    candidates, prepared_count = {}, 0
    if problems:
        with ThreadPoolExecutor(max_workers=len(problems)) as workers:
            for result, prepared in workers.map(run_problem, problems):
                candidates.update(result)
                prepared_count += prepared
    summary = preparation_summary(s.root, outer, verify=False)
    publish(directory / "problem_preparation_summary.json", summary)
    return candidates


def delivery_summaries(s, outer, candidates):
    result = []
    for row in preparation_summary(s.root, outer)["problems"]:
        problem = row["problem"]
        if row.get('status') == 'failed':
            result.append(dict(row,use_plan=problem['use_plan'],handoff=[]))
            continue
        state = current_evaluation(s.root, f"outer_{outer:02d}/problems/{problem['id']}")
        result.append(dict(row, objective=state["target"]["objective"], use_plan=problem["use_plan"],
            stop_reason=row.get("search_exit", {}).get("stop_reason", "not_recorded"),
            judgments_source="accepted A2 problem_state.judgments",
            handoff=[dict(version=v,ranking=c["ranking"]) for v,c in candidates.items() if c["epoch_id"] == state["epoch_id"]]))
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
    development_scores(w0["rows"], s.seeds)
    success = bool(w0["rows"]) and all(r["task_outcome"] == "success" for r in w0["rows"])
    for outer in range(1, s.method["max_outer_rounds"] + 1):
        if success:
            break
        s.outer = outer
        directory = s.root / f"outer_{outer:02d}"
        end = directory / "outer_receipt.json"
        selection_fields = ("round_best", "best_before", "best_after", "selection_rule", "deployment_manifest")
        def restore_selection(wave, receipt=None):
            from .delivery import program_order
            deployment = read_json(directory / "deployment_manifest.json")
            expected = select_evolution(wave["rows"], program_order(deployment),
                                        evolution["program_id"] if evolution else None, s.seeds)
            expected["deployment_manifest"] = identity(deployment)
            if (wave["selection_rule"] != SELECTION_RULE
                    or any(wave[k] != expected[k] for k in selection_fields)
                    or receipt is not None and any(receipt[k] != wave[k] for k in selection_fields)):
                raise RuntimeError("inconsistent frozen program selection")
            return s.program(wave["best_after"])
        optimization_failed=directory/'problem_optimization_failed.json'
        def failure_receipt():
            summary=preparation_summary(s.root,outer)
            if not summary['problem_count'] or read_json(directory/'C_t.json'):
                raise RuntimeError('failed outer has no failed optimization evidence')
            return dict(reason='PROBLEM_OPTIMIZATION_FAILED',outer=outer,
                analysis=read_analysis_summary(s.root,outer)['manifest_identity'],summary=identity(summary),
                before=pool_ref,after=pool_ref,evolution=evolution['program_id'] if evolution else None,initial=initial['program_id'])
        if optimization_failed.exists():
            if read_json(optimization_failed)!=failure_receipt() or any((directory/n).exists() for n in ('wave.json','deployment_manifest.json','maintenance_receipt.json','outer_receipt.json')):
                raise RuntimeError('failed outer terminal conflicts with immutable history')
            continue
        if end.exists():
            receipt = read_json(end)
            w = read_json(directory / "wave.json")
            evolution = restore_selection(w, receipt)
            pool_ref = receipt["after"]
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
            evolution = restore_selection(w)
        else:
            reference = evolution if evolution is not None else initial
            candidates = _search_problems(s, outer, waves, reference, allowed)
            publish(directory / "C_t.json", candidates)
            if not candidates and preparation_summary(s.root,outer)['problem_count']:
                publish(optimization_failed,failure_receipt())
                continue
            packet, materials = s.lightweight_packet(waves, reference, "A4")
            offered, aliases = s.program_tools(allowed | candidates, candidates, reference)
            packet["formal_tools"] = s.describe({v:t for v,t in offered.items() if v not in candidates}, materials)
            packet["inherited_aliases"] = reference["registry"]["aliases"]
            packet["problem_summaries"] = delivery_summaries(s, outer, candidates)
            packet["analysis_summary"] = read_analysis_summary(s.root,outer)
            packet["problem_preparation_summary"] = preparation_summary(s.root,outer)
            packet.update(candidates=s.describe(candidates, materials, "candidate"),
                          matrix=s.matrix_scores(waves), execution_stats=s.stats(waves, candidates))
            from .services import candidate_associations
            packet["candidate_associations"] = candidate_associations(waves,candidates,packet,materials)
            programs = {}
            if (directory / "deployment_manifest.json").is_file():
                programs = s.programs(directory, allowed | candidates, candidates, pool_ref, incumbent=reference)
            for delivery_attempt in range(0 if programs else 3):
                stage = f"outer_{outer:02d}/programs" + (f"_repair_{delivery_attempt:02d}" if delivery_attempt else "")
                repair_packet = dict(packet)
                if delivery_attempt:
                    repair_packet["delivery_correction"] = dict(error=last_error,
                        instruction="Correct the rejected program set. aliases lists generated tool aliases only; call public APIs through public. Include every imported helpers module and exported function. Preserve the original intended program changes. Host performs import/build validation.")
                try:
                    programs = s.stages.run(stage, "A4", repair_packet, materials,
                        accept=lambda draft: s.programs(draft, allowed | candidates, candidates, pool_ref, incumbent=reference),
                        host_tools=s.stage_capability(stage, "A4"))
                    break
                except (DeliveryError, RuntimeError) as exc:
                    if isinstance(exc, RuntimeError):
                        stopped = s.root / 'stages' / stage
                        terminals = list(stopped.rglob('terminal.json'))
                        if (not str(exc).startswith('model connection failed in ' + stage + ': ')
                                or s.stages.backend.cancelled is not None and s.stages.backend.cancelled.is_set()
                                or not terminals or not all(read_json(p).get('writer_stopped') for p in terminals)):
                            raise
                    last_error = str(exc)
                    publish(directory / ("invalid_program_set.json" if not delivery_attempt else f"invalid_program_set_{delivery_attempt:02d}.json"), dict(error=last_error))
            if not programs:
                raise DeliveryError("A4 produced no valid programs; outer round failed")
            result = matrix(list(programs.values()), reference)
            w = s.wave(result, list(programs.values()), reference, outer)
            from .delivery import program_order
            deployment = read_json(directory / "deployment_manifest.json")
            selection = select_evolution(w["rows"], program_order(deployment),
                                         evolution["program_id"] if evolution else None, s.seeds)
            selection["deployment_manifest"] = identity(deployment)
            evolution = s.program(selection["best_after"])
            w = publish(wave_file, dict(w, **selection, before=before))
        waves.append(w)
        seen.update(r["execution_id"] for r in w["rows"])
        stats = s.stats(waves, candidates)
        stats_ref = identity(stats)
        publish(s.shared / "statistics" / (stats_ref + ".json"), stats)
        packet, materials = s.packet(waves, None, "A5", evolution)
        packet["problem_summaries"] = delivery_summaries(s, outer, candidates)
        packet["analysis_summary"] = read_analysis_summary(s.root,outer)
        packet["problem_preparation_summary"] = preparation_summary(s.root,outer)
        packet.update(candidates=s.describe(candidates, materials, "candidate"),
                      execution_stats=stats, matrix=s.matrix_scores(waves))
        packet["maintenance_evidence"] = s.maintenance_evidence(waves, candidates)
        packet["program_selection"] = {k:w[k] for k in selection_fields}
        from .services import candidate_associations
        packet["candidate_associations"] = candidate_associations(waves,candidates,packet,materials)
        choices = s.tool_choices(allowed, "pool_tool") | s.tool_choices(candidates, "candidate")
        def maintain(draft):
            proposal = submission_json(draft, "pool_update.json")
            return s.pool.transaction(pool_ref, candidates, proposal, w["wave_id"], stats_ref, selections=choices)
        try:
            pool_ref = s.stages.run(f"outer_{outer:02d}/maintenance", "A5", packet, materials, accept=maintain,
                                   host_tools=s.stage_capability(f"outer_{outer:02d}/maintenance", "A5"))
            reason = "PUBLISHED"
        except DeliveryError as exc:
            publish(directory / "maintenance_failed.json", dict(error=str(exc)))
            reason = "MAINTENANCE_FAILED"
        from .pool import pool_delta
        delta = pool_delta(s.pool.load(before),s.pool.load(pool_ref)) if reason=="PUBLISHED" else None
        publish(directory / "maintenance_receipt.json", dict(delta=delta,stage="S14", before=before, after=pool_ref,
                winner=evolution["program_id"], wave=w["wave_id"], statistics=stats_ref, reason=reason))
        selected_rows = [r for r in w["rows"] if r["program_id"] == evolution["program_id"]]
        success = bool(selected_rows) and all(r["task_outcome"] == "success" for r in selected_rows)
        publish(end, dict(stage="S15", before=before, after=pool_ref, winner=evolution["program_id"],
                wave=w["wave_id"], **{k:w[k] for k in selection_fields}, winner_all_success=success,
                stop=success or outer == s.method["max_outer_rounds"], reason=reason))
    freeze = publish(s.root / "freeze.json", dict(stage="S16", reason="DEVELOPMENT_ALL_SUCCESS" if success else "MAX_OUTER_ROUNDS",
        initial=initial["program_id"], final=evolution["program_id"] if evolution else None,
        evolution_status="EVOLVED" if evolution else "NOT_ENTERED", selection_rule=SELECTION_RULE, pool=pool_ref))
    return s.evaluate_frozen(initial, evolution, freeze), pool_ref
