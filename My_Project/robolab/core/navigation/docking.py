# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable

import numpy as np
from PIL import Image, ImageDraw

from robolab.core.navigation.occupancy_grid import OccupancyGrid


@dataclass(frozen=True)
class DockingConfig:
    stand_off_min: float = 0.1
    stand_off_max: float = 0.5
    preferred_stand_off: float = 0.70
    angular_samples: int = 72
    radial_samples: int = 6
    min_clearance: float = 0.0
    clearance_score_cap: float = 0.60
    distance_weight: float = 1.0
    clearance_weight: float = 0.35
    start_distance_weight: float = 0.05


@dataclass(frozen=True)
class DockingTarget:
    label: str
    xy: tuple[float, float]
    z: float | None = None
    lower: tuple[float, float, float] | None = None
    upper: tuple[float, float, float] | None = None
    radius: float = 0.0
    source: dict[str, Any] = field(default_factory=dict)

    @property
    def half_extents_xy(self) -> tuple[float, float]:
        if self.lower is None or self.upper is None:
            return self.radius, self.radius
        half_x = abs(float(self.upper[0]) - float(self.lower[0])) * 0.5
        half_y = abs(float(self.upper[1]) - float(self.lower[1])) * 0.5
        return max(half_x, self.radius), max(half_y, self.radius)


@dataclass(frozen=True)
class DockingCandidate:
    xy: tuple[float, float]
    yaw: float
    cell: tuple[int, int]
    stand_off: float
    target_distance: float
    clearance: float
    score: float

    @property
    def yaw_degrees(self) -> float:
        return math.degrees(self.yaw)


def find_docking_pose(
    grid: OccupancyGrid,
    target: DockingTarget,
    config: DockingConfig,
    *,
    start_xy: tuple[float, float] | None = None,
) -> tuple[DockingCandidate | None, list[DockingCandidate]]:
    _validate_config(config)
    clearance = _compute_clearance_map(grid)
    candidates: list[DockingCandidate] = []
    center = np.asarray(target.xy, dtype=float)
    half_x, half_y = target.half_extents_xy

    for angle in np.linspace(0.0, 2.0 * math.pi, num=config.angular_samples, endpoint=False):
        direction = np.array([math.cos(angle), math.sin(angle)], dtype=float)
        boundary_distance = _ray_to_target_boundary_distance(direction, half_x, half_y)
        for stand_off in np.linspace(config.stand_off_min, config.stand_off_max, num=config.radial_samples):
            xy = center + direction * (boundary_distance + float(stand_off))
            cell = grid.world_to_grid((float(xy[0]), float(xy[1])), clamp=False)
            if not grid.is_free(cell, inflated=True):
                continue
            candidate_clearance = float(clearance[cell[0], cell[1]])
            if candidate_clearance < config.min_clearance:
                continue
            target_distance = float(np.linalg.norm(center - xy))
            yaw = math.atan2(center[1] - xy[1], center[0] - xy[0])
            score = _score_candidate(
                stand_off=float(stand_off),
                clearance=candidate_clearance,
                xy=(float(xy[0]), float(xy[1])),
                config=config,
                start_xy=start_xy,
            )
            candidates.append(
                DockingCandidate(
                    xy=(float(xy[0]), float(xy[1])),
                    yaw=_normalize_angle(yaw),
                    cell=cell,
                    stand_off=float(stand_off),
                    target_distance=target_distance,
                    clearance=candidate_clearance,
                    score=score,
                )
            )

    candidates.sort(key=lambda item: item.score, reverse=True)
    best = candidates[0] if candidates else None
    return best, candidates


def target_from_xy(
    x: float,
    y: float,
    *,
    z: float | None = None,
    label: str = "target",
    radius: float = 0.0,
    lower: tuple[float, float, float] | None = None,
    upper: tuple[float, float, float] | None = None,
) -> DockingTarget:
    if lower is not None and upper is not None:
        x = (float(lower[0]) + float(upper[0])) * 0.5
        y = (float(lower[1]) + float(upper[1])) * 0.5
        z = (float(lower[2]) + float(upper[2])) * 0.5
    return DockingTarget(label=label, xy=(float(x), float(y)), z=z, lower=lower, upper=upper, radius=float(radius))


