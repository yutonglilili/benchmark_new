"""Shared Tool-API programs for the 50 optimized single-skill tasks.

The CaP-X manual runner executes one flat Python file with the task-selected
Lift2 Tools injected as globals (``get_object_pose``, ``solve_ik``,
``move_to_joint_positions``, ``close_gripper``, ...).  A flat file has neither
``__file__`` nor its own imports of those tools, so each task file calls
``runner.run("<Task_Dir>")``; the runner imports this module, copies the
injected Tools in through :func:`bind`, and dispatches to the family program
below.

Physics conventions used throughout (read from the capability source):

* TCP local +X is the approach direction; the fingers close along local Y.
* Top-down grasp  -> local +X maps to world -Z (the OBB fallback of
  ``sample_grasp_pose`` uses exactly this rotation).
* Horizontal grasp -> local +X maps to the world horizontal approach direction
  and local Z stays world up.
* ``solve_ik`` takes a **wxyz** quaternion; ``move_hand``/``grasp_object`` take
  **xyzw**.  Perception Tools return wxyz.
"""

import math

import numpy as np

_TOOLS = {}

ARM_PRIMARY = 0
ARM_FALLBACK = 1
GRIPPER_OPEN = 1.0


# --------------------------------------------------------------------------
# Tool plumbing
# --------------------------------------------------------------------------


def bind(namespace):
    """Copy the injected Tool callables into this module's globals."""

    _TOOLS.clear()
    for name, value in dict(namespace).items():
        if callable(value) and not name.startswith("_"):
            _TOOLS[name] = value
    globals().update(_TOOLS)
    return _TOOLS


def have(name):
    return name in _TOOLS


def _log(message):
    print(f"[manual] {message}", flush=True)


# --------------------------------------------------------------------------
# Orientation helpers
# --------------------------------------------------------------------------


