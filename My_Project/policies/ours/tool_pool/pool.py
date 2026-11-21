"""Immutable scope snapshots. The publication receipt is the commit point."""

from copy import deepcopy
from pathlib import Path

from .agent import DeliveryError, identifier, regular_file, submission_json
from .config import DIRECTIONS
from .storage import identity, locked, publish, read_json

PATCH = {
    "name",
    "purpose",
    "expected_effect",
    "method_steps",
    "parameters",
    "applicability",
    "limitations",
    "subclass_id",
    "assessment",
}
SIZES = {"modify": (1, 1), "merge": (2, 1), "split": (1, 2)}
CARD_TEXT_LIMITS = {"name": 80, "purpose": 160, "expected_effect": 160}
CARD_LIST_LIMITS = {"method_steps": 6, "limitations": 4, "applicability": 4}


def cardinality(op, parents, children):
    p, c = SIZES[op]
    if (
        not parents
        or not children
        or len(parents) != len(set(parents))
        or (len(parents) != p if p == 1 else len(parents) < p)
        or (len(children) != c if c == 1 else len(children) < c)
    ):
        raise DeliveryError("invalid parent/replacement cardinality")


def check_card(card):
    from .legality import check_parameters

    if not isinstance(card, dict) or set(card) - PATCH:
        raise DeliveryError("tool card fields must belong to " + ", ".join(sorted(PATCH)))
    if card.get("subclass_id") is not None and not isinstance(card["subclass_id"], str):
        raise DeliveryError("subclass_id must be a catalog ID or null")
    check_parameters(card.get("parameters", []))
    for field, size in CARD_TEXT_LIMITS.items():
        if field in card and (not isinstance(card[field], str) or len(card[field]) > size):
            raise DeliveryError("invalid card field: " + field)
    for field, limit in CARD_LIST_LIMITS.items():
        rows = card.get(field, [])
        if not isinstance(rows, list) or len(rows) > limit or any(not isinstance(x, str) or len(x) > 120 for x in rows):
            raise DeliveryError("invalid card list: " + field)
    assessment = card.get("assessment", {})
    if (
        not isinstance(assessment, dict)
        or not isinstance(assessment.get("summary", ""), str)
        or not isinstance(assessment.get("evidence_refs", []), list)
        or not isinstance(assessment.get("analyses", []), list)
        or len(assessment.get("summary", "")) > 240
        or len(assessment.get("evidence_refs", [])) > 4
        or len(assessment.get("analyses", [])) > 3
    ):
        raise DeliveryError("invalid assessment size")
    for item in assessment.get("analyses", []):
        if (
            not isinstance(item, dict) or item.get("type") not in ("observed", "hypothesis", "unresolved")
            or not isinstance(item.get("statement"), str) or not isinstance(item.get("evidence_refs"), list)
            or len(item["statement"]) > 240
            or len(item["evidence_refs"]) > 4
        ):
            raise DeliveryError("invalid assessment")


