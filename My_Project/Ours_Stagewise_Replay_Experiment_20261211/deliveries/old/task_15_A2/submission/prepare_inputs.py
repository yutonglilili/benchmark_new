"""Public input extraction for p01: executability of one held-cup transfer step.

Everything here is decoded public context of the anchored step plus earlier
read-only public captures of the same execution, bound by the declared roles.
The recorded result of the anchored step itself is never an input.
"""
import numpy as np

MAX_CLOUD_POINTS = 512
ACTION_OPS = ("move_to_joint_positions", "navigate_relative", "move_hand", "solve_ik")


class InputUnavailable(ValueError):
    """Genuinely unusable public input for this goal."""


def _restore(value):
    """Unwrap codec values (arrays/tuples) recursively."""
    if isinstance(value, dict) and "__ours_array__" in value:
        try:
            return np.asarray(value.get("items"), dtype=float).reshape(value.get("shape"))
        except (TypeError, ValueError):
            return None
    if isinstance(value, dict) and "__ours_tuple__" in value:
        return [_restore(item) for item in value["__ours_tuple__"]]
    if isinstance(value, dict) and "__ours_record_asset__" in value:
        return None
    if isinstance(value, (list, tuple)):
        return [_restore(item) for item in value]
    return value


def _arr(value, shape=None):
    if value is None:
        return None
    try:
        out = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return None
    if shape is not None and out.shape != shape:
        return None
    if out.size == 0 or not np.all(np.isfinite(out)):
        return None
    return out


def _floats(value):
    """Plain list of floats, or None."""
    arr = _arr(value)
    if arr is None or arr.ndim != 1:
        return None
    return [float(x) for x in arr]


def _observation(container):
    if not isinstance(container, dict):
        return None
    for key in ("observation", "value", "result"):
        if key in container:
            return container[key]
    return None


def _bound(context, role):
    bindings = context.get("public_bindings")
    if not isinstance(bindings, dict):
        return None
    entry = bindings.get(role)
    if not isinstance(entry, dict):
        return None
    if entry.get("status") not in (None, "available"):
        return None
    if "context" in entry:
        return entry.get("context")
    return entry


def _cloud(points, cap=MAX_CLOUD_POINTS):
    arr = _arr(points)
    if arr is None or arr.ndim != 2 or arr.shape[1] != 3 or len(arr) == 0:
        return [], 0
    count = int(len(arr))
    if count > cap:
        step = int(np.ceil(count / float(cap)))
        arr = arr[::step][:cap]
    return [[float(v) for v in row] for row in arr], count


def _pose5(observation):
    obs = _restore(observation)
    if not isinstance(obs, (list, tuple)) or len(obs) < 3:
        return None
    position = _floats(obs[0])
    quat = _floats(obs[1])
    extent = _floats(obs[2]) if len(obs) > 2 else None
    if position is None or len(position) != 3 or quat is None or len(quat) != 4:
        return None
    points = obs[3] if len(obs) > 3 else None
    return position, quat, extent, points


def _held_cup(binding):
    if binding is None:
        return None
    pose = _pose5(_observation(binding))
    if pose is None:
        return None
    position, quat, extent, points = pose
    cloud, count = _cloud(points)
    if (extent is None or len(extent) != 3) and cloud:
        arr = np.asarray(cloud, dtype=float)
        extent = [float(arr[:, i].max() - arr[:, i].min()) for i in range(3)]
    return dict(center_m=position, quaternion_wxyz=quat,
                extent_m=extent if extent is not None and len(extent) == 3 else None,
                point_count=count, cloud=cloud)


def _receptacle(binding):
    if binding is None:
        return None
    obs = _restore(_observation(binding))
    points = None
    if isinstance(obs, (list, tuple)) and len(obs) >= 4:
        points = obs[3]
    elif isinstance(obs, dict):
        for key in ("points", "cloud"):
            if key in obs:
                points = obs[key]
                break
    cloud, count = _cloud(points)
    if count == 0:
        return None
    return dict(point_count=count, cloud=cloud)


