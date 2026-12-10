"""Decode one recorded lift2.sample_grasp_pose context into the frozen input table.

The public context is already decoded: args/kwargs are the recorded call
arguments and observation is the returned (pregrasp_candidates, grasp_candidates)
pair of world-frame Lift2 TCP (position, quaternion_xyzw) pairs. Nothing is
re-localized, resampled or repaired here; only the recorded values are copied.
"""
import numpy as np

try:  # published public signal, shared with the Host
    from ours_public_api import InputUnavailable
except ImportError:  # offline copy so the preparer stays importable on its own
    class InputUnavailable(ValueError):
        pass

OPERATION = "sample_grasp_pose"
DEFAULT_STANDOFF_M = 0.06
DEFAULT_TOP_K = 3


def _argument(context, name, position, default):
    kwargs = context.get("kwargs") or {}
    if name in kwargs:
        return kwargs[name]
    args = context.get("args") or []
    if len(args) > position:
        return args[position]
    return default


def _finite_vector(value, size, label):
    try:
        array = np.asarray(value)
    except (TypeError, ValueError) as exc:
        raise InputUnavailable(label + " is not a numerical vector") from exc
    if array.dtype.kind not in "biuf" or array.shape != (size,):
        raise InputUnavailable(label + " does not have shape (" + str(size) + ",)")
    array = np.array(array, dtype=float, copy=True)
    if not np.isfinite(array).all():
        raise InputUnavailable(label + " contains a non-finite value")
    return array


def _pairs(observation):
    """Aligned recorded (pregrasp, grasp) pairs; empty when the tool returned (None, None)."""
    if observation is None:
        return [], "sample_grasp_pose returned (None, None): no candidate pose was produced"
    if not isinstance(observation, (list, tuple)) or len(observation) != 2:
        raise InputUnavailable("sample_grasp_pose observation is not the (pregrasp, grasp) pair")
    pregrasp, grasp = observation
    if pregrasp is None or grasp is None:
        return [], "sample_grasp_pose returned (None, None): no candidate pose was produced"
    if not isinstance(pregrasp, (list, tuple)) or not isinstance(grasp, (list, tuple)):
        raise InputUnavailable("sample_grasp_pose candidate lists are not sequences")
    count = min(len(pregrasp), len(grasp))
    pairs = []
    for index in range(count):
        pre, gra = pregrasp[index], grasp[index]
        if not isinstance(pre, (list, tuple)) or not isinstance(gra, (list, tuple)) \
                or len(pre) != 2 or len(gra) != 2:
            raise InputUnavailable("candidate " + str(index) + " is not a (position, quaternion) pair")
        pairs.append(dict(
            index=index,
            pregrasp_position_world=_finite_vector(pre[0], 3, "candidate " + str(index) + " pregrasp position").tolist(),
            pregrasp_quaternion_xyzw=_finite_vector(pre[1], 4, "candidate " + str(index) + " pregrasp quaternion").tolist(),
            grasp_position_world=_finite_vector(gra[0], 3, "candidate " + str(index) + " grasp position").tolist(),
            grasp_quaternion_xyzw=_finite_vector(gra[1], 4, "candidate " + str(index) + " grasp quaternion").tolist(),
        ))
    return pairs, None


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("public context must be an object")
    if context.get("operation") != OPERATION:
        raise InputUnavailable("context is not a recorded " + OPERATION + " call")
    object_name = _argument(context, "object_name", 0, None)
    if not isinstance(object_name, str) or not object_name.strip():
        raise InputUnavailable("recorded object_name is missing")
    standoff = _argument(context, "pregrasp_distance_m", 1, DEFAULT_STANDOFF_M)
    try:
        standoff = float(standoff)
    except (TypeError, ValueError) as exc:
        raise InputUnavailable("recorded pregrasp_distance_m is not numeric") from exc
    if not np.isfinite(standoff) or standoff <= 0:
        raise InputUnavailable("recorded pregrasp_distance_m is not a positive finite length")
    top_k = _argument(context, "graspnet_top_k", 2, None)
    if top_k is None:
        top_k = DEFAULT_TOP_K
    if isinstance(top_k, bool) or not isinstance(top_k, (int, np.integer)):
        raise InputUnavailable("recorded graspnet_top_k is not an integer")
    top_k = int(top_k)
    if top_k < 1:
        raise InputUnavailable("recorded graspnet_top_k is below one")
    candidates, _ = _pairs(context.get("observation"))
    return dict(object_name=object_name, standoff_m=standoff,
                requested_top_k=top_k, candidates=candidates)
