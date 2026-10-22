# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import copy
import fcntl
import hashlib
import json
import re
import shutil
import time
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Iterable
from zipfile import BadZipFile

import numpy as np

from robolab.core.navigation.agent_tool.map_builder import (
    DEFAULT_EXCLUDE_PATTERNS,
    NavigationMapBuildConfig,
    OBSTACLE_POLICY_VERSION,
    ObstacleRecord,
    _classify_record,
    _polygons_from_faces,
    build_navigation_grid_from_records,
    collect_obstacle_records,
)
from robolab.core.navigation.agent_tool.occupancy_grid import OccupancyGrid
from robolab.core.navigation.constants import NAVIGATION_GRID_RESOLUTION


# Bump whenever the persistent record/grid serialization or dynamic overlay
# semantics change. Existing cache files then become deterministic cold misses.
RUNTIME_CACHE_SCHEMA_VERSION = "runtime-navigation-cache-v5-furniture"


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
    # A persistent cache is opt-in so standalone diagnostic callers retain the
    # previous behavior.  The ASPIRE runtime enables it for optimized scenes.
    persistent_cache_dir: str | None = None
    static_seed_cache_dir: str | None = None
    dynamic_object_names: tuple[str, ...] = ()
    dynamic_object_prim_paths: tuple[str, ...] = ()
    # Registered free manipulation props are never navigation obstacles,
    # whether on a support, held, released, or dropped. Jointed fixtures stay.
    excluded_object_names: tuple[str, ...] = ()
    excluded_object_prim_paths: tuple[str, ...] = ()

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


@dataclass
class RuntimeNavigationStaticLayer:
    """Episode-local immutable base; never stores a dynamic obstacle overlay."""

    context: tuple | None = None
    grid: OccupancyGrid | None = None
    records: list[ObstacleRecord] | None = None
    cache_key: str | None = None
    cache_path: Path | None = None


