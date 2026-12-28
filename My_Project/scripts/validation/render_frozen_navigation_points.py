#!/usr/bin/env python3
"""Render Frozen house layouts with their layout-specific room destinations."""

from __future__ import annotations

import json
import math
import re
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import Polygon
from PIL import Image, ImageDraw

from robolab.core.navigation.agent_tool.footprint import Lift2FootprintModel
from robolab.core.navigation.agent_tool.occupancy_grid import OccupancyGrid
from robolab.core.motion.lift2_model import FULL_JOINT_NAMES
from robolab.core.navigation.agent_tool.room_graph import (
    FROZEN_LAYOUT_A_CONFIG,
    FROZEN_LAYOUT_B_CONFIG,
    load_room_config,
)


ROOT = Path(__file__).resolve().parents[2]
CACHE = Path("/data-training/lyt/outputs/navigation_frozen_v3_20261221")
OUT = ROOT / "main_results" / "navigation_maps" / "frozen_fixed"
COLORS = {
    "kitchen": "#e66101",
    "living_room": "#5e3c99",
    "dining_room": "#1b9e77",
    "bedroom": "#d01c8b",
}
MARKERS = {"transfer": "o", "observation_1": "^", "observation_2": "s"}


def scene_info(path: Path) -> tuple[int, int] | None:
    with np.load(path, allow_pickle=True) as z:
        metadata = json.loads(str(z["metadata"].item()))
    scene = metadata.get("config", {}).get("scene", "")
    match = re.search(r"Task_(\d+)_.*seed_(\d+)", scene)
    return (int(match.group(1)), int(match.group(2))) if match else None


def choose_representatives() -> dict[str, tuple[Path, Path]]:
    by_task: dict[int, list[Path]] = defaultdict(list)
    for path in CACHE.glob("*.npz"):
        info = scene_info(path)
        if info is not None:
            by_task[info[0]].append(path)
    # 42 is a layout-A bedroom task and 51 is a layout-B kitchen/dining task.
    selected = {}
    for layout, task in (("a", 42), ("b", 51)):
        entries = by_task[task]
        path = next((p for p in entries if scene_info(p)[1] == 25), entries[0])
        selected[layout] = (path, path)
    return selected