def target_from_object_records(
    objects_path: str | Path,
    query: str,
    *,
    include_rejected: bool = True,
) -> tuple[DockingTarget, list[dict[str, Any]]]:
    records = json.loads(Path(objects_path).read_text())
    query_lower = query.lower()
    matches = [
        record
        for record in records
        if query_lower in f"{record.get('prim_path', '')}/{record.get('name', '')}".lower()
        and (include_rejected or record.get("category") != "rejected")
    ]
    if not matches:
        raise ValueError(f"No object record matching {query!r} in {objects_path}")
    matches.sort(key=_object_record_sort_key)
    record = matches[0]
    lower = tuple(float(v) for v in record["lower"])
    upper = tuple(float(v) for v in record["upper"])
    xy = ((lower[0] + upper[0]) * 0.5, (lower[1] + upper[1]) * 0.5)
    z = (lower[2] + upper[2]) * 0.5
    target = DockingTarget(
        label=str(record.get("name") or query),
        xy=xy,
        z=z,
        lower=lower,
        upper=upper,
        source={
            "objects_path": str(objects_path),
            "query": query,
            "selected_record": record,
        },
    )
    return target, matches


def write_docking_result(
    path: str | Path,
    *,
    map_path: str | Path,
    target: DockingTarget,
    config: DockingConfig,
    best: DockingCandidate | None,
    candidates: Iterable[DockingCandidate],
    max_candidates: int = 50,
) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    candidates_list = list(candidates)
    payload = {
        "map": str(map_path),
        "target": _target_to_json(target),
        "config": asdict(config),
        "num_candidates": len(candidates_list),
        "best": _candidate_to_json(best) if best is not None else None,
        "candidates": [_candidate_to_json(candidate) for candidate in candidates_list[:max_candidates]],
    }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


def render_docking_debug(
    grid: OccupancyGrid,
    path: str | Path,
    *,
    target: DockingTarget,
    best: DockingCandidate | None,
    candidates: Iterable[DockingCandidate],
    max_candidates: int = 80,
    max_pixels: int = 2200,
) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    image = np.full((grid.height, grid.width, 3), 255, dtype=np.uint8)
    if grid.inflated is not None:
        image[grid.inflated] = (185, 185, 185)
    image[grid.occupied] = (20, 20, 20)
    if grid.ignored is not None:
        image[grid.ignored & ~grid.occupied] = (220, 190, 120)
    image = np.flipud(image)

    scale = max(1, int(math.floor(max_pixels / max(grid.width, grid.height))))
    pil = Image.fromarray(image, mode="RGB")
    if scale > 1:
        pil = pil.resize((grid.width * scale, grid.height * scale), resample=Image.Resampling.NEAREST)
    draw = ImageDraw.Draw(pil)

    if target.lower is not None and target.upper is not None:
        _draw_world_rect(draw, grid, target.lower, target.upper, scale, outline=(235, 120, 0), width=max(1, scale))

    for candidate in list(candidates)[:max_candidates]:
        x, y = _world_to_image(grid, candidate.xy, scale)
        radius = max(2, scale)
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=(40, 170, 90))

    tx, ty = _world_to_image(grid, target.xy, scale)
    target_radius = max(4, scale * 3)
    draw.ellipse((tx - target_radius, ty - target_radius, tx + target_radius, ty + target_radius), fill=(220, 40, 40))
    draw.text((tx + target_radius + 3, ty - target_radius), target.label, fill=(160, 0, 0))

    if best is not None:
        bx, by = _world_to_image(grid, best.xy, scale)
        best_radius = max(5, scale * 3)
        draw.ellipse((bx - best_radius, by - best_radius, bx + best_radius, by + best_radius), fill=(30, 90, 230))
        arrow_len = max(14, scale * 8)
        draw.line(
            (bx, by, bx + math.cos(best.yaw) * arrow_len, by - math.sin(best.yaw) * arrow_len),
            fill=(0, 40, 160),
            width=max(2, scale),
        )
        draw.text((bx + best_radius + 3, by - best_radius), "best dock", fill=(0, 40, 160))

    _draw_docking_legend(draw)
    pil.save(path)


def _validate_config(config: DockingConfig) -> None:
    if config.stand_off_min < 0.0 or config.stand_off_max < config.stand_off_min:
        raise ValueError("stand_off_min/max must define a non-negative range")
    if config.angular_samples <= 0 or config.radial_samples <= 0:
        raise ValueError("angular_samples and radial_samples must be positive")


