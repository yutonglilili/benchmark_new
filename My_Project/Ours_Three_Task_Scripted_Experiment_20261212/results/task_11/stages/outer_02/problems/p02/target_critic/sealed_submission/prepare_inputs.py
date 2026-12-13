from ours_public_api import InputUnavailable
import numpy as np

_LIMITS = {"position_m": 0.020, "orientation_rad": 0.20944, "roll_rad": 0.34907,
           "pitch_rad": 0.55851, "yaw_rad": 0.08727, "seat_depth_m": 0.020}


def _vec(value, size):
    try:
        arr = np.asarray(value, dtype=float).reshape(-1)
    except Exception:
        return None
    if arr.size != size or not np.all(np.isfinite(arr)):
        return None
    return arr


def _pose(position, quaternion_wxyz, arm):
    p = _vec(position, 3)
    q = _vec(quaternion_wxyz, 4)
    if p is None or q is None:
        return None
    norm = float(np.linalg.norm(q))
    if norm <= 1e-12:
        return None
    q = q / norm
    if q[0] < 0.0:
        q = -q
    try:
        arm_value = None if arm is None else int(arm)
    except (TypeError, ValueError):
        arm_value = None
    return {"position_m": [float(v) for v in p],
            "quaternion_wxyz": [float(v) for v in q],
            "arm": arm_value}


def prepare_inputs(context):
    cx = context if isinstance(context, dict) else {}
    bindings = cx.get("public_bindings") or {}
    request_binding = bindings.get("seat_request") or {}
    request_context = (request_binding.get("context")
                       if request_binding.get("status") == "available" else None)
    if not isinstance(request_context, dict):
        raise InputUnavailable("no returned solve_ik seat request in this execution")
    args = request_context.get("args")
    args = list(args) if isinstance(args, (list, tuple)) else []
    kwargs = request_context.get("kwargs") or {}
    position = args[0] if len(args) > 0 else kwargs.get("position")
    quaternion = args[1] if len(args) > 1 else kwargs.get("quaternion_wxyz")
    arm = args[2] if len(args) > 2 and args[2] is not None else kwargs.get("arm", 0)
    seat_request = _pose(position, quaternion, arm)
    if seat_request is None:
        raise InputUnavailable("solve_ik request is not a finite 3D position and WXYZ quaternion")
    anchor_args = cx.get("args")
    measured_arm = 0
    if isinstance(anchor_args, (list, tuple)) and len(anchor_args) > 0:
        if anchor_args[0] is not None:
            try:
                measured_arm = int(anchor_args[0])
            except (TypeError, ValueError):
                measured_arm = 0
    measured_pose = None
    observation = cx.get("observation")
    if isinstance(observation, (list, tuple)) and len(observation) == 2:
        pos = _vec(observation[0], 3)
        quat_xyzw = _vec(observation[1], 4)
        if pos is not None and quat_xyzw is not None:
            measured_pose = _pose(pos, quat_xyzw[[3, 0, 1, 2]], measured_arm)
    target = _vec(request_context.get("observation"), 20)
    joint_state = None
    state_binding = bindings.get("joint_state") or {}
    state_context = (state_binding.get("context")
                     if state_binding.get("status") == "available" else None)
    if isinstance(state_context, dict):
        joint_state = _vec(state_context.get("observation"), 20)
    return {"seat_request": seat_request,
            "measured_pose": measured_pose,
            "requested_joint_target": None if target is None else [float(v) for v in target],
            "measured_joint_positions": None if joint_state is None else [float(v) for v in joint_state],
            "limits": dict(_LIMITS)}
