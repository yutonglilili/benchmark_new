# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Planar Lift2 occupancy derived only from the robot's own model."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np
import cv2
from PIL import Image, ImageDraw
from scipy.spatial import ConvexHull, QhullError

from robolab.core.motion.lift2_model import FULL_JOINT_NAMES, resolve_lift2_urdf
from robolab.core.navigation.agent_tool.occupancy_grid import OccupancyGrid


@dataclass(frozen=True)
class SweepResult:
    collision_free: bool
    sampled_pose_count: int
    overlap_cell_count: int
    first_collision_pose: tuple[float, float, float] | None


@dataclass
class PlanarFootprint:
    """Union of per-link XY polygons in the Lift2 base frame."""

    polygons_xy: tuple[np.ndarray, ...]
    _offset_cache: dict[tuple[float, float], np.ndarray] = field(
        default_factory=dict, init=False, repr=False
    )

    def __post_init__(self) -> None:
        normalized = []
        for polygon in self.polygons_xy:
            points = np.asarray(polygon, dtype=np.float64).reshape(-1, 2)
            if len(points) >= 3 and np.all(np.isfinite(points)):
                normalized.append(points)
        if not normalized:
            raise ValueError("Lift2 planar footprint contains no valid polygons")
        self.polygons_xy = tuple(normalized)

    @property
    def radius(self) -> float:
        return max(float(np.linalg.norm(polygon, axis=1).max()) for polygon in self.polygons_xy)

    def support_distance(self, direction_xy, *, yaw: float = 0.0) -> float:
        """Return the footprint extent from the base origin along a direction.

        The polygons are expressed in the mobile-base frame.  ``direction_xy``
        is expressed in the world frame, so the footprint is rotated by the
        supplied base yaw before taking the support value.  This is useful for
        reporting a body-to-surface clearance instead of the much less useful
        base-center distance.
        """

        direction = np.asarray(direction_xy, dtype=np.float64).reshape(2)
        norm = float(np.linalg.norm(direction))
        if not math.isfinite(norm) or norm <= 1.0e-9:
            raise ValueError("Footprint support direction must be finite and nonzero")
        direction /= norm
        cosine = math.cos(float(yaw))
        sine = math.sin(float(yaw))
        rotation = np.array(((cosine, -sine), (sine, cosine)), dtype=np.float64)
        return max(
            float(np.max((polygon @ rotation.T) @ direction))
            for polygon in self.polygons_xy
        )

    def occupied_offsets(self, resolution: float, yaw: float) -> np.ndarray:
        """Return occupied ``(row, col)`` offsets for one base yaw."""

        resolution = float(resolution)
        if resolution <= 0.0 or not math.isfinite(resolution):
            raise ValueError("Footprint resolution must be positive and finite")
        normalized_yaw = math.atan2(math.sin(float(yaw)), math.cos(float(yaw)))
        key = (resolution, round(normalized_yaw, 8))
        cached = self._offset_cache.get(key)
        if cached is not None:
            return cached

        cosine = math.cos(normalized_yaw)
        sine = math.sin(normalized_yaw)
        rotation = np.array(((cosine, -sine), (sine, cosine)), dtype=np.float64)
        rotated = [polygon @ rotation.T for polygon in self.polygons_xy]
        all_points = np.vstack(rotated)
        min_col = int(math.floor(float(all_points[:, 0].min()) / resolution)) - 1
        max_col = int(math.ceil(float(all_points[:, 0].max()) / resolution)) + 1
        min_row = int(math.floor(float(all_points[:, 1].min()) / resolution)) - 1
        max_row = int(math.ceil(float(all_points[:, 1].max()) / resolution)) + 1
        width = max_col - min_col + 1
        height = max_row - min_row + 1
        image = Image.new("1", (width, height), 0)
        draw = ImageDraw.Draw(image)
        for polygon in rotated:
            pixels = [
                (
                    float(point[0]) / resolution - min_col,
                    float(point[1]) / resolution - min_row,
                )
                for point in polygon
            ]
            draw.polygon(pixels, fill=1)
        rows, cols = np.nonzero(np.asarray(image, dtype=bool))
        offsets = np.column_stack((rows + min_row, cols + min_col)).astype(
            np.int32, copy=False
        )
        offsets.setflags(write=False)
        self._offset_cache[key] = offsets
        return offsets

    def overlap_cell_count(
        self,
        grid: OccupancyGrid,
        pose_xyyaw: tuple[float, float, float] | np.ndarray,
    ) -> int:
        cells, outside_count = self.overlap_cells(grid, pose_xyyaw)
        return outside_count + len(cells)

    def overlap_cells(
        self,
        grid: OccupancyGrid,
        pose_xyyaw: tuple[float, float, float] | np.ndarray,
    ) -> tuple[set[tuple[int, int]], int]:
        """Return occupied grid cells covered by the footprint and OOB count."""

        pose = np.asarray(pose_xyyaw, dtype=np.float64).reshape(3)
        center_row, center_col = grid.world_to_grid(pose[:2], clamp=False)
        offsets = self.occupied_offsets(grid.resolution, float(pose[2]))
        rows = center_row + offsets[:, 0]
        cols = center_col + offsets[:, 1]
        in_bounds = (
            (rows >= 0)
            & (rows < grid.height)
            & (cols >= 0)
            & (cols < grid.width)
        )
        outside_count = int((~in_bounds).sum())
        if not np.any(in_bounds):
            return set(), max(1, outside_count)
        valid_rows = rows[in_bounds]
        valid_cols = cols[in_bounds]
        occupied = grid.occupied[valid_rows, valid_cols]
        cells = {
            (int(row), int(col))
            for row, col in zip(
                valid_rows[occupied], valid_cols[occupied], strict=True
            )
        }
        return cells, outside_count

    def collides(
        self,
        grid: OccupancyGrid,
        pose_xyyaw: tuple[float, float, float] | np.ndarray,
    ) -> bool:
        """Check occupancy without constructing the diagnostic overlap set."""

        pose = np.asarray(pose_xyyaw, dtype=np.float64).reshape(3)
        center_row, center_col = grid.world_to_grid(pose[:2], clamp=False)
        offsets = self.occupied_offsets(grid.resolution, float(pose[2]))
        rows = center_row + offsets[:, 0]
        cols = center_col + offsets[:, 1]
        in_bounds = (
            (rows >= 0)
            & (rows < grid.height)
            & (cols >= 0)
            & (cols < grid.width)
        )
        if not len(rows) or not np.all(in_bounds):
            return True
        return bool(np.any(grid.occupied[rows, cols]))

    def collision_map(self, grid: OccupancyGrid, yaw: float) -> np.ndarray:
        """Evaluate the same raster footprint at every in-map base cell.

        Erosion requires every footprint offset to be free. The explicit
        anchor preserves asymmetric footprints; the zero border rejects any
        footprint extending outside the map, just as ``collides`` does.
        Only raw occupancy participates, not the separately inflated layer.
        """

        offsets = self.occupied_offsets(grid.resolution, yaw)
        lower = np.minimum(offsets.min(axis=0), 0)
        upper = np.maximum(offsets.max(axis=0), 0)
        kernel = np.zeros(upper - lower + 1, dtype=np.uint8)
        kernel[tuple((offsets - lower).T)] = 1
        free = cv2.erode(
            (~grid.occupied).astype(np.uint8),
            kernel,
            anchor=(-int(lower[1]), -int(lower[0])),
            borderType=cv2.BORDER_CONSTANT,
            borderValue=0,
        )
        return free == 0