def build_runtime_navigation_map(
    env,
    *,
    env_id: int = 0,
    config: RuntimeNavigationMapConfig | None = None,
    scene: str | None = None,
    static_layer: RuntimeNavigationStaticLayer | None = None,
    carried_object_names: tuple[str, ...] = (),
    carried_object_prim_paths: tuple[str, ...] = (),
) -> tuple[OccupancyGrid, list[ObstacleRecord]]:
    """Build a map, reusing static optimized-scene geometry when available.

    The disk cache deliberately excludes task objects that can move between
    benchmark seeds.  Their current world-state bounding boxes are rasterized
    on a fresh copy on every call, so a cache hit cannot reintroduce an
    object's pose from an earlier movement or previous seed. A runtime may
    retain the static layer in memory for the duration of an immutable scene.
    """
    started = time.perf_counter()
    config = config or RuntimeNavigationMapConfig()
    build_config = config.to_build_config(scene or "<runtime>")
    context = (scene, int(env_id), config)
    memory_hit = (static_layer is not None and static_layer.grid is not None
                  and static_layer.context == context)
    cache_key = static_layer.cache_key if memory_hit else _runtime_cache_key(scene, build_config, config)
    cache_path = None
    static_records: list[ObstacleRecord] | None = None
    cache_status = "disabled"
    seed_status = None
    if memory_hit:
        base_grid = static_layer.grid
        static_records = static_layer.records
        cache_path = static_layer.cache_path
        cache_status = "hit"
    elif cache_key is not None:
        cache_path = Path(config.persistent_cache_dir).expanduser().resolve() / f"navigation_{cache_key}.npz"
        records_path = cache_path.with_suffix(".json")
        lock_path = cache_path.with_suffix(".lock")
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        with lock_path.open("a+") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                if cache_path.is_file() and records_path.is_file():
                    try:
                        base_grid, static_records = _load_static_cache(
                            cache_path, records_path, cache_key, build_config)
                        cache_status = "hit"
                    except (OSError, ValueError, KeyError, TypeError, BadZipFile):
                        static_records = None
                if static_records is None and config.static_seed_cache_dir:
                    seed_path = Path(config.static_seed_cache_dir).expanduser().resolve() / cache_path.name
                    seed_records = seed_path.with_suffix('.json')
                    seed_status = 'missing'
                    if seed_path.is_file() and seed_records.is_file():
                        try:
                            manifest = json.loads((seed_path.parent/'static_seed_manifest.json').read_text())
                            if manifest.get('cache_schema_version') != RUNTIME_CACHE_SCHEMA_VERSION:
                                raise ValueError('Static seed manifest schema mismatch')
                            for source in (seed_path, seed_records):
                                expected = manifest['file_sha256'].get(source.name)
                                digest = hashlib.sha256()
                                with source.open('rb') as stream:
                                    for chunk in iter(lambda: stream.read(1024*1024), b''):
                                        digest.update(chunk)
                                if digest.hexdigest() != expected:
                                    raise ValueError('Static seed file checksum mismatch')
                            base_grid, static_records = _load_static_cache(
                                seed_path, seed_records, cache_key, build_config)
                            # Only complete, validated static pairs are copied.
                            # Source snapshots remain read-only; this run owns
                            # its cache and continues refreshing live overlays.
                            temporary = cache_path.with_name(cache_path.name+'.tmp.npz')
                            shutil.copyfile(seed_path, temporary)
                            temporary.replace(cache_path)
                            temporary_records = records_path.with_suffix('.json.tmp')
                            shutil.copyfile(seed_records, temporary_records)
                            temporary_records.replace(records_path)
                            cache_status = 'hit'
                            seed_status = 'hit'
                        except (OSError, ValueError, KeyError, TypeError, BadZipFile):
                            static_records = None
                            seed_status = 'invalid'
                if static_records is None:
                    parser_name = "runtime"
                    stage_records: list[ObstacleRecord] = []
                    entity_records: list[ObstacleRecord] = []
                    # Optimized task scenes are immutable during an episode.
                    # Parsing the USD file directly avoids the expensive live
                    # Isaac stage BBox traversal on the first Tool call.
                    scene_path = Path(scene).expanduser() if scene else None
                    if config.include_stage_prims and scene_path is not None and scene_path.is_file():
                        try:
                            stage_records, parser_name = collect_obstacle_records(
                                scene_path, build_config
                            )
                            if not stage_records:
                                raise ValueError("offline scene parser returned no records")
                        except Exception:
                            stage_records = _collect_live_stage_records(
                                env, env_id, build_config
                            )
                            parser_name = "runtime_fallback"
                    elif config.include_stage_prims:
                        stage_records = _collect_live_stage_records(env, env_id, build_config)
                    if config.include_scene_entities:
                        entity_records = _collect_scene_entity_records(env, env_id, build_config)
                    static_records = [
                        record for record in _navigation_object_records(stage_records + entity_records, config)
                        if not _is_dynamic_record(record, config)
                    ]
                    if not static_records:
                        raise ValueError("No static geometry records found for navigation map.")
                    base_grid = build_navigation_grid_from_records(
                        static_records,
                        build_config,
                        metadata={
                            "cache": "static",
                            "cache_key": cache_key,
                            "cache_schema_version": RUNTIME_CACHE_SCHEMA_VERSION,
                            "static_parser": parser_name,
                        },
                    )
                    # ``numpy.savez_compressed`` appends ``.npz`` when the
                    # filename does not already have that suffix.
                    temporary = cache_path.with_name(cache_path.name + ".tmp.npz")
                    base_grid.save(temporary)
                    temporary.replace(cache_path)
                    _write_records_atomic(records_path, static_records)
                    cache_status = "miss"
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    else:
        stage_records = (
            _collect_live_stage_records(env, env_id, build_config)
            if config.include_stage_prims else []
        )
        entity_records = (
            _collect_scene_entity_records(env, env_id, build_config)
            if config.include_scene_entities else []
        )
        static_records = _navigation_object_records(stage_records + entity_records, config)
        base_grid = None

    if cache_status == "disabled":
        records = list(static_records or [])
        from .payload import record_is_carried
        raster_records = [record for record in records
            if not (_is_dynamic_record(record, config) and record_is_carried(record,
                carried_object_names, carried_object_prim_paths))]
        sources = []
        if config.include_stage_prims:
            sources.append("live_usd_stage")
        if config.include_scene_entities:
            sources.append("world_state_entities")
        grid = build_navigation_grid_from_records(
            raster_records,
            build_config,
            metadata={
                "scene": scene,
                "parser": "runtime",
                "runtime_sources": sources,
                "runtime_env_id": int(env_id),
                "runtime_build_time_s": time.perf_counter() - started,
                "navigation_cache": {"status": "disabled",
                    "carried_record_count": len(records)-len(raster_records)},
            },
        )
        return grid, records

    assert base_grid is not None
    if static_layer is not None and not memory_hit:
        static_layer.context = context
        static_layer.grid = base_grid
        static_layer.records = static_records
        static_layer.cache_key = cache_key
        static_layer.cache_path = cache_path
    grid = _copy_grid(base_grid)
    dynamic_records = []
    if config.include_scene_entities and _has_dynamic_filter(config):
        dynamic_records = [
            record for record in _navigation_object_records(_collect_scene_entity_records(env, env_id, build_config), config)
            if _is_dynamic_record(record, config)
        ]
        if not dynamic_records and config.include_stage_prims:
            # Some task adapters expose a movable prim without registering a
            # WorldState entity.  Fall back to the live stage for that object,
            # while still using only one source for the dynamic layer.
            dynamic_records = [
                record for record in _navigation_object_records(_collect_live_stage_records(env, env_id, build_config), config)
                if _is_dynamic_record(record, config)
            ]
        from .payload import record_is_carried
        for record in dynamic_records:
            # Only the live dynamic layer can omit a verified carried rigid
            # body. Its geometry belongs to the robot footprint instead.
            if record_is_carried(record, carried_object_names, carried_object_prim_paths):
                continue
            if record.category == "obstacle":
                if record.footprint_xy:
                    for polygon in record.footprint_xy:
                        grid.rasterize_polygon(polygon, layer="occupied")
                else:
                    grid.rasterize_aabb(record.lower_xy, record.upper_xy, layer="occupied")
            elif record.category == "ignored_small":
                grid.rasterize_aabb(record.lower_xy, record.upper_xy, layer="ignored")
        if dynamic_records:
            grid.inflate(build_config.inflation_radius)
    records = list(static_records or []) + dynamic_records
    grid.metadata.update(
        {
            "scene": scene,
            "parser": "runtime",
            "runtime_sources": ["static_navigation_cache", "world_state_dynamic"] if dynamic_records else ["static_navigation_cache"],
            "runtime_env_id": int(env_id),
            "runtime_build_time_s": time.perf_counter() - started,
            "navigation_cache": {
                "status": cache_status,
                "tier": "memory" if memory_hit else "disk",
                "path": str(cache_path) if cache_path is not None else None,
                "key": cache_key,
                "schema_version": RUNTIME_CACHE_SCHEMA_VERSION,
                "dynamic_record_count": len(dynamic_records),
                "carried_record_count": sum(record_is_carried(record,
                    carried_object_names, carried_object_prim_paths) for record in dynamic_records)
                    if dynamic_records else 0,
                "static_seed_status": seed_status,
            },
        }
    )
    return grid, records


