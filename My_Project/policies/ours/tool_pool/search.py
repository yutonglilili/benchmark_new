"""One shared analysis and independent problem searches over frozen evaluations."""
import hashlib
import sys
from collections import Counter, defaultdict
from pathlib import Path

from .ours_public_api import public_context

from .agent import DeliveryError, identifier, regular_file, submission_json
from .builder import tool_dependencies
from .delivery import critic_config, normalize_critic, python_entries, candidate_names, candidate_layout
from .ours_critic_api import assessment, public_case
from .reference_bindings import package_binding, reference_catalog, resolve
from .records import LABELS, aggregate, quantize, rng_for, sample
from .storage import encode, identity, publish, read_json
from .views import evidence_ref, link_object, mount_ref, mount_result, store_object, value_schema
from .validation import validate_input, validate_output, validate_metrics, candidate_summary, smoke_cases, metric_statistics


def require(ok, reason):
    if not ok:
        raise DeliveryError(reason)


def analysis_manifest(value, stage):
    from .delivery import problem_manifest, integration_note
    rows = problem_manifest(value)
    summary = dict(problem_count=len(rows), problem_ids=[p["id"] for p in rows],
        integration_note=integration_note(value), manifest_identity=identity(dict(problems=rows, integration_note=integration_note(value))),
        source_stage=stage, source_file="outputs/submission/problems.json", kind="agent_judgment")
    return rows, summary


def read_analysis_summary(root, outer):
    """Resolve only the accepted Host seal, never the mutable workspace draft."""
    root = Path(root)
    stage = f"outer_{outer:02d}/analysis"
    issued = root/"stages"/stage
    accepted = read_json(issued/"acceptance.json")
    deliveries = [p for p in [issued/"delivery.json", *issued.glob("attempts/*/delivery.json")]
                  if p.is_file() and read_json(p)["job"]==accepted["job"]]
    if len(deliveries)!=1:
        raise RuntimeError("analysis summary has no unique accepted sealed manifest")
    _, expected = analysis_manifest(submission_json(deliveries[0].parent/"sealed_submission","problems.json"),stage)
    summary = read_json(root/f"outer_{outer:02d}/analysis_summary.json")
    if summary!=expected:
        raise RuntimeError("analysis summary differs from the accepted sealed manifest")
    return summary


def accepted_submission(root, stage):
    directory = Path(root) / "stages" / stage
    accepted = read_json(directory / "acceptance.json")
    matches = [p for p in [directory / "delivery.json", *directory.glob("attempts/*/delivery.json")]
        if p.is_file() and read_json(p)["job"] == accepted["job"]]
    if len(matches) != 1:
        raise RuntimeError("accepted stage has no unique original delivery seal")
    terminal = read_json(matches[0].parent / "terminal.json")
    if (terminal["job"] != accepted["job"] or not terminal.get("writer_stopped")
            or terminal.get("interrupted") or not terminal.get("delivery_eligible")):
        raise RuntimeError("accepted original delivery is not eligible")
    return matches[0].parent / "sealed_submission"


