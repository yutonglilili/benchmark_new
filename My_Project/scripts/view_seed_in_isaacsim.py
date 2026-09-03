#!/usr/bin/env python3
"""Open an optimized USD scene in Isaac Sim and apply one offline seed.

Example (use the Isaac Sim Python interpreter)::

    /home/lyt/miniconda3/envs/lyt_isaac50/bin/python \
      scripts/view_seed_in_isaacsim.py \
      --scene assets/optimized_tasks/scene_1_apple_plate/scene.usda \
      --seed-file configs/benchmark/seeds/scene_1_apple_plate.json \
      --seed-id 1

This is a visual inspection tool only.  It does not create a task environment
or run an agent.  Close the Isaac Sim window to terminate it.
"""

from __future__ import annotations

import argparse
import json
import traceback
from pathlib import Path


def _find_seed(path: Path, seed_id: int) -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    for item in payload.get("seeds", []):
        if int(item.get("seed_id", -1)) == seed_id:
            return item
    raise KeyError(f"seed_id={seed_id} not found in {path}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scene", type=Path, required=True)
    parser.add_argument("--seed-file", type=Path, required=True)
    parser.add_argument("--seed-id", type=int, required=True)
    args = parser.parse_args()

    from isaacsim import SimulationApp

    simulation_app = SimulationApp({"headless": False})
    try:
        import omni.usd
        import omni.kit.app
        from pxr import Gf, Usd, UsdGeom

        scene_path = str(args.scene.expanduser().resolve())
        seed = _find_seed(args.seed_file.expanduser().resolve(), args.seed_id)
        context = omni.usd.get_context()
        context.open_stage(scene_path)
        # Stage loading is asynchronous.  A non-null stage can still be the
        # previous/partially composed stage, so wait until loading completes.
        for _ in range(600):
            simulation_app.update()
            stage_candidate = context.get_stage()
            loading = context.is_loading() if hasattr(context, "is_loading") else False
            if stage_candidate is not None and not loading:
                break
        stage = context.get_stage()
        if stage is None:
            raise RuntimeError("Isaac Sim returned no USD stage")

        for name, state in seed.get("object_states", {}).items():
            # The generated task config stores logical entity names.  The
            # current example uses the corresponding concrete prim paths.
            paths = {
                # Randomization is authored on the model root.  The E_* prims
                # below are payload internals used for physics, and changing
                # their local transform breaks the model/root coordinate
                # relationship.
                "model_apple_01": "/root/kitchen/model_apple_003_69323",
                "model_plate": "/root/kitchen/model_plate",
                "airfryer": "/root/kitchen/model_airfryer001",
            }
            prim_path = paths.get(name)
            if prim_path is None:
                print(f"[seed-viewer] skip unknown logical object: {name}")
                continue
            prim = stage.GetPrimAtPath(prim_path)
            if not prim or not prim.IsValid():
                raise RuntimeError(f"Seed object prim does not exist: {prim_path}")
            delta = state.get("position_delta_m", [0.0, 0.0, 0.0])
            # Apply the centimetre-scale delta to the root's translate op,
            # preserving its authored orientation and scale.  Edit only the
            # in-memory session layer; the source USD is never overwritten.
            xformable = UsdGeom.Xformable(prim)
            stage.SetEditTarget(stage.GetSessionLayer())
            translate_attr = prim.GetAttribute("xformOp:translate")
            if not translate_attr or not translate_attr.IsValid():
                raise RuntimeError(f"Root has no xformOp:translate: {prim_path}")
            t = translate_attr.Get(Usd.TimeCode.Default())
            target_position = state.get("position_world_m")
            if target_position is not None and len(target_position) == 3:
                # Seed files store the root world pose explicitly.  For this
                # scene the model is directly under the identity kitchen
                # frame, so this is also the authored root translation and
                # avoids cumulative edits when reopening a stage.
                new_t = [float(v) for v in target_position]
            elif t is not None:
                new_t = [float(t[0]) + float(delta[0]), float(t[1]) + float(delta[1]), float(t[2]) + float(delta[2])]
            else:
                raise RuntimeError(f"Root translation is unset: {prim_path}")
            translate_attr.Set(Gf.Vec3d(*new_t))
            quat = state.get("quaternion_wxyz")
            orient_attr = prim.GetAttribute("xformOp:orient")
            if quat and orient_attr and orient_attr.IsValid():
                delta_q = Gf.Quatf(float(quat[0]), Gf.Vec3f(float(quat[1]), float(quat[2]), float(quat[3])))
                if state.get("orientation_mode") == "delta":
                    base_q = orient_attr.Get(Usd.TimeCode.Default())
                    if base_q is not None:
                        delta_q = base_q * delta_q
                orient_attr.Set(delta_q)
            world_t = UsdGeom.XformCache(Usd.TimeCode.Default()).GetLocalToWorldTransform(prim).ExtractTranslation()
            print(
                f"[seed-viewer] {name}: root={prim_path}, "
                f"delta_m={[float(v) for v in delta]}, "
                f"world_m={[round(float(v), 6) for v in world_t]}, "
                f"yaw_deg={state['yaw_deg']:.3f}"
            )
        # Keep the source USD untouched; transforms are applied in memory.
        print(f"[seed-viewer] opened {scene_path}")
        print(f"[seed-viewer] applied seed_id={args.seed_id}; close the GUI window to exit")
        # SimulationApp.is_running() remains true while the GUI is open.
        # omni.kit.app.is_running() can become false during stage startup in
        # some Isaac Sim 5.0 builds, which previously caused an immediate exit.
        while simulation_app.is_running():
            simulation_app.update()
    except Exception:
        traceback.print_exc()
        raise
    finally:
        simulation_app.close()


if __name__ == "__main__":
    main()