class Pool:
    def __init__(self, root, registry):
        self.root = Path(root)
        self.initial = self.seal(
            {
                "tools": {t["tool_id"]: dict(t, locked=True, origin="initial_api") for t in registry},
                "taxonomy": {},
                "taxonomy_aliases": {},
                "pending": {},
                "lineage": {},
            }
        )

    def seal(self, snapshot):
        key = identity(snapshot)
        publish(self.root / "snapshots" / (key + ".json"), snapshot)
        return key

    def load(self, key):
        data = read_json(self.root / "snapshots" / (identifier(key) + ".json"))
        if identity(data) != key:
            raise RuntimeError("pool snapshot integrity error")
        return data

    def artifact(self, key):
        obj = read_json(self.root / "artifacts" / (identifier(key) + ".json"))
        if obj["version"] != key or identity(obj["implementation"]) != key:
            raise RuntimeError("tool implementation integrity error")
        return obj

    def store_tool(self, implementation, draft):
        from .legality import check_reusable

        check_reusable(implementation["code"])
        check_card(draft)
        key = identity(implementation)
        path = self.root / "artifacts" / (key + ".json")
        with locked(self.root / "artifact.lock"):
            if not path.exists():
                publish(path, {"version": key, "implementation": implementation, "card": draft})
        return key

    def transaction(
        self,
        base,
        candidates,
        proposal,
        submission,
        wave,
        stats_ref,
        packet_refs,
        *,
        selections=None,
        evidence=(),
        history_evidence_names=None,
        dispositions=(),
        task=None,
    ):
        data = self.load(base)
        tools = data["tools"]
        proposal = deepcopy(proposal)
        if not isinstance(proposal, dict):
            raise DeliveryError("pool_update.json must contain an object")
        for field in ("operations", "taxonomy_ops", "pending_requests"):
            rows = proposal.get(field, [])
            if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
                raise DeliveryError(f"{field} must contain a list of objects")
        if proposal["action"] != "propose" or not proposal["reason"]:
            raise DeliveryError("maintenance requires a proposal and reason")
        authorized = {stats_ref, wave, *packet_refs.values(), *evidence}

        selections = selections or {}
        evidence_names = {"current_wave": wave, "execution_stats": stats_ref, **packet_refs,
                          **(history_evidence_names or {})}
        for name, v in selections.items():
            if v in candidates:
                evidence_names[name + "_evaluation"] = candidates[v]["evaluation"]

        def references(values):
            if isinstance(values, list):
                values[:] = [evidence_names.get(v, v) for v in values]
            if not isinstance(values, list) or len(values) > 4 or set(values) - authorized:
                raise DeliveryError("unavailable maintenance evidence")

        def verify_card(card):
            check_card(card)
            a = card.get("assessment", {})
            references(a.get("evidence_refs", []))
            for item in a.get("analyses", []):
                references(item["evidence_refs"])

        touched = set()

        def change(v):
            if v in touched or tools.get(v, {}).get("locked"):
                raise DeliveryError("conflicting operation or locked initial API")
            touched.add(v)

        def add(v, file):
            if v not in candidates:
                raise DeliveryError("replacement must be a supplied sealed candidate")
            if v in tools:
                raise DeliveryError("candidate already in pool")
            artifact = self.artifact(v)
            key = candidates[v]["evaluation"]
            final = read_json(self.root / "evaluations" / (identifier(key) + ".json"))
            if (
                identity(final) != key
                or final["version"] != v
                or final["epoch_id"] != candidates[v]["epoch_id"]
                or not final["rows"]
            ):
                raise RuntimeError("inconsistent sealed final evaluation")
            if not (self.root / "epochs" / (identifier(final["epoch_id"]) + ".json")).is_file():
                raise RuntimeError("missing critic epoch")
            card = deepcopy(artifact["card"])
            # The draft may suggest a class that has never been registered.
            # Only a published class or one created in this transaction can be inherited.
            if card.get("subclass_id") not in data["taxonomy"]:
                card.pop("subclass_id", None)
            patch = submission_json(submission, file)
            if not isinstance(patch, dict) or patch.keys() - PATCH:
                raise DeliveryError("immutable tool card field")
            card.update(patch)
            verify_card(card)
            tools[v] = {
                "locked": False,
                "version": v,
                "card": card,
                "evaluation": candidates[v]["evaluation"],
            }

        for op in [*proposal["operations"], *proposal.get("pending_requests", [])]:
            if "tool_version_id" in op:
                v = op["tool_version_id"]
                op["tool_version_id"] = selections.get(v, v)
            for field in ("parent_tool_version_ids", "replacement_tool_version_ids", "replacement_version_ids"):
                if field in op:
                    op[field] = [selections.get(v, v) for v in op[field]]
            if "card_patch_refs" in op:
                if not isinstance(op["card_patch_refs"], dict):
                    raise DeliveryError("card_patch_refs must map versions to files")
                op["card_patch_refs"] = {selections.get(v, v): file for v, file in op["card_patch_refs"].items()}
        ops = [*proposal.get("taxonomy_ops", []), *proposal["operations"]]
        ids = [identifier(o["op_id"]) for o in ops]
        if len(ids) != len(set(ids)):
            raise DeliveryError("duplicate operation id")
        for o in proposal.get("taxonomy_ops", []):
            q = o["primary_Q"]
            if q not in DIRECTIONS:
                raise DeliveryError("unknown primary Q")
            if o["op"] == "create_subclass":
                name = o["subclass_id"]
                if not isinstance(name, str) or not name.startswith(q + "/") or not identifier(name.split("/", 1)[1]):
                    raise DeliveryError("invalid subclass")
                if data["taxonomy"].setdefault(name, o["name"]) != o["name"]:
                    raise DeliveryError("conflicting subclass")
            elif o["op"] == "merge_subclass":
                target = o["target_subclass_id"]
                if target not in data["taxonomy"] or not target.startswith(q + "/"):
                    raise DeliveryError("unknown target subclass")
                for source in o["source_subclass_ids"]:
                    if not isinstance(source, str) or not source.startswith(q + "/") or source == target:
                        raise DeliveryError("invalid subclass merge")
                    del data["taxonomy"][source]
                    data["taxonomy_aliases"][source] = target
                    for t in tools.values():
                        if not t["locked"] and t["card"].get("subclass_id") == source:
                            t["card"]["subclass_id"] = target
            else:
                raise DeliveryError("unknown taxonomy operation")
        for o in proposal["operations"]:
            op = o["op"]
            references(o["evidence_refs"])
            if not o["evidence_refs"] or not 0 < len(o["reason"]) <= 240:
                raise DeliveryError("missing rationale/evidence")
            if op in SIZES:
                parents, children = o["parent_tool_version_ids"], o["replacement_tool_version_ids"]
                cardinality(op, parents, children)
                if o["mode"] != "activate_version":
                    raise DeliveryError("invalid replacement mode")
                for v in parents:
                    change(v)
                    del tools[v]
                for v in children:
                    change(v)
                    add(v, o["card_patch_refs"][v])
                    data["lineage"][v] = parents
            else:
                v = o["tool_version_id"]
                change(v)
                if op == "add":
                    add(v, o["card_patch_ref"])
                elif op == "retire":
                    del tools[v]
                elif op == "update_metadata":
                    patch = submission_json(submission, o["card_patch_ref"])
                    if not isinstance(patch, dict) or patch.keys() - PATCH:
                        raise DeliveryError("invalid metadata operation")
                    tools[v]["card"].update(patch)
                    verify_card(tools[v]["card"])
                else:
                    raise DeliveryError("unknown maintenance operation")
        for item in dispositions:
            request = data["pending"][item["request_id"]]
            status = item["status"]
            i = request.get("next_target", 0)
            if status == "adopted":
                if item.get("target_index", i) != i:
                    raise DeliveryError("out-of-order maintenance target")
                if item.get("delivered_versions"):
                    i += 1
                    status = "completed" if i == len(request["targets"]) else "adopted"
            request.update(status=status, next_target=i, last_task=task)
        for item in proposal.get("pending_requests", []):
            references(item["evidence_refs"])
            if (
                not item["evidence_refs"]
                or not 0 < len(item["reason"]) <= 240
                or not isinstance(item["targets"], list)
                or any(
                    not isinstance(t, dict) or not all(
                        isinstance(t.get(k), str) and 0 < len(t[k]) <= 240
                        for k in ("name", "purpose", "input_spec", "output_spec")
                    )
                    for t in item["targets"]
                )
            ):
                raise DeliveryError("invalid maintenance request targets")
            rid = identifier(item["request_id"])
            parents = item["parent_tool_version_ids"]
            cardinality(item["op"], parents, item["targets"])
            if (
                rid in data["pending"]
                or item["primary_Q"] not in DIRECTIONS
                or any(v not in tools or tools[v]["locked"] for v in parents)
            ):
                raise DeliveryError("invalid pending request")
            draft = item.get("draft_ref")
            if draft:
                from .storage import publish_bytes

                content = regular_file(submission, draft).read_bytes()
                import hashlib

                key = hashlib.sha256(content).hexdigest()
                publish_bytes(self.root / "drafts" / key, content)
                item = dict(item, draft_ref=key)
            data["pending"][rid] = dict(item, status="pending", wave=wave, next_target=0)
        for t in tools.values():
            if t["locked"]:
                continue
            sub = t["card"].get("subclass_id")
            if sub and sub not in data["taxonomy"]:
                raise DeliveryError("unknown subclass")
            if sub:
                primary_q = self.artifact(t["version"])["implementation"]["contract"]["primary_Q"]
                if not sub.startswith(primary_q + "/"):
                    raise DeliveryError("subclass belongs to a different primary Q")
        data["execution_stats_ref"] = stats_ref
        return self.seal(data)
