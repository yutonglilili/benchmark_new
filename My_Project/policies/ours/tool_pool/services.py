from pathlib import Path
from .storage import read_json, publish
from .execution import ExecutionCache, bundle_execution_manifest

from .agent import Stages, identifier, submission_json
from .builder import Builder
from .native import NativeTrials
from .sandbox import IsolatedCalls
from .storage import identity, encode
from .records import history, rng_for, statistics
from .execution import verify_trace
from .search import require


class TaskServices:
    def __init__(self, config, task, root, manifest, pool, shared, gpus, cancelled):
        self.config, self.task, self.root, self.manifest = config, task, root, manifest
        self.pool, self.shared, self.outer = pool, shared, 0
        self.method = config["ours"]
        self.seed = self.method["sampling_seed"]
        self.seeds = manifest["dev_seeds"]
        self.coverage = manifest.get("coverage_profiles", {})
        self.thresholds = manifest.get("thresholds", {})
        self.stages = Stages(root, config["model"], self.method["agent_stage_seconds"], cancelled)
        self.calls = IsolatedCalls(
            root / "offline",
            python=config["deployment"]["python"],
            execution_seconds=config["runtime"]["execution_seconds"][task["tier"]],
            cancelled=cancelled,
        )
        self.builder = Builder(root, pool, manifest, self.calls)
        self.native = NativeTrials(root, config, task, gpus, cancelled=cancelled)
        self.cache = ExecutionCache(root, run_trial=self.native.run)
        self.cache.workers = len(gpus)
        self.formal = {}
        self.prior_waves = []

    def program(self, pid):
        return Builder.verify(read_json(self.root / "programs" / identifier(pid) / "bundle.json"))

    def illegal_versions(self):
        return {read_json(p)["version"] for p in (self.shared / "hard_rejections").glob("*.json")}

    def excluded(self):
        banned = self.illegal_versions()
        if not banned:
            return set()
        records = set()
        for p in (self.shared.parent / "tasks").glob("*/executions/*/attempts/*/record.json"):
            r = read_json(p)
            pid = r["source_program_hash"]
            path = p.parents[4] / "programs" / pid / "bundle.json"
            if set(read_json(path)["registry"]["tools"]) & banned:
                records.add(r["execution_id"])
        return records

    def audit_implementations(self, versions):
        from .legality import check_reusable
        from .agent import DeliveryError

        for v in versions:
            if self.formal["tools"].get(v, {}).get("locked"):
                continue
            impl = self.pool.artifact(v)["implementation"]
            try:
                check_reusable(impl["code"])
            except DeliveryError as exc:
                publish(
                    self.shared / "hard_rejections" / (v + ".json"),
                    dict(version=v, reason=str(exc), implementation=identity(impl)),
                )

    def dependency_files(self, ids):
        result = {}
        for v in ids:
            if v in {a["tool_id"] for a in self.manifest["public_api"]}:
                continue
            impl = self.pool.artifact(v)["implementation"]
            result.update(self.dependency_files(impl["public_dependencies"]))
            result["tool_" + v + ".py"] = impl["code"]
        return result

    def offline_bindings(self, dependencies, context):
        from .sandbox import FROZEN_READS

        api = {row["tool_id"]: row["name"] for row in self.manifest["public_api"]}
        bindings = {}

        def visit(module, deps):
            if module in bindings:
                return
            bindings[module] = [api[v] for v in deps if v in api]
            for v in deps:
                if v not in api:
                    visit("tool_" + v, self.pool.artifact(v)["implementation"]["public_dependencies"])

        visit("submitted", dependencies)
        names = {name for group in bindings.values() for name in group}
        if not names:
            return {}
        packet = {"native_bindings": {key: group for key, group in bindings.items() if group}}
        op = context.get("operation")
        if op in FROZEN_READS and op in names:
            packet["recorded_read"] = {key: context[key] for key in ("operation", "args", "kwargs", "observation")}
        return packet

    def offered_tools(self):
        result = {}
        api = {r["tool_id"] for r in self.manifest["public_api"]}
        banned = self.illegal_versions()

        def permitted(v):
            if v in banned:
                return False
            if v in api:
                return True
            if self.formal["tools"].get(v, {}).get("locked"):
                return False
            return all(permitted(d) for d in self.pool.artifact(v)["implementation"]["public_dependencies"])

        for v, t in self.formal["tools"].items():
            if not permitted(v):
                continue
            if t["locked"]:
                result[v] = t
            else:
                ev = read_json(self.shared / "evaluations" / (t["evaluation"] + ".json"))
                epoch = read_json(self.shared / "epochs" / (ev["epoch_id"] + ".json"))
                result[v] = dict(
                    t,
                    epoch_id=ev["epoch_id"],
                    checkers=epoch["critic"]["effect_checkers"],
                    reference_profiles=epoch["critic"]["references"],
                )
        return result

    @staticmethod
    def tool_choices(tools, prefix):
        generated = sorted(v for v, t in tools.items() if not t.get("locked"))
        return {f"{prefix}_{i:02d}": v for i, v in enumerate(generated, 1)}

    def describe(self, tools, prefix="pool_tool"):
        names = {v: name for name, v in self.tool_choices(tools, prefix).items()}
        return {
            v: t if t.get("locked") else {
                **self.pool.artifact(v), **t, "selection_name": names[v],
            }
            for v, t in tools.items()
        }

    def stats(self, waves, candidates):
        versions = set(self.formal["tools"]) | set(candidates)
        report = statistics([*self.prior_waves, *waves], versions, self.excluded())
        for v in versions:
            if self.formal["tools"].get(v, {}).get("locked"):
                continue
            goals = self.pool.artifact(v)["implementation"]["contract"]["primary_goal_ids"]
            entry = report[v]
            entry["primary_goals"] = {}
            for goal in goals:
                independent = [g for g in entry["goals"].values() if g["goal_id"] == goal]
                joint = [g for g in entry["joint_goals"].values() if g["goal_id"] == goal]
                known = lambda group: sum(g["outcomes"].get(verdict, 0) for g in group for verdict in ("pass", "fail"))
                a, b = known(independent), known(joint)
                entry["primary_goals"][goal] = dict(
                    independent_known=a,
                    joint_known=b,
                    observation_mode="mixed"
                    if a and b
                    else "independent"
                    if a
                    else "jointly_observed"
                    if b
                    else "none",
                )
        return report

    def matrix_scores(self, waves):
        return [
            [{k: r[k] for k in ("program_id", "seed", "task_outcome", "progress")} for r in w["rows"]] for w in waves
        ]

    def contexts(self, waves):
        result = []
        for wave in waves[-3:]:
            for r in wave["fresh"]:
                if r["execution_id"] in self.excluded():
                    continue
                source = read_json(r["trace_ref"])
                if not source.get("monitor_ref"):
                    continue
                for c in read_json(source["monitor_ref"])["contexts"]:
                    result.append(
                        dict(
                            context=c,
                            capture_id=c["capture_id"],
                            source=source,
                            seed=r["seed"],
                            outcome=r["task_outcome"],
                            program=r["program_id"],
                            execution_id=r["execution_id"],
                        )
                    )
        return result

    def packet(self, waves, q, role, P):
        selection = history(waves, q, rng_for(self.seed, self.task["task_id"], self.outer, q, role), self.excluded())
        offered = self.offered_tools()
        if q:
            offered = {
                v: t
                for v, t in offered.items()
                if t.get("locked") or q in self.pool.artifact(v)["implementation"]["contract"]["Q"]
            }
        material = {}
        for w in waves[-3:]:
            for t in w["fresh"]:
                eid = t["execution_id"]
                if eid not in selection["traces"]:
                    continue
                native = read_json(t["trace_ref"])
                row = {k: v for k, v in t.items() if k != "trace_ref"}
                row["program"] = self.program(t["program_id"])["hashes"]
                material["traces/" + eid + ".json"] = encode(row)
                for file, path in self.program(t["program_id"])["files"].items():
                    if file != "registry.json":
                        material["programs/" + t["program_id"] + "/" + file] = Path(path)
                if native.get("monitor_ref"):
                    material["traces/" + eid + "_observations.json"] = Path(native["monitor_ref"])
                    if role in ("A1", "A2", "A3"):
                        from .views import snapshot

                        for ctx in read_json(native["monitor_ref"])["contexts"]:
                            material.update(snapshot(native, ctx["capture_id"], eid))
                        for c in t["calls"]:
                            if c.get("scope"):
                                material.update(snapshot(native, c["invocation_id"], eid))
                for file in native.get("files", {}):
                    path = Path(file)
                    if "agent_evidence" in path.parts:
                        within = path.parts[path.parts.index("agent_evidence") + 1 :]
                        material["attachments/" + eid + "/" + str(Path(*within))] = path
        for rid in selection["results"]:
            material["results/" + rid + ".json"] = (self.shared / "results" / (rid + ".json")).read_bytes()
        for v, t in offered.items():
            if not t.get("locked"):
                material.update({"dependencies/" + k: val.encode() for k, val in self.dependency_files([v]).items()})
        return dict(
            history=selection,
            history_evidence_names={
                f"{label}_{index:02d}": ref
                for field, label in (("traces", "trace"), ("results", "result"))
                for index, ref in enumerate(selection[field], 1)
            },
            execution_stats={v: e for v, e in self.stats(waves, {}).items() if v in offered},
            task_instruction=self.manifest["task_instruction"],
            thresholds=self.thresholds,
            current_program=Path(P["files"].get("policy.py", P["code"])).read_text(),
            formal_tools=self.describe(offered),
            pending_requests=[
                r
                for r in self.formal["pending"].values()
                if r["status"] not in ("completed", "rejected")
                and (r["status"] != "deferred_for_task" or r.get("last_task") != self.task["task_id"])
                and (q is None or r["primary_Q"] == q)
            ],
            **({"taxonomy": self.formal["taxonomy"], "taxonomy_aliases": self.formal["taxonomy_aliases"]}
               if role == "A5" else {}),
        ), material

    def programs(self, draft, allowed, candidates, base):
        from collections import Counter

        programs = {}
        try:
            sub = submission_json(draft, "programs.json")
            dep = submission_json(draft, sub["deployment_manifest"])
            plan = submission_json(draft, sub["integration_plan"])
            coverage = submission_json(draft, sub["coverage_map"])
            entries = sub["programs"]
            require(sub["action"] == "submit" and isinstance(entries, list) and len(entries) <= 8, "program limit")
            require(entries, "no complete program was submitted")
            names = Counter(p["program_name"] for p in entries if isinstance(p, dict) and isinstance(p.get("program_name"), str))
            choices = self.tool_choices({v: t for v, t in allowed.items() if v not in candidates}, "pool_tool")
            choices.update(self.tool_choices(candidates, "candidate"))
            declared_versions = {choices.get(v, v) for v in coverage["selected_candidate_tool_version_ids"]}
            for index, p in enumerate(entries, 1):
                name = None
                try:
                    name = identifier(p["program_name"])
                    require(names[name] == 1, "duplicate program name")
                    deployments = [d for d in dep["programs"] if isinstance(d, dict) and d.get("program_name") == name]
                    integrations = [i for i in plan["programs"] if isinstance(i, dict) and i.get("program_name") == name]
                    require(len(deployments) == len(integrations) == 1, "each program needs one deployment and integration")
                    d, i = deployments[0], integrations[0]
                    for binding in d["tool_bindings"]:
                        ref = binding["tool_version_id"]
                        binding["tool_version_id"] = choices.get(ref, ref)
                    lookup = {b["binding_id"]: b["tool_version_id"] for b in d["tool_bindings"]}
                    selected = set(lookup.values()) & candidates.keys()
                    require(selected <= declared_versions, "candidate missing from coverage declaration")
                    declared = {
                        (site["call_site"], lookup[site["binding_id"]])
                        for site in i["sites"] if lookup[site["binding_id"]] in candidates
                    }
                    paths = [dict(row, tool_version_id=choices.get(row["tool_version_id"], row["tool_version_id"]))
                             for row in coverage["coverage"] if isinstance(row, dict) and row.get("program_name") == name]
                    require(all(r["use"] for r in paths)
                            and selected == {r["tool_version_id"] for r in paths}
                            and declared == {(r["call_site"], r["tool_version_id"]) for r in paths},
                            "selected candidate coverage differs from sites")
                    bundle = self.builder.build(
                        draft,
                        dict(p, required_coverage=[(r["fixture_ref"], r["call_site"]) for r in paths]),
                        d["tool_bindings"],
                        i["sites"],
                        allowed,
                    )
                    programs[bundle["program_id"]] = bundle
                except (ValueError, KeyError, SyntaxError, TypeError) as exc:
                    rejected = self.root / f"outer_{self.outer:02d}" / "rejected_programs"
                    target = (rejected / (name + ".json") if name is not None and names[name] == 1
                              else rejected / "entries" / f"{index:02d}.json")
                    publish(
                        target,
                        {"error": str(exc)},
                    )
        except (ValueError, TypeError, KeyError) as exc:
            publish(self.root / f"outer_{self.outer:02d}" / "invalid_program_set.json", dict(error=str(exc)))
        publish(
            self.root / f"outer_{self.outer:02d}" / "deployment_manifest.json",
            {
                "base_pool_ref": base,
                "candidate_bundle_ref": identity(candidates),
                "programs": {pid: b["registry"] for pid, b in programs.items()},
            },
        )
        selected = sorted({s["version"] for b in programs.values() for s in b["registry"]["sites"]} & candidates.keys())
        publish(self.root / f"outer_{self.outer:02d}" / "coverage_receipt.json",
                dict(selected=selected, unselected=sorted(candidates.keys() - set(selected)),
                     accepted_programs=sorted(programs)))
        return programs

    def wave(self, matrix, programs, incumbent, outer, bootstrap=False):
        from .effects import classify

        by_id = {b["program_id"]: b for b in [*programs, incumbent]}
        rows = []
        fresh = set(matrix["fresh_known_ids"])
        for native in matrix["records"]:
            if not verify_trace(native):
                raise RuntimeError("unverified native trace")
            pid = native.get("view_program_hash", native["source_program_hash"])
            classification = (
                self.shared
                / "classifications"
                / (identity([native["execution_id"], by_id[pid]["registry"], native["trace_checksum"]]) + ".json")
            )
            if classification.exists():
                adopted = read_json(classification)
            else:
                calls, effects = classify(self, native, by_id[pid])
                adopted = publish(classification, dict(calls=calls, effects=effects))
            calls, effects = adopted["calls"], adopted["effects"]
            row = dict(
                task_id=self.task["task_id"],
                seed=native["seed_id"],
                program_id=pid,
                execution_id=native["execution_id"],
                calls=calls,
                effects=effects,
                trace_ref=native["trace_ref"],
                task_outcome="success" if native["terminal_label"] == "S" else "failure",
                progress=native["progress"],
            )
            actual = {c["invocation_id"]: c for c in calls}
            for status, column in [("pass", "success"), ("fail", "failure")]:
                records = [
                    dict(
                        e,
                        calls=[
                            {
                                k: actual[i][k]
                                for k in ("call_no", "tool_call_no", "invocation_id", "version", "call_site")
                            }
                            for i in e["subjects"]
                        ],
                    )
                    for e in effects
                    if e["status"] == status
                ]
                row[column + "_records"] = sorted(
                    records,
                    key=lambda e: (min(c["call_no"] for c in e["calls"]), e["goal_id"], e["effect_id"]),
                )
                row[column + "_Q"] = sorted({e["Q"] for e in records})
            rows.append(row)
        coverage = {}
        if not bootstrap:
            candidates = read_json(self.root / f"outer_{outer:02d}" / "C_t.json")
            for pid, program in by_id.items():
                selected = {site["version"] for site in program["registry"]["sites"]} & candidates.keys()
                reached = {call["version"] for row in rows if row["program_id"] == pid for call in row["calls"]}
                coverage[pid] = dict(reached=sorted(selected & reached), unreached=sorted(selected - reached),
                                     unselected=sorted(candidates.keys() - selected))
        unique_fresh = {}
        for r in rows:
            if bootstrap or r["execution_id"] in fresh and r["program_id"] != incumbent["program_id"]:
                unique_fresh.setdefault(r["execution_id"], r)
        return dict(
            wave_id=identity([str(self.root), outer, [r["execution_id"] for r in rows]]),
            rows=rows,
            fresh=list(unique_fresh.values()),
            candidate_coverage=coverage,
        )

    def evaluate_frozen(self, initial, final, state):
        path = self.root / "final/report.json"
        if path.exists():
            return read_json(path)
        from robolab.benchmark.aspire_execution import summarize
        from robolab.benchmark.evaluation_selection import evaluate_frozen_policies
        from robolab.eval.benchmark_results import single_task_document

        policies = {b["program_id"]: Path(b["code"]) for b in (initial, final)}
        bundles = {b["program_id"]: b for b in (initial, final)}

        def evaluate(codes, seeds, output, phase):
            rows = []
            for pid in codes:
                native_rows = []
                for seed in seeds:
                    cache = ExecutionCache(
                        self.root / "final" / phase,
                        resume=self.cache.resume,
                        run_trial=lambda b, m, d, a: self.native.run(b, m, d, a, phase=phase),
                    )
                    manifest = bundle_execution_manifest(bundles[pid], self.manifest, seed)
                    if "runtime" in self.config and "services" in self.config:
                        from .manifest import native_config_hash

                        manifest["execution_config_hash"] = native_config_hash(self.config, self.task, phase)
                    manifest["capture_requirements"] = {}
                    row, _ = cache.ensure(bundles[pid], manifest, stage_id=phase, outer=self.outer)
                    if row["terminal_label"] == "UNKNOWN":
                        raise RuntimeError("independent evaluation lacks a trusted complete seed")
                    native_rows.append(row["native_trial"])
                rows.append(
                    summarize(
                        native_rows,
                        seeds,
                        combo_task="combo_skill_tasks" in Path(self.task["task_file"]).parts,
                    )
                    | {"candidate": pid}
                )
            result = {"candidates": rows}
            publish(Path(output) / "summary.json", result)
            return result

        evaluation = evaluate_frozen_policies(
            evaluate,
            policies,
            initial=initial["program_id"],
            final=final["program_id"],
            validation_seeds=self.config["seeds"]["validation"],
            evaluation_seeds=self.config["seeds"]["evaluation"],
            validation_path=self.root / "final/validation",
            heldout_path=self.root / "final/heldout",
            validation_phase="ours_validation",
            heldout_phase="ours_heldout",
        )
        import subprocess
        from robolab.benchmark.aspire_execution import ROOT

        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip())
        document = single_task_document(
            task_name=self.task["task_id"],
            model=self.config["model"]["name"],
            trials=evaluation["selected_result"]["trials"],
            git_commit=revision,
            git_dirty=dirty,
            elapsed_time_s=sum(t["execution_wall_seconds"] for t in evaluation["selected_result"]["trials"]),
            architecture="ours",
            protocol="ours_heldout",
            artifacts={
                "protocol_id": self.method["protocol_id"],
                "source_sha256": self.config.get("source_sha256", {}),
                "elapsed_time_scope": "sum_of_selected_heldout_native_trial_execution_wall_seconds",
                "task_manifest": str(self.root / "task_manifest.json"),
            },
        )
        return publish(
            path,
            {
                "status": "complete",
                "initial": initial["program_hash"],
                "final": final["program_hash"],
                "evaluation": evaluation,
                "benchmark": document,
            },
        )
