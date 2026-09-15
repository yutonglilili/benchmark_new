"""Public-tool-only manual baseline for representative tabletop pick/place tasks.

The script deliberately discovers which of Tasks 01--05 is loaded through
camera observations.  It contains no prim paths or scene coordinates, and it
keeps navigation, grasp, transport, and release as separate Tool calls.
"""

import math

import numpy as np


PROFILES = (
    (("banana",), ("kitchen counter", "counter", "table"), ("plate",), ("kitchen counter", "counter", "table"), "round"),
    (("apple",), ("coffee table", "table"), ("plate",), ("coffee table", "table"), "round"),
    (("wooden bowl", "bowl"), ("kitchen counter", "counter", "table"), ("shelf",), ("shelf",), "round"),
    (("milk carton", "milk"), ("kitchen counter", "counter", "table"), ("shelf",), ("shelf",), "carton"),
    (("coke can", "red coke can", "can"), ("dining table", "table"), ("pink storage box", "storage box", "box"), ("dining table", "table"), "upright"),
)
# Set to 1--5 in a task-specific manual replay. Zero keeps camera-only discovery
# for interactive smoke tests. Do not use environment variables here: ASPIRE's
# policy sandbox intentionally blocks operating-system imports.
PROFILE_NUMBER = 0
ARM = 0
TARGET_BODY_CLEARANCE_M = 0.03
PREGRASP_DISTANCE_M = 0.08
GRASP_DEPTH_ADJUSTMENT_M = 0.0
CARRY_RETREAT_DISTANCE_M = 0.10
APPROACH_CLEARANCE_M = 0.06
PLACE_CLEARANCE_M = 0.02
MIN_RELEASE_TCP_Z_M = 0.22
TARGET_SURFACE_MIN_SCORE = 0.05


def _failed(stage, **details):
    return {"success": False, "stage": stage, **details}


def _first_pose(prompts, bbox=True, min_score=None):
    for prompt in prompts:
        try:
            pose = get_object_pose(
                prompt,
                return_bbox_extent=bbox,
                min_score=min_score,
            )
        except Exception:
            # An absent prompt is normal while identifying which task scene is
            # loaded. Continue to the next observable semantic candidate.
            continue
        if pose is not None and pose[0] is not None and pose[3] is not None:
            return prompt, pose
    return None, None


def _active_profile_number():
    if 1 <= PROFILE_NUMBER <= len(PROFILES):
        return PROFILE_NUMBER
    # ``obs.task_prompt`` is the same natural-language goal visible to the
    # evaluated agent.  Use it to avoid treating a visually similar distractor
    # as another task's object during a multi-task manual replay.
    # Lift2's native ASPIRE adapter stores the instruction in ``full_prompt``;
    # some lightweight runners expose the already-extracted ``task_prompt``.
    # Both are policy-visible observations, so consulting either does not add
    # privileged scene knowledge.
    task_prompt = str(obs.get("task_prompt", "")).lower()
    full_prompt = str(obs.get("full_prompt", "")).lower()
    # Do not search the whole system/tool prompt: its API examples mention
    # unrelated objects such as ``apple``.  The native Lift2 prompt has one
    # explicit ``Goal: ...`` section before ``APIs:``.
    if not task_prompt and "goal:" in full_prompt:
        task_prompt = full_prompt.split("goal:", 1)[1].split("apis:", 1)[0]
    for number, token in enumerate(
        ("banana", "apple", "wooden bowl", "milk", "coke"), start=1
    ):
        if token in task_prompt:
            return number
    return 0


def _discover_profile():
    active_profile_number = _active_profile_number()
    profiles = (
        (PROFILES[active_profile_number - 1],)
        if 1 <= active_profile_number <= len(PROFILES)
        else PROFILES
    )
    for object_prompts, support_prompts, target_prompts, target_support_prompts, strategy in profiles:
        object_prompt, object_pose = _first_pose(object_prompts)
        if object_pose is not None:
            return {
                "object_prompt": object_prompt,
                "object_pose": object_pose,
                "support_prompts": support_prompts,
                "target_prompts": target_prompts,
                "target_support_prompts": target_support_prompts,
                "strategy": strategy,
            }
    return None


