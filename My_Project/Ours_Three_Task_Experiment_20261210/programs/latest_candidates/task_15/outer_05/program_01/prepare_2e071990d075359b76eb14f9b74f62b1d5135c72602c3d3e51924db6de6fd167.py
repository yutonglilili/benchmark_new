"""Extract the public decision-point inputs of lift2.decide_grasp_retry.

One decoded anchor public context is the recorded lift2.grasp_object call of one
failed grasp attempt on the task target. Its arguments carry the attempted TCP
pregrasp/grasp pose pair in the lift2_tcp world frame (metres, XYZW quaternions)
and the object label; its observation carries success, failure_code,
failure_phase, pregrasp_reached, grasp_reached, contact_at_grasp and
object_retained. Nothing else is used and no candidate algorithm is implemented
here: successful attempts, raised calls, a missing or empty failure code and
mis-shaped or non-finite geometry are reported through InputUnavailable and are
reported as preparation exclusions instead of being replaced by a default.
"""
import base64
import io

import numpy as np

try:  # published module, inputs/ is on PYTHONPATH
    from ours_public_api import InputUnavailable
except ImportError:  # pragma: no cover - package-relative resolution
    from inputs.ours_public_api import InputUnavailable

TARGET_LABELS = frozenset(("orange cup", "cup"))
MIN_ORIENTATION_CHANGE_DEG = 10.0
MIN_POSITION_CHANGE_M = 0.010
MAX_CONE_ANGLE_DEG = 60.0
STANDOFF_MIN_M = 0.03
STANDOFF_MAX_M = 0.18
BOOLEAN_FACTS = ("pregrasp_reached", "grasp_reached", "contact_at_grasp", "object_retained")


def _decode(value):
    """Tolerant public-value decode: replay codec, canonical projection or plain."""
    if isinstance(value, dict):
        kind = value.get("__ours_type__")
        if kind == "ndarray":
            return np.load(io.BytesIO(base64.b64decode(value["npy"], validate=True)), allow_pickle=False)
        if kind in ("list", "tuple"):
            return [_decode(item) for item in value["items"]]
        if kind == "dict":
            return {key: _decode(item) for key, item in value["items"].items()}
        if kind in ("pointcloud", "oriented_box"):
            return {key: _decode(item) for key, item in value.items() if key != "__ours_type__"}
        if kind == "float":
            return float(value["value"])
        if value.get("__ours_array__"):
            rows = [_decode(item) for item in value["items"]]
            return np.asarray(rows, dtype=float).reshape(tuple(int(d) for d in value["shape"]))
        return {key: _decode(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_decode(item) for item in value]
    return value


def _array(value):
    value = _decode(value)
    if isinstance(value, np.ndarray):
        array = np.array(value, dtype=float, copy=True)
    else:
        try:
            array = np.asarray(value, dtype=float)
        except (TypeError, ValueError):
            return None
    return array if array.dtype.kind == "f" else None


def _field(context, name, default=None):
    if isinstance(context, dict):
        return context.get(name, default)
    return getattr(context, name, default)


def _pose(value, what):
    """Decode one recorded (position(3), quaternion_xyzw(4)) TCP pose pair."""
    value = _decode(value)
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise InputUnavailable("recorded %s pose is not a (position, quaternion) pair" % (what,))
    position, quaternion = _array(value[0]), _array(value[1])
    if position is None or position.shape != (3,):
        raise InputUnavailable("recorded %s position is not a finite (3,) world point" % (what,))
    if quaternion is None or quaternion.shape != (4,):
        raise InputUnavailable("recorded %s orientation is not a finite (4,) XYZW quaternion" % (what,))
    if not (np.isfinite(position).all() and np.isfinite(quaternion).all()):
        raise InputUnavailable("recorded %s pose contains non-finite geometry" % (what,))
    if float(np.linalg.norm(quaternion)) <= 0.0:
        raise InputUnavailable("recorded %s orientation is a zero quaternion" % (what,))
    return [float(x) for x in position], [float(x) for x in quaternion]


def prepare_inputs(context):
    operation = _field(context, "operation")
    if operation is not None and operation != "grasp_object":
        raise InputUnavailable("anchor context is %r, not the recorded grasp attempt" % (operation,))
    args = _decode(_field(context, "args"))
    if not isinstance(args, (list, tuple)) or len(args) < 3:
        raise InputUnavailable("anchor context carries no recorded grasp_object argument list")
    pregrasp_position, _pregrasp_quaternion = _pose(args[0], "pregrasp")
    grasp_position, grasp_quaternion = _pose(args[1], "grasp")
    label = args[2] if isinstance(args[2], str) else None
    observation = _decode(_field(context, "observation"))
    if not isinstance(observation, dict):
        raise InputUnavailable("anchor context carries no recorded grasp_object observation")
    if label is None or label.strip().lower() not in TARGET_LABELS:
        fallback = observation.get("object_name")
        if not isinstance(fallback, str) or fallback.strip().lower() not in TARGET_LABELS:
            raise InputUnavailable("anchor context observes %r, not the task target" % (label,))
        label = fallback
    if observation.get("error") or observation.get("exception_type"):
        raise InputUnavailable("recorded grasp call raised instead of returning a decision record")
    if observation.get("success") is not False:
        raise InputUnavailable("recorded grasp attempt did not fail; no corrective retry decision exists")
    failure_code = observation.get("failure_code")
    failure_phase = observation.get("failure_phase")
    if not isinstance(failure_code, str) or not failure_code.strip():
        raise InputUnavailable("failed grasp record carries no failure_code")
    if not isinstance(failure_phase, str) or not failure_phase.strip():
        raise InputUnavailable("failed grasp record carries no failure_phase")
    facts = {}
    for name in BOOLEAN_FACTS:
        value = observation.get(name)
        if type(value) is not bool:
            raise InputUnavailable("failed grasp record carries no boolean public fact: " + name)
        facts[name] = value
    return {
        "failed_grasp_position": grasp_position,
        "failed_grasp_quaternion_xyzw": grasp_quaternion,
        "failed_pregrasp_position": pregrasp_position,
        "failure_code": failure_code.strip(),
        "failure_phase": failure_phase.strip(),
        "pregrasp_reached": facts["pregrasp_reached"],
        "grasp_reached": facts["grasp_reached"],
        "contact_at_grasp": facts["contact_at_grasp"],
        "object_retained": facts["object_retained"],
        "target_label": label.strip(),
        "min_orientation_change_deg": MIN_ORIENTATION_CHANGE_DEG,
        "min_position_change_m": MIN_POSITION_CHANGE_M,
        "max_cone_angle_deg": MAX_CONE_ANGLE_DEG,
        "standoff_min_m": STANDOFF_MIN_M,
        "standoff_max_m": STANDOFF_MAX_M,
    }
