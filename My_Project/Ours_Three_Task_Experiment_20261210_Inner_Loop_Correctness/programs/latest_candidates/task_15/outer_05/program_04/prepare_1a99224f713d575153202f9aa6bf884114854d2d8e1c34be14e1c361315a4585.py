"""Extract the public grasp-candidate ranking input from one recorded anchor capture.

Anchor: a sample_grasp_pose capture for the orange cup (public candidate lists).
Optional binding: the nearest earlier get_object_pose('orange cup') capture of the
same execution, whose observation[3] is the observed world-frame surface cloud.
"""
import numpy as np

try:
    from ours_public_api import InputUnavailable
except ImportError:  # pragma: no cover - package import path
    from ..ours_public_api import InputUnavailable


def _finite_array(value, shape, label):
    try:
        array = np.asarray(value, dtype=float)
    except (TypeError, ValueError) as exc:
        raise InputUnavailable(label + " is not a numeric array") from exc
    if array.shape != shape:
        raise InputUnavailable(label + " has shape " + str(array.shape) + ", expected " + str(shape))
    if not np.isfinite(array).all():
        raise InputUnavailable(label + " contains non-finite values")
    return np.array(array, dtype=float, copy=True)


def _pairs(rows, label):
    positions, quaternions = [], []
    for index, row in enumerate(rows):
        if not isinstance(row, (list, tuple)) or len(row) != 2:
            raise InputUnavailable(label + " entry " + str(index) + " is not a (position, quaternion) pair")
        positions.append(_finite_array(row[0], (3,), label + " position"))
        quaternions.append(_finite_array(row[1], (4,), label + " quaternion"))
    if not positions:
        return np.zeros((0, 3), dtype=float), np.zeros((0, 4), dtype=float)
    return np.stack(positions), np.stack(quaternions)


def _cloud(context):
    bindings = context.get("public_bindings")
    binding = bindings.get("cup_cloud") if isinstance(bindings, dict) else None
    if not isinstance(binding, dict) or binding.get("status") != "available":
        return np.zeros((0, 3), dtype=float)
    bound = binding.get("context")
    if not isinstance(bound, dict):
        return np.zeros((0, 3), dtype=float)
    if bound.get("operation") != "get_object_pose":
        raise InputUnavailable("bound cup_cloud capture is not a get_object_pose capture")
    labels = [bound.get("target_entity")] + list(bound.get("args") or [])
    names = [str(item).lower() for item in labels if isinstance(item, str)]
    if not any("cup" in name or "mug" in name for name in names):
        raise InputUnavailable("bound cup_cloud capture is not an observation of the target cup")
    observation = bound.get("observation")
    points = observation[3] if isinstance(observation, (list, tuple)) and len(observation) == 5 else None
    if points is None:
        return np.zeros((0, 3), dtype=float)
    cloud = _finite_array(points, (len(points), 3), "observed cup cloud")
    return cloud


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("anchor context is not a decoded public context")
    observation = context.get("observation")
    if observation is None:
        pregrasp_rows, grasp_rows = [], []
    elif not isinstance(observation, (list, tuple)) or len(observation) != 2:
        raise InputUnavailable("anchor capture is not a sample_grasp_pose (pregrasp, grasp) return")
    else:
        pregrasp_rows, grasp_rows = observation
        pregrasp_rows = [] if pregrasp_rows is None else list(pregrasp_rows)
        grasp_rows = [] if grasp_rows is None else list(grasp_rows)
    if len(pregrasp_rows) != len(grasp_rows):
        raise InputUnavailable("returned pregrasp and grasp candidate lists are not aligned")
    pregrasp_positions, pregrasp_quaternions = _pairs(pregrasp_rows, "pregrasp candidate")
    grasp_positions, grasp_quaternions = _pairs(grasp_rows, "grasp candidate")
    args = list(context.get("args") or [])
    object_name = str(args[0]) if args and str(args[0]).strip() else "orange cup"
    return dict(object_name=object_name,
                pregrasp_positions=pregrasp_positions,
                pregrasp_quaternions_xyzw=pregrasp_quaternions,
                grasp_positions=grasp_positions,
                grasp_quaternions_xyzw=grasp_quaternions,
                observed_cloud=_cloud(context))
