# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Iterable

import numpy as np

from robolab.core.navigation.map_builder import (
    DEFAULT_EXCLUDE_PATTERNS,
    NavigationMapBuildConfig,
    ObstacleRecord,
    _classify_record,
    _polygons_from_faces,
    build_navigation_grid_from_records,
)
from robolab.core.navigation.occupancy_grid import OccupancyGrid
from robolab.core.navigation.constants import NAVIGATION_GRID_RESOLUTION


@dataclass(frozen=True)
class RuntimeNavigationMapConfig:
    resolution: float = NAVIGATION_GRID_RESOLUTION
    height_cutoff: float = 1.5
    z_min: float = 0.02
    robot_footprint_radius: float = 0.2
    safety_margin: float = 0.10
    map_padding: float = 0.50
    min_xy_area: float = 0.0025
    min_volume: float = 0.0005
    compact_mesh_aabb_max_area: float = 1.0
    floor_z: float = 0.0
    floor_max_thickness: float = 0.08
    exclude_patterns: tuple[str, ...] = DEFAULT_EXCLUDE_PATTERNS
    include_stage_prims: bool = True
    include_scene_entities: bool = True

    def to_build_config(self, scene: str = "<runtime>") -> NavigationMapBuildConfig:
        return NavigationMapBuildConfig(
            scene=scene,
            resolution=self.resolution,
            height_cutoff=self.height_cutoff,
            z_min=self.z_min,
            robot_footprint_radius=self.robot_footprint_radius,
            safety_margin=self.safety_margin,
            map_padding=self.map_padding,
            min_xy_area=self.min_xy_area,
            min_volume=self.min_volume,
            compact_mesh_aabb_max_area=self.compact_mesh_aabb_max_area,
            floor_z=self.floor_z,
            floor_max_thickness=self.floor_max_thickness,
            exclude_patterns=self.exclude_patterns,
        )


def build_runtime_navigation_map(
    env,
    *,
    env_id: int = 0,
    config: RuntimeNavigationMapConfig | None = None,
    scene: str | None = None,
) -> tuple[OccupancyGrid, list[ObstacleRecord]]:
    """Build an occupancy grid from the current simulation state for one env."""
    started = time.perf_counter()
    config = config or RuntimeNavigationMapConfig()
    build_config = config.to_build_config(scene or "<runtime>")
    records: list[ObstacleRecord] = []
    sources: list[str] = []

    if config.include_stage_prims:
        stage_records = _collect_live_stage_records(env, env_id, build_config)
        records.extend(stage_records)
        if stage_records:
            sources.append("live_usd_stage")

    if config.include_scene_entities:
        entity_records = _collect_scene_entity_records(env, env_id, build_config)
        records.extend(entity_records)
        if entity_records:
            sources.append("world_state_entities")

    grid = build_navigation_grid_from_records(
        records,
        build_config,
        metadata={
            "scene": scene,
            "parser": "runtime",
            "runtime_sources": sources,
            "runtime_env_id": int(env_id),
            "runtime_build_time_s": time.perf_counter() - started,
        },
    )
    return grid, records


def runtime_config_from_step(step) -> RuntimeNavigationMapConfig:
    return RuntimeNavigationMapConfig(
        resolution=float(
            step.params.get(
                "map_resolution",
                step.params.get("resolution", NAVIGATION_GRID_RESOLUTION),
            )
        ),
        height_cutoff=float(step.params.get("height_cutoff", 1.5)),
        z_min=float(step.params.get("z_min", 0.02)),
        robot_footprint_radius=float(step.params.get("robot_footprint_radius", 0.2)),
        safety_margin=float(step.params.get("safety_margin", 0.10)),
        map_padding=float(step.params.get("map_padding", 0.50)),
        min_xy_area=float(step.params.get("min_xy_area", 0.0025)),
        min_volume=float(step.params.get("min_volume", 0.0005)),
        compact_mesh_aabb_max_area=float(step.params.get("compact_mesh_aabb_max_area", 1.0)),
        floor_z=float(step.params.get("floor_z", 0.0)),
        floor_max_thickness=float(step.params.get("floor_max_thickness", 0.08)),
        include_stage_prims=not bool(step.params.get("no_stage_prims", False)),
        include_scene_entities=not bool(step.params.get("no_scene_entities", False)),
    )


def target_record_from_runtime_records(
    records: Iterable[ObstacleRecord],
    query: str,
    *,
    include_rejected: bool = True,
) -> tuple[ObstacleRecord, list[ObstacleRecord]]:
    query_lower = str(query).lower()
    matches = [
        record
        for record in records
        if query_lower in f"{record.prim_path}/{record.name}".lower()
        and (include_rejected or record.category != "rejected")
    ]
    if not matches:
        raise ValueError(f"No runtime object record matching {query!r}.")
    matches.sort(key=_record_sort_key)
    return matches[0], matches


def record_to_json(record: ObstacleRecord) -> dict[str, Any]:
    return {
        "name": record.name,
        "prim_path": record.prim_path,
        "lower": list(record.lower),
        "upper": list(record.upper),
        "size": list(record.size),
        "category": record.category,
        "reason": record.reason,
        "footprint_polygon_count": len(record.footprint_xy),
        "rasterization": "mesh_footprint" if record.footprint_xy else "aabb",
    }


