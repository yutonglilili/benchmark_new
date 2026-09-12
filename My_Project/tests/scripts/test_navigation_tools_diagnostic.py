#!/usr/bin/env python3
"""Run evidence-first diagnostics for the first three public Lift2 navigation tools.

The script deliberately invokes the public BoundToolPool functions rather than
calling the capability methods directly.  It creates one dated output folder
containing JSON records and PNG artifacts for human inspection:

* realtime ``get_robot_position`` readings compared with the runtime state;
* ``find_object_base_rotate`` followed by object-pose perception;
* ``get_object_pose`` for the kitchen counter and apple;
* the public ``get_navigation_pose`` call using those two point clouds;
* ``navigate_to_pose`` using the returned apple docking pose.

This is a diagnostic runner, not an agent task. It exclusively loads the full
``apple_plate.py`` / ``scene_1_task_2.usda`` home. It checks the kitchen apple
and the counter that holds it. The final navigation call uses the pose
returned by ``get_navigation_pose``.
"""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import math
import os
from pathlib import Path
import sys
import traceback
from typing import Any, Callable

import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial.transform import Rotation


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


TOOL_IDS = (
    "lift2.get_robot_position@1",
    "lift2.get_navigation_pose@1",
    "lift2.find_object_base_rotate@1",
    "lift2.navigate_to_pose@1",
    # This support tool obtains exactly the point clouds passed to
    # get_navigation_pose; it is not the subject of this diagnostic.
    "lift2.get_object_pose@1",
)