def _search_for_profile():
    """Use only active camera scans when no task object is initially visible."""

    active_profile_number = _active_profile_number()
    profiles = (
        (PROFILES[active_profile_number - 1],)
        if 1 <= active_profile_number <= len(PROFILES)
        else PROFILES
    )
    for object_prompts, support_prompts, target_prompts, target_support_prompts, strategy in profiles:
        search_prompt = object_prompts[0]
        if not find_object_base_rotate(search_prompt):
            continue
        object_prompt, object_pose = _first_pose(object_prompts)
        if object_pose is not None:
            return {
                "object_prompt": object_prompt,
                "object_pose": object_pose,
                "support_prompts": support_prompts,
                "target_prompts": target_prompts,
                "target_support_prompts": target_support_prompts,
                "strategy": strategy,
            }
    return None


def _fine_dock(surface_points):
    before = measure_surface_clearance(surface_points, "tabletop_edge")
    current = before
    motions = []
    for _ in range(4):
        travel = float(current["body_clearance_m"]) - TARGET_BODY_CLEARANCE_M
        if abs(travel) <= 0.01:
            break
        direction_world = np.asarray(
            current["recommended_forward_direction_world_xy"], dtype=float
        )
        _, _, yaw = get_robot_position()
        heading = np.array([math.cos(float(yaw)), math.sin(float(yaw))])
        left = np.array([-heading[1], heading[0]])
        delta_world = travel * direction_world
        local_delta = np.array(
            [np.dot(delta_world, heading), np.dot(delta_world, left)], dtype=float
        )
        scale = min(1.0, 0.24 / max(float(np.max(np.abs(local_delta))), 1.0e-9))
        motion = navigate_relative(
            float(scale * local_delta[0]), float(scale * local_delta[1]), 0.0
        )
        motions.append(motion)
        if not motion.get("success", False):
            break
        current = measure_surface_clearance(surface_points, "tabletop_edge")
    after = measure_surface_clearance(surface_points, "tabletop_edge")
    return {
        "success": bool(
            abs(float(after["body_clearance_m"]) - TARGET_BODY_CLEARANCE_M)
            <= 0.015
        ),
        "before": before,
        "motions": motions,
        "after": after,
    }


def _navigate_bounded(goal, retries=1):
    """Retry only a measured, explicitly retriable execution interruption."""

    attempts = []
    result = None
    for _ in range(1 + retries):
        result = navigate_to_pose(goal)
        attempts.append(result)
        if result.get("success", False):
            break
        if not result.get("next_action_allowed", False):
            break
    final = dict(result)
    final["policy_attempts"] = attempts
    return final


def _approach_vector(quaternion_xyzw):
    x, y, z, w = np.asarray(quaternion_xyzw, dtype=float)
    return np.array(
        [
            1.0 - 2.0 * (y * y + z * z),
            2.0 * (x * y + z * w),
            2.0 * (x * z - y * w),
        ]
    )


def _rotation_matrix_xyzw(quaternion_xyzw):
    x, y, z, w = np.asarray(quaternion_xyzw, dtype=float)
    return np.array(
        [
            [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - z * w), 2.0 * (x * z + y * w)],
            [2.0 * (x * y + z * w), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - x * w)],
            [2.0 * (x * z - y * w), 2.0 * (y * z + x * w), 1.0 - 2.0 * (x * x + y * y)],
        ]
    )


def _rotation_matrix_to_xyzw(rotation):
    """Convert one proper rotation matrix without external policy packages."""

    matrix = np.asarray(rotation, dtype=float)
    trace = float(np.trace(matrix))
    if trace > 0.0:
        scale = 2.0 * math.sqrt(trace + 1.0)
        quaternion = np.array(
            (
                (matrix[2, 1] - matrix[1, 2]) / scale,
                (matrix[0, 2] - matrix[2, 0]) / scale,
                (matrix[1, 0] - matrix[0, 1]) / scale,
                0.25 * scale,
            )
        )
    else:
        axis = int(np.argmax(np.diag(matrix)))
        if axis == 0:
            scale = 2.0 * math.sqrt(
                1.0 + matrix[0, 0] - matrix[1, 1] - matrix[2, 2]
            )
            quaternion = np.array(
                (
                    0.25 * scale,
                    (matrix[0, 1] + matrix[1, 0]) / scale,
                    (matrix[0, 2] + matrix[2, 0]) / scale,
                    (matrix[2, 1] - matrix[1, 2]) / scale,
                )
            )
        elif axis == 1:
            scale = 2.0 * math.sqrt(
                1.0 + matrix[1, 1] - matrix[0, 0] - matrix[2, 2]
            )
            quaternion = np.array(
                (
                    (matrix[0, 1] + matrix[1, 0]) / scale,
                    0.25 * scale,
                    (matrix[1, 2] + matrix[2, 1]) / scale,
                    (matrix[0, 2] - matrix[2, 0]) / scale,
                )
            )
        else:
            scale = 2.0 * math.sqrt(
                1.0 + matrix[2, 2] - matrix[0, 0] - matrix[1, 1]
            )
            quaternion = np.array(
                (
                    (matrix[0, 2] + matrix[2, 0]) / scale,
                    (matrix[1, 2] + matrix[2, 1]) / scale,
                    0.25 * scale,
                    (matrix[1, 0] - matrix[0, 1]) / scale,
                )
            )
    return quaternion / max(float(np.linalg.norm(quaternion)), 1.0e-9)