class Lift2FootprintModel:
    """Build current-configuration planar polygons from Lift2 collision meshes."""

    def __init__(
        self, urdf_path: str | Path | None = None, *,
        check_execution: Callable[[], None] | None = None,
    ) -> None:
        from yourdfpy import URDF
        from yourdfpy.urdf import filename_handler_magic

        self.urdf_path = Path(urdf_path or resolve_lift2_urdf()).resolve()
        mesh_dir = str(self.urdf_path.parent)

        def check() -> None:
            if check_execution is not None:
                check_execution()

        def mesh_filename(fname: str) -> str:
            check()
            return filename_handler_magic(fname, dir=mesh_dir)

        check()
        self._urdf = URDF.load(
            str(self.urdf_path),
            load_meshes=False,
            load_collision_meshes=True,
            build_scene_graph=False,
            build_collision_scene_graph=True,
            filename_handler=mesh_filename,
        )
        check()
        self._convex_vertices: dict[str, np.ndarray] = {}
        self._node_links: dict[str, str] = {}
        scene = self._urdf.collision_scene
        for node_name in scene.graph.nodes_geometry:
            check()
            _, geometry_name = scene.graph.get(node_name)
            mesh = scene.geometry[geometry_name]
            vertices = np.asarray(mesh.convex_hull.vertices, dtype=np.float64)
            if len(vertices) >= 3:
                self._convex_vertices[node_name] = vertices
                self._node_links[node_name] = str(
                    scene.graph.transforms.parents.get(node_name, "")
                )
        check()
        # yourdfpy retains the filename resolver. A cached model must not keep
        # an earlier episode's runtime alive through its cancellation callback.
        check_execution = None
        if not self._convex_vertices:
            raise ValueError(f"Lift2 URDF has no collision geometry: {self.urdf_path}")

    def build(
        self,
        joint_positions: np.ndarray,
        *,
        included_links: set[str] | frozenset[str] | None = None,
    ) -> PlanarFootprint:
        joints = np.asarray(joint_positions, dtype=np.float64).reshape(-1)
        if joints.shape != (len(FULL_JOINT_NAMES),):
            raise ValueError(
                "Lift2 footprint requires the complete "
                f"{len(FULL_JOINT_NAMES)}D joint state, got {joints.shape}"
            )
        if not np.all(np.isfinite(joints)):
            raise ValueError("Lift2 footprint joint state contains NaN or infinity")
        self._urdf.update_cfg(dict(zip(FULL_JOINT_NAMES, joints, strict=True)))
        scene = self._urdf.collision_scene
        polygons = []
        for node_name, local_vertices in self._convex_vertices.items():
            if (
                included_links is not None
                and self._node_links.get(node_name) not in included_links
            ):
                continue
            transform, _ = scene.graph.get(node_name)
            world_vertices = (
                local_vertices @ np.asarray(transform[:3, :3], dtype=np.float64).T
                + np.asarray(transform[:3, 3], dtype=np.float64)
            )
            projected = world_vertices[:, :2]
            try:
                hull = ConvexHull(projected)
            except QhullError:
                continue
            polygons.append(projected[hull.vertices])
        return PlanarFootprint(tuple(polygons))

    def build_body(self, joint_positions: np.ndarray) -> PlanarFootprint:
        """Build the chassis/torso footprint, deliberately excluding both arms."""

        return self.build(
            joint_positions,
            included_links=frozenset(
                {"base_link", "body4", "wheel1", "wheel2", "wheel3"}
            ),
        )


