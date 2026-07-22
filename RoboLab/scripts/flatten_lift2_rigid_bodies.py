#!/usr/bin/env python3
"""Flatten Lift2 rigid-body prims while preserving their composed rest poses."""

from __future__ import annotations

import argparse
from pathlib import Path

from isaaclab.app import AppLauncher


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("asset_dir", type=Path, help="Directory containing lift2.usda and payloads/")
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    app = AppLauncher(headless=True).app

    from pxr import Sdf, Usd, UsdGeom, UsdPhysics

    asset_path = (args.asset_dir / "lift2.usda").resolve()
    stage = Usd.Stage.Open(str(asset_path))
    if stage is None:
        raise RuntimeError(f"Failed to open USD stage: {asset_path}")

    geometry_path = Sdf.Path("/lift2/Geometry")
    base_path = geometry_path.AppendChild("base_link")
    geometry_prim = stage.GetPrimAtPath(geometry_path)
    if not geometry_prim:
        raise RuntimeError(f"Missing geometry prim: {geometry_path}")

    geometry_world = UsdGeom.Xformable(geometry_prim).ComputeLocalToWorldTransform(Usd.TimeCode.Default())
    geometry_world_inv = geometry_world.GetInverse()
    rigid_prims = [prim for prim in stage.Traverse() if prim.HasAPI(UsdPhysics.RigidBodyAPI)]
    if len(rigid_prims) != 21:
        raise RuntimeError(f"Expected 21 Lift2 rigid bodies, found {len(rigid_prims)}")

    moves: dict[Sdf.Path, Sdf.Path] = {}
    rest_transforms = {}
    for prim in rigid_prims:
        old_path = prim.GetPath()
        new_path = old_path if old_path == base_path else geometry_path.AppendChild(prim.GetName())
        if new_path in moves.values():
            raise RuntimeError(f"Duplicate flattened rigid-body path: {new_path}")
        moves[old_path] = new_path
        world = UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(Usd.TimeCode.Default())
        rest_transforms[new_path] = world * geometry_world_inv

    layer_paths = [
        args.asset_dir / "payloads" / "base.usda",
        args.asset_dir / "payloads" / "robot.usda",
        args.asset_dir / "payloads" / "Physics" / "physics.usda",
        args.asset_dir / "payloads" / "Physics" / "physx.usda",
        args.asset_dir / "payloads" / "Physics" / "mujoco.usda",
    ]
    ordered_moves = sorted(moves.items(), key=lambda item: item[0].pathElementCount, reverse=True)
    for layer_path in layer_paths:
        layer = Sdf.Layer.FindOrOpen(str(layer_path.resolve()))
        if layer is None:
            raise RuntimeError(f"Failed to open USD layer: {layer_path}")
        namespace_edit = Sdf.BatchNamespaceEdit()
        edit_count = 0
        for old_path, new_path in ordered_moves:
            if old_path == new_path or layer.GetPrimAtPath(old_path) is None:
                continue
            namespace_edit.Add(old_path, new_path)
            edit_count += 1
        if edit_count:
            can_apply = layer.CanApply(namespace_edit)
            if not can_apply:
                raise RuntimeError(f"Cannot flatten prims in {layer_path}: {can_apply}")
            if not layer.Apply(namespace_edit):
                raise RuntimeError(f"Failed to flatten prims in {layer_path}")
            layer.Save()

    relationship_moves = sorted(moves.items(), key=lambda item: item[0].pathElementCount, reverse=True)
    for layer_path in layer_paths:
        layer_stage = Usd.Stage.Open(str(layer_path.resolve()))
        if layer_stage is None:
            raise RuntimeError(f"Failed to reopen USD layer for relationship updates: {layer_path}")
        for prim in layer_stage.TraverseAll():
            for relationship in prim.GetRelationships():
                targets = relationship.GetTargets()
                remapped_targets = []
                for target in targets:
                    remapped = target
                    for old_path, new_path in relationship_moves:
                        if target.HasPrefix(old_path):
                            remapped = target.ReplacePrefix(old_path, new_path)
                            break
                    remapped_targets.append(remapped)
                if remapped_targets != targets:
                    relationship.SetTargets(remapped_targets)
        layer_stage.GetRootLayer().Save()

    base_pathname = (args.asset_dir / "payloads" / "base.usda").resolve()
    base_stage = Usd.Stage.Open(str(base_pathname))
    if base_stage is None:
        raise RuntimeError("Failed to reopen the flattened Lift2 base layer")
    for path, transform in rest_transforms.items():
        prim = base_stage.GetPrimAtPath(path)
        if not prim:
            raise RuntimeError(f"Flattened rigid body is missing: {path}")
        xformable = UsdGeom.Xformable(prim)
        xformable.ClearXformOpOrder()
        transform_op = xformable.AddTransformOp(UsdGeom.XformOp.PrecisionDouble)
        transform_op.Set(transform)
        xformable.SetXformOpOrder([transform_op], resetXformStack=False)
    base_stage.GetRootLayer().Save()

    stage = Usd.Stage.Open(str(asset_path))
    if stage is None:
        raise RuntimeError("Failed to reopen converted Lift2 stage for validation")
    final_bodies = [prim for prim in stage.Traverse() if prim.HasAPI(UsdPhysics.RigidBodyAPI)]
    final_joints = [prim for prim in stage.Traverse() if prim.IsA(UsdPhysics.Joint)]
    if len(final_bodies) != 21 or len(final_joints) != 20:
        raise RuntimeError(f"Unexpected converted topology: {len(final_bodies)} bodies, {len(final_joints)} joints")
    body_paths = {prim.GetPath() for prim in final_bodies}
    for prim in final_bodies:
        parent = prim.GetParent()
        if parent.HasAPI(UsdPhysics.RigidBodyAPI):
            raise RuntimeError(f"Rigid body remains nested under another rigid body: {prim.GetPath()}")
    for prim in final_joints:
        joint = UsdPhysics.Joint(prim)
        for relationship in (joint.GetBody0Rel(), joint.GetBody1Rel()):
            for target in relationship.GetTargets():
                if target not in body_paths:
                    raise RuntimeError(f"Joint {prim.GetPath()} targets missing rigid body {target}")

    print(f"Flattened {len(final_bodies)} rigid bodies and validated {len(final_joints)} joints in {asset_path}")
    app.close()


if __name__ == "__main__":
    main()