def _obb_world_half_height(quaternion_wxyz, extent):
    w, x, y, z = np.asarray(quaternion_wxyz, dtype=float)
    rotation = _rotation_matrix_xyzw((x, y, z, w))
    return 0.5 * float(
        np.dot(np.abs(rotation[2]), np.asarray(extent, dtype=float))
    )


def _observed_vertical_bounds(points, fallback_center_z, fallback_half_height):
    """Estimate physical top/bottom without trusting partial-view OBB axes.

    PCA-based OBB orientation is ambiguous for rotationally symmetric objects
    and open receptacles.  In particular a vertical can or storage box can be
    reported with an almost-horizontal OBB axis, inflating a placement height
    by more than 10 cm.  Robust world-Z bounds retain the observation-only
    semantics and ignore a small number of depth outliers.
    """

    observed = np.asarray(points, dtype=float)
    if observed.ndim == 2 and observed.shape[0] >= 20 and observed.shape[1] >= 3:
        low, high = np.percentile(observed[:, 2], (2.0, 98.0))
        if np.isfinite(low) and np.isfinite(high) and high > low:
            return float(low), float(high)
    return (
        float(fallback_center_z - fallback_half_height),
        float(fallback_center_z + fallback_half_height),
    )


def _rank_candidates(grasps, strategy, object_center):
    robot_position, _, _ = get_robot_position()
    toward_object_xy = np.asarray(object_center[:2], dtype=float) - np.asarray(
        robot_position[:2], dtype=float
    )
    toward_object_xy /= max(float(np.linalg.norm(toward_object_xy)), 1.0e-9)
    ranked = []
    for index, (position, quaternion_xyzw) in enumerate(grasps):
        approach = _approach_vector(quaternion_xyzw)
        horizontal_offset = float(
            np.linalg.norm(
                np.asarray(position, dtype=float)[:2]
                - np.asarray(object_center, dtype=float)[:2]
            )
        )
        if strategy == "upright":
            # Cylinders and cartons should be enclosed across their narrow
            # horizontal section.  A steep front-down pose can reach the TCP
            # while both flat fingers pass above a can, producing a clean
            # motion but zero contact.  Prefer a robot-side horizontal entry.
            score = (
                float(np.dot(approach[:2], toward_object_xy))
                - 1.50 * abs(float(approach[2]))
            )
        elif strategy == "carton":
            # The broad carton is more reliably enclosed by a moderate
            # front-down entry.  A nearly horizontal pose was observed to
            # reach its TCP within 1.3 mm while both fingers passed outside
            # the carton and reported zero contact.
            score = (
                float(np.dot(approach[:2], toward_object_xy))
                - 2.0 * abs(abs(float(approach[2])) - 0.65)
            )
        else:
            # Round/low objects are most reliably enclosed from above, with a
            # weak preference for approaching from the robot side.
            score = (
                -float(approach[2])
                + 0.15 * float(np.dot(approach[:2], toward_object_xy))
                - 20.0 * horizontal_offset
            )
        ranked.append((score, index))
    return [index for _, index in sorted(ranked, reverse=True)]


