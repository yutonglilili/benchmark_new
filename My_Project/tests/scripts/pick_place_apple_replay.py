"""Fresh-scene Task02 public-tool pick/transport/place diagnostic.

This intentionally keeps the benchmark operations atomic: ``grasp_object``
does one selected grasp, two explicit ``move_hand`` calls transport/place the
held apple, and ``open_gripper`` releases it.  No scene prim path or simulator
ground truth is used to construct the placement target.
"""

import math

import numpy as np


OBJECT_NAME = "apple"
SUPPORT_NAME = "table"
TARGET_NAME = "plate"
ARM = 0
PREGRASP_DISTANCE_M = 0.08
GRASPNET_TOP_K = 3
PLACE_CLEARANCE_M = 0.035
APPROACH_CLEARANCE_M = 0.14
CARRY_RETREAT_DISTANCE_M = 0.18
TARGET_BODY_CLEARANCE_M = 0.03


def _failed(stage, **details):
    return {"success": False, "stage": stage, **details}


def _select_downward_candidate(grasps):
    """Select a reachable, downward approach without relying on list indices."""

    ranked = []
    for index, (_, quaternion_xyzw) in enumerate(grasps):
        x, y, z, w = np.asarray(quaternion_xyzw, dtype=float)
        # First rotation-matrix column: TCP local +X approach in world.
        approach = np.array(
            [1.0 - 2.0 * (y * y + z * z),
             2.0 * (x * y + z * w),
             2.0 * (x * z - y * w)]
        )
        ranked.append((-float(approach[2]), index))
    return max(ranked)[1]


def _fine_dock(surface_points):
    before = measure_surface_clearance(surface_points, "tabletop_edge")
    distance = float(before["body_clearance_m"]) - TARGET_BODY_CLEARANCE_M
    direction_world = np.asarray(
        before["recommended_forward_direction_world_xy"], dtype=float
    )
    _, _, base_yaw = get_robot_position()
    heading = np.array([math.cos(float(base_yaw)), math.sin(float(base_yaw))])
    left = np.array([-heading[1], heading[0]])
    delta_world = direction_world * distance
    motion = navigate_relative(
        float(np.dot(delta_world, heading)),
        float(np.dot(delta_world, left)),
        0.0,
    )
    after = measure_surface_clearance(surface_points, "tabletop_edge")
    return {"success": bool(motion.get("success", False)), "motion": motion,
            "before": before, "after": after}


get_env_observation()
object_pose = get_object_pose(OBJECT_NAME, return_bbox_extent=True)
support_pose = get_object_pose(SUPPORT_NAME, return_bbox_extent=True)

if any(p is None or p[0] is None or p[3] is None for p in (object_pose, support_pose)):
    RESULT = _failed(
        "perception",
        object_found=object_pose is not None and object_pose[0] is not None,
        support_found=support_pose is not None and support_pose[0] is not None,
    )