def preparation_summary(root, outer, *, verify=True):
    """Derive small handoff facts exclusively from accepted A1/A2 deliveries."""
    from .delivery import a2_submission
    stage = f"outer_{outer:02d}"
    problems, _ = analysis_manifest(submission_json(accepted_submission(root, stage + "/analysis"), "problems.json"), stage + "/analysis")
    rows = []
    for problem in problems:
        name = stage + "/problems/" + problem["id"]
        seal = accepted_submission(root, name + "/target_critic")
        status = a2_submission(submission_json(seal, "submit.json"))
        row = dict(problem=problem, **status)
        if status["status"] == "prepared":
            state = read_json(Path(root) / name / "problem_state.json")
            if (state["problem"] != problem or state["source_submission"] != str(seal.resolve())
                    or state["source_seal_identity"] != identity(read_json(seal.parent / "delivery.json"))):
                raise RuntimeError("problem state does not match accepted evaluation")
            delivery = read_json(seal.parent / "delivery.json")
            if (state["source_job"] != delivery["job"] or
                    any(delivery["files"].get(k) != v for k,v in state["source_files"].items())):
                raise RuntimeError("problem state differs from its accepted sources")
            notes = submission_json(seal, "direction_notes.json") if (seal / "direction_notes.json").is_file() else {}
            expected_notes = {k:(v[:1600] if isinstance(v,str) else v[:8]) for k,v in notes.items()
                if k in ("rationale","verified_conventions","known_issues","hypotheses")}
            if state["judgments"] != expected_notes:
                raise RuntimeError("problem judgments differ from accepted notes")
            epoch = read_json(Path(state["preparation_capability"]["object_store"]).parent / "epochs" / (state["epoch_id"] + ".json"))
            if identity(epoch) != state["epoch_id"] or epoch["preparation_version"] != state["preparation_version"]:
                raise RuntimeError("preparation summary has a changed frozen epoch")
            row.update(preparation_version=state["preparation_version"], epoch_id=state["epoch_id"],
                known_issues=state["judgments"].get("known_issues", []), source_contexts=state["source_contexts"])
            exit_path = Path(root) / name / "search_exit.json"
            if exit_path.is_file():
                row["search_exit"] = read_json(exit_path)
            issues=[]
            for inner in range(1,4):
                source_stage=name + f"/inner_{inner:02d}"
                issued=Path(root)/"stages"/source_stage
                if not (issued/"acceptance.json").is_file():
                    continue
                source=accepted_submission(root,source_stage)
                context=read_json(issued/"workspace/inputs/stage_context.json")
                if context["evaluation_version"] != state["epoch_id"]:
                    raise RuntimeError("candidate feedback belongs to another evaluation")
                for candidate in submission_json(source,"submit.json")["candidates"]:
                    card=submission_json(source/candidate,"card.json")
                    for field in ("limitations","known_issues"):
                        value=card.get(field)
                        if isinstance(value,(str,list)) and value:
                            issues.append(dict(source_stage=source_stage,candidate=candidate,field=field,
                                judgment=value[:1600] if isinstance(value,str) else value[:8]))
            row["candidate_issues"]=issues
        rows.append(row)
    result = dict(source_stage=stage + "/analysis", problem_count=len(rows), problems=rows,
        prepared=sum(r["status"] == "prepared" for r in rows), blocked=sum(r["status"] == "blocked" for r in rows))
    if verify and read_json(Path(root) / stage / "problem_preparation_summary.json") != result:
        raise RuntimeError("preparation summary differs from accepted sources")
    return result


