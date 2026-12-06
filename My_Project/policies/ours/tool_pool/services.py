from pathlib import Path
from .storage import read_json, publish
from .execution import ExecutionCache

from .agent import DeliveryError, Stages, identifier
from .builder import Builder
from .native import NativeTrials
from .monitor import observation_data, load_monitor
from .sandbox import IsolatedCalls
from .storage import identity, encode
from .records import history, rng_for, statistics
from .execution import verify_trace,load_trace
from .views import mount_result


class TaskServices:
    def stage_capability(self, stage, role):
        workspace = self.root / "stages" / stage / "workspace"
        return dict(role=role, stage=stage, workspace=str(workspace.resolve()),
            python=self.calls.python, parent_budget_path=str(workspace.parent / "budget.json"),
            dependency_lock=self.manifest["dependency_lock_hash"], environment_version=self.manifest.get("environment_version"))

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
        self.builder = Builder(root, pool, manifest, python=config["deployment"]["python"])
        self.native = NativeTrials(root, config, task, gpus, cancelled=cancelled)
        self.cache = ExecutionCache(root, run_trial=self.native.run)
        self.cache.workers = len(gpus)
        self.cache.gpus = self.native.gpus
        self.formal = {}
        self.prior_waves = []

    def program(self, pid):
        bundle = Builder.verify(read_json(self.root / "programs" / identifier(pid) / "bundle.json"))
        if bundle["program_id"] != pid:
            raise RuntimeError("program descriptor does not match requested program")
        return bundle

    def dependency_files(self, ids):
        from .dependency_core import dependency_closure
        graph = dependency_closure(ids, {a["tool_id"] for a in self.manifest["public_api"]},
                                   lambda v:self.pool.artifact(v)["implementation"])
        return {"tool_"+v+".py":node["code"] for v,node in graph.items()}

    def publish_dependencies(self, roots, material):
        import hashlib
        from .dependency_core import dependency_closure, DependencyError
        public = {a["tool_id"] for a in self.manifest["public_api"]}
        graph = dependency_closure(roots,public,lambda v:self.pool.artifact(v)["implementation"])
        index_file = "details/dependency_graph.json"
        index = __import__("json").loads(material[index_file]) if index_file in material else {}
        for version,node in graph.items():
            file = "dependencies/tool_"+version+".py"
            data = node["code"].encode()
            entry = dict(code_file=file,public_dependencies=node["public_dependencies"],code_sha256=hashlib.sha256(data).hexdigest())
            if version in index and index[version] != entry:
                raise DependencyError("conflicting frozen dependency: "+version)
            index[version] = entry
            material[file] = data
        material[index_file] = encode(index)
        return index_file

    def offline_bindings(self, dependencies, context):
        from .dependency_core import offline_bindings
        from .sandbox import FROZEN_READS
        return offline_bindings(dependencies, context,
            {row["tool_id"]:row["name"] for row in self.manifest["public_api"]},
            lambda v:self.pool.artifact(v)["implementation"]["public_dependencies"], FROZEN_READS)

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
        return {tools[v].get("selection_name", f"{prefix}_{i:02d}"): v for i, v in enumerate(generated, 1)}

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
            descriptions[v] = {**artifact, **t, "implementation": impl, "selection_name": names[v],
                               "selection_module_file": module_file}
        TaskServices.publish_dependencies(self,tools,material)
        return descriptions

    def stats(self, waves, candidates, *, include_prior=True):
        versions = set(self.formal["tools"]) | set(candidates)
        report = statistics([*(self.prior_waves if include_prior else []), *waves], versions)
        for v in versions:
            if self.formal["tools"].get(v, {}).get("locked"):
                continue
            contract = self.pool.artifact(v)["implementation"]["contract"]
            goals = contract["primary_goal_ids"]
            entry = report[v]
            for kind in ("output_quality", "execution_effect"):
                if any(g["goal_kind"] == kind for g in contract.get("local_goals", [])):
                    entry[kind]["requested"] = True
                    if entry[kind]["status"] == "not_requested":
                        entry[kind]["status"] = "not_observed"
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

    def maintenance_evidence(self, waves, candidates):
        formal = self.offered_tools()
        offered = formal | candidates
        history = self.stats(waves, candidates)
        current = self.stats(waves[-1:], candidates, include_prior=False)
        aliases = {v:a for a,v in (self.tool_choices(formal, "pool_tool") | self.tool_choices(candidates, "candidate")).items()}
        rows = []
        public = {row["tool_id"] for row in self.manifest["public_api"]}
        for version in sorted(set(offered) | set(history)):
            if version in public:
                continue
            tool = offered.get(version, {})
            artifact = self.pool.artifact(version)
            impl = artifact["implementation"]
            rows.append(dict(version=version, alias=aliases.get(version), active=version in self.formal["tools"],
                current_candidate=version in candidates,
                card_judgment=artifact["card"], contract=impl["contract"], dependencies=impl["public_dependencies"],
                current_wave=current.get(version), deduplicated_history=history.get(version),
                evidence_ref="details/execution_stats.json", scope="real development executions; joint outcomes remain joint"))
        return rows

    def matrix_scores(self, waves):
        fields = ("program_id", "seed", "task_outcome", "progress")
        return [[{k: row[k] for k in fields} for row in wave["rows"]] for wave in waves]

    def contexts(self, waves):
        from .context_index import merge_contexts
        return merge_contexts(waves, self.root / f"outer_{self.outer:02d}" / "context-index")

    def mount_current_program(self, bundle, material):
        """Publish verified files; classify business source from the sealed manifest."""
        bundle=Builder.verify(bundle)
        directory="programs/"+bundle["program_id"]+"/"
        infrastructure={"runtime.py","ours_public_api.py","public_codec.py","validation.py"}
        infrastructure.update("tool_"+v+".py" for v in bundle["registry"].get("tools",{}))
        infrastructure.update("prepare_"+v+".py" for v in bundle["registry"].get("tools",{}))
        business={}
        for name,path in bundle["files"].items():
            if name!="registry.json":material[directory+name]=Path(path)
            if name.endswith(".py") and name not in infrastructure and not (name=="code.py" and "policy.py" in bundle["files"]):
                business[name]=directory+name
        entry="policy.py" if "policy.py" in bundle["files"] else "code.py"
        support={name:directory+name for name in bundle["files"] if name.endswith(".py") and name not in business and name!="code.py"}
        return dict(program_id=bundle["program_id"],file=directory+entry,business_files=business,support_files=support,
            inherited_aliases=bundle["registry"]["aliases"])

    def lightweight_packet(self, waves, incumbent, role, contexts=None):
        from .summaries import execution_facts
        material={}
        summary,details=execution_facts(waves,contexts)
        material["details/public_execution_facts.json"]=encode(details)
        offered=self.offered_tools()
        selection=history(waves,None,rng_for(self.seed,self.task["task_id"],self.outer,None,role),
            evaluations=self.shared/"evaluations")
        packet=dict(history=selection,execution_summary=summary,
            task_instruction=self.manifest["task_instruction"],
            current_program=self.mount_current_program(incumbent,material) if incumbent else None,
            dependency_graph_file="details/dependency_graph.json",
            formal_tools=self.describe(offered,material),
            execution_stats={v:e for v,e in self.stats(waves,{}).items() if v in offered})
        if contexts is not None:packet["context_catalog"]=contexts.catalog()
        return packet,material

    def analysis_packet(self, waves, incumbent, contexts=None):
        """Light public facts; formal history/context selection remains unchanged."""
        from .config import DIRECTIONS
        packet,material=self.lightweight_packet(waves,incumbent,"A12",contexts)
        packet["direction_overview"]={}
        for q in DIRECTIONS:
            selected=history(waves,q,rng_for(self.seed,self.task["task_id"],self.outer,q,"A12"),
                evaluations=self.shared/"evaluations")
            packet["direction_overview"][q]=dict(trace_count=len(selected["traces"]),result_count=len(selected.get("results",[])),
                scope="original generated-tool Q/effect Rebuffer selection; zero is not no task failures")
        return packet,material

    def packet(self, waves, q, role, P, *, prefix="", shared=None, _cache=None):
        selection = history(waves, q, rng_for(self.seed, self.task["task_id"], self.outer, q, role),
                            evaluations=self.shared / "evaluations")
        cache = {} if _cache is None else _cache
        programs = cache.setdefault("programs", {})
        traces = cache.setdefault("traces", {})
        snapshots = cache.setdefault("snapshots", {})
        material = {}
        def program(pid):
            if pid not in programs:
                programs[pid] = self.program(pid)
            return programs[pid]
        def mount_program(bundle):
            # Share frozen program sources at stable paths, including old dependencies.
            directory = "programs/" + bundle["program_id"] + "/"
            for name,path in bundle["files"].items():
                if name != "registry.json":
                    material[directory + name] = Path(path)
            entry = "policy.py" if "policy.py" in bundle["files"] else "code.py"
            return directory + entry
        for w in waves[-3:]:
            for t in w["fresh"]:
                eid = t["execution_id"]
                if eid not in selection["traces"]:
                    continue
                if eid not in traces:
                    from .facts import SealedEvidence
                    native = load_trace(t, verify_files=False)
                    monitor = load_monitor(native["monitor_ref"], data=native.read(native["monitor_ref"]), read=native.read) if native.get("monitor_ref") else {}
                    traces[eid] = native, monitor, SealedEvidence(native)
                native, monitor, evidence = traces[eid]
                if q:
                    from .views import direction_attachments, direction_trace, snapshot
                    row, selected_monitor, captures = direction_trace(t, q, monitor)
                    attachments, row["attachment_operations"] = direction_attachments(native, monitor, captures, store=self.shared/"objects")
                    material.update({prefix + f"attachments/{eid}/{name}": data for name,data in attachments.items()})
                    for capture in captures:
                        key = eid,capture
                        if key not in snapshots:
                            snapshots[key] = snapshot(native,capture,eid,evidence=evidence,store=self.shared/"objects")
                        material.update(snapshots[key])
                    selected = selected_monitor
                else:
                    row = {k:v for k,v in t.items() if k not in ("trace_ref", "execution_record")}
                    row["calls"] = [{k:v for k,v in c.items() if k != "evaluation_ref"} for c in t["calls"]]
                    selected = monitor
                bundle = program(t["program_id"])
                row["program"] = bundle["hashes"]
                entry = mount_program(bundle)
                if q:
                    row["program_file"] = entry
                material[prefix + "traces/" + eid + ".json"] = encode(row)
                if selected:
                    material[prefix + "traces/" + eid + "_observations.json"] = encode(selected)
                if q:
                    continue
                for file in native.get("files", {}):
                    path = Path(file)
                    if "agent_evidence" in path.parts:
                        from .views import store_object
                        within = path.parts[path.parts.index("agent_evidence") + 1:]
                        material[prefix + "attachments/" + eid + "/" + str(Path(*within))] = store_object(self.shared/"objects",native.read(path))
        for rid in selection.get("results", []):
            mount_result(self.shared,material,prefix + "results/" + rid + ".json",self.shared/"results"/(rid + ".json"))
        if shared is not None:
            return dict(history=selection, task_instruction=shared["task_instruction"],
                        current_program=shared["current_program"], formal_tools_file=shared["formal_tools_file"],
                        execution_stats_file=shared["execution_stats_file"], dependency_graph_file=shared["dependency_graph_file"]), material
        current = self.mount_current_program(P,material) if P is not None else None
        if q is None:
            from .summaries import tool_usage
            for w in waves[-3:]:
                for r in w["rows"]:
                    program(r["program_id"])
            usage_file = prefix + "details/tool_usage.json"
            material[usage_file] = encode(tool_usage(waves,programs))
        offered = self.offered_tools()
        return dict(**({"tool_usage_file":usage_file} if q is None else {}), history=selection,
                    execution_stats={v:e for v,e in self.stats(waves,{}).items() if v in offered},
                    task_instruction=self.manifest["task_instruction"], current_program=current,
                    dependency_graph_file="details/dependency_graph.json",
                    formal_tools=self.describe(offered,material)), material

    def program_tools(self, allowed, candidates, incumbent):
        """Preserve incumbent aliases before allocating active-library aliases."""
        offered = dict(allowed)
        inherited = incumbent["registry"] if incumbent else dict(aliases={},sites=[])
        aliases = dict(inherited["aliases"])
        sites = {r["version"]:r for r in inherited["sites"]}
        for v in set(aliases.values()) - offered.keys():
            site = sites[v]
            epoch = read_json(self.shared / "epochs" / (site["epoch_id"] + ".json"))
            offered[v] = dict(version=v,locked=False,evaluation=site["evaluation"],epoch_id=site["epoch_id"],
                              checkers=epoch["critic"]["effect_checkers"],reference_profiles=epoch["critic"]["references"])
        for v,t in sorted(offered.items()):
            if t.get("locked") or v in candidates or v in aliases.values():
                continue
            n = 1
            while f"pool_tool_{n:02d}" in aliases:
                n += 1
            aliases[f"pool_tool_{n:02d}"] = v
        for v,t in candidates.items():
            name = t["selection_name"]
            if name in aliases and aliases[name] != v:
                raise DeliveryError("candidate alias conflicts with frozen incumbent: " + name)
            aliases[name] = v
        for name,v in reversed(list(aliases.items())):
            offered[v] = dict(offered[v], selection_name=name)
        return offered, aliases

    def programs(self, draft, allowed, candidates, base, incumbent=None):
        directory = self.root / f"outer_{self.outer:02d}"
        manifest = directory / "deployment_manifest.json"
        if manifest.is_file():
            programs = {pid: self.program(pid) for pid in read_json(manifest)["programs"]}
        else:
            from .trusted_checks import receipt_for
            stage = f"outer_{self.outer:02d}/programs"
            checked = receipt_for(self.stage_capability(stage, "A4"), draft)
            programs, errors = self._build_programs(draft, allowed, candidates, incumbent, check_receipt=checked)
            if not programs:
                raise DeliveryError(" | ".join(f"{label}: {message}" for label,message in errors.items()) or "no complete program")
            for label,message in errors.items():
                publish(directory / "rejected_programs" / (label + ".json"),dict(error=message))
        publish(manifest,dict(base_pool_ref=base,candidate_bundle_ref=identity(candidates),
                             programs={pid:b["registry"] for pid,b in programs.items()}))
        publish(directory / "catalog_receipt.json",dict(stage="S10",available_candidates=sorted(candidates),accepted_programs=sorted(programs)))
        return programs

    def _build_programs(self, draft, allowed, candidates, incumbent=None, *, check_receipt=None):
        from .delivery import MAX_PROGRAMS
        folders = sorted(p for p in draft.iterdir() if p.is_dir())
        if not 1 <= len(folders) <= MAX_PROGRAMS:
            raise DeliveryError("A4 requires one to five program folders")
        offered, choices = self.program_tools(allowed, candidates, incumbent)
        programs, errors = {}, {}
        for folder in folders:
            try:
                identifier(folder.name)
                bundle = self.builder.build(folder, offered, choices, inherited=incumbent, check_receipt=check_receipt)
                if bundle["program_id"] in programs:
                    raise DeliveryError("duplicate program bytes/registry")
                programs[bundle["program_id"]] = bundle
            except (ValueError, KeyError, TypeError, SyntaxError, FileNotFoundError) as exc:
                errors[folder.name] = str(exc)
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
                trace_checksum=native["trace_checksum"],
                execution_record={k:native[k] for k in ('execution_id','task_id','seed_id','source_program_hash','phase',
                    'execution_key','original_execution_manifest','tool_call_index','trace_ref','trace_checksum')},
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
        initial=Builder.verify(initial)
        final=Builder.verify(final) if final is not None else None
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
