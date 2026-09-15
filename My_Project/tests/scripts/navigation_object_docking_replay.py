"""Public-tool-only object-conditioned docking acceptance replay."""

import math

import numpy as np


PROFILES = (
    (("banana",), ("kitchen counter", "counter", "table")),
    (("apple",), ("coffee table", "table")),
    (("wooden bowl", "bowl"), ("kitchen counter", "counter", "table")),
    (("milk carton", "milk"), ("kitchen counter", "counter", "table")),
    (("coke can", "red coke can", "can"), ("dining table", "table")),
)
TARGET_BODY_CLEARANCE_M = 0.03


def _first_pose(prompts):
    for prompt in prompts:
        try:
            pose = get_object_pose(prompt, return_bbox_extent=True)
        except Exception:
            continue
        if pose is not None and pose[0] is not None and pose[3] is not None:
            return prompt, pose
    return None, None


def _fine_dock(surface_points):
    measurements = [measure_surface_clearance(surface_points, "tabletop_edge")]
    motions = []
    for _ in range(4):
        current = measurements[-1]
        travel = float(current["body_clearance_m"]) - TARGET_BODY_CLEARANCE_M
        if abs(travel) <= 0.01:
            break
        direction_world = np.asarray(
            current["recommended_forward_direction_world_xy"], dtype=float
        )
        _, _, yaw = get_robot_position()
        heading = np.array([math.cos(float(yaw)), math.sin(float(yaw))])
        left = np.array([-heading[1], heading[0]])
        local = np.array(
            [np.dot(travel * direction_world, heading), np.dot(travel * direction_world, left)]
        )
        scale = min(1.0, 0.24 / max(float(np.linalg.norm(local)), 1.0e-9))
        motion = navigate_relative(
            float(scale * local[0]), float(scale * local[1]), 0.0
        )
        motions.append(motion)
        measurements.append(measure_surface_clearance(surface_points, "tabletop_edge"))
        if not motion.get("success", False):
            break
    return measurements, motions


get_env_observation()
selected = None
for object_prompts, support_prompts in PROFILES:
    object_prompt, object_pose = _first_pose(object_prompts)
    if object_pose is not None:
        support_prompt, support_pose = _first_pose(support_prompts)
        selected = (
            object_prompt,
            object_pose,
            support_prompt,
            support_pose,
        )
        break

if selected is None or selected[3] is None:
    RESULT = {"success": False, "stage": "perception"}
else:
    object_prompt, object_pose, support_prompt, support_pose = selected
    goal = get_navigation_pose(support_pose[3], object_pose[3])
    coarse = navigate_to_pose(goal)
    measurements, motions = (
        _fine_dock(support_pose[3])
        if coarse.get("success", False)
        else ([], [])
    )
    base_position, _, yaw = get_robot_position()
    object_delta = np.asarray(object_pose[0][:2], dtype=float) - np.asarray(
        base_position[:2], dtype=float
    )
    heading = np.array([math.cos(float(yaw)), math.sin(float(yaw))])
    left = np.array([-heading[1], heading[0]])
    object_local = [
        float(np.dot(object_delta, heading)),
        float(np.dot(object_delta, left)),
    ]
    final_clearance = (
        None if not measurements else float(measurements[-1]["body_clearance_m"])
    )
    manipulation_aligned = bool(
        object_local[0] > 0.0
        and object_local[0] <= 0.75
        and abs(object_local[1]) <= 0.25
    )
    RESULT = {
        "success": bool(
            coarse.get("success", False)
            and final_clearance is not None
            and abs(final_clearance - TARGET_BODY_CLEARANCE_M) <= 0.015
            and manipulation_aligned
        ),
        "stage": "object_conditioned_docking",
        "object_prompt": object_prompt,
        "support_prompt": support_prompt,
        "goal": goal,
        "coarse": coarse,
        "clearance_measurements": measurements,
        "fine_motions": motions,
        "target_body_clearance_m": TARGET_BODY_CLEARANCE_M,
        "final_body_clearance_m": final_clearance,
        "object_in_base_frame_xy_m": object_local,
        "manipulation_aligned": manipulation_aligned,
    }

write_video("object_conditioned_docking")
