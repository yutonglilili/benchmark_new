"""Extract one saved public 20D Lift2 joint-state sample into the p02 contract."""
import numpy as np

try:
    from ours_public_api import InputUnavailable
except Exception:  # pragma: no cover - Host provides the published signal
    class InputUnavailable(ValueError):
        pass


def prepare_inputs(context):
    """Decoded public get_current_joint_positions context -> input_schema dictionary."""
    if not isinstance(context, dict):
        raise InputUnavailable("context is not a decoded observation record")
    observation = context.get("observation")
    joints = None
    if isinstance(observation, (tuple, list)) and len(observation) == 1:
        joints = observation[0]
    elif isinstance(observation, (tuple, list)) and len(observation) > 1:
        joints = observation[0]
    elif isinstance(observation, dict):
        joints = observation.get("joints", observation.get("observation"))
    elif observation is not None:
        joints = observation
    if joints is None:
        raise InputUnavailable("recorded observation carries no joint vector")
    vector = np.asarray(joints, dtype=np.float64).reshape(-1)
    if vector.size == 0:
        raise InputUnavailable("joint vector is empty")
    if not np.all(np.isfinite(vector)):
        raise InputUnavailable("joint vector contains non-finite entries")
    if vector.size != 20:
        raise InputUnavailable("joint vector is not the complete 20D Lift2 state")
    return {
        "operation": str(context.get("operation") or "get_current_joint_positions"),
        "joint_positions": np.ascontiguousarray(vector, dtype=np.float64),
        "joint_count": int(vector.size),
    }