def _load_static_cache(grid_path, records_path, cache_key, build_config):
    """Validate a static pair and recover its exact cold-build coordinates."""
    grid = OccupancyGrid.load(grid_path)
    records = _load_records(records_path)
    metadata = grid.metadata
    if (metadata.get('cache_key') != cache_key
            or metadata.get('cache_schema_version') != RUNTIME_CACHE_SCHEMA_VERSION
            or metadata.get('obstacle_policy_version') != OBSTACLE_POLICY_VERSION
            or json.dumps(metadata.get('config'), sort_keys=True, default=str)
            != json.dumps(asdict(build_config), sort_keys=True, default=str)):
        raise ValueError('Static navigation cache key/schema/config mismatch')
    bounds = [r for r in records if r.category in {'obstacle', 'ignored_small'}]
    if not bounds:
        raise ValueError('Static navigation cache has no bounding records')
    lower = np.min(np.asarray([r.lower[:2] for r in bounds]), axis=0)-build_config.map_padding
    upper = np.max(np.asarray([r.upper[:2] for r in bounds]), axis=0)+build_config.map_padding
    size = np.maximum(np.ceil((upper-lower)/build_config.resolution).astype(int), 1)
    if (grid.size_xy != tuple(size)
            or not np.isclose(grid.resolution, build_config.resolution, rtol=1e-6, atol=1e-9)
            or not np.allclose(grid.origin_xy, lower, rtol=0., atol=1e-5)):
        raise ValueError('Static navigation cache grid bounds mismatch')
    # NPZ grid serialization stores resolution/origin in float32. Masks are
    # rasterized at exact configuration/record coordinates. Recover
    # those coordinates so warm dynamic overlays and sweeps match cold ones.
    grid.resolution = float(build_config.resolution)
    grid.origin_xy = tuple(float(v) for v in lower)
    return grid, records


