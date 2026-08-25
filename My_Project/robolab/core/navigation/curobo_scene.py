"""Extract the live Isaac USD collision world for CuRobo BASE planning."""

from __future__ import annotations

from typing import Any

import numpy as np


def collect_live_collision_meshes(env: Any, env_id: int = 0) -> dict[str, Any]:
    """Return enabled USD collision meshes in environment-local coordinates.

    The extraction intentionally reads simulator collision geometry, matching
    Cap-X's privileged ``scene.objects -> link.collision_meshes`` data path.
    Render meshes without ``UsdPhysics.CollisionAPI`` are not planner inputs.
    """

    import omni.usd
    from pxr import Gf, Usd, UsdGeom, UsdPhysics

    stage = omni.usd.get_context().get_stage()
    if stage is None:
        raise RuntimeError("Cannot build CuRobo world without a live USD stage")

    env_prefix = _find_env_prim_prefix(stage, env_id)
    if env_prefix is None:
        raise RuntimeError(f"Cannot resolve live USD prefix for env_{env_id}")
    robot_prefix = f"{env_prefix}/robot"
    origin = _env_origin_np(env, env_id)
    xform_cache = UsdGeom.XformCache(Usd.TimeCode.Default())
    meshes: list[dict[str, Any]] = []
    records: list[dict[str, Any]] = []

    for prim in stage.TraverseAll():
        if not prim.IsValid() or not prim.IsActive() or not prim.IsA(UsdGeom.Mesh):
            continue
        prim_path = str(prim.GetPath())
        in_environment = prim_path.startswith(env_prefix)
        is_global_floor = "groundplane" in prim_path.lower()
        if not in_environment and not is_global_floor:
            continue
        if prim_path.startswith(robot_prefix):
            records.append(
                {"prim_path": prim_path, "status": "excluded_robot_geometry"}
            )
            continue

        collision_api = UsdPhysics.CollisionAPI(prim)
        if not collision_api:
            records.append(
                {"prim_path": prim_path, "status": "excluded_no_collision_api"}
            )
            continue
        enabled_attr = collision_api.GetCollisionEnabledAttr()
        enabled = True if not enabled_attr else enabled_attr.Get()
        if enabled is False:
            records.append(
                {"prim_path": prim_path, "status": "excluded_collision_disabled"}
            )
            continue

        mesh = UsdGeom.Mesh(prim)
        points = mesh.GetPointsAttr().Get()
        face_counts = mesh.GetFaceVertexCountsAttr().Get()
        face_indices = mesh.GetFaceVertexIndicesAttr().Get()
        if points is None or face_counts is None or face_indices is None:
            records.append(
                {"prim_path": prim_path, "status": "failed_missing_mesh_topology"}
            )
            continue
        if not points or not face_counts or not face_indices:
            records.append(
                {"prim_path": prim_path, "status": "failed_empty_mesh_topology"}
            )
            continue

        matrix = xform_cache.GetLocalToWorldTransform(prim)
        world_points = np.asarray(
            [
                _gf_vec_to_array(
                    matrix.Transform(
                        Gf.Vec3d(float(point[0]), float(point[1]), float(point[2]))
                    )
                )
                - origin
                for point in points
            ],
            dtype=np.float64,
        )
        if not np.all(np.isfinite(world_points)):
            records.append(
                {"prim_path": prim_path, "status": "failed_nonfinite_vertices"}
            )
            continue

        entry = {
            "name": f"usd_collision_{len(meshes):04d}",
            "prim_path": prim_path,
            "vertices_world": world_points,
            "faces": np.asarray(face_indices, dtype=np.int64),
            "face_counts": np.asarray(face_counts, dtype=np.int64),
        }
        meshes.append(entry)
        records.append(
            {
                "prim_path": prim_path,
                "status": "included_collision_mesh",
                "vertex_count": int(len(world_points)),
                "face_count": int(len(face_counts)),
                "world_aabb_lower": world_points.min(axis=0).tolist(),
                "world_aabb_upper": world_points.max(axis=0).tolist(),
            }
        )

    if not meshes:
        raise RuntimeError(
            "Live USD stage contains no enabled collision meshes for CuRobo BASE"
        )
    return {
        "env_prefix": env_prefix,
        "robot_prefix": robot_prefix,
        "meshes": meshes,
        "records": records,
        "included_mesh_count": len(meshes),
        "privileged_source": "live_usd_stage_collision_api",
    }


def _find_env_prim_prefix(stage: Any, env_id: int) -> str | None:
    expected = f"/World/envs/env_{int(env_id)}"
    if stage.GetPrimAtPath(expected).IsValid():
        return expected
    token = f"/env_{int(env_id)}"
    for prim in stage.Traverse():
        path = str(prim.GetPath())
        if token in path:
            return path[: path.index(token) + len(token)]
    return None


def _env_origin_np(env: Any, env_id: int) -> np.ndarray:
    origin = env.scene.env_origins[int(env_id)]
    if hasattr(origin, "detach"):
        origin = origin.detach().cpu().numpy()
    return np.asarray(origin, dtype=np.float64)


def _gf_vec_to_array(vector: Any) -> np.ndarray:
    return np.asarray(
        (float(vector[0]), float(vector[1]), float(vector[2])), dtype=np.float64
    )


__all__ = ["collect_live_collision_meshes"]