def _base_pose(binding):
    if binding is None:
        return None
    state = _restore(_observation(binding))
    if isinstance(state, (list, tuple)) and len(state) >= 3:
        position = _floats(state[0])
        yaw = _arr(state[2])
        if position is not None and len(position) == 3 and yaw is not None and yaw.size == 1:
            return dict(x_m=position[0], y_m=position[1], yaw_rad=float(yaw.reshape(())))
    return None


def _joints(binding):
    if binding is None:
        return None
    state = _arr(_restore(_observation(binding)), (20,))
    return _floats(state)


def _tcp(binding):
    if binding is None:
        return None
    state = _restore(_observation(binding))
    if isinstance(state, (list, tuple)) and len(state) >= 2:
        position = _floats(state[0])
        quat = _floats(state[1])
        if position is not None and len(position) == 3 and quat is not None and len(quat) == 4:
            return dict(position_m=position, quaternion_xyzw=quat)
    return None


def _anchor(context):
    """(operation hint, decoded args, decoded kwargs) of the anchored step."""
    ctx = context if isinstance(context, dict) else {}
    nested = ctx.get("inputs") if isinstance(ctx.get("inputs"), dict) else {}
    op = None
    for source in (ctx, nested):
        for key in ("operation", "public_name", "name", "tool", "alias"):
            value = source.get(key)
            if isinstance(value, str) and value:
                op = value
                break
        if op:
            break
    args = ctx.get("args", nested.get("args"))
    kwargs = ctx.get("kwargs", nested.get("kwargs"))
    args = _restore(args)
    kwargs = _restore(kwargs)
    if not isinstance(args, (list, tuple)):
        args = []
    if not isinstance(kwargs, dict):
        kwargs = {}
    return op, list(args), kwargs


def _pair(value):
    value = _restore(value)
    if not isinstance(value, (list, tuple)) or len(value) < 2:
        return None
    position = _floats(value[0])
    quat = _floats(value[1])
    if position is None or len(position) != 3 or quat is None or len(quat) != 4:
        return None
    return position, quat


def _as_xyzw(quat, order):
    if quat is None or len(quat) != 4:
        return None
    if order == "wxyz":
        w, x, y, z = quat
        return [float(x), float(y), float(z), float(w)]
    return [float(v) for v in quat]


def _rot_xyzw(quat):
    """Active rotation matrix for a normalized-ish XYZW quaternion, or None."""
    arr = _arr(quat, (4,))
    if arr is None:
        return None
    norm = float(np.linalg.norm(arr))
    if not np.isfinite(norm) or norm == 0.0:
        return None
    x, y, z, w = (arr / norm).tolist()
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ])


LIFT_INDEX = 3
RUNG_LIFT_M = 0.12
SMALL_LIFT_M = 0.04
LIFT_UPPER_M = 0.46


def _recorded_candidate(op, args, kwargs):
    """The anchored call itself when it already is one of the caller's steps."""
    forward = kwargs.get("forward_m")
    lateral = kwargs.get("lateral_m")
    yaw = kwargs.get("delta_yaw", 0.0)
    if isinstance(args, list) and args and isinstance(args[0], dict) and "forward_m" in args[0]:
        forward = args[0].get("forward_m")
        lateral = args[0].get("lateral_m", lateral)
        yaw = args[0].get("delta_yaw", yaw)
    if forward is not None or lateral is not None:
        try:
            return dict(label="base_delta:%s" % (op or "navigate_relative"),
                        base_delta=dict(forward_m=float(forward or 0.0),
                                        lateral_m=float(lateral or 0.0),
                                        delta_yaw=float(yaw or 0.0)),
                        tcp_goal=None, joint_goal_20=None)
        except (TypeError, ValueError):
            return None
    joint = None
    if args:
        flat = _floats(args[0])
        if flat is not None and len(flat) == 20:
            joint = flat
    if joint is not None:
        return dict(label="joint_goal:%s" % (op or "move_to_joint_positions"),
                    base_delta=None, tcp_goal=None, joint_goal_20=joint)
    goal = None
    order = "xyzw"
    if op and "solve_ik" in op and args:
        goal, order = _pair(args[0]), "wxyz"
    elif op and "move_hand" in op and args:
        goal, order = _pair(args[0]), "xyzw"
    if goal is not None:
        return dict(label="tcp_goal:%s" % op, base_delta=None, joint_goal_20=None,
                    tcp_goal=dict(position_m=[float(v) for v in goal[0]],
                                  quaternion_xyzw=_as_xyzw(goal[1], order)))
    return None


def _forward_axis(base, tcp):
    """Unit approach direction the caller's next rung advances along."""
    if isinstance(base, dict):
        yaw = _arr([base.get("yaw_rad")], (1,))
        if yaw is not None:
            return np.array([np.cos(float(yaw[0])), np.sin(float(yaw[0])), 0.0])
    if isinstance(tcp, dict):
        rot = _rot_xyzw(tcp.get("quaternion_xyzw"))
        if rot is not None:
            axis = rot[:, 0]
            norm = float(np.linalg.norm(axis[:2]))
            if norm > 1e-9:
                return np.array([axis[0] / norm, axis[1] / norm, 0.0])
    return None


def _candidates(op, args, kwargs, base, joints, tcp):
    """The caller's next step(s): recorded action first, then the rungs its
    carry_insert/align_for_insert would issue from the measured state."""
    rows = []
    recorded = _recorded_candidate(op, args, kwargs) if op else None
    if recorded is not None:
        rows.append(recorded)
    if base is not None or joints is not None or tcp is not None:
        rows.append(dict(label="base_align:-0.03m", base_delta=dict(forward_m=0.0, lateral_m=-0.03, delta_yaw=0.0),
                         tcp_goal=None, joint_goal_20=None))
        rows.append(dict(label="base_align:-0.25m", base_delta=dict(forward_m=0.0, lateral_m=-0.25, delta_yaw=0.0),
                         tcp_goal=None, joint_goal_20=None))
    goal = _forward_axis(base, tcp)
    if goal is not None and isinstance(tcp, dict):
        position = _arr(tcp.get("position_m"), (3,))
        quat = _arr(tcp.get("quaternion_xyzw"), (4,))
        if position is not None and quat is not None:
            aim = position + RUNG_LIFT_M * goal
            rows.append(dict(label="tcp_insert_rung:+0.12m", base_delta=None, joint_goal_20=None,
                             tcp_goal=dict(position_m=[float(v) for v in aim],
                                           quaternion_xyzw=[float(v) for v in quat])))
    if joints is not None and len(joints) == 20:
        for label, step in (("joint_rung:joint4+0.12m", RUNG_LIFT_M),
                            ("lift_preset:joint4+0.04m", SMALL_LIFT_M)):
            target = list(joints)
            target[LIFT_INDEX] = min(float(target[LIFT_INDEX]) + step, LIFT_UPPER_M)
            rows.append(dict(label=label, base_delta=None, tcp_goal=None, joint_goal_20=target))
    out = []
    for index, row in enumerate(rows[:5]):
        out.append(dict(index=index, **row))
    return out


def _gap(context):
    bindings = context.get("public_bindings")
    gaps = []
    if isinstance(bindings, dict):
        for entry in bindings.values():
            if isinstance(entry, dict):
                gap = entry.get("public_call_gap")
                if isinstance(gap, int) and not isinstance(gap, bool) and gap >= 0:
                    gaps.append(gap)
    return max(gaps) if gaps else None


def prepare_inputs(context):
    context = context if isinstance(context, dict) else {}
    op, args, kwargs = _anchor(context)
    base = _base_pose(_bound(context, "base_pose"))
    joints = _joints(_bound(context, "joint_state"))
    tcp = _tcp(_bound(context, "tcp_pose"))
    return dict(base_pose=base,
                joint_state_20=joints,
                tcp_pose=tcp,
                held_cup=_held_cup(_bound(context, "cup_observation")),
                receptacle=_receptacle(_bound(context, "cabinet_observation")),
                candidates=_candidates(op, args, kwargs, base, joints, tcp),
                observation_gap_calls=_gap(context))