def _compute_clearance_map(grid: OccupancyGrid) -> np.ndarray:
    blocked = grid.inflated if grid.inflated is not None else grid.occupied
    free = ~blocked
    try:
        from scipy import ndimage

        return ndimage.distance_transform_edt(free) * grid.resolution
    except Exception:
        return np.where(free, grid.resolution, 0.0)


def _ray_to_target_boundary_distance(direction: np.ndarray, half_x: float, half_y: float) -> float:
    if half_x <= 0.0 and half_y <= 0.0:
        return 0.0
    values = []
    if abs(direction[0]) > 1e-8 and half_x > 0.0:
        values.append(half_x / abs(float(direction[0])))
    if abs(direction[1]) > 1e-8 and half_y > 0.0:
        values.append(half_y / abs(float(direction[1])))
    return min(values) if values else max(half_x, half_y)


def _score_candidate(
    *,
    stand_off: float,
    clearance: float,
    xy: tuple[float, float],
    config: DockingConfig,
    start_xy: tuple[float, float] | None,
) -> float:
    stand_off_error = abs(stand_off - config.preferred_stand_off)
    clearance_score = min(clearance, config.clearance_score_cap)
    score = -config.distance_weight * stand_off_error + config.clearance_weight * clearance_score
    if start_xy is not None:
        start_distance = math.hypot(float(xy[0]) - float(start_xy[0]), float(xy[1]) - float(start_xy[1]))
        score -= config.start_distance_weight * start_distance
    return float(score)


def _normalize_angle(angle: float) -> float:
    return math.atan2(math.sin(angle), math.cos(angle))


def _object_record_sort_key(record: dict[str, Any]) -> tuple[int, float, str]:
    category_rank = 0 if record.get("category") in {"obstacle", "ignored_small"} else 1
    size = record.get("size") or [0.0, 0.0, 0.0]
    volume = float(size[0]) * float(size[1]) * float(size[2])
    return category_rank, -volume, str(record.get("prim_path", ""))


def _target_to_json(target: DockingTarget) -> dict[str, Any]:
    return {
        "label": target.label,
        "xy": list(target.xy),
        "z": target.z,
        "lower": list(target.lower) if target.lower is not None else None,
        "upper": list(target.upper) if target.upper is not None else None,
        "radius": target.radius,
        "source": target.source,
    }


def _candidate_to_json(candidate: DockingCandidate) -> dict[str, Any]:
    return {
        "xy": list(candidate.xy),
        "yaw": candidate.yaw,
        "yaw_degrees": candidate.yaw_degrees,
        "cell": list(candidate.cell),
        "stand_off": candidate.stand_off,
        "target_distance": candidate.target_distance,
        "clearance": candidate.clearance,
        "score": candidate.score,
    }


def _world_to_image(grid: OccupancyGrid, xy: tuple[float, float], scale: int) -> tuple[float, float]:
    row, col = grid.world_to_grid(xy, clamp=True)
    return (col + 0.5) * scale, (grid.height - row - 0.5) * scale


def _draw_world_rect(
    draw: ImageDraw.ImageDraw,
    grid: OccupancyGrid,
    lower: tuple[float, float, float],
    upper: tuple[float, float, float],
    scale: int,
    *,
    outline: tuple[int, int, int],
    width: int,
) -> None:
    x0, y0 = _world_to_image(grid, (lower[0], lower[1]), scale)
    x1, y1 = _world_to_image(grid, (upper[0], upper[1]), scale)
    draw.rectangle((min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)), outline=outline, width=width)


def _draw_docking_legend(draw: ImageDraw.ImageDraw) -> None:
    items = [
        ((220, 40, 40), "target"),
        ((30, 90, 230), "best dock"),
        ((40, 170, 90), "candidate"),
        ((235, 120, 0), "target bbox"),
    ]
    x0, y0 = 10, 82
    for index, (color, label) in enumerate(items):
        y = y0 + index * 18
        draw.rectangle((x0, y, x0 + 12, y + 12), fill=color, outline=(80, 80, 80))
        draw.text((x0 + 18, y - 1), label, fill=(20, 20, 20))
