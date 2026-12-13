"""Conservative publication of isolated task branches at the batch barrier."""
from copy import deepcopy
from .storage import identity


def merge_snapshots(base, branches):
    merged = deepcopy(base)
    conflicts = []
    for field in ("tools", "lineage"):
        keys = set(base[field]).union(*(snap[field] for snap in branches.values()))
        for key in sorted(keys):
            old = base[field].get(key)
            changes = {tid: snap[field].get(key) for tid, snap in branches.items() if snap[field].get(key) != old}
            if not changes:
                continue
            if len({identity(value) for value in changes.values()}) > 1:
                conflicts.append(dict(field=field, key=key, base=old, changes=changes, reason="incompatible_edits"))
                continue
            value = next(iter(changes.values()))
            if value is None:
                merged[field].pop(key, None)
            else:
                merged[field][key] = deepcopy(value)
    for version, tool in base["tools"].items():
        if tool["locked"] and merged["tools"].get(version) != tool:
            raise RuntimeError("branch modified an initial API")
        replacements = {tid: sorted(v for v, parents in branch["lineage"].items()
                            if version in parents and v in branch["tools"] and v not in base["tools"])
                        for tid, branch in branches.items() if version not in branch["tools"]}
        choices = {tuple(values) for values in replacements.values()}
        if len(choices) > 1 or any(set(values) - merged["tools"].keys() for values in choices):
            merged["tools"][version] = deepcopy(tool)
            conflicts.append(dict(field="tools", key=version, reason="incompatible_replacements", branches=replacements))
    return merged, conflicts
