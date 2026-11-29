from pathlib import Path
from .storage import read_json, publish
from .execution import ExecutionCache

from .agent import DeliveryError, Stages, identifier
from .builder import Builder
from .native import NativeTrials
from .monitor import observation_data
from .sandbox import IsolatedCalls
from .storage import identity, encode
from .records import history, rng_for, statistics
from .execution import verify_trace
from .views import mount_result


class TaskServices:
    def __init__(self, config, task, root, manifest, pool, shared, gpus, cancelled):
        self.config, self.task, self.root, self.manifest = config, task, root, manifest
        self.pool, self.shared, self.outer = pool, shared, 0
        self.method = config["ours"]
        self.seed = self.method["sampling_seed"]
        self.seeds = manifest["dev_seeds"]
        self.stages = Stages(root, config["model"], self.method["agent_stage_seconds"], cancelled,
                             assets=(manifest["agent_assets"], config["deployment"]["python"]))
        self.calls = IsolatedCalls(
            root / "offline",
            python=config["deployment"]["python"],
            execution_seconds=config["runtime"]["execution_seconds"][task["tier"]],
            cancelled=cancelled,
        )
        self.builder = Builder(root, pool, manifest)
        self.native = NativeTrials(root, config, task, gpus, cancelled=cancelled)
        self.cache = ExecutionCache(root, run_trial=self.native.run)
        self.cache.workers = len(gpus)
        self.cache.gpus = self.native.gpus
        self.formal = {}
        self.prior_waves = []

    def program(self, pid):
        return Builder.verify(read_json(self.root / "programs" / identifier(pid) / "bundle.json"))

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

        def permitted(v):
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

    def describe(self, tools, material, prefix="pool_tool"):
        names = {v: name for name, v in self.tool_choices(tools, prefix).items()}
        descriptions = {}
        for v, t in tools.items():
            if t.get("locked"):
                descriptions[v] = t
                continue
            artifact = self.pool.artifact(v)
            impl = dict(artifact["implementation"])
            for field, filename in (("code", "tool_" + v + ".py"), ("prepare", "prepare_" + v + ".py")):
                path = "dependencies/" + filename
                material[path] = impl.pop(field).encode()
                impl[field + "_file"] = path
            module_file = "dependencies/tool_" + names[v] + ".py"
            material[module_file] = material[impl["code_file"]]
            material.update({"dependencies/" + k: val.encode() for k, val in self.dependency_files(impl["public_dependencies"]).items()})
            descriptions[v] = {**artifact, **t, "implementation": impl, "selection_name": names[v],
                               "selection_module_file": module_file}
        return descriptions

    def stats(self, waves, candidates):
        versions = set(self.formal["tools"]) | set(candidates)
        report = statistics([*self.prior_waves, *waves], versions)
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
        fields = ("program_id", "seed", "task_outcome", "progress")
        return [[{k: row[k] for k in fields} for row in wave["rows"]] for wave in waves]

    def contexts(self, waves):
        result, seen = [], set()
        for wave in waves[-3:]:
            for r in wave["rows"]:
                if r["execution_id"] in seen:
                    continue
                seen.add(r["execution_id"])
                source = read_json(r["trace_ref"])
                if not source.get("monitor_ref"):
                    continue
                for c in observation_data(read_json(source["monitor_ref"])["contexts"]):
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
        selection = history(waves, q, rng_for(self.seed, self.task["task_id"], self.outer, q, role),
                            evaluations=self.shared / "evaluations")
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
                monitor = observation_data(read_json(native["monitor_ref"])) if native.get("monitor_ref") else {}
                if q:
                    from .views import direction_attachments, direction_trace, snapshot

                    row, selected_monitor, captures = direction_trace(t, q, monitor)
                    attachments, row["attachment_operations"] = direction_attachments(native, monitor, captures)
                    material.update({f"attachments/{eid}/{name}": data for name, data in attachments.items()})
                    monitor = selected_monitor
                    for capture in captures:
                        material.update(snapshot(native, capture, eid))
                else:
                    row = {k: v for k, v in t.items() if k != "trace_ref"}
                    row["calls"] = [{k: v for k, v in c.items() if k != "evaluation_ref"}
                                    for c in t["calls"]]
                program = self.program(t["program_id"])
                row["program"] = program["hashes"]
                if q:
                    entry = "policy.py" if "policy.py" in program["files"] else "code.py"
                    row["program_file"] = f"programs/{t['program_id']}/{entry}"
                material["traces/" + eid + ".json"] = encode(row)
                for file, path in program["files"].items():
                    if file != "registry.json":
                        material["programs/" + t["program_id"] + "/" + file] = Path(path)
                if monitor:
                    material["traces/" + eid + "_observations.json"] = encode(monitor)
                if q:
                    continue
                for file in native.get("files", {}):
                    path = Path(file)
                    if "agent_evidence" in path.parts:
                        within = path.parts[path.parts.index("agent_evidence") + 1 :]
                        material["attachments/" + eid + "/" + str(Path(*within))] = path
        for rid in selection.get("results", []):
            mount_result(self.shared, material, "results/" + rid + ".json", self.shared / "results" / (rid + ".json"))
        current = None
        if P is not None:
            program_dir = "programs/" + P["program_id"] + "/"
            for name, path in P["files"].items():
                if name != "registry.json":
                    material[program_dir + name] = Path(path)
            entry = "policy.py" if "policy.py" in P["files"] else "code.py"
            current = dict(program_id=P["program_id"], file=program_dir + entry)
        return dict(
            history=selection,
            execution_stats={v: e for v, e in self.stats(waves, {}).items() if v in offered},
            task_instruction=self.manifest["task_instruction"],
            current_program=current,
            formal_tools=self.describe(offered, material),
        ), material

    def programs(self, draft, allowed, candidates, base):
        directory = self.root / f"outer_{self.outer:02d}"
        manifest = directory / "deployment_manifest.json"
        if manifest.is_file():
            programs = {pid: self.program(pid) for pid in read_json(manifest)["programs"]}
            if any(bundle["program_id"] != pid for pid, bundle in programs.items()):
                raise RuntimeError("sealed deployment program identity mismatch")
        else:
            programs, errors = self._build_programs(draft, allowed, candidates)
            if not programs:
                raise DeliveryError(" | ".join(f"{label}: {message}" for label, message in errors.items())
                                    or "no complete program")
            for label, message in errors.items():
                publish(directory / "rejected_programs" / (label + ".json"), dict(error=message))
        publish(manifest, dict(base_pool_ref=base, candidate_bundle_ref=identity(candidates),
                               programs={pid: bundle["registry"] for pid, bundle in programs.items()}))
        publish(directory / "catalog_receipt.json",
                dict(stage="S10", available_candidates=sorted(candidates),
                     accepted_programs=sorted(programs)))
        return programs

    def _build_programs(self, draft, allowed, candidates):
        choices = self.tool_choices({v: t for v, t in allowed.items() if v not in candidates}, "pool_tool")
        choices.update(self.tool_choices(candidates, "candidate"))
        programs, errors = {}, {}
        for folder in sorted(draft.iterdir()):
            if not folder.is_dir():
                continue
            try:
                bundle = self.builder.build(folder, allowed, choices)
                programs[bundle["program_id"]] = bundle
            except (ValueError, KeyError, TypeError, SyntaxError, FileNotFoundError) as exc:
                errors[folder.name] = str(exc)
            if len(programs) == 8:
                break
        return programs, errors

    def wave(self, matrix, programs, incumbent, outer, bootstrap=False):
        from .effects import classify
        from .interpretation import interpretation_revision

        revision = interpretation_revision()

        by_id = {b["program_id"]: b for b in list(programs) + ([incumbent] if incumbent else [])}
        rows = []
        fresh = set(matrix["fresh_known_ids"])
        for native in matrix["records"]:
            if not verify_trace(native):
                raise RuntimeError("unverified native trace")
            pid = native.get("view_program_hash", native["source_program_hash"])
            classification = (
                self.shared
                / "classifications"
                / (identity([native["execution_id"], by_id[pid]["registry"], native["trace_checksum"], revision]) + ".json")
            )
            if classification.exists():
                adopted = read_json(classification)
                if adopted.get("interpretation_revision") != revision:
                    raise RuntimeError("classification interpretation revision mismatch")
            else:
                calls, effects = classify(self, native, by_id[pid])
                adopted = publish(classification, dict(calls=calls, effects=effects, interpretation_revision=revision))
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
            if r["execution_id"] in fresh:
                unique_fresh.setdefault(r["execution_id"], r)
        return dict(
            outer=outer,
            interpretation_revision=revision,
            stage="S00" if bootstrap else "S12",
            wave_id=identity([str(self.root), outer, [r["execution_id"] for r in rows]]),
            rows=rows,
            fresh=list(unique_fresh.values()),
            candidate_coverage=coverage,
        )

    def evaluate_frozen(self, initial, final, state):
        path = self.root / "final/report.json"
        if path.exists():
            return read_json(path)
        from robolab.benchmark.evaluation_selection import evaluate_frozen_policies
        from robolab.eval.benchmark_results import single_task_document

        policies = {b["program_id"]: Path(b["code"]) for b in (initial, final) if b is not None}
        bundles = {b["program_id"]: b for b in (initial, final) if b is not None}

        def evaluate(codes, seeds, output, phase):
            from .evaluation import evaluate_programs
            return evaluate_programs(self.native, {pid: bundles[pid] for pid in codes}, self.manifest,
                                     seeds, output, phase, workers=len(self.native.gpus), resume=self.cache.resume)

        evaluation = evaluate_frozen_policies(
            evaluate,
            policies,
            initial=initial["program_id"],
            final=final["program_id"] if final else initial["program_id"],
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
                "task_manifest": str(self.root / "task_manifests" / (identity(self.manifest) + ".json")),
            },
        )
        return publish(
            path,
            {
                "status": "complete",
                "stage": "S20",
                "freeze": state,
                "initial": initial["program_hash"],
                "final": final["program_hash"] if final else None,
                "evaluation": evaluation,
                "benchmark": document,
            },
        )
