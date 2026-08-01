# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Convert one rigid USD asset into one standalone Isaac Sim 5 soft-body USD asset.

Run inside Isaac Sim 5.x Python / Script Editor. Example:

    python scripts/convert_rigid_asset_to_soft.py \
        --input assets/lyt_scenes/objects/sandwich/obj_bread2.usd \
        --output assets/lyt_scenes/objects/sandwich/obj_bread2_soft \
        --name obj_bread2_soft \
        --youngs-modulus 25000 --poissons-ratio 0.43

The output path is an asset directory. The main USD is written as <name>.usda
and local texture/material dependencies are copied into the asset directory.
"""

from __future__ import annotations

import argparse
import os
import shutil
from pathlib import Path

MIN_THICKNESS_EPSILON = 1.0e-6


def _require_isaac_sim_modules():
    try:
        from omni.physx import get_physx_cooking_interface
        from omni.physx.scripts import deformableUtils
        from pxr import Gf, PhysxSchema, Sdf, Usd, UsdGeom, UsdPhysics, UsdShade
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "Run this script inside Isaac Sim 5.x Python / Script Editor. "
            "It needs pxr, omni.physx, and the PhysX cooking interface."
        ) from exc
    return get_physx_cooking_interface, deformableUtils, Gf, PhysxSchema, Sdf, Usd, UsdGeom, UsdPhysics, UsdShade


def _asset_relpath(input_path: Path, output_path: Path) -> str:
    return os.path.relpath(input_path.expanduser().resolve(), output_path.expanduser().resolve().parent)


def _remove_api_if_present(prim, api_schema) -> None:
    if prim.HasAPI(api_schema):
        prim.RemoveAPI(api_schema)


def _remove_properties(prim, prefixes: tuple[str, ...], names: tuple[str, ...] = ()) -> None:
    for prop_name in list(prim.GetPropertyNames()):
        if prop_name in names or prop_name.startswith(prefixes):
            prim.RemoveProperty(prop_name)


def _strip_rigid_and_collision(stage, root_prim, PhysxSchema, Usd, UsdPhysics) -> None:
    rigid_apis = (UsdPhysics.RigidBodyAPI, PhysxSchema.PhysxRigidBodyAPI)
    collision_apis = (
        UsdPhysics.CollisionAPI,
        UsdPhysics.MeshCollisionAPI,
        PhysxSchema.PhysxCollisionAPI,
        PhysxSchema.PhysxConvexHullCollisionAPI,
        PhysxSchema.PhysxTriangleMeshCollisionAPI,
    )

    for prim in [root_prim, *list(Usd.PrimRange(root_prim))]:
        for api_schema in rigid_apis:
            _remove_api_if_present(prim, api_schema)
        for api_schema in collision_apis:
            _remove_api_if_present(prim, api_schema)
        _remove_properties(
            prim,
            prefixes=("physics:", "physxRigidBody:", "physxCollision:", "physxConvexHullCollision:"),
            names=("physics:approximation",),
        )

    helper_names = {"coacd", "collision", "collisions", "collision_mesh", "collisionmesh", "simulation_mesh", "simulationmesh"}
    helper_paths = set()
    for prim in list(Usd.PrimRange(root_prim)):
        if prim == root_prim:
            continue
        parts = [part for part in str(prim.GetPath()).split("/") if part]
        for index, part in enumerate(parts):
            if part.lower() in helper_names:
                helper_paths.add("/" + "/".join(parts[: index + 1]))
                break

    inactive_roots = []
    for path in sorted(helper_paths, key=lambda value: value.count("/")):
        if any(path.startswith(parent + "/") for parent in inactive_roots):
            continue
        prim = stage.GetPrimAtPath(path)
        if prim and prim.IsValid():
            prim.SetActive(False)
            inactive_roots.append(path)


def _mesh_score(prim, UsdGeom) -> tuple[int, int]:
    path = str(prim.GetPath()).lower()
    if any(token in path for token in ("coacd", "convex", "collision", "simulation")):
        return (-1, 0)
    mesh = UsdGeom.Mesh(prim)
    points = mesh.GetPointsAttr().Get() or []
    face_counts = mesh.GetFaceVertexCountsAttr().Get() or []
    if not points or not face_counts:
        return (-1, 0)
    score = len(points)
    if prim.GetName().lower() in ("mesh", "model", "rendermesh", "aligned"):
        score += 100000
    return score, len(face_counts)


def _find_cooking_mesh(root_prim, Usd, UsdGeom):
    meshes = []
    for prim in Usd.PrimRange(root_prim):
        if prim.IsA(UsdGeom.Mesh):
            score = _mesh_score(prim, UsdGeom)
            if score[0] > 0:
                meshes.append((score, prim))
    if not meshes:
        raise RuntimeError(f"No usable render/cooking mesh found under {root_prim.GetPath()}")
    meshes.sort(key=lambda item: item[0], reverse=True)
    return meshes[0][1]


def _scale_vec3(value, scale: float, Gf):
    return Gf.Vec3d(value[0] * scale, value[1] * scale, value[2] * scale)


def _bake_uniform_scale(root_prim, scale: float, Gf, Usd, UsdGeom) -> None:
    if scale == 1.0:
        return

    for prim in Usd.PrimRange(root_prim):
        point_based = UsdGeom.PointBased(prim)
        if point_based:
            points_attr = point_based.GetPointsAttr()
            points = points_attr.Get()
            if points:
                points_attr.Set([_scale_vec3(point, scale, Gf) for point in points])
            if prim.HasAttribute("extent"):
                prim.RemoveProperty("extent")

        xformable = UsdGeom.Xformable(prim)
        if xformable:
            for op in xformable.GetOrderedXformOps():
                if op.GetOpType() == UsdGeom.XformOp.TypeTranslate:
                    value = op.Get()
                    if value is not None:
                        op.Set(_scale_vec3(value, scale, Gf))


def _make_thickened_cooking_mesh(stage, root_path: str, source_prim, min_thickness: float, Gf, UsdGeom):
    if min_thickness <= 0.0:
        return source_prim

    source_mesh = UsdGeom.Mesh(source_prim)
    source_points = source_mesh.GetPointsAttr().Get() or []
    if not source_points:
        raise RuntimeError(f"Cooking mesh has no points: {source_prim.GetPath()}")

    xform_cache = UsdGeom.XformCache()
    source_to_world = xform_cache.GetLocalToWorldTransform(source_prim)
    root_to_world = xform_cache.GetLocalToWorldTransform(stage.GetPrimAtPath(root_path))
    world_to_root = root_to_world.GetInverse()
    source_to_root = source_to_world * world_to_root

    points = [source_to_root.Transform(point) for point in source_points]
    mins = [min(point[index] for point in points) for index in range(3)]
    maxs = [max(point[index] for point in points) for index in range(3)]
    extents = [maxs[index] - mins[index] for index in range(3)]
    axis = min(range(3), key=lambda index: extents[index])

    if extents[axis] < MIN_THICKNESS_EPSILON:
        center = 0.5 * (mins[axis] + maxs[axis])
        half = 0.5 * min_thickness
        for index, point in enumerate(points):
            thickened = Gf.Vec3f(point)
            thickened[axis] = center + (half if index % 2 else -half)
            points[index] = thickened
    elif extents[axis] < min_thickness:
        center = 0.5 * (mins[axis] + maxs[axis])
        scale = min_thickness / extents[axis]
        points = [
            Gf.Vec3f(
                point[0] if axis != 0 else center + (point[0] - center) * scale,
                point[1] if axis != 1 else center + (point[1] - center) * scale,
                point[2] if axis != 2 else center + (point[2] - center) * scale,
            )
            for point in points
        ]

    cook_mesh = UsdGeom.Mesh.Define(stage, f"{root_path}/physics_cooking_mesh")
    cook_mesh.CreatePointsAttr(points)
    cook_mesh.CreateFaceVertexCountsAttr(source_mesh.GetFaceVertexCountsAttr().Get())
    cook_mesh.CreateFaceVertexIndicesAttr(source_mesh.GetFaceVertexIndicesAttr().Get())
    cook_mesh.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
    cook_mesh.CreatePurposeAttr(UsdGeom.Tokens.guide)
    UsdGeom.Imageable(cook_mesh.GetPrim()).MakeInvisible()
    return cook_mesh.GetPrim()


def _ensure_physics_scene(stage, PhysxSchema, UsdPhysics, Gf) -> None:
    scene = UsdPhysics.Scene.Define(stage, "/World/PhysicsScene")
    scene.CreateGravityDirectionAttr().Set(Gf.Vec3f(0.0, 0.0, -1.0))
    scene.CreateGravityMagnitudeAttr().Set(9.81)

    physx_scene = PhysxSchema.PhysxSceneAPI.Apply(scene.GetPrim())
    physx_scene.CreateEnableGPUDynamicsAttr(True)
    physx_scene.CreateBroadphaseTypeAttr("GPU")
    physx_scene.CreateSolverTypeAttr("TGS")


def _make_deformable_material(stage, name: str, args, UsdShade):
    looks_path = "/World/Looks"
    stage.DefinePrim(looks_path, "Scope")
    mat = UsdShade.Material.Define(stage, f"{looks_path}/{name}_physics_material")
    prim = mat.GetPrim()

    prim.ApplyAPI("OmniPhysicsBaseMaterialAPI")
    prim.GetAttribute("omniphysics:density").Set(args.density)
    prim.GetAttribute("omniphysics:staticFriction").Set(args.static_friction)
    prim.GetAttribute("omniphysics:dynamicFriction").Set(args.dynamic_friction)

    prim.ApplyAPI("OmniPhysicsDeformableMaterialAPI")
    prim.GetAttribute("omniphysics:youngsModulus").Set(args.youngs_modulus)
    prim.GetAttribute("omniphysics:poissonsRatio").Set(args.poissons_ratio)

    prim.ApplyAPI("PhysxDeformableMaterialAPI")
    prim.GetAttribute("physxDeformableMaterial:elasticityDamping").Set(args.elasticity_damping)
    return mat


def _set_attr(prim, name: str, value) -> None:
    attr = prim.GetAttribute(name)
    if not attr or not attr.IsValid():
        raise RuntimeError(f"Expected attribute does not exist on {prim.GetPath()}: {name}")
    attr.Set(value)


def _local_asset_source(asset_path: str, source_root: Path) -> Path | None:
    if not asset_path:
        return None
    if asset_path.startswith(("gltf/", "mdl://", "omniverse://", "http://", "https://")):
        return None

    candidate = Path(asset_path).expanduser()
    if not candidate.is_absolute():
        candidate = source_root / candidate
    candidate = candidate.resolve()
    if not candidate.is_file():
        return None
    return candidate


def _asset_relative_path(source_path: Path, source_root: Path, output_dir: Path) -> Path:
    try:
        return source_path.relative_to(output_dir)
    except ValueError:
        pass
    try:
        return source_path.relative_to(source_root)
    except ValueError:
        return Path("external") / source_path.name


def _copy_and_repath_asset(asset_path, source_root: Path, output_dir: Path, Sdf):
    source_path = _local_asset_source(asset_path.path, source_root)
    if source_path is None:
        return asset_path

    relative_path = _asset_relative_path(source_path, source_root, output_dir)
    target_path = output_dir / relative_path
    target_path.parent.mkdir(parents=True, exist_ok=True)
    if source_path != target_path:
        shutil.copy2(source_path, target_path)
    return Sdf.AssetPath(relative_path.as_posix())


def _copy_local_asset_dependencies(usd_path: Path, source_root: Path, output_dir: Path, Sdf, Usd) -> None:
    stage = Usd.Stage.Open(str(usd_path))
    if not stage:
        raise RuntimeError(f"Failed to reopen generated USD for dependency packaging: {usd_path}")

    stage.GetRootLayer().documentation = "Standalone Isaac Sim soft-body asset."

    for prim in stage.Traverse():
        for attr in prim.GetAttributes():
            value = attr.Get()
            if isinstance(value, Sdf.AssetPath):
                attr.Set(_copy_and_repath_asset(value, source_root, output_dir, Sdf))
            elif isinstance(value, list) and value and all(isinstance(item, Sdf.AssetPath) for item in value):
                attr.Set([_copy_and_repath_asset(item, source_root, output_dir, Sdf) for item in value])

    stage.GetRootLayer().Save()


def _force_flatten_usd(usd_path: Path, Usd) -> None:
    stage = Usd.Stage.Open(str(usd_path), Usd.Stage.LoadAll)
    if not stage:
        raise RuntimeError(f"Failed to reopen generated USD for final flatten: {usd_path}")
    flattened_layer = stage.Flatten()
    flattened_layer.documentation = "Standalone Isaac Sim soft-body asset."
    flattened_layer.Export(str(usd_path))


def convert(args) -> None:
    (
        get_physx_cooking_interface,
        deformableUtils,
        Gf,
        PhysxSchema,
        Sdf,
        Usd,
        UsdGeom,
        UsdPhysics,
        UsdShade,
    ) = _require_isaac_sim_modules()

    input_path = Path(args.input).expanduser().resolve()
    root_name = args.name or f"{input_path.stem}_soft"
    root_path = f"/World/{root_name}"

    output_dir = Path(args.output).expanduser().resolve()
    if output_dir.suffix:
        raise ValueError("--output must be an asset directory, not a USD file path.")
    if input_path == output_dir:
        raise ValueError("Input USD path and output asset directory must be different.")
    if output_dir.exists() and not output_dir.is_dir():
        raise ValueError(f"Output path exists and is not a directory: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)

    output_path = output_dir / f"{root_name}.usda"
    if output_path.exists():
        output_path.unlink()

    input_stage = Usd.Stage.Open(str(input_path))
    if not input_stage:
        raise RuntimeError(f"Failed to open input USD: {input_path}")
    meters_per_unit = args.meters_per_unit
    if meters_per_unit is None:
        meters_per_unit = UsdGeom.GetStageMetersPerUnit(input_stage)

    stage = Usd.Stage.CreateNew(str(output_path))
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, meters_per_unit)
    stage.SetStartTimeCode(0)
    stage.SetEndTimeCode(0)

    world = UsdGeom.Xform.Define(stage, "/World")
    stage.SetDefaultPrim(world.GetPrim())
    _ensure_physics_scene(stage, PhysxSchema, UsdPhysics, Gf)

    root = UsdGeom.Xform.Define(stage, root_path)
    root_prim = root.GetPrim()
    root_prim.GetPayloads().AddPayload(Sdf.Payload(_asset_relpath(input_path, output_path)))
    stage.GetRootLayer().Save()

    stage = Usd.Stage.Open(str(output_path))
    root_prim = stage.GetPrimAtPath(root_path)
    if not root_prim or not root_prim.IsValid():
        raise RuntimeError(f"Failed to create payload root prim: {root_path}")

    _strip_rigid_and_collision(stage, root_prim, PhysxSchema, Usd, UsdPhysics)
    _bake_uniform_scale(root_prim, args.bake_scale, Gf, Usd, UsdGeom)
    cooking_mesh = _find_cooking_mesh(root_prim, Usd, UsdGeom)
    cooking_mesh = _make_thickened_cooking_mesh(
        stage, root_path, cooking_mesh, args.cook_mesh_min_thickness, Gf, UsdGeom
    )

    material = _make_deformable_material(stage, root_name, args, UsdShade)
    UsdShade.MaterialBindingAPI.Apply(root_prim).Bind(material, UsdShade.Tokens.weakerThanDescendants, "physics")

    success = deformableUtils.create_auto_volume_deformable_hierarchy(
        stage,
        root_path,
        simulation_tetmesh_path=f"{root_path}/simulation_mesh",
        collision_tetmesh_path=f"{root_path}/collision_mesh",
        cooking_src_mesh_path=str(cooking_mesh.GetPath()),
        simulation_hex_mesh_enabled=args.simulation_hex_mesh,
        cooking_src_simplification_enabled=args.simplify_cooking_mesh,
        set_visibility_with_guide_purpose=True,
    )
    if not success:
        raise RuntimeError(f"create_auto_volume_deformable_hierarchy failed for {root_path}")

    root_prim.ApplyAPI("OmniPhysicsDeformableBodyAPI")
    _set_attr(root_prim, "omniphysics:mass", args.mass)

    root_prim.ApplyAPI("PhysxBaseDeformableBodyAPI")
    _set_attr(root_prim, "physxDeformableBody:disableGravity", False)
    _set_attr(root_prim, "physxDeformableBody:selfCollision", args.self_collision)
    _set_attr(root_prim, "physxDeformableBody:selfCollisionFilterDistance", args.self_collision_filter_distance)
    _set_attr(root_prim, "physxDeformableBody:solverPositionIterationCount", args.solver_position_iterations)
    _set_attr(root_prim, "physxDeformableBody:linearDamping", args.linear_damping)
    _set_attr(root_prim, "physxDeformableBody:settlingDamping", args.settling_damping)

    collision_prim = stage.GetPrimAtPath(f"{root_path}/collision_mesh")
    if not collision_prim or not collision_prim.IsValid():
        raise RuntimeError(f"Expected collision mesh was not created: {root_path}/collision_mesh")
    physx_collision = PhysxSchema.PhysxCollisionAPI.Apply(collision_prim)
    physx_collision.CreateContactOffsetAttr(args.contact_offset)
    physx_collision.CreateRestOffsetAttr(args.rest_offset)

    stage.GetRootLayer().Save()
    if args.cook:
        import omni.usd

        context = omni.usd.get_context()
        if not context.open_stage(str(output_path)):
            raise RuntimeError(f"Failed to open stage for cooking: {output_path}")
        stage = context.get_stage()
        root_prim = stage.GetPrimAtPath(root_path)
        if not root_prim or not root_prim.IsValid():
            raise RuntimeError(f"Failed to find deformable root for cooking: {root_path}")
        if not get_physx_cooking_interface().cook_auto_deformable_body(root_path):
            raise RuntimeError(f"cook_auto_deformable_body failed for {root_path}")
        stage.GetRootLayer().Save()

    _force_flatten_usd(output_path, Usd)
    _copy_local_asset_dependencies(output_path, input_path.parent, output_dir, Sdf, Usd)

    print(f"Converted rigid asset {input_path} -> soft asset folder {output_dir}")
    print(f"Main USD: {output_path}")
    print(f"Root prim: {root_path}")
    print(f"Cooking mesh: {cooking_mesh.GetPath()}")


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Rigid USD asset file to convert.")
    parser.add_argument("--output", required=True, help="Soft asset directory to write. The main USD is <name>.usda inside this directory.")
    parser.add_argument("--name", default=None, help="Root prim name in the output asset. Defaults to '<input_stem>_soft'.")
    parser.add_argument("--meters-per-unit", type=float, default=None, help="Output stage metersPerUnit. Defaults to the input asset value.")
    parser.add_argument("--bake-scale", type=float, default=1.0, help="Uniformly bake source geometry to this scale before deformable cooking.")

    parser.add_argument("--youngs-modulus", type=float, default=25_000.0)
    parser.add_argument("--poissons-ratio", type=float, default=0.43)
    parser.add_argument("--elasticity-damping", type=float, default=0.45)
    parser.add_argument("--density", type=float, default=300.0)
    parser.add_argument("--mass", type=float, default=0.075)
    parser.add_argument("--static-friction", type=float, default=1.1)
    parser.add_argument("--dynamic-friction", type=float, default=0.95)

    parser.add_argument("--linear-damping", type=float, default=0.08)
    parser.add_argument("--settling-damping", type=float, default=0.05)
    parser.add_argument("--solver-position-iterations", type=int, default=24)
    parser.add_argument("--self-collision", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--self-collision-filter-distance", type=float, default=0.006)
    parser.add_argument("--contact-offset", type=float, default=0.01)
    parser.add_argument("--rest-offset", type=float, default=0.002)

    parser.add_argument(
        "--cook-mesh-min-thickness",
        type=float,
        default=0.0,
        help="Minimum thickness, in stage units, for the hidden mesh used to cook the deformable body.",
    )
    parser.add_argument("--simulation-hex-mesh", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--simplify-cooking-mesh", action=argparse.BooleanOptionalAction, default=False)
    parser.add_argument("--cook", action=argparse.BooleanOptionalAction, default=True)
    return parser.parse_args()


if __name__ == "__main__":
    convert(parse_args())
