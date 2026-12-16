from pathlib import Path
from .storage import read_json, publish
from .execution import ExecutionCache

from .agent import DeliveryError, Stages, identifier
from .builder import Builder
from .native import NativeTrials
from .sandbox import IsolatedCalls
from .storage import identity, encode
from .records import history, statistics
from .views import mount_result


def evaluation_projection(shared, evaluation):
    """One frozen score/coverage projection for offered and inherited generated tools."""
    from .config import PROTOCOL
    value = read_json(shared / "evaluations" / (evaluation + ".json"))
    epoch = read_json(shared / "epochs" / (value["epoch_id"] + ".json"))
    if epoch.get("protocol") != PROTOCOL or value["scoring"] != epoch["critic"]["scoring"]:
        raise RuntimeError("incompatible frozen tool evaluation")
    return dict(epoch_id=value["epoch_id"], scoring=value["scoring"], stop_reason=value["stop_reason"],
        ranking=dict(score_exact=value["coverage"]["score_exact"], score_q=value["score_q"], coverage=value["coverage"]),
        checkers=epoch["critic"]["effect_checkers"],reference_profiles=epoch["critic"]["references"])


def candidate_associations(waves, candidates, packet, material):
    binding = packet.get("record_binding")
    manifest = read_json(material[binding["root"].removeprefix("inputs/")+"manifest.json"]) if binding else {}
    problems = {p["epoch_id"]:p for p in packet.get("problem_summaries",[]) if "epoch_id" in p}
    result = []
    for version,candidate in candidates.items():
        refs = manifest.get("tools",{}).get(version,[])
        calls = [(r["execution_id"],c["invocation_id"]) for w in waves for r in w["rows"] for c in r["calls"] if c["version"]==version]
        history = dict(status="in_packet" if refs else "outside_sample" if calls else "no_recorded_calls",
            query=dict(records=[("global:" if not binding or binding["scope"]=="global" else "direction:"+binding["scope"].split("/")[1]+":")+"tool:"+version]) if refs else None,
            scope="complete completed development waves in this task", recorded_calls=len(set(calls)))
        source_contexts = problems.get(candidate["epoch_id"],{}).get("source_contexts")
        sources = []
        for execution,capture in source_contexts or []:
            linked = manifest.get("captures",{}).get(execution+":"+capture,[])
            sources.append(dict(execution_id=execution,capture_id=capture,status="in_packet" if linked else "outside_sample",
                                query=dict(records=linked) if linked else None))
        result.append(dict(version=version,problem_id=candidate["problem_id"],epoch_id=candidate["epoch_id"],
            scoring=candidate["scoring"], ranking=candidate["ranking"], stop_reason=candidate["stop_reason"],
            use_plan=candidate["use_plan"], problem_sources=sources if source_contexts is not None else "not_recorded",history=history))
        if "selection_comparison" in candidate:
            result[-1]["selection_comparison"] = candidate["selection_comparison"]
    return result


