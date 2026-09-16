"""Semantic room labels and fixed long-range navigation destinations."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_ROOM_CONFIG = PROJECT_ROOT / "configs/navigation/lift2_rooms_v1.json"


def load_room_config(path: str | Path = DEFAULT_ROOM_CONFIG) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if payload.get("coordinate_frame") != "scene_local_xy":
        raise ValueError("Room configuration must use scene_local_xy coordinates")
    rooms = payload.get("rooms")
    if set(rooms or {}) != {"kitchen", "living_room", "dining_room", "bedroom"}:
        raise ValueError("Room configuration must contain exactly four benchmark rooms")
    for room_name, room in rooms.items():
        polygon = np.asarray(room.get("polygon_xy"), dtype=np.float64)
        if polygon.ndim != 2 or polygon.shape[1] != 2 or len(polygon) < 3:
            raise ValueError(f"Invalid polygon for {room_name}")
        points = room.get("points") or {}
        if "transfer" not in points:
            raise ValueError(f"Room {room_name} has no transfer point")
        for point_name, pose in points.items():
            values = np.asarray(pose, dtype=np.float64)
            if values.shape != (3,) or not np.all(np.isfinite(values)):
                raise ValueError(f"Invalid pose for {room_name}.{point_name}")
            inside_own_room = _point_in_polygon(values[:2], polygon)
            inside_floorplan = any(
                _point_in_polygon(
                    values[:2], np.asarray(candidate["polygon_xy"], dtype=np.float64)
                )
                for candidate in rooms.values()
            )
            if point_name == "transfer" and not inside_floorplan:
                raise ValueError(
                    f"Transfer destination {room_name}.{point_name} lies outside the floorplan"
                )
            if point_name != "transfer" and not inside_own_room:
                raise ValueError(
                    f"Destination {room_name}.{point_name} lies outside its room polygon"
                )
    return payload


def normalize_destination(destination: str, config: dict[str, Any]) -> tuple[str, str]:
    text = str(destination).strip().lower().replace("-", "_")
    if "." in text:
        room_text, point_name = text.split(".", 1)
    elif ":" in text:
        room_text, point_name = text.split(":", 1)
    else:
        room_text, point_name = text, "transfer"
    room_name = None
    for candidate, room in config["rooms"].items():
        aliases = {candidate, *(str(item).lower().replace("-", "_") for item in room.get("aliases", ())) }
        if room_text in aliases:
            room_name = candidate
            break
    if room_name is None:
        raise ValueError(f"Unknown room {room_text!r}; expected kitchen, living_room, dining_room, or bedroom")
    point_name = point_name.strip().lower().replace("-", "_")
    if point_name not in config["rooms"][room_name]["points"]:
        available = sorted(config["rooms"][room_name]["points"])
        raise ValueError(f"Unknown destination {room_name}.{point_name}; available: {available}")
    return room_name, point_name


def classify_room(local_xy, config: dict[str, Any]) -> str | None:
    point = np.asarray(local_xy, dtype=np.float64).reshape(2)
    matches: list[tuple[float, str]] = []
    for room_name, room in config["rooms"].items():
        polygon = np.asarray(room["polygon_xy"], dtype=np.float64)
        if _point_in_polygon(point, polygon):
            # Resolve shared-boundary ambiguity deterministically by centroid distance.
            matches.append((float(np.linalg.norm(point - polygon.mean(axis=0))), room_name))
    return min(matches)[1] if matches else None


def world_destinations(config: dict[str, Any], origin_xy) -> dict[str, dict[str, list[float]]]:
    origin = np.asarray(origin_xy, dtype=np.float64).reshape(2)
    result: dict[str, dict[str, list[float]]] = {}
    for room_name, room in config["rooms"].items():
        result[room_name] = {}
        for point_name, pose in room["points"].items():
            values = np.asarray(pose, dtype=np.float64).copy()
            values[:2] += origin
            result[room_name][point_name] = values.tolist()
    return result


def route_length(waypoints_xy) -> float:
    points = np.asarray(waypoints_xy, dtype=np.float64).reshape(-1, 2)
    if len(points) < 2:
        return 0.0
    return float(np.linalg.norm(np.diff(points, axis=0), axis=1).sum())


def _point_in_polygon(point: np.ndarray, polygon: np.ndarray) -> bool:
    x, y = float(point[0]), float(point[1])
    inside = False
    previous = polygon[-1]
    for current in polygon:
        x0, y0 = float(previous[0]), float(previous[1])
        x1, y1 = float(current[0]), float(current[1])
        if (y0 > y) != (y1 > y):
            crossing_x = (x1 - x0) * (y - y0) / (y1 - y0) + x0
            if x < crossing_x:
                inside = not inside
        previous = current
    return inside
