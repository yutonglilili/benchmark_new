"""Project immutable case boundaries into stage-scoped, read-only mounts."""

import hashlib
import os
from pathlib import Path
from .storage import encode, identity, publish_bytes, read_json


def link_object(store, dst, value):
    data = value.read_bytes() if isinstance(value, Path) else value
    src = store / hashlib.sha256(data).hexdigest()
    if not src.exists():
        publish_bytes(src, data)
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(src, dst)
    except FileExistsError:
        if not dst.samefile(src):
            raise RuntimeError("stage object identity changed")


def snapshot(source, capture, execution):
    index = source.get("private_fact_index")
    if not index:
        return {}
    path = Path(index)
    row = read_json(path)["calls"].get(identity(capture))
    if not row:
        return {}
    from .native import sha_file

    if sha_file(path) != source["files"][index]:
        raise RuntimeError("changed fact index")
    prefix = "snapshots/" + execution + "/" + capture
    files = {}
    facts = {"root": "inputs/" + prefix, "call_id": capture}
    for phase in ("before", "after"):
        if phase not in row:
            continue
        sample = row[phase]
        facts[phase] = sample
        if "historical_ik" in sample:
            from .facts import ik_files

            files.update(
                {prefix + "/ik/" + name: src for name, src in ik_files(sample["historical_ik"], path, source).items()}
            )
        for q in sample["queries"]:
            if q["status"] != "ok":
                continue
            manifest = Path(q["manifest"])
            if manifest.is_absolute() or ".." in manifest.parts:
                raise RuntimeError("invalid snapshot path")
            for name, sha in q["files_sha256"].items():
                rel = manifest.parent / name
                src = path.parent / rel
                if (
                    not src.resolve().is_relative_to(path.parent.resolve())
                    or sha != source["files"].get(str(src))
                    or sha_file(src) != sha
                ):
                    raise RuntimeError("snapshot payload integrity error")
                files[prefix + "/" + str(rel)] = src
    files[prefix + "/facts.json"] = encode(facts)
    root = Path(__file__).resolve().parent.parent
    for name, src in [
        ("snapshot", root / "inner/snapshot.py"),
        ("privileged_measurements", root / "inner/measurements.py"),
        ("pose_api", root / "pose_api.py"),
        ("l3", root / "l3.py"),
    ]:
        files[name + ".py"] = src
    for rule in (root / "l3_rules").glob("*.json"):
        files["l3_rules/" + rule.name] = rule
    return files