class ProblemSearch:
    def __init__(self, svc, outer, problem, packet, material, contexts, tools):
        self.s, self.q, self.cap = svc, problem["Q"], svc.method["max_inner_rounds"]
        self.problem = problem
        self.champion = None
        self.packet, self.material, self.contexts, self.tools = packet, material, contexts, tools
        self.choices = {t["selection_name"]: v for v, t in packet.get("formal_tools", {}).items()
                        if "selection_name" in t}
        self.role = "A2"
        self.stage = f"outer_{outer:02d}/problems/{problem['id']}"
        self.root = svc.root / self.stage
        from .sandbox import IsolatedCalls
        self.calls = IsolatedCalls(self.root / "offline", python=svc.calls.python,
                                  execution_seconds=svc.calls.seconds,
                                  cancelled=svc.calls.cancelled) if isinstance(svc.calls, IsolatedCalls) else svc.calls
        self.versions, self.outputs, self.result_rows, self.result_records = {}, {}, {}, {}
        self.summaries, self.case_records = [], {}
        self.preview, self.cases, self.feedback = [], [], None

    def case_record(self, case):
        key = case["case_id"]
        if key not in self.case_records:
            store = self.s.shared / "objects"
            row = {k: v for k, v in case.items() if k not in ("inputs", "context", "source", "refs")}
            row["inputs_ref"] = evidence_ref(store, case["inputs"])
            row["context_ref"] = evidence_ref(store, public_context(case["context"]))
            self.case_records[key] = row
        return self.case_records[key]

    def stage_call(self, role, name, extra, accept):
        self.role = role
        files = dict(self.material)
        if role == "A3":
            # Keep public failure traces/attachments, not the private reference
            # resolver's snapshots or executable scoring materials.
            allowed = ("rebuffer/", "programs/", "dependencies/", "details/dependency_graph.json", "historical_evaluations/")
            files = {n:v for n,v in files.items() if n.startswith(allowed)}
            for file_name in list(files):
                if file_name.startswith("historical_evaluations/"):
                    mount_result(self.s.shared, files, file_name, files[file_name])
            extra.pop("critic_code", None)
            extra.pop("critic_code_ref", None)
        store = self.s.shared / "objects"
        for field in ("prepare_source",):
            if field in extra:
                ref = evidence_ref(store, extra.pop(field), "py")
                extra[field + "_ref"] = ref
                mount_ref(store, files, ref)
        if role == "A3":
            extra.update(smoke_case_ids=self.smoke["smoke_case_ids"], smoke_coverage=self.smoke, case_plan=self.case_plan)
            field, cases = "cases", self.cases
            index = []
            schemas, schema_names = {}, {}
            for n, c in enumerate(cases, 1):
                ref = f"{field}/case_{n:02d}.json"
                record = self.case_record(c)
                files[ref] = encode(record)
                for key in ("inputs_ref", "context_ref"):
                    mount_ref(store, files, record[key])
                layout = value_schema(c["inputs"])
                encoded = encode(layout)
                if encoded not in schema_names:
                    schema_names[encoded] = f"schema_{len(schemas)+1:02d}"
                    schemas[schema_names[encoded]] = layout
                index.append(dict(case_id=c["case_id"], case_ref=f"case_{n:02d}", file=ref,
                                  seed=c["seed"], operation=c["context"].get("operation"),
                                  input_schema=schema_names[encoded]))
            extra["input_schemas"] = schemas
            extra["input_schemas_kind"] = "sample_structure_preview_not_contract"
            extra[field] = index
        if role == "A3":
            previous = {}
            for version in ([self.champion] if self.champion else []):
                inner, order = self.versions[version]
                impl = self.s.pool.artifact(version)["implementation"]
                alias = f"round_{inner:02d}_tool_{order+1:02d}"
                files[f"dependencies/tool_{alias}.py"] = impl["code"].encode()
                files[f"dependencies/tool_{version}.py"] = impl["code"].encode()
                files.update({"dependencies/" + key: value.encode()
                              for key, value in self.s.dependency_files(impl["public_dependencies"]).items()})
                previous[alias] = dict(module=f"tool_{alias}", file=f"dependencies/tool_{alias}.py", version=version,
                                       public_dependencies=impl["public_dependencies"])
            extra["previous_tools"] = previous
        feedback = extra.get("current_feedback") or {}
        for item in feedback.get("diagnostics", []) + feedback.get("errors", []):
            mount_result(self.s.shared, files, item["file"], store / item["sha256"])
        for item in feedback.get("top3", []):
            for key in ("code_ref", "rows_ref"):
                mount_ref(store, files, item[key])
            for row in read_json(files[item["rows_ref"]["file"]]):
                if "measurements_ref" in row:
                    mount_ref(store, files, row["measurements_ref"])
        for item in feedback.get("candidate_summaries", []):
            if "error_ref" in item:
                mount_ref(store, files, item["error_ref"])
        if extra.get("current_feedback") is not None:
            path = "feedback/current.json"
            src = store_object(store, encode(feedback))
            files[path] = src
            extra["current_feedback"] = {"file": path, "sha256": src.name}
        if role == "A3":
            from .services import TaskServices
            TaskServices.publish_dependencies(self.s,({self.champion} if self.champion else set()) | set(self.tools),files)
            extra["dependency_graph_file"] = "details/dependency_graph.json"
        packet = dict(self.packet, inner_cap=self.cap, primary_Q=self.q, problem=self.problem) | extra
        options = {}
        if role == "A3":
            options["host_tools"] = self.stage_capability(role, name)
        return self.s.stages.run(self.stage + "/" + name, role, packet, files, accept=accept, **options)

    def stage_capability(self, role, name):
        workspace = self.s.root / "stages" / self.stage / name / "workspace"
        return dict(role=role, stage=self.stage + "/" + name, workspace=str(workspace.resolve()),
                    python=getattr(self.s.calls, "python", sys.executable),
                    dependency_lock=self.s.manifest["dependency_lock_hash"], environment_version=self.s.manifest.get("environment_version"),
                    parent_budget_path=str(workspace.parent / "budget.json"))

    def evaluation_capability(self):
        cfg = self.stage_capability("A2", "target_critic")
        aliases = {}
        for tool_id, entry in self.tools.items():
            if entry.get("locked"):
                qualified = tool_id.partition("@")[0]
                aliases.update({tool_id:qualified.rsplit(".",1)[-1], qualified:qualified.rsplit(".",1)[-1]})
        cfg.update(root=str(self.root / "target_critic"), direction_stage=self.stage,
            q=self.q, problem=self.problem, problem_identity=self.packet["problem_identity"],
            source_index=str(self.contexts.path), source_identity=self.contexts.digest,
            source_packet_identity=self.packet["record_binding"]["packet_id"],
            sampling_seed=self.s.seed, object_store=str(self.s.shared / "objects"),
            execution_seconds=self.s.calls.seconds, operation_aliases=aliases,
            public_operations=sorted({entry["name"] for entry in self.s.manifest["public_api"]}),
            publication_prefix="prepared/" + self.problem["id"],
            bundle_path="prepared/" + self.problem["id"] + "/bundle.json")
        return cfg

    def accept_evaluation(self, root):
        from .delivery import a2_submission
        status = a2_submission(submission_json(root, "submit.json"))
        if status["status"] == "blocked":
            from .packet_reader import Reader
            reader = Reader(Path(self.evaluation_capability()["workspace"]) / "inputs")
            binding, manifest, prefix = reader.record_manifest()
            for ref in status["evidence_refs"]:
                if ref not in self.problem["evidence_refs"]:
                    reader.record_value(ref, binding, manifest, prefix)
            return dict(problem=self.problem, **status)
        from .trusted_checks import delivery_capability
        state = self.accept_prepared(root, delivery_capability(self.evaluation_capability(), root))
        return dict(problem=self.problem, status="prepared", state=state)

    def prepare_evaluation(self):
        issued = self.s.root / "stages" / self.stage / "target_critic"
        if (issued / "acceptance.json").is_file():
            from .delivery import a2_submission
            seal = accepted_submission(self.s.root, self.stage + "/target_critic")
            status = a2_submission(submission_json(seal, "submit.json"))
            if status["status"] == "blocked":
                return dict(problem=self.problem, **status)
            state = read_json(self.root / "problem_state.json")
            require(state["source_seal_identity"] == identity(read_json(seal.parent / "delivery.json")), "accepted evaluation seal changed")
            self.load_state(state)
            return dict(problem=self.problem, status="prepared", state=state)
        packet = dict(self.packet, reference_profiles=reference_catalog())
        return self.s.stages.run(self.stage + "/target_critic", "A2", packet, self.material,
            accept=self.accept_evaluation, host_tools=self.evaluation_capability())

    def accept_prepared(self, root, cfg):
        from .preparation import load_prepared
        current, self.preview, self.preparation_version = load_prepared(cfg, root)
        require(bool(self.preview), "every problem needs nonempty frozen cases")
        self.target, self.prepare = current["target"], current["prepare"]
        self.contract = dict(current["contract"], local_goals=[], primary_goal_ids=[])
        self.preparation_capability = cfg
        self.accept_critic(root)
        self.problem_state = self.freeze_state(root)
        publish(self.s.shared / "epochs" / (self.epoch + ".json"), self.epoch_content)
        publish(self.root / "target_critic/frozen_cases.json", dict(stage="S05", epoch_id=self.epoch,
            cases=[self.case_record(c) for c in self.cases]))
        publish(self.root / "problem_state.json", self.problem_state)
        return self.problem_state

    def load_state(self, state):
        from .preparation import load_prepared
        require(state["problem"] == self.problem and state["problem_identity"] == self.packet["problem_identity"]
            and state["source_identity"] == self.contexts.digest, "frozen problem/source identity changed")
        source_stage=self.stage + "/target_critic"
        root=accepted_submission(self.s.root, source_stage)
        issued=read_json(self.s.root / "stages" / source_stage / "capability.json")["host_tools"]
        cfg=dict({k:v for k,v in issued.items() if k != "validator_revision"}, preparation_version=state["preparation_version"])
        require(state["preparation_capability"] == cfg and state["source_submission"] == str(root.resolve())
            and state["source_stage"] == source_stage, "frozen preparation capability differs from original issue")
        require(all(hashlib.sha256(regular_file(root,name).read_bytes()).hexdigest() == digest
                    for name,digest in state["source_files"].items()), "frozen problem sources changed")
        current, self.preview, self.preparation_version = load_prepared(cfg, root)
        self.target, self.prepare = current["target"], current["prepare"]
        self.contract = state["facts"]["final_contract"]
        self.critic, self.critic_code, self.epoch = state["critic"], state["critic_code"], state["epoch_id"]
        epoch = read_json(self.s.shared / "epochs" / (self.epoch + ".json"))
        require(identity(epoch) == self.epoch, "frozen epoch content changed")
        require(epoch["preparation_version"] == state["preparation_version"] and epoch["critic"] == self.critic
            and epoch["code"] == self.critic_code, "frozen evaluation content changed")
        self.case_plan, self.smoke = state["case_plan"], state["smoke"]
        require(epoch["case_plan"] == self.case_plan and epoch["smoke"] == self.smoke and epoch["contract"] == self.contract,
                "frozen case plan/output schema changed")
        self.cases = []
        from .facts import SealedEvidence
        for c in self.preview:
            evidence = SealedEvidence(c["source"])
            self.cases.append(dict(c, refs={r["id"]:resolve(r,public_context(c["context"]),c["source"],c["capture_id"],"after",evidence=evidence,anchor_context=c["context"])
                                          for r in self.critic["references"]}))
        require([c["case_id"] for c in self.cases] == state["case_ids"], "problem case identity changed")
        self.problem_state = state

    def freeze_state(self, root):
        # The writer supplies judgments only. File/case/epoch identities are host generated.
        supplied = submission_json(root, "direction_notes.json") if (root / "direction_notes.json").exists() else {}
        allowed = ("rationale", "verified_conventions", "known_issues", "hypotheses")
        notes = {k: supplied[k] for k in allowed if k in supplied}
        for key, value in notes.items():
            require(isinstance(value, (str, list)), key + " must be text or a list")
            notes[key] = value[:1600] if isinstance(value,str) else value[:8]
        source_contexts = []
        for case in self.cases:
            pairs = [case["source_context_ref"]]
            for binding in case.get("binding_manifest", {}).get("bindings", {}).values():
                if binding["status"] == "available":
                    pairs.append([binding["entry"]["execution_id"], binding["entry"]["capture_id"]])
            for pair in pairs:
                if pair not in source_contexts:
                    source_contexts.append(pair)
        state = dict(problem=self.problem, preparation_capability=self.preparation_capability,
                     source_submission=str(root.resolve()),
                     source_stage=self.stage + "/target_critic",
                     source_job=read_json(root.parent / "delivery.json")["job"],
                     source_seal_identity=identity(read_json(root.parent / "delivery.json")),
                     problem_identity=self.preparation_capability["problem_identity"],
                     source_identity=self.preparation_capability["source_identity"],
                     critic=self.critic, critic_code=self.critic_code, target=self.target, preparation_version=self.preparation_version, epoch_id=self.epoch,
                     case_ids=[c["case_id"] for c in self.cases],
                     case_plan=self.case_plan, smoke=self.smoke,
                     facts=dict(preparation_contract={k:v for k,v in self.contract.items() if k not in ("local_goals","primary_goal_ids")},
                         final_contract=self.contract,
                         reference_availability={r["id"]:dict(available=sum(c["refs"][r["id"]]["available"] for c in self.cases),
                              case_count=len(self.cases)) for r in self.critic["references"]}),
                     source_files={name:hashlib.sha256(regular_file(root,name).read_bytes()).hexdigest()
                                   for name in ("submit.json","target.json","prepare_inputs.py","critic.json","critic.py","critic_fixtures.jsonl", *(["direction_notes.json"] if (root / "direction_notes.json").exists() else []))},
                     judgments=notes, source_contexts=source_contexts)
        return state

    def run(self):
        used, ended, insufficient = 0, False, False
        while used < self.cap:
            used += 1
            name = f"inner_{used:02d}"
            extra = dict(target=self.target, contract=self.contract, prepare_source=self.prepare,
                         evaluation_description={k:self.critic[k] for k in ("metrics", "parameters")}, current_feedback=self.feedback,
                         problem_state={k:v for k,v in self.problem_state.items() if k not in ("preparation_capability", "source_submission", "critic_code", "critic")}, preparation_version=self.preparation_version,
                         evaluation_version=self.epoch, inner=used, inner_cap=self.cap)
            try:
                self.stage_call("A3", name, extra, lambda root: self.propose(root, used))
            except DeliveryError as exc:
                self.summaries.append(dict(inner=used, error=str(exc)))
            self.score_all()
            publish(self.root / name / "feedback.json",self.feedback)
            top = self.ranked()
            self.champion = top[0] if top else None
            rows = self.result_rows.get(self.champion, [])
            coverage = candidate_summary(rows, self.case_plan)
            ended = coverage["ready"]
            insufficient = coverage["evaluable_cases_ready"] and not coverage["all_fixed_cases_verified"]
            publish(self.root / name / "receipt.json", dict(stage="S07", inner_used=used,
                    epoch_id=self.epoch, top=top, ready=ended, coverage=coverage,
                    new_versions=[v for v,(n,_) in self.versions.items() if n == used],
                    errors=[r for r in self.summaries if r.get("inner") == used and "error" in r]))
            if ended or insufficient:
                break
        publish(self.root / "search_exit.json", dict(stop_reason="READY" if ended else "INSUFFICIENT_EVIDENCE" if insufficient else "MAX_ROUNDS",
                inner_used=used, inner_cap=self.cap, epoch_id=self.epoch, top1=self.champion,
                error=None if self.champion else "NO_VALID_CANDIDATE"))
        return self.final()

    def propose(self, root, inner):
        sub = submission_json(root, "submit.json")
        names = candidate_names(sub.get("candidates"))
        candidate_layout(root, names)
        previous = set(self.versions)
        for order, name in enumerate(names):
            try:
                self.new_tool(root / identifier(name), inner, order)
            except (ValueError, KeyError, TypeError, SyntaxError) as exc:
                self.summaries.append(dict(name=name, inner=inner, error=str(exc)))
        added = set(self.versions) - previous
        if len(added) != 3:
            for version in added:
                del self.versions[version]
            raise DeliveryError("A3 requires exactly three distinct new valid implementations")
        for version in sorted(added, key=self.versions.get):
            n, order = self.versions[version]
            self.summaries.append(dict(selection_name=f"round_{n:02d}_tool_{order+1:02d}",
                                       version=version, inner=n, order=order))
        return sub

    def accept_critic(self, root):
        public_operations={entry["name"] for entry in self.s.manifest["public_api"]}
        critic = critic_config(submission_json(root, "critic.json"),public_operations=public_operations)
        code = regular_file(root, "critic.py").read_text()
        python_entries(code, ("classify_case", "evaluate", "check_effect"))
        binding = package_binding(self.s.root.name, Path(self.preparation_capability["workspace"]) / "inputs/stage_context.json")
        critic = normalize_critic(critic, reference_catalog(), self.q, binding.get("scene_entity_binding"),
                                  public_operations=public_operations)
        refs, checkers = critic["references"], critic["effect_checkers"]
        from .facts import SealedEvidence
        self.cases=[]
        for c in self.preview:
            evidence=SealedEvidence(c['source'])
            self.cases.append(dict(c,refs={r['id']:resolve(r,public_context(c['context']),c['source'],c['capture_id'],'after',evidence=evidence,anchor_context=c['context']) for r in refs}))
        self.critic, self.critic_code = critic, code
        self.contract["local_goals"] = checkers
        self.contract["primary_goal_ids"] = [g["goal_id"] for g in checkers]
        case_ids = [c["case_id"] for c in self.cases]
        from .trusted_checks import receipt_for
        parent = Path(self.preparation_capability["workspace"])
        stage_cfg = read_json(parent.parent / "capability.json")["host_tools"]
        receipt = receipt_for(dict(stage_cfg, preparation_version=self.preparation_version), root)
        plan = receipt["summary"]["case_plan"]
        require([r["case_id"] for r in plan] == case_ids, "checked case plan changed")
        require(all(r["references"][name]["available"] == c["refs"][name]["available"]
                    for r,c in zip(plan,self.cases) for name in c["refs"]), "published/formal reference availability differs")
        self.case_plan = [{k:r[k] for k in ("case_id", "seed", "evaluation_status", "reason")} |
            dict(reference_availability={name:dict(available=ref["available"], reason=ref.get("reason"))
                for name,ref in r["references"].items()}) for r in plan]
        layouts = {c["case_id"]: value_schema(c["inputs"]) for c in self.cases}
        self.smoke = smoke_cases([dict(case_id=c["case_id"], seed=c["seed"], operation=c["context"].get("operation"),
            missing_form=self.case_plan[i]["evaluation_status"]) for i,c in enumerate(self.cases)], layouts)
        epoch = dict(critic=critic, code=code, contract=self.contract, preparation_version=self.preparation_version,
            case_ids=case_ids, case_plan=self.case_plan, smoke=self.smoke,
            fixture_sha256=hashlib.sha256(regular_file(root,"critic_fixtures.jsonl").read_bytes()).hexdigest())
        self.epoch = identity(epoch)
        self.epoch_content = epoch
        return True

    def new_tool(self, root, inner, order):
        code = regular_file(root, "tool.py").read_text()
        available = {**self.tools, **({self.champion: {}} if self.champion else {})}
        aliases = dict(self.choices)
        aliases.update({f"round_{n:02d}_tool_{i+1:02d}": v for v, (n, i) in self.versions.items() if v == self.champion})
        code, deps = tool_dependencies(code, available, aliases)
        card = submission_json(root, "card.json")
        impl = dict(code=code, contract=self.contract, prepare=self.prepare, public_dependencies=deps)
        version = self.s.pool.store_tool(impl, card)
        require(version not in self.s.formal["tools"] and version not in self.versions, "candidate must be a distinct new implementation")
        self.versions[version] = (inner, order)

    @staticmethod
    def public(case):
        return public_case(case)

    def score_all(self):
        store = self.s.shared / "objects"
        for v in self.versions:
            if v in self.result_rows:
                continue
            impl = self.s.pool.artifact(v)["implementation"]
            rows = []
            for c in self.cases:
                key = v, c["case_id"]
                if key not in self.outputs:
                    validate_input(c["inputs"], impl["contract"]["input_schema"])
                    deps = impl["public_dependencies"]
                    bindings = self.s.offline_bindings(deps, c["context"]) if deps else {}
                    self.outputs[key] = self.calls.execute(
                        "tool",
                        impl["code"],
                        dict(inputs=c["inputs"], **bindings),
                        self.s.dependency_files(deps),
                    )
                raw = self.outputs[key]
                row = dict(
                    version=v,
                    epoch_id=self.epoch,
                    case_id=c["case_id"],
                    seed=c["seed"],
                    direction_Q=self.target["Q"],
                    target_entity=c["context"].get("target_entity"),
                    inner=self.versions[v][0],
                    label=None,
                )
                plan = next(r for r in self.case_plan if r["case_id"] == c["case_id"])
                row.update(evaluation_status="error", score=None, ready=None, hard_contract_ok=False,
                           applicability=plan["evaluation_status"])
                if raw["status"] == "ok":
                    row["output"] = raw["output"]
                    try:
                        branch = validate_output(raw["output"], impl["contract"]["output_schema"])
                        row["hard_contract_ok"] = True
                        if plan["evaluation_status"] == "expected_rejection":
                            if branch != "rejection":
                                raise ValueError("expected explicit rejection branch")
                            row.update(evaluation_status="checked", rejection_ok=True)
                        elif plan["evaluation_status"] == "unscorable":
                            row.update(evaluation_status="unscorable", reason=plan["reason"])
                        else:
                            result = self.calls.execute("critic", self.critic_code,
                                dict(inputs=self.public(c), output=raw["output"], references=c["refs"],
                                     parameters=self.critic["parameters"]))
                            value = assessment(result)
                            if value is not None:
                                try:
                                    validate_metrics(value, self.critic["metrics"], output=raw["output"])
                                except ValueError as exc:
                                    result = dict(status="error", error=str(exc))
                                    value = None
                            if value is None:
                                publish(self.root / "invalid_evaluation.json", dict(epoch_id=self.epoch,
                                    version=v, case_id=c["case_id"], error_domain="critic", response=result))
                                raise DeliveryError("critic invalidated the common problem comparison: " + str(result.get("error", "invalid assessment")))
                            row.update(evaluation_status="scored", score=value["score"], measurements=value["measurements"], ready=value["ready"])
                    except DeliveryError:
                        raise
                    except (ValueError, TypeError, KeyError) as exc:
                        row.update(error_domain="candidate", label="error", reason_code="output_contract_error", error=str(exc))
                else:
                    row.update(error_domain="candidate", error=raw.get("error"),
                        reason_code="candidate_execution_error", traceback=raw.get("traceback"), label="error")
                row["result_id"] = identity([self.epoch, v, c["case_id"]])
                record = dict(row, inputs_ref=self.case_record(c)["inputs_ref"])
                for field in ("output", "measurements", "error", "traceback"):
                    if field in record:
                        record[field + "_ref"] = evidence_ref(store, record.pop(field))
                self.result_records[row["result_id"]] = record
                link_object(store, self.root / "measurements" / self.epoch / (row["result_id"] + ".json"), encode(record))
                rows.append(row)
            self.result_rows[v] = rows
        valid = self.ranked()
        ref = min(valid, key=self.versions.get) if valid else None
        baseline = {r["case_id"]: r["score"] for r in self.result_rows.get(ref, []) if r.get("evaluation_status") == "scored"}
        diagnostics = {}
        for rows in self.result_rows.values():
            for r in rows:
                if r["case_id"] in baseline and r.get("evaluation_status") == "scored":
                    diff = quantize(r["score"]) - quantize(baseline[r["case_id"]])
                    r["label"] = "improve" if diff > 0 else "regress" if diff < 0 else "tie"
                rid = r["result_id"]
                record = dict(self.result_records[rid], label=r["label"])
                src = store_object(store, encode(record))
                if ref or r.get("error"):
                    link_object(store, self.s.shared / "results" / (rid + ".json"), src)
                diagnostics[rid] = {k: r[k] for k in ("result_id", "case_id", "version", "label", "score", "error_domain", "evaluation_status", "reason", "ready", "rejection_ok", "hard_contract_ok") if k in r}
                for field in ("measurements", "output", "error", "traceback"):
                    if field in r and len(encode(r[field])) <= 8000:
                        diagnostics[rid][field] = r[field]
                diagnostics[rid].update(file=f"diagnostics/{rid}.json", sha256=src.name)
        details = []
        counts, groups = Counter(), defaultdict(Counter)
        all_rows = [r for rows in self.result_rows.values() for r in rows]
        rng = rng_for(self.s.seed, self.stage, self.epoch, len(self.summaries))
        for n in sorted({r["inner"] for r in all_rows}, reverse=True):
            details.extend(
                sample(
                    [r for r in all_rows if r["inner"] == n],
                    12 - len(details),
                    LABELS,
                    lambda r: r["label"],
                    lambda r: r["version"],
                    lambda r: r["case_id"],
                    rng,
                    counts,
                    groups,
                )
            )
        detailed_ids = {r["result_id"] for r in details}
        errors = [r for r in all_rows if "error" in r and r["result_id"] not in detailed_ids]
        top3 = []
        for v in valid[:1]:
            scores = [
                {k: r[k] for k in ("case_id", "score", "error_domain", "evaluation_status", "reason", "ready", "rejection_ok", "hard_contract_ok") if k in r}
                | {k: value for k, value in self.result_records[r["result_id"]].items() if k == "measurements_ref"}
                for r in self.result_rows[v]
            ]
            top3.append(dict(version=v, code_ref=evidence_ref(store, self.s.pool.artifact(v)["implementation"]["code"], "py"),
                             rows_ref=evidence_ref(store, scores)))
        self.feedback = dict(
            epoch_id=self.epoch,
            candidate_summaries=[dict(version=v, inner=self.versions[v][0], order=self.versions[v][1],
                selection_name=f"round_{self.versions[v][0]:02d}_tool_{self.versions[v][1]+1:02d}",
                champion=v == (valid[0] if valid else None),
                metrics=metric_statistics(rows,self.case_plan,self.critic["metrics"]), **candidate_summary(rows, self.case_plan))
                for v, rows in sorted(self.result_rows.items(), key=lambda item:self.versions[item[0]])],
            delivery_attempts=[r for r in self.summaries if "error" in r],
            top3=top3,
            diagnostics=[diagnostics[r["result_id"]] for r in details],
            errors=[diagnostics[r["result_id"]] for r in errors[:12-len(details)]],
            U_ref=ref,
            diagnostic_reference="U_ref compares this problem's new candidates only; no original-method or task-success baseline is implied.",
        )

    def ranked(self):
        summaries = {v:candidate_summary(rows, self.case_plan) for v,rows in self.result_rows.items()}
        valid = [v for v in summaries if summaries[v]["eligible"]]
        return sorted(valid, key=lambda v: (-summaries[v]["score_q"], v != self.champion, v))

    def final(self):
        result = {}
        for v in self.ranked()[:1]:
            rows = self.result_rows[v]
            final = dict(
                version=v,
                epoch_id=self.epoch,
                score_q=candidate_summary(rows, self.case_plan)["score_q"],
                coverage=candidate_summary(rows, self.case_plan),
                rows=[
                    {k: r[k] for k in ("result_id", "case_id", "direction_Q", "label", "version", "epoch_id", "score", "error_domain", "evaluation_status", "reason", "ready", "rejection_ok", "hard_contract_ok") if k in r}
                    for r in rows
                ],
            )
            final.update(
                valid_case_count=sum(r["evaluation_status"] == "scored" for r in rows),
                case_count=len(rows),
                seed_count=len({r["seed"] for r in rows}),
                comparison_ref=self.feedback["U_ref"],
            )
            key = identity(final)
            publish(self.s.shared / "evaluations" / (key + ".json"), final)
            result[v] = dict(
                version=v,
                problem_id=self.problem["id"], Q=self.q, use_plan=self.problem["use_plan"],
                selection_name=f"trial_w{self.s.outer:02d}_{self.problem['id']}",
                evaluation=key,
                epoch_id=self.epoch,
                checkers=self.critic["effect_checkers"],
                reference_profiles=self.critic["references"],
                ranking=dict(rank=len(result)+1, score_q=final["score_q"],
                             valid_case_count=final["valid_case_count"], case_count=final["case_count"], coverage=final["coverage"]),
            )
        return result