def _quat_wxyz_from_matrix(matrix):
    m = np.asarray(matrix, dtype=float)
    trace = float(np.trace(m))
    if trace > 0.0:
        s = 2.0 * math.sqrt(trace + 1.0)
        q = np.array([0.25 * s, (m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s])
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = 2.0 * math.sqrt(max(1.0 + m[0, 0] - m[1, 1] - m[2, 2], 1e-12))
        q = np.array([(m[2, 1] - m[1, 2]) / s, 0.25 * s, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s])
    elif m[1, 1] > m[2, 2]:
        s = 2.0 * math.sqrt(max(1.0 + m[1, 1] - m[0, 0] - m[2, 2], 1e-12))
        q = np.array([(m[0, 2] - m[2, 0]) / s, (m[0, 1] + m[1, 0]) / s, 0.25 * s, (m[1, 2] + m[2, 1]) / s])
    else:
        s = 2.0 * math.sqrt(max(1.0 + m[2, 2] - m[0, 0] - m[1, 1], 1e-12))
        q = np.array([(m[1, 0] - m[0, 1]) / s, (m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, 0.25 * s])
    return q / max(float(np.linalg.norm(q)), 1e-12)


def topdown_wxyz():
    """TCP +X into world -Z: the standard grasp-from-above orientation."""

    return _quat_wxyz_from_matrix(((0.0, -1.0, 0.0), (0.0, 0.0, 1.0), (-1.0, 0.0, 0.0)))


def horizontal_wxyz(forward_xy):
    """TCP +X along ``forward_xy`` (horizontal), finger axis stays world up."""

    x = np.array([forward_xy[0], forward_xy[1], 0.0], dtype=float)
    x /= max(float(np.linalg.norm(x)), 1e-12)
    z = np.array([0.0, 0.0, 1.0])
    y = np.cross(z, x)
    y /= max(float(np.linalg.norm(y)), 1e-12)
    return _quat_wxyz_from_matrix(np.column_stack((x, y, z)))


def rotate_wxyz(quaternion_wxyz, axis_unit, angle_rad):
    """Rotate a wxyz quaternion about a world axis (Rodrigues product)."""

    axis = np.asarray(axis_unit, dtype=float)
    axis = axis / max(float(np.linalg.norm(axis)), 1e-12)
    half = 0.5 * float(angle_rad)
    dq = np.array([math.cos(half), *(math.sin(half) * axis)])
    w1, x1, y1, z1 = quaternion_wxyz
    w2, x2, y2, z2 = dq
    q = np.array(
        [
            w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
            w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
            w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
            w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
        ]
    )
    return q / max(float(np.linalg.norm(q)), 1e-12)


def to_xyzw(quaternion_wxyz):
    w, x, y, z = np.asarray(quaternion_wxyz, dtype=float)
    return np.array([x, y, z, w])


def normalize_xy(vector):
    v = np.array([vector[0], vector[1], 0.0], dtype=float)
    return v / max(float(np.linalg.norm(v)), 1e-12)


# --------------------------------------------------------------------------
# Perception helpers
# --------------------------------------------------------------------------


def observe(name=None):
    rgb, depth = get_env_observation()
    if name:
        save_current_observation(name)
    return rgb, depth


def ensure_visible(name):
    """Return geometry for ``name``, rotating the base when SAM3 cannot see it."""

    geometry = geometry_of(name)
    if geometry is not None:
        return geometry
    if have("find_object_base_rotate"):
        _log(f"SAM3 cannot see {name!r}; rotating the base to find it")
        find_object_base_rotate(name)
        geometry = geometry_of(name)
    return geometry


def geometry_of(name):
    """``dict`` with position/quaternion_wxyz/extent/points, or ``None``."""

    try:
        position, quaternion, extent, points, _ = get_object_pose(name, return_bbox_extent=True)
    except Exception as error:
        _log(f"get_object_pose({name!r}) failed: {error!r}")
        return None
    if position is None or points is None or len(points) < 10:
        return None
    return {
        "name": name,
        "position": np.asarray(position, dtype=float),
        "quaternion_wxyz": np.asarray(quaternion, dtype=float),
        "extent": None if extent is None else np.asarray(extent, dtype=float),
        "points": np.asarray(points, dtype=float),
    }


def grasp_candidates(name):
    """Return ``(pregrasps, grasps)`` from ``sample_grasp_pose`` (xyzw poses)."""

    try:
        pregrasps, grasps = sample_grasp_pose(name)
    except Exception as error:
        _log(f"sample_grasp_pose({name!r}) failed: {error!r}")
        return None, None
    if not pregrasps or not grasps:
        return None, None
    return list(pregrasps), list(grasps)


def _pose(position, quaternion_wxyz):
    return np.asarray(position, dtype=float), np.asarray(quaternion_wxyz, dtype=float)


def front_grasp_point(points, base_xy=None, height_band=(0.30, 0.70)):
    """Grasp point on the panel/handle face nearest the robot.

    Used for drawers, doors and other vertical faces where the contact point is
    not the object's geometric centre.
    """

    pts = np.asarray(points, dtype=float)
    if base_xy is None:
        base_xy = np.asarray(get_robot_position()[0][:2], dtype=float)
    distance = np.linalg.norm(pts[:, :2] - base_xy[None, :], axis=1)
    near = pts[distance <= np.percentile(distance, 15.0)]
    if len(near) < 8:
        near = pts[np.argsort(distance)[: min(80, len(pts))]]
    z0, z1 = float(np.min(pts[:, 2])), float(np.max(pts[:, 2]))
    band = near[(near[:, 2] >= z0 + height_band[0] * (z1 - z0)) & (near[:, 2] <= z0 + height_band[1] * (z1 - z0))]
    if len(band) < 5:
        band = near
    return np.median(band, axis=0)


# --------------------------------------------------------------------------
# Motion helpers
# --------------------------------------------------------------------------


def move_to(position, quaternion_wxyz, arm=ARM_PRIMARY, max_steps=100, settle_steps=12, offset=None):
    """``solve_ik`` + ``move_to_joint_positions`` for one world pose."""

    if offset is None:
        joints = solve_ik(np.asarray(position, dtype=float), np.asarray(quaternion_wxyz, dtype=float), arm=arm)
    else:
        joints = solve_ik(
            np.asarray(position, dtype=float),
            np.asarray(quaternion_wxyz, dtype=float),
            arm=arm,
            offset_translation=np.asarray(offset, dtype=float),
        )
    return bool(move_to_joint_positions(joints, max_steps=max_steps, settle_steps=settle_steps))


def home(arm=ARM_PRIMARY):
    try:
        return bool(goto_home_joint_position(arm=arm, max_steps=300, settle_steps=10))
    except Exception as error:
        _log(f"goto_home_joint_position(arm={arm}) failed: {error!r}")
        return False


def _grasp_with_pair(pregrasp, grasp, arm):
    pregrasp_position, pregrasp_quaternion = pregrasp
    grasp_position, grasp_quaternion = grasp
    if not move_to(pregrasp_position, pregrasp_quaternion, arm=arm):
        return False, "pregrasp"
    if not move_to(grasp_position, grasp_quaternion, arm=arm, max_steps=80):
        return False, "grasp"
    close_gripper(arm=arm)
    try:
        if not bool(check_object_in_hand(arm=arm)):
            return False, "gripper"
    except Exception:
        pass
    return True, "ok"


def _execute_grasp(name, arm_preference, prefer_top_down=False):
    """Try the sampled candidates (and the other arm) until one sticks."""

    arms = [arm_preference, ARM_FALLBACK if arm_preference == ARM_PRIMARY else ARM_PRIMARY]
    pregrasps, grasps = grasp_candidates(name)
    if pregrasps is None:
        _log(f"no grasp candidates for {name!r}")
        return None
    order = [1, 0] if prefer_top_down else [0, 1]
    for arm in arms:
        for index in order:
            if index >= len(grasps):
                continue
            open_gripper(arm=arm)
            ok, phase = _grasp_with_pair(pregrasps[index], grasps[index], arm)
            _log(f"grasp {name!r} arm={arm} candidate={index} -> {ok} ({phase})")
            if ok:
                return {"arm": arm, "index": index, "grasp": grasps[index]}
    return None


def _open_top_grasp(name, arm_preference, extents=None):
    """Self-computed top-down grasp (used when the sampler's poses are unusable)."""

    geometry = geometry_of(name)
    if geometry is None:
        return None
    height = 0.04
    if extents is not None:
        height = float(np.asarray(extents, dtype=float)[2]) * 0.5
    quaternion = topdown_wxyz()
    grasp = geometry["position"] + np.array([0.0, 0.0, height])
    pregrasp = grasp + np.array([0.0, 0.0, 0.10])
    for arm in (arm_preference, ARM_FALLBACK):
        open_gripper(arm=arm)
        if not move_to(pregrasp, quaternion, arm=arm):
            continue
        if not move_to(grasp, quaternion, arm=arm, max_steps=80):
            continue
        close_gripper(arm=arm)
        try:
            held = bool(check_object_in_hand(arm=arm))
        except Exception:
            held = True
        if held:
            return {"arm": arm, "index": "topdown", "grasp": (grasp, quaternion)}
    return None


# --------------------------------------------------------------------------
# Family programs
# --------------------------------------------------------------------------


def grasp_and_place_into(object_name, container_name, arm=ARM_PRIMARY, top_down=True, drop_clearance=0.10, lift_after=True):
    """Pick ``object_name`` up and put it into/onto ``container_name``."""

    held = _execute_grasp(object_name, arm, prefer_top_down=top_down) or _open_top_grasp(
        object_name, arm
    )
    if held is None:
        _log(f"could not grasp {object_name!r}")
        return False
    if lift_after:
        lift_arm(arm=held["arm"])
    save_current_observation("after_grasp")

    target = ensure_visible(container_name)
    if target is None:
        _log(f"could not see {container_name!r} after grasping")
        return False
    quaternion = topdown_wxyz() if top_down else horizontal_wxyz(normalize_xy(target["position"][:2] - get_robot_position()[0][:2]))
    extent = target["extent"]
    half_height = 0.03 if extent is None else float(extent[2]) * 0.5
    approach = target["position"] + np.array([0.0, 0.0, half_height + drop_clearance])
    release = target["position"] + np.array([0.0, 0.0, half_height + 0.02])
    if not move_to(approach, quaternion, arm=held["arm"]):
        return False
    if not move_to(release, quaternion, arm=held["arm"], max_steps=80):
        return False
    open_gripper(arm=held["arm"])
    lift_arm(arm=held["arm"])
    return True


def grasp_out_and_place_on(object_name, container_name, surface_name, arm=ARM_PRIMARY, top_down=True, clearance=0.25):
    """Take ``object_name`` out of ``container_name`` and set it on ``surface_name``."""

    held = _execute_grasp(object_name, arm, prefer_top_down=top_down) or _open_top_grasp(
        object_name, arm
    )
    if held is None:
        _log(f"could not grasp {object_name!r}")
        return False
    lift_arm(arm=held["arm"])
    save_current_observation("after_grasp")

    surface = ensure_visible(surface_name)
    if surface is None:
        _log(f"could not see {surface_name!r}")
        return False
    points = surface["points"]
    container = geometry_of(container_name)
    if container is not None:
        keep = np.linalg.norm(points[:, :2] - container["position"][None, :2], axis=1) > clearance
        if int(keep.sum()) >= 10:
            points = points[keep]
    table_top = float(np.max(points[:, 2]))
    landing_xy = np.median(points[:, :2], axis=0)
    quaternion = topdown_wxyz() if top_down else horizontal_wxyz(
        normalize_xy(landing_xy - get_robot_position()[0][:2])
    )
    height = 0.03
    if surface["extent"] is not None:
        height = float(np.asarray(surface["extent"], dtype=float)[2]) * 0.5
    approach = np.array([landing_xy[0], landing_xy[1], table_top + height + 0.10])
    release = np.array([landing_xy[0], landing_xy[1], table_top + height + 0.02])
    if not move_to(approach, quaternion, arm=held["arm"]):
        return False
    if not move_to(release, quaternion, arm=held["arm"], max_steps=80):
        return False
    open_gripper(arm=held["arm"])
    lift_arm(arm=held["arm"])
    return True


def pull_open(object_name, distance, arm=ARM_PRIMARY, segments=(0.5, 0.75, 1.0)):
    """Grasp a drawer/basket panel and pull it open by ``distance`` metres."""

    target = ensure_visible(object_name)
    if target is None:
        _log(f"could not see {object_name!r}")
        return False
    base_xy = np.asarray(get_robot_position()[0][:2], dtype=float)
    grasp = front_grasp_point(target["points"], base_xy)
    pull_xy = normalize_xy(base_xy - grasp[:2])
    forward = -pull_xy
    quaternion = horizontal_wxyz(forward)
    pregrasp = grasp - np.array([0.08 * forward[0], 0.08 * forward[1], 0.0])
    for candidate_arm in (arm, ARM_FALLBACK):
        open_gripper(arm=candidate_arm)
        if not move_to(pregrasp, quaternion, arm=candidate_arm):
            continue
        if not move_to(grasp, quaternion, arm=candidate_arm, max_steps=80):
            continue
        close_gripper(arm=candidate_arm)
        moved = 0.0
        for fraction in segments:
            step = float(distance) * fraction
            waypoint = grasp + np.array([step * pull_xy[0], step * pull_xy[1], 0.0])
            if not move_to(waypoint, quaternion, arm=candidate_arm, max_steps=80):
                _log(f"pull stopped at {moved:.3f} m")
                break
            moved = step
        open_gripper(arm=candidate_arm)
        if moved >= float(distance) * 0.99:
            return True
    return False


def push_closed(object_name, distance, arm=ARM_PRIMARY, segments=(0.4, 0.7, 1.0)):
    """Grasp a drawer/basket panel and push it back to the closed pose."""

    target = ensure_visible(object_name)
    if target is None:
        return False
    base_xy = np.asarray(get_robot_position()[0][:2], dtype=float)
    grasp = front_grasp_point(target["points"], base_xy)
    push_xy = normalize_xy(grasp[:2] - base_xy)
    quaternion = horizontal_wxyz(push_xy)
    pregrasp = grasp - np.array([0.08 * push_xy[0], 0.08 * push_xy[1], 0.0])
    for candidate_arm in (arm, ARM_FALLBACK):
        open_gripper(arm=candidate_arm)
        if not move_to(pregrasp, quaternion, arm=candidate_arm):
            continue
        if not move_to(grasp, quaternion, arm=candidate_arm, max_steps=80):
            continue
        close_gripper(arm=candidate_arm)
        moved = 0.0
        for fraction in segments:
            step = float(distance) * fraction
            waypoint = grasp + np.array([step * push_xy[0], step * push_xy[1], 0.0])
            if not move_to(waypoint, quaternion, arm=candidate_arm, max_steps=80):
                break
            moved = step
        open_gripper(arm=candidate_arm)
        if moved >= float(distance) * 0.99:
            return True
    return False


def swing_door(object_name, degrees, arm=ARM_PRIMARY, segments=8, direction=1.0):
    """Grasp a door/handle and swing it about the vertical axis through its hinge.

    The hinge is estimated as the door point-cloud extreme furthest from the
    grasp point in XY; the EEF is then walked along a circular arc in
    ``segments`` steps, which avoids needing a hand-eye calibration of the real
    hinge frame.
    """

    target = ensure_visible(object_name)
    if target is None:
        return False
    base_xy = np.asarray(get_robot_position()[0][:2], dtype=float)
    grasp = front_grasp_point(target["points"], base_xy)
    face_normal = normalize_xy(base_xy - grasp[:2])
    quaternion = horizontal_wxyz(face_normal)
    pregrasp = grasp - np.array([0.08 * face_normal[0], 0.08 * face_normal[1], 0.0])

    points_xy = target["points"][:, :2]
    delta = points_xy - grasp[:2]
    hinge = target["points"][int(np.argmax(np.linalg.norm(delta, axis=1)))][:2]

    for arm in (arm, ARM_FALLBACK):
        open_gripper(arm=arm)
        if not move_to(pregrasp, quaternion, arm=arm):
            continue
        if not move_to(grasp, quaternion, arm=arm, max_steps=80):
            continue
        close_gripper(arm=arm)
        start = grasp[:2] - hinge
        radius = float(np.linalg.norm(start))
        if radius < 0.02:
            open_gripper(arm=arm)
            continue
        start_angle = math.atan2(start[1], start[0])
        ok = True
        for index in range(1, segments + 1):
            angle = start_angle + direction * math.radians(float(degrees)) * index / segments
            waypoint = np.array(
                [
                    hinge[0] + radius * math.cos(angle),
                    hinge[1] + radius * math.sin(angle),
                    grasp[2],
                ]
            )
            rotated = rotate_wxyz(quaternion, [0.0, 0.0, 1.0], direction * math.radians(float(degrees)) * index / segments)
            if not move_to(waypoint, rotated, arm=arm, max_steps=60):
                ok = False
                break
        open_gripper(arm=arm)
        if ok:
            return True
    return False


def navigate_to(target_name, surface_name=None, max_rounds=3, arm=ARM_PRIMARY):
    """Drive the base toward ``target_name`` using segmented geometry."""

    for round_index in range(max_rounds):
        target = ensure_visible(target_name)
        if target is None:
            _log(f"could not see navigation target {target_name!r}")
            return False
        surface_points = None
        if surface_name:
            surface = geometry_of(surface_name)
            if surface is not None:
                surface_points = surface["points"]
        if surface_points is None:
            surface_points = target["points"]
        goal = get_navigation_pose(surface_points, target["points"])
        result = navigate_to_pose(goal)
        reached = bool(result.get("requested_goal_reached")) if isinstance(result, dict) else bool(result)
        _log(f"navigate round {round_index}: goal={np.round(goal, 3).tolist()} reached={reached}")
        if reached:
            break
    save_current_observation("after_navigation")
    return True