def _jsonable(value: Any) -> Any:
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, tuple):
        return [_jsonable(item) for item in value]
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    return value


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(_jsonable(value), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def _pose_record(position: Any, quaternion: Any, *, quaternion_order: str) -> dict[str, Any]:
    xyz = np.asarray(position, dtype=np.float64).reshape(3)
    quat = np.asarray(quaternion, dtype=np.float64).reshape(4)
    xyzw = quat[[1, 2, 3, 0]] if quaternion_order == "wxyz" else quat
    return {
        "frame": "environment-local world frame",
        "xyz_m": xyz,
        f"quaternion_{quaternion_order}": quat,
        "quaternion_xyzw": xyzw,
        "rpy_deg_xyz": Rotation.from_quat(xyzw).as_euler("xyz", degrees=True),
        "euler_convention": "extrinsic_xyz",
    }


def _pose_comparison(estimated: dict[str, Any] | None, truth: dict[str, Any] | None) -> dict[str, Any]:
    result: dict[str, Any] = {"estimated": estimated, "ground_truth": truth}
    if estimated is None or truth is None:
        result["comparison_available"] = False
        return result
    estimated_xyz = np.asarray(estimated["xyz_m"], dtype=np.float64)
    truth_xyz = np.asarray(truth["xyz_m"], dtype=np.float64)
    estimated_rotation = Rotation.from_quat(estimated["quaternion_xyzw"])
    truth_rotation = Rotation.from_quat(truth["quaternion_xyzw"])
    result.update(
        {
            "comparison_available": True,
            "xyz_error_m": estimated_xyz - truth_xyz,
            "xyz_l2_error_m": float(np.linalg.norm(estimated_xyz - truth_xyz)),
            "rpy_delta_deg_xyz": (
                np.asarray(estimated["rpy_deg_xyz"], dtype=np.float64)
                - np.asarray(truth["rpy_deg_xyz"], dtype=np.float64)
            ),
            "orientation_geodesic_error_deg": float(
                np.rad2deg((estimated_rotation * truth_rotation.inv()).magnitude())
            ),
        }
    )
    return result


def _normalise_query(value: str) -> str:
    return "".join(character for character in value.lower() if character.isalnum())


def _scene_entity_truth(backend: Any, query: str) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Read exact simulation state for a registered scene entity when possible."""

    query_key = _normalise_query(query)
    collections = ("rigid_objects", "articulations", "extras", "deformable_objects")
    candidates = []
    for collection_name in collections:
        collection = getattr(backend.env.scene, collection_name, {})
        for name, entity in getattr(collection, "items", lambda: [])():
            name_key = _normalise_query(str(name))
            if query_key in name_key or name_key in query_key:
                candidates.append((str(name), collection_name, entity))
    if not candidates:
        return None, {"source": "scene_entity", "query": query, "candidates": []}
    candidates.sort(key=lambda item: (item[0] != query, len(item[0]), item[0]))
    name, collection_name, entity = candidates[0]
    data = getattr(entity, "data", None)
    position = getattr(data, "root_pos_w", None)
    quaternion = getattr(data, "root_quat_w", None)
    if position is None or quaternion is None:
        return None, {
            "source": "scene_entity",
            "query": query,
            "selected": name,
            "collection": collection_name,
            "reason": "entity_has_no_root_pose",
        }
    position = position[0, :3].detach().cpu().numpy()
    quaternion = quaternion[0].detach().cpu().numpy()
    origin = backend.env.scene.env_origins[0].detach().cpu().numpy()
    return _pose_record(position - origin, quaternion, quaternion_order="wxyz"), {
        "source": "scene_entity",
        "query": query,
        "selected": name,
        "collection": collection_name,
    }


def _stage_truth(
    backend: Any, query: str, prim_path: str | None
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Read a live USD Xform pose, chiefly for static tables not registered as rigid objects."""

    try:
        import omni.usd
        from pxr import UsdGeom
    except ModuleNotFoundError as error:
        return None, {"source": "live_usd_stage", "query": query, "reason": str(error)}
    stage = omni.usd.get_context().get_stage()
    if stage is None:
        return None, {"source": "live_usd_stage", "query": query, "reason": "no_active_stage"}
    if prim_path:
        prim, resolved_path = _resolve_live_prim(stage, prim_path)
        if not prim.IsValid():
            return None, {"source": "live_usd_stage", "query": query, "prim_path": prim_path, "tried_paths": resolved_path, "reason": "prim_not_found"}
    else:
        query_key = _normalise_query(query)
        candidates = [
            prim
            for prim in stage.TraverseAll()
            if query_key in _normalise_query(str(prim.GetName()))
            and prim.IsValid()
            and prim.IsA(UsdGeom.Xformable)
        ]
        if not candidates:
            return None, {"source": "live_usd_stage", "query": query, "candidates": [], "reason": "no_matching_xform"}
        candidates.sort(key=lambda prim: (len(str(prim.GetPath())), str(prim.GetPath())))
        prim = candidates[0]
    matrix = UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(0.0)
    matrix_np = np.asarray(matrix, dtype=np.float64).T
    origin = backend.env.scene.env_origins[0].detach().cpu().numpy()
    pose = _pose_record(matrix_np[:3, 3] - origin, Rotation.from_matrix(matrix_np[:3, :3]).as_quat(), quaternion_order="xyzw")
    return pose, {"source": "live_usd_stage", "query": query, "selected_prim_path": str(prim.GetPath())}


def _resolve_live_prim(stage: Any, prim_path: str) -> tuple[Any, list[str]]:
    """Accept either a live path or a source-USD ``/root/...`` scene path."""

    requested = str(prim_path)
    candidates = [requested]
    if requested.startswith("/root/"):
        candidates.append("/World/envs/env_0/scene" + requested.removeprefix("/root"))
    for candidate in candidates:
        prim = stage.GetPrimAtPath(candidate)
        if prim.IsValid():
            return prim, candidates
    return stage.GetPrimAtPath(requested), candidates


def _truth_pose(backend: Any, query: str, prim_path: str | None = None) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    pose, provenance = _scene_entity_truth(backend, query)
    if pose is not None:
        return pose, provenance
    return _stage_truth(backend, query, prim_path)


def _stage_bbox_points(backend: Any, prim_path: str) -> tuple[np.ndarray, dict[str, Any]]:
    """Return live-USD bounding-box corners in the same env-local frame as tools."""

    try:
        import omni.usd
        from pxr import Usd, UsdGeom
    except ModuleNotFoundError as error:
        raise RuntimeError(f"Live USD fallback unavailable: {error}") from error
    stage = omni.usd.get_context().get_stage()
    if stage is None:
        raise RuntimeError("Live USD fallback unavailable: no active stage")
    prim, tried_paths = _resolve_live_prim(stage, prim_path)
    if not prim.IsValid():
        raise RuntimeError(
            f"Live USD fallback could not find table prim {prim_path!r}; "
            f"tried {tried_paths!r}"
        )
    cache = UsdGeom.BBoxCache(
        Usd.TimeCode.Default(),
        includedPurposes=[UsdGeom.Tokens.default_, UsdGeom.Tokens.render, UsdGeom.Tokens.proxy],
    )
    bounds = cache.ComputeWorldBound(prim).ComputeAlignedRange()
    if bounds.IsEmpty():
        raise RuntimeError(f"Live USD fallback got an empty bound for table prim {prim_path!r}")
    lower = np.asarray(bounds.GetMin(), dtype=np.float64)
    upper = np.asarray(bounds.GetMax(), dtype=np.float64)
    origin = backend.env.scene.env_origins[0].detach().cpu().numpy()
    corners = np.asarray(
        [
            [x, y, z]
            for x in (lower[0], upper[0])
            for y in (lower[1], upper[1])
            for z in (lower[2], upper[2])
        ],
        dtype=np.float64,
    ) - origin
    return corners, {
        "source": "live_usd_aabb_fallback",
        "prim_path": str(prim.GetPath()),
        "lower_world_m": lower,
        "upper_world_m": upper,
        "point_count": int(len(corners)),
    }


def _image_xy(grid: Any, xy: Any, scale: int) -> tuple[float, float]:
    row, col = grid.world_to_grid(xy, clamp=True)
    return (col + 0.5) * scale, (grid.height - row - 0.5) * scale


def _render_grid(
    grid: Any,
    output: Path,
    *,
    title: str,
    records: list[Any],
    points: list[dict[str, Any]],
    path_xy: list[Any] | None = None,
    planned_paths: list[list[Any]] | None = None,
    max_pixels: int = 2200,
) -> None:
    """Render the project occupancy grid plus inspectable tool-level overlays."""

    image = np.full((grid.height, grid.width, 3), 255, dtype=np.uint8)
    if grid.inflated is not None:
        image[grid.inflated] = (185, 185, 185)
    image[grid.occupied] = (20, 20, 20)
    if grid.ignored is not None:
        image[grid.ignored & ~grid.occupied] = (220, 190, 120)
    scale = max(1, int(math.floor(max_pixels / max(grid.width, grid.height))))
    rendered = Image.fromarray(np.flipud(image), mode="RGB")
    if scale > 1:
        rendered = rendered.resize((grid.width * scale, grid.height * scale), Image.Resampling.NEAREST)
    draw = ImageDraw.Draw(rendered)
    for index, record in enumerate(record for record in records if record.category == "obstacle"):
        lower, upper = record.lower, record.upper
        x0, y0 = _image_xy(grid, lower[:2], scale)
        x1, y1 = _image_xy(grid, upper[:2], scale)
        draw.rectangle((min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)), outline=(255, 145, 0), width=max(1, scale))
        if index < 20:
            draw.text((min(x0, x1) + 2, min(y0, y1) + 2), str(record.name)[:22], fill=(160, 70, 0))
    for planned_path in planned_paths or []:
        pixels = [_image_xy(grid, xy, scale) for xy in planned_path]
        if len(pixels) >= 2:
            draw.line(pixels, fill=(250, 170, 0), width=max(2, scale))
    if path_xy:
        pixels = [_image_xy(grid, xy, scale) for xy in path_xy]
        if len(pixels) >= 2:
            draw.line(pixels, fill=(0, 210, 230), width=max(2, scale + 1))
    for point in points:
        x, y = _image_xy(grid, point["xy"], scale)
        color = tuple(point["color"])
        radius = max(4, scale * 2)
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=color, outline=(0, 0, 0))
        yaw = point.get("yaw")
        if yaw is not None:
            length = max(14, scale * 7)
            draw.line((x, y, x + math.cos(yaw) * length, y - math.sin(yaw) * length), fill=color, width=max(2, scale))
        draw.text((x + radius + 3, y - radius), point["label"], fill=color)
    draw.rectangle((8, 8, min(rendered.width - 8, 790), 34), fill=(255, 255, 255), outline=(60, 60, 60))
    draw.text((14, 14), title, fill=(0, 0, 0))
    draw.text((14, 40), "black=occupied, gray=inflated, orange=AABB obstacle, cyan=measured path, yellow=CuRobo plan", fill=(0, 0, 0))
    output.parent.mkdir(parents=True, exist_ok=True)
    rendered.save(output)


