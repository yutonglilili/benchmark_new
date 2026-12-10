"""Extract one saved public Lift2 joint sample into the p02 input contract.

The recorded context is a decoded ``lift2.get_current_joint_positions`` call: the
tool return is one 20D articulation vector in the published joint_order.  The
entries are copied as recorded; nothing is re-ordered, clamped or invented, and a
vector that is not exactly 20 finite numbers is reported as unavailable evidence
rather than being padded with defaults.
"""
import numpy as np

try:
    from ours_public_api import InputUnavailable
except Exception:  # pragma: no cover - Host provides the published signal
    class InputUnavailable(ValueError):
        pass

_EXPECTED = 20


def _array(value):
    """Recorded joint vector in any transport form -> (N,) float64 or None."""
    if value is None:
        return None
    if isinstance(value, dict):
        if value.get("__ours_array__") or value.get("__ours_type__") == "ndarray":
            value = value.get("items") if "items" in value else value.get("tolist")
        else:
            return None
    if value is None:
        return None
    try:
        array = np.asarray(value, dtype=np.float64).reshape(-1)
    except (TypeError, ValueError):
        return None
    return array


def _step(context):
    stamp = context.get("capture_stamp")
    if isinstance(stamp, dict):
        try:
            return int(stamp.get("episode_step"))
        except (TypeError, ValueError):
            return -1
    return -1


def prepare_inputs(context):
    """Decoded public get_current_joint_positions context -> input_schema dict."""
    if not isinstance(context, dict):
        raise InputUnavailable("context is not a decoded joint-state record")
    operation = context.get("operation") or "get_current_joint_positions"
    if str(operation) != "get_current_joint_positions":
        raise InputUnavailable("recorded operation is not get_current_joint_positions")
    observation = context.get("observation")
    if isinstance(observation, dict) and "observation" in observation:
        observation = observation["observation"]
    vector = _array(observation)
    if vector is None or vector.size != _EXPECTED or not bool(np.all(np.isfinite(vector))):
        raise InputUnavailable("recorded joint vector is not exactly 20 finite entries")
    finite = int(np.count_nonzero(np.isfinite(vector)))
    if finite != _EXPECTED:
        raise InputUnavailable("recorded joint vector carries non-finite entries")
    return {
        "operation": "get_current_joint_positions",
        "joint_count": finite,
        "joint_positions": np.ascontiguousarray(vector, dtype=np.float64),
        "capture_step": _step(context),
    }
