#!/usr/bin/env python3
"""Inspect composed collider prims in one real Isaac Sim single-skill scene."""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> None:
    runtime = Path(sys.prefix) / "lib/libstdc++.so.6"
    if runtime.exists():
        ctypes.CDLL(str(runtime), mode=ctypes.RTLD_GLOBAL)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", required=True)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--output", type=Path, required=True)
    from isaaclab.app import AppLauncher

    AppLauncher.add_app_launcher_args(parser)
    args = parser.parse_args()
    os.environ.update({"OMNI_KIT_ACCEPT_EULA": "YES", "ACCEPT_EULA": "Y"})
    task_number = args.task.removeprefix("task")
    seed_roots = list((ROOT / "assets/optimized_sinle_skill_tasks_small").glob(f"Task_{int(task_number):02d}_*"))
    if len(seed_roots) != 1:
        raise ValueError(f"Expected one frozen-seed directory for {args.task}, found {seed_roots}")
    manifest = seed_roots[0] / "seeds/manifest.json"
    seed_records = json.loads(manifest.read_text())["seeds"]
    matching = [record["scene_usd"] for record in seed_records if int(record["seed_id"]) == args.seed]
    if len(matching) != 1:
        raise ValueError(f"No frozen scene for {args.task} seed {args.seed}")
    scene = ROOT / matching[0]
    os.environ["ROBOLAB_TASK_SCENE_USD"] = str(scene)
    launcher = AppLauncher(args)
    backend = None
    try:
        from pxr import Usd, UsdGeom
        from robolab.core.runtime import IsaacLift2Runtime, configure_lift2_runtime
        from robolab.core.task.task_utils import load_task_from_file
        from robolab.registrations.full_scene import register_full_scene_envs

        task_file = ROOT / "robolab/tasks/single_skill_tasks" / f"{args.task}.py"
        task = load_task_from_file(str(task_file))
        generated = register_full_scene_envs(task=str(task_file), action_mode="joint_position", decimation=8, evaluation_mode="fast")
        configure_lift2_runtime(generated[args.task], device=args.device, evaluation_mode="fast", rendering_mode="performance", dynamic_object_names=tuple(task.object_prim_paths), dynamic_object_prim_paths=tuple(task.object_prim_paths.values()))
        backend = IsaacLift2Runtime(enable_render=False)
        backend.reset(seed=args.seed)
        stage = backend.env.sim.stage
        cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_])
        rows = []
        for prim in stage.Traverse():
            path = str(prim.GetPath())
            if not any(term in path.lower() for term in ("link17", "link18", "link27", "link28", "microwave", "airfryer", "handle", "basket")):
                continue
            if not (prim.HasAPI(Usd.PhysicsCollisionAPI) or "handle" in path.lower() or "basket" in path.lower()):
                continue
            try:
                bound = cache.ComputeWorldBound(prim).ComputeAlignedRange()
                lo, hi = bound.GetMin(), bound.GetMax()
                bounds = [[float(v) for v in lo], [float(v) for v in hi]]
            except Exception as error:
                bounds = {"error": str(error)}
            rows.append({
                "path": path,
                "type": prim.GetTypeName(),
                "active": prim.IsActive(),
                "collision": prim.HasAPI(Usd.PhysicsCollisionAPI),
                "approximation": str(prim.GetAttribute("physics:approximation").Get()),
                "bounds_world": bounds,
            })
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(rows, indent=2) + "\n")
        print(args.output)
    finally:
        if backend is not None:
            backend.close()
        launcher.app.close()


if __name__ == "__main__":
    main()