def interpolate_pose_segment(
    start: tuple[float, float, float] | np.ndarray,
    end: tuple[float, float, float] | np.ndarray,
    *,
    translation_step: float,
    yaw_step: float,
) -> list[tuple[float, float, float]]:
    lhs = np.asarray(start, dtype=np.float64).reshape(3)
    rhs = np.asarray(end, dtype=np.float64).reshape(3)
    distance = float(np.linalg.norm(rhs[:2] - lhs[:2]))
    yaw_delta = math.atan2(
        math.sin(float(rhs[2] - lhs[2])), math.cos(float(rhs[2] - lhs[2]))
    )
    steps = max(
        1,
        int(math.ceil(distance / float(translation_step))),
        int(math.ceil(abs(yaw_delta) / float(yaw_step))),
    )
    return [
        (
            float(lhs[0] + (rhs[0] - lhs[0]) * index / steps),
            float(lhs[1] + (rhs[1] - lhs[1]) * index / steps),
            float(lhs[2] + yaw_delta * index / steps),
        )
        for index in range(steps + 1)
    ]


def validate_swept_path(
    grid: OccupancyGrid,
    footprint: PlanarFootprint,
    poses_xyyaw: list[tuple[float, float, float]],
    *,
    yaw_step: float = math.radians(5.0),
) -> SweepResult:
    if not poses_xyyaw:
        raise ValueError("Footprint sweep requires at least one pose")
    sampled = []
    if len(poses_xyyaw) == 1:
        sampled = [tuple(float(value) for value in poses_xyyaw[0])]
    else:
        for start, end in zip(poses_xyyaw, poses_xyyaw[1:], strict=False):
            segment = interpolate_pose_segment(
                start,
                end,
                translation_step=grid.resolution * 0.5,
                yaw_step=yaw_step,
            )
            sampled.extend(segment if not sampled else segment[1:])
    overlap_total = 0
    first_collision = None
    for pose in sampled:
        overlap = footprint.overlap_cell_count(grid, pose)
        overlap_total += overlap
        if overlap and first_collision is None:
            first_collision = pose
    return SweepResult(
        collision_free=first_collision is None,
        sampled_pose_count=len(sampled),
        overlap_cell_count=overlap_total,
        first_collision_pose=first_collision,
    )
