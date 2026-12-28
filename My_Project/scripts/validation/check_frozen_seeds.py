"""Audit Frozen manifests, composed USD, cached Lift2 starts and PhysX results."""

import argparse
import ast
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import sys

import numpy as np
from pxr import Usd, UsdPhysics, UsdGeom, UsdLux
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.assets.build_navigation_cache import task_config, maps
from scripts.assets.build_frozen_seeds import CFG, TASKS, position
from robolab.benchmark.seed_manifest import validate_seed_for_task
from robolab.core.navigation.agent_tool.footprint import Lift2FootprintModel
from robolab.core.navigation.agent_tool.occupancy_grid import OccupancyGrid
from robolab.core.navigation.start_pose import (
    _world_pose_from_prim,
    _yaw_from_quat_wxyz,
    _quat_mul_wxyz,
    LIFT2_MOUNT_REL_ROT,
)
from robolab.core.motion.lift2_model import FULL_JOINT_NAMES, ARM_JOINT_NAMES, LIFT2_NAVIGATION_ARM_HOME


@lru_cache
def footprint():
    home = {"joint4": 0.45}
    for names in ARM_JOINT_NAMES.values():
        home.update(zip(names, LIFT2_NAVIGATION_ARM_HOME, strict=True))
    return Lift2FootprintModel().build(np.array([home.get(k, 0.0) for k in FULL_JOINT_NAMES]))


