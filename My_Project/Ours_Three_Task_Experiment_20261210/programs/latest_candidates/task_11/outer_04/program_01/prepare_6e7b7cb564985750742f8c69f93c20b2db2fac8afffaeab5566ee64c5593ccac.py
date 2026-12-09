"""Public-context extraction for the sparse knob-front contact-ladder problem.

The preparer only translates one decoded public get_object_pose context into the
declared input_schema dictionary.  It never implements a candidate ladder and
never invents geometry: a missing or non-finite public field is reported through
InputUnavailable.

The declared applicability is a *sparse* measured knob front, so this extractor
deliberately keeps small clouds.  The previous version discarded every real
knob capture (fewer than 60 points or an OBB side shorter than 0.10 m); the
measured drawer-knob capture of this task has about 5-11 points with a 0.022 m
OBB, so a dense-panel gate would exclude exactly the evidence the capability
must serve.  No extent or point-count threshold is applied here: a capture with
fewer than three points is still a legal public capture, and there the honest
tool output is an abstention, which the critic classifies as
expected_rejection rather than silently dropping the case.
"""
import numpy as np

try:  # published helper module on the authoring path
    from ours_public_api import InputUnavailable
except ImportError:  # pragma: no cover - fallback keeps the same semantics
    class InputUnavailable(ValueError):
        pass


def _array(value, shape):
    raw = np.asarray(value)
    if raw.dtype.kind not in "biuf":
        raise InputUnavailable("public field is not a real numeric array")
    array = np.array(raw, dtype=float, copy=True)
    if shape is not None and array.shape != tuple(shape):
        raise InputUnavailable("public field has unexpected shape " + str(array.shape))
    if not np.isfinite(array).all():
        raise InputUnavailable("public field contains non-finite values")
    return array


def _observation(context):
    if not isinstance(context, dict):
        raise InputUnavailable("anchor context is not an object")
    observation = context.get("observation")
    if isinstance(observation, dict):
        observation = list(observation.values())
    if not isinstance(observation, (list, tuple)) or len(observation) < 4:
        raise InputUnavailable("get_object_pose observation tuple is missing")
    points = None
    for item in observation:
        candidate = np.asarray(item)
        if candidate.dtype.kind in "biuf" and candidate.ndim == 2 and candidate.shape[1] == 3:
            points = candidate
            break
    if points is None:
        raise InputUnavailable("no (N,3) segmented point cloud in the anchor context")
    return observation, points


def prepare_inputs(context):
    observation, points = _observation(context)
    position = _array(observation[0], (3,))
    quaternion_wxyz = _array(observation[1], (4,))
    extent = _array(observation[2], (3,))
    points = _array(points, None)
    if points.shape[0] < 1:
        raise InputUnavailable("segmented surface has no measured point")
    if float(np.linalg.norm(quaternion_wxyz)) == 0.0:
        raise InputUnavailable("public OBB quaternion is zero")
    target_entity = context.get("target_entity")
    input_camera = context.get("input_camera")
    input_frame = context.get("input_frame")
    if not isinstance(target_entity, str) or not target_entity.strip():
        raise InputUnavailable("public target entity metadata is missing")
    if not isinstance(input_camera, str) or not input_camera.strip():
        raise InputUnavailable("public capture camera metadata is missing")
    if type(input_frame) is not int:
        raise InputUnavailable("public capture frame index is missing")
    return {
        "points_world": points.astype("float64"),
        "obb_center_world": position,
        "obb_quaternion_wxyz": quaternion_wxyz,
        "obb_extent_m": extent,
        "target_entity": target_entity,
        "input_camera": input_camera,
        "input_frame": input_frame,
    }
