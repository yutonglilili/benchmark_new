# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw


@dataclass
class OccupancyGrid:
    """A 2D scene-local occupancy grid.

    Grid rows map to +Y and columns map to +X. The origin is the lower-left
    world corner of cell (row=0, col=0).
    """

    resolution: float
    origin_xy: tuple[float, float]
    occupied: np.ndarray
    inflated: np.ndarray | None = None
    ignored: np.ndarray | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.resolution = float(self.resolution)
        if self.resolution <= 0.0 or not math.isfinite(self.resolution):
            raise ValueError(f"resolution must be positive and finite, got {self.resolution!r}")
        self.origin_xy = (float(self.origin_xy[0]), float(self.origin_xy[1]))
        self.occupied = np.asarray(self.occupied, dtype=bool)
        if self.occupied.ndim != 2:
            raise ValueError(f"occupied must be a 2D array, got shape {self.occupied.shape}")
        if self.inflated is not None:
            self.inflated = np.asarray(self.inflated, dtype=bool)
            if self.inflated.shape != self.occupied.shape:
                raise ValueError("inflated must have the same shape as occupied")
        if self.ignored is not None:
            self.ignored = np.asarray(self.ignored, dtype=bool)
            if self.ignored.shape != self.occupied.shape:
                raise ValueError("ignored must have the same shape as occupied")

    @property
    def height(self) -> int:
        return int(self.occupied.shape[0])

    @property
    def width(self) -> int:
        return int(self.occupied.shape[1])

    @property
    def size_xy(self) -> tuple[int, int]:
        return self.width, self.height

    @property
    def max_xy(self) -> tuple[float, float]:
        return (
            self.origin_xy[0] + self.width * self.resolution,
            self.origin_xy[1] + self.height * self.resolution,
        )

    def world_to_grid(self, xy: tuple[float, float] | np.ndarray, *, clamp: bool = False) -> tuple[int, int]:
        x, y = float(xy[0]), float(xy[1])
        col = int(math.floor((x - self.origin_xy[0]) / self.resolution))
        row = int(math.floor((y - self.origin_xy[1]) / self.resolution))
        if clamp:
            row = min(max(row, 0), self.height - 1)
            col = min(max(col, 0), self.width - 1)
        return row, col

    def grid_to_world(self, cell: tuple[int, int] | np.ndarray) -> tuple[float, float]:
        row, col = int(cell[0]), int(cell[1])
        return (
            self.origin_xy[0] + (col + 0.5) * self.resolution,
            self.origin_xy[1] + (row + 0.5) * self.resolution,
        )

    def in_bounds(self, cell: tuple[int, int]) -> bool:
        row, col = cell
        return 0 <= row < self.height and 0 <= col < self.width

    def is_free(self, cell: tuple[int, int], *, inflated: bool = True) -> bool:
        if not self.in_bounds(cell):
            return False
        mask = self.inflated if inflated and self.inflated is not None else self.occupied
        return not bool(mask[cell[0], cell[1]])

    def rasterize_aabb(self, lower_xy: tuple[float, float], upper_xy: tuple[float, float], *, layer: str = "occupied") -> None:
        mask = self._layer(layer)
        x0, y0 = min(lower_xy[0], upper_xy[0]), min(lower_xy[1], upper_xy[1])
        x1, y1 = max(lower_xy[0], upper_xy[0]), max(lower_xy[1], upper_xy[1])
        row0, col0 = self.world_to_grid((x0, y0), clamp=True)
        row1, col1 = self.world_to_grid((x1, y1), clamp=True)
        mask[min(row0, row1):max(row0, row1) + 1, min(col0, col1):max(col0, col1) + 1] = True

    def rasterize_polygon(self, polygon_xy: list[tuple[float, float]], *, layer: str = "occupied") -> None:
        self.rasterize_polygons([polygon_xy], layer=layer)

    def rasterize_polygons(self, polygons, *, layer: str = "occupied") -> None:
        """Union faces on one canvas, avoiding a grid allocation per triangle."""
        image = Image.new("1", (self.width, self.height), 0)
        draw = ImageDraw.Draw(image)
        for polygon_xy in polygons:
            if len(polygon_xy) < 3:
                continue
            pixels = []
            for x, y in polygon_xy:
                col = (float(x) - self.origin_xy[0]) / self.resolution
                row = (float(y) - self.origin_xy[1]) / self.resolution
                pixels.append((col, row))
            if _polygon_area_pixels(pixels) < 0.25:
                continue
            draw.polygon(pixels, fill=1)
        self._layer(layer)[:] |= np.asarray(image, dtype=bool)

    def inflate(self, radius_m: float) -> None:
        radius_cells = int(math.ceil(float(radius_m) / self.resolution))
        if radius_cells <= 0:
            self.inflated = self.occupied.copy()
            return
        yy, xx = np.ogrid[-radius_cells:radius_cells + 1, -radius_cells:radius_cells + 1]
        footprint = (xx * xx + yy * yy) <= radius_cells * radius_cells
        try:
            from scipy import ndimage

            self.inflated = ndimage.binary_dilation(self.occupied, structure=footprint)
        except Exception:
            padded = np.pad(self.occupied, radius_cells, mode="constant", constant_values=False)
            inflated = np.zeros_like(self.occupied, dtype=bool)
            for row in range(self.height):
                for col in range(self.width):
                    window = padded[row:row + footprint.shape[0], col:col + footprint.shape[1]]
                    inflated[row, col] = bool(np.any(window & footprint))
            self.inflated = inflated

    def save(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            path,
            resolution=np.array(self.resolution, dtype=np.float32),
            origin_xy=np.array(self.origin_xy, dtype=np.float32),
            occupied=self.occupied.astype(np.uint8),
            inflated=(self.inflated if self.inflated is not None else self.occupied).astype(np.uint8),
            ignored=(self.ignored if self.ignored is not None else np.zeros_like(self.occupied)).astype(np.uint8),
            metadata=np.array(json.dumps(self.metadata, ensure_ascii=False)),
        )

    @classmethod
    def load(cls, path: str | Path) -> "OccupancyGrid":
        data = np.load(path, allow_pickle=False)
        metadata_raw = data["metadata"]
        metadata = json.loads(str(metadata_raw.tolist()))
        return cls(
            resolution=float(data["resolution"]),
            origin_xy=tuple(float(v) for v in data["origin_xy"]),
            occupied=data["occupied"].astype(bool),
            inflated=data["inflated"].astype(bool),
            ignored=data["ignored"].astype(bool),
            metadata=metadata,
        )

    def save_metadata(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "resolution": self.resolution,
            "origin_xy": list(self.origin_xy),
            "size_xy": list(self.size_xy),
            "max_xy": list(self.max_xy),
            "occupied_cells": int(self.occupied.sum()),
            "inflated_cells": int((self.inflated if self.inflated is not None else self.occupied).sum()),
            "ignored_cells": int((self.ignored if self.ignored is not None else np.zeros_like(self.occupied)).sum()),
            **self.metadata,
        }
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")

    def render_debug(
        self,
        path: str | Path,
        *,
        overlay_points: list[dict[str, Any]] | None = None,
        max_pixels: int = 2200,
    ) -> None:
        """Render a compact RGB map: white free, gray inflated, black occupied."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        image = np.full((self.height, self.width, 3), 255, dtype=np.uint8)
        if self.inflated is not None:
            image[self.inflated] = (185, 185, 185)
        image[self.occupied] = (20, 20, 20)
        if self.ignored is not None:
            image[self.ignored & ~self.occupied] = (220, 190, 120)
        image = np.flipud(image)
        scale = max(1, int(math.floor(max_pixels / max(self.width, self.height))))
        pil = Image.fromarray(image, mode="RGB")
        if scale > 1:
            pil = pil.resize((self.width * scale, self.height * scale), resample=Image.Resampling.NEAREST)

        draw = ImageDraw.Draw(pil)
        if overlay_points:
            for point in overlay_points:
                xy = point.get("xy")
                if xy is None:
                    continue
                row, col = self.world_to_grid(xy, clamp=True)
                x = (col + 0.5) * scale
                y = (self.height - row - 0.5) * scale
                radius = max(3, scale * 2)
                color = tuple(point.get("color", (0, 80, 255)))
                draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=color)
                yaw = point.get("yaw")
                if yaw is not None:
                    arrow_length = max(14, scale * 8)
                    tip_x = x + arrow_length * math.cos(float(yaw))
                    tip_y = y - arrow_length * math.sin(float(yaw))
                    draw.line((x, y, tip_x, tip_y), fill=color, width=max(2, scale))
                    head = max(5, scale * 3)
                    left = float(yaw) + 2.55
                    right = float(yaw) - 2.55
                    draw.polygon(
                        (
                            (tip_x, tip_y),
                            (tip_x + head * math.cos(left), tip_y - head * math.sin(left)),
                            (tip_x + head * math.cos(right), tip_y - head * math.sin(right)),
                        ),
                        fill=color,
                    )
                label = point.get("label")
                if label:
                    label_offset = point.get("label_offset", (radius + 2, -radius))
                    draw.text(
                        (x + float(label_offset[0]), y + float(label_offset[1])),
                        str(label),
                        fill=color,
                    )

        self._draw_legend(draw)
        pil.save(path)

    def _layer(self, layer: str) -> np.ndarray:
        if layer == "occupied":
            return self.occupied
        if layer == "inflated":
            if self.inflated is None:
                self.inflated = np.zeros_like(self.occupied, dtype=bool)
            return self.inflated
        if layer == "ignored":
            if self.ignored is None:
                self.ignored = np.zeros_like(self.occupied, dtype=bool)
            return self.ignored
        raise ValueError(f"Unknown grid layer {layer!r}")

    @staticmethod
    def _draw_legend(draw: ImageDraw.ImageDraw) -> None:
        items = [
            ((255, 255, 255), "free"),
            ((185, 185, 185), "inflated"),
            ((20, 20, 20), "occupied"),
            ((220, 190, 120), "ignored"),
        ]
        x0, y0 = 10, 10
        for index, (color, label) in enumerate(items):
            y = y0 + index * 18
            draw.rectangle((x0, y, x0 + 12, y + 12), fill=color, outline=(80, 80, 80))
            draw.text((x0 + 18, y - 1), label, fill=(20, 20, 20))


def _polygon_area_pixels(points: list[tuple[float, float]]) -> float:
    if len(points) < 3:
        return 0.0
    area = 0.0
    for index, (x0, y0) in enumerate(points):
        x1, y1 = points[(index + 1) % len(points)]
        area += x0 * y1 - x1 * y0
    return abs(area) * 0.5
