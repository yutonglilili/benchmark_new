# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable

import numpy as np

from robolab.core.navigation.constants import NAVIGATION_GRID_RESOLUTION

from robolab.core.navigation.agent_tool.occupancy_grid import OccupancyGrid


DEFAULT_EXCLUDE_PATTERNS = (
    r"\bground\b",
    r"\bfloor\b",
    r"\bceiling\b",
    r"\bcamera\b",
    r"\blight\b",
    r"\blooks?\b",
    r"\bmaterial\b",
    r"\bvisuals?\b",
    r"\blift2_mount\b",
    r"\blift2_mount_bbox\b",
    r"\brobot\b",
)

OBSTACLE_POLICY_VERSION = "height_band_keep_small_v3"


@dataclass(frozen=True)
class NavigationMapBuildConfig:
    scene: str
    resolution: float = NAVIGATION_GRID_RESOLUTION
    height_cutoff: float = 1.5
    z_min: float = 0.02
    robot_footprint_radius: float = 0.38
    safety_margin: float = 0.10
    map_padding: float = 0.50
    min_xy_area: float = 0.0025
    min_volume: float = 0.0005
    compact_mesh_aabb_max_area: float = 1.0
    floor_z: float = 0.0
    floor_max_thickness: float = 0.08
    exclude_patterns: tuple[str, ...] = DEFAULT_EXCLUDE_PATTERNS

    @property
    def inflation_radius(self) -> float:
        return self.robot_footprint_radius + self.safety_margin


@dataclass
class ObstacleRecord:
    name: str
    prim_path: str
    lower: tuple[float, float, float]
    upper: tuple[float, float, float]
    category: str
    reason: str
    footprint_xy: list[list[tuple[float, float]]] = field(default_factory=list)

    @property
    def lower_xy(self) -> tuple[float, float]:
        return self.lower[0], self.lower[1]

    @property
    def upper_xy(self) -> tuple[float, float]:
        return self.upper[0], self.upper[1]

    @property
    def size(self) -> tuple[float, float, float]:
        return tuple(max(0.0, self.upper[i] - self.lower[i]) for i in range(3))


def build_navigation_map(config: NavigationMapBuildConfig) -> tuple[OccupancyGrid, list[ObstacleRecord]]:
    scene_path = _resolve_scene_path(config.scene)
    records, parser_name = collect_obstacle_records(scene_path, config)
    grid = build_navigation_grid_from_records(records, config)
    grid.metadata.update(
        {
            "scene": str(scene_path),
            "scene_sha1": _sha1(scene_path),
            "parser": parser_name,
            "obstacle_policy_version": OBSTACLE_POLICY_VERSION,
            "config": asdict(config) | {"scene": str(scene_path)},
        }
    )
    return grid, records


def build_navigation_grid_from_records(
    records: Iterable[ObstacleRecord],
    config: NavigationMapBuildConfig,
    *,
    metadata: dict | None = None,
) -> OccupancyGrid:
    records = list(records)
    bounds_records = [record for record in records if record.category in {"obstacle", "ignored_small"}]
    if not bounds_records:
        raise ValueError("No geometry records found for navigation map.")

    bounds = _compute_map_bounds(bounds_records, config.map_padding)
    grid = _make_grid(bounds, config.resolution)
    kept_records = []
    ignored_records = []
    for record in records:
        if record.category == "obstacle":
            _rasterize_record(grid, record, layer="occupied")
            kept_records.append(record)
        elif record.category == "ignored_small":
            _rasterize_record(grid, record, layer="ignored")
            ignored_records.append(record)

    grid.inflate(config.inflation_radius)
    grid.metadata.update(
        {
            "obstacle_policy_version": OBSTACLE_POLICY_VERSION,
            "config": asdict(config),
            "num_records": len(records),
            "num_obstacles": len(kept_records),
            "num_ignored_small": len(ignored_records),
            "num_rejected": len(records) - len(kept_records) - len(ignored_records),
        }
    )
    if metadata:
        grid.metadata.update(metadata)
    return grid


def collect_obstacle_records(scene_path: str | Path, config: NavigationMapBuildConfig) -> tuple[list[ObstacleRecord], str]:
    scene_path = Path(scene_path)
    try:
        return _collect_obstacles_with_pxr(scene_path, config), "pxr"
    except ModuleNotFoundError as exc:
        if exc.name != "pxr":
            raise
    if scene_path.suffix.lower() != ".usda":
        raise RuntimeError(
            "pxr is unavailable, and the fallback parser only supports ASCII .usda files. "
            f"Cannot parse {scene_path}"
        )
    return _collect_obstacles_from_ascii_usda(scene_path, config), "ascii_usda_fallback"


