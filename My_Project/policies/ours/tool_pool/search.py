"""Independent direction search with a fixed critic and the allocated round cap."""
from collections import Counter, defaultdict
from math import isfinite
from pathlib import Path

from .agent import DeliveryError, identifier, regular_file, submission_json
from .builder import tool_dependencies
from .delivery import critic_config, python_entries
from .reference_bindings import package_binding, reference_catalog, resolve
from .records import LABELS, aggregate, quantize, rng_for, sample
from .storage import encode, identity, publish, read_json
from .views import evidence_ref, link_object, mount_ref, mount_result, snapshot, store_object


def require(ok, reason):
    if not ok:
        raise DeliveryError(reason)


def assessment(result):
    value = result.get("assessment")
    if not isinstance(value, dict) or result["status"] != "ok":
        return None
    score = value.get("score")
    if type(score) not in (int, float) or (isinstance(score, float) and not isfinite(score)):
        return None
    return value


class Direction:
    def __init__(self, svc, outer, q, cap, packet, material, contexts, tools):
        self.s, self.q, self.cap = svc, q, cap
        self.packet, self.material, self.contexts, self.tools = packet, material, contexts, tools
        self.choices = {t["selection_name"]: v for v, t in packet.get("formal_tools", {}).items()
                        if "selection_name" in t}
        self.role = "A1"
        self.stage = f"outer_{outer:02d}/{q}"
        self.root = svc.root / self.stage
        self.versions, self.outputs, self.result_rows, self.result_records = {}, {}, {}, {}
        self.summaries, self.case_records = [], {}
        self.preview, self.cases, self.feedback = [], [], None

    def case_record(self, case):
        key = case["case_id"]
        if key not in self.case_records:
            store = self.s.shared / "objects"
            row = {k: v for k, v in case.items() if k not in ("inputs", "context", "source", "refs")}
            row["inputs_ref"] = evidence_ref(store, case["inputs"])
            row["context_ref"] = evidence_ref(store, case["context"])
            self.case_records[key] = row
        return self.case_records[key]

    def stage_call(self, role, name, extra, accept):
        self.role = role
        files = dict(self.material)
        store = self.s.shared / "objects"
        for field in ("prepare_source", "critic_code"):
            if field in extra:
                ref = evidence_ref(store, extra.pop(field), "py")
                extra[field + "_ref"] = ref
                mount_ref(store, files, ref)
        if role in ("A2", "A3"):
            field = "preview" if role == "A2" else "cases"
            cases = self.preview if field == "preview" else self.cases
            index = []
            for n, c in enumerate(cases, 1):
                ref = f"{field}/case_{n:02d}.json"
                record = self.case_record(c)
                if c.get("refs") is not None:
                    references = {}
                    for key, value in c["refs"].items():
                        references[key] = {k: v for k, v in value.items() if k != "asset_files"}
                        files.update({"dependencies/" + name: Path(path)
                                      for name, path in value.get("asset_files", {}).items()})
                    record = dict(record, references_ref=evidence_ref(store, references))
                    mount_ref(store, files, record["references_ref"])
                snapshot_files = snapshot(c["source"], c["capture_id"], c["execution_id"])
                facts_file = f"snapshots/{c['execution_id']}/{c['capture_id']}/facts.json"
                record = dict(record, snapshot_file=facts_file if facts_file in snapshot_files else None)
                files[ref] = encode(record)
                for key in ("inputs_ref", "context_ref"):
                    mount_ref(store, files, record[key])
                files.update(snapshot_files)
                index.append(dict(case_id=c["case_id"], case_ref=f"case_{n:02d}", file=ref))
            extra[field] = index
        if role == "A3":
            previous = {}
            for version, (inner, order) in self.versions.items():
                impl = self.s.pool.artifact(version)["implementation"]
                alias = f"round_{inner:02d}_tool_{order+1:02d}"
                files[f"dependencies/tool_{alias}.py"] = impl["code"].encode()
                files.update({"dependencies/" + key: value.encode()
                              for key, value in self.s.dependency_files(impl["public_dependencies"]).items()})
                previous[alias] = dict(module=f"tool_{alias}", file=f"dependencies/tool_{alias}.py")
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
        packet = dict(self.packet, inner_cap=self.cap, primary_Q=self.q, direction_id=self.stage) | extra
        return self.s.stages.run(self.stage + "/" + name, role, packet, files, accept=accept)

    def accept_target(self, root):
        target = submission_json(root, "target.json")
        if target.get("defer"):
            publish(self.root / "search_exit.json", dict(stop_reason="DEFER", reason=target.get("reason", ""), inner_used=0))
            return False
        require(isinstance(target.get("objective"), str), "target.json needs an objective")
        self.target = dict(target, target_id=identity([self.stage, target]), primary_Q=self.q, Q=[self.q])
        self.contract = dict(primary_Q=self.q, Q=[self.q], objective=target["objective"],
                             input_description=target.get("input_description", ""),
                             output_description=target.get("output_description", ""),
                             local_goals=[], primary_goal_ids=[])
        self.prepare = regular_file(root, "prepare_inputs.py").read_text()
        self.preview = self.make_preview()
        publish(self.root / "preview_receipt.json", dict(stage="S03", cases=len(self.preview), seeds=sorted({c["seed"] for c in self.preview})))
        return True

    def run(self):
        if not self.stage_call("A1", "target", {}, self.accept_target):
            return {}
        if not self.preview:
            publish(self.root / "search_exit.json", dict(stop_reason="NO_COMPATIBLE_INPUT", inner_used=0))
            return {}
        extra = dict(target=self.target, contract=self.contract, prepare_source=self.prepare,
                     reference_profiles=reference_catalog())
        extra.update(package_binding(self.s.root.name, self.s.root / "stages" / self.stage / "critic/workspace/inputs/stage_context.json"))
        self.stage_call("A2", "critic", extra, self.accept_critic)
        used, ended = 0, False
        while used < self.cap:
            used += 1
            name = f"inner_{used:02d}"
            extra = dict(target=self.target, contract=self.contract, prepare_source=self.prepare,
                         critic=self.critic, critic_code=self.critic_code, current_feedback=self.feedback,
                         inner=used, inner_cap=self.cap)
            try:
                self.stage_call("A3", name, extra, lambda root: self.propose(root, used))
            except DeliveryError as exc:
                self.summaries.append(dict(inner=used, error=str(exc)))
            self.score_all()
            top = self.ranked()
            rows = self.result_rows.get(top[0], []) if top else []
            ended = bool(rows and len(rows) == len(self.cases) and all(r.get("ready") is True for r in rows))
            publish(self.root / name / "receipt.json", dict(stage="S07", inner_used=used,
                    epoch_id=self.epoch, top=top, ready=ended))
            if ended:
                break
        publish(self.root / "search_exit.json", dict(stop_reason="READY" if ended else "MAX_ROUNDS",
                inner_used=used, inner_cap=self.cap, epoch_id=self.epoch))
        return self.final()

    def propose(self, root, inner):
        sub = submission_json(root, "submit.json")
        names = sub["candidates"]
        require(isinstance(names, list) and len(names) <= 5, "submit.json candidates lists up to five folders")
        for order, name in enumerate(names):
            try:
                self.new_tool(root / identifier(name), inner, order)
            except (ValueError, KeyError, TypeError, SyntaxError) as exc:
                self.summaries.append(dict(name=name, inner=inner, error=str(exc)))
        return sub

    def accept_critic(self, root):
        critic = critic_config(submission_json(root, "critic.json"))
        code = regular_file(root, "critic.py").read_text()
        python_entries(code, ("evaluate", "check_effect"))
        catalog = reference_catalog()
        refs = []
        for spec in critic.get("references", []):
            profile = catalog[spec["profile"]]
            refs.append(dict(spec, id=spec.get("name", spec["profile"]),
                             semantic=profile["semantic"], frame=profile["frame"],
                             unit=profile["unit"] or spec.get("unit")))
        checkers = []
        for index, entry in enumerate(critic.get("effects") or [{}], 1):
            spec = dict(entry)
            goal_id = spec.get("name", f"goal_{index}")
            checkers.append(dict(spec, goal_id=goal_id, checker_id=goal_id, Q=self.q,
                goal_kind=spec.get("kind", "output_quality"),
                checkpoint=spec.get("checkpoint", "subject_output_available"),
                subject_role=spec.get("subject_role", "output"),
                target_binding=spec.get("target_binding", "context.target_entity"),
                reference_ids=spec.get("references", [r["id"] for r in refs])))
        critic = dict(critic, references=refs, effect_checkers=checkers, parameters=critic.get("parameters", {}))
        binding = package_binding(self.s.root.name, self.s.root / "stages" / self.stage / "critic/workspace/inputs/stage_context.json")
        for spec in refs:
            if "scene_entity_binding" in binding:
                spec["scene_entity_binding"] = binding["scene_entity_binding"]
        self.cases = [dict(c, refs={r["id"]: resolve(r, c["context"], c["source"], c["capture_id"], "after") for r in refs})
                      for c in self.preview]
        self.critic, self.critic_code = critic, code
        self.contract["local_goals"] = checkers
        self.contract["primary_goal_ids"] = [g["goal_id"] for g in checkers]
        self.epoch = identity([self.s.root.name, self.stage, code, critic, self.contract])
        publish(self.s.shared / "epochs" / (self.epoch + ".json"), dict(critic=critic, code=code,
                contract=self.contract))
        publish(self.root / "critic/frozen_cases.json", dict(stage="S05", epoch_id=self.epoch,
                cases=[self.case_record(c) for c in self.cases]))
        return True

    def new_tool(self, root, inner, order):
        code = regular_file(root, "tool.py").read_text()
        available = {**self.tools, **{v: {} for v in self.versions}}
        aliases = dict(self.choices)
        aliases.update({f"round_{n:02d}_tool_{i+1:02d}": v for v, (n, i) in self.versions.items()})
        code, deps = tool_dependencies(code, available, aliases)
        card = submission_json(root, "card.json")
        impl = dict(code=code, contract=self.contract, prepare=self.prepare, public_dependencies=deps)
        version = self.s.pool.store_tool(impl, card)
        if version in self.s.formal["tools"] or version in self.versions:
            return
        self.versions[version] = (inner, order)
        self.summaries.append(dict(selection_name=f"round_{inner:02d}_tool_{order+1:02d}",
                                   version=version, inner=inner, order=order))

    def make_preview(self):
        rows = defaultdict(list)
        operations = self.target.get("context_operations", [])
        require(isinstance(operations, list) and all(isinstance(x, str) for x in operations), "invalid context_operations")
        api_names = {}
        for tool_id, entry in self.tools.items():
            if entry.get("locked"):
                qualified_name = tool_id.partition("@")[0]
                name = qualified_name.rsplit(".", 1)[-1]
                api_names.update({tool_id: name, qualified_name: name})
        operations = {api_names.get(op, op) for op in operations}
        exclusions = []
        errors = []
        for c in self.contexts:
            if operations and c["context"].get("operation") not in operations:
                continue
            response = self.s.calls.execute(
                "prepare", self.prepare, {"inputs": c["context"]}
            )
            if response["status"] != "ok":
                detail = dict(execution_id=c["execution_id"], capture_id=c["capture_id"],
                              status=response["status"], reason=response.get("error", "prepare_inputs failed"))
                exclusions.append(detail)
                if response["status"] != "input_unavailable":
                    errors.append(detail)
                continue
            case = dict(
                seed=c["seed"],
                canonical_seed_id=c["seed"],
                source_context_ref=[c["execution_id"], c["capture_id"]],
                execution_id=c["execution_id"],
                capture_id=c["capture_id"],
                context=c["context"],
                inputs=response["output"],
            )
            case_id = identity([self.prepare, self.contract, c["execution_id"], c["capture_id"], response["output"]])
            rows[c["seed"]].append(
                dict(case, case_id=case_id, source=c["source"], outcome=c["outcome"], program=c["program"])
            )
        for detail in exclusions:
            publish(self.root / "preview_exclusions" / (identity(detail) + ".json"), detail)
        if errors and not rows:
            first = errors[0]
            raise DeliveryError(f"prepare_inputs produced no valid input; {first['capture_id']}: {first['reason']}")
        selected = []
        for seed, group in sorted(rows.items()):
            selected.extend(
                sample(
                    {r["case_id"]: r for r in group}.values(),
                    4,
                    ("success", "failure"),
                    lambda r: r["outcome"],
                    lambda r: r["program"],
                    lambda r: r["case_id"],
                    rng_for(self.s.seed, self.stage, seed),
                )
            )
        return selected

    @staticmethod
    def public(case):
        return {k: v for k, v in case.items() if k not in ("source", "refs")}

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
                    deps = impl["public_dependencies"]
                    bindings = self.s.offline_bindings(deps, c["context"]) if deps else {}
                    self.outputs[key] = self.s.calls.execute(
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
                if raw["status"] == "ok":
                    row["output"] = raw["output"]
                    result = self.s.calls.execute(
                        "critic",
                        self.critic_code,
                        dict(
                            inputs=self.public(c),
                            output=raw["output"],
                            references=c["refs"],
                            parameters=self.critic["parameters"],
                        ),
                    )
                    value = assessment(result)
                    if value is not None:
                        row.update(score=value["score"], measurements=value.get("measurements", {}), ready=value.get("ready", False))
                    else:
                        row.update(
                            error_domain="critic",
                            label="error",
                            error=result.get("error", "invalid score"),
                            traceback=result.get("traceback"),
                        )
                else:
                    row.update(
                        error_domain="import" if raw["status"] == "import_error" else "tool",
                        error=raw.get("error"),
                        traceback=raw.get("traceback"),
                        label="error",
                    )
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
        baseline = {r["case_id"]: r["score"] for r in self.result_rows.get(ref, []) if "score" in r}
        diagnostics = {}
        for rows in self.result_rows.values():
            for r in rows:
                if r["case_id"] in baseline and "score" in r:
                    diff = quantize(r["score"]) - quantize(baseline[r["case_id"]])
                    r["label"] = "improve" if diff > 0 else "regress" if diff < 0 else "tie"
                rid = r["result_id"]
                record = dict(self.result_records[rid], label=r["label"])
                src = store_object(store, encode(record))
                if ref or r.get("error"):
                    link_object(store, self.s.shared / "results" / (rid + ".json"), src)
                diagnostics[rid] = {k: r[k] for k in ("result_id", "case_id", "version", "label", "score", "error_domain") if k in r}
                diagnostics[rid].update(file=f"diagnostics/{rid}.json", sha256=src.name)
        details = []
        counts, groups = Counter(), defaultdict(Counter)
        all_rows = [r for rows in self.result_rows.values() for r in rows]
        rng = rng_for(self.s.seed, self.stage, self.epoch, len(self.summaries))
        for n in sorted({r["inner"] for r in all_rows}, reverse=True):
            details.extend(
                sample(
                    [r for r in all_rows if r["inner"] == n],
                    108 - len(details),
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
        for v in valid[:3]:
            scores = [
                {k: r[k] for k in ("case_id", "score", "error_domain") if k in r}
                | {k: value for k, value in self.result_records[r["result_id"]].items() if k == "measurements_ref"}
                for r in self.result_rows[v]
            ]
            top3.append(dict(version=v, code_ref=evidence_ref(store, self.s.pool.artifact(v)["implementation"]["code"], "py"),
                             rows_ref=evidence_ref(store, scores)))
        self.feedback = dict(
            candidate_summaries=self.summaries,
            top3=top3,
            diagnostics=[diagnostics[r["result_id"]] for r in details],
            errors=[diagnostics[r["result_id"]] for r in errors[:108-len(details)]],
            U_ref=ref,
        )

    def ranked(self):
        valid = [
            v
            for v, rows in self.result_rows.items()
            if any("score" in r for r in rows)
        ]
        return sorted(valid, key=lambda v: (-aggregate(self.result_rows[v]),
                                            -sum("score" in r for r in self.result_rows[v]), v))

    def final(self):
        result = {}
        for v in self.ranked()[:3]:
            rows = self.result_rows[v]
            final = dict(
                version=v,
                epoch_id=self.epoch,
                score_q=aggregate(rows),
                rows=[
                    {k: r[k] for k in ("result_id", "case_id", "direction_Q", "label", "version", "epoch_id", "score", "error_domain") if k in r}
                    for r in rows
                ],
            )
            final.update(
                valid_case_count=sum("score" in r for r in rows),
                case_count=len(rows),
                seed_count=len({r["seed"] for r in rows}),
                comparison_ref=self.feedback["U_ref"],
            )
            key = identity(final)
            publish(self.s.shared / "evaluations" / (key + ".json"), final)
            result[v] = dict(
                version=v,
                evaluation=key,
                epoch_id=self.epoch,
                checkers=self.critic["effect_checkers"],
                reference_profiles=self.critic["references"],
                ranking=dict(rank=len(result)+1, score_q=final["score_q"],
                             valid_case_count=final["valid_case_count"], case_count=final["case_count"]),
            )
        return result
