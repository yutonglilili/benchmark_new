"""Extract one recorded sample_grasp_pose candidate call.

Pure extraction/validation of already-recorded public values: the aligned
pregrasp/grasp candidate lists that the recorded Lift2 call returned, plus the
declared admissibility bounds. No candidate algorithm, no fabricated capture and
no private reference is used here.
"""
import numpy as np

try:
    from ours_public_api import InputUnavailable
except Exception:  # pragma: no cover - published module is normally importable
    class InputUnavailable(ValueError):
        pass

CUP_HINT = "cup"
TCP_REFERENCE = "lift2_tcp:gripper_center;+X approach;world"
APPROACH_DOWN_COMPONENT_MAX = -0.5
STANDOFF_MIN_M = 0.03
STANDOFF_MAX_M = 0.18
PREGRASP_CLEARANCE_MIN_M = 0.02
QUATERNION_NORM_TOLERANCE = 0.05
MIN_CANDIDATES = 2


def _vector(value, size):
    array = np.asarray(value, dtype=float)
    if array.shape != (size,) or not np.isfinite(array).all():
        raise InputUnavailable("recorded vector is not %d finite numbers" % size)
    return [float(x) for x in array]


def _pose(value):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise InputUnavailable("recorded candidate is not a (position, quaternion) pair")
    return _vector(value[0], 3), _vector(value[1], 4)


def _label(context):
    entity = context.get("target_entity")
    if isinstance(entity, str) and entity.strip():
        return entity
    args = context.get("args")
    if isinstance(args, (list, tuple)) and args and isinstance(args[0], str) and args[0].strip():
        return args[0]
    return None


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("context is not a decoded mapping")
    if context.get("operation") != "sample_grasp_pose":
        raise InputUnavailable("context is not a recorded sample_grasp_pose call")
    label = _label(context)
    if label is None:
        raise InputUnavailable("recorded call carries no object name")
    if CUP_HINT not in label.lower():
        raise InputUnavailable("recorded object name is not the orange cup: %r" % (label,))
    observation = context.get("observation")
    if not isinstance(observation, (list, tuple)) or len(observation) < 2:
        raise InputUnavailable("recorded observation is not the (pregrasp, grasp) candidate pair")
    pregrasp_raw, grasp_raw = observation[0], observation[1]
    if pregrasp_raw is None or grasp_raw is None:
        raise InputUnavailable("recorded low-score detection returned no candidate lists")
    if not isinstance(pregrasp_raw, (list, tuple)) or not isinstance(grasp_raw, (list, tuple)):
        raise InputUnavailable("recorded candidate lists are not sequences")
    count = min(len(pregrasp_raw), len(grasp_raw))
    if count < MIN_CANDIDATES:
        raise InputUnavailable("recorded call returned fewer than %d aligned candidates" % MIN_CANDIDATES)
    candidates = []
    for index in range(count):
        pregrasp_position, pregrasp_quaternion = _pose(pregrasp_raw[index])
        grasp_position, grasp_quaternion = _pose(grasp_raw[index])
        candidates.append({
            "pregrasp_position_world": pregrasp_position,
            "pregrasp_quaternion_xyzw": pregrasp_quaternion,
            "grasp_position_world": grasp_position,
            "grasp_quaternion_xyzw": grasp_quaternion,
        })
    return {
        "object_name": str(label),
        "tcp_reference": TCP_REFERENCE,
        "candidates": candidates,
        "approach_down_component_max": APPROACH_DOWN_COMPONENT_MAX,
        "standoff_min_m": STANDOFF_MIN_M,
        "standoff_max_m": STANDOFF_MAX_M,
        "pregrasp_clearance_min_m": PREGRASP_CLEARANCE_MIN_M,
        "quaternion_norm_tolerance": QUATERNION_NORM_TOLERANCE,
    }
