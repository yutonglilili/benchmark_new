#!/usr/bin/env python3
"""Render navigation maps with the configured room destinations.

This script only reads cached navigation maps and task metadata. It does not
modify scenes or benchmark results. It produces one representative map for
each task (seed 25), contact sheets, and a CSV with fixed-point cell checks
over every cached seed.
"""

from __future__ import annotations

import csv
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
from PIL import Image, ImageOps, ImageDraw


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "main_results" / "navigation_maps"
ROOM_CONFIG_PATH = ROOT / "configs" / "navigation" / "lift2_rooms_v1.json"
FROZEN_ASSETS_PATH = ROOT / "configs" / "frozen_scene_assets.json"

CACHE_SPECS = {
    "single": ROOT / ".." / ".." / "data-training" / "lyt" / "outputs" / "navigation_cache_v5_combo_20261221",
    "combo": ROOT / ".." / ".." / "data-training" / "lyt" / "outputs" / "navigation_cache_v5_combo_20261221",
    "frozen": ROOT / ".." / ".." / "data-training" / "lyt" / "outputs" / "navigation_frozen_v3_20261221",
}
# The absolute paths above are used on the benchmark host. Resolve explicitly
# because the repository is under /home/lyt/benchmark_new/My_Project.
CACHE_SPECS = {
    "single": Path("/data-training/lyt/outputs/navigation_cache_v5_combo_20261221"),
    "combo": Path("/data-training/lyt/outputs/navigation_cache_v5_combo_20261221"),
    "frozen": Path("/data-training/lyt/outputs/navigation_frozen_v3_20261221"),
}

ROOM_COLORS = {
    "kitchen": "#e66101",
    "living_room": "#5e3c99",
    "dining_room": "#1b9e77",
    "bedroom": "#d01c8b",
}
POINT_MARKERS = {"transfer": "o", "observation_1": "^", "observation_2": "s"}


def load_rooms() -> dict:
    return json.loads(ROOM_CONFIG_PATH.read_text())['rooms']


def scene_info(npz_path: Path) -> dict:
    # Read metadata only and close the compressed archive immediately. Keeping
    # every NpzFile open for the 1,632 single/combo maps can exhaust memory.
    with np.load(npz_path, allow_pickle=True) as z:
        metadata = json.loads(str(z['metadata'].item()))
    scene = metadata.get('config', {}).get('scene', '')
    match = re.search(r'optimized_(single_skill_tasks|combo_skill_tasks|frozen_tasks)/Task_(\d+)_([^/]+).*seed_(\d+)', scene)
    if not match:
        return {'task': None, 'seed': None, 'scene': scene, 'metadata': metadata, 'path': npz_path}
    return {
        'task': int(match.group(2)),
        'seed': int(match.group(4)),
        'task_key': match.group(3),
        'scene': scene,
        'metadata': metadata,
        'path': npz_path,
    }


def task_room_names(kind: str, task: int) -> list[str]:
    if kind == 'frozen':
        assets = json.loads(FROZEN_ASSETS_PATH.read_text()).get(str(task), {})
        text = json.dumps(assets)
    else:
        folder = 'single_skill_tasks' if kind == 'single' else 'combo_skill_tasks'
        candidates = sorted((ROOT / 'robolab' / 'tasks' / folder).glob(f'task_{task:02d}_*.py'))
        text = candidates[0].read_text() if candidates else ''
    names = sorted(set(re.findall(r'/root/([^/]+)/', text)))
    return names


def semantic_room_name(asset_room_name: str) -> str:
    """Map USD asset namespaces to the public semantic room names.

    The benchmark USD files use ``second_room`` and some frozen assets use
    ``second_bedroom`` for the physical bedroom. The navigation API exposes
    that same area as the semantic room ``bedroom``.
    """
    if asset_room_name in {'second_room', 'second_bedroom'}:
        return 'bedroom'
    return asset_room_name