def _collect_live_stage_records(env, env_id: int, config: NavigationMapBuildConfig) -> list[ObstacleRecord]:
    try:
        import omni.usd
        from pxr import Gf, Usd, UsdGeom
    except ModuleNotFoundError:
        return []

    stage = omni.usd.get_context().get_stage()
    if stage is None:
        return []

    env_prefix = _find_env_prim_prefix(stage, env_id)
    origin = _env_origin_np(env, env_id)
    cache = UsdGeom.BBoxCache(
        Usd.TimeCode.Default(),
        includedPurposes=[UsdGeom.Tokens.default_, UsdGeom.Tokens.render, UsdGeom.Tokens.proxy],
    )
    xform_cache = UsdGeom.XformCache(Usd.TimeCode.Default())
    records: list[ObstacleRecord] = []
    for prim in stage.TraverseAll():
        if not prim.IsValid() or not prim.IsActive():
            continue
        prim_path = str(prim.GetPath())
        if env_prefix and not prim_path.startswith(env_prefix):
            continue
        if not prim.IsA(UsdGeom.Boundable):
            continue
        imageable = UsdGeom.Imageable(prim)
        if imageable and imageable.ComputeVisibility() == UsdGeom.Tokens.invisible:
            continue
        bound = cache.ComputeWorldBound(prim)
        range3d = bound.ComputeAlignedRange()
        if range3d.IsEmpty():
            continue
        lower = np.array(range3d.GetMin(), dtype=float) - origin
        upper = np.array(range3d.GetMax(), dtype=float) - origin
        footprint_xy = []
        if prim.IsA(UsdGeom.Mesh):
            mesh = UsdGeom.Mesh(prim)
            points = mesh.GetPointsAttr().Get()
            face_counts = mesh.GetFaceVertexCountsAttr().Get()
            face_indices = mesh.GetFaceVertexIndicesAttr().Get()
            if (
                points is not None
                and face_counts is not None
                and face_indices is not None
                and len(points) > 0
                and len(face_counts) > 0
                and len(face_indices) > 0
            ):
                matrix = xform_cache.GetLocalToWorldTransform(prim)
                world_points = np.array(
                    [
                        _gf_vec_to_array(matrix.Transform(Gf.Vec3d(float(point[0]), float(point[1]), float(point[2])))) - origin
                        for point in points
                    ],
                    dtype=float,
                )
                footprint_xy = _polygons_from_faces(world_points, face_counts, face_indices, config)
        records.append(
            _classify_record(
                str(prim.GetName()),
                prim_path,
                tuple(float(v) for v in lower),
                tuple(float(v) for v in upper),
                config,
                footprint_xy=footprint_xy,
            )
        )
    return records


def _collect_scene_entity_records(env, env_id: int, config: NavigationMapBuildConfig) -> list[ObstacleRecord]:
    try:
        from robolab.core.world.world_state import get_world
    except ModuleNotFoundError:
        return []

    world = get_world(env)
    records: list[ObstacleRecord] = []
    for name in sorted(world.entities.keys()):
        if name == "scene":
            continue
        try:
            corners, _ = world.get_bbox(name, env_id=env_id)
        except Exception:
            continue
        points = np.array([[float(point[0]), float(point[1]), float(point[2])] for point in corners], dtype=float)
        if points.size == 0:
            continue
        prim_path = _entity_prim_path(world, name, env_id)
        records.append(
            _classify_record(
                str(name),
                prim_path,
                tuple(float(v) for v in points.min(axis=0)),
                tuple(float(v) for v in points.max(axis=0)),
                config,
            )
        )
    return records


def _entity_prim_path(world, name: str, env_id: int) -> str:
    try:
        return str(world._get_prim(name, env_id=env_id).GetPath())
    except Exception:
        try:
            body = world.get_body(name)
            return str(getattr(getattr(body, "cfg", None), "prim_path", name))
        except Exception:
            return name


def _find_env_prim_prefix(stage, env_id: int) -> str | None:
    expected = f"/World/envs/env_{int(env_id)}"
    if stage.GetPrimAtPath(expected).IsValid():
        return expected
    token = f"/env_{int(env_id)}"
    for prim in stage.Traverse():
        path = str(prim.GetPath())
        if token in path:
            return path[: path.index(token) + len(token)]
    return None


def _env_origin_np(env, env_id: int) -> np.ndarray:
    origin = env.scene.env_origins[int(env_id)]
    if hasattr(origin, "detach"):
        origin = origin.detach().cpu().numpy()
    return np.asarray(origin, dtype=float)


def _gf_vec_to_array(vec) -> np.ndarray:
    return np.array((float(vec[0]), float(vec[1]), float(vec[2])), dtype=float)


def _record_sort_key(record: ObstacleRecord) -> tuple[int, float, str]:
    category_rank = 0 if record.category in {"obstacle", "ignored_small"} else 1
    size = record.size
    volume = float(size[0]) * float(size[1]) * float(size[2])
    return category_rank, -volume, record.prim_path
