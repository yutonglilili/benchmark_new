#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from robolab.core.navigation.map_builder import (
    NavigationMapBuildConfig,
    build_navigation_map,
    default_output_stem,
    save_records,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build a 2D traversability map from a scene USD.")
    parser.add_argument("--scene", required=True, help="Scene USD path or scene name resolvable from RoboLab SCENE_DIR.")
    parser.add_argument("--resolution", type=float, default=0.05, help="Grid resolution in meters per cell.")
    parser.add_argument("--height-cutoff", type=float, default=1.5, help="Objects intersecting below this height are obstacles.")
    parser.add_argument("--z-min", type=float, default=0.02, help="Ignore geometry entirely below this z height.")
    parser.add_argument("--robot-footprint-radius", type=float, default=0.1, help="Circular base footprint radius in meters.")
    parser.add_argument("--safety-margin", type=float, default=0.10, help="Extra obstacle inflation margin in meters.")
    parser.add_argument("--map-padding", type=float, default=0.50, help="Padding around geometry bounds in meters.")
    parser.add_argument("--min-xy-area", type=float, default=0.0025, help="Ignore tiny XY projections below this area.")
    parser.add_argument("--min-volume", type=float, default=0.0005, help="Ignore tiny boxes below this volume.")
    parser.add_argument(
        "--compact-mesh-aabb-max-area",
        type=float,
        default=1.0,
        help="Use AABB rasterization for mesh objects with XY bbox area at or below this value; set 0 to disable.",
    )
    parser.add_argument("--floor-z", type=float, default=0.0, help="Floor height used for floor-like surface filtering.")
    parser.add_argument("--floor-max-thickness", type=float, default=0.08, help="Thin geometry under this height is treated as floor-like.")
    parser.add_argument(
        "--include-small-objects",
        action="store_true",
        help="Include small manipulation-object names such as apple/plate/bowl as obstacles.",
    )
    parser.add_argument("--output-dir", default="output/navigation_debug/maps", help="Directory for npz/json/png outputs.")
    parser.add_argument("--stem", default=None, help="Optional output filename stem.")
    parser.add_argument("--max-pixels", type=int, default=2200, help="Maximum debug image side length after nearest scaling.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    config = NavigationMapBuildConfig(
        scene=args.scene,
        resolution=args.resolution,
        height_cutoff=args.height_cutoff,
        z_min=args.z_min,
        robot_footprint_radius=args.robot_footprint_radius,
        safety_margin=args.safety_margin,
        map_padding=args.map_padding,
        min_xy_area=args.min_xy_area,
        min_volume=args.min_volume,
        compact_mesh_aabb_max_area=args.compact_mesh_aabb_max_area,
        floor_z=args.floor_z,
        floor_max_thickness=args.floor_max_thickness,
        ignore_small_objects=not args.include_small_objects,
    )
    grid, records = build_navigation_map(config)

    output_dir = Path(args.output_dir)
    stem = args.stem or default_output_stem(grid.metadata["scene"], config)
    map_path = output_dir / f"{stem}.npz"
    metadata_path = output_dir / f"{stem}.json"
    image_path = output_dir / f"{stem}_map.png"
    objects_path = output_dir / f"{stem}_objects.json"

    grid.save(map_path)
    grid.save_metadata(metadata_path)
    grid.render_debug(image_path, max_pixels=args.max_pixels)
    save_records(records, objects_path)

    free_cells = int((~(grid.inflated if grid.inflated is not None else grid.occupied)).sum())
    total_cells = int(grid.occupied.size)
    print(f"Navigation map built: {map_path}")
    print(f"Debug image: {image_path}")
    print(f"Metadata: {metadata_path}")
    print(f"Object records: {objects_path}")
    print(
        "Summary: "
        f"parser={grid.metadata.get('parser')} "
        f"size={grid.width}x{grid.height} "
        f"resolution={grid.resolution:.3f}m "
        f"obstacles={grid.metadata.get('num_obstacles')} "
        f"ignored_small={grid.metadata.get('num_ignored_small')} "
        f"free_after_inflation={free_cells}/{total_cells}"
    )


if __name__ == "__main__":
    main()