class Analysis:
    """A1 discovers goals using only its issued public execution packet."""
    def __init__(self, svc, outer, packet, materials, contexts, tools):
        self.s, self.outer = svc, outer
        self.packet, self.materials, self.contexts, self.tools = packet, materials, contexts, tools
        self.stage = f"outer_{outer:02d}/analysis"

    def capability(self):
        cfg = self.s.stage_capability(self.stage, "A1")
        from .context_index import subset_contexts
        subset = subset_contexts(self.contexts,
            [r["execution_id"] for r in self.packet["record_binding"]["records"].values()],
            self.s.root / f"outer_{self.outer:02d}/context-index/subsets")
        cfg.update(source_index=str(subset.path), source_identity=subset.digest)
        return cfg

    def accept(self, root):
        from .packet_reader import Reader
        manifest = submission_json(root, "problems.json")
        rows, summary = analysis_manifest(manifest, self.stage)
        reader = Reader(Path(self.capability()["workspace"]) / "inputs", capability=self.capability())
        binding, packet, prefix = reader.record_manifest()
        anchors = {}
        for problem in rows:
            resolved = []
            for ref in problem["evidence_refs"]:
                require(ref.startswith("global:T"), "A1 evidence must reference an issued global trace or fragment")
                value = reader.record_value(ref, binding, packet, prefix)
                fragments = [value["fragment"]] if "fragment" in value else value["fragments"]
                resolved.append(dict(source_ref=ref, execution_id=value["execution"]["execution_id"],
                    fragment_id=ref.split(":")[2] if len(ref.split(":"))==3 else None,
                    invocation_ids=sorted({c["invocation_id"] for f in fragments for c in f["calls"]}),
                    capture_ids=sorted({c["capture_id"] for f in fragments for c in f["public_observations"]})))
            anchors[problem["id"]] = resolved
        return dict(problems=rows, anchors=anchors, summary=summary,
            source_packet=self.packet["record_binding"]["packet_id"])

    def run(self):
        return self.s.stages.run(self.stage, "A1", self.packet, self.materials,
            accept=self.accept, host_tools=self.capability())
