"""Public input extraction for p01: held-cup transfer step feasibility advice.

Everything returned here is decoded public context: the anchored public call the
caller is about to issue (its requested step) plus earlier read-only public
captures of the same execution bound by the declared roles (base pose, 20D
joint state, TCP pose, held-cup observation, receptacle cloud).  The recorded
result of the anchored call itself is never an input.
"""
import numpy as np

MAX_CLOUD_POINTS = 512
STEP_OPS = ("navigate_relative", "solve_ik", "move_hand", "move_to_joint_positions")
LIFT_INDEX = 3
RUNG_M = 0.12
LIFT_UPPER_M = 0.46
DOCK_FORWARD_M = 0.20
DOCK_LATERAL_M = 0.25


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


def _entries(context):
    """All declared public bindings as (key, entry) pairs."""
    bindings = context.get("public_bindings") if isinstance(context, dict) else None
    rows = []
    if isinstance(bindings, dict):
        for key, entry in bindings.items():
            if isinstance(entry, dict):
                rows.append((str(key), entry))
    return rows


def _entry_info(entry):
    payload = entry.get("context") if "context" in entry else entry
    available = entry.get("status") in (None, "available") and payload is not None
    gap = entry.get("public_call_gap")
    if isinstance(gap, bool) or not isinstance(gap, int):
        gap = None
    invalid = entry.get("invalidating_operations")
    invalid = [str(name) for name in invalid] if isinstance(invalid, (list, tuple)) else []
    return dict(context=payload if available else None, gap=gap,
                invalidating_operations=invalid, status=entry.get("status"))


def _binding(context, role, operations=None, entities=None, prefer=None):
    """Declared binding for a role; falls back to operation/entity/content matching."""
    rows = _entries(context)
    for key, entry in rows:
        if key == role:
            return _entry_info(entry)
    candidates = []
    for key, entry in rows:
        text = " ".join(str(entry.get(name)) for name in ("operation", "role", "target_entity", "name") if entry.get(name) is not None)
        text = (key + " " + text).lower()
        if operations and not any(op.lower() in text for op in operations):
            continue
        if entities and not any(word.lower() in text for word in entities):
            continue
        candidates.append(_entry_info(entry))
    if not candidates and operations:
        for key, entry in rows:
            text = (key + " " + str(entry.get("operation") or "")).lower()
            if any(op.lower() in text for op in operations):
                candidates.append(_entry_info(entry))
    if not candidates:
        return None
    if prefer is not None:
        try:
            candidates.sort(key=prefer)
        except (TypeError, ValueError):
            pass
    return candidates[0]


def _point_hint(info):
    """Rough point count of a get_object_pose binding, for cup/cabinet disambiguation."""
    if info is None or info.get("context") is None:
        return -1
    try:
        pose = _pose5(_observation(info["context"]))
    except (TypeError, ValueError):
        return -1
    if pose is None:
        return -1
    points = pose[3]
    restored = _restore(points)
    try:
        return int(len(restored))
    except TypeError:
        return -1


def _small_cloud(info):
    count = _point_hint(info)
    return count if count >= 0 else 10 ** 9


def _large_cloud(info):
    count = _point_hint(info)
    return -count if count >= 0 else 10 ** 9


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


def _held_cup(entry):
    if entry is None or entry.get("context") is None:
        return None
    pose = _pose5(_observation(entry["context"]))
    if pose is None:
        return None
    position, quat, extent, points = pose
    cloud, count = _cloud(points)
    if (extent is None or len(extent) != 3) and cloud:
        arr = np.asarray(cloud, dtype=float)
        extent = [float(arr[:, i].max() - arr[:, i].min()) for i in range(3)]
    return dict(center_m=position,
                quaternion_wxyz=quat,
                extent_m=extent if extent is not None and len(extent) == 3 else None,
                point_count=count, cloud=cloud,
                capture_gap_calls=entry.get("gap"),
                invalidating_operations=list(entry.get("invalidating_operations") or []))


def _receptacle(entry):
    if entry is None or entry.get("context") is None:
        return None
    obs = _restore(_observation(entry["context"]))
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
    return dict(point_count=count, cloud=cloud,
                capture_gap_calls=entry.get("gap"),
                invalidating_operations=list(entry.get("invalidating_operations") or []))