def save_records(records: Iterable[ObstacleRecord], path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = [
        {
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
        for record in records
    ]
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


def default_output_stem(scene_path: str | Path, config: NavigationMapBuildConfig) -> str:
    scene_path = _resolve_scene_path(scene_path)
    digest = hashlib.sha1(
        json.dumps(
            {
                "scene": str(scene_path.resolve()),
                "scene_sha1": _sha1(scene_path),
                "resolution": config.resolution,
                "height_cutoff": config.height_cutoff,
                "robot_footprint_radius": config.robot_footprint_radius,
                "safety_margin": config.safety_margin,
                "z_min": config.z_min,
                "compact_mesh_aabb_max_area": config.compact_mesh_aabb_max_area,
                "obstacle_policy_version": OBSTACLE_POLICY_VERSION,
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()[:10]
    return f"{scene_path.stem}_{digest}"


def _collect_obstacles_with_pxr(scene_path: Path, config: NavigationMapBuildConfig, *, mesh_cache=None) -> list[ObstacleRecord]:
    from pxr import Gf, Usd, UsdGeom

    stage = Usd.Stage.Open(str(scene_path))
    if stage is None:
        raise ValueError(f"Failed to open USD stage: {scene_path}")
    stage.Load()
    cache = UsdGeom.BBoxCache(
        Usd.TimeCode.Default(),
        includedPurposes=[UsdGeom.Tokens.default_, UsdGeom.Tokens.render, UsdGeom.Tokens.proxy],
    )
    xform_cache = UsdGeom.XformCache(Usd.TimeCode.Default())
    records = []
    for prim in stage.TraverseAll():
        if not prim.IsValid() or not prim.IsActive():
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
        lower = _gf_vec_to_tuple(range3d.GetMin())
        upper = _gf_vec_to_tuple(range3d.GetMax())
        footprint_xy = []
        # Compact footprints are discarded by _classify_record anyway.
        if prim.IsA(UsdGeom.Mesh) and not _should_rasterize_compact_mesh_as_aabb(
                np.subtract(upper, lower), config):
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
                # Offline seed batches share meshes. Always recompute bounds,
                # visibility and classification from the composed seed stage.
                if mesh_cache is not None:
                    digest = hashlib.sha256()
                    for array in (points, face_counts, face_indices, matrix):
                        digest.update(np.asarray(array).tobytes())
                    key = (digest.digest(), config.z_min, config.height_cutoff, config.min_xy_area)
                    footprint_xy = mesh_cache.get(key)
                if mesh_cache is None or footprint_xy is None:
                    world_points = np.array(
                        [
                            _gf_vec_to_tuple(matrix.Transform(Gf.Vec3d(float(point[0]), float(point[1]), float(point[2]))))
                            for point in points
                        ],
                        dtype=float,
                    )
                    footprint_xy = _polygons_from_faces(world_points, face_counts, face_indices, config)
                    if mesh_cache is not None:
                        mesh_cache[key] = footprint_xy
        records.append(
            _classify_record(
                str(prim.GetName()),
                str(prim.GetPath()),
                lower,
                upper,
                config,
                footprint_xy=footprint_xy,
            )
        )
    return records


def _collect_obstacles_from_ascii_usda(scene_path: Path, config: NavigationMapBuildConfig) -> list[ObstacleRecord]:
    """Small fallback parser for inline ASCII Blender-style USDA.

    This is intentionally conservative and only composes inline ASCII payloads.
    Use an Isaac/Omniverse Python environment with pxr for production maps.
    """

    return _parse_ascii_usda_file(scene_path, config, base_stack=[], visited=set(), depth=0)


def _parse_ascii_usda_file(
    scene_path: Path,
    config: NavigationMapBuildConfig,
    *,
    base_stack: list[dict],
    visited: set[Path],
    depth: int,
) -> list[ObstacleRecord]:
    if depth > 4:
        return []
    scene_path = scene_path.resolve()
    if scene_path in visited:
        return []
    visited.add(scene_path)
    records: list[ObstacleRecord] = []
    stack: list[dict] = [dict(node) for node in base_stack]
    pending_prim: dict | None = None
    extent_re = re.compile(r"extent\s*=\s*\[\(([^)]*)\),\s*\(([^)]*)\)\]")
    def_re = re.compile(r'\b(?:def|over)\s+(?:(\w+)\s+)?"([^"]+)"')
    payload_re = re.compile(r"\bpayload\s*=\s*@([^@]+)@")
    translate_re = re.compile(r"xformOp:translate\s*=\s*\(([^)]*)\)")
    scale_re = re.compile(r"xformOp:scale\s*=\s*\(([^)]*)\)")
    points_re = re.compile(r"point3f\[\]\s+points\s*=\s*\[(.*)\]")
    face_counts_re = re.compile(r"int\[\]\s+faceVertexCounts\s*=\s*\[(.*)\]")
    face_indices_re = re.compile(r"int\[\]\s+faceVertexIndices\s*=\s*\[(.*)\]")

    lines = scene_path.read_text(errors="replace").splitlines()
    for sublayer_path in _iter_ascii_sublayer_paths(scene_path, lines):
        records.extend(
            _parse_ascii_usda_file(
                sublayer_path,
                config,
                base_stack=base_stack,
                visited=visited,
                depth=depth + 1,
            )
        )

    for raw_line in lines:
        line = raw_line.strip()
        match = def_re.search(line)
        if match:
            pending_prim = {
                "type": match.group(1) or "",
                "name": match.group(2),
                "translate": np.zeros(3, dtype=float),
                "scale": np.ones(3, dtype=float),
                "extent": None,
                "points": None,
                "face_counts": None,
                "face_indices": None,
                "payload": None,
            }
        payload_match = payload_re.search(line)
        if payload_match:
            if pending_prim is not None:
                pending_prim["payload"] = payload_match.group(1)
            elif stack:
                stack[-1]["payload"] = payload_match.group(1)
        if "{" in line:
            for _ in range(line.count("{")):
                if pending_prim is not None:
                    parent_path = stack[-1]["path"] if stack else ""
                    pending_prim["path"] = f"{parent_path}/{pending_prim['name']}"
                    stack.append(pending_prim)
                    pending_prim = None
                else:
                    stack.append(
                        {
                            "type": "",
                            "name": "",
                            "path": stack[-1]["path"] if stack else "",
                            "translate": np.zeros(3),
                            "scale": np.ones(3),
                            "extent": None,
                            "points": None,
                            "face_counts": None,
                            "face_indices": None,
                            "payload": None,
                        }
                    )
        if stack:
            current = stack[-1]
            if translate_re.search(line):
                current["translate"] = np.array(_parse_vec(translate_re.search(line).group(1)), dtype=float)
            if scale_re.search(line):
                current["scale"] = np.array(_parse_vec(scale_re.search(line).group(1)), dtype=float)
            extent_match = extent_re.search(line)
            if extent_match:
                current["extent"] = (
                    np.array(_parse_vec(extent_match.group(1)), dtype=float),
                    np.array(_parse_vec(extent_match.group(2)), dtype=float),
                )
            points_match = points_re.search(line)
            if points_match:
                current["points"] = _parse_points(points_match.group(1))
            face_counts_match = face_counts_re.search(line)
            if face_counts_match:
                current["face_counts"] = _parse_int_list(face_counts_match.group(1))
            face_indices_match = face_indices_re.search(line)
            if face_indices_match:
                current["face_indices"] = _parse_int_list(face_indices_match.group(1))
        if "}" in line:
            for _ in range(line.count("}")):
                if not stack:
                    break
                prim = stack.pop()
                payload = prim.get("payload")
                if payload:
                    payload_path = _resolve_ascii_payload_path(scene_path, str(payload))
                    if payload_path is not None:
                        records.extend(
                            _parse_ascii_usda_file(
                                payload_path,
                                config,
                                base_stack=[*stack, prim],
                                visited=visited,
                                depth=depth + 1,
                            )
                        )
                if prim.get("extent") is None:
                    continue
                lower_local, upper_local = prim["extent"]
                lower, upper = _compose_ascii_aabb(stack, prim, lower_local, upper_local)
                footprint_xy = []
                if prim.get("points") is not None and prim.get("face_counts") and prim.get("face_indices"):
                    world_points = _compose_ascii_points(stack, prim, np.asarray(prim["points"], dtype=float))
                    footprint_xy = _polygons_from_faces(world_points, prim["face_counts"], prim["face_indices"], config)
                records.append(
                    _classify_record(
                        str(prim["name"]),
                        str(prim["path"]),
                        tuple(float(v) for v in lower),
                        tuple(float(v) for v in upper),
                        config,
                        footprint_xy=footprint_xy,
                    )
                )
    return records


def _classify_record(
    name: str,
    prim_path: str,
    lower: tuple[float, float, float],
    upper: tuple[float, float, float],
    config: NavigationMapBuildConfig,
    *,
    footprint_xy: list[list[tuple[float, float]]] | None = None,
) -> ObstacleRecord:
    lower_arr = np.minimum(np.asarray(lower, dtype=float), np.asarray(upper, dtype=float))
    upper_arr = np.maximum(np.asarray(lower, dtype=float), np.asarray(upper, dtype=float))
    size = upper_arr - lower_arr
    text = f"{prim_path}/{name}".lower()
    category, reason = "obstacle", "height_overlap"
    if any(re.search(pattern, text) for pattern in config.exclude_patterns):
        category, reason = "rejected", "exclude_pattern"
    elif upper_arr[2] < config.z_min or lower_arr[2] > config.height_cutoff:
        category, reason = "rejected", "outside_height_band"
    elif lower_arr[2] <= config.floor_z + config.floor_max_thickness and upper_arr[2] <= config.floor_z + config.floor_max_thickness:
        category, reason = "rejected", "floor_like_thin_surface"
    footprint = footprint_xy or []
    if footprint and _should_rasterize_compact_mesh_as_aabb(size, config):
        footprint = []
    return ObstacleRecord(
        name=name,
        prim_path=prim_path,
        lower=tuple(float(v) for v in lower_arr),
        upper=tuple(float(v) for v in upper_arr),
        category=category,
        reason=reason,
        footprint_xy=footprint,
    )


def _compose_ascii_aabb(stack: list[dict], prim: dict, lower: np.ndarray, upper: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    corners = np.array(
        [
            [x, y, z]
            for x in (lower[0], upper[0])
            for y in (lower[1], upper[1])
            for z in (lower[2], upper[2])
        ],
        dtype=float,
    )
    chain = [*stack, prim]
    for node in reversed(chain):
        corners = corners * np.asarray(node.get("scale", np.ones(3)), dtype=float)
        corners = corners + np.asarray(node.get("translate", np.zeros(3)), dtype=float)
    return corners.min(axis=0), corners.max(axis=0)


def _compose_ascii_points(stack: list[dict], prim: dict, points: np.ndarray) -> np.ndarray:
    world_points = np.asarray(points, dtype=float).copy()
    chain = [*stack, prim]
    for node in reversed(chain):
        world_points = world_points * np.asarray(node.get("scale", np.ones(3)), dtype=float)
        world_points = world_points + np.asarray(node.get("translate", np.zeros(3)), dtype=float)
    return world_points


def _rasterize_record(grid: OccupancyGrid, record: ObstacleRecord, *, layer: str) -> None:
    if record.footprint_xy:
        grid.rasterize_polygons(record.footprint_xy, layer=layer)
        return
    grid.rasterize_aabb(record.lower_xy, record.upper_xy, layer=layer)


def _polygons_from_faces(
    points_world: np.ndarray,
    face_counts: Iterable[int],
    face_indices: Iterable[int],
    config: NavigationMapBuildConfig,
) -> list[list[tuple[float, float]]]:
    points_world = np.asarray(points_world, dtype=float)
    indices = list(int(index) for index in face_indices)
    polygons: list[list[tuple[float, float]]] = []
    cursor = 0
    min_area = max(config.min_xy_area * 0.05, 1e-6)
    for raw_count in face_counts:
        count = int(raw_count)
        face = indices[cursor:cursor + count]
        cursor += count
        if count < 3 or len(face) != count:
            continue
        if min(face) < 0 or max(face) >= len(points_world):
            continue
        vertices = points_world[face]
        z_min = float(np.min(vertices[:, 2]))
        z_max = float(np.max(vertices[:, 2]))
        if z_max < config.z_min or z_min > config.height_cutoff:
            continue
        polygon_xy = [(float(vertex[0]), float(vertex[1])) for vertex in vertices]
        if _polygon_area_xy(polygon_xy) < min_area:
            continue
        polygons.append(polygon_xy)
    return polygons


def _polygon_area_xy(points: list[tuple[float, float]]) -> float:
    if len(points) < 3:
        return 0.0
    area = 0.0
    for index, (x0, y0) in enumerate(points):
        x1, y1 = points[(index + 1) % len(points)]
        area += x0 * y1 - x1 * y0
    return abs(area) * 0.5


def _parse_points(raw: str) -> list[tuple[float, float, float]]:
    return [_parse_vec(match) for match in re.findall(r"\(([^)]*)\)", raw)]


def _parse_int_list(raw: str) -> list[int]:
    if not raw.strip():
        return []
    return [int(part.strip()) for part in raw.split(",") if part.strip()]


def _should_rasterize_compact_mesh_as_aabb(size: np.ndarray, config: NavigationMapBuildConfig) -> bool:
    if config.compact_mesh_aabb_max_area <= 0.0:
        return False
    xy_area = float(max(0.0, size[0]) * max(0.0, size[1]))
    # Area alone classifies long, thin multipart walls as compact and fills
    # their doorways. Keep their face projections while retaining conservative
    # bounding boxes for furniture whose two horizontal dimensions are small.
    max_extent = float(np.sqrt(config.compact_mesh_aabb_max_area))
    return xy_area <= config.compact_mesh_aabb_max_area and max(size[:2]) <= max_extent


def _resolve_ascii_payload_path(scene_path: Path, payload: str) -> Path | None:
    payload_path = (scene_path.parent / payload).resolve()
    if not payload_path.exists() or payload_path.suffix.lower() != ".usda":
        return None
    try:
        with payload_path.open("rb") as handle:
            if handle.read(16).startswith(b"PXR-USDC"):
                return None
    except OSError:
        return None
    return payload_path


def _iter_ascii_sublayer_paths(scene_path: Path, lines: list[str]) -> Iterable[Path]:
    in_sublayers = False
    for raw_line in lines:
        line = raw_line.strip()
        if "subLayers" in line and "[" in line:
            in_sublayers = True
        if in_sublayers:
            for asset_path in re.findall(r"@([^@]+)@", line):
                resolved = _resolve_ascii_payload_path(scene_path, asset_path)
                if resolved is not None:
                    yield resolved
        if in_sublayers and "]" in line:
            in_sublayers = False


def _compute_map_bounds(records: list[ObstacleRecord], padding: float) -> tuple[float, float, float, float]:
    lowers = np.array([record.lower for record in records], dtype=float)
    uppers = np.array([record.upper for record in records], dtype=float)
    x0 = float(np.min(lowers[:, 0]) - padding)
    y0 = float(np.min(lowers[:, 1]) - padding)
    x1 = float(np.max(uppers[:, 0]) + padding)
    y1 = float(np.max(uppers[:, 1]) + padding)
    return x0, y0, x1, y1


def _make_grid(bounds: tuple[float, float, float, float], resolution: float) -> OccupancyGrid:
    x0, y0, x1, y1 = bounds
    width = max(1, int(math.ceil((x1 - x0) / resolution)))
    height = max(1, int(math.ceil((y1 - y0) / resolution)))
    return OccupancyGrid(
        resolution=resolution,
        origin_xy=(x0, y0),
        occupied=np.zeros((height, width), dtype=bool),
        ignored=np.zeros((height, width), dtype=bool),
    )


def _resolve_scene_path(scene: str | Path) -> Path:
    path = Path(scene)
    if path.exists():
        return path.resolve()
    try:
        from robolab.constants import SCENE_DIR
        from robolab.core.scenes.utils import find_scene_file

        resolved = Path(find_scene_file(str(scene), SCENE_DIR))
        if resolved.exists():
            return resolved.resolve()
    except Exception:
        pass
    raise FileNotFoundError(f"Scene USD not found: {scene}")


def _sha1(path: str | Path) -> str:
    digest = hashlib.sha1()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _gf_vec_to_tuple(vec) -> tuple[float, float, float]:
    return float(vec[0]), float(vec[1]), float(vec[2])


def _parse_vec(raw: str) -> tuple[float, float, float]:
    values = [float(part.strip()) for part in raw.split(",")]
    if len(values) != 3:
        raise ValueError(f"Expected 3-vector, got {raw!r}")
    return values[0], values[1], values[2]
