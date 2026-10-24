#!/usr/bin/env python3
"""Read-only composed-USD inventory for the frozen-task allowlist."""
import argparse
import hashlib
import json
from pathlib import Path
from pxr import Usd, UsdPhysics

ROOT = Path(__file__).resolve().parents[1]


def under(path, root):
    return path == root or path.startswith(root + "/")


def expand(config, task):
    result = dict(task)
    for key in ("free", "fixed", "articulated", "movable_only"):
        result[key] = [config["path_prefixes"][s.split(":", 1)[0]] + s.split(":", 1)[1]
                       for s in task.get(key, [])]
    return result


def audit(config, task):
    task = expand(config, task)
    sources = sorted((ROOT / config["source_dir"]).glob(f'Task_{task["id"]:02d}_*.usd*'))
    if len(sources) != 1:
        raise ValueError(sources)
    source = sources[0]
    stage = Usd.Stage.Open(str(source))
    roots = task["free"] + task["fixed"] + task["articulated"]
    report = {"task": task, "source": str(source.relative_to(ROOT)),
              "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
              "missing": [p for p in roots + task["movable_only"] if not stage.GetPrimAtPath(p)],
              "bodies": [], "joints": [], "graphs": [], "articulation_roots": []}
    for prim in stage.Traverse():
        path = str(prim.GetPath())
        if prim.HasAPI(UsdPhysics.ArticulationRootAPI):
            report["articulation_roots"].append(path)
        if prim.HasAPI(UsdPhysics.RigidBodyAPI):
            rb = UsdPhysics.RigidBodyAPI(prim)
            role = next((k for k in ("free", "articulated", "fixed")
                         if any(under(path, r) or under(r, path) for r in task[k])), "unlisted")
            report["bodies"].append({"path": path, "role": role,
                "enabled": rb.GetRigidBodyEnabledAttr().Get() is not False,
                "kinematic": rb.GetKinematicEnabledAttr().Get() is True})
        if prim.IsA(UsdPhysics.Joint):
            j = UsdPhysics.Joint(prim)
            report["joints"].append({"path": path, "type": prim.GetTypeName(),
                "enabled": j.GetJointEnabledAttr().Get() is not False,
                "body0": list(map(str, j.GetBody0Rel().GetTargets())),
                "body1": list(map(str, j.GetBody1Rel().GetTargets())),
                "lower": prim.GetAttribute("physics:lowerLimit").Get(),
                "upper": prim.GetAttribute("physics:upperLimit").Get(),
                "drives": {a.GetName(): str(a.Get()) for a in prim.GetAttributes()
                           if a.GetName().startswith(("drive:", "state:", "physxJoint:"))}})
        if prim.GetTypeName() == "OmniGraph":
            report["graphs"].append(path)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="output/frozen_seed_pipeline_20261020/inventory.json")
    args = parser.parse_args()
    config = json.loads((ROOT / "configs/frozen_scene_task_roles.json").read_text())
    reports = []
    for task in config["tasks"]:
        r = audit(config, task)
        reports.append(r)
        print(task["id"], "missing", r["missing"], "dynamic",
              sum(b["enabled"] and not b["kinematic"] for b in r["bodies"]), flush=True)
    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(reports, indent=2) + "\n")
