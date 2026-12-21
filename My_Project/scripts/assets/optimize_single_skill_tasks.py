#!/usr/bin/env python3
"""Generate task-specific physics override USDs for all single-skill scenes."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Iterable


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = PROJECT_ROOT / "configs/single_skill_scene_optimization_24.json"
VALID_DYNAMIC_APPROXIMATIONS = {
    "boundingCube",
    "boundingSphere",
    "convexDecomposition",
    "convexHull",
    "sdf",
    "sphereFill",
}


def _under(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip("/") + "/")


def _unique(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(str(value).rstrip("/") for value in values))


def _resolve_project_path(value: str | Path) -> Path:
    path = Path(value).expanduser()
    return path.resolve() if path.is_absolute() else (PROJECT_ROOT / path).resolve()


def _require_pxr():
    try:
        from isaacsim import SimulationApp

        app = SimulationApp({"headless": True})
        from pxr import Gf, PhysxSchema, Sdf, Usd, UsdGeom, UsdPhysics, UsdShade
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "Isaac Sim Python is required. Run scripts/assets/optimize_all_single_skill_tasks.sh "
            "or set ISAAC_SIM_PYTHON to the Isaac Sim interpreter."
        ) from exc
    return app, Gf, PhysxSchema, Sdf, Usd, UsdGeom, UsdPhysics, UsdShade


def _expand_task(manifest: dict[str, Any], task: dict[str, Any]) -> dict[str, Any]:
    profiles = manifest.get("profiles", {})
    expanded = dict(task)
    expanded["dynamic_objects"] = _unique(task.get("dynamic_objects", []))
    expanded["static_targets"] = _unique(task.get("static_targets", []))
    expanded_profiles = []
    for name in task.get("articulated_profiles", []):
        if name not in profiles:
            raise ValueError(f"{task['task_id']}: unknown articulated profile {name!r}")
        profile = dict(profiles[name])
        profile["name"] = name
        expanded_profiles.append(profile)
    expanded["articulated_targets"] = expanded_profiles
    return expanded


def _task_allowlists(task: dict[str, Any]) -> dict[str, list[str]]:
    fixed_bodies: list[str] = []
    movable_bodies: list[str] = []
    joints: list[str] = []
    articulation_roots: list[str] = []
    scale_bake_roots: list[str] = []
    for target in task["articulated_targets"]:
        fixed_bodies.extend(target.get("fixed_bodies", []))
        movable_bodies.extend(target.get("movable_bodies", []))
        joints.extend(target.get("joints", []))
        articulation_roots.extend(target.get("articulation_roots", []))
        if target.get("bake_root_scale_for_rigid_children"):
            scale_bake_roots.append(target["asset_root"])
    return {
        "dynamic_roots": _unique(task["dynamic_objects"] + movable_bodies),
        "fixed_bodies": _unique(fixed_bodies),
        "movable_bodies": _unique(movable_bodies),
        "joints": _unique(joints),
        "articulation_roots": _unique(articulation_roots),
        "scale_bake_roots": _unique(scale_bake_roots),
    }


def _require_paths(stage, paths: Iterable[str], label: str) -> None:
    missing = [path for path in paths if not stage.GetPrimAtPath(path).IsValid()]
    if missing:
        raise ValueError(f"{label} paths do not exist in the composed stage: {missing}")


def _count_stage(stage, UsdGeom, UsdPhysics) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for prim in stage.TraverseAll():
        if not prim.IsValid() or not prim.IsActive():
            continue
        counts["prims"] += 1
        if prim.IsA(UsdGeom.Mesh):
            counts["meshes"] += 1
            points = UsdGeom.Mesh(prim).GetPointsAttr().Get()
            face_counts = UsdGeom.Mesh(prim).GetFaceVertexCountsAttr().Get()
            counts["mesh_points"] += len(points or [])
            counts["mesh_faces"] += len(face_counts or [])
        collision = UsdPhysics.CollisionAPI(prim)
        if collision and collision.GetCollisionEnabledAttr().Get() is not False:
            counts["collision_prims"] += 1
        rigid = UsdPhysics.RigidBodyAPI(prim)
        if rigid and rigid.GetRigidBodyEnabledAttr().Get() is not False:
            counts["rigid_bodies"] += 1
            if rigid.GetKinematicEnabledAttr().Get() is True:
                counts["kinematic_bodies"] += 1
            else:
                counts["dynamic_bodies"] += 1
        if prim.IsA(UsdPhysics.Joint):
            joint = UsdPhysics.Joint(prim)
            if joint.GetJointEnabledAttr().Get() is not False:
                counts["enabled_joints"] += 1
        if prim.HasAPI(UsdPhysics.ArticulationRootAPI):
            counts["articulation_roots"] += 1
    return dict(counts)


def _block_invalid_mass(prim, UsdPhysics, stats: Counter[str], warnings: list[str]) -> None:
    mass_api = UsdPhysics.MassAPI(prim)
    if not mass_api:
        return
    checks = (
        (mass_api.GetMassAttr(), lambda value: value is not None and float(value) < 0, "mass"),
        (mass_api.GetDensityAttr(), lambda value: value is not None and float(value) < 0, "density"),
        (
            mass_api.GetDiagonalInertiaAttr(),
            lambda value: value is not None and any(float(component) < 0 for component in value),
            "diagonal inertia",
        ),
    )
    for attr, invalid, label in checks:
        value = attr.Get()
        if invalid(value):
            attr.Block()
            stats["invalid_mass_properties_blocked"] += 1
            warnings.append(f"blocked invalid {label} on {prim.GetPath()}: {value}")


def _fix_dynamic_colliders(
    stage,
    dynamic_roots,
    movable_bodies,
    free_object_approximation,
    UsdGeom,
    UsdPhysics,
    stats,
    warnings,
):
    if free_object_approximation not in VALID_DYNAMIC_APPROXIMATIONS:
        raise ValueError(
            "graspable_object_physics.collision_approximation must be one of "
            f"{sorted(VALID_DYNAMIC_APPROXIMATIONS)}, got {free_object_approximation!r}"
        )
    for prim in stage.TraverseAll():
        path = str(prim.GetPath())
        if not prim.IsValid() or not prim.IsActive() or not prim.IsA(UsdGeom.Mesh):
            continue
        if not any(_under(path, root) for root in dynamic_roots):
            continue
        collision = UsdPhysics.CollisionAPI(prim)
        if not collision or collision.GetCollisionEnabledAttr().Get() is False:
            continue
        mesh_collision = UsdPhysics.MeshCollisionAPI(prim)
        approximation = mesh_collision.GetApproximationAttr().Get() if mesh_collision else None
        is_free_object = not any(_under(path, root) for root in movable_bodies)
        if is_free_object and approximation != free_object_approximation:
            mesh_collision = UsdPhysics.MeshCollisionAPI.Apply(prim)
            mesh_collision.CreateApproximationAttr().Set(free_object_approximation)
            stats["free_object_collision_approximations_authored"] += 1
        elif approximation not in VALID_DYNAMIC_APPROXIMATIONS:
            mesh_collision = UsdPhysics.MeshCollisionAPI.Apply(prim)
            mesh_collision.CreateApproximationAttr().Set("convexHull")
            stats["dynamic_collision_approximations_fixed"] += 1
            warnings.append(
                f"changed unsupported dynamic Mesh approximation on {path}: "
                f"{approximation!r} -> 'convexHull'"
            )


def _normalize_free_object_physics(
    stage,
    dynamic_roots,
    movable_bodies,
    profile,
    UsdGeom,
    UsdPhysics,
    UsdShade,
    stats,
):
    """Apply one reproducible contact policy to every free grasp object.

    Source assets mix explicit food masses, default PhysX density, and metal
    material density (7850 kg/m^3). Those authoring differences can dominate
    grasp retention. A body-level density keeps mass proportional to collision
    volume, while a physics-only material preserves all visual materials.
    """

    if not profile:
        return
    density = float(profile["density_kg_m3"])
    minimum_mass = float(profile["minimum_mass_kg"])
    maximum_mass = float(profile["maximum_mass_kg"])
    static_friction = float(profile["static_friction"])
    dynamic_friction = float(profile["dynamic_friction"])
    restitution = float(profile["restitution"])
    if density <= 0.0:
        raise ValueError("graspable_object_physics.density_kg_m3 must be positive")
    if not 0.0 < minimum_mass <= maximum_mass:
        raise ValueError(
            "graspable object mass bounds must satisfy 0 < minimum <= maximum"
        )
    if static_friction < 0.0 or dynamic_friction < 0.0:
        raise ValueError("graspable object friction must be non-negative")
    if not 0.0 <= restitution <= 1.0:
        raise ValueError("graspable object restitution must be in [0, 1]")

    eligible_prims = []
    for prim in stage.TraverseAll():
        path = str(prim.GetPath())
        if not any(_under(path, root) for root in dynamic_roots):
            continue
        if any(_under(path, root) for root in movable_bodies):
            continue
        rigid = UsdPhysics.RigidBodyAPI(prim)
        collision = UsdPhysics.CollisionAPI(prim)
        if (
            rigid and rigid.GetRigidBodyEnabledAttr().Get() is not False
        ) or (
            collision and collision.GetCollisionEnabledAttr().Get() is not False
        ):
            eligible_prims.append(prim)
    if not eligible_prims:
        return

    material = UsdShade.Material.Define(
        # Keep the target inside the scene's default prim. The complete scene
        # is referenced below /World/envs/env_*/scene at runtime, and USD drops
        # relationship targets that escape the reference scope.
        stage, "/root/RoboLabBenchmarkPhysics/GraspObjectMaterial"
    )
    material_api = UsdPhysics.MaterialAPI.Apply(material.GetPrim())
    material_api.CreateStaticFrictionAttr().Set(static_friction)
    material_api.CreateDynamicFrictionAttr().Set(dynamic_friction)
    material_api.CreateRestitutionAttr().Set(restitution)
    bbox_cache = UsdGeom.BBoxCache(
        0.0, ["default", "render", "proxy"], useExtentsHint=True
    )

    for prim in eligible_prims:
        rigid = UsdPhysics.RigidBodyAPI(prim)
        if rigid and rigid.GetRigidBodyEnabledAttr().Get() is not False:
            mass_api = UsdPhysics.MassAPI.Apply(prim)
            # PhysX 5.0 does not reliably derive descendant-mesh volume when
            # density is authored on this parent Xform: it can expose the raw
            # density value as kilograms (for example a 500 kg drinks can).
            # Author an explicit, reproducible mass from the composed visual
            # world AABB and clamp extreme asset geometry. Explicit mass wins
            # over any payload density and is what the runtime actually uses.
            world_box = bbox_cache.ComputeWorldBound(prim).ComputeAlignedBox()
            extent = world_box.GetMax() - world_box.GetMin()
            aabb_volume_m3 = math.prod(max(0.0, float(value)) for value in extent)
            normalized_mass = min(
                maximum_mass,
                max(minimum_mass, density * aabb_volume_m3),
            )
            mass_api.CreateMassAttr().Set(normalized_mass)
            mass_api.CreateDensityAttr().Set(density)
            stats["free_object_density_normalized"] += 1
            stats["free_object_mass_normalized"] += 1
        collision = UsdPhysics.CollisionAPI(prim)
        if collision and collision.GetCollisionEnabledAttr().Get() is not False:
            binding = UsdShade.MaterialBindingAPI.Apply(prim)
            binding.Bind(
                material,
                bindingStrength=UsdShade.Tokens.strongerThanDescendants,
                materialPurpose="physics",
            )
            stats["free_object_physics_material_bindings"] += 1


def _is_structural_mesh(path: str, prim, UsdGeom) -> bool:
    """Return True for room shell geometry, excluding task assets.

    The benchmark scenes mix room construction meshes and named ``model_*``
    payloads.  Only the former should receive automatically repaired static
    collision; applying collision to every mesh would make visual/task assets
    interfere with grasping.
    """
    lower = path.lower()
    if any(token in lower for token in ("/model_", "/e_", "/p_", "/looks/", "/materials/")):
        return False
    name = str(prim.GetName()).lower()
    structural = ("wall", "floor", "ground", "ceiling", "window_wall", "frame", "room")
    return any(token in lower or token in name for token in structural)


def _ensure_structural_colliders(stage, UsdGeom, UsdPhysics, stats, warnings):
    """Ensure static room walls/floors have enabled mesh collision APIs."""
    for prim in stage.TraverseAll():
        if not prim.IsValid() or not prim.IsActive() or not prim.IsA(UsdGeom.Mesh):
            continue
        path = str(prim.GetPath())
        if not _is_structural_mesh(path, prim, UsdGeom):
            continue
        collision = UsdPhysics.CollisionAPI(prim)
        if not collision:
            collision = UsdPhysics.CollisionAPI.Apply(prim)
            stats["structural_collision_apis_added"] += 1
        if collision.GetCollisionEnabledAttr().Get() is not True:
            collision.CreateCollisionEnabledAttr().Set(True)
            stats["structural_collisions_enabled"] += 1
        mesh_collision = UsdPhysics.MeshCollisionAPI(prim)
        if not mesh_collision:
            mesh_collision = UsdPhysics.MeshCollisionAPI.Apply(prim)
        # Static triangle meshes preserve openings and thin walls; unlike an
        # aggregate AABB they do not fill cabinet/room interiors.
        if mesh_collision.GetApproximationAttr().Get() in (None, ""):
            mesh_collision.CreateApproximationAttr().Set("none")
        stats["structural_meshes_checked"] += 1


def _remove_non_target_articulation_api(prim, PhysxSchema, UsdPhysics, stats):
    if prim.HasAPI(UsdPhysics.ArticulationRootAPI):
        prim.RemoveAPI(UsdPhysics.ArticulationRootAPI)
        stats["articulation_roots_removed"] += 1
    if prim.HasAPI(PhysxSchema.PhysxArticulationAPI):
        prim.RemoveAPI(PhysxSchema.PhysxArticulationAPI)
        stats["physx_articulation_apis_removed"] += 1


def _remove_non_target_rigid_body_api(prim, PhysxSchema, UsdPhysics, stats):
    if prim.HasAPI(UsdPhysics.RigidBodyAPI):
        prim.RemoveAPI(UsdPhysics.RigidBodyAPI)
        stats["non_target_rigid_body_apis_removed"] += 1
    if prim.HasAPI(PhysxSchema.PhysxRigidBodyAPI):
        prim.RemoveAPI(PhysxSchema.PhysxRigidBodyAPI)
        stats["non_target_physx_rigid_body_apis_removed"] += 1


def _bake_root_scale_into_rigid_children(
    stage, roots, Gf, UsdPhysics, stats, warnings
):
    """Move model-root scale onto direct rigid links to avoid PhysX shear."""
    for root_path in roots:
        root = stage.GetPrimAtPath(root_path)
        root_scale_attr = root.GetAttribute("xformOp:scale")
        root_scale = root_scale_attr.Get() if root_scale_attr else None
        if root_scale is None:
            continue
        scale = Gf.Vec3d(*(float(root_scale[i]) for i in range(3)))
        if all(abs(float(scale[i]) - 1.0) < 1e-9 for i in range(3)):
            continue

        rigid_children = [
            child for child in root.GetChildren() if UsdPhysics.RigidBodyAPI(child)
        ]
        if not rigid_children:
            raise ValueError(f"scale-bake root has no direct rigid children: {root_path}")

        for child in rigid_children:
            translate_attr = child.GetAttribute("xformOp:translate")
            child_scale_attr = child.GetAttribute("xformOp:scale")
            translation = translate_attr.Get() if translate_attr else None
            child_scale = child_scale_attr.Get() if child_scale_attr else None
            if translation is None or child_scale is None:
                raise ValueError(
                    f"scale-bake rigid child requires translate and scale ops: {child.GetPath()}"
                )
            translate_attr.Set(
                Gf.Vec3d(*(float(translation[i]) * float(scale[i]) for i in range(3)))
            )
            child_scale_attr.Set(
                Gf.Vec3f(*(float(child_scale[i]) * float(scale[i]) for i in range(3)))
            )

        root_scale_attr.Set(Gf.Vec3f(1.0, 1.0, 1.0))
        stats["articulated_root_scales_baked"] += 1
        warnings.append(
            f"moved non-uniform root scale {tuple(scale)} onto direct rigid links at {root_path}"
        )


def _normalized_quat(quat, Gf):
    imaginary = quat.GetImaginary()
    value = Gf.Quatd(
        float(quat.GetReal()),
        Gf.Vec3d(float(imaginary[0]), float(imaginary[1]), float(imaginary[2])),
    )
    return value.GetNormalized()


def _joint_position(stage, prim, body0_path, body1_path, Gf, UsdGeom, UsdPhysics):
    cache = UsdGeom.XformCache()
    body0_matrix = cache.GetLocalToWorldTransform(stage.GetPrimAtPath(body0_path))
    body1_matrix = cache.GetLocalToWorldTransform(stage.GetPrimAtPath(body1_path))
    joint = UsdPhysics.Joint(prim)
    local_pos0 = Gf.Vec3d(joint.GetLocalPos0Attr().Get())
    local_pos1 = Gf.Vec3d(joint.GetLocalPos1Attr().Get())
    local_rot0 = _normalized_quat(joint.GetLocalRot0Attr().Get(), Gf)
    local_rot1 = _normalized_quat(joint.GetLocalRot1Attr().Get(), Gf)
    body_rot0 = _normalized_quat(body0_matrix.RemoveScaleShear().ExtractRotationQuat(), Gf)
    body_rot1 = _normalized_quat(body1_matrix.RemoveScaleShear().ExtractRotationQuat(), Gf)
    frame_rot0 = body_rot0 * local_rot0
    frame_rot1 = body_rot1 * local_rot1
    axis_name = prim.GetAttribute("physics:axis").Get()
    axis = {
        "X": Gf.Vec3d(1.0, 0.0, 0.0),
        "Y": Gf.Vec3d(0.0, 1.0, 0.0),
        "Z": Gf.Vec3d(0.0, 0.0, 1.0),
    }[axis_name]

    if prim.IsA(UsdPhysics.PrismaticJoint):
        anchor0 = body0_matrix.Transform(local_pos0)
        anchor1 = body1_matrix.Transform(local_pos1)
        world_axis = frame_rot0.Transform(axis).GetNormalized()
        return "linear", float((anchor1 - anchor0) * world_axis)

    if prim.IsA(UsdPhysics.RevoluteJoint):
        relative = frame_rot0.GetInverse() * frame_rot1
        imaginary = relative.GetImaginary()
        angle = math.degrees(
            2.0 * math.atan2(float(imaginary * axis), float(relative.GetReal()))
        )
        angle = (angle + 180.0) % 360.0 - 180.0
        return "angular", angle

    raise TypeError(f"unsupported task joint type: {prim.GetPath()}")


def _author_initial_joint_states(
    stage, joint_paths, Gf, PhysxSchema, UsdGeom, UsdPhysics, stats, warnings
):
    authored_states = {}
    for path in joint_paths:
        prim = stage.GetPrimAtPath(path)
        joint = UsdPhysics.Joint(prim)
        body0 = joint.GetBody0Rel().GetTargets()
        body1 = joint.GetBody1Rel().GetTargets()
        if len(body0) != 1 or len(body1) != 1:
            raise ValueError(f"task joint must have exactly one body0 and body1: {path}")
        state_name, position = _joint_position(
            stage, prim, str(body0[0]), str(body1[0]), Gf, UsdGeom, UsdPhysics
        )

        cache = UsdGeom.XformCache()
        body0_matrix = cache.GetLocalToWorldTransform(stage.GetPrimAtPath(body0[0]))
        body1_matrix = cache.GetLocalToWorldTransform(stage.GetPrimAtPath(body1[0]))
        local_pos1 = Gf.Vec3d(joint.GetLocalPos1Attr().Get())
        anchor1 = body1_matrix.Transform(local_pos1)
        rebased_pos0 = body0_matrix.GetInverse().Transform(anchor1)
        joint.CreateLocalPos0Attr().Set(Gf.Vec3f(rebased_pos0))

        if state_name == "angular":
            body_rot0 = _normalized_quat(body0_matrix.RemoveScaleShear().ExtractRotationQuat(), Gf)
            body_rot1 = _normalized_quat(body1_matrix.RemoveScaleShear().ExtractRotationQuat(), Gf)
            local_rot1 = _normalized_quat(joint.GetLocalRot1Attr().Get(), Gf)
            rebased_rot0 = body_rot0.GetInverse() * body_rot1 * local_rot1
            imaginary = rebased_rot0.GetImaginary()
            joint.CreateLocalRot0Attr().Set(
                Gf.Quatf(
                    float(rebased_rot0.GetReal()),
                    Gf.Vec3f(
                        float(imaginary[0]),
                        float(imaginary[1]),
                        float(imaginary[2]),
                    ),
                )
            )

        state = PhysxSchema.JointStateAPI.Apply(prim, state_name)
        state.CreatePositionAttr().Set(0.0)
        state.CreateVelocityAttr().Set(0.0)
        stats["initial_joint_states_authored"] += 1
        stats["task_joint_frames_rebased"] += 1

        lower_attr = prim.GetAttribute("physics:lowerLimit")
        upper_attr = prim.GetAttribute("physics:upperLimit")
        lower = lower_attr.Get() if lower_attr else None
        upper = upper_attr.Get() if upper_attr else None
        rebased_lower = min(0.0, float(lower) - position) if lower is not None else None
        rebased_upper = max(0.0, float(upper) - position) if upper is not None else None
        # The basket is 196 mm deep. Keep its rear inside the housing at full travel.
        if path == "/root/kitchen/model_airfryer001/E_basket_2/PrismaticJoint_AirFryer1_down":
            rebased_lower = rebased_upper - 0.18
        if lower_attr and rebased_lower is not None:
            lower_attr.Set(rebased_lower)
        if upper_attr and rebased_upper is not None:
            upper_attr.Set(rebased_upper)
        if lower is not None and position < float(lower):
            warnings.append(
                f"authored pose on {path} was below its source lower limit: "
                f"position={position}, lower={float(lower)}"
            )
        if upper is not None and position > float(upper):
            warnings.append(
                f"authored pose on {path} was above its source upper limit: "
                f"position={position}, upper={float(upper)}"
            )
        authored_states[path] = {
            "type": state_name,
            "source_position": position,
            "authored_position": 0.0,
            "source_limits": [lower, upper],
            "authored_limits": [rebased_lower, rebased_upper],
        }
    return authored_states


def _convex_proxy(stage, path, rest_offset, Sdf):
    """Keep the low-poly collision proxy's contact surface aligned with the visible mesh."""
    prim = stage.GetPrimAtPath(path)
    prim.GetAttribute("physics:approximation").Set("convexHull")
    prim.AddAppliedSchema("PhysxCollisionAPI")
    prim.CreateAttribute("physxCollision:restOffset", Sdf.ValueTypeNames.Float).Set(rest_offset)
    prim.CreateAttribute("physxCollision:contactOffset", Sdf.ValueTypeNames.Float).Set(rest_offset + .002)