def _base_pose(entry):
    if entry is None or entry.get("context") is None:
        return None
    state = _restore(_observation(entry["context"]))
    if isinstance(state, (list, tuple)) and len(state) >= 3:
        position = _floats(state[0])
        yaw = _arr(state[2])
        if position is not None and len(position) == 3 and yaw is not None and yaw.size == 1:
            return dict(x_m=position[0], y_m=position[1], yaw_rad=float(yaw.reshape(())),
                        capture_gap_calls=entry.get("gap"))
    return None


def _joints(entry):
    if entry is None or entry.get("context") is None:
        return None
    state = _arr(_restore(_observation(entry["context"])), (20,))
    return _floats(state)


def _tcp(entry):
    if entry is None or entry.get("context") is None:
        return None
    state = _restore(_observation(entry["context"]))
    if isinstance(state, (list, tuple)) and len(state) >= 2:
        position = _floats(state[0])
        quat = _floats(state[1])
        if position is not None and len(position) == 3 and quat is not None and len(quat) == 4:
            return dict(position_m=position, quaternion_xyzw=quat,
                        capture_gap_calls=entry.get("gap"))
    return None


OP_KEYS = ("operation", "public_name", "call_site", "tool", "alias", "name", "version")
STEP_NAMES = ("navigate_relative", "solve_ik", "move_hand", "move_to_joint_positions")


def _scan_operation(value, depth=0):
    """(operation hint, args, kwargs) found anywhere in the decoded anchor context."""
    op = None
    args = None
    kwargs = None
    if not isinstance(value, dict) or depth > 3:
        return op, args, kwargs
    for key in OP_KEYS:
        item = value.get(key)
        if isinstance(item, str) and any(name in item for name in STEP_NAMES):
            op = item
            break
    if args is None and isinstance(value.get("args"), (list, tuple)):
        args = value.get("args")
    if kwargs is None and isinstance(value.get("kwargs"), dict):
        kwargs = value.get("kwargs")
    for key in ("inputs", "invocation", "anchor", "call"):
        item = value.get(key)
        if isinstance(item, dict) and depth < 3:
            nested_op, nested_args, nested_kwargs = _scan_operation(item, depth + 1)
            op = op or nested_op
            args = args if args is not None else nested_args
            kwargs = kwargs if kwargs is not None else nested_kwargs
    return op, args, kwargs


def _anchor(context):
    """(operation name or None, decoded args, decoded kwargs) of the anchored step."""
    ctx = context if isinstance(context, dict) else {}
    op, args, kwargs = _scan_operation(ctx)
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


def _as_xyzw(quat):
    if quat is None or len(quat) != 4:
        return None
    w, x, y, z = quat
    return [float(x), float(y), float(z), float(w)]


def _rot_xyzw(quat):
    """Active rotation matrix of an XYZW quaternion, or None."""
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


def _anchored_candidate(op, args, kwargs):
    """The step the caller is about to issue, read from the anchored call."""
    forward = kwargs.get("forward_m")
    lateral = kwargs.get("lateral_m")
    yaw = kwargs.get("delta_yaw", 0.0)
    if args and isinstance(args[0], dict) and "forward_m" in args[0]:
        forward = args[0].get("forward_m")
        lateral = args[0].get("lateral_m", lateral)
        yaw = args[0].get("delta_yaw", yaw)
    if forward is not None or lateral is not None:
        try:
            return dict(label="anchored_base_step",
                        base_delta=dict(forward_m=float(forward or 0.0),
                                        lateral_m=float(lateral or 0.0),
                                        delta_yaw=float(yaw or 0.0)),
                        tcp_goal=None, joint_goal_20=None,
                        is_total_displacement=True, decomposable=True)
        except (TypeError, ValueError):
            return None
    joint = None
    if args:
        flat = _floats(args[0])
        if flat is not None and len(flat) == 20:
            joint = flat
    if joint is not None:
        return dict(label="anchored_joint_goal", base_delta=None, tcp_goal=None,
                    joint_goal_20=joint, is_total_displacement=False, decomposable=False)
    goal = None
    if op == "solve_ik" and args:
        goal = _pair(args[0])
        order = "wxyz"
    elif args:
        goal = _pair(args[0])
        order = "xyzw"
    else:
        goal, order = None, "xyzw"
    if goal is not None:
        quat = _as_xyzw(goal[1]) if order == "wxyz" else [float(v) for v in goal[1]]
        return dict(label="anchored_tcp_goal", base_delta=None, joint_goal_20=None,
                    tcp_goal=dict(position_m=[float(v) for v in goal[0]],
                                  quaternion_xyzw=quat),
                    is_total_displacement=False, decomposable=False)
    return None


