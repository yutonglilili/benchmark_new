"""Fresh-scene grasp diagnostic for one explicitly selected candidate.

This is replay code for ``run_frozen_program.py``.  It intentionally attempts
one candidate only: comparing multiple grasps after mutating one Isaac scene
confounds candidate quality with the state left by earlier attempts.
"""

import math

import numpy as np

OBJECT_NAME = "wooden bowl"
SUPPORT_NAME = "kitchen counter"
PREGRASP_DISTANCE_M = 0.08
GRASP_DEPTH_ADJUSTMENT_M = 0.0
GRASP_HEIGHT_ADJUSTMENT_M = 0.0
# The visibility-centered forward-horizontal candidate compensates the
# near-surface bias of a single head-camera point cloud. Negative indexing
# keeps this selection stable when the feasible GraspNet prefix changes.
# Fresh-scene replays test one candidate at a time so failed contact cannot
# contaminate the following attempt.
CANDIDATE_INDEX = 0
TARGET_BODY_CLEARANCE_M = 0.03


def _fine_dock(surface_points):
    current = measure_surface_clearance(surface_points, "tabletop_edge")
    travel = float(current["body_clearance_m"]) - TARGET_BODY_CLEARANCE_M
    direction_world = np.asarray(
        current["recommended_forward_direction_world_xy"], dtype=float
    )
    _, _, yaw = get_robot_position()
    heading = np.asarray((math.cos(float(yaw)), math.sin(float(yaw))))
    left = np.asarray((-heading[1], heading[0]))
    delta_world = travel * direction_world
    motion = navigate_relative(
        float(np.dot(delta_world, heading)),
        float(np.dot(delta_world, left)),
        0.0,
    )
    after = measure_surface_clearance(surface_points, "tabletop_edge")
    return motion, after


get_env_observation()
object_pose = get_object_pose(OBJECT_NAME)
support_pose = get_object_pose(SUPPORT_NAME)
if object_pose is None or support_pose is None or object_pose[3] is None or support_pose[3] is None:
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
        RESULT = {
            "success": False,
            "stage": "navigation",
            "navigation": navigation,
        }
    else:
        fine_navigation, clearance_after = _fine_dock(support_pose[3])
        if not fine_navigation.get("success", False):
            RESULT = {
                "success": False,
                "stage": "fine_navigation",
                "navigation": navigation,
                "fine_navigation": fine_navigation,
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
            if (
                not pregrasps
                or CANDIDATE_INDEX >= candidate_count
                or CANDIDATE_INDEX < -candidate_count
            ):
                RESULT = {
                    "success": False,
                    "stage": "sampling",
                    "candidate_index": CANDIDATE_INDEX,
                    "candidate_count": 0 if not pregrasps else len(pregrasps),
                }
            else:
                selected_pregrasp = (
                    pregrasps[CANDIDATE_INDEX][0].copy(),
                    pregrasps[CANDIDATE_INDEX][1],
                )
                selected_grasp = (
                    grasps[CANDIDATE_INDEX][0].copy(),
                    grasps[CANDIDATE_INDEX][1],
                )
                selected_pregrasp[0][2] += GRASP_HEIGHT_ADJUSTMENT_M
                selected_grasp[0][2] += GRASP_HEIGHT_ADJUSTMENT_M
                grasp = grasp_object(
                    selected_pregrasp,
                    selected_grasp,
                    OBJECT_NAME,
                    arm=0,
                )
                RESULT = {
                    "success": bool(grasp.get("success", False)),
                    "stage": "grasp",
                    "candidate_index": CANDIDATE_INDEX,
                    "pregrasp_distance_m": PREGRASP_DISTANCE_M,
                    "grasp_depth_adjustment_m": GRASP_DEPTH_ADJUSTMENT_M,
                    "grasp_height_adjustment_m": GRASP_HEIGHT_ADJUSTMENT_M,
                    "navigation": navigation,
                    "fine_navigation": fine_navigation,
                    "clearance_after": clearance_after,
                    "grasp": grasp,
                }