def _support_plate(stage, path, Gf, UsdGeom, UsdPhysics):
    """Back the 2 mm plate bottom with a solid collider below its inner surface."""
    plate = stage.GetPrimAtPath(path)
    if not plate:
        raise ValueError(f"Missing plate {path}")
    disk = UsdGeom.Cylinder.Define(stage, path + "/bottom_support")
    disk.CreateAxisAttr("Z")
    disk.CreateRadiusAttr(0.060)
    disk.CreateHeightAttr(0.012)
    disk.AddTranslateOp().Set(Gf.Vec3d(0., 0., -0.004))
    disk.CreatePurposeAttr(UsdGeom.Tokens.guide)
    disk.CreateVisibilityAttr(UsdGeom.Tokens.invisible)
    UsdPhysics.CollisionAPI.Apply(disk.GetPrim()).CreateCollisionEnabledAttr(True)


def _flatten_free_dynamic_bodies(stage, dynamic_roots, movable_bodies, Gf, Sdf, UsdGeom, UsdPhysics, stats):
    """Bake world poses onto free bodies so PhysX never writes through a transformed parent."""
    cache = UsdGeom.XformCache()
    for prim in stage.TraverseAll():
        path = str(prim.GetPath())
        if not UsdPhysics.RigidBodyAPI(prim):
            continue
        if not any(_under(path, root) for root in dynamic_roots):
            continue
        if any(_under(path, root) for root in movable_bodies):
            continue
        transform = Gf.Transform(cache.GetLocalToWorldTransform(prim))
        rotation = transform.GetRotation().GetQuat().GetNormalized()
        imaginary = rotation.GetImaginary()
        prim.CreateAttribute("xformOp:translate", Sdf.ValueTypeNames.Double3, custom=False).Set(
            Gf.Vec3d(transform.GetTranslation())
        )
        prim.CreateAttribute("xformOp:orient", Sdf.ValueTypeNames.Quatf, custom=False).Set(
            Gf.Quatf(
                float(rotation.GetReal()),
                Gf.Vec3f(float(imaginary[0]), float(imaginary[1]), float(imaginary[2])),
            )
        )
        prim.CreateAttribute("xformOp:scale", Sdf.ValueTypeNames.Float3, custom=False).Set(
            Gf.Vec3f(transform.GetScale())
        )
        prim.CreateAttribute("xformOpOrder", Sdf.ValueTypeNames.TokenArray, custom=False).Set(
            ["!resetXformStack!", "xformOp:translate", "xformOp:orient", "xformOp:scale"]
        )
        stats["free_dynamic_body_world_xforms_baked"] += 1