def _has_dynamic_filter(config: RuntimeNavigationMapConfig) -> bool:
    return bool(config.dynamic_object_names or config.dynamic_object_prim_paths)


def _navigation_object_records(records, config):
    """Apply the same semantic exclusion to cold, warm and live sources.

    Match complete prop subtrees, never size-filter individual furniture
    meshes: a thin chair leg or handle is still part of a large obstacle.
    Keep records for diagnostics without rasterizing them into either layer.
    """
    from .payload import record_is_carried
    return [replace(record, category='rejected', reason='free_manipulation_prop')
        if record_is_carried(record, config.excluded_object_names,
                             config.excluded_object_prim_paths) else record
        for record in records]


def _is_dynamic_record(record: ObstacleRecord, config: RuntimeNavigationMapConfig) -> bool:
    names = {str(item).lower() for item in config.dynamic_object_names}
    if record.name.lower() in names:
        return True
    path = record.prim_path.lower().rstrip("/")
    for item in config.dynamic_object_prim_paths:
        subtree = '/' + str(item).lower().strip('/')
        if subtree == '/':
            continue
        # A moving body can have separate handle/visual/collision children.
        # None of that subtree belongs in the immutable static occupancy.
        if path.endswith(subtree) or (subtree + '/') in path:
            return True
    return False


def _runtime_cache_key(
    scene: str | None,
    build_config: NavigationMapBuildConfig,
    config: RuntimeNavigationMapConfig,
) -> str | None:
    if not config.persistent_cache_dir or not scene:
        return None
    path = Path(scene).expanduser()
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    digest.update(path.resolve().as_posix().encode("utf-8"))
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    # Optimized USDA scenes commonly compose referenced USD assets.  Include
    # those payloads when they are discoverable as @asset@ references so a
    # changed dependency cannot silently reuse an old map.
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        text = ""
    for reference in sorted(set(re.findall(r"@([^@]+)@", text))):
        dependency = (path.parent / reference).resolve()
        if dependency.is_file():
            digest.update(dependency.as_posix().encode("utf-8"))
            with dependency.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
    digest.update(OBSTACLE_POLICY_VERSION.encode("utf-8"))
    digest.update(RUNTIME_CACHE_SCHEMA_VERSION.encode("utf-8"))
    digest.update(json.dumps(asdict(build_config), sort_keys=True, default=str).encode("utf-8"))
    digest.update(json.dumps({
        "dynamic_names": sorted(config.dynamic_object_names),
        "dynamic_paths": sorted(config.dynamic_object_prim_paths),
        "excluded_names": sorted(config.excluded_object_names),
        "excluded_paths": sorted(config.excluded_object_prim_paths),
    }, sort_keys=True).encode("utf-8"))
    return digest.hexdigest()[:24]


def _copy_grid(grid: OccupancyGrid) -> OccupancyGrid:
    return OccupancyGrid(
        resolution=grid.resolution,
        origin_xy=grid.origin_xy,
        occupied=copy.deepcopy(grid.occupied),
        inflated=copy.deepcopy(grid.inflated),
        ignored=copy.deepcopy(grid.ignored),
        metadata=dict(grid.metadata),
    )


def _write_records_atomic(path: Path, records: Iterable[ObstacleRecord]) -> None:
    payload = []
    for record in records:
        item = record_to_json(record)
        # Preserve mesh footprints in the persistent cache.  The public
        # diagnostics intentionally expose only the polygon count, while a
        # cached replay must rasterize the exact same footprint as a cold map.
        item["footprint_xy"] = [
            [[float(x), float(y)] for x, y in polygon]
            for polygon in record.footprint_xy
        ]
        payload.append(item)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def _load_records(path: Path) -> list[ObstacleRecord]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise ValueError("navigation cache records must be a list")
    records = []
    for item in payload:
        if not isinstance(item, dict):
            raise ValueError("invalid navigation cache record")
        records.append(
            ObstacleRecord(
                name=str(item["name"]),
                prim_path=str(item["prim_path"]),
                lower=tuple(float(v) for v in item["lower"]),
                upper=tuple(float(v) for v in item["upper"]),
                category=str(item["category"]),
                reason=str(item.get("reason", "")),
                footprint_xy=[
                    [tuple(float(value) for value in point) for point in polygon]
                    for polygon in item.get("footprint_xy", [])
                ],
            )
        )
    return records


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