def _move_with_ik_fallback(position, quaternion_xyzw):
    """Try collision-aware motion, then an explicit public PyRoKi fallback."""

    position = np.asarray(position, dtype=float)
    quaternion_xyzw = np.asarray(quaternion_xyzw, dtype=float)
    if move_hand((position, quaternion_xyzw), arm=ARM):
        return {"success": True, "mode": "curobo"}
    try:
        x, y, z, w = quaternion_xyzw
        joint_target = solve_ik(
            position,
            np.asarray((w, x, y, z), dtype=float),
            arm=ARM,
            include_lift=True,
        )
        joint_target_reached = bool(
            move_to_joint_positions(
                joint_target, max_steps=120, settle_steps=20
            )
        )
        final_position, _ = get_current_eef_pose(ARM)
        cartesian_error_m = float(
            np.linalg.norm(np.asarray(final_position, dtype=float) - position)
        )
        # With a payload squeezed at high force, a few arm joints can settle
        # outside the direct controller's strict joint tolerance even though
        # the TCP is already at a usable placement pose. Keep the primitive's
        # False return intact and make this policy-level Cartesian acceptance
        # explicit.
        reached = bool(joint_target_reached or cartesian_error_m <= 0.03)
        return {
            "success": reached,
            "mode": "pyroki_direct",
            "joint_target_reached": joint_target_reached,
            "cartesian_error_m": cartesian_error_m,
        }
    except Exception as error:
        return {
            "success": False,
            "mode": "no_solution",
            "error": str(error),
        }


get_env_observation()
profile = _discover_profile()
if profile is None:
    profile = _search_for_profile()
if profile is None:
    RESULT = _failed("object_perception")
