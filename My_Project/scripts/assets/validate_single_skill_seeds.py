#!/usr/bin/env python3
"""Validate fixed single-skill seed manifests and sample them in Isaac Sim."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.assets.build_single_skill_seeds import _support_coverage as _mesh_support_coverage, extraction_gap
from scripts.assets.optimize_single_skill_tasks import _joint_position

DEFAULT_CONFIG = PROJECT_ROOT / "configs/benchmark/single_skill_seed_pipeline_24.json"


def _resolve(value: str | Path) -> Path:
    path = Path(value).expanduser()
    return path.resolve() if path.is_absolute() else (PROJECT_ROOT / path).resolve()


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _under(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip("/") + "/")


def _aabb(stage, path: str, Usd, UsdGeom):
    cache = UsdGeom.BBoxCache(
        Usd.TimeCode.Default(),
        [UsdGeom.Tokens.default_, UsdGeom.Tokens.render, UsdGeom.Tokens.proxy],
    )
    box = cache.ComputeWorldBound(stage.GetPrimAtPath(path)).ComputeAlignedBox()
    return ([float(value) for value in box.GetMin()], [float(value) for value in box.GetMax()])


def _support_coverage(
    stage,
    path: str,
    Usd,
    UsdGeom,
    UsdPhysics,
    *,
    metric_path: str | None = None,
) -> dict[str, Any]:
    lower, upper = _aabb(stage, path, Usd, UsdGeom)
    metric_lower, metric_upper = (
        (lower, upper)
        if metric_path is None
        else _aabb(stage, metric_path, Usd, UsdGeom)
    )
    inset = 0.2
    probes = [
        ((lower[0] + upper[0]) * 0.5, (lower[1] + upper[1]) * 0.5),
        (lower[0] * (1.0 - inset) + upper[0] * inset, lower[1] * (1.0 - inset) + upper[1] * inset),
        (lower[0] * inset + upper[0] * (1.0 - inset), lower[1] * (1.0 - inset) + upper[1] * inset),
        (lower[0] * (1.0 - inset) + upper[0] * inset, lower[1] * inset + upper[1] * (1.0 - inset)),
        (lower[0] * inset + upper[0] * (1.0 - inset), lower[1] * inset + upper[1] * (1.0 - inset)),
    ]
    boxes = []
    for prim in stage.TraverseAll():
        candidate_path = str(prim.GetPath())
        if _under(candidate_path, path) or not UsdPhysics.CollisionAPI(prim):
            continue
        try:
            candidate = _aabb(stage, candidate_path, Usd, UsdGeom)
        except Exception:
            continue
        gap = lower[2] - candidate[1][2]
        if -0.05 <= gap <= 0.05:
            boxes.append(candidate)
    covered = [
        any(
            box[0][0] - 1e-5 <= x <= box[1][0] + 1e-5
            and box[0][1] - 1e-5 <= y <= box[1][1] + 1e-5
            for box in boxes
        )
        for x, y in probes
    ]
    matched_boxes = [
        box
        for box in boxes
        if any(
            box[0][0] - 1e-5 <= x <= box[1][0] + 1e-5
            and box[0][1] - 1e-5 <= y <= box[1][1] + 1e-5
            for x, y in probes
        )
    ]
    if not matched_boxes:
        return {
            "probe_coverage": covered,
            "supported": all(covered),
            "metric_path": metric_path or path,
            "metric_center_to_nearest_support_collider_edge_m": math.inf,
            "horizontal_aabb_clearance_m": -math.inf,
            "center_to_nearest_support_edge_m": math.inf,
        }
    support_lower = [
        min(box[0][axis] for box in matched_boxes) for axis in range(3)
    ]
    support_upper = [
        max(box[1][axis] for box in matched_boxes) for axis in range(3)
    ]
    center = [
        (metric_lower[axis] + metric_upper[axis]) * 0.5 for axis in range(3)
    ]
    center_xy = np.asarray(center[:2], dtype=np.float64)
    individual_edge_distances = []
    for box in matched_boxes:
        lower_xy = np.asarray(box[0][:2], dtype=np.float64)
        upper_xy = np.asarray(box[1][:2], dtype=np.float64)
        outside = np.maximum(
            np.maximum(lower_xy - center_xy, center_xy - upper_xy), 0.0
        )
        if np.any(outside > 0.0):
            individual_edge_distances.append(float(np.linalg.norm(outside)))
        else:
            individual_edge_distances.append(
                float(np.min(np.r_[center_xy - lower_xy, upper_xy - center_xy]))
            )
    return {
        "probe_coverage": covered,
        "supported": all(covered),
        "metric_path": metric_path or path,
        "metric_center_to_nearest_support_collider_edge_m": min(
            individual_edge_distances
        ),
        "horizontal_aabb_clearance_m": min(
            metric_lower[0] - support_lower[0],
            support_upper[0] - metric_upper[0],
            metric_lower[1] - support_lower[1],
            support_upper[1] - metric_upper[1],
        ),
        "center_to_nearest_support_edge_m": min(
            center[0] - support_lower[0],
            support_upper[0] - center[0],
            center[1] - support_lower[1],
            support_upper[1] - center[1],
        ),
    }


def _quat_error_deg(left: list[float], right: list[float]) -> float:
    dot = abs(sum(a * b for a, b in zip(left, right)))
    return math.degrees(2.0 * math.acos(min(1.0, max(-1.0, dot))))


def _declared_edge_metric(stage, anchor_path: str, edge_xy, Usd, UsdGeom):
    lower, upper = _aabb(stage, anchor_path, Usd, UsdGeom)
    center = np.asarray(((lower[0] + upper[0]) * 0.5, (lower[1] + upper[1]) * 0.5))
    half = np.asarray(((upper[0] - lower[0]) * 0.5, (upper[1] - lower[1]) * 0.5))
    start, end = np.asarray(edge_xy, dtype=np.float64)
    delta = end - start
    fraction = float(np.clip(np.dot(center - start, delta) / np.dot(delta, delta), 0.0, 1.0))
    nearest = start + fraction * delta
    vector = center - nearest
    distance = float(np.linalg.norm(vector))
    direction = vector / max(distance, 1.0e-12)
    clearance = distance - float(np.dot(np.abs(direction), half))
    return distance, clearance


def _world_pose(stage, path: str, Gf, Usd, UsdGeom) -> dict[str, list[float]] | None:
    prim = stage.GetPrimAtPath(path)
    if not prim.IsValid():
        return None
    transform = Gf.Transform(UsdGeom.XformCache(Usd.TimeCode.Default()).GetLocalToWorldTransform(prim))
    quat = transform.GetRotation().GetQuat()
    imaginary = quat.GetImaginary()
    values = [float(quat.GetReal()), *(float(imaginary[i]) for i in range(3))]
    norm = math.sqrt(sum(value * value for value in values))
    if not norm:
        return None
    return {
        "position": [float(v) for v in transform.GetTranslation()],
        "quaternion_wxyz": [value / norm for value in values],
    }


def _pose_delta(before, after) -> dict[str, float]:
    if before is None or after is None:
        return {"translation_m": math.inf, "rotation_deg": math.inf, "vertical_m": math.inf}
    return {
        "translation_m": math.dist(before["position"], after["position"]),
        "rotation_deg": _quat_error_deg(before["quaternion_wxyz"], after["quaternion_wxyz"]),
        "vertical_m": after["position"][2] - before["position"][2],
    }


def _task_group(number: int, groups: dict[str, list[int]]) -> str:
    matches = [name for name, task_numbers in groups.items() if number in task_numbers]
    if len(matches) != 1:
        raise ValueError(f"Task_{number:02d} has invalid task-group mapping: {matches}")
    return matches[0]


def _expanded_task(catalog, task):
    profiles = []
    for name in task.get("articulated_profiles", []):
        profile = dict(catalog["profiles"][name])
        profile["name"] = name
        profiles.append(profile)
    return {**task, "articulated_targets": profiles}


def _manifest_path(config, task) -> Path:
    return _resolve(config["scene_root"]) / Path(task["source"]).stem / task.get("seed_directory", "seeds") / "manifest.json"


def _validate_seed_record(stage, record, task, group, config, modules) -> list[str]:
    Gf, Usd, UsdGeom, UsdLux, UsdPhysics = modules
    errors = []
    physics_scene = record.get("physics_scene") or {}
    physics_prim = stage.GetPrimAtPath(physics_scene.get("prim_path", ""))
    stack_attr = physics_prim.GetAttribute("physxScene:gpuCollisionStackSize") if physics_prim.IsValid() else None
    stack_value = stack_attr.Get() if stack_attr and stack_attr.IsValid() else None
    expected_stack = int(config["validation"]["gpu_collision_stack_size_bytes"])
    if stack_value is None or int(stack_value) != expected_stack:
        errors.append("seed PhysicsScene GPU collision stack size is missing or incorrect")
    expected_direction = [float(value) for value in config["validation"]["gravity_direction"]]
    direction_attr = physics_prim.GetAttribute("physics:gravityDirection") if physics_prim.IsValid() else None
    direction = direction_attr.Get() if direction_attr and direction_attr.IsValid() else None
    if direction is None or any(abs(float(direction[index]) - expected_direction[index]) > 1e-6 for index in range(3)):
        errors.append("seed PhysicsScene gravity direction is missing or incorrect")
    magnitude_attr = physics_prim.GetAttribute("physics:gravityMagnitude") if physics_prim.IsValid() else None
    magnitude = magnitude_attr.Get() if magnitude_attr and magnitude_attr.IsValid() else None
    if magnitude is None or abs(float(magnitude) - float(config["validation"]["gravity_magnitude_m_s2"])) > 1e-6:
        errors.append("seed PhysicsScene gravity magnitude is missing or incorrect")
    spec = task.get("extraction_clearance")
    if spec:
        gap = extraction_gap(stage, spec, task["dynamic_objects"][0], Usd, UsdGeom)
        if gap < spec["minimum_m"] - 1e-6:
            errors.append(f"insufficient extraction clearance: {gap:.5f} m")
    ordinary_limit = float(config["randomization"]["ordinary_object"]["xy_jitter_m"])
    ordinary_yaw_limit = float(config["randomization"]["ordinary_object"].get("yaw_jitter_deg", 0.0))
    articulated_limit = float(config["randomization"]["articulated_asset"]["xy_jitter_m"])
    articulated_yaw_limit = float(config["randomization"]["articulated_asset"]["yaw_jitter_deg"])
    articulated_roots = {target["asset_root"] for target in task.get("articulated_targets", [])}
    for path, state in record["root_states"].items():
        actual = _world_pose(stage, path, Gf, Usd, UsdGeom)
        if actual is None:
            errors.append(f"missing randomized root {path}")
            continue
        if math.dist(actual["position"], state["position_world_m"]) > 2e-5:
            errors.append(f"root position does not match manifest: {path}")
        # Gf.Transform may collapse sub-0.03 degree rotations while removing
        # non-uniform scale.  The authored quaternion remains exact; tolerate
        # that decomposition floor during the composed-stage check.
        if _quat_error_deg(actual["quaternion_wxyz"], state["quaternion_wxyz"]) > 0.05:
            errors.append(f"root orientation does not match manifest: {path}")
        correlated_group = (
            group == "correlated_pick_place"
            or group == "correlated"
            or group.endswith("_correlated")
        )
        if not correlated_group and "accessible_layout" not in state and state.get("randomization_class") != "object_follow":
            is_articulated = path in articulated_roots
            # The manifest carries the sampled value; validate each root against
            # the sampler used for its entity class.  Articulated and ordinary
            # ranges are both explicit, so ordinary objects are no longer
            # silently accepted with a hard-coded zero yaw.
            limit = articulated_limit if is_articulated else ordinary_limit
            if any(abs(float(state["position_delta_m"][axis])) > limit + 1e-6 for axis in (0, 1)):
                errors.append(f"root XY jitter exceeds configured range: {path}")
            if state.get("randomization_class") == "object":
                jitter = float(state.get("yaw_jitter_deg", state["yaw_delta_deg"]))
                if abs(jitter) > ordinary_yaw_limit + 1e-6:
                    errors.append(f"object yaw jitter exceeds configured range: {path}")
                base = float(state.get("yaw_base_deg", 0.0))
                if min(abs(base - candidate) for candidate in (0.0, 90.0, 180.0, 270.0)) > 1e-6:
                    errors.append(f"object yaw base is not cardinal: {path}")
            else:
                if abs(float(state["yaw_delta_deg"])) > articulated_yaw_limit + 1e-6:
                    errors.append(f"container yaw jitter exceeds configured range: {path}")
        declared_edge = state.get("accessible_edge")
        if declared_edge is not None:
            distance, clearance = _declared_edge_metric(
                stage,
                str(declared_edge["anchor_path"]),
                declared_edge["edge_world_xy"],
                Usd,
                UsdGeom,
            )
            minimum = float(config["randomization"]["ordinary_object"]["minimum_support_edge_clearance_m"])
            maximum = float(config["randomization"]["ordinary_object"]["maximum_center_to_support_edge_m"])
            if clearance < minimum - 1.0e-6:
                errors.append(f"interaction entity is too close to its robot-accessible edge: {path}")
            if distance > maximum + 1.0e-6:
                errors.append(f"interaction entity is too far from its robot-accessible edge: {path}")
            if abs(distance - float(declared_edge["center_distance_m"])) > 2.0e-5:
                errors.append(f"accessible-edge distance does not match manifest: {path}")
            if abs(clearance - float(declared_edge["aabb_clearance_m"])) > 2.0e-5:
                errors.append(f"accessible-edge clearance does not match manifest: {path}")
        expected_support = state.get("support", {}).get("probe_coverage")
        if expected_support is not None:
            actual_support = _mesh_support_coverage(
                stage, path, Usd, UsdGeom, UsdPhysics
            )
            actual_coverage = actual_support["probe_coverage"]
            if expected_support != actual_coverage or not all(actual_coverage):
                errors.append(f"randomized dynamic root is not fully supported by collision geometry: {path}")
            object_cfg = config["randomization"]["ordinary_object"]
            minimum_clearance = float(
                object_cfg.get("minimum_support_edge_clearance_m", 0.0)
            )
            maximum_center_distance = float(
                object_cfg.get("maximum_center_to_support_edge_m", math.inf)
            )
            if group != "navigation" and actual_support["horizontal_aabb_clearance_m"] < minimum_clearance - 1e-6:
                errors.append(f"randomized dynamic root is too close to a support edge: {path}")
            if group != "navigation" and actual_support["center_to_nearest_support_edge_m"] > maximum_center_distance + 1e-6:
                errors.append(f"randomized dynamic root is too far from every support edge: {path}")
        expected_interaction = state.get("interaction_support")
        if expected_interaction is not None:
            metric_path = str(expected_interaction["metric_path"])
            support_entity_path = str(
                expected_interaction.get("support_entity_path", path)
            )
            actual_interaction = _mesh_support_coverage(
                stage,
                support_entity_path,
                Usd,
                UsdGeom,
                UsdPhysics,
                metric_path=metric_path,
            )
            interaction_cfg = config["randomization"]["interaction_anchor"]
            # ``support_entity_path`` is a reference body used to identify the
            # tabletop collider whose boundary defines the interaction
            # distance.  It is not necessarily required to fit wholly inside
            # that collider: built-in appliances can intentionally overhang a
            # counter, and an opened articulated door expands the root AABB.
            # The ordinary-object support check above remains strict.  Here we
            # validate the actual handle/interaction point against the same
            # collider boundary, matching the seed builder's acceptance rule.
            if not actual_interaction["supporting_colliders"]:
                errors.append(
                    f"interaction anchor has no tabletop reference collider: {metric_path}"
                )
            interaction_distance = actual_interaction[
                "metric_center_to_nearest_support_collider_edge_m"
            ]
            if interaction_distance < float(
                interaction_cfg["minimum_support_edge_clearance_m"]
            ) - 1e-6:
                errors.append(
                    f"interaction anchor is too close to a support edge: {metric_path}"
                )
            if interaction_distance > float(
                interaction_cfg["maximum_center_to_support_edge_m"]
            ) + 1e-6:
                errors.append(
                    f"interaction anchor is too far from every support edge: {metric_path}"
                )

    for path, state in record["joint_states"].items():
        state_name = "linear" if state["joint_type"] == "prismatic" else "angular"
        prim = stage.GetPrimAtPath(path)
        value = prim.GetAttribute(f"state:{state_name}:physics:position").Get() if prim.IsValid() else None
        if value is None or abs(float(value) - float(state["authored_position"])) > 2e-5:
            errors.append(f"joint state does not match manifest: {path}")
        actual_limits = [
            float(prim.GetAttribute("physics:lowerLimit").Get()),
            float(prim.GetAttribute("physics:upperLimit").Get()),
        ] if prim.IsValid() else []
        if len(actual_limits) != 2 or any(
            abs(actual - expected) > 2e-5
            for actual, expected in zip(actual_limits, state["authored_limits"])
        ):
            errors.append(f"rebased joint limits do not match manifest: {path}")
        if prim.IsValid():
            _, coordinate = _joint_position(stage, prim, state["body0"], state["body1"], Gf, UsdGeom, UsdPhysics)
            tolerance = 0.001 if state_name == "angular" else 0.00001
            if abs(coordinate - float(state["authored_position"])) > tolerance:
                errors.append(f"joint position measured from body poses differs from manifest: {path} ({coordinate})")
        body_pose = _world_pose(stage, state["body1"], Gf, Usd, UsdGeom)
        expected_pose = state["body1_pose"]
        if body_pose is None or math.dist(body_pose["position"], expected_pose["position"]) > 2e-5:
            errors.append(f"movable body position does not match manifest: {state['body1']}")
        elif _quat_error_deg(body_pose["quaternion_wxyz"], expected_pose["quaternion_wxyz"]) > 0.05:
            errors.append(f"movable body orientation does not match manifest: {state['body1']}")
        if not float(state["lower_limit"]) - 1e-6 <= float(state["position"]) <= float(state["upper_limit"]) + 1e-6:
            errors.append(f"joint state is outside its limits: {path}")
        initial = config["randomization"]["open_task_initial_state"]
        threshold = (state["travel"] * initial["closed_success_fraction"]
                     if state["joint_type"] == "prismatic" else initial["closed_success_threshold_deg"])
        if group.startswith("open_"):
            if float(state["opening"]) > threshold:
                errors.append(f"open-task initial state is not closed: {path}")
        elif group.startswith("close_"):
            profile = config["articulation_profiles"].get(state.get("profile", ""), {})
            low, high = profile.get(
                "close_opening_fraction",
                config["randomization"]["close_task_initial_state"]["opening_fraction"],
            )
            if not float(low) - 1e-6 <= float(state["opening_fraction"]) <= float(high) + 1e-6:
                errors.append(f"close-task opening fraction is outside configured range: {path}")
            if float(state["opening"]) <= threshold:
                errors.append(f"close-task initial state enters the configured closed-success range: {path}")

    navigation = record.get("navigation_start")
    if group == "navigation" or config["randomization"]["navigation_start"].get("all_tasks"):
        if not navigation:
            errors.append("navigation task has no randomized start")
        else:
            marker = config["randomization"]["navigation_start"]["prim_path"]
            actual = _world_pose(stage, marker, Gf, Usd, UsdGeom)
            if (not actual or navigation["prim_path"] != marker
                    or math.dist(actual["position"], navigation["position_world_m"]) > 2e-5
                    or _quat_error_deg(actual["quaternion_wxyz"], navigation["quaternion_wxyz"]) > 0.05):
                errors.append("composed robot start differs from manifest")
            limit = float(config["randomization"]["navigation_start"]["xy_jitter_m"])
            if any(abs(float(navigation["position_delta_m"][axis])) > limit + 1e-6 for axis in (0, 1)):
                errors.append("navigation start XY jitter exceeds configured range")
            if abs(float(navigation["yaw_delta_deg"])) > float(config["randomization"]["navigation_start"]["yaw_jitter_deg"]) + 1e-6:
                errors.append("navigation start yaw exceeds configured range")
    elif navigation is not None:
        errors.append("non-navigation task unexpectedly randomizes navigation start")

    lighting = record.get("lighting") or {}
    intensity_range = config["randomization"]["lighting"]["intensity_scale"]
    temperature_range = config["randomization"]["lighting"]["color_temperature_k"]
    if not intensity_range[0] <= float(lighting.get("global_intensity_scale", -1)) <= intensity_range[1]:
        errors.append("light intensity scale is outside configured visible range")
    if not temperature_range[0] <= float(lighting.get("color_temperature_k", -1)) <= temperature_range[1]:
        errors.append("light color temperature is outside configured visible range")
    return errors


def _static_validate(config_path, config, catalog, tasks, modules) -> tuple[list[dict], list[dict]]:
    Gf, Usd, UsdGeom, UsdLux, UsdPhysics = modules
    task_results = []
    physics_jobs = []
    expected_partitions = {name: int(count) for name, count in config["partitions"].items()}
    for task in tasks:
        task = _expanded_task(catalog, task)
        number = int(task["task_id"].split("_")[1])
        group = _task_group(number, config["task_groups"])
        manifest_path = _manifest_path(config, task)
        errors = []
        seed_errors = []
        if not manifest_path.is_file():
            task_results.append({"task_id": task["task_id"], "status": "fail", "errors": [f"missing manifest: {manifest_path}"], "seed_errors": []})
            continue
        manifest = _load_json(manifest_path)
        base_scene = _resolve(manifest["base_scene_usd"])
        if manifest.get("protocol_version") != config["protocol_version"]:
            errors.append("protocol version mismatch")
        if manifest.get("task_group") != group:
            errors.append("task group mismatch")
        if manifest.get("base_scene_sha256") != _sha256(base_scene):
            errors.append("base scene changed after seed generation")
        if manifest.get("pipeline_config_sha256") != _sha256(config_path):
            errors.append("pipeline config changed after seed generation")
        counts = {name: 0 for name in expected_partitions}
        expected_schedule = []
        next_seed_id = 1
        for partition, count in expected_partitions.items():
            expected_schedule.extend(
                (next_seed_id + index, partition, index + 1)
                for index in range(count)
            )
            next_seed_id += count
        actual_schedule = [
            (record.get("seed_id"), record.get("partition"), record.get("partition_index"))
            for record in manifest.get("seeds", [])
        ]
        if actual_schedule != expected_schedule:
            errors.append("seed schedule mismatch: manifest IDs/partitions are not the configured contiguous schedule")
        for record in manifest.get("seeds", []):
            counts[record["partition"]] = counts.get(record["partition"], 0) + 1
            scene_path = _resolve(record["scene_usd"])
            current_errors = []
            if not scene_path.is_file():
                current_errors.append(f"missing seed layer: {scene_path}")
            elif record.get("scene_sha256") != _sha256(scene_path):
                current_errors.append("seed layer hash mismatch")
            else:
                stage = Usd.Stage.Open(str(scene_path), Usd.Stage.LoadAll)
                if stage is None or not stage.GetDefaultPrim():
                    current_errors.append("seed USD cannot be composed")
                else:
                    current_errors.extend(_validate_seed_record(stage, record, task, group, config, modules))
            if current_errors:
                seed_errors.append({"seed_id": record.get("seed_id"), "errors": current_errors})
            physics_jobs.append((task, record))
        if counts != expected_partitions:
            errors.append(f"partition count mismatch: {counts} != {expected_partitions}")
        expected_total = sum(expected_partitions.values())
        if int(manifest.get("num_seeds", -1)) != expected_total:
            errors.append(f"seed count mismatch: {manifest.get('num_seeds')} != {expected_total}")
        task_results.append({
            "task_id": task["task_id"],
            "task_name": Path(task["source"]).stem,
            "task_group": group,
            "status": "pass" if not errors and not seed_errors else "fail",
            "errors": errors,
            "seed_errors": seed_errors,
        })
        print(f"[seed-static] {task['task_id']}: {task_results[-1]['status'].upper()} seeds={manifest.get('num_seeds', 0)}")
    return task_results, physics_jobs


def _sample_jobs(jobs, samples_per_partition: int):
    grouped = {}
    for task, record in jobs:
        key = (task["task_id"], record["partition"])
        grouped.setdefault(key, []).append((task, record))
    selected = []
    for values in grouped.values():
        values.sort(key=lambda item: int(item[1]["seed_id"]))
        count = min(samples_per_partition, len(values))
        if count <= 0:
            continue
        indices = sorted({round(index * (len(values) - 1) / max(1, count - 1)) for index in range(count)})
        selected.extend(values[index] for index in indices)
    return selected


def _rigid_bodies(stage, roots, UsdPhysics):
    paths = []
    for prim in stage.TraverseAll():
        path = str(prim.GetPath())
        if not any(_under(path, root) for root in roots):
            continue
        body = UsdPhysics.RigidBodyAPI(prim)
        if body and body.GetRigidBodyEnabledAttr().Get() is not False and body.GetKinematicEnabledAttr().Get() is not True:
            paths.append(path)
    return paths


def _play_job(context, timeline, app, task, record, config, modules, settle_frames, play_frames):
    Gf, Usd, UsdGeom, UsdLux, UsdPhysics = modules
    scene_path = _resolve(record["scene_usd"])
    errors = []
    timeline.stop()
    app.update()
    if not context.open_stage(str(scene_path)):
        return {"task_id": task["task_id"], "seed_id": record["seed_id"], "status": "fail", "errors": ["open_stage failed"]}
    stage = None
    for _ in range(1800):
        app.update()
        candidate = context.get_stage()
        loading = context.is_loading() if hasattr(context, "is_loading") else False
        if candidate is None or loading:
            continue
        root_path = Path(candidate.GetRootLayer().realPath or candidate.GetRootLayer().identifier).resolve()
        if root_path == scene_path:
            stage = candidate
            break
    if stage is None:
        return {
            "task_id": task["task_id"],
            "seed_id": record["seed_id"],
            "status": "fail",
            "errors": [f"stage loading timed out or returned the wrong root layer: {scene_path}"],
        }
    for _ in range(3):
        app.update()
    dynamic_roots = list(task.get("dynamic_objects", []))
    movable = [path for target in task["articulated_targets"] for path in target.get("movable_bodies", [])]
    fixed = [path for target in task["articulated_targets"] for path in target.get("fixed_bodies", [])]
    dynamic_bodies = _rigid_bodies(stage, dynamic_roots, UsdPhysics)
    before = {path: _world_pose(stage, path, Gf, Usd, UsdGeom) for path in dynamic_bodies + movable + fixed}
    timeline.play()
    for _ in range(settle_frames):
        app.update()
    settled = {path: _world_pose(stage, path, Gf, Usd, UsdGeom) for path in before}
    for _ in range(play_frames):
        app.update()
    final = {path: _world_pose(stage, path, Gf, Usd, UsdGeom) for path in before}
    timeline.stop()
    app.update()

    maximum_drop = float(config["validation"]["maximum_dynamic_drop_m"])
    maximum_fixed = float(config["validation"]["maximum_fixed_drift_m"])
    diagnostics = {"dynamic": {}, "movable": {}, "fixed": {}}
    for path in dynamic_bodies:
        total = _pose_delta(before[path], final[path])
        post_settle = _pose_delta(settled[path], final[path])
        diagnostics["dynamic"][path] = {"total": total, "post_settle": post_settle}
        if not math.isfinite(total["translation_m"]):
            errors.append(f"dynamic body has invalid pose: {path}")
        elif total["vertical_m"] < -maximum_drop:
            errors.append(f"dynamic body fell more than {maximum_drop} m: {path} -> {total}")
        if (total["translation_m"] > config["validation"].get("maximum_dynamic_shift_m", math.inf)
                or total["rotation_deg"] > config["validation"].get("maximum_dynamic_rotation_deg", math.inf)):
            errors.append(f"dynamic body changed initial pose: {path} -> {total}")
        if post_settle["translation_m"] > 0.04:
            errors.append(f"dynamic body remains unstable after settling: {path} -> {post_settle}")
    for path in movable:
        initialization = _pose_delta(before[path], settled[path])
        drift = _pose_delta(settled[path], final[path])
        diagnostics["movable"][path] = {"initialization": initialization, "post_settle": drift}
        if drift["translation_m"] > 0.01 or drift["rotation_deg"] > 2.0:
            errors.append(f"uncommanded task joint drift: {path} -> {drift}")
    if record.get("joint_states") and movable:
        initialization = diagnostics["movable"][movable[0]]["initialization"]
        if initialization["translation_m"] > 0.01 or initialization["rotation_deg"] > 2.0:
            errors.append(
                f"rebased task-joint pose moved during physics initialization: "
                f"{movable[0]} -> {initialization}"
            )
    for path in fixed:
        drift = _pose_delta(before[path], final[path])
        diagnostics["fixed"][path] = drift
        if drift["translation_m"] > maximum_fixed or drift["rotation_deg"] > 0.1:
            errors.append(f"fixed articulated base drifted: {path} -> {drift}")
    return {
        "task_id": task["task_id"],
        "seed_id": record["seed_id"],
        "partition": record["partition"],
        "scene": record["scene_usd"],
        "status": "pass" if not errors else "fail",
        "errors": errors,
        "diagnostics": diagnostics,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--task", action="append")
    parser.add_argument("--skip-play", action="store_true")
    parser.add_argument("--physics-samples-per-partition", type=int, default=1)
    parser.add_argument("--settle-frames", type=int, default=12)
    parser.add_argument("--play-frames", type=int, default=60)
    parser.add_argument(
        "--output",
        type=Path,
        help="Write the report here instead of the default aggregate report path",
    )
    args = parser.parse_args()
    config_path = _resolve(args.config)
    config = _load_json(config_path)
    catalog = _load_json(_resolve(config["task_catalog"]))
    selected = set(args.task or [])
    tasks = [task for task in catalog["tasks"] if not selected or task["task_id"] in selected]
    unknown = selected - {task["task_id"] for task in catalog["tasks"]}
    if unknown:
        raise ValueError(f"unknown task IDs: {sorted(unknown)}")

    app = None
    context = None
    timeline = None
    try:
        if args.skip_play:
            try:
                from pxr import Gf, Usd, UsdGeom, UsdLux, UsdPhysics
            except ModuleNotFoundError:
                os.environ.setdefault("OMNI_KIT_ACCEPT_EULA", "YES")
                from isaacsim import SimulationApp
                app = SimulationApp({"headless": True})
                from pxr import Gf, Usd, UsdGeom, UsdLux, UsdPhysics
        else:
            os.environ.setdefault("OMNI_KIT_ACCEPT_EULA", "YES")
            from isaacsim import SimulationApp
            app = SimulationApp({"headless": True})
            import omni.timeline
            import omni.usd
            from pxr import Gf, Usd, UsdGeom, UsdLux, UsdPhysics
            context = omni.usd.get_context()
            timeline = omni.timeline.get_timeline_interface()
    except ModuleNotFoundError as exc:
        raise RuntimeError("run with the lyt_isaac50 Isaac Sim Python interpreter") from exc
    modules = Gf, Usd, UsdGeom, UsdLux, UsdPhysics
    started = time.perf_counter()
    try:
        static_results, jobs = _static_validate(config_path, config, catalog, tasks, modules)
        physics_results = []
        if not args.skip_play and all(result["status"] == "pass" for result in static_results):
            sampled = _sample_jobs(jobs, args.physics_samples_per_partition)
            for index, (task, record) in enumerate(sampled, start=1):
                expanded = _expanded_task(catalog, task)
                result = _play_job(
                    context, timeline, app, expanded, record, config, modules,
                    args.settle_frames, args.play_frames,
                )
                physics_results.append(result)
                print(f"[seed-play {index:03d}/{len(sampled):03d}] {task['task_id']} seed={record['seed_id']}: {result['status'].upper()}")
        summary = {
            "schema_version": 2,
            "config": str(config_path),
            "tasks_validated": len(static_results),
            "seeds_statically_validated": sum(len(_load_json(_manifest_path(config, task))["seeds"]) for task in tasks if _manifest_path(config, task).is_file()),
            "static_passed": sum(result["status"] == "pass" for result in static_results),
            "static_failed": sum(result["status"] == "fail" for result in static_results),
            "physics_samples": len(physics_results),
            "physics_passed": sum(result["status"] == "pass" for result in physics_results),
            "physics_failed": sum(result["status"] == "fail" for result in physics_results),
            "elapsed_seconds": time.perf_counter() - started,
            "task_results": static_results,
            "physics_results": physics_results,
            "limitations": [
                "Seed composition and bounds were checked. Physics checks were skipped." if not physics_results else
                "Physics checks cover initial stability and fixed-base drift on sampled seeds.",
                "These USD scenes contain a Lift2 mount marker. Autonomous task completion requires a controlled robot."
            ],
        }
        output = _resolve(args.output) if args.output else (
            _resolve(config["scene_root"]) / "seed_validation_summary.json"
        )
        _write_json(output, summary)
        print(json.dumps({key: value for key, value in summary.items() if key not in {"task_results", "physics_results"}}, indent=2))
        return 1 if summary["static_failed"] or summary["physics_failed"] else 0
    finally:
        if timeline is not None and timeline.is_playing():
            timeline.stop()
        if context is not None:
            context.close_stage()
        if app is not None:
            app.close()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise
