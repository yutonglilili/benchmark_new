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
from scipy.spatial.transform import Rotation

_TOOLS = {}

ARM_PRIMARY = 0
ARM_FALLBACK = 1
ALLOWED_GRASP_ARMS = (0, 1)
MAX_GRASP_CANDIDATES = 4
PREFERRED_GRASP_TILT_DEG = None
USE_ATOMIC_GRASP = True
ACCEPT_PHYSICAL_HELD_WITHOUT_RETENTION = False
RECOVER_GRASP_FAILURE = False
RECOVER_GRASP_LIFT_HEIGHT = None
STRICT_PLACE_ORIENTATION = False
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
    """TCP +X along ``forward_xy``; finger opening axis Y is horizontal."""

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
    # World-axis composition is dq * q (left multiplication). Right
    # multiplication would rotate about the TCP's local axis.
    w1, x1, y1, z1 = dq
    w2, x2, y2, z2 = quaternion_wxyz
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


def to_wxyz(quaternion_xyzw):
    """Convert sample_grasp_pose xyzw to the solve_ik wxyz contract."""
    x, y, z, w = np.asarray(quaternion_xyzw, dtype=float).reshape(4)
    return np.array([w, x, y, z], dtype=float)


def _approach_vector(quaternion_wxyz):
    """World direction of Lift2 TCP local +X."""
    return Rotation.from_quat(to_xyzw(quaternion_wxyz)).apply([1.0, 0.0, 0.0])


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
    # sample_grasp_pose returns xyzw while solve_ik consumes wxyz. Convert at
    # this single boundary so every family uses one internal convention.
    def convert(items):
        return [
            (np.asarray(position, dtype=float), to_wxyz(quaternion))
            for position, quaternion in items
        ]
    return convert(pregrasps), convert(grasps)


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


def move_to(position, quaternion_wxyz, arm=ARM_PRIMARY, max_steps=100, settle_steps=12,
            offset=None, include_lift=True):
    """``solve_ik`` + ``move_to_joint_positions`` for one world pose."""

    if offset is None:
        joints = solve_ik(np.asarray(position, dtype=float), np.asarray(quaternion_wxyz, dtype=float),
                          arm=arm, include_lift=include_lift)
    else:
        joints = solve_ik(
            np.asarray(position, dtype=float),
            np.asarray(quaternion_wxyz, dtype=float),
            arm=arm,
            offset_translation=np.asarray(offset, dtype=float),
            include_lift=include_lift,
        )
    reached = bool(move_to_joint_positions(joints, max_steps=max_steps, settle_steps=settle_steps))
    if not reached and have('get_current_eef_pose'):
        actual, actual_q = get_current_eef_pose(arm=arm)
        position_error = float(np.linalg.norm(np.asarray(actual)-np.asarray(position)))
        angle_error = float((Rotation.from_quat(actual_q).inv()*Rotation.from_quat(to_xyzw(quaternion_wxyz))).magnitude())
        # Joint tracking can miss the strict global tolerance while a handle
        # contact constrains motion. Accept only measured TCP agreement, after
        # normal execution has finished; do not change tool stopping criteria.
        reached = position_error <= .015 and angle_error <= math.radians(7)
        _log(f'joint tool returned False; measured TCP error={position_error:.4f}m/{math.degrees(angle_error):.1f}deg accepted={reached}')
    return reached


def try_move_to(position, quaternion_wxyz, arm=ARM_PRIMARY, max_steps=100, settle_steps=12,
                offset=None, include_lift=True):
    """Motion wrapper that records a failed pose attempt instead of aborting a task."""
    try:
        return move_to(position, quaternion_wxyz, arm=arm, max_steps=max_steps,
                       settle_steps=settle_steps, offset=offset, include_lift=include_lift)
    except Exception as error:
        _log(f"pose motion failed arm={arm}: {type(error).__name__}: {error}")
        return False


def home(arm=ARM_PRIMARY):
    try:
        return bool(goto_home_joint_position(arm=arm, max_steps=300, settle_steps=10))
    except Exception as error:
        _log(f"goto_home_joint_position(arm={arm}) failed: {error!r}")
        return False


def _grasp_with_pair(pregrasp, grasp, arm):
    pregrasp_position, pregrasp_quaternion = pregrasp
    grasp_position, grasp_quaternion = grasp
    if not try_move_to(pregrasp_position, pregrasp_quaternion, arm=arm):
        return False, "pregrasp"
    if not try_move_to(grasp_position, grasp_quaternion, arm=arm, max_steps=80):
        return False, "grasp"
    if close_gripper(arm=arm) is False:
        return False, "close"
    try:
        if not bool(check_object_in_hand(arm=arm)):
            return False, "gripper"
    except Exception as error:
        _log(f"check_object_in_hand failed after close: {error!r}")
        return False, "gripper_check"
    return True, "ok"


def _execute_grasp(name, arm_preference, prefer_top_down=False):
    """Try the sampled candidates (and the other arm) until one sticks."""

    arms = [a for a in (arm_preference, ARM_FALLBACK if arm_preference == ARM_PRIMARY else ARM_PRIMARY)
            if a in ALLOWED_GRASP_ARMS]
    if 'bowl' in name and have('grasp_object'):
        rim = _grasp_bowl_rim(name, arm_preference)
        if rim is not None:
            return rim
    pregrasps, grasps = grasp_candidates(name)
    if pregrasps is None:
        _log(f"no grasp candidates for {name!r}")
        return None
    def priority(index):
        approach = _approach_vector(grasps[index][1])
        # Candidate index is not semantic after tool-side screening. Select by
        # actual TCP approach direction instead.
        # Equivalent wrist rolls have the same approach. Floating-point noise
        # must not reorder them when refreshing a moved object's pose.
        if prefer_top_down and PREFERRED_GRASP_TILT_DEG is not None:
            return round(abs(float(approach[2])+math.cos(math.radians(PREFERRED_GRASP_TILT_DEG))),6)
        return round(float(approach[2]) if prefer_top_down else abs(float(approach[2])), 6)
    order = sorted(range(len(grasps)), key=priority)
    for arm in arms:
        for attempt, index in enumerate(order[:MAX_GRASP_CANDIDATES]):
            if index >= len(grasps):
                continue
            open_gripper(arm=arm)
            # A failed closure may push the object. Never reuse its old world
            # position for another attempt.
            if attempt or arm != arms[0]:
                fresh_pre, fresh_grasp = grasp_candidates(name)
                if not fresh_grasp:
                    break
                pregrasps, grasps = fresh_pre, fresh_grasp
                fresh_order = sorted(range(len(fresh_grasp)), key=priority)
                index = fresh_order[min(attempt, len(fresh_order)-1)]
                pregrasps, grasps = fresh_pre, fresh_grasp
            # For movable objects use the public atomic grasp sequence. It
            # executes pregrasp, contact, close, measured lift and verified
            # retention. Drawer/door primitives intentionally use the lower
            # level path below because their grasp must stay at the handle.
            if have("grasp_object") and USE_ATOMIC_GRASP:
                try:
                    result = grasp_object(
                        (pregrasps[index][0], to_xyzw(pregrasps[index][1])),
                        (grasps[index][0], to_xyzw(grasps[index][1])),
                        name, arm=arm,
                    )
                except Exception as error:
                    _log(f"grasp_object candidate={index} raised: {error!r}")
                    result = None
                physically_held = (
                    isinstance(result, dict)
                    and bool(result.get("postgrasp_lift_reached"))
                    and bool(result.get("object_retained"))
                )
                if isinstance(result, dict) and (
                    bool(result.get("success"))
                    or (ACCEPT_PHYSICAL_HELD_WITHOUT_RETENTION and physically_held)
                ):
                    return {"arm": arm, "index": index, "grasp": grasps[index],
                            "lift_done": True, "result": result,
                            "physical_hold_only": not bool(result.get("success"))}
                _log(f"grasp_object {name!r} arm={arm} candidate={index} -> {result}")
                if RECOVER_GRASP_FAILURE and isinstance(result,dict):
                    # A failed pregrasp execution may already have moved the
                    # arm into a blocked pose despite pregrasp_reached=False.
                    # Restore through normal tools before the next candidate.
                    if result.get('gripper_closed'):
                        open_gripper(arm=arm)
                        home(arm)
                    else:
                        home(arm)
                        open_gripper(arm=arm)
                    if 'start state exceeds hard joint limits' in str(result.get('error','')) and 1-arm in ALLOWED_GRASP_ARMS:
                        open_gripper(arm=1-arm)
                        home(1-arm)
                    if RECOVER_GRASP_LIFT_HEIGHT is not None and have('move_lift'):
                        move_lift(RECOVER_GRASP_LIFT_HEIGHT)
                continue
            ok, phase = _grasp_with_pair(pregrasps[index], grasps[index], arm)
            _log(f"grasp {name!r} arm={arm} candidate={index} -> {ok} ({phase})")
            if ok:
                return {"arm": arm, "index": index, "grasp": grasps[index]}
    return None


def _grasp_bowl_rim(name, arm):
    """Pinch a visible rim rather than closing in the empty bowl centre."""
    geometry = geometry_of(name)
    if geometry is None:
        return None
    points = geometry['points']
    rim = points[points[:, 2] >= np.percentile(points[:, 2], 92)]
    base = np.asarray(get_robot_position()[0][:2])
    distances = np.linalg.norm(rim[:, :2]-base, axis=1)
    near = rim[distances <= np.percentile(distances, 25)]
    grasp = np.median(near, axis=0)
    # Pinch one wall with one pad inside and the other outside.  Using the
    # median Z of the whole upper wall put both pads roughly halfway down the
    # tapered bowl, where the bowl was squeezed upward and slipped during the
    # measured lift.  Stay just below the actual lip instead.
    grasp[2] = float(points[:, 2].max() - .012)
    jaw = normalize_xy(grasp[:2]-geometry['position'][:2])
    # A mathematically vertical TCP leaves Lift2 at a wrist singularity in
    # this scene.  Keep the fingers horizontal/radial as requested, while
    # approaching the same lip at a small tangent tilt.  Both signs are valid
    # rim pinches and give the planner two non-singular elbow branches.
    tangent = np.cross(jaw, np.array([0., 0., 1.]))
    tangent /= max(float(np.linalg.norm(tangent)), 1e-12)
    robot_forward = normalize_xy(geometry['position'][:2]-base)
    if np.dot(tangent, robot_forward) < 0:
        tangent = -tangent
    for tilt_deg in (20., -20., 30.):
        tilt = math.radians(tilt_deg)
        approach = math.cos(tilt)*np.array([0.,0.,-1.])+math.sin(tilt)*tangent
        q = _quat_wxyz_from_matrix(np.column_stack((approach, jaw, np.cross(approach, jaw))))
        pre = grasp - .08*approach
        result = grasp_object((pre, to_xyzw(q)), (grasp, to_xyzw(q)), name, arm=arm)
        _log(f'bowl rim grasp tilt={tilt_deg:g}: {result}')
        if result.get('success'):
            return {'arm':arm, 'index':f'visible_rim_{tilt_deg:g}',
                    'grasp':(grasp,q), 'lift_done':True}
    return None


def enter_room(room):
    if not have('get_room_context'):
        return True
    context = get_room_context()
    if context.get('current_room') == room:
        return True
    route = get_room_navigation_route(room+'.transfer')
    if not route.get('success'):
        _log(f'Room route unavailable: {route}')
        return False
    result = navigate_to_pose(route)
    return bool(result.get('requested_goal_reached'))


def _open_top_grasp(name, arm_preference, extents=None):
    """Self-computed top-down grasp (used when the sampler's poses are unusable)."""

    geometry = geometry_of(name)
    if geometry is None:
        return None
    forward = normalize_xy(geometry['position'][:2]-get_robot_position()[0][:2])
    quaternion = rotate_wxyz(horizontal_wxyz(forward), [-forward[1], forward[0], 0], math.pi/2)
    # TCP is the space between the pads, not the fingertip. Adding half the
    # object height closes above it.
    grasp = geometry["position"].copy()
    pregrasp = grasp + np.array([0.0, 0.0, 0.10])
    for arm in dict.fromkeys(a for a in (arm_preference, 1-arm_preference) if a in ALLOWED_GRASP_ARMS):
        open_gripper(arm=arm)
        if have('grasp_object'):
            result = grasp_object((pregrasp, to_xyzw(quaternion)),
                (grasp, to_xyzw(quaternion)), name, arm=arm)
            if result.get('success'):
                return {'arm': arm, 'index': 'topdown', 'grasp': (grasp, quaternion), 'lift_done': True}
            continue
        if not try_move_to(pregrasp, quaternion, arm=arm):
            continue
        if not try_move_to(grasp, quaternion, arm=arm, max_steps=80):
            continue
        if close_gripper(arm=arm) is False:
            continue
        try:
            held = bool(check_object_in_hand(arm=arm))
        except Exception as error:
            _log(f"check_object_in_hand failed after fallback close: {error!r}")
            held = False
        if held:
            return {"arm": arm, "index": "topdown", "grasp": (grasp, quaternion)}
    return None


# --------------------------------------------------------------------------
# Family programs
# --------------------------------------------------------------------------


def grasp_and_place_into(object_name, container_name, arm=ARM_PRIMARY, top_down=True, drop_clearance=0.10, lift_after=True):
    """Pick ``object_name`` up and put it into/onto ``container_name``."""

    source = ensure_visible(object_name)
    if source is None:
        return False
    held = _execute_grasp(object_name, arm, prefer_top_down=top_down) or _open_top_grasp(
        object_name, arm
    )
    if held is None:
        _log(f"could not grasp {object_name!r}")
        return False
    if lift_after and not held.get("lift_done", False):
        lift_arm(arm=held["arm"])
    save_current_observation("after_grasp")

    target = ensure_visible(container_name)
    if target is None:
        _log(f"could not see {container_name!r} after grasping")
        return False
    return place_held(held, source, target['points'], top_down=top_down,
                      clearance=drop_clearance)


def place_held(held, source, target_points, top_down=True, clearance=.04,
               strict_orientation=None):
    """Keep the successful wrist orientation and compensate object/TCP offset."""
    points = np.asarray(target_points)
    arm = held['arm']
    grasp_position, quaternion = held['grasp']
    floor_z = float(np.percentile(points[:, 2], 10))
    rim_z = float(np.percentile(points[:, 2], 90))
    center_xy = np.median(points[:, :2], axis=0)
    forward = normalize_xy(center_xy-get_robot_position()[0][:2])
    lateral_axis = [-forward[1], forward[0], 0.]
    orientations = [quaternion]
    # If the source wrist posture cannot reach the receiving container, try
    # a front-down and a horizontal placement. Recompute the object's envelope
    # for each rotation, rather than reusing an upright-object offset.
    if strict_orientation is None:
        strict_orientation = STRICT_PLACE_ORIENTATION
    if not strict_orientation:
        orientations += [rotate_wxyz(horizontal_wxyz(forward), lateral_axis, pitch)
                         for pitch in ((math.radians(25), 0.) if top_down else (0.,))]
    local_points = Rotation.from_quat(to_xyzw(quaternion)).inv().apply(source['points']-grasp_position)
    def targets(q):
        offsets = Rotation.from_quat(to_xyzw(q)).apply(local_points)
        landing_xy = center_xy-np.median(offsets[:, :2], axis=0)
        release = np.array([*landing_xy, (rim_z if top_down else floor_z)-np.percentile(offsets[:,2],5)+.025])
        approach = release.copy()
        if top_down:
            approach[2] += max(0., clearance)
        else:
            approach -= max(clearance,.10)*forward
        return approach, release
    def approach_candidates():
        for q in orientations:
            approach, release = targets(q)
            reached = bool(move_hand((approach, to_xyzw(q)), arm=arm)) if have('move_hand') else try_move_to(approach,q,arm=arm)
            if reached:
                return q, approach, release
        return None
    selected = approach_candidates()
    approach, release = targets(quaternion)
    landing_xy = release[:2]
    tcp, _ = get_current_eef_pose(arm=arm)
    _, _, yaw = get_robot_position()
    lateral = float(np.dot(landing_xy-np.asarray(tcp)[:2], [-math.sin(yaw), math.cos(yaw)]))
    if selected is None and abs(lateral) > .18 and have('navigate_relative'):
        back = navigate_relative(forward_m=-.15)
        if not back.get('success'):
            return False
        steps = int(math.ceil(abs(lateral)/.18))
        for _ in range(steps):
            nav = navigate_relative(lateral_m=lateral/steps)
            if not nav.get('success'):
                return False
        navigate_relative(forward_m=.15)
        selected = approach_candidates()
    if selected is None:
        return False
    quaternion, approach, release = selected
    if not try_move_to(release, quaternion, arm=arm, max_steps=160):
        return False
    if open_gripper(arm=arm) is False:
        return False
    try_move_to(approach, quaternion, arm=arm)
    return True


def grasp_out_and_place_on(object_name, container_name, surface_name, arm=ARM_PRIMARY, top_down=True, clearance=0.25):
    """Take ``object_name`` out of ``container_name`` and set it on ``surface_name``."""

    source = ensure_visible(object_name)
    if source is None:
        return False
    held = _execute_grasp(object_name, arm, prefer_top_down=top_down) or _open_top_grasp(
        object_name, arm
    )
    if held is None:
        _log(f"could not grasp {object_name!r}")
        return False
    if not held.get("lift_done", False):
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
    # Keep only the tabletop near its front edge, not the median of a whole
    # table (which may be beyond the arm's reach).
    top_z = np.percentile(points[:, 2], 90)
    top = points[points[:, 2] > top_z-.03]
    if len(top) >= 10:
        points = top
    base_xy = np.asarray(get_robot_position()[0][:2])
    distances = np.linalg.norm(points[:, :2]-base_xy, axis=1)
    points = points[distances <= np.percentile(distances, 30)]
    return place_held(held, source, points, top_down=True)


def pull_open(object_name, distance, arm=ARM_PRIMARY, segments=(0.5, 0.75, 1.0)):
    """Grasp a drawer/basket panel and pull it open by ``distance`` metres."""

    target = ensure_visible(object_name)
    if target is None:
        _log(f"could not see {object_name!r}")
        return False
    base_xy = np.asarray(get_robot_position()[0][:2], dtype=float)
    handle = geometry_of(f'{object_name} handle')
    grasp = np.median(handle['points'], axis=0) if handle else front_grasp_point(target["points"], base_xy)
    pull_xy = normalize_xy(base_xy - grasp[:2])
    forward = -pull_xy
    quaternion = horizontal_wxyz(forward)
    quaternion = rotate_wxyz(quaternion, forward, math.pi/2)
    pregrasp = grasp - np.array([0.08 * forward[0], 0.08 * forward[1], 0.0])
    for candidate_arm in (arm, ARM_FALLBACK):
        open_gripper(arm=candidate_arm)
        if not try_move_to(pregrasp, quaternion, arm=candidate_arm):
            continue
        if not try_move_to(grasp, quaternion, arm=candidate_arm, max_steps=80):
            continue
        close_gripper(arm=candidate_arm)
        moved = 0.0
        for fraction in segments:
            step = float(distance) * fraction
            waypoint = grasp + np.array([step * pull_xy[0], step * pull_xy[1], 0.0])
            if not try_move_to(waypoint, quaternion, arm=candidate_arm, max_steps=80):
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
        if not try_move_to(pregrasp, quaternion, arm=candidate_arm):
            continue
        if not try_move_to(grasp, quaternion, arm=candidate_arm, max_steps=80):
            continue
        close_gripper(arm=candidate_arm)
        moved = 0.0
        for fraction in segments:
            step = float(distance) * fraction
            waypoint = grasp + np.array([step * push_xy[0], step * push_xy[1], 0.0])
            if not try_move_to(waypoint, quaternion, arm=candidate_arm, max_steps=80):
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

    if 'microwave' not in object_name and have('move_lift'):
        move_lift(0.0)
    target = ensure_visible(object_name)
    if target is None:
        return False
    handle = geometry_of(object_name+' handle') if 'handle' not in object_name else target
    if handle is None:
        handle = geometry_of('door handle')
    if handle is None:
        _log('Door visible but no handle localized')
        return False
    base_xy = np.asarray(get_robot_position()[0][:2], dtype=float)
    grasp = np.median(handle['points'], axis=0)
    forward = normalize_xy(grasp[:2] - base_xy)
    quaternion = horizontal_wxyz(forward)
    # The fingers extend beyond the TCP; do not put the palm into the panel
    # while trying to surround its protruding handle.
    grasp = grasp - .025 * forward
    pregrasp = grasp - .08 * forward

    panel = target if 'handle' not in object_name else geometry_of(object_name.replace(' handle', ''))
    if panel is None:
        _log('Cannot estimate a hinge from the handle alone; door panel not visible')
        return False
    points_xy = panel["points"][:, :2]
    delta = points_xy - grasp[:2]
    hinge = panel["points"][int(np.argmax(np.linalg.norm(delta, axis=1)))][:2]
    # Select the opening arc that initially moves the handle towards the
    # robot; cabinet hinges can be on either side.
    tangent = np.array([-(grasp[1]-hinge[1]), grasp[0]-hinge[0]])
    opening_sign = 1.0 if np.dot(tangent, base_xy-grasp[:2]) >= 0 else -1.0
    direction = opening_sign * float(direction)

    for candidate_arm in (arm, ARM_FALLBACK):
        open_gripper(arm=candidate_arm)
        if not try_move_to(pregrasp, quaternion, arm=candidate_arm):
            continue
        if not try_move_to(grasp, quaternion, arm=candidate_arm, max_steps=80):
            continue
        if close_gripper(arm=candidate_arm) is False:
            continue
        start = grasp[:2] - hinge
        radius = float(np.linalg.norm(start))
        if radius < 0.02:
            open_gripper(arm=candidate_arm)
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
            if not try_move_to(waypoint, rotated, arm=candidate_arm, max_steps=60):
                ok = False
                break
        open_gripper(arm=candidate_arm)
        if ok:
            return True
    return False


def navigate_to(target_name, surface_name=None, max_rounds=3, arm=ARM_PRIMARY):
    """Drive the base toward ``target_name`` using segmented geometry."""

    for round_index in range(max_rounds):
        target = ensure_visible(target_name)
        if target is None and round_index == 0 and have('get_room_context'):
            context = get_room_context()
            room = context.get('current_room')
            points = context.get('destinations_world_xyyaw', {}).get(room, {})
            for point in sorted(points):
                if not point.startswith('observation'):
                    continue
                route = get_room_navigation_route(f'{room}.{point}')
                if not route.get('success'):
                    continue
                nav = navigate_to_pose(route)
                if nav.get('requested_goal_reached'):
                    target = ensure_visible(target_name)
                    if target is not None:
                        break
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
            save_current_observation("after_navigation")
            return True
        if round_index + 1 < max_rounds and have("find_object_base_rotate"):
            find_object_base_rotate(target_name)
    save_current_observation("after_navigation")
    return False
