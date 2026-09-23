#!/usr/bin/env python3
"""Keep the active 24-task dining table grounded while lowering its tabletop.

Run with Isaac Sim's USD libraries on PYTHONPATH/LD_LIBRARY_PATH (or from Kit).
Without --apply this prints the table-supported roots before changing anything.
"""

import argparse
import hashlib
import json
from pathlib import Path

import yaml
from pxr import Gf, Usd, UsdGeom


ROOT = Path(__file__).resolve().parents[1]
TABLE = "/root/furnished_living_and_dining/dining_table"
FLOOR_TOP_Z = 0.03
TARGET_Z_SCALE = 1.35 * 0.9


def bounds(cache, prim):
    box = cache.ComputeWorldBound(prim).ComputeAlignedRange()
    return box.GetMin(), box.GetMax()


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def supported_roots(stage, cache, lower, upper):
    result = []
    for prim in stage.GetPrimAtPath("/root/kitchen").GetChildren():
        if not prim.IsA(UsdGeom.Xformable):
            continue
        lo, hi = bounds(cache, prim)
        cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
        if (lower[0] <= cx <= upper[0] and lower[1] <= cy <= upper[1]
                and upper[2] - 0.08 <= lo[2] <= upper[2] + 0.18):
            result.append(str(prim.GetPath()))
    return result


def shift_local_z(prim, delta):
    attr = prim.GetAttribute("xformOp:translate")
    if not attr or not attr.IsValid() or attr.Get() is None:
        raise ValueError(f"{prim.GetPath()} has no authored translate")
    current = attr.Get()
    attr.Set(type(current)(current[0], current[1], float(current[2]) + delta))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--task", action="append", help="Limit to a Task_XX for a staged check")
    args = parser.parse_args()
    campaign = yaml.safe_load((ROOT / "campaigns/archive/20260923/aspire_single_skill_24_waves.yaml").read_text())
    entries = [entry for wave in campaign["waves"] for entry in wave["tasks"]]
    assert len(entries) == 24
    if args.task:
        entries = [entry for entry in entries
                   if any(entry["task_id"].startswith(task) for task in args.task)]
        if len(entries) != len(args.task):
            raise ValueError(f"Expected exactly one match for each task: {args.task}")

    for entry in entries:
        scene_path = ROOT / entry["scene_usd"]
        manifest_path = ROOT / entry["seed_file"]
        stage = Usd.Stage.Open(str(scene_path), Usd.Stage.LoadAll)
        cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_], useExtentsHint=True)
        table = stage.GetPrimAtPath(TABLE)
        lower, upper = bounds(cache, table)
        scale = table.GetAttribute("xformOp:scale").Get()
        if abs(float(scale[2]) - TARGET_Z_SCALE) < 1e-5:
            print(f"{entry['task_id']}: already lowered, skipped", flush=True)
            continue
        if any(abs(float(scale[i]) - 1.35) > 1e-5 for i in range(3)):
            raise ValueError(f"Unexpected dining table scale at {scene_path}: {scale}")
        # Keep the foot at the kitchen floor, rather than scaling about the
        # asset's authored origin and accidentally leaving it floating.
        old_z = float(table.GetAttribute("xformOp:translate").Get()[2])
        local_bottom = (float(lower[2]) - old_z) / float(scale[2])
        local_top = (float(upper[2]) - old_z) / float(scale[2])
        new_z = FLOOR_TOP_Z - local_bottom * TARGET_Z_SCALE
        new_top = new_z + local_top * TARGET_Z_SCALE
        drop = float(upper[2]) - new_top
        roots = supported_roots(stage, cache, lower, upper)
        print(f"{entry['task_id']}: old={upper[2]:.4f} new={new_top:.4f} "
              f"drop={drop:.4f} supported={roots}", flush=True)
        if not args.apply:
            continue

        stage.SetEditTarget(stage.GetRootLayer())
        table.GetAttribute("xformOp:scale").Set(type(scale)(float(scale[0]), float(scale[1]), TARGET_Z_SCALE))
        shift_local_z(table, new_z - old_z)
        reset_children = []
        for path in roots:
            root = stage.GetPrimAtPath(path)
            shift_local_z(root, -drop)
            for child in Usd.PrimRange(root):
                if child != root and child.IsA(UsdGeom.Xformable) and UsdGeom.Xformable(child).GetResetXformStack():
                    reset_children.append(str(child.GetPath()))
                    shift_local_z(child, -drop)
        stage.GetRootLayer().Save()

        manifest = json.loads(manifest_path.read_text())
        manifest["base_scene_sha256"] = sha256(scene_path)
        for record in manifest["seeds"]:
            seed_path = ROOT / record["scene_usd"]
            # A root_state can target a nested rigid body instead of its
            # parent. Reauthor its world pose once, after the base-layer shift.
            if any(path == root or path.startswith(root + "/")
                   for path in record["root_states"] for root in roots):
                seed_stage = Usd.Stage.Open(str(seed_path), Usd.Stage.LoadAll)
                seed_stage.SetEditTarget(seed_stage.GetRootLayer())
                for path, state in record["root_states"].items():
                    if any(path == root or path.startswith(root + "/") for root in roots):
                        prim = seed_stage.GetPrimAtPath(path)
                        # A randomized child with resetXformStack ignores its
                        # parent's shift; move its authored world pose too.
                        if path in roots or path in reset_children:
                            shift_local_z(prim, -drop)
                        state["position_world_m"][2] -= drop
                seed_stage.GetRootLayer().Save()
                record["scene_sha256"] = sha256(seed_path)
            for joint in record.get("joint_states", {}).values():
                body = joint.get("body1", "")
                if any(body == root or body.startswith(root + "/") for root in roots):
                    joint["body1_pose"]["position"][2] -= drop
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=True) + "\n")


if __name__ == "__main__":
    main()