else:
    goal = get_navigation_pose(support_pose[3], object_pose[3])
    navigation = navigate_to_pose(goal)
    fine_docking = (
        _fine_dock(support_pose[3])
        if navigation.get("success", False)
        else None
    )
    if not navigation.get("success", False):
        RESULT = _failed("navigation", navigation=navigation)
    elif not fine_docking["success"]:
        RESULT = _failed(
            "fine_navigation", navigation=navigation, fine_docking=fine_docking
        )
    else:
        pregrasps, grasps = sample_grasp_pose(
            OBJECT_NAME,
            pregrasp_distance_m=PREGRASP_DISTANCE_M,
            graspnet_top_k=GRASPNET_TOP_K,
            grasp_depth_adjustment_m=0.0,
        )
        count = 0 if not pregrasps else min(len(pregrasps), len(grasps))
        if count == 0:
            RESULT = _failed("sampling", candidate_count=count)
        else:
            candidate_index = _select_downward_candidate(grasps)
            selected_grasp = grasps[candidate_index]
            grasp = grasp_object(
                pregrasps[candidate_index],
                selected_grasp,
                OBJECT_NAME,
                arm=ARM,
            )
            if not grasp.get("success", False):
                RESULT = _failed("grasp", grasp=grasp)
            else:
                tcp_position, tcp_quaternion_xyzw = get_current_eef_pose(ARM)
                tcp_quaternion_xyzw = np.asarray(tcp_quaternion_xyzw, dtype=float)

                # Retract along the selected candidate's already validated
                # approach axis.  This avoids inventing a fixed carry pose
                # which may place the attached object against the robot body.
                pregrasp_position = np.asarray(
                    pregrasps[candidate_index][0], dtype=float
                )
                grasp_position = np.asarray(selected_grasp[0], dtype=float)
                retreat_direction = pregrasp_position - grasp_position
                retreat_direction /= max(
                    float(np.linalg.norm(retreat_direction)), 1.0e-9
                )
                carry_position = (
                    np.asarray(tcp_position, dtype=float)
                    + CARRY_RETREAT_DISTANCE_M * retreat_direction
                )
                carry_reached = bool(
                    move_hand((carry_position, tcp_quaternion_xyzw), arm=ARM)
                )
                held_at_carry = bool(check_object_in_hand(ARM))
                if not carry_reached or not held_at_carry:
                    RESULT = _failed(
                        "carry_retract",
                        carry_reached=carry_reached,
                        held_at_carry=held_at_carry,
                        grasp=grasp,
                    )
                else:
                    # The plate is outside the left-arm lateral workspace from
                    # the apple docking pose. Perceive it only when it becomes
                    # the active subgoal; a marginal/occluded final target must
                    # not prevent the earlier grasp from being exercised.
                    target_pose = get_object_pose(
                        TARGET_NAME, return_bbox_extent=True
                    )
                    if target_pose[0] is None or target_pose[3] is None:
                        find_object_base_rotate(TARGET_NAME)
                        target_pose = get_object_pose(
                            TARGET_NAME, return_bbox_extent=True
                        )
                    if target_pose[0] is None or target_pose[3] is None:
                        RESULT = _failed(
                            "target_perception",
                            target_found=False,
                            grasp=grasp,
                        )
                    else:
                        target_goal = get_navigation_pose(
                            support_pose[3], target_pose[3]
                        )
                        target_navigation = navigate_to_pose(target_goal)
                        held_after_navigation = bool(check_object_in_hand(ARM))
                        if (
                            not target_navigation.get("success", False)
                            or not held_after_navigation
                        ):
                            RESULT = _failed(
                                "navigate_to_target",
                                target_navigation=target_navigation,
                                held_after_navigation=held_after_navigation,
                                grasp=grasp,
                            )
                        else:
                            tcp_position, tcp_quaternion_xyzw = get_current_eef_pose(ARM)
                            tcp_position = np.asarray(tcp_position, dtype=float)
                            tcp_quaternion_xyzw = np.asarray(
                                tcp_quaternion_xyzw, dtype=float
                            )

                            # The selected grasp and object center were observed
                            # in the same world frame. Keeping their offset while
                            # preserving TCP orientation puts the apple over plate.
                            object_center = np.asarray(object_pose[0], dtype=float)
                            target_center = np.asarray(target_pose[0], dtype=float)
                            tcp_object_offset = grasp_position - object_center

                            target_extent = np.asarray(target_pose[2], dtype=float)
                            target_top = target_center[2] + 0.5 * abs(
                                float(target_extent[2])
                            )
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
                                move_hand(
                                    (approach_position, tcp_quaternion_xyzw), arm=ARM
                                )
                            )
                            held_after_transport = bool(check_object_in_hand(ARM))
                            if not approach_reached or not held_after_transport:
                                RESULT = _failed(
                                    "transport",
                                    approach_reached=approach_reached,
                                    held_after_transport=held_after_transport,
                                    target_navigation=target_navigation,
                                    grasp=grasp,
                                )
                            else:
                                release_reached = bool(
                                    move_hand(
                                        (release_position, tcp_quaternion_xyzw), arm=ARM
                                    )
                                )
                                held_before_release = bool(check_object_in_hand(ARM))
                                if release_reached and held_before_release:
                                    open_gripper(ARM)
                                held_after_release = bool(check_object_in_hand(ARM))
                                RESULT = {
                                    "success": bool(
                                        release_reached and not held_after_release
                                    ),
                                    "stage": "place",
                                    "candidate_index": candidate_index,
                                    "navigation": navigation,
                                    "fine_docking": fine_docking,
                                    "carry_reached": carry_reached,
                                    "held_at_carry": held_at_carry,
                                    "target_navigation": target_navigation,
                                    "held_after_navigation": held_after_navigation,
                                    "grasp": grasp,
                                    "approach_reached": approach_reached,
                                    "held_after_transport": held_after_transport,
                                    "release_reached": release_reached,
                                    "held_before_release": held_before_release,
                                    "held_after_release": held_after_release,
                                    "approach_position_world_m": approach_position.tolist(),
                                    "release_position_world_m": release_position.tolist(),
                                }

write_video("task02_pick_place_pipeline")