def _rewrite_assets(stage, rewrites, task_dir, Sdf, stats, warnings):
    for prim in stage.TraverseAll():
        if not prim.IsValid() or not prim.IsActive():
            continue
        for attr in prim.GetAttributes():
            value = attr.Get()
            if not isinstance(value, Sdf.AssetPath):
                continue
            authored_path = value.path.replace("\\", "/")
            for rule in rewrites:
                suffix = str(rule["match_suffix"]).replace("\\", "/")
                if not authored_path.endswith(suffix):
                    continue
                replacement = _resolve_project_path(rule["replacement"])
                if not replacement.is_file():
                    raise FileNotFoundError(f"replacement asset does not exist: {replacement}")
                relative = Path(os.path.relpath(replacement, task_dir)).as_posix()
                attr.Set(Sdf.AssetPath(relative))
                sub_identifier = rule.get("sub_identifier")
                if sub_identifier:
                    sub_attr = prim.GetAttribute("info:mdl:sourceAsset:subIdentifier")
                    if sub_attr:
                        sub_attr.Set(sub_identifier)
                stats["asset_paths_rewritten"] += 1
                warnings.append(
                    f"rewrote missing asset on {prim.GetPath()}.{attr.GetName()}: "
                    f"{authored_path!r} -> {relative!r}"
                )
                break


