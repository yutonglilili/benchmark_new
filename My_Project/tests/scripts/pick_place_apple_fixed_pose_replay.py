"""Task02 seed-1 deterministic pick/transport/place physics regression."""

import numpy as np


OBJECT_NAME = "apple"
SUPPORT_NAME = "table"
TARGET_NAME = "plate"
ARM = 0
PREGRASP = (
    [-0.4198765308987158, -0.36797784386859067, 0.4909962616644189],
    [0.27384951400540763, 0.6519251825777265, -0.27384951400540763, 0.6519251825777265],
)
GRASP = (
    [-0.4198765308987158, -0.36797784386859067, 0.3989962616644189],
    PREGRASP[1],
)
PLACE_CLEARANCE_M = 0.035
APPROACH_CLEARANCE_M = 0.14
CARRY_RETREAT_DISTANCE_M = 0.18
CARRY_TCP_XY_BASE_M = np.array([0.30, 0.20], dtype=float)


def _failed(stage, **details):
    return {"success": False, "stage": stage, **details}


get_env_observation()
object_pose = get_object_pose(OBJECT_NAME, return_bbox_extent=True)
support_pose = get_object_pose(SUPPORT_NAME, return_bbox_extent=True)
target_pose = get_object_pose(TARGET_NAME, return_bbox_extent=True)

if any(p is None or p[0] is None or p[3] is None for p in (object_pose, support_pose, target_pose)):
    RESULT = _failed("perception")
else:
    navigation = navigate_to_pose(get_navigation_pose(support_pose[3], object_pose[3]))
    if not navigation.get("success", False):
        RESULT = _failed("navigation", navigation=navigation)
    else:
        grasp = grasp_object(PREGRASP, GRASP, OBJECT_NAME, arm=ARM)
        if not grasp.get("success", False):
            RESULT = _failed("grasp", grasp=grasp)
        else:
            tcp_position, tcp_quaternion_xyzw = get_current_eef_pose(ARM)
            retreat_direction = np.asarray(PREGRASP[0]) - np.asarray(GRASP[0])
            retreat_direction /= max(float(np.linalg.norm(retreat_direction)), 1.0e-9)
            carry_position = (
                np.asarray(tcp_position, dtype=float)
                + CARRY_RETREAT_DISTANCE_M * retreat_direction
            )
            lift_retract_reached = bool(
                move_hand((carry_position, tcp_quaternion_xyzw), arm=ARM)
            )
            held_after_lift_retract = bool(check_object_in_hand(ARM))
            robot_position, _, robot_yaw = get_robot_position()
            cosine = float(np.cos(robot_yaw))
            sine = float(np.sin(robot_yaw))
            carry_xy_world = np.asarray(robot_position[:2], dtype=float) + np.array(
                [
                    cosine * CARRY_TCP_XY_BASE_M[0] - sine * CARRY_TCP_XY_BASE_M[1],
                    sine * CARRY_TCP_XY_BASE_M[0] + cosine * CARRY_TCP_XY_BASE_M[1],
                ]
            )
            carry_position[:2] = carry_xy_world
            carry_reached = bool(
                move_hand((carry_position, tcp_quaternion_xyzw), arm=ARM)
            )
            held_at_carry = bool(check_object_in_hand(ARM))
            if (
                not lift_retract_reached
                or not held_after_lift_retract
                or not carry_reached
                or not held_at_carry
            ):
                RESULT = _failed(
                    "carry_retract",
                    lift_retract_reached=lift_retract_reached,
                    held_after_lift_retract=held_after_lift_retract,
                    carry_reached=carry_reached,
                    held_at_carry=held_at_carry,
                    grasp=grasp,
                )
            else:
                target_navigation = navigate_to_pose(
                    get_navigation_pose(support_pose[3], target_pose[3])
                )
                held_after_navigation = bool(check_object_in_hand(ARM))
                if not target_navigation.get("success", False) or not held_after_navigation:
                    RESULT = _failed(
                        "navigate_to_target",
                        target_navigation=target_navigation,
                        held_after_navigation=held_after_navigation,
                    )
                else:
                    tcp_position, tcp_quaternion_xyzw = get_current_eef_pose(ARM)
                    object_center = np.asarray(object_pose[0], dtype=float)
                    target_center = np.asarray(target_pose[0], dtype=float)
                    tcp_object_offset = np.asarray(GRASP[0]) - object_center
                    target_extent = np.asarray(target_pose[2], dtype=float)
                    target_top = target_center[2] + 0.5 * abs(float(target_extent[2]))
                    release_position = target_center + tcp_object_offset
                    release_position[2] = (
                        target_top + PLACE_CLEARANCE_M + tcp_object_offset[2]
                    )
                    approach_position = release_position.copy()
                    approach_position[2] = max(
                        float(tcp_position[2]),
                        float(release_position[2] + APPROACH_CLEARANCE_M),
                    )
                    approach_reached = bool(
                        move_hand((approach_position, tcp_quaternion_xyzw), arm=ARM)
                    )
                    held_after_transport = bool(check_object_in_hand(ARM))
                    if not approach_reached or not held_after_transport:
                        RESULT = _failed(
                            "transport",
                            approach_reached=approach_reached,
                            held_after_transport=held_after_transport,
                        )
                    else:
                        release_reached = bool(
                            move_hand((release_position, tcp_quaternion_xyzw), arm=ARM)
                        )
                        held_before_release = bool(check_object_in_hand(ARM))
                        if release_reached and held_before_release:
                            open_gripper(ARM)
                        held_after_release = bool(check_object_in_hand(ARM))
                        RESULT = {
                            "success": bool(release_reached and not held_after_release),
                            "stage": "place",
                            "lift_retract_reached": lift_retract_reached,
                            "held_after_lift_retract": held_after_lift_retract,
                            "carry_reached": carry_reached,
                            "held_at_carry": held_at_carry,
                            "target_navigation": target_navigation,
                            "held_after_navigation": held_after_navigation,
                            "approach_reached": approach_reached,
                            "held_after_transport": held_after_transport,
                            "release_reached": release_reached,
                            "held_before_release": held_before_release,
                            "held_after_release": held_after_release,
                        }