class NavigationToolDiagnostic:
    def __init__(self, backend: Any, session: Any, output_dir: Path, args: argparse.Namespace) -> None:
        self.backend = backend
        self.session = session
        self.tools: dict[str, Callable[..., Any]] = session.bound_tools.functions()
        self.output_dir = output_dir
        self.args = args

    def _capture_rgb(self, name: str) -> Path:
        rgb = self.session.runtime.get_camera_observation("head_camera")["images"]["rgb"]
        path = self.output_dir / "camera" / f"{name}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(np.asarray(rgb)[..., :3].astype(np.uint8)).save(path)
        return path

    def _runtime_pose(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        position, quaternion_wxyz, yaw = self.session.runtime.get_base_pose_world()
        return np.asarray(position), np.asarray(quaternion_wxyz)[[1, 2, 3, 0]], np.asarray(yaw)

    def _check_realtime_position(self, label: str) -> dict[str, Any]:
        tool_position, tool_quaternion, tool_yaw = self.tools["get_robot_position"]()
        runtime_position, runtime_quaternion, runtime_yaw = self._runtime_pose()
        result = {
            "label": label,
            "tool": _pose_record(tool_position, tool_quaternion, quaternion_order="xyzw"),
            "runtime_immediate": _pose_record(runtime_position, runtime_quaternion, quaternion_order="xyzw"),
            "position_error_m": np.asarray(tool_position) - runtime_position,
            "quaternion_error_l2": float(np.linalg.norm(np.asarray(tool_quaternion) - runtime_quaternion)),
            "yaw_error_rad": float(np.asarray(tool_yaw) - runtime_yaw),
        }
        result["matches_immediate_runtime"] = bool(
            np.allclose(tool_position, runtime_position, atol=1e-8)
            and np.allclose(tool_quaternion, runtime_quaternion, atol=1e-8)
            and np.allclose(tool_yaw, runtime_yaw, atol=1e-8)
        )
        return result

    def _estimated_pose_and_points(self, prompt: str) -> tuple[dict[str, Any], np.ndarray]:
        position, quaternion_wxyz, extent, points, _ = self.tools["get_object_pose"](prompt, True)
        if position is None or points is None:
            raise RuntimeError(f"get_object_pose({prompt!r}) returned no pose/point cloud")
        return {
            "prompt": prompt,
            "pose": _pose_record(position, quaternion_wxyz, quaternion_order="wxyz"),
            "obb_extent_m": extent,
            "point_count": int(len(points)),
        }, np.asarray(points, dtype=np.float64)

    def _perception_geometry_attempt(self, prompt: str) -> dict[str, Any]:
        cursor = self.session.capabilities.diagnostic_cursor()
        try:
            estimate, points = self._estimated_pose_and_points(prompt)
        except Exception as error:
            return {
                "prompt": prompt,
                "success": False,
                "error_type": type(error).__name__,
                "error": str(error),
                "capability_events": self.session.capabilities.diagnostic_events_since(cursor),
            }
        return {
            "prompt": prompt,
            "success": True,
            "estimate": estimate,
            "point_count": int(len(points)),
            "points": points,
            "capability_events": self.session.capabilities.diagnostic_events_since(cursor),
        }

    def _build_map(self):
        from robolab.core.navigation.runtime_map import (
            RuntimeNavigationMapConfig,
            build_runtime_navigation_map,
            record_to_json,
        )

        grid, records = build_runtime_navigation_map(
            self.backend.env,
            config=RuntimeNavigationMapConfig(
                resolution=self.args.map_resolution,
                robot_footprint_radius=self.args.robot_footprint_radius,
                safety_margin=self.args.safety_margin,
            ),
            scene=str(self.args.task_file),
        )
        grid.save(self.output_dir / "maps" / "runtime_occupancy_grid.npz")
        grid.save_metadata(self.output_dir / "maps" / "runtime_occupancy_grid_metadata.json")
        _write_json(self.output_dir / "maps" / "obstacle_records.json", [record_to_json(record) for record in records])
        return grid, records

    def run(self) -> dict[str, Any]:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        report: dict[str, Any] = {
            "tool_ids": TOOL_IDS,
            "output_dir": self.output_dir,
            "task_file": self.args.task_file,
            "scene_usd": "scene_1_task_2.usda",
        }

        report["realtime_position_before"] = self._check_realtime_position("before_any_motion")
        rotate_before = self._check_realtime_position("before_find_object_base_rotate")
        diagnostic_cursor = self.session.capabilities.diagnostic_cursor()
        found = bool(self.tools["find_object_base_rotate"](self.args.search_object_name))
        rotate_after = self._check_realtime_position("after_find_object_base_rotate")
        report["find_object_base_rotate"] = {
            "object_name": self.args.search_object_name,
            "found": found,
            "position_before": rotate_before["tool"],
            "position_after": rotate_after["tool"],
            "rotation_delta_rad": float(np.arctan2(
                np.sin(math.radians(float(rotate_after["tool"]["rpy_deg_xyz"][2]) - float(rotate_before["tool"]["rpy_deg_xyz"][2]))),
                np.cos(math.radians(float(rotate_after["tool"]["rpy_deg_xyz"][2]) - float(rotate_before["tool"]["rpy_deg_xyz"][2]))),
            )),
        }
        report["find_object_base_rotate"].update(
            capability_events=self.session.capabilities.diagnostic_events_since(diagnostic_cursor),
        )
        report["find_object_base_rotate"]["sam3_debug_images"] = sorted(
            str(path.relative_to(self.output_dir))
            for path in (self.output_dir / "sam3_debug").glob("*.png")
        )

        report["get_navigation_pose"] = {"called": False}
        report["navigate_to_pose"] = {
            "called": False,
            "success": False,
            "requested_goal_reached": False,
        }
        if found:
            table_result = self._perception_geometry_attempt(
                self.args.kitchen_table_perception_prompt
            )
            object_result = self._perception_geometry_attempt(
                self.args.search_object_name
            )
            report["get_navigation_pose_input_test"] = {
                "table": {key: value for key, value in table_result.items() if key != "points"},
                "object": {key: value for key, value in object_result.items() if key != "points"},
                "success": bool(table_result["success"] and object_result["success"]),
            }
            if table_result["success"] and object_result["success"]:
                goal = self.tools["get_navigation_pose"](
                    table_result["points"], object_result["points"]
                )
                report["get_navigation_pose"] = {
                    "called": True,
                    "table": table_result["estimate"],
                    "object": object_result["estimate"],
                    "navigation_goal_xyyaw": goal,
                    "navigation_goal_yaw_deg": float(np.rad2deg(goal[2])),
                }

                navigation_before = self._check_realtime_position(
                    "before_navigate_to_pose"
                )
                navigation_result = self.tools["navigate_to_pose"](goal)
                navigation_after = self._check_realtime_position(
                    "after_navigate_to_pose"
                )
                if not isinstance(navigation_result, dict):
                    raise RuntimeError(
                        "navigate_to_pose returned a non-structured result: "
                        f"{navigation_result!r}"
                    )
                final_position = np.asarray(
                    navigation_after["tool"]["xyz_m"], dtype=np.float64
                )
                final_yaw = math.radians(
                    float(navigation_after["tool"]["rpy_deg_xyz"][2])
                )
                goal_array = np.asarray(goal, dtype=np.float64)
                position_error = float(
                    np.linalg.norm(final_position[:2] - goal_array[:2])
                )
                yaw_error = float(
                    abs(
                        np.arctan2(
                            np.sin(goal_array[2] - final_yaw),
                            np.cos(goal_array[2] - final_yaw),
                        )
                    )
                )
                report["navigate_to_pose"] = {
                    "called": True,
                    "result": navigation_result,
                    "success": bool(navigation_result.get("success", False)),
                    "requested_goal_reached": bool(
                        navigation_result.get("requested_goal_reached", False)
                    ),
                    "candidate_goal_reached": bool(
                        navigation_result.get("candidate_goal_reached", False)
                    ),
                    "candidate_index": navigation_result.get("candidate_index"),
                    "candidate_number": navigation_result.get("candidate_number"),
                    "candidate_goal_pose": navigation_result.get(
                        "candidate_goal_pose"
                    ),
                    "candidate_attempts": navigation_result.get(
                        "candidate_attempts", []
                    ),
                    "position_before": navigation_before["tool"],
                    "position_after": navigation_after["tool"],
                    "position_error_to_requested_goal_m": position_error,
                    "yaw_error_to_requested_goal_rad": yaw_error,
                }

        # Keep get_navigation_pose map diagnostics independently switchable.
        # navigate_to_pose writes its own A* plan and execution artifacts.
        navigation_pose_debug_enabled = bool(
            getattr(self.args, "navigation_pose_debug", False)
        )
        navigate_debug_enabled = bool(self.args.debug)
        if navigation_pose_debug_enabled:
            grid, records = self._build_map()
            robot_after = report["find_object_base_rotate"]["position_after"]
            _render_grid(
                grid,
                self.output_dir / "maps" / "00_runtime_obstacle_map.png",
                title="runtime occupancy grid after find_object_base_rotate",
                records=records,
                points=[
                    {"xy": robot_after["xyz_m"][:2], "yaw": math.radians(robot_after["rpy_deg_xyz"][2]), "label": "robot after search", "color": (20, 175, 90)},
                ],
            )
            if report["get_navigation_pose"].get("called"):
                goal = report["get_navigation_pose"]["navigation_goal_xyyaw"]
                table_estimate = report["get_navigation_pose"]["table"]
                object_estimate = report["get_navigation_pose"]["object"]
                _render_grid(
                    grid,
                    self.output_dir / "maps" / "01_docking_goal_debug.png",
                    title="get_navigation_pose from one post-search RGB-D frame",
                    records=records,
                    points=[
                        {"xy": object_estimate["pose"]["xyz_m"][:2], "label": "apple", "color": (230, 40, 40)},
                        {"xy": table_estimate["pose"]["xyz_m"][:2], "label": "kitchen counter", "color": (135, 50, 180)},
                        {"xy": goal[:2], "yaw": goal[2], "label": "docking goal", "color": (20, 100, 240)},
                        {"xy": robot_after["xyz_m"][:2], "yaw": math.radians(robot_after["rpy_deg_xyz"][2]), "label": "robot after search", "color": (20, 175, 90)},
                    ],
                )

        if navigate_debug_enabled:
            navigation_debug_dir = self.output_dir / "navigation_debug"
            report["navigate_to_pose"]["debug_artifacts"] = sorted(
                str(path.relative_to(self.output_dir))
                for path in navigation_debug_dir.glob("*")
                if path.is_file()
            )

        _write_json(self.output_dir / "navigation_tool_diagnostic.json", report)
        return report


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task-file", default=str(PROJECT_ROOT / "robolab/tasks/apple_plate.py"))
    parser.add_argument("--service-config", default=str(PROJECT_ROOT / "configs/agent_tools/services_remote_models.yaml"))
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "outputs/navigation_tool_diagnostic"))
    parser.add_argument("--search-object-name", default="apple")
    parser.add_argument(
        "--search-object-prim-path",
        default="/root/kitchen/model_apple_003_69323",
    )
    parser.add_argument("--kitchen-table-name", default="kitchen counter")
    parser.add_argument(
        "--kitchen-table-perception-prompt", default="kitchen counter"
    )
    parser.add_argument(
        "--kitchen-table-prim-path",
        default="/root/kitchen/model_largecabinet",
    )
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--registration-decimation", type=int, default=8)
    parser.add_argument("--renderer", choices=("realtime", "pathtracing"), default="realtime")
    parser.add_argument("--rendering-type", choices=("performance", "balanced", "quality"), default=None)
    parser.add_argument("--map-resolution", type=float, default=0.02)
    parser.add_argument("--robot-footprint-radius", type=float, default=0.20)
    parser.add_argument("--safety-margin", type=float, default=0.10)
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Save every SAM3 input RGB and its score-coded mask overlay.",
    )
    parser.add_argument(
        "--navigation-pose-debug",
        action="store_true",
        help="Also build the pre-navigation occupancy-map debug artifacts.",
    )
    parser.add_argument("--yes", action="store_true", help="Required: this diagnostic rotates and navigates the physical base.")
    from isaaclab.app import AppLauncher
    AppLauncher.add_app_launcher_args(parser)
    args = parser.parse_args()
    if not args.yes:
        parser.error("--yes is required because this diagnostic moves the base")
    if args.map_resolution <= 0.0:
        parser.error("--map-resolution must be positive")
    args.enable_cameras = True
    args.task_file = Path(args.task_file).expanduser().resolve()
    required_task = (PROJECT_ROOT / "robolab/tasks/apple_plate.py").resolve()
    if args.task_file != required_task:
        parser.error(
            f"This diagnostic exclusively uses {required_task}; got {args.task_file}"
        )
    args.service_config = Path(args.service_config).expanduser().resolve()
    args.output_dir = Path(args.output_dir).expanduser().resolve()
    return args