def tool_statistics(pool, formal, waves, candidates):
    versions = set(formal["tools"]) | set(candidates)
    report = statistics(waves, versions)
    for v in versions:
        if formal["tools"].get(v, {}).get("locked"):
            continue
        contract = pool.artifact(v)["implementation"]["contract"]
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
                             assets=(manifest["agent_assets"], config["deployment"]["python"]),
                             workflow=self.method.get('stage_workflow', 'files'))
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
                result[v] = dict(t, **evaluation_projection(self.shared, t["evaluation"]))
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
        history = [*self.prior_waves, *waves] if include_prior else waves
        return tool_statistics(self.pool, self.formal, history, candidates)

    def maintenance_evidence(self, waves, candidates, *, history=None):
        formal = self.offered_tools()
        if history is None:
            history = self.stats(waves, candidates)
        current = self.stats(waves[-1:], candidates, include_prior=False)
        aliases = {v:a for a,v in (self.tool_choices(formal, "pool_tool") | self.tool_choices(candidates, "candidate")).items()}
        rows = []
        # Statistics also contain retired versions. Only expose actionable
        # aliases here. Complete counters remain in the execution_stats receipt.
        for version in sorted(aliases):
            artifact = self.pool.artifact(version)
            impl = artifact["implementation"]
            # Shared artifacts intentionally have no card in parallel runs.
            # A published version's authoritative card is in the snapshot.
            card = formal[version]["card"] if version in formal else artifact["card"]
            rows.append(dict(version=version, alias=aliases[version], active=version in formal,
                current_candidate=version in candidates,
                card_judgment=card, contract=impl["contract"], dependencies=impl["public_dependencies"],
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
        from .program_diagnostics import method_call_diagnostics
        diagnostics = [dict(item, file=directory+name) for name in business
                       for item in method_call_diagnostics(Path(bundle['files'][name]).read_text())]
        return dict(program_id=bundle["program_id"],file=directory+entry,business_files=business,support_files=support,
            inherited_aliases=bundle["registry"]["aliases"],
            **(dict(static_diagnostics=diagnostics) if diagnostics else {}))

    def record_packet(self, waves, q=None, *, anchors=(), source_packet=None):
        from .rebuffer import get_packet
        manifest, summary, files = get_packet(self.root, self.shared, waves, q, self.seed, self.task["task_id"], anchors=anchors, source_packet=source_packet)
        scope = "directions/" + q if q else "global"
        prefix = "rebuffer/" + scope + "/"
        binding = dict(packet_id=manifest["packet_id"], snapshot_id=manifest["snapshot_id"],
            scope=manifest["scope"], root="inputs/" + prefix, records=manifest["records"],
            files=manifest["files"], manifest_sha256=identity(manifest))
        return binding, summary, {prefix + name:data for name,data in files.items()}

    def lightweight_packet(self, waves, incumbent, role, contexts=None):
        packet, material = self.packet(waves, None, role, incumbent)
        if contexts is not None:
            from .context_index import subset_contexts
            contexts = subset_contexts(contexts,
                [r["execution_id"] for r in packet["record_binding"]["records"].values()],
                self.root / f"outer_{self.outer:02d}/context-index/subsets")
            packet["context_catalog"] = contexts.catalog()
        return packet, material

    def problem_packet(self, waves, incumbent, problem, anchors, source_packet, contexts):
        from .context_index import subset_contexts
        packet, material = self.packet(waves, problem["Q"], "A2", incumbent,
            anchors=anchors, source_packet=source_packet)
        binding = packet["record_binding"]
        selected = [r["execution_id"] for r in binding["records"].values()]
        subset = subset_contexts(contexts, selected,
            self.root / f"outer_{self.outer:02d}/context-index/subsets")
        manifest = read_json(material[binding["root"].removeprefix("inputs/") + "manifest.json"])
        prefix = "direction:" + problem["Q"] + ":"
        mapped = []
        for anchor in anchors:
            queries = set()
            for field, members in (("invocations", anchor["invocation_ids"]), ("captures", anchor["capture_ids"])):
                for member in members:
                    queries.update(manifest[field].get(anchor["execution_id"] + ":" + member, []))
            if not anchor["fragment_id"]:
                queries.update(prefix + k for k,v in manifest["records"].items() if v["execution_id"] == anchor["execution_id"])
            if not queries:
                raise ValueError("required evidence anchor has no current record query")
            mapped.append(dict(source_ref=anchor["source_ref"], current_queries=sorted(queries)))
        packet.update(problem=problem, evidence_mapping=mapped,
            context_catalog=subset.catalog(), source_identity=subset.digest,
            public_background="All earlier public captures of these selected executions are authorized; context_catalog lists exact scope.")
        material["problem.json"] = encode(problem)
        from .reference_bindings import package_binding
        packet.update(package_binding(self.root.name, self.root / "stages" / f"outer_{self.outer:02d}/problems/{problem['id']}/target_critic/workspace/inputs/stage_context.json"))
        return packet, material, subset

    def analysis_packet(self, waves, incumbent, contexts=None):
        from .config import DIRECTIONS
        from .rebuffer import select
        packet, material = self.lightweight_packet(waves, incumbent, "A1", contexts)
        packet["direction_overview"] = {}
        for q in DIRECTIONS:
            _, rng = select(waves, q, self.seed, self.task["task_id"])
            selected = history(waves, q, rng, evaluations=self.shared / "evaluations")
            packet["direction_overview"][q] = dict(trace_count=len(selected["traces"]),
                result_count=len(selected["results"]),
                scope="original generated-tool Q/effect selection; zero is not no task failures")
        previous = self.root / f"outer_{self.outer-1:02d}" / "maintenance_receipt.json"
        if previous.is_file():
            packet["previous_maintenance"] = read_json(previous)
        previous = self.root / f"outer_{self.outer-1:02d}" / "analysis_summary.json"
        if previous.is_file():
            from .search import read_analysis_summary
            packet["previous_analysis"] = read_analysis_summary(self.root,self.outer-1)
            from .search import preparation_summary
            packet["previous_preparation"] = preparation_summary(self.root,self.outer-1)
        return packet, material

    def packet(self, waves, q, role, P, *, anchors=(), source_packet=None):
        binding, summary, material = self.record_packet(waves, q, anchors=anchors, source_packet=source_packet)
        offered = self.offered_tools()
        packet = dict(record_binding=binding, record_summary=summary,
            pool_notes={v:t["card"]["experience"] for v,t in offered.items()
                        if "experience" in t.get("card", {})},
            task_instruction=self.manifest["task_instruction"],
            current_program=self.mount_current_program(P, material) if P is not None else None,
            dependency_graph_file="details/dependency_graph.json",
            execution_stats={v:e for v,e in self.stats(waves, {}).items() if v in offered},
            formal_tools=self.describe(offered, material))
        if role == "A5":
            packet["pool_contributions"] = {
                v: sources for v, sources in self.formal.get("contributions", {}).items() if v in offered
            }
        from .program_diagnostics import sampled_policy_failures
        failures = sampled_policy_failures(waves, [r['execution_id'] for r in binding['records'].values()])
        if failures:
            packet['policy_execution_diagnostics'] = failures
        if role in ("A1", "A2", "A4"):
            packet["sampled_programs"] = {}
            for trace in summary["traces"]:
                source = trace["source_program_hash"]
                if source not in packet["sampled_programs"]:
                    entry = packet["current_program"] if P is not None and P["program_id"]==source else self.mount_current_program(self.program(source),material)
                    packet["sampled_programs"][source] = dict(entry,
                        record_ids=[], execution_ids=[], view_program_ids=[])
                entry = packet["sampled_programs"][source]
                for key, value in (("record_ids", trace["query"]["records"][0]),
                                   ("execution_ids", trace["execution_id"]), ("view_program_ids", trace["view_program_id"])):
                    if value not in entry[key]:
                        entry[key].append(value)
        # Historical offline evaluations and source retain their original
        # role-specific grants. They never become part of the shared record packet.
        if q or role == "A5":
            from .rebuffer import select
            _, rng = select(waves, q, self.seed, self.task["task_id"])
            selected = history(waves, q, rng, evaluations=self.shared / "evaluations")
            if q:
                packet["historical_evaluations"] = []
                for rid in selected["results"]:
                    name = "historical_evaluations/" + rid + ".json"
                    mount_result(self.shared, material, name, self.shared / "results" / (rid + ".json"))
                    packet["historical_evaluations"].append(dict(result_id=rid, file="inputs/" + name))
            rows = {r["execution_id"]:r for w in waves[-3:] for r in w["fresh"]}
            packet["historical_programs"] = {}
            for eid in selected["traces"]:
                pid = rows[eid]["program_id"]
                if pid not in packet["historical_programs"]:
                    packet["historical_programs"][pid] = self.mount_current_program(self.program(pid), material)
        return packet, material

    def program_tools(self, allowed, candidates, incumbent):
        """Preserve incumbent aliases before allocating active-library aliases."""
        offered = dict(allowed)
        inherited = incumbent["registry"] if incumbent else dict(aliases={},sites=[])
        aliases = dict(inherited["aliases"])
        sites = {r["version"]:r for r in inherited["sites"]}
        for v in set(aliases.values()) - offered.keys():
            site = sites[v]
            offered[v] = dict(version=v,locked=False,evaluation=site["evaluation"],
                              **evaluation_projection(self.shared, site["evaluation"]))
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
        from .delivery import program_order
        if manifest.is_file():
            saved = read_json(manifest)
            programs = {r["program_id"]: dict(self.program(r["program_id"]), candidate_index=r["index"], candidate_name=r["name"])
                        for r in program_order(saved)}
        else:
            programs, errors = self._build_programs(draft, allowed, candidates, incumbent)
            from .delivery import program_folders
            indices = {folder.name:index for index,folder in program_folders(draft)}
            for label,message in errors.items():
                publish(directory / "rejected_programs" / (label + ".json"),
                    dict(candidate_index=indices[label],candidate_name=label,error=message))
            if not programs:
                raise DeliveryError(" | ".join(f"{label}: {message}" for label,message in errors.items()) or "no complete program")
        publish(manifest,dict(base_pool_ref=base,candidate_bundle_ref=identity(candidates),
                             programs={pid:b["registry"] for pid,b in programs.items()},
                             program_order=[dict(index=b["candidate_index"], name=b["candidate_name"], program_id=pid)
                                            for pid,b in programs.items()]))
        publish(directory / "catalog_receipt.json",dict(stage="S10",available_candidates=sorted(candidates),accepted_programs=sorted(programs)))
        return programs

    def _build_programs(self, draft, allowed, candidates, incumbent=None):
        from .delivery import program_folders
        try:
            folders = program_folders(draft)
        except ValueError as exc:
            raise DeliveryError(str(exc)) from exc
        offered, choices = self.program_tools(allowed, candidates, incumbent)
        programs, errors = {}, {}
        for index, folder in folders:
            try:
                identifier(folder.name)
                bundle = self.builder.build(folder, offered, choices, inherited=incumbent)
                if bundle["program_id"] in programs:
                    raise DeliveryError("duplicate program bytes/registry")
                programs[bundle["program_id"]] = dict(bundle, candidate_index=index, candidate_name=folder.name)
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
                classification_ref=classification.stem, interpretation_revision=revision,
                registry_id=identity(by_id[pid]["registry"]),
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
            selection_mode="success_only",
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