def _forward_axis(base):
    if isinstance(base, dict):
        yaw = _arr([base.get("yaw_rad")], (1,))
        if yaw is not None:
            return np.array([np.cos(float(yaw[0])), np.sin(float(yaw[0])), 0.0])
    return None


def _tcp_rung(tcp, goal):
    """Insertion rung: advance the measured TCP along the approach axis."""
    if not isinstance(tcp, dict):
        return None
    position = _arr(tcp.get("position_m"), (3,))
    quat = _arr(tcp.get("quaternion_xyzw"), (4,))
    if position is None or quat is None:
        return None
    axis = goal
    if axis is None:
        rot = _rot_xyzw(quat)
        if rot is None:
            return None
        planar = np.asarray([rot[0, 0], rot[1, 0], 0.0])
        norm = float(np.linalg.norm(planar))
        if norm < 1e-9:
            return None
        axis = planar / norm
    aim = position + RUNG_M * axis
    return dict(label="tcp_insert_rung:+%.2fm" % RUNG_M, base_delta=None, joint_goal_20=None,
                tcp_goal=dict(position_m=[float(v) for v in aim],
                              quaternion_xyzw=[float(v) for v in quat]),
                is_total_displacement=False, decomposable=False)


def _joint_rung(joints, step, label):
    if joints is None or len(joints) != 20:
        return None
    target = list(joints)
    target[LIFT_INDEX] = min(float(target[LIFT_INDEX]) + step, LIFT_UPPER_M)
    return dict(label=label, base_delta=None, tcp_goal=None,
                joint_goal_20=[float(v) for v in target],
                is_total_displacement=False, decomposable=False)


def _candidates(op, args, kwargs, base, joints, tcp):
    """The ordered set of steps the caller intends to issue.

    The anchored public call, when it really is a transfer step, is index 0: it
    is the step the caller was about to issue and its own recorded result is
    used only by the critic, never here.  The remaining entries are the rungs
    the consumer (align_for_insert / carry_insert / joint_rung / tcp_move) would
    issue from the measured state, plus the caller's whole dock displacement as
    a decomposable request so the advisor can be asked for bounded sub-rungs.
    """
    rows = []
    recorded = _anchored_candidate(op, args, kwargs)
    if recorded is not None:
        rows.append(recorded)
    goal = _forward_axis(base)
    rung = _tcp_rung(tcp, goal)
    if rung is not None:
        rows.append(rung)
    lift = _joint_rung(joints, RUNG_M, "joint_rung:joint4+%.2fm" % RUNG_M)
    if lift is not None:
        rows.append(lift)
    has_base = any(row.get("base_delta") is not None for row in rows)
    if not has_base:
        rows.append(dict(label="dock_displacement_upper_bound",
                         base_delta=dict(forward_m=DOCK_FORWARD_M,
                                         lateral_m=DOCK_LATERAL_M, delta_yaw=0.0),
                         tcp_goal=None, joint_goal_20=None,
                         is_total_displacement=True, decomposable=True))
    out = []
    for index, row in enumerate(rows[:4]):
        out.append(dict(index=index, **row))
    return out


def _gap(context):
    bindings = context.get("public_bindings") if isinstance(context, dict) else None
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
    base_entry = _binding(context, "base_pose", operations=["get_robot_position"])
    joint_entry = _binding(context, "joint_state", operations=["get_current_joint_positions"])
    tcp_entry = _binding(context, "tcp_pose", operations=["get_current_eef_pose"])
    cup_entry = _binding(context, "cup_observation", operations=["get_object_pose"],
                         entities=["orange", "cup"], prefer=_small_cloud)
    cabinet_entry = _binding(context, "cabinet_observation", operations=["get_object_pose"],
                             entities=["cabinet", "open"], prefer=_large_cloud)
    base = _base_pose(base_entry)
    joints = _joints(joint_entry)
    tcp = _tcp(tcp_entry)
    candidates = _candidates(op, args, kwargs, base, joints, tcp)
    return dict(base_pose=base,
                joint_state_20=joints,
                tcp_pose=tcp,
                held_cup=_held_cup(cup_entry),
                receptacle=_receptacle(cabinet_entry),
                candidates=candidates,
                observation_gap_calls=_gap(context))