def main() -> int:
    args = _parse_args()
    from isaaclab.app import AppLauncher
    app_launcher = AppLauncher(args)
    simulation_app = app_launcher.app
    backend = None
    session = None
    full_flow_capture_token = None
    output_dir = args.output_dir / datetime.now().strftime("run_%Y%m%d_%H%M%S")
    try:
        import robolab.constants as constants
        from robolab.core.runtime import IsaacLift2Runtime, configure_lift2_runtime
        from robolab.core.task.task_utils import load_task_from_file
        from robolab.eval.tool_session import Lift2ToolSession
        from robolab.registrations.full_scene import register_full_scene_envs

        output_dir.mkdir(parents=True, exist_ok=False)
        os.environ["LYT_OUTPUT_DIR"] = str(output_dir)
        constants.set_output_dir(str(output_dir))
        load_task_from_file(str(args.task_file))
        generated = register_full_scene_envs(task=str(args.task_file), action_mode="joint_position", decimation=args.registration_decimation)
        env_cfg_type = generated[args.task_file.stem]
        configure_lift2_runtime(env_cfg_type, device=args.device, renderer=args.renderer, rendering_mode=args.rendering_type)
        backend = IsaacLift2Runtime(enable_render=True, viser_debug=args.debug)
        backend.reset(seed=args.seed)
        session = Lift2ToolSession.create(backend, TOOL_IDS, output_dir=output_dir, service_config=args.service_config, device=args.device)
        session.begin_episode()
        full_flow_capture_token = session.runtime.start_head_camera_video_capture()
        report = NavigationToolDiagnostic(backend, session, output_dir, args).run()
        full_flow_video = session.runtime.finish_head_camera_video_capture(
            full_flow_capture_token,
            output_dir / "navigation_full_flow_head_camera.mp4",
        )
        full_flow_capture_token = None
        report["full_flow_head_camera_video"] = full_flow_video
        _write_json(output_dir / "navigation_tool_diagnostic.json", report)
        print(f"Navigation tool diagnostic complete: {output_dir}")
        print(f"find_object_base_rotate found: {report['find_object_base_rotate']['found']}")
        navigation = report.get("navigate_to_pose", {})
        print(
            "navigate_to_pose: "
            f"success={navigation.get('success')} "
            f"candidate_index={navigation.get('candidate_index')} "
            f"candidate_number={navigation.get('candidate_number')} "
            f"requested_goal_reached={navigation.get('requested_goal_reached')}"
        )
        for attempt in navigation.get("candidate_attempts", []):
            print(
                "  candidate "
                f"{attempt.get('candidate_index')}: "
                f"planned={attempt.get('planned')} "
                f"executed={attempt.get('executed')} "
                f"reached={attempt.get('reached')} "
                f"failure_reason={attempt.get('failure_reason')}"
            )
        complete_success = bool(
            report["find_object_base_rotate"]["found"]
            and report.get("get_navigation_pose", {}).get("called")
            and navigation.get("success")
        )
        return 0 if complete_success else 2
    except Exception as error:
        output_dir.mkdir(parents=True, exist_ok=True)
        _write_json(output_dir / "failure.json", {"error_type": type(error).__name__, "message": str(error), "traceback": traceback.format_exc()})
        print(f"Navigation tool diagnostic failed; evidence saved to: {output_dir}", file=sys.stderr)
        traceback.print_exc()
        return 1
    finally:
        if session is not None and full_flow_capture_token is not None:
            try:
                session.runtime.finish_head_camera_video_capture(
                    full_flow_capture_token,
                    output_dir / "navigation_full_flow_head_camera.mp4",
                )
            except Exception as video_error:
                _write_json(
                    output_dir / "full_flow_video_error.json",
                    {
                        "error_type": type(video_error).__name__,
                        "message": str(video_error),
                    },
                )
        if session is not None:
            session.close()
        if backend is not None:
            backend.close()
        simulation_app.close()


if __name__ == "__main__":
    raise SystemExit(main())