def _author_optimization(
    stage,
    allow,
    rewrites,
    task_dir,
    physics_profile,
    Gf,
    PhysxSchema,
    Sdf,
    UsdGeom,
    UsdPhysics,
    UsdShade,
):
    stats: Counter[str] = Counter()
    warnings: list[str] = []
    dynamic_roots = allow["dynamic_roots"]
    movable_bodies = allow["movable_bodies"]
    fixed_bodies = set(allow["fixed_bodies"])
    allowed_joints = set(allow["joints"])
    allowed_articulations = set(allow["articulation_roots"])

    _rewrite_assets(stage, rewrites, task_dir, Sdf, stats, warnings)
    _bake_root_scale_into_rigid_children(
        stage,
        allow["scale_bake_roots"],
        Gf,
        UsdPhysics,
        stats,
        warnings,
    )

    for prim in stage.TraverseAll():
        if not prim.IsValid() or not prim.IsActive():
            continue
        path = str(prim.GetPath())
        rigid = UsdPhysics.RigidBodyAPI(prim)
        if rigid:
            if any(_under(path, root) for root in dynamic_roots):
                rigid.CreateRigidBodyEnabledAttr().Set(True)
                rigid.CreateKinematicEnabledAttr().Set(False)
                stats["dynamic_bodies_retained"] += 1
                _block_invalid_mass(prim, UsdPhysics, stats, warnings)
                if any(_under(path, root) for root in movable_bodies):
                    physx_rigid = PhysxSchema.PhysxRigidBodyAPI.Apply(prim)
                    physx_rigid.CreateDisableGravityAttr().Set(True)
                    stats["task_joint_bodies_gravity_disabled"] += 1
            elif path in fixed_bodies:
                rigid.CreateRigidBodyEnabledAttr().Set(True)
                rigid.CreateKinematicEnabledAttr().Set(True)
                stats["task_furniture_fixed_bases_retained"] += 1
            else:
                _remove_non_target_rigid_body_api(
                    prim, PhysxSchema, UsdPhysics, stats
                )

        if prim.IsA(UsdPhysics.Joint):
            joint = UsdPhysics.Joint(prim)
            if path in allowed_joints:
                joint.CreateJointEnabledAttr().Set(True)
                stats["task_joints_retained"] += 1
            else:
                prim.SetActive(False)
                stats["non_target_joints_deactivated"] += 1

        if path not in allowed_articulations:
            _remove_non_target_articulation_api(prim, PhysxSchema, UsdPhysics, stats)

    free_object_approximation = (
        physics_profile or {}
    ).get("collision_approximation", "convexHull")
    _fix_dynamic_colliders(
        stage,
        dynamic_roots,
        movable_bodies,
        free_object_approximation,
        UsdGeom,
        UsdPhysics,
        stats,
        warnings,
    )
    _normalize_free_object_physics(
        stage,
        dynamic_roots,
        movable_bodies,
        physics_profile,
        UsdGeom,
        UsdPhysics,
        UsdShade,
        stats,
    )
    _ensure_structural_colliders(stage, UsdGeom, UsdPhysics, stats, warnings)
    _flatten_free_dynamic_bodies(
        stage,
        dynamic_roots,
        movable_bodies,
        Gf,
        Sdf,
        UsdGeom,
        UsdPhysics,
        stats,
    )
    joint_states = _author_initial_joint_states(
        stage,
        allowed_joints,
        Gf,
        PhysxSchema,
        UsdGeom,
        UsdPhysics,
        stats,
        warnings,
    )
    return dict(stats), warnings, joint_states


