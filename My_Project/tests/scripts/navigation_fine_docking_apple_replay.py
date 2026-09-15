"""Task02 coarse navigation followed by an exact 3 cm body-clearance adjustment."""

import math
import numpy as np


OBJECT_NAME = "apple"
SUPPORT_NAME = "table"
TARGET_BODY_CLEARANCE_M = 0.03


get_env_observation()
object_pose = get_object_pose(OBJECT_NAME)
support_pose = get_object_pose(SUPPORT_NAME)
if any(
    value is None or value[0] is None or value[3] is None
    for value in (object_pose, support_pose)
):
    RESULT = {"success": False, "stage": "perception"}
else:
    goal = get_navigation_pose(support_pose[3], object_pose[3])
    coarse = navigate_to_pose(goal)
    if not coarse.get("success", False):
        RESULT = {"success": False, "stage": "coarse_navigation", "coarse": coarse}
    else:
        before = measure_surface_clearance(support_pose[3], "tabletop_edge")
        distance_toward_surface = (
            float(before["body_clearance_m"]) - TARGET_BODY_CLEARANCE_M
        )
        direction_world = np.asarray(
            before["recommended_forward_direction_world_xy"], dtype=float
        )
        _, _, base_yaw = get_robot_position()
        heading = np.array([math.cos(float(base_yaw)), math.sin(float(base_yaw))])
        left = np.array([-heading[1], heading[0]])
        delta_world = direction_world * distance_toward_surface
        forward = float(np.dot(delta_world, heading))
        lateral = float(np.dot(delta_world, left))
        if float(np.linalg.norm(delta_world)) > 0.25:
            RESULT = {
                "success": False,
                "stage": "fine_adjustment_out_of_bounds",
                "coarse": coarse,
                "clearance_before": before,
                "requested_world_delta_m": delta_world.tolist(),
            }
        else:
            fine = navigate_relative(forward, lateral, 0.0)
            after = measure_surface_clearance(support_pose[3], "tabletop_edge")
            RESULT = {
                "success": bool(
                    fine.get("success", False)
                    and abs(float(after["body_clearance_m"]) - TARGET_BODY_CLEARANCE_M)
                    <= 0.03
                ),
                "stage": "fine_docking",
                "target_body_clearance_m": TARGET_BODY_CLEARANCE_M,
                "coarse": coarse,
                "clearance_before": before,
                "fine": fine,
                "clearance_after": after,
            }
