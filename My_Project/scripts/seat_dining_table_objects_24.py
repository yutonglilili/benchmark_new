#!/usr/bin/env python3
"""Seat explicitly tabletop-supported assets in the active 24-task suite.

The dining-table scale migration preserved each asset's original height above
the tabletop.  Task 01's plate and banana were already floating in the source
scene, so translating them by the table's drop kept a visible 2--4 cm gap.
This repair uses composed USD bounds and is idempotent.  It updates the base
scene, every frozen seed layer, and the hashes/positions in the seed manifest.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import yaml
from pxr import Usd, UsdGeom


ROOT = Path(__file__).resolve().parents[1]
TABLE = "/root/furnished_living_and_dining/dining_table"
TABLETOP_CLEARANCE_M = 0.002
TASK_ROOTS = {
    "task_01_banana_plate": (
        "/root/kitchen/model_plate",
        "/root/kitchen/model_Banana_A_69323",
    ),
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _bounds(cache, prim):
    bounds = cache.ComputeWorldBound(prim).ComputeAlignedRange()
    return bounds.GetMin(), bounds.GetMax()


def _shift_local_z(prim, delta: float) -> None:
    attr = prim.GetAttribute("xformOp:translate")
    if not attr or not attr.IsValid() or attr.Get() is None:
        raise ValueError(f"{prim.GetPath()} has no authored translate")
    current = attr.Get()
    attr.Set(type(current)(current[0], current[1], float(current[2]) + delta))


def _shift_root_and_reset_descendants(stage, root_path: str, delta: float) -> None:
    root = stage.GetPrimAtPath(root_path)
    if not root.IsValid():
        raise ValueError(f"missing tabletop asset: {root_path}")
    _shift_local_z(root, delta)
    for prim in Usd.PrimRange(root):
        if prim == root or not prim.IsA(UsdGeom.Xformable):
            continue
        if UsdGeom.Xformable(prim).GetResetXformStack():
            _shift_local_z(prim, delta)


def _required_shifts(stage, roots: tuple[str, ...]) -> dict[str, float]:
    cache = UsdGeom.BBoxCache(
        Usd.TimeCode.Default(), [UsdGeom.Tokens.default_], useExtentsHint=True
    )
    table = stage.GetPrimAtPath(TABLE)
    if not table.IsValid():
        raise ValueError(f"missing dining table: {TABLE}")
    _, table_upper = _bounds(cache, table)
    target_bottom = float(table_upper[2]) + TABLETOP_CLEARANCE_M
    shifts = {}
    for root_path in roots:
        lower, _ = _bounds(cache, stage.GetPrimAtPath(root_path))
        shifts[root_path] = target_bottom - float(lower[2])
    return shifts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    campaign = yaml.safe_load(
        (ROOT / "campaigns/archive/20260923/aspire_single_skill_24_waves.yaml").read_text()
    )
    entries = {
        entry["task_id"]: entry
        for wave in campaign["waves"]
        for entry in wave["tasks"]
    }
    for task_id, roots in TASK_ROOTS.items():
        entry = entries[task_id]
        scene_path = ROOT / entry["scene_usd"]
        manifest_path = ROOT / entry["seed_file"]
        stage = Usd.Stage.Open(str(scene_path), Usd.Stage.LoadAll)
        shifts = _required_shifts(stage, roots)
        print(task_id, "base", shifts, flush=True)
        if args.apply and any(abs(value) > 1e-5 for value in shifts.values()):
            stage.SetEditTarget(stage.GetRootLayer())
            for root_path, delta in shifts.items():
                if abs(delta) > 1e-5:
                    _shift_root_and_reset_descendants(stage, root_path, delta)
            stage.GetRootLayer().Save()

        manifest = json.loads(manifest_path.read_text())
        if args.apply:
            manifest["base_scene_sha256"] = _sha256(scene_path)
        for record in manifest["seeds"]:
            seed_path = ROOT / record["scene_usd"]
            seed_stage = Usd.Stage.Open(str(seed_path), Usd.Stage.LoadAll)
            seed_shifts = _required_shifts(seed_stage, roots)
            print(
                task_id,
                record["partition"],
                record["seed_id"],
                seed_shifts,
                flush=True,
            )
            if not args.apply or not any(abs(value) > 1e-5 for value in seed_shifts.values()):
                continue
            seed_stage.SetEditTarget(seed_stage.GetRootLayer())
            for root_path, delta in seed_shifts.items():
                if abs(delta) <= 1e-5:
                    continue
                _shift_root_and_reset_descendants(seed_stage, root_path, delta)
                for state_path, state in record["root_states"].items():
                    if state_path == root_path or state_path.startswith(root_path + "/"):
                        state["position_world_m"][2] += delta
            seed_stage.GetRootLayer().Save()
            record["scene_sha256"] = _sha256(seed_path)
        if args.apply:
            manifest_path.write_text(
                json.dumps(manifest, indent=2, ensure_ascii=True) + "\n"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
