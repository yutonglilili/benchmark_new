"""A task owns P and its waves. The campaign owns the ordered, persistent formal pool."""

from .agent import DeliveryError, submission_json
from .config import DIRECTIONS
from .execution import execute_wave
from .records import allocate, winner
from .search import Direction
from .storage import identity, publish, read_json


def run_task(s, start_pool):
    bootstrap = s.builder.initial()
    P = bootstrap
    waves = []
    seen = set()

    def run_matrix(programs, outer):
        m = execute_wave(
            programs,
            P,
            s.manifest,
            s.seeds,
            s.cache,
            stage_id=f"physical_{outer}",
            outer=outer,
            seen_execution_ids=seen,
        )
        if not m["complete"]:
            raise RuntimeError("incomplete native matrix")
        return m

    for ref in s.manifest.get("initial_records", []):
        from .execution import bundle_execution_manifest

        seed = read_json(ref)["seed_id"]
        if seed in s.seeds:
            s.cache.import_initial(ref, P, bundle_execution_manifest(P, s.manifest, seed))
    bootstrap_receipt = s.root / "wave_00.json"
    w0 = (
        read_json(bootstrap_receipt)
        if bootstrap_receipt.exists()
        else publish(bootstrap_receipt, s.wave(run_matrix([], 0), [P], P, 0, bootstrap=True))
    )
    waves.append(w0)
    seen.update(r["execution_id"] for r in w0["rows"])
    T = start_pool
    for outer in range(1, s.method["max_outer_rounds"] + 1):
        current = [
            r for r in waves[-1]["rows"] if r["program_id"] == P["program_id"] and r["execution_id"] not in s.excluded()
        ]
        if len(current) == len(s.seeds) and all(r["task_outcome"] == "success" for r in current):
            break
        s.outer = outer
        directory = s.root / f"outer_{outer:02d}"
        previous = s.root / f"outer_{outer - 1:02d}"
        end = directory / "outer_receipt.json"
        if end.exists():
            e = read_json(end)
            if e["before"] != T:
                raise RuntimeError("pool lineage mismatch")
            T = e["after"]
            P = s.program(e["winner"])
            if e["wave"]:
                w = read_json(directory / "wave.json")
                waves.append(w)
                seen.update(r["execution_id"] for r in w["rows"])
            if e["stop"]:
                break
            continue
        s.formal = s.pool.load(T)
        allowed = s.offered_tools()
        receipt = directory / "wave.json"
        if not receipt.exists():
            budgets = publish(
                directory / "direction_budget.json",
                allocate(waves[-1], s.seeds, s.method["direction_round_allocation"], s.excluded()),
            )
            publish(
                directory / "budget_source.json",
                dict(wave=waves[-1]["wave_id"], config=identity(s.method["direction_round_allocation"])),
            )
            C = {}
            for q in DIRECTIONS:
                packet, materials = s.packet(waves, q, "A1", P)
                rejection = previous / q / "invalid_delivery.json"
                if rejection.is_file():
                    packet["previous_delivery_error"] = read_json(rejection)["error"]
                direction = Direction(
                    s,
                    outer,
                    q,
                    budgets[q]["inner_cap"],
                    packet,
                    materials,
                    s.contexts(waves),
                    {v: allowed[v] for v in packet["formal_tools"]},
                )
                handoff = direction.root / "handoff.json"
                if handoff.exists():
                    result = read_json(handoff)
                else:
                    try:
                        result = direction.run()
                    except (DeliveryError, KeyError, SyntaxError, TypeError, ValueError) as exc:
                        publish(direction.root / "invalid_delivery.json", {"stage": direction.role, "error": str(exc)})
                        result = {}
                    publish(handoff, result)
                C.update(result)
            publish(directory / "C_t.json", C)
            publish(
                directory / "direction_views.json",
                {q: str((directory / q / "handoff.json").relative_to(s.root)) for q in DIRECTIONS},
            )
            packet, materials = s.packet(waves, None, "A4", P)
            packet.update(
                candidate_bundle_ref=identity(C),
                pool_snapshot_ref=T,
                candidates=s.describe(C, "candidate"),
                matrix=s.matrix_scores(waves),
                execution_stats=s.stats(waves, C),
            )
            rejected = sorted((previous / "rejected_programs").rglob("*.json"))
            if (previous / "invalid_program_set.json").is_file():
                rejected.append(previous / "invalid_program_set.json")
            if rejected:
                packet["previous_delivery_errors"] = [read_json(file)["error"] for file in rejected]
            try:
                draft = s.stages.run(f"outer_{outer:02d}/programs", "A4", packet, materials)
                programs = s.programs(draft, allowed | C, C, T)
            except DeliveryError as exc:
                publish(directory / "invalid_program_set.json", {"error": str(exc)})
                programs = {}
            if not (set(programs) - {P["program_id"]}):
                rejected = not programs or (directory / "rejected_programs").is_dir()
                publish(
                    end,
                    dict(
                        before=T,
                        after=T,
                        winner=P["program_id"],
                        wave=None,
                        stop=not rejected,
                        reason="PROGRAM_BUILD_BLOCKED" if rejected else "NO_NEW_PROGRAM",
                    ),
                )
                if rejected:
                    continue
                break
            inc = P
            matrix = run_matrix(list(programs.values()), outer)
            w = s.wave(matrix, list(programs.values()), inc, outer)
            admissible = [r for r in w["rows"] if r["execution_id"] not in s.excluded()]
            P = s.program(winner(admissible, inc["program_id"], s.seeds))
            if not w["fresh"]:
                rejected = (directory / "rejected_programs").is_dir()
                publish(
                    end,
                    dict(
                        before=T,
                        after=T,
                        winner=P["program_id"],
                        wave=None,
                        stop=not rejected,
                        reason="NO_NEW_EXECUTION",
                    ),
                )
                if rejected:
                    continue
                break
            w = publish(receipt, dict(w, winner=P["program_id"], incumbent=inc["program_id"], before=T))
        else:
            w = read_json(receipt)
            C = read_json(directory / "C_t.json")
            P = s.program(w["winner"])
        waves.append(w)
        seen.update(r["execution_id"] for r in w["rows"])
        versions = set(C) | {v for v, t in s.formal["tools"].items() if not t["locked"]}
        for r in w["rows"]:
            versions.update(s.program(r["program_id"])["registry"]["tools"])
        previously_banned = s.illegal_versions()
        s.audit_implementations(versions)
        blocked = s.excluded()
        illegal_programs = {r["program_id"] for r in w["rows"] if r["execution_id"] in blocked}
        if illegal_programs:
            if all(r["program_id"] in illegal_programs for r in w["rows"]):
                reason = dict(
                    status="SYSTEM_BLOCKED", reason="no complete legal program in the matrix", wave=w["wave_id"], pool=T
                )
                return publish(directory / "blocked.json", reason), T
            P = s.program(
                winner(
                    [r for r in w["rows"] if r["program_id"] not in illegal_programs],
                    incumbent=w.get("incumbent", bootstrap["program_id"]),
                    seeds=s.seeds,
                )
            )
        stats = s.stats(waves, C)
        stats_ref = identity(stats)
        publish(s.shared / "statistics" / (stats_ref + ".json"), stats)
        packet, materials = s.packet(waves, None, "A5", P)
        refs = dict(
            candidate_bundle_ref=identity(C),
            H_g_post_ref=identity(packet["history"]),
            execution_stats_report_ref=stats_ref,
        )
        packet.update(
            refs,
            base_pool_ref=T,
            candidates=s.describe(C, "candidate"),
            evidence_wave_id=w["wave_id"],
            execution_stats=stats,
            matrix=s.matrix_scores(waves),
        )
        if (previous / "maintenance_failed.json").is_file():
            packet["previous_delivery_error"] = read_json(previous / "maintenance_failed.json")["error"]
        before = T
        try:
            draft = s.stages.run(f"outer_{outer:02d}/maintenance", "A5", packet, materials)
            dispositions = []
            for q in DIRECTIONS:
                dd = directory / q / "request_dispositions.json"
                if dd.exists():
                    delivered = read_json(directory / q / "handoff.json")
                    dispositions.extend(dict(d, delivered_versions=list(delivered)) for d in read_json(dd))
            supplied = set(packet["history"]["traces"] + packet["history"]["results"]) | {
                t["evaluation"] for t in C.values()
            }
            for entry in stats.values():
                for group in [*entry["goals"].values(), *entry["joint_goals"].values()]:
                    supplied.update(c["evidence_ref"] for c in group["conditions"].values())
            if (s.illegal_versions() - previously_banned) or (C.keys() & s.illegal_versions()):
                raise DeliveryError("source violation in maintenance evidence")
            T = s.pool.transaction(
                T,
                C,
                submission_json(draft, "pool_update.json"),
                draft,
                w["wave_id"],
                stats_ref,
                refs,
                selections=s.tool_choices(allowed, "pool_tool") | s.tool_choices(C, "candidate"),
                evidence=supplied,
                history_evidence_names=packet.get("history_evidence_names", {}),
                dispositions=dispositions,
                task=s.task["task_id"],
            )
            reason = "PUBLISHED"
        except (ValueError, TypeError, KeyError) as exc:
            publish(directory / "maintenance_failed.json", {"error": str(exc)})
            reason = "MAINTENANCE_FAILED"
        publish(
            directory / "maintenance_receipt.json",
            dict(
                before=before,
                after=T,
                winner=P["program_id"],
                wave=w["wave_id"],
                statistics=stats_ref,
                stage_references=refs,
                reason=reason,
            ),
        )
        publish(
            end,
            dict(before=before, after=T, winner=P["program_id"], wave=w["wave_id"], stop=False, reason=reason),
        )
    freeze = publish(s.root / "freeze.json", {"initial": bootstrap["program_id"], "final": P["program_id"], "pool": T})
    return s.evaluate_frozen(bootstrap, P, freeze), T