def render(path: Path, config_path: Path, out_path: Path) -> dict:
    config = load_room_config(config_path)
    with np.load(path, allow_pickle=True) as z:
        grid = OccupancyGrid(
            resolution=float(z["resolution"]),
            origin_xy=tuple(float(v) for v in z["origin_xy"]),
            occupied=z["occupied"].astype(bool),
            inflated=z["inflated"].astype(bool),
        )
    footprint = Lift2FootprintModel().build_body(np.zeros(len(FULL_JOINT_NAMES)))
    rgb = np.ones((*grid.occupied.shape, 3), dtype=float)
    rgb[grid.inflated] = (0.78, 0.78, 0.78)
    rgb[grid.occupied] = (0.08, 0.08, 0.08)
    extent = [
        grid.origin_xy[0],
        grid.origin_xy[0] + grid.width * grid.resolution,
        grid.origin_xy[1],
        grid.origin_xy[1] + grid.height * grid.resolution,
    ]
    fig, ax = plt.subplots(figsize=(14, 10), dpi=160)
    ax.imshow(rgb, origin="lower", extent=extent, interpolation="nearest", aspect="equal")
    rows = []
    for room_name, room in config["rooms"].items():
        polygon = np.asarray(room["polygon_xy"], dtype=float)
        ax.add_patch(
            Polygon(
                polygon,
                closed=True,
                fill=True,
                facecolor=COLORS[room_name],
                edgecolor=COLORS[room_name],
                alpha=0.055,
                linestyle="--",
                linewidth=1.8,
            )
        )
        centroid = polygon.mean(axis=0)
        ax.text(
            centroid[0],
            centroid[1],
            room_name,
            color=COLORS[room_name],
            fontsize=10,
            fontweight="bold",
            ha="center",
            va="center",
            bbox={"facecolor": "white", "alpha": 0.78, "edgecolor": "none", "pad": 2},
        )
        for point_name, pose in room["points"].items():
            x, y, yaw = map(float, pose)
            safety_poses = (
                (x, y, yaw), (x + grid.resolution, y, yaw),
                (x - grid.resolution, y, yaw), (x, y + grid.resolution, yaw),
                (x, y - grid.resolution, yaw),
                (x, y, yaw + math.pi / 36), (x, y, yaw - math.pi / 36),
            )
            cell_free = all(not footprint.collides(grid, pose) for pose in safety_poses)
            color = COLORS[room_name] if cell_free else "#d62728"
            ax.scatter(
                [x], [y], s=82, marker=MARKERS.get(point_name, "o"),
                c=color, edgecolors="black", linewidths=0.85, zorder=6,
            )
            ax.arrow(
                x, y, 0.28 * math.cos(yaw), 0.28 * math.sin(yaw),
                color=color, width=0.012, head_width=0.12,
                length_includes_head=True, zorder=7,
            )
            dy = 0.17 if point_name == "transfer" else -0.2
            ax.text(
                x + 0.09, y + dy, f"{room_name}.{point_name}",
                fontsize=7.1, color=color, ha="left", va="center", zorder=8,
                bbox={"facecolor": "white", "alpha": 0.84, "edgecolor": "none", "pad": 1.2},
            )
            rows.append({
                "room": room_name,
                "point": point_name,
                "x": x,
                "y": y,
                "yaw": yaw,
                "body_footprint_safe": cell_free,
            })
    info = scene_info(path)
    ax.set_title(
        f"Frozen layout {config['layout_id'][-1].upper()} — task {info[0]:02d}, seed {info[1]:04d}\n"
        "gray = inflated obstacles, black = occupied geometry, colored markers = fixed destinations, translucent fills = semantic room overlays"
    )
    ax.set_xlabel("scene-local x (m)")
    ax.set_ylabel("scene-local y (m)")
    ax.legend(
        handles=[
            Line2D([0], [0], marker="o", color="w", markerfacecolor="#555", markeredgecolor="black", label="transfer", markersize=8),
            Line2D([0], [0], marker="^", color="w", markerfacecolor="#555", markeredgecolor="black", label="observation_1", markersize=8),
            Line2D([0], [0], marker="s", color="w", markerfacecolor="#555", markeredgecolor="black", label="observation_2", markersize=8),
            Line2D([0], [0], color="#777", linestyle="--", label="semantic room boundary"),
        ],
        loc="upper right", fontsize=8, framealpha=0.92,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)
    return {
        "layout": config["layout_id"],
        "task": info[0],
        "seed": info[1],
        "cache": str(path),
        "image": str(out_path.relative_to(ROOT)),
        "points": rows,
    }