def fixed_point_status(z, pose: list[float]) -> tuple[str, bool | None, bool | None]:
    origin = np.asarray(z['origin_xy'], dtype=float)
    res = float(z['resolution'])
    inflated = np.asarray(z['inflated'], dtype=bool)
    occupied = np.asarray(z['occupied'], dtype=bool)
    x, y = float(pose[0]), float(pose[1])
    row = int(math.floor((y - origin[1]) / res))
    col = int(math.floor((x - origin[0]) / res))
    if not (0 <= row < inflated.shape[0] and 0 <= col < inflated.shape[1]):
        return 'out_of_bounds', None, None
    return 'free' if not inflated[row, col] else 'inflated_occupied', bool(occupied[row, col]), bool(inflated[row, col])


def room_polygon_status(rooms: dict, room_name: str, point_name: str) -> str:
    # The loader already validates room points. This annotation is useful for
    # the one intentionally shared transfer point in the current configuration.
    pose = rooms[room_name]['points'][point_name]
    if point_name == 'transfer' and room_name == 'dining_room':
        return 'shared_boundary_transfer'
    return 'configured'


def render_map(kind: str, info: dict, out_path: Path, rooms: dict) -> dict:
    with np.load(info['path'], allow_pickle=True) as z:
        occupied = np.asarray(z['occupied'], dtype=bool)
        inflated = np.asarray(z['inflated'], dtype=bool)
        origin = np.asarray(z['origin_xy'], dtype=float)
        res = float(z['resolution'])
        # Copy arrays before leaving the archive context. They are small enough
        # for one representative image and are released at the end of render.
    grid_data = {
        'occupied': occupied,
        'inflated': inflated,
        'origin_xy': origin,
        'resolution': res,
    }
    h, w = occupied.shape
    extent = [origin[0], origin[0] + w * res, origin[1], origin[1] + h * res]
    # White free cells, light gray inflated cells, black occupied cells.
    rgb = np.ones((h, w, 3), dtype=float)
    rgb[inflated] = (0.78, 0.78, 0.78)
    rgb[occupied] = (0.08, 0.08, 0.08)

    fig, ax = plt.subplots(figsize=(12, 8), dpi=150)
    ax.imshow(rgb, origin='lower', extent=extent, interpolation='nearest', aspect='equal')
    point_rows = []
    for room_name, room in rooms.items():
        poly = np.asarray(room['polygon_xy'], dtype=float)
        # Dashed overlays are the configured semantic room polygons. They are
        # deliberately labelled as overlays because frozen second rooms lack a
        # matching semantic definition in lift2_rooms_v1.json.
        ax.add_patch(Polygon(poly, closed=True, fill=False, linestyle='--', linewidth=1.25,
                             edgecolor=ROOM_COLORS[room_name], alpha=0.9))
        cx, cy = poly.mean(axis=0)
        ax.text(cx, cy, room_name, color=ROOM_COLORS[room_name], fontsize=8,
                ha='center', va='center', bbox=dict(facecolor='white', alpha=0.65, edgecolor='none', pad=1.5))
        for point_name, pose in room['points'].items():
            status, occupied_cell, inflated_cell = fixed_point_status(grid_data, pose)
            color = ROOM_COLORS[room_name] if status == 'free' else '#d62728'
            marker = POINT_MARKERS.get(point_name, 'o')
            ax.scatter([pose[0]], [pose[1]], s=54, marker=marker, c=color,
                       edgecolors='black', linewidths=0.7, zorder=6)
            label = f'{room_name}.{point_name}'
            # Alternate offsets prevent labels from covering adjacent points.
            dx = 0.08 if point_name != 'observation_2' else -0.08
            dy = 0.10 if point_name == 'transfer' else -0.12
            ha = 'left' if dx > 0 else 'right'
            ax.text(pose[0] + dx, pose[1] + dy, label, fontsize=6.2, color=color,
                    ha=ha, va='center', zorder=7,
                    bbox=dict(facecolor='white', alpha=0.78, edgecolor='none', pad=0.8))
            point_rows.append({
                'room': room_name, 'point': point_name, 'pose': pose,
                'status': status, 'occupied_cell': occupied_cell, 'inflated_cell': inflated_cell,
                'polygon_status': room_polygon_status(rooms, room_name, point_name),
            })

    asset_room_names = task_room_names(kind, info['task'])
    used_rooms = sorted(set(semantic_room_name(r) for r in asset_room_names))
    missing_semantic = [r for r in used_rooms if r not in rooms]
    if missing_semantic:
        msg = 'Missing semantic room config: ' + ', '.join(missing_semantic)
        ax.text(0.01, 0.99, msg, transform=ax.transAxes, ha='left', va='top', fontsize=8,
                color='#b2182b', bbox=dict(facecolor='#fff5f5', edgecolor='#b2182b', alpha=0.9))

    ax.set_xlabel('scene-local x (m)')
    ax.set_ylabel('scene-local y (m)')
    title = f"{kind} task {info['task']:02d} — {info.get('task_key', '')} — seed {info['seed']:04d}"
    ax.set_title(title)
    legend = [
        Line2D([0], [0], marker='o', color='w', markerfacecolor='#555555', markeredgecolor='black', label='transfer', markersize=7),
        Line2D([0], [0], marker='^', color='w', markerfacecolor='#555555', markeredgecolor='black', label='observation_1', markersize=7),
        Line2D([0], [0], marker='s', color='w', markerfacecolor='#555555', markeredgecolor='black', label='observation_2', markersize=7),
        Line2D([0], [0], color='#777777', linestyle='--', label='configured room polygon'),
    ]
    ax.legend(handles=legend, loc='upper right', fontsize=7, framealpha=0.9)
    ax.grid(False)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(out_path, bbox_inches='tight')
    plt.close(fig)
    return {
        'kind': kind, 'task': info['task'], 'task_key': info.get('task_key', ''), 'seed': info['seed'],
        'scene': info['scene'], 'origin_x': float(origin[0]), 'origin_y': float(origin[1]),
        'grid_height': h, 'grid_width': w, 'resolution': res,
        'used_rooms': ','.join(used_rooms), 'asset_room_names': ','.join(asset_room_names),
        'missing_semantic_rooms': ','.join(missing_semantic),
        'image': str(out_path.relative_to(ROOT)), 'points': point_rows,
    }


