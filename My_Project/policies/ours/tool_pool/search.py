"""One direction from target definition through same-epoch historical Top3."""

from collections import Counter, defaultdict
from math import isfinite

from .agent import DeliveryError, identifier, regular_file, submission_json
from .builder import NUMERIC, source_check
from .config import DIRECTIONS
from .facts import PROFILES, resolve
from .pool import check_card
from .records import LABELS, aggregate, quantize, rng_for, sample
from .storage import identity, publish, read_json


GOAL_KINDS = ("output_quality", "execution_effect")


class CriticDeferred(DeliveryError):
    """No initial or revised evaluator can be frozen for this direction."""


def require(ok, reason):
    if not ok:
        raise DeliveryError(reason)


def assessment(result, critic):
    value = result.get("assessment", {})
    if not isinstance(value, dict):
        return None
    score = value.get("score")
    if (
        result["status"] != "ok"
        or type(score) not in (int, float)
        or not 0 <= score <= 1
        or not isfinite(score)
        or not isinstance(value.get("measurements"), dict)
        or any(m["id"] not in value["measurements"] for m in critic["measurements"])
    ):
        return None
    return value


def ready(rows, critic, coverage, thresholds):
    spec = critic["readiness"]
    if spec["mode"] == "unavailable" or not rows:
        return False
    profile = coverage.get(spec.get("coverage_profile_ref"))
    if not profile:
        return False
    seeds = Counter(r["seed"] for r in rows)
    if any(seeds[s] < profile["min_cases_per_required_seed"] for s in profile["required_seed_ids"]):
        return False
    if set(profile.get("required_target_ids", [])) - {r.get("target_entity") for r in rows}:
        return False
    import operator

    ops = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge,
           "==": operator.eq, "in": lambda x, v: x in v}

    def check(p, r):
        if "any" in p:
            return any(check(child, r) for child in p["any"])
        x = r["measurements"].get(p["measurement"])
        ref = thresholds.get(p["threshold_ref"])
        if x is None or ref is None or p["operator"] not in ops:
            return False
        try:
            return ops[p["operator"]](x, ref["value"])
        except TypeError:
            # A malformed agent measurement cannot satisfy its declared predicate.
            return False

    return bool(spec.get("all")) and all(check(p, r) for r in rows for p in spec["all"])