def _copy_stage_metadata(source, target, UsdGeom) -> None:
    target.GetRootLayer().customLayerData = dict(source.GetRootLayer().customLayerData)
    target.SetDefaultPrim(target.GetPrimAtPath(source.GetDefaultPrim().GetPath()))
    UsdGeom.SetStageUpAxis(target, UsdGeom.GetStageUpAxis(source))
    UsdGeom.SetStageMetersPerUnit(target, UsdGeom.GetStageMetersPerUnit(source))
    target.SetTimeCodesPerSecond(source.GetTimeCodesPerSecond())
    target.SetFramesPerSecond(source.GetFramesPerSecond())
    target.SetStartTimeCode(source.GetStartTimeCode())
    target.SetEndTimeCode(source.GetEndTimeCode())


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _write_output_readme(output_dir: Path) -> None:
    content = """# Optimized single-skill scenes

Each `Task_XX_*` directory contains:

- `scene.usda`: evaluation entry point and lightweight physics override;
- `task_manifest.json`: expanded task roles used for generation;
- `physics_report.json`: source/optimized counts, allowlists, and warnings.
- `validation_report.json`: Isaac Sim schema and Play smoke-test result.

The canonical source layers are the 24 files under
`assets/single_skill_tasks`. Generated overrides and frozen seeds are written
to `assets/optimized_single_skill_tasks`. Historical 50-task inputs are kept
in the external archive and are never read by runtime tooling. Regenerate all
outputs with:

```bash
scripts/assets/optimize_all_single_skill_tasks.sh --clean
scripts/assets/validate_all_single_skill_tasks.sh
```

Do not edit generated `scene.usda` files manually. Update
`configs/single_skill_scene_optimization_24.json` and regenerate instead.

The validator is intentionally a scene/physics smoke test. It does not load a
RoboLab controller or claim that a policy has completed the task. A non-zero
validation exit means at least one scene-level invariant still needs review.

Role conventions in the task manifest are explicit. In pick-and-place scenes,
the object being carried is dynamic while the plate, basket, or shelf receiving
it is a static collider. In articulated scenes only the listed door, drawer, or
air-fryer basket remains dynamic; the furniture shell is a fixed kinematic base.

For articulated furniture with non-uniform model-root scale, the generator
moves that scale onto each direct rigid link and compensates link translations.
This avoids an unsupported scale-orientation/shear on rotating doors while
keeping the door dynamic, collidable, joint-driven, and physically pushable.
"""
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "README.md").write_text(content, encoding="utf-8")