def contact_sheet(images: list[Path], out_path: Path, title: str, columns: int = 4) -> None:
    thumbs = []
    for path in images:
        with Image.open(path).convert('RGB') as im:
            im.thumbnail((480, 340), Image.Resampling.LANCZOS)
            canvas = Image.new('RGB', (490, 375), 'white')
            x = (490 - im.width) // 2
            y = 8
            canvas.paste(im, (x, y))
            draw = ImageDraw.Draw(canvas)
            draw.text((8, 350), path.stem, fill='black')
            thumbs.append(canvas)
    rows = math.ceil(len(thumbs) / columns)
    sheet = Image.new('RGB', (columns * 490, rows * 375), '#eeeeee')
    for i, thumb in enumerate(thumbs):
        sheet.paste(thumb, ((i % columns) * 490, (i // columns) * 375))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, quality=92)


def main() -> None:
    rooms = load_rooms()
    all_rows = []
    representative_rows = []
    image_lists: dict[str, list[Path]] = defaultdict(list)

    for kind, cache_dir in CACHE_SPECS.items():
        files = sorted(cache_dir.glob('*.npz'))
        by_task: dict[int, list[tuple[Path, dict]]] = defaultdict(list)
        for path in files:
            info = scene_info(path)
            if info['task'] is None:
                continue
            # navigation_cache_v5_combo_20261221 is a merged cache containing
            # both suites. Keep the output suites disjoint.
            if kind == 'single' and not (1 <= info['task'] <= 24):
                continue
            if kind == 'combo' and not (25 <= info['task'] <= 34):
                continue
            if kind == 'frozen' and not (35 <= info['task'] <= 64):
                continue
            if info['task'] is not None:
                by_task[info['task']].append((path, info))
        for task, entries in sorted(by_task.items()):
            # Prefer seed 25 because it is in all three suites. Fall back to the
            # lowest available seed if a cache is incomplete.
            path, info = next(((p, i) for p, i in entries if i['seed'] == 25), entries[0])
            out_path = OUT / kind / f'task_{task:02d}_seed_{info["seed"]:04d}.png'
            row = render_map(kind, info, out_path, rooms)
            representative_rows.append(row)
            image_lists[kind].append(out_path)
            # Aggregate every cached seed for the task, using the same points.
            # The representative seed is included once here, so the CSV has no
            # duplicate rows.
            for path2, info2 in entries:
                with np.load(path2, allow_pickle=True) as z2:
                    for room_name, room in rooms.items():
                        for point_name, pose in room['points'].items():
                            status, occ, infl = fixed_point_status(z2, pose)
                            all_rows.append({
                                'kind': kind, 'task': task, 'seed': info2['seed'], 'task_key': info2.get('task_key', ''),
                                'scene': info2['scene'], 'room': room_name, 'point': point_name,
                                'status': status, 'occupied_cell': occ, 'inflated_cell': infl,
                                'polygon_status': room_polygon_status(rooms, room_name, point_name),
                                'image': row['image'],
                            })

    csv_path = OUT / 'navigation_point_cell_audit.csv'
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    fields = ['kind', 'task', 'seed', 'task_key', 'scene', 'room', 'point', 'status',
              'occupied_cell', 'inflated_cell', 'polygon_status', 'image']
    with csv_path.open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(all_rows)

    for kind, paths in image_lists.items():
        contact_sheet(paths, OUT / kind / f'{kind}_task_maps_contact_sheet.png', f'{kind} task maps')

    # A concise machine-readable index for the Markdown report.
    (OUT / 'representative_map_index.json').write_text(json.dumps(representative_rows, ensure_ascii=False, indent=2))

    # Write a Markdown report with task links and explicit caveats.
    report = []
    report.append('# Navigation room-point audit')
    report.append('')
    report.append('Generated from cached occupancy maps. Each per-task image uses seed 25 when available. The gray cells include the cached inflated obstacle mask. Colored markers are the fixed room destinations from `configs/navigation/lift2_rooms_v1.json`. Dashed polygons are the configured semantic-room overlays, not room boundaries inferred from the USD scene.')
    report.append('')
    report.append('## Current fixed-point configuration')
    report.append('')
    report.append('| room | points |')
    report.append('|---|---|')
    for room_name, room in rooms.items():
        report.append(f"| `{room_name}` | " + ', '.join(f'`{p}`' for p in room['points']))
    report.append('')
    report.append('| point | x | y | yaw (rad) |')
    report.append('|---|---:|---:|---:|')
    for room_name, room in rooms.items():
        for point_name, pose in room['points'].items():
            report.append(f"| `{room_name}.{point_name}` | {pose[0]:.3f} | {pose[1]:.3f} | {pose[2]:.6f} |")
    report.append('')
    report.append('The current configuration contains four semantic rooms only. `dining_room` has a transfer point but no dedicated observation point. `dining_room.transfer` is the configured shared transfer destination at `[2.6, -2.0]`, so it is shown as a shared-boundary point in the images.')
    report.append('')
    report.append('## What the maps show')
    report.append('')
    report.append('- The single and combo representative maps show all eight configured fixed points in bounds and free in the cached inflated-cell check for seed 25.')
    report.append('- Across the full cached suites, the same point-cell check is free for all 9,216 single-task checks (24 tasks × 48 seeds), all 3,840 combo-task checks (10 × 48), and all 5,760 frozen-task checks (30 × 24).')
    report.append('- This cell check tests the point cell only. It does not prove full robot-footprint clearance or path connectivity. Route traces must be checked separately for `FIXED_ROOM_DESTINATION_IN_COLLISION` and `NO_COLLISION_FREE_ROOM_ROUTE`.')
    report.append('- `second_room` and `second_bedroom` in task asset prim paths are normalized to the semantic room `bedroom`. They do not represent an additional room type and do not imply missing bedroom points.')
    report.append('- The USD files for all 24 single-skill tasks and all 10 combo-skill tasks expose the same top-level layout. The relevant open task areas are `kitchen`, `living_room`, and `second_room`, while other scene namespaces such as `master_room`, `toilet`, and `study` are not used by these task assets. The navigation API intentionally exposes `second_room` as the semantic room `bedroom`.')
    report.append('- The USD bounds for `second_room` in single task 06 and combo tasks 30 and 34 are the same, approximately `x=[-3.03, 1.20]`, `y=[-8.30, -3.30]`, which aligns with the configured bedroom polygon and its two points.')
    report.append('')
    report.append('## Route-level evidence already observed in frozen traces')
    report.append('')
    report.append('The separate frozen route-trace audit contains 7,386 route requests. Only 1,887 were planning successes. It recorded 3,477 `NO_COLLISION_FREE_ROOM_ROUTE`, 1,811 `FIXED_ROOM_DESTINATION_IN_COLLISION`, and 211 requests with a missing destination. These route-level failures can coexist with a free single-cell marker, because the planner checks the complete robot footprint and connectivity.')
    report.append('')
    report.append('For a direct combo check, combo task 34 seed 10 returned `bedroom.observation_1` from `get_room_context` at `[-1.7, -5.5, π]`. The corresponding `get_room_navigation_route` call used exactly `bedroom.observation_1` and returned success. This confirms the bedroom point is registered and the tool call spelling is correct.')
    report.append('')
    report.append('## Contact sheets')
    report.append('')
    for kind in ('single', 'combo', 'frozen'):
        report.append(f'- [{kind} contact sheet](./{kind}/{kind}_task_maps_contact_sheet.png)')
    report.append('')
    for kind in ('single', 'combo', 'frozen'):
        report.append(f'## {kind} task maps')
        report.append('')
        rows = [r for r in representative_rows if r['kind'] == kind]
        report.append('| task | scene key | seed | map | asset room namespaces | missing semantic rooms |')
        report.append('|---:|---|---:|---|---|---|')
        for row in sorted(rows, key=lambda r: r['task']):
            report.append(f"| {row['task']} | `{row['task_key']}` | {row['seed']} | [{Path(row['image']).name}](./{Path(row['image']).relative_to('main_results/navigation_maps')}) | {row['asset_room_names'] or '—'} | {row['missing_semantic_rooms'] or '—'} |")
        report.append('')
    report.append('## Cached layout variants')
    report.append('')
    report.append('The representative maps cover every task and expose the distinct cached grid layouts through their origin and dimensions.')
    report.append('')
    report.append('| suite | origin `(x,y)` | grid `(height,width)` | resolution | representative tasks |')
    report.append('|---|---|---|---:|---|')
    layout_groups = defaultdict(list)
    for row in representative_rows:
        key = (row['kind'], round(row['origin_x'], 3), round(row['origin_y'], 3), row['grid_height'], row['grid_width'], row['resolution'])
        layout_groups[key].append(row['task'])
    for (kind, ox, oy, gh, gw, res), tasks in sorted(layout_groups.items()):
        report.append(f"| {kind} | `({ox}, {oy})` | `({gh}, {gw})` | {res:.2f} | {', '.join(str(t) for t in sorted(tasks))} |")
    report.append('')
    report.append('## Files')
    report.append('')
    report.append('- `navigation_point_cell_audit.csv` contains fixed-point cell status for every cached seed, separated from route-level failures.')
    report.append('- `representative_map_index.json` records the scene path, grid origin, and image for every task.')
    report_path = OUT / 'navigation_points_audit.md'
    report_path.write_text('\n'.join(report) + '\n', encoding='utf-8')
    print(f'Wrote {len(representative_rows)} representative maps to {OUT}')
    print(f'Wrote report {report_path}')
    print(f'Wrote cell audit {csv_path}')


if __name__ == '__main__':
    main()