def validate(job):
    row, cache, physics = job
    n = row["task_id"].split("_")[1]
    task = TASKS[n]
    tree = ast.parse((ROOT / row["task_file"]).read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and node.targets[0].id in ("MOVABLE", "TARGETS", "JOINTS"):
            assert ast.literal_eval(node.value) == task[node.targets[0].id.lower()]
    manifest = json.loads((ROOT / row["seed_file"]).read_text())
    assert manifest["task_id"] == row["task_id"]
    ids = list(range(25, 49))
    assert [s["seed_id"] for s in manifest["seeds"]] == ids
    checks = json.loads((physics / (n + ".json")).read_text())
    assert [s["seed_id"] for s in checks] == ids
    if n == "47":
        drop = json.loads((physics / "47_corn_drop.json").read_text())
        assert len(drop) == len(checks)
        for row_drop, reset in zip(drop, checks, strict=True):
            assert (
                row_drop["seed_id"] == reset["seed_id"] and row_drop["scene_sha256"] == reset["scene_sha256"]
            )
            assert not row_drop["errors"], row_drop
            x, y, z = row_drop["corn_relative_to_pot_m"]
            assert math.hypot(x, y) < 0.10 and -0.06 < z < 0.04 and row_drop["settled_drift_m"] < 0.01
    config = task_config(row, cache)
    hashes = json.loads((cache / "static_seed_manifest.json").read_text())["file_sha256"]
    layouts = set()
    results = []
    for seed, check in zip(ids, checks):
        record = validate_seed_for_task(ROOT / row["seed_file"], seed, task_scene=ROOT / row["scene_usd"])
        assert record["partition"] == "evaluation"
        assert check["scene_sha256"] == record["scene_sha256"] and not check["errors"], check
        path = (ROOT / record["scene_usd"]).resolve()
        stage = Usd.Stage.Open(str(path))
        assert (
            not hasattr(stage, "GetCompositionErrors") or not stage.GetCompositionErrors()
        ) and stage.GetDefaultPrim().GetPath() == "/root"
        assert UsdGeom.GetStageUpAxis(stage) == "Z" and UsdGeom.GetStageMetersPerUnit(stage) == 1
        scene = UsdPhysics.Scene(stage.GetPrimAtPath(record["physics_scene"]["prim_path"]))
        assert (
            tuple(scene.GetGravityDirectionAttr().Get()) == (0.0, 0.0, -1.0)
            and abs(scene.GetGravityMagnitudeAttr().Get() - 9.81) < 1e-5
        )
        assert scene.GetPrim().GetAttribute("physxScene:gpuCollisionStackSize").Get() == 268435456
        matrices = []
        xc = UsdGeom.XformCache()
        for k, p in (task["movable"] | task["targets"]).items():
            prim = stage.GetPrimAtPath(p)
            assert prim and prim.IsDefined() and prim.IsLoaded(), p
            if k in task["movable"]:
                body = UsdPhysics.RigidBodyAPI(prim)
                assert (
                    body and body.GetRigidBodyEnabledAttr().Get() and not body.GetKinematicEnabledAttr().Get()
                )
                if n == "55" and k == "chair":
                    # Even disabled nested body APIs trigger PhysX hierarchy errors.
                    for child in Usd.PrimRange(prim):
                        assert child == prim or not child.HasAPI(UsdPhysics.RigidBodyAPI), child.GetPath()
                matrix = np.array(xc.GetLocalToWorldTransform(prim))
                assert np.isfinite(matrix).all() and abs(np.linalg.det(matrix)) > 1e-12
                matrices.append(matrix.round(6).tobytes())
        layouts.add(tuple(matrices))
        for k, (base, joint, side) in task["joints"].items():
            prim = stage.GetPrimAtPath(joint)
            j = UsdPhysics.Joint(prim)
            assert j.GetJointEnabledAttr().Get()
            assert str(j.GetBody0Rel().GetTargets()[0]) == task["targets"][base]
            assert str(j.GetBody1Rel().GetTargets()[0]) == task["movable"][k]
            info = record["joint_states"][k]
            lo, hi = [prim.GetAttribute(f"physics:{edge}Limit").Get() for edge in ("lower", "upper")]
            assert lo <= 0 <= hi and hi > lo and abs(position(stage, prim)) < 1e-3, (
                n,
                seed,
                k,
                position(stage, prim),
            )
            assert np.allclose([lo, hi], np.array(info["limits"]) - info["position"], atol=1e-5)
            if n == "59":
                assert -lo >= 0.75 * (hi - lo)
        assert record["lighting"]["lights"]
        for name, light in record["lighting"]["lights"].items():
            api = UsdLux.LightAPI(stage.GetPrimAtPath(name))
            assert math.isclose(api.GetIntensityAttr().Get(), light["intensity"], rel_tol=1e-5)
            assert abs(api.GetColorTemperatureAttr().Get() - light["color_temperature_k"]) < 0.01
        xyz, rot = _world_pose_from_prim(stage.GetPrimAtPath(CFG["navigation_start"]["prim_path"]))
        yaw = _yaw_from_quat_wxyz(_quat_mul_wxyz(rot, LIFT2_MOUNT_REL_ROT))
        key = maps._runtime_cache_key(str(path), config.to_build_config(str(path)), config)
        for ext in ["npz", "json"]:
            f = cache / f"navigation_{key}.{ext}"
            assert hashes[f.name] == hashlib.sha256(f.read_bytes()).hexdigest()
        grid = OccupancyGrid.load(cache / f"navigation_{key}.npz")
        hits = footprint().overlap_cell_count(grid, (*xyz[:2], yaw))
        results.append(
            dict(
                seed=seed,
                sha256=record["scene_sha256"],
                navigation_key=key,
                overlap_cells=int(hits),
                maximum_settled_drift_m=max(pair[1][0] for pair in check["measurements"].values()),
                maximum_initial_drop_m=max([0.0] + [-pair[0][1] for pair in check["measurements"].values()]),
            )
        )
    assert len(layouts) == 24, (n, len(layouts))
    print(n, "overlap", [(r["seed"], r["overlap_cells"]) for r in results if r["overlap_cells"]], flush=True)
    return n, results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--physics", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    config = yaml.safe_load((ROOT / "configs/benchmark/frozen_eval.yaml").read_text())
    cache = Path(config["runtime"]["navigation_cache_seed_dir"])
    catalog = yaml.safe_load((ROOT / config["tasks"]).read_text())
    assert [row["task_id"] for row in catalog["tasks"]] == [f"frozen_{i}" for i in range(35, 65)]
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        report = dict(pool.map(validate, [(row, cache, args.physics) for row in catalog["tasks"]]))
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    if any(row["overlap_cells"] for rows in report.values() for row in rows):
        raise SystemExit("Lift2 starts overlap static geometry")
