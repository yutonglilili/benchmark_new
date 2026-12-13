import math
import numpy as np
from ours_public_api import InputUnavailable

PERMITTED_TRANSLATION_M = 1.0 / math.sqrt(2.0)
PERMITTED_YAW_RAD = math.pi / 4.0
LIFT_RANGE_M = [0.0, 0.46]


def _wrap(angle):
    return (angle + math.pi) % (2.0 * math.pi) - math.pi


def _seq(value):
    return list(value) if isinstance(value, (list, tuple)) else None


def _arr(value, shape=None):
    try:
        out = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return None
    if shape is not None and out.shape != shape:
        return None
    if out.size == 0 or not np.all(np.isfinite(out)):
        return None
    return out


def _base_pose(value):
    parts = _seq(value)
    if parts is None or len(parts) != 3:
        return None
    xyz = _arr(parts[0], (3,))
    yaw = _arr(parts[2])
    if xyz is None or yaw is None or yaw.shape != ():
        return None
    return {"x_m": float(xyz[0]), "y_m": float(xyz[1]), "z_m": float(xyz[2]),
            "yaw_rad": _wrap(float(yaw))}


def _tcp(value):
    parts = _seq(value)
    if parts is None or len(parts) != 2:
        return None
    xyz = _arr(parts[0], (3,))
    quat = _arr(parts[1], (4,))
    if xyz is None or quat is None:
        return None
    norm = float(np.linalg.norm(quat))
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    quat = quat / norm
    return {"position_m": [float(v) for v in xyz],
            "quaternion_wxyz": [float(quat[3]), float(quat[0]),
                                float(quat[1]), float(quat[2])]}


def _solve_call(capture):
    args = _seq(capture.get("args")) or []
    kwargs = capture.get("kwargs")
    if not isinstance(kwargs, dict):
        kwargs = {}
    if len(args) < 2 or kwargs.get("include_lift", True) is False:
        return None
    pos = _arr(args[0], (3,))
    quat = _arr(args[1], (4,))
    if pos is None or quat is None:
        return None
    tcp = _tcp((pos, quat))
    if tcp is None:
        return None
    target = _arr(capture.get("observation"), (20,))
    if target is None:
        return tcp, {"outcome": "request_raised", "joint4_m": None}
    return tcp, {"outcome": "solution_found", "joint4_m": float(target[3])}


def _binding(bindings, role):
    item = bindings.get(role) if isinstance(bindings, dict) else None
    if not isinstance(item, dict) or item.get("status") != "available":
        return None
    ctx = item.get("context")
    return ctx if isinstance(ctx, dict) else None


def _arm(capture):
    args = _seq(capture.get("args")) or []
    kwargs = capture.get("kwargs")
    if not isinstance(kwargs, dict):
        kwargs = {}
    value = kwargs.get("arm", args[2] if len(args) > 2 else 0)
    if isinstance(value, bool):
        return 0
    try:
        arm = int(value)
    except (TypeError, ValueError):
        return 0
    return arm if arm in (0, 1) else 0


def prepare_inputs(context):
    capture = context if isinstance(context, dict) else {}
    bindings = capture.get("public_bindings")
    observation = capture.get("observation")
    base = _base_pose(observation)
    tcp = _tcp(observation)
    attempt = None
    if base is None and tcp is None:
        call = _solve_call(capture)
        if call is not None:
            tcp, attempt = call
    if base is None:
        bound = _binding(bindings, "base_state")
        if bound is not None:
            base = _base_pose(bound.get("observation"))
    if tcp is None:
        bound = _binding(bindings, "tcp_target")
        if bound is not None:
            tcp = _tcp(bound.get("observation"))
    if base is None:
        raise InputUnavailable("no public base pose for this capture")
    if tcp is None:
        raise InputUnavailable("no public TCP pinch pose for this capture")
    return {
        "base_pose": base,
        "seat_target": tcp,
        "arm": _arm(capture),
        "permitted_offsets": {
            "forward_m": [-PERMITTED_TRANSLATION_M, PERMITTED_TRANSLATION_M],
            "lateral_m": [-PERMITTED_TRANSLATION_M, PERMITTED_TRANSLATION_M],
            "delta_yaw_rad": [-PERMITTED_YAW_RAD, PERMITTED_YAW_RAD],
        },
        "lift_range_m": list(LIFT_RANGE_M),
        "clearance_requirement_m": None,
        "recorded_seat_attempt": attempt,
    }
