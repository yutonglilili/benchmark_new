"""Publish isolated task snapshots once, at the end of a development batch."""
from copy import deepcopy

MERGE_POLICY = "unanimous-retirement-v1"


def _successors(branch, version):
    """Follow local replacements to their final live targets, including chains."""
    edges = branch.get("branch_retirements")
    if edges is None:
        # Older snapshots only recorded reverse lineage.
        edges = {}
        for child, parents in branch["lineage"].items():
            for parent in parents:
                edges.setdefault(parent, []).append(child)
    pending, seen, live = [version], set(), set()
    while pending:
        key = pending.pop()
        if key in seen:
            continue
        seen.add(key)
        if key in branch["tools"]:
            live.add(key)
        else:
            pending.extend(edges.get(key, ()))
    return sorted(live)


def _combine_cards(version, previous, changes, conflicts):
    # Immutable implementations may have different evaluations. Use a stable
    # primary evaluation without comparing scores from unrelated epochs.
    primary = previous if previous is not None else next(iter(changes.values()))
    result = deepcopy(primary)
    old_card = previous.get("card", {}) if previous else {}
    for field in ("experience", "group"):
        edits = {tid: tool["card"][field] for tid, tool in changes.items()
                 if field in tool.get("card", {}) and tool["card"][field] != old_card.get(field)}
        if not edits:
            continue
        # Candidate drafts may use structured JSON. Only A5 annotations
        # themselves are constrained to strings.
        first = next(iter(edits.values()))
        if all(value == first for value in edits.values()):
            result["card"][field] = deepcopy(first)
        elif field == "experience":
            result["card"][field] = "\n".join(f"[{tid}] {note}" for tid, note in edits.items())
        else:
            conflicts.append(dict(field=field, key=version, changes=edits, reason="incompatible_groups"))
    return result


def merge_snapshots(base, branches):
    """Three-way merge keyed by implementation hash, independent of completion order."""
    if not branches:
        raise ValueError("cannot publish an empty batch")
    branches = dict(sorted(branches.items()))
    merged, conflicts = deepcopy(base), []
    versions = set(base["tools"]).union(*(b["tools"] for b in branches.values()))
    for version in sorted(versions):
        old = base["tools"].get(version)
        live = {tid: b["tools"][version] for tid, b in branches.items() if version in b["tools"]}
        if old and old["locked"]:
            if len(live) != len(branches) or any(tool != old for tool in live.values()):
                raise RuntimeError("branch modified an initial API")
            continue
        if any(tool["locked"] for tool in live.values()):
            raise RuntimeError("branch introduced a locked API")

        if old and len(live) < len(branches):
            retired = {tid: _successors(b, version) for tid, b in branches.items() if tid not in live}
            if not live and len({tuple(v) for v in retired.values()}) == 1:
                del merged["tools"][version]
                continue
            conflicts.append(dict(field="tools", key=version, reason="retirement_not_unanimous",
                                  retained_by=list(live), retired_by=retired))

        changes = {tid: tool for tid, tool in live.items() if tool != old}
        if changes:
            merged["tools"][version] = _combine_cards(version, old, changes, conflicts)
            # Preserve all contributing cards, wave IDs and evaluation references.
            # Task IDs occur once in a campaign, so this also survives later batches.
            sources = merged.setdefault("contributions", {}).setdefault(version, {})
            sources.update(deepcopy(changes))

    # Lineage describes provenance, not a vote to remove a parent. Keep it even
    # when the parent remains available or a child was retired later in the batch.
    for branch in branches.values():
        for child, parents in branch["lineage"].items():
            if parents != base["lineage"].get(child):
                merged["lineage"][child] = sorted(set(merged["lineage"].get(child, ())).union(parents))
    return merged, conflicts