class Direction:
    def __init__(self, svc, outer, q, cap, packet, material, contexts, tools):
        self.s, self.q, self.cap, self.packet, self.material, self.tools = (
            svc,
            q,
            cap,
            packet,
            material,
            tools,
        )
        self.choices = {t["selection_name"]: v for v, t in packet.get("formal_tools", {}).items() if "selection_name" in t}
        self.contexts = contexts
        self.role = "A1"
        self.stage = f"outer_{outer:02d}/{q}"
        self.root = svc.root / self.stage
        self.versions = {}
        self.epoch = None
        self.outputs = {}
        self.feedback = None
        self.result_rows = {}
        self.summaries = []

    def stage_call(self, role, name, extra):
        from .views import snapshot
        from .storage import encode

        self.role = role
        files = dict(self.material)
        for field in ("cases", "preview"):
            if field not in extra:
                continue
            cases = self.preview if field == "preview" else self.cases
            index = []
            for n, c in enumerate(cases, 1):
                ref = f"{field}/case_{n:02d}.json"
                files[ref] = encode(self.public(c))
                files.update(snapshot(c["source"], c["capture_id"], c["execution_id"]))
                index.append(dict(case_id=c["case_id"], case_ref=f"case_{n:02d}", file=ref))
            extra[field] = index
        return self.s.stages.run(self.stage + "/" + name, role, self.packet | extra, files)

    def run(self):
        root = self.stage_call("A1", "target", {"inner_cap": self.cap, "direction_id": self.stage, "primary_Q": self.q})
        target = submission_json(root, "target.json")
        dispositions = target.get("maintenance_request_dispositions", [])
        pending = {x["request_id"]: x for x in self.packet.get("pending_requests", [])}
        require(
            all(
                d["request_id"] in pending and d["status"] in ("deferred_for_task", "rejected", "adopted")
                for d in dispositions
            ),
            "unknown maintenance request disposition",
        )
        publish(self.root / "request_dispositions.json", dispositions)
        if target["action"] == "defer":
            require(isinstance(target.get("reason"), str) and target["reason"].strip(), "target defer requires a reason")
            publish(self.root / "search_exit.json", dict(stop_reason="DEFER", reason=target["reason"], inner_used=0))
            return {}
        require(
            target["direction_id"] == self.stage
            and target["action"] == "define"
            and target["primary_Q"] == self.q
            and self.q in target["Q"]
            and set(target["Q"]) <= set(DIRECTIONS),
            "target direction",
        )
        goals = target["local_goals"]
        ids = {g["goal_id"] for g in goals}
        require(
            len(ids) == len(goals) and target["primary_goal_ids"] and set(target["primary_goal_ids"]) <= ids,
            "invalid primary goals",
        )
        require(isinstance(target["consumer_contract"], dict), "consumer_contract must be an object")
        native_events = {"after_" + v.partition("@")[0].rsplit(".", 1)[-1]
                         for v, entry in self.tools.items() if entry.get("locked")}
        for g in goals:
            require(g["Q"] in target["Q"], f'{g["goal_id"]}: Q is outside the target directions')
            require(g.get("goal_kind") in GOAL_KINDS,
                    f'{g["goal_id"]}: goal_kind={g.get("goal_kind")!r}; choose one of {GOAL_KINDS}')
            require(isinstance(g.get("target_binding"), str) and g["target_binding"].startswith("context.")
                    and g["target_binding"][8:].isidentifier(),
                    f'{g["goal_id"]}: target_binding must name one public context field, e.g. context.target_entity')
            checkpoints = {"subject_output_available"} if g["goal_kind"] == "output_quality" else native_events | {"consumer_completed"}
            require(isinstance(g.get("checkpoint"), str) and g["checkpoint"] in checkpoints,
                    f'{g["goal_id"]}: checkpoint must match the goal kind and a registered event')
            roles = g.get("subject_roles", [g.get("subject_role")])
            require(isinstance(roles, list) and roles and all(isinstance(role, str) and role.strip() for role in roles),
                    f'{g["goal_id"]}: missing subject role')
        target["public_dependencies"] = [self.choices.get(v, v) for v in target["public_dependencies"]]
        require(set(target["public_dependencies"]) <= self.tools.keys(), "undeclared dependency")
        target["source_tool_version_ids"] = [self.choices.get(v, v) for v in target.get("source_tool_version_ids", [])]
        request_sources = {v for request in pending.values() for v in request.get("parent_tool_version_ids", [])}
        require(set(target["source_tool_version_ids"]) <= self.tools.keys() | request_sources, "target source outside supplied stage")
        self.target = target
        self.contract = {
            k: target[k]
            for k in (
                "primary_Q",
                "Q",
                "tool_key",
                "objective",
                "local_goals",
                "primary_goal_ids",
                "consumer_contract",
            )
        }
        for k in ("input_schema", "output_schema"):
            self.contract[k] = submission_json(root, target[k], require_object=False)
        self.prepare = regular_file(root, "prepare_inputs.py").read_text()
        source_check(self.prepare, NUMERIC | {"ours_public_api"})
        require(target.get("fixtures"), "missing public fixture")
        for name in target["fixtures"]:
            fixture = submission_json(root, name, require_object=False)
            schema = self.contract["input_schema"]
            check = self.s.calls.execute("fixture", "", {"inputs": fixture, "schema": schema})
            if check["status"] != "ok" and isinstance(fixture, dict) and "inputs" in fixture:
                check = self.s.calls.execute("fixture", "", {"inputs": fixture["inputs"], "schema": schema})
            require(check["status"] == "ok", "invalid public fixture")
        self.preview = self.make_preview()
        if not self.preview:
            publish(self.root / "search_exit.json", dict(stop_reason="NO_COMPATIBLE_INPUT", inner_used=0))
            return {}
        try:
            self.configure_critic("critic", None)
        except CriticDeferred as exc:
            publish(self.root / "search_exit.json", dict(stop_reason="CRITIC_DEFER", reason=str(exc), inner_used=0))
            return {}
        used = 0
        ended = False
        rejection = None
        while used < self.cap:
            inner = used + 1
            key = f"inner_{inner:02d}"
            try:
                extra = self.a3_packet(inner, used > 0 and self.feedback is not None)
                if rejection:
                    extra["previous_delivery_error"] = rejection
                root = self.stage_call("A3", key, extra)
                submission = submission_json(root, "submit.json")
                if submission["action"] == "request_critic_revision":
                    visible = {
                        r["result_id"]
                        for r in (self.feedback or {}).get("diagnostics", []) + (self.feedback or {}).get("errors", [])
                    } | {c["case_id"] for c in self.cases}
                    named = {f"case_{n:02d}": c["case_id"] for n,c in enumerate(self.cases, 1)}
                    for field in ("diagnostics", "errors"):
                        named.update({f"{field}_{n:02d}": row["result_id"] for n,row in enumerate((self.feedback or {}).get(field, []), 1)})
                    submission["evidence_ids"] = [named.get(v, v) for v in submission["evidence_ids"]]
                    require(
                        extra["allow_revision_request"]
                        and submission["reason"]
                        and submission["evidence_ids"]
                        and set(submission["evidence_ids"]) <= visible,
                        "critic revision outside continued round",
                    )
                    try:
                        self.configure_critic(key + "_critic", submission)
                    except CriticDeferred as exc:
                        publish(self.root / "search_exit.json",
                                dict(stop_reason="CRITIC_DEFER", reason=str(exc), inner_used=used))
                        return {}
                    except (DeliveryError, KeyError, TypeError, ValueError, SyntaxError) as exc:
                        publish(
                            self.root / key / "invalid_critic_revision.json",
                            {"reason": str(exc), "inner_used": used},
                        )
                        publish(self.root / "search_exit.json",
                                dict(stop_reason="CRITIC_REVISION_FAILED", inner_used=used, reason=str(exc)))
                        return {}
                    self.score_all()
                    root = self.stage_call("A3", key + "_revised", self.a3_packet(inner, False))
                    submission = submission_json(root, "submit.json")
                require(
                    isinstance(submission, dict)
                    and submission.get("target_id") == self.target["target_id"] and submission["action"] == "propose",
                    "invalid A3 action",
                )
                names = submission["candidates"]
                require(isinstance(names, list) and len(set(names)) == len(names) <= 5, "candidate count")
            except (DeliveryError, KeyError, TypeError, ValueError, SyntaxError) as exc:
                rejection = str(exc)
                used = inner
                publish(self.root / key / "invalid_proposal.json", {"reason": rejection, "inner_used": used})
                publish(self.root / key / "receipt.json",
                        dict(inner_used=used, epoch_id=self.epoch, top=self.ranked(), ready=False, status="invalid_delivery"))
                continue
            rejection = None
            for order, name in enumerate(names):
                try:
                    self.new_tool(root / identifier(name), inner, order)
                except (DeliveryError, KeyError, TypeError, ValueError, SyntaxError) as exc:
                    self.summaries.append(dict(name=name, inner=inner, error=str(exc)))
            self.score_all()
            used = inner
            top = self.ranked()
            ended = bool(top and ready(self.result_rows[top[0]], self.critic, self.s.coverage, self.s.thresholds))
            publish(self.root / key / "feedback.json", self.feedback)
            publish(
                self.root / key / "receipt.json",
                dict(inner_used=used, epoch_id=self.epoch, top=top, ready=ended),
            )
            if ended:
                break
        publish(
            self.root / "search_exit.json",
            dict(
                stop_reason="READY" if ended else "MAX_ROUNDS", epoch_id=self.epoch, inner_used=used, inner_cap=self.cap
            ),
        )
        return self.final()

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
        for c in self.contexts:
            if operations and c["context"].get("operation") not in operations:
                continue
            response = self.s.calls.execute(
                "prepare", self.prepare, {"inputs": c["context"], "schema": self.contract["input_schema"]}
            )
            if response["status"] == "input_unavailable":
                publish(
                    self.root / "preview_exclusions" / (identity([c["execution_id"], c["capture_id"]]) + ".json"),
                    dict(execution_id=c["execution_id"], capture_id=c["capture_id"], reason=response["error"]),
                )
                continue
            require(response["status"] == "ok", "invalid prepare_inputs: " + str(response.get("error")))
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

    def configure_critic(self, name, request):
        extra = {
            "target": self.target,
            "contract": self.contract,
            "prepare_source": self.prepare,
            "preview": [self.public(c) for c in self.preview],
            "reference_profiles": PROFILES,
            "coverage_profiles": self.s.coverage,
            "thresholds": self.s.thresholds,
        }
        if request:
            extra.update(
                request=request,
                previous_critic=self.critic,
                previous_code=self.critic_code,
                diagnostics={
                    k: [r for r in self.feedback[k] if r["result_id"] in request["evidence_ids"]]
                    for k in ("diagnostics", "errors")
                },
            )
        directory = self.stage_call("A2", name, extra)
        critic = submission_json(directory, "critic.json")
        if critic["action"] == "defer":
            require(isinstance(critic.get("reason"), str) and critic["reason"].strip(), "critic defer requires a reason")
            raise CriticDeferred(critic["reason"])
        require(
            critic["action"] == "ready" and critic["target_id"] == self.target["target_id"],
            "critic deferred or invalid",
        )
        code = regular_file(directory, "critic.py").read_text()
        source_check(code, NUMERIC | {"ours_critic_api"})
        goals = {g["goal_id"]: g for g in self.contract["local_goals"]}
        for field in ("references", "effect_checkers", "measurements", "calibration_pairs"):
            require(isinstance(critic.get(field), list) and all(isinstance(row, dict) for row in critic[field]),
                    f"{field} must be a list of objects")
        measurement_ids = {m["id"] for m in critic["measurements"]}
        readiness = critic["readiness"]
        require(isinstance(readiness, dict) and readiness.get("mode") in ("predicates", "unavailable"),
                "invalid readiness mode")
        if readiness["mode"] == "predicates":
            require(readiness.get("coverage_profile_ref") in self.s.coverage, "unknown readiness coverage profile")

            def predicates(items):
                require(isinstance(items, list) and items, "empty readiness predicates")
                for item in items:
                    require(isinstance(item, dict), "invalid readiness predicate")
                    if "any" in item:
                        predicates(item["any"])
                        continue
                    threshold = self.s.thresholds.get(item.get("threshold_ref"))
                    require(item.get("measurement") in measurement_ids and threshold is not None
                            and item.get("operator") in ("<", "<=", ">", ">=", "==", "in")
                            and ("operator" not in threshold or item["operator"] == threshold["operator"]),
                            "invalid readiness measurement, threshold or operator")
            predicates(readiness.get("all"))
        templates = critic["effect_checkers"]
        for ref in critic["references"]:
            fields = ["entity_binding"]
            if ref["profile"] in ("visible_geometry", "visible_mask"):
                fields.extend(("camera_binding", "time_binding"))
            if "arm_binding" in ref:
                fields.append("arm_binding")
            require(all(isinstance(ref.get(field), str) and ref[field].startswith("context.")
                        and ref[field][8:].isidentifier() for field in fields),
                    "references must bind to named public context fields")
        ref_ids = [r["id"] for r in critic["references"]]
        require(
            len(ref_ids) == len(set(ref_ids)) and isinstance(critic["parameters"], dict),
            "invalid reference declarations",
        )
        require(
            len(templates) == len(goals) and {x["goal_id"] for x in templates} == goals.keys(),
            "missing checker",
        )
        for x in templates:
            g = goals[x["goal_id"]]
            require(
                x["availability"] in ("available", "unavailable") and set(x["reference_ids"]) <= set(ref_ids),
                "invalid effect references",
            )
            require(
                x.get("subject_roles", x.get("subject_role")) == g.get("subject_roles", g.get("subject_role")),
                "subject roles changed",
            )
            require(
                all(x[k] == g[k] for k in ("Q", "goal_kind", "checkpoint", "target_binding"))
                and x["consumer_contract_id"] == self.contract["consumer_contract"]["consumer_contract_id"],
                "effect semantics changed",
            )
        effect_refs = {rid for spec in templates for rid in spec["reference_ids"]}

        def strings(value):
            if isinstance(value, str):
                yield value
            elif isinstance(value, list):
                for x in value:
                    yield from strings(x)
            elif isinstance(value, dict):
                for x in value.values():
                    yield from strings(x)

        measured = set(strings(critic["measurements"])) & set(ref_ids)
        scoring_refs = set(critic.get("offline_reference_ids", (set(ref_ids) - effect_refs) | measured))
        require(scoring_refs <= set(ref_ids), "unknown scoring reference")
        cases = []
        for c in self.preview:
            refs = {
                r["id"]: resolve(r, c["context"], c["source"], c["capture_id"], "after")
                for r in critic["references"]
                if r["id"] in scoring_refs
            }
            if all(v["available"] for v in refs.values()):
                cases.append(dict(c, refs=refs))
        if not cases:
            raise CriticDeferred("no preview case has all declared offline references")
        pairs = critic.get("calibration_pairs", [])
        require(
            any(p.get("expected_relation") in (">", "<") for p in pairs),
            "supply at least one calibration pair that distinguishes two legal outputs",
        )
        from .effects import valid_verdict
        from ast import FunctionDef, parse

        entries = {node.name: node for node in parse(code).body if isinstance(node, FunctionDef)}
        for symbol, arity in (("evaluate", 3), ("check_effect", 2)):
            require(
                symbol in entries and len(entries[symbol].args.posonlyargs + entries[symbol].args.args) == arity,
                "invalid critic entry point: " + symbol,
            )
        calibrated = set()
        for pair in pairs:
            require(isinstance(pair.get("public_case_ref"), str), "invalid calibration case reference")
            case_ref = pair["public_case_ref"].split("/")[-1].removesuffix(".json")
            case_ids = {f"case_{n:02d}": c["case_id"] for n, c in enumerate(self.preview, 1)}
            case = next((c for c in cases if c["case_id"] == case_ids.get(case_ref, case_ref)), None)
            require(case is not None, "unknown calibration case")

            def measure(output, replicate=0):
                result = self.s.calls.execute(
                    "calibration",
                    code,
                    dict(
                        inputs=self.public(case),
                        output=output,
                        schema=self.contract["output_schema"],
                        parameters=critic["parameters"],
                        references=case["refs"],
                    ),
                    replicate=replicate,
                )
                value = assessment(result, critic)
                require(value is not None, "calibration did not produce a valid score")
                return value

            better, worse = measure(pair["better_output"]), measure(pair["worse_output"])
            require(measure(pair["better_output"], 1) == better, "nondeterministic critic")
            a, b = better["score"], worse["score"]
            require(
                {">": a > b, "<": a < b, "==": a == b}.get(pair["expected_relation"], False),
                "calibration failed",
            )
            for template in templates:
                checker = template["checker_id"]
                if checker in calibrated or template["availability"] != "available":
                    continue
                refs = {
                    r["id"]: resolve(r, case["context"], case["source"], case["capture_id"], "after")
                    for r in critic["references"]
                    if r["id"] in template["reference_ids"]
                }
                bindings = template.get("parameter_bindings", {})
                require(isinstance(bindings, dict), "parameter_bindings must be an object")
                require(set(bindings.values()) <= self.s.thresholds.keys(), "available checker has unbound parameter")
                if any(not ref["available"] for ref in refs.values()):
                    continue  # The classifier records unknown before calling the checker in this case.
                roles = template.get("subject_roles") or [template["subject_role"]]
                fixture = dict(
                    checker_id=checker,
                    goal_kind=template["goal_kind"],
                    public_context=case["context"],
                    checkpoint=dict(reached=True, event=template["checkpoint"]),
                    subjects=[
                        dict(invocation_id=str(i), subject_role=role, inputs=case["inputs"], output=pair["better_output"])
                        for i, role in enumerate(roles)
                    ],
                )
                verdict = self.s.calls.execute(
                    "effect",
                    code,
                    dict(
                        inputs=fixture,
                        references=refs,
                        parameters={k: self.s.thresholds[v]["value"] for k, v in bindings.items()},
                    ),
                )
                require(
                    verdict["status"] == "ok" and valid_verdict(verdict["assessment"]),
                    "invalid effect checker response: " + checker,
                )
                calibrated.add(checker)
        self.cases, self.critic, self.critic_code = cases, critic, code
        self.epoch = identity(
            [
                self.contract,
                self.prepare,
                code,
                critic,
                self.s.thresholds,
                self.s.coverage,
                [(c["case_id"], identity(c["refs"])) for c in cases],
            ]
        )
        publish(
            self.root / name / "frozen_cases.json",
            dict(epoch_id=self.epoch, cases=[self.public(c) for c in cases]),
        )
        self.result_rows = {}
        publish(
            self.s.shared / "epochs" / (self.epoch + ".json"),
            dict(
                critic=critic,
                code=code,
                contract=self.contract,
                thresholds=self.s.thresholds,
                coverage=self.s.coverage,
            ),
        )
        self.feedback = None

    def a3_packet(self, inner, revision):
        critic = {k: v for k, v in self.critic.items() if k != "calibration_pairs"}
        return dict(
            target=self.target,
            contract=self.contract,
            prepare_source=self.prepare,
            cases=[self.public(c) for c in self.cases],
            epoch_id=self.epoch,
            critic=critic,
            critic_code=self.critic_code,
            inner=inner,
            inner_cap=self.cap,
            allow_revision_request=revision,
            current_feedback=self.feedback,
        )

    def new_tool(self, root, inner, order):
        meta = submission_json(root, "candidate.json")
        require(
            meta["target_id"] == self.target["target_id"] and meta["Q"] == self.target["Q"] and meta["entry"] == "run",
            "candidate contract",
        )
        code = regular_file(root, meta["tool_file"]).read_text()
        deps = [self.choices.get(v, v) for v in meta["public_dependencies"]]
        # Link only declared Python module names. The delivered source remains archived.
        module_names = {"tool_" + name: "tool_" + v for name, v in self.choices.items() if v in deps}
        if module_names:
            import io
            import tokenize
            import ast
            ast.parse(code)
            tokens = tokenize.generate_tokens(io.StringIO(code).readline)
            code = tokenize.untokenize(t._replace(string=module_names.get(t.string, t.string))
                                       if t.type == tokenize.NAME else t for t in tokens)
        if meta.get("parent_id"):
            parents = self.choices | {f"round_{n:02d}_tool_{i+1:02d}": v for v,(n,i) in self.versions.items()}
            meta["parent_id"] = parents.get(meta["parent_id"], meta["parent_id"])
        require(set(deps) <= set(self.target["public_dependencies"]), "unauthorized tool dependency")
        source_check(code, NUMERIC | {"tool_" + v for v in deps})
        require(
            meta.get("parent_id") is None or meta["parent_id"] in self.versions or meta["parent_id"] in self.tools,
            "unknown parent",
        )
        if root.is_symlink():
            raise DeliveryError("symlink candidate directory")
        card = submission_json(root, meta["card_file"])
        check_card(card)
        impl = dict(code=code, contract=self.contract, prepare=self.prepare, public_dependencies=deps)
        version = self.s.pool.store_tool(impl, card)
        if version in self.s.formal["tools"] or version in self.versions:
            return
        self.versions[version] = (inner, order)
        self.summaries.append({"selection_name": f"round_{inner:02d}_tool_{order+1:02d}", "version": version, "inner": inner, "order": order, "parent": meta.get("parent_id")})

    def score_all(self):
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
                        dict(inputs=c["inputs"], contract=self.contract, **bindings),
                        self.s.dependency_files(deps),
                    )
                raw = self.outputs[key]
                if raw["status"] == "import_error":
                    self.summaries.append(
                        dict(
                            version=v,
                            inner=self.versions[v][0],
                            error_domain="import",
                            error=raw["error"],
                            traceback=raw.get("traceback"),
                        )
                    )
                    break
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
                    value = assessment(result, self.critic)
                    if value is not None:
                        row.update(score=value["score"], measurements=value["measurements"])
                    else:
                        row.update(
                            error_domain="critic",
                            error=result.get("error", "invalid score"),
                            traceback=result.get("traceback"),
                        )
                else:
                    row.update(
                        error_domain="tool",
                        error=raw.get("error"),
                        traceback=raw.get("traceback"),
                        label="error",
                    )
                row["result_id"] = identity([self.epoch, v, c["case_id"]])
                row["inputs"] = c["inputs"]
                publish(self.root / "measurements" / self.epoch / (row["result_id"] + ".json"), row)
                rows.append(row)
            self.result_rows[v] = rows
        valid = self.ranked()
        ref = min(valid, key=self.versions.get) if valid else None
        for rows in self.result_rows.values():
            for i, r in enumerate(rows):
                if ref and "score" in r:
                    diff = quantize(r["score"]) - quantize(self.result_rows[ref][i]["score"])
                    r["label"] = "improve" if diff > 0 else "regress" if diff < 0 else "tie"
                if ref or r.get("error"):
                    publish(self.s.shared / "results" / (r["result_id"] + ".json"), r)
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
        self.feedback = dict(
            candidate_summaries=self.summaries,
            top3=[
                dict(
                    version=v,
                    code=self.s.pool.artifact(v)["implementation"]["code"],
                    rows=[{k: r[k] for k in ("case_id", "score", "measurements")} for r in self.result_rows[v]],
                )
                for v in valid[:3]
            ],
            diagnostics=details,
            errors=[
                {k: r[k] for k in ("result_id", "case_id", "version", "error_domain", "error") if k in r}
                for r in errors[:108-len(details)]
            ],
            U_ref=ref,
        )

    def ranked(self):
        valid = [
            v
            for v, rows in self.result_rows.items()
            if len(rows) == len(self.cases) and rows and all("score" in r for r in rows)
        ]
        return sorted(valid, key=lambda v: (-aggregate(self.result_rows[v]), v))

    def final(self):
        result = {}
        for v in self.ranked()[:3]:
            rows = self.result_rows[v]
            final = dict(
                version=v,
                epoch_id=self.epoch,
                score_q=aggregate(rows),
                rows=[
                    {k: r[k] for k in ("result_id", "case_id", "direction_Q", "label", "version", "epoch_id")}
                    for r in rows
                ],
            )
            final.update(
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
            )
        return result
