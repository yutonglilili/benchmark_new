"""Fresh-scene Task02 apple grasp-and-retention diagnostic."""

import math

import numpy as np

OBJECT_NAME = "apple"
SUPPORT_NAME = "table"
PREGRASP_DISTANCE_M = 0.08
GRASP_DEPTH_ADJUSTMENT_M = 0.0
TARGET_BODY_CLEARANCE_M = 0.03


def _select_downward_candidate(grasps, object_center):
    """Prefer a centered downward grasp over an off-center high-score grasp."""

    ranked = []
    center = np.asarray(object_center, dtype=float)
    for index, (position, quaternion_xyzw) in enumerate(grasps):
        x, y, z, w = np.asarray(quaternion_xyzw, dtype=float)
        approach_z = 2.0 * (x * z - y * w)
        horizontal_offset = float(
            np.linalg.norm(np.asarray(position, dtype=float)[:2] - center[:2])
        )
        # A spherical apple is squeezed out when the TCP is visibly off-center,
        # even if Contact-GraspNet assigns that surface grasp a higher score.
        # Keep a downward approach but make enclosure centering dominant.
        ranked.append((-float(approach_z) - 20.0 * horizontal_offset, index))
    return max(ranked)[1]


get_env_observation()
object_pose = get_object_pose(OBJECT_NAME)
support_pose = get_object_pose(SUPPORT_NAME)
if (
    object_pose is None
    or support_pose is None
    or object_pose[3] is None
    or support_pose[3] is None
):
    RESULT = {
        "success": False,
        "stage": "perception",
        "object_found": object_pose is not None and object_pose[3] is not None,
        "support_found": support_pose is not None and support_pose[3] is not None,
    }
else:
    goal = get_navigation_pose(support_pose[3], object_pose[3])
    navigation = navigate_to_pose(goal)
    if not navigation.get("success", False):
        RESULT = {"success": False, "stage": "navigation", "navigation": navigation}
    else:
        clearance_before = measure_surface_clearance(
            support_pose[3], "tabletop_edge"
        )
        distance_toward_surface = (
            float(clearance_before["body_clearance_m"])
            - TARGET_BODY_CLEARANCE_M
        )
        direction_world = np.asarray(
            clearance_before["recommended_forward_direction_world_xy"],
            dtype=float,
        )
        _, _, base_yaw = get_robot_position()
        heading = np.array([math.cos(float(base_yaw)), math.sin(float(base_yaw))])
        left = np.array([-heading[1], heading[0]])
        delta_world = direction_world * distance_toward_surface
        fine_navigation = navigate_relative(
            float(np.dot(delta_world, heading)),
            float(np.dot(delta_world, left)),
            0.0,
        )
        clearance_after = measure_surface_clearance(
            support_pose[3], "tabletop_edge"
        )
        if not fine_navigation.get("success", False):
            RESULT = {
                "success": False,
                "stage": "fine_navigation",
                "navigation": navigation,
                "fine_navigation": fine_navigation,
                "clearance_before": clearance_before,
                "clearance_after": clearance_after,
            }
        else:
            pregrasps, grasps = sample_grasp_pose(
                OBJECT_NAME,
                pregrasp_distance_m=PREGRASP_DISTANCE_M,
                graspnet_top_k=3,
                grasp_depth_adjustment_m=GRASP_DEPTH_ADJUSTMENT_M,
            )
            candidate_count = 0 if not pregrasps else min(len(pregrasps), len(grasps))
            if not pregrasps:
                RESULT = {
                    "success": False,
                    "stage": "sampling",
                    "candidate_count": candidate_count,
                }
            else:
                candidate_index = _select_downward_candidate(
                    grasps, object_pose[0]
                )
                grasp = grasp_object(
                    pregrasps[candidate_index],
                    grasps[candidate_index],
                    OBJECT_NAME,
                    arm=0,
                )
                RESULT = {
                    "success": bool(grasp.get("success", False)),
                    "stage": "grasp",
                    "candidate_index": candidate_index,
                    "pregrasp_distance_m": PREGRASP_DISTANCE_M,
                    "grasp_depth_adjustment_m": GRASP_DEPTH_ADJUSTMENT_M,
                    "navigation": navigation,
                    "fine_navigation": fine_navigation,
                    "clearance_before": clearance_before,
                    "clearance_after": clearance_after,
                    "grasp": grasp,
                }

write_video("task02_grasp_pipeline")