def _clean_generated_outputs(manifest: dict[str, Any], source_dir: Path, output_dir: Path) -> None:
    """Remove the generated tree while preserving the separate source tree."""
    if source_dir.resolve() == output_dir.resolve():
        raise ValueError(
            "single-skill source_dir and output_dir must be separate; refusing to delete source scenes"
        )
    if output_dir.exists():
        shutil.rmtree(output_dir)


def _build_one(manifest, task, source_dir, output_dir, modules):
    Gf, PhysxSchema, Sdf, Usd, UsdGeom, UsdPhysics, UsdShade = modules
    expanded = _expand_task(manifest, task)
    allow = _task_allowlists(expanded)
    source_path = source_dir / expanded["source"]
    if not source_path.is_file():
        raise FileNotFoundError(f"{expanded['task_id']}: source scene not found: {source_path}")

    source = Usd.Stage.Open(str(source_path), Usd.Stage.LoadAll)
    if source is None or not source.GetDefaultPrim():
        raise RuntimeError(f"{expanded['task_id']}: source stage/default prim is unavailable")

    required = (
        expanded["dynamic_objects"]
        + expanded["static_targets"]
        + allow["fixed_bodies"]
        + allow["movable_bodies"]
        + allow["joints"]
    )
    _require_paths(source, required, expanded["task_id"])
    before = _count_stage(source, UsdGeom, UsdPhysics)

    output_name = Path(expanded["source"]).stem
    task_dir = output_dir / output_name
    task_dir.mkdir(parents=True, exist_ok=True)
    output_path = task_dir / "scene.usda"

    layer = Sdf.Layer.CreateAnonymous(f"{expanded['task_id']}_physics_override.usda")
    layer.subLayerPaths = [str(source_path.resolve())]
    stage = Usd.Stage.Open(layer, Usd.Stage.LoadAll)
    _copy_stage_metadata(source, stage, UsdGeom)
    physics_profile = dict(manifest.get("graspable_object_physics") or {})
    physics_profile.update(task.get("graspable_object_physics_override") or {})
    stats, warnings, joint_states = _author_optimization(
        stage,
        allow,
        manifest.get("asset_rewrites", []),
        task_dir,
        physics_profile,
        Gf,
        PhysxSchema,
        Sdf,
        UsdGeom,
        UsdPhysics,
        UsdShade,
    )
    for proxy, offset in expanded.get("convex_proxy_rest_offsets_m", {}).items():
        _convex_proxy(stage, proxy, offset, Sdf)
    if expanded.get("plate_support"):
        _support_plate(stage, expanded["plate_support"], Gf, UsdGeom, UsdPhysics)
    # Calibrated resting poses of free bodies, in metres and wxyz after flattening.
    for body, pose in expanded.get("resting_poses", {}).items():
        prim = stage.GetPrimAtPath(body)
        if not UsdGeom.Xformable(prim).GetResetXformStack():
            raise ValueError(f"Expected a flattened free body: {body}")
        prim.GetAttribute("xformOp:translate").Set(Gf.Vec3d(*pose[:3]))
        prim.GetAttribute("xformOp:orient").Set(Gf.Quatf(*pose[3:]).GetNormalized())
    after = _count_stage(stage, UsdGeom, UsdPhysics)

    stage.GetRootLayer().Export(str(output_path))
    exported = Sdf.Layer.FindOrOpen(str(output_path))
    relative_source = os.path.relpath(source_path.resolve(), task_dir.resolve())
    exported.subLayerPaths = [Path(relative_source).as_posix()]
    exported.Save()

    source_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
    report = {
        "schema_version": manifest.get("schema_version", 1),
        "task_id": expanded["task_id"],
        "source": str(source_path.resolve()),
        "output": str(output_path.resolve()),
        "source_sha256": source_hash,
        "roles": {
            "dynamic_objects": expanded["dynamic_objects"],
            "static_targets": expanded["static_targets"],
            "articulated_targets": expanded["articulated_targets"],
        },
        "allowlists": allow,
        "initial_joint_states": joint_states,
        "before": before,
        "after": after,
        "changes": stats,
        "warnings": warnings,
    }
    if stats.get("free_object_density_normalized", 0):
        report["graspable_object_physics"] = physics_profile
    _write_json(task_dir / "task_manifest.json", expanded)
    _write_json(task_dir / "physics_report.json", report)
    return report