else:
    object_prompt = profile["object_prompt"]
    object_pose = profile["object_pose"]
    support_prompt, support_pose = _first_pose(profile["support_prompts"])
    if support_pose is None:
        RESULT = _failed(
            "support_perception", object_prompt=object_prompt
        )
    else:
        # Cache a visible destination before grasping.  The head view can be
        # substantially occluded after the arm is carrying an object, and
        # these observations are already expressed in the fixed world frame.
        initial_target_prompt, initial_target_pose = _first_pose(
            profile["target_prompts"], min_score=TARGET_SURFACE_MIN_SCORE
        )
        # A manipulation docking pose must satisfy two independent facts:
        # lateral alignment with the task object and clearance to its support.
        # Never replace object-conditioned coarse docking with support-only
        # forward motion, even when the robot starts near the same table.
        goal = get_navigation_pose(support_pose[3], object_pose[3])
        navigation = _navigate_bounded(goal)
        fine_docking = (
            _fine_dock(support_pose[3])
            if navigation.get("success", False)
            else None
        )
        if not navigation.get("success", False):
            RESULT = _failed("navigation", navigation=navigation)
        elif not fine_docking.get("success", False):
            RESULT = _failed(
                "fine_navigation",
                navigation=navigation,
                fine_docking=fine_docking,
            )
        else:
            pregrasps, grasps = sample_grasp_pose(
                object_prompt,
                pregrasp_distance_m=PREGRASP_DISTANCE_M,
                graspnet_top_k=3,
                grasp_depth_adjustment_m=GRASP_DEPTH_ADJUSTMENT_M,
            )
            count = 0 if not pregrasps else min(len(pregrasps), len(grasps))
            if count == 0:
                RESULT = _failed("grasp_sampling", candidate_count=count)
            else:
                # Choose by the task object's gross geometry instead of
                # assuming Contact-GraspNet score order is also the best
                # Lift2 approach order.  This remains a one-candidate episode:
                # another candidate must be evaluated from a freshly reset
                # scene so a failed attempt cannot contaminate it.
                candidate_indices = _rank_candidates(
                    grasps, profile["strategy"], object_pose[0]
                )
                grasp = None
                candidate_index = None
                # Candidate comparisons are run as independent episodes. A
                # failed motion changes the arm state, so trying another
                # candidate in the same episode is neither independent nor a
                # fair measure of that candidate's executability.
                for index in candidate_indices[:1]:
                    attempt = grasp_object(
                        pregrasps[index], grasps[index], object_prompt, arm=ARM
                    )
                    candidate_index = index
                    if attempt.get("success", False):
                        grasp = attempt
                        break
                if grasp is None:
                    grasp = attempt
                if not grasp.get("success", False):
                    RESULT = _failed(
                        "grasp",
                        candidate_index=candidate_index,
                        grasp=grasp,
                    )
                else:
                    tcp_position, tcp_quaternion = get_current_eef_pose(ARM)
                    grasp_pose = grasps[candidate_index]
                    retreat = (
                        np.asarray(pregrasps[candidate_index][0], dtype=float)
                        - np.asarray(grasp_pose[0], dtype=float)
                    )
                    # grasp_object already raises the payload by 10 cm. A
                    # second retreat along a steep pregrasp axis needlessly
                    # asks for another upward move. Retract only horizontally;
                    # for a near-vertical grasp, the lifted pose is already a
                    # valid carry state.
                    retreat[2] = 0.0
                    horizontal_retreat_norm = float(np.linalg.norm(retreat[:2]))
                    if horizontal_retreat_norm >= 0.25:
                        retreat /= horizontal_retreat_norm
                        carry_position = (
                            np.asarray(tcp_position, dtype=float)
                            + CARRY_RETREAT_DISTANCE_M * retreat
                        )
                        carry_reached = bool(
                            move_hand(
                                (
                                    carry_position,
                                    np.asarray(tcp_quaternion, dtype=float),
                                ),
                                arm=ARM,
                            )
                        )
                    else:
                        carry_reached = True
                    held_at_carry = bool(check_object_in_hand(ARM))
                    if not held_at_carry:
                        RESULT = _failed(
                            "carry_retract",
                            carry_reached=carry_reached,
                            held_at_carry=held_at_carry,
                            grasp=grasp,
                        )
                    else:
                        target_prompt, target_pose = (
                            initial_target_prompt,
                            initial_target_pose,
                        )
                        if target_pose is None:
                            target_prompt, target_pose = _first_pose(
                                profile["target_prompts"],
                                min_score=TARGET_SURFACE_MIN_SCORE,
                            )
                        if target_pose is None:
                            for search_prompt in profile["target_prompts"]:
                                if find_object_base_rotate(search_prompt):
                                    target_prompt, target_pose = _first_pose(
                                        profile["target_prompts"],
                                        min_score=TARGET_SURFACE_MIN_SCORE,
                                    )
                                    break
                        if target_pose is None:
                            RESULT = _failed(
                                "target_perception",
                                held_at_carry=held_at_carry,
                            )
                        else:
                            # Euclidean proximity alone does not establish arm
                            # reachability: a receptacle 30 cm away can still be
                            # behind the current shoulder after the source-side
                            # docking turn.  Always compute a destination-
                            # conditioned base pose before placement.
                            # Static support points are already in world
                            # coordinates.  When source and destination share
                            # one table, reuse that observation instead of
                            # depending on a post-grasp camera re-segmentation.
                            same_support = bool(
                                set(profile["support_prompts"])
                                & set(profile["target_support_prompts"])
                            )
                            if target_prompt in profile["target_support_prompts"]:
                                target_support_prompt = target_prompt
                                target_support_pose = target_pose
                            elif same_support:
                                target_support_prompt = support_prompt
                                target_support_pose = support_pose
                            else:
                                target_support_prompt, target_support_pose = _first_pose(
                                    profile["target_support_prompts"]
                                )
                            try:
                                if target_support_pose is None:
                                    raise RuntimeError("destination support was not perceived")
                                target_goal = get_navigation_pose(
                                    target_support_pose[3], target_pose[3]
                                )
                                target_navigation = _navigate_bounded(target_goal)
                                target_alignment = None
                                if target_navigation.get("success", False):
                                    # Align the actually carried object's
                                    # predicted lateral position with the
                                    # destination instead of applying a fixed
                                    # left-arm offset.  A fixed sign/magnitude
                                    # becomes wrong after different base turns.
                                    tcp_now, tcp_quaternion_now = get_current_eef_pose(
                                        ARM
                                    )
                                    grasp_rotation = _rotation_matrix_xyzw(
                                        grasp_pose[1]
                                    )
                                    tcp_minus_object_local = grasp_rotation.T @ (
                                        np.asarray(grasp_pose[0], dtype=float)
                                        - np.asarray(object_pose[0], dtype=float)
                                    )
                                    predicted_object_world = (
                                        np.asarray(tcp_now, dtype=float)
                                        - _rotation_matrix_xyzw(tcp_quaternion_now)
                                        @ tcp_minus_object_local
                                    )
                                    _, _, target_base_yaw = get_robot_position()
                                    target_heading = np.asarray(
                                        (
                                            math.cos(float(target_base_yaw)),
                                            math.sin(float(target_base_yaw)),
                                        )
                                    )
                                    target_left = np.asarray(
                                        (
                                            -math.sin(float(target_base_yaw)),
                                            math.cos(float(target_base_yaw)),
                                        )
                                    )
                                    object_alignment_error = (
                                        np.asarray(target_pose[0], dtype=float)[:2]
                                        - predicted_object_world[:2]
                                    )
                                    local_adjustment = np.asarray(
                                        (
                                            np.dot(
                                                object_alignment_error,
                                                target_heading,
                                            ),
                                            np.dot(
                                                object_alignment_error,
                                                target_left,
                                            ),
                                        ),
                                        dtype=float,
                                    )
                                    # Preserve the exact requested direction;
                                    # scale the 2-D correction as one vector so
                                    # neither component is silently discarded.
                                    adjustment_norm = float(
                                        np.linalg.norm(local_adjustment)
                                    )
                                    if adjustment_norm > 0.24:
                                        local_adjustment *= 0.24 / adjustment_norm
                                    if float(np.linalg.norm(local_adjustment)) > 0.01:
                                        target_alignment = navigate_relative(
                                            float(local_adjustment[0]),
                                            float(local_adjustment[1]),
                                            0.0,
                                        )
                            except Exception as error:
                                target_navigation = {
                                    "success": False,
                                    "mode": "target_docking_failed",
                                    "error": str(error),
                                }
                                target_alignment = None
                            held_after_navigation = bool(
                                check_object_in_hand(ARM)
                            )
                            if (
                                not target_navigation.get("success", False)
                                or (
                                    target_alignment is not None
                                    and not target_alignment.get("success", False)
                                )
                                or not held_after_navigation
                            ):
                                RESULT = _failed(
                                    "target_navigation",
                                    target_navigation=target_navigation,
                                    target_alignment=target_alignment,
                                    held_after_navigation=held_after_navigation,
                                )
                            else:
                                tcp_position, tcp_quaternion = get_current_eef_pose(
                                    ARM
                                )
                                object_center = np.asarray(
                                    object_pose[0], dtype=float
                                )
                                target_center = np.asarray(
                                    target_pose[0], dtype=float
                                )
                                # Preserve the grasp transform in TCP-local
                                # coordinates.  A base turn rotates the held
                                # object, so reusing the original world-frame
                                # offset produces a systematically wrong place
                                # pose.
                                grasp_rotation = _rotation_matrix_xyzw(
                                    grasp_pose[1]
                                )
                                tcp_minus_object_local = grasp_rotation.T @ (
                                    np.asarray(grasp_pose[0], dtype=float)
                                    - object_center
                                )
                                current_rotation = _rotation_matrix_xyzw(
                                    tcp_quaternion
                                )
                                # Closing and transporting can shift an object
                                # inside the fingers.  If it is still visible,
                                # replace the nominal sampled-grasp transform
                                # with the measured current TCP/object offset.
                                # This is especially important for narrow cans
                                # and cartons placed into tight receptacles.
                                _, carried_object_pose = _first_pose(
                                    (object_prompt,), bbox=True
                                )
                                if carried_object_pose is not None:
                                    tcp_minus_object_local = (
                                        current_rotation.T
                                        @ (
                                            np.asarray(tcp_position, dtype=float)
                                            - np.asarray(
                                                carried_object_pose[0], dtype=float
                                            )
                                        )
                                    )
                                target_fallback_half_height = _obb_world_half_height(
                                    target_pose[1], target_pose[2]
                                )
                                _, target_top = _observed_vertical_bounds(
                                    target_pose[3],
                                    target_center[2],
                                    target_fallback_half_height,
                                )
                                placement_quaternion = np.asarray(
                                    tcp_quaternion, dtype=float
                                )
                                placement_rotation = current_rotation
                                low_surface = bool(target_top < 0.25)
                                low_surface_lift_reached = True
                                if low_surface:
                                    # A side-grasp orientation can put the
                                    # wrist at multiple joint limits when the
                                    # destination is close to the floor.  For
                                    # low surfaces, independently choose a
                                    # robot-relative 45-degree front-down TCP
                                    # orientation.  Offline Lift2 IK verifies
                                    # this family at the observed shelf height,
                                    # while its smaller reorientation is much
                                    # easier to track with a held payload than
                                    # an abrupt horizontal-to-top-down turn.
                                    _, _, placement_yaw = get_robot_position()
                                    heading = np.asarray(
                                        (
                                            math.cos(float(placement_yaw)),
                                            math.sin(float(placement_yaw)),
                                            0.0,
                                        )
                                    )
                                    left = np.asarray(
                                        (-heading[1], heading[0], 0.0)
                                    )
                                    down = np.asarray((0.0, 0.0, -1.0))
                                    approach = heading + down
                                    approach /= max(
                                        float(np.linalg.norm(approach)), 1.0e-9
                                    )
                                    placement_rotation = np.column_stack(
                                        (
                                            approach,
                                            left,
                                            np.cross(approach, left),
                                        )
                                    )
                                    placement_quaternion = (
                                        _rotation_matrix_to_xyzw(
                                            placement_rotation
                                        )
                                    )
                                    # Lower the complete carriage while the arm
                                    # remains in its stable carry posture.  A
                                    # single Cartesian request from the high
                                    # carry pose to a floor-level shelf forces
                                    # an unnecessarily large coupled arm/lift
                                    # reconfiguration and is physically prone
                                    # to stalling.
                                    low_surface_lift_reached = bool(
                                        move_lift(0.10, max_steps=240)
                                    )
                                tcp_minus_object_world = (
                                    placement_rotation @ tcp_minus_object_local
                                )
                                object_fallback_half_height = _obb_world_half_height(
                                    object_pose[1], object_pose[2]
                                )
                                object_bottom, object_top = _observed_vertical_bounds(
                                    object_pose[3],
                                    object_center[2],
                                    object_fallback_half_height,
                                )
                                object_half_height = 0.5 * (
                                    object_top - object_bottom
                                )
                                desired_object_center = target_center.copy()
                                desired_object_center[2] = (
                                    target_top
                                    + object_half_height
                                    + PLACE_CLEARANCE_M
                                )
                                release_position = (
                                    desired_object_center
                                    + tcp_minus_object_world
                                )
                                # Low shelves can lie below the Lift2 TCP's
                                # useful collision-free workspace.  Release
                                # from the lowest reachable height and let the
                                # object settle onto the surface instead of
                                # requesting an impossible below-floor arm
                                # posture.
                                release_position[2] = max(
                                    float(release_position[2]),
                                    MIN_RELEASE_TCP_Z_M,
                                )
                                approach_position = release_position.copy()
                                approach_position[2] = float(
                                    release_position[2] + APPROACH_CLEARANCE_M
                                )
                                approach_motion = (
                                    _move_with_ik_fallback(
                                        approach_position,
                                        placement_quaternion,
                                    )
                                    if low_surface_lift_reached
                                    else {
                                        "success": False,
                                        "mode": "low_surface_lift_failed",
                                    }
                                )
                                approach_reached = bool(
                                    approach_motion.get("success", False)
                                )
                                held_at_target = bool(check_object_in_hand(ARM))
                                release_reached = False
                                held_before_release = False
                                if approach_reached and held_at_target:
                                    release_motion = _move_with_ik_fallback(
                                        release_position,
                                        placement_quaternion,
                                    )
                                    release_reached = bool(
                                        release_motion.get("success", False)
                                    )
                                    held_before_release = bool(
                                        check_object_in_hand(ARM)
                                    )
                                if release_reached and held_before_release:
                                    open_gripper(ARM)
                                held_after_release = bool(
                                    check_object_in_hand(ARM)
                                )
                                RESULT = {
                                    "success": bool(
                                        release_reached
                                        and held_before_release
                                        and not held_after_release
                                    ),
                                    "stage": "place",
                                    "object_prompt": object_prompt,
                                    "support_prompt": support_prompt,
                                    "target_prompt": target_prompt,
                                    "strategy": profile["strategy"],
                                    "candidate_index": candidate_index,
                                    "navigation": navigation,
                                    "fine_docking": fine_docking,
                                    "grasp": grasp,
                                    "carry_reached": carry_reached,
                                    "held_at_carry": held_at_carry,
                                    "target_navigation": target_navigation,
                                    "target_alignment": target_alignment,
                                    "held_after_navigation": held_after_navigation,
                                    "low_surface": low_surface,
                                    "low_surface_lift_reached": (
                                        low_surface_lift_reached
                                    ),
                                    "approach_reached": approach_reached,
                                    "approach_motion": approach_motion,
                                    "held_at_target": held_at_target,
                                    "release_reached": release_reached,
                                    "release_motion": (
                                        release_motion
                                        if approach_reached and held_at_target
                                        else None
                                    ),
                                    "held_before_release": held_before_release,
                                    "held_after_release": held_after_release,
                                }

write_video("representative_pick_place_pipeline")
