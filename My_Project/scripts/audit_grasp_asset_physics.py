#!/usr/bin/env python3
"""Inspect collision geometry and physics bindings below one USD prim."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--prim", required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    from isaacsim import SimulationApp

    app = SimulationApp({"headless": True})
    try:
        from pxr import PhysxSchema, Usd, UsdGeom, UsdPhysics, UsdShade

        stage = Usd.Stage.Open(str(args.input.resolve()), Usd.Stage.LoadAll)
        root = stage.GetPrimAtPath(args.prim)
        if not root.IsValid():
            raise ValueError(f"prim does not exist: {args.prim}")
        bbox_cache = UsdGeom.BBoxCache(
            Usd.TimeCode.Default(),
            [UsdGeom.Tokens.default_, UsdGeom.Tokens.render, UsdGeom.Tokens.proxy],
            useExtentsHint=True,
        )
        rows = []
        for prim in Usd.PrimRange(root):
            collision = UsdPhysics.CollisionAPI(prim)
            rigid = UsdPhysics.RigidBodyAPI(prim)
            mesh = UsdGeom.Mesh(prim) if prim.IsA(UsdGeom.Mesh) else None
            if not (collision or rigid or mesh):
                continue
            material, relationship = UsdShade.MaterialBindingAPI(
                prim
            ).ComputeBoundMaterial("physics")
            material_api = (
                UsdPhysics.MaterialAPI(material.GetPrim())
                if material and material.GetPrim().IsValid()
                else None
            )
            mesh_collision = UsdPhysics.MeshCollisionAPI(prim)
            physx_collision = PhysxSchema.PhysxCollisionAPI(prim)
            local_range = bbox_cache.ComputeLocalBound(prim).GetRange()
            row = {
                "path": str(prim.GetPath()),
                "type": prim.GetTypeName(),
                "rigid_body": bool(rigid),
                "collision": bool(collision),
                "collision_enabled": (
                    collision.GetCollisionEnabledAttr().Get() if collision else None
                ),
                "mesh_points": (
                    len(mesh.GetPointsAttr().Get() or []) if mesh else None
                ),
                "mesh_faces": (
                    len(mesh.GetFaceVertexCountsAttr().Get() or []) if mesh else None
                ),
                "mesh_approximation": (
                    mesh_collision.GetApproximationAttr().Get()
                    if mesh_collision
                    else None
                ),
                "local_bound_min_m": list(local_range.GetMin()),
                "local_bound_max_m": list(local_range.GetMax()),
                "local_bound_size_m": list(local_range.GetSize()),
                "physics_material": (
                    str(material.GetPath()) if material and material.GetPrim().IsValid() else None
                ),
                "physics_material_relationship": (
                    str(relationship.GetPath()) if relationship else None
                ),
                "static_friction": (
                    material_api.GetStaticFrictionAttr().Get()
                    if material_api
                    else None
                ),
                "dynamic_friction": (
                    material_api.GetDynamicFrictionAttr().Get()
                    if material_api
                    else None
                ),
                "contact_offset": (
                    physx_collision.GetContactOffsetAttr().Get()
                    if physx_collision
                    else None
                ),
                "rest_offset": (
                    physx_collision.GetRestOffsetAttr().Get()
                    if physx_collision
                    else None
                ),
            }
            rows.append(row)
        report = {"input": str(args.input), "prim": args.prim, "rows": rows}
        if args.output is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))
        return 0
    finally:
        app.close()


if __name__ == "__main__":
    raise SystemExit(main())
