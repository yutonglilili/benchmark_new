"""Immutable tools and atomic catalog decisions. Identity and provenance belong to the host."""
from pathlib import Path

from .agent import DeliveryError
from .delivery import pool_proposal
from .config import PROTOCOL
from .storage import identity, locked, publish, read_json


def pool_delta(before, after):
    old, new = set(before["tools"]), set(after["tools"])
    added, removed = new-old, old-new
    return dict(add=sorted(added), remove=sorted(removed),
        replace=[dict(new=v,old=sorted(set(after.get("lineage",{}).get(v,[])) & removed))
                 for v in sorted(after.get("lineage",{})) if set(after["lineage"][v]) & removed
                 and after["lineage"][v] != before.get("lineage",{}).get(v)])


class Pool:
    def __init__(self, root, registry, *, branch=None):
        self.root, self.branch = Path(root), branch
        self.initial = self.seal(dict(tools={t["tool_id"]: dict(t, locked=True, origin="initial_api") for t in registry}, lineage={}))

    def seal(self, snapshot):
        if snapshot.get("protocol", PROTOCOL) != PROTOCOL:
            raise RuntimeError("incompatible Pool protocol")
        snapshot = dict(snapshot, protocol=PROTOCOL)
        key = identity(snapshot)
        publish(self.root / "snapshots" / (key + ".json"), snapshot)
        return key

    def load(self, key):
        snapshot = read_json(self.root / "snapshots" / (key + ".json"))
        if snapshot.get("protocol") != PROTOCOL:
            raise RuntimeError("incompatible Pool protocol; use a new campaign/Pool")
        return snapshot

    def artifact(self, key):
        obj = read_json(self.root / "artifacts" / (key + ".json"))
        if obj.get("protocol") != PROTOCOL:
            raise RuntimeError("incompatible tool/checker artifact protocol")
        if self.branch is not None:
            path = self.branch / "drafts" / (key + ".json")
            if path.exists():
                obj["card"] = read_json(path)
        return obj

    def store_tool(self, implementation, draft):
        if not isinstance(draft, dict):
            raise DeliveryError("card.json contains a tool description object")
        key = identity(implementation)
        with locked(self.root / "artifact.lock"):
            if self.branch is not None:
                path = self.branch / "drafts" / (key + ".json")
                if not path.exists():
                    publish(path, draft)
            path = self.root / "artifacts" / (key + ".json")
            if not path.exists():
                publish(path, dict(protocol=PROTOCOL, version=key, implementation=implementation, card=draft if self.branch is None else {}))
        return key

    def transaction(self, base, candidates, proposal, wave, stats_ref, *, selections):
        proposal, warnings = pool_proposal(proposal)
        data = self.load(base)
        tools = data["tools"]
        # Only local decisions cast retirement votes. Inherited lineage may
        # describe an earlier replacement that did not win global agreement.
        retired = data.setdefault("branch_retirements", {}) if self.branch is not None else {}
        def version(name):
            return selections.get(name, name)
        def remove(name):
            v = version(name)
            if v not in tools:
                raise DeliveryError("cannot remove absent pool tool " + name)
            if tools[v]["locked"]:
                raise DeliveryError("initial API is fixed: " + name)
            del tools[v]
            retired[v] = []
            return v
        def add(name):
            v = version(name)
            if v not in candidates:
                raise DeliveryError("add needs a current candidate: " + name)
            if v not in tools:
                artifact = self.artifact(v)
                retired.pop(v, None)
                tools[v] = dict(version=v, locked=False, card=artifact["card"],
                                evaluation=candidates[v]["evaluation"], published_wave=wave)
            return v
        for name in proposal.get("add", []):
            add(name)
        for name in proposal.get("remove", []):
            remove(name)
        for replacement in proposal.get("replace", []):
            parents = [remove(name) for name in replacement["old"]]
            children = [add(name) for name in replacement["new"]]
            for parent in parents:
                retired[parent] = children
            for v in children:
                data["lineage"][v] = parents
        for field in ("notes", "groups"):
            for name, text in proposal.get(field, {}).items():
                v = version(name)
                if v not in tools or tools[v]["locked"]:
                    warnings.append("ignored " + field + ": no active generated tool " + name)
                    continue
                tools[v]["card"]["experience" if field == "notes" else "group"] = text
        if warnings:
            publish(self.root / "maintenance_warnings" / (identity([wave, proposal, warnings]) + ".json"),
                    dict(wave=wave, warnings=warnings))
        data["execution_stats_ref"] = stats_ref
        return self.seal(data)