def _validate_manifest_coverage(manifest, source_dir: Path) -> None:
    tasks = manifest.get("tasks", [])
    ids = [task.get("task_id") for task in tasks]
    sources = [task.get("source") for task in tasks]
    if len(ids) != len(set(ids)):
        raise ValueError("task_id values must be unique")
    if len(sources) != len(set(sources)):
        raise ValueError("source scene values must be unique")
    disk_sources = sorted(path.name for path in source_dir.glob("Task_*.usd*"))
    missing_from_manifest = sorted(set(disk_sources) - set(sources))
    missing_from_disk = sorted(set(sources) - set(disk_sources))
    if missing_from_manifest or missing_from_disk:
        raise ValueError(
            "manifest/source coverage mismatch: "
            f"missing_from_manifest={missing_from_manifest}, missing_from_disk={missing_from_disk}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--task", action="append", help="Only build the selected Task_XX; repeatable")
    parser.add_argument(
        "--output-dir",
        type=Path,
        help="Override manifest output_dir (used to rebuild the compact evaluation tree).",
    )
    parser.add_argument("--clean", action="store_true", help="Remove the output directory before a full build")
    args = parser.parse_args()

    manifest_path = _resolve_project_path(args.manifest)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    source_dir = _resolve_project_path(manifest["source_dir"])
    output_dir = (
        _resolve_project_path(args.output_dir)
        if args.output_dir is not None
        else _resolve_project_path(manifest["output_dir"])
    )
    _validate_manifest_coverage(manifest, source_dir)

    selected = set(args.task or [])
    tasks = [task for task in manifest["tasks"] if not selected or task["task_id"] in selected]
    unknown = selected - {task["task_id"] for task in manifest["tasks"]}
    if unknown:
        raise ValueError(f"unknown task ids: {sorted(unknown)}")
    if args.clean and not selected:
        _clean_generated_outputs(manifest, source_dir, output_dir)

    app, Gf, PhysxSchema, Sdf, Usd, UsdGeom, UsdPhysics, UsdShade = _require_pxr()
    results = []
    failures = []
    summary = None
    try:
        for index, task in enumerate(tasks, start=1):
            try:
                report = _build_one(
                    manifest,
                    task,
                    source_dir,
                    output_dir,
                    (Gf, PhysxSchema, Sdf, Usd, UsdGeom, UsdPhysics, UsdShade),
                )
                results.append(report)
                print(
                    f"[{index:02d}/{len(tasks):02d}] {task['task_id']}: "
                    f"dynamic {report['before'].get('dynamic_bodies', 0)} -> "
                    f"{report['after'].get('dynamic_bodies', 0)}, joints "
                    f"{report['before'].get('enabled_joints', 0)} -> "
                    f"{report['after'].get('enabled_joints', 0)}"
                )
            except Exception as exc:  # continue to report all malformed tasks
                failures.append({"task_id": task.get("task_id"), "error": str(exc)})
                print(f"[{index:02d}/{len(tasks):02d}] {task.get('task_id')}: ERROR: {exc}", file=sys.stderr)
        summary = {
            "manifest": str(manifest_path),
            "output_dir": str(output_dir),
            "tasks_requested": len(tasks),
            "tasks_built": len(results),
            "failures": failures,
            "aggregate_before": dict(sum((Counter(item["before"]) for item in results), Counter())),
            "aggregate_after": dict(sum((Counter(item["after"]) for item in results), Counter())),
        }
        _write_json(output_dir / "build_summary.json", summary)
        _write_output_readme(output_dir)
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    finally:
        app.close()
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