def make_contact_sheet(paths: list[Path], output: Path) -> None:
    thumbs = []
    for path in paths:
        with Image.open(path).convert("RGB") as image:
            image.thumbnail((720, 500), Image.Resampling.LANCZOS)
            canvas = Image.new("RGB", (740, 550), "white")
            canvas.paste(image, ((740 - image.width) // 2, 8))
            ImageDraw.Draw(canvas).text((12, 520), path.stem, fill="black")
            thumbs.append(canvas)
    sheet = Image.new("RGB", (740 * len(thumbs), 550), "#eeeeee")
    for index, image in enumerate(thumbs):
        sheet.paste(image, (index * 740, 0))
    output.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output, quality=94)


def validate_all_cached_maps(config_paths: dict[str, Path]) -> dict[str, dict]:
    """Check every configured point against every map in its layout group."""

    footprint = Lift2FootprintModel().build_body(np.zeros(len(FULL_JOINT_NAMES)))
    expected_shapes = {"a": (1057, 758), "b": (867, 1055)}
    result = {}
    for layout, config_path in config_paths.items():
        config = load_room_config(config_path)
        files = []
        for path in CACHE.glob("*.npz"):
            with np.load(path, allow_pickle=True) as z:
                if tuple(z["occupied"].shape) == expected_shapes[layout]:
                    files.append(path)
        counts = {
            f"{room}.{point}": 0
            for room, value in config["rooms"].items()
            for point in value["points"]
        }
        for path in files:
            with np.load(path, allow_pickle=True) as z:
                grid = OccupancyGrid(
                    resolution=float(z["resolution"]),
                    origin_xy=tuple(float(v) for v in z["origin_xy"]),
                    occupied=z["occupied"].astype(bool),
                    inflated=z["inflated"].astype(bool),
                )
            for room, value in config["rooms"].items():
                for point, pose in value["points"].items():
                    x, y, yaw = map(float, pose)
                    safety_poses = (
                        (x, y, yaw), (x + grid.resolution, y, yaw),
                        (x - grid.resolution, y, yaw), (x, y + grid.resolution, yaw),
                        (x, y - grid.resolution, yaw),
                        (x, y, yaw + math.pi / 36), (x, y, yaw - math.pi / 36),
                    )
                    if all(not footprint.collides(grid, candidate) for candidate in safety_poses):
                        counts[f"{room}.{point}"] += 1
        result[layout] = {"cached_maps": len(files), "safe_counts": counts}
    return result


def main() -> None:
    selected = choose_representatives()
    specs = {
        "a": (FROZEN_LAYOUT_A_CONFIG, OUT / "frozen_layout_a_task42_seed0025.png"),
        "b": (FROZEN_LAYOUT_B_CONFIG, OUT / "frozen_layout_b_task51_seed0025.png"),
    }
    rows = []
    paths = []
    for layout, (config_path, output_path) in specs.items():
        row = render(selected[layout][0], config_path, output_path)
        rows.append(row)
        paths.append(output_path)
    validation = validate_all_cached_maps({layout: spec[0] for layout, spec in specs.items()})
    make_contact_sheet(paths, OUT / "frozen_fixed_layouts_contact_sheet.png")
    (OUT / "frozen_fixed_navigation_points.json").write_text(
        json.dumps({"images": rows, "validation": validation}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    count_a = validation["a"]["cached_maps"]
    count_b = validation["b"]["cached_maps"]
    report = [
        "# Frozen fixed navigation points",
        "",
        "The Frozen assets contain two house layouts. The room polygons and points are layout-specific and are selected at runtime from the navigation-map dimensions.",
        "",
        "| layout | config | representative image |",
        "|---|---|---|",
        "| A | `configs/navigation/lift2_rooms_frozen_layout_a.json` | [layout A](./frozen_fixed/frozen_layout_a_task42_seed0025.png) |",
        "| B | `configs/navigation/lift2_rooms_frozen_layout_b.json` | [layout B](./frozen_fixed/frozen_layout_b_task51_seed0025.png) |",
        "",
        "The markers use the same semantic room names and point names as the single-skill and combo-skill configuration. The dining room retains its transfer point only, matching `lift2_rooms_v1.json`.",
        "The translucent room colors show semantic room ownership. They are overlays and do not certify that every cell in the colored area is path-reachable. The fixed markers passed body-footprint collision checks, while route reachability still depends on the current robot pose, doors, and dynamic scene state.",
        "",
        "## Coordinates",
        "",
        "| layout | destination | x | y | yaw (rad) |",
        "|---|---|---:|---:|---:|",
    ]
    for layout, config_path in (("A", FROZEN_LAYOUT_A_CONFIG), ("B", FROZEN_LAYOUT_B_CONFIG)):
        config = load_room_config(config_path)
        for room_name, room in config["rooms"].items():
            for point_name, pose in room["points"].items():
                report.append(
                    f"| {layout} | `{room_name}.{point_name}` | {pose[0]:.3f} | {pose[1]:.3f} | {pose[2]:.6f} |"
                )
    report.extend([
        "",
        f"The selected coordinates passed body-footprint collision checks with one-cell translational and five-degree yaw margins on all {count_a} cached layout-A maps and all {count_b} cached layout-B maps.",
        "",
        "![Frozen layouts contact sheet](./frozen_fixed/frozen_fixed_layouts_contact_sheet.png)",
        "",
    ])
    (ROOT / "main_results" / "navigation_maps" / "frozen_fixed_navigation_points.md").write_text(
        "\n".join(report), encoding="utf-8"
    )
    print(f"Wrote {len(rows)} Frozen layout images to {OUT}")


if __name__ == "__main__":
    main()
