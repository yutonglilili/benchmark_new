import numpy as np

from ours_public_api import InputUnavailable


def _vec(value, size=None):
    try:
        array = np.asarray(value, dtype=float).reshape(-1)
    except (TypeError, ValueError) as exc:
        raise InputUnavailable('public value is not numeric') from exc
    if array.size == 0 or (size is not None and array.size != size):
        raise InputUnavailable('public value has an unexpected shape')
    if not np.isfinite(array).all():
        raise InputUnavailable('public value is not finite')
    return array


def _maybe_vec(value, size=None):
    try:
        return _vec(value, size)
    except InputUnavailable:
        return None


def _entry(context, role):
    bindings = context.get('public_bindings')
    if not isinstance(bindings, dict):
        return None
    entry = bindings.get(role)
    return entry if isinstance(entry, dict) else None


def _bound_context(entry):
    if not isinstance(entry, dict) or entry.get('status') != 'available':
        return None
    bound = entry.get('context')
    return bound if isinstance(bound, dict) else None


def _stale(entry):
    if not isinstance(entry, dict):
        return False
    if entry.get('status') in ('invalidated', 'too_old', 'order_unavailable'):
        return True
    operations = entry.get('invalidating_operations')
    return isinstance(operations, list) and len(operations) > 0


def _anchor_position(context):
    args = context.get('args')
    kwargs = context.get('kwargs')
    kwargs = kwargs if isinstance(kwargs, dict) else {}
    value = None
    if isinstance(args, dict):
        value = args.get('position', args.get('position_m'))
    elif isinstance(args, (list, tuple)) and len(args) >= 1:
        value = args[0]
    if value is None:
        value = kwargs.get('position', kwargs.get('position_m'))
    return _vec(value, 3)


def _anchor_arm(context):
    args = context.get('args')
    kwargs = context.get('kwargs')
    kwargs = kwargs if isinstance(kwargs, dict) else {}
    value = None
    if isinstance(args, dict):
        value = args.get('arm')
    elif isinstance(args, (list, tuple)) and len(args) >= 3:
        value = args[2]
    if value is None:
        value = kwargs.get('arm', 0)
    try:
        arm = int(value)
    except (TypeError, ValueError) as exc:
        raise InputUnavailable('requested arm is not an integer') from exc
    if arm not in (0, 1):
        raise InputUnavailable('requested arm is outside 0/1')
    return arm


def _eef_arm(context):
    args = context.get('args')
    kwargs = context.get('kwargs')
    kwargs = kwargs if isinstance(kwargs, dict) else {}
    value = None
    if isinstance(args, dict):
        value = args.get('arm')
    elif isinstance(args, (list, tuple)) and len(args) >= 1:
        value = args[0]
    if value is None:
        value = kwargs.get('arm', 0)
    try:
        arm = int(value)
    except (TypeError, ValueError):
        return None
    return arm if arm in (0, 1) else None


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable('anchor context is unavailable')
    requested = _anchor_position(context)
    arm = _anchor_arm(context)

    tcp_entry = _entry(context, 'measured_tcp')
    tcp_context = _bound_context(tcp_entry)
    tcp_position = None
    sample_arm = arm
    if tcp_context is not None:
        observation = tcp_context.get('observation')
        if isinstance(observation, (list, tuple)) and len(observation) >= 1:
            tcp_position = _maybe_vec(observation[0], 3)
        measured_arm = _eef_arm(tcp_context)
        sample_arm = measured_arm if measured_arm in (0, 1) else None

    base_entry = _entry(context, 'base_pose')
    base_context = _bound_context(base_entry)
    base_position = None
    if base_context is not None:
        observation = base_context.get('observation')
        if isinstance(observation, (list, tuple)) and len(observation) >= 1:
            base_position = _maybe_vec(observation[0], 3)

    joint_entry = _entry(context, 'lift_state')
    joint_context = _bound_context(joint_entry)
    joint4 = None
    arm_joints = None
    if joint_context is not None:
        joints = _maybe_vec(joint_context.get('observation'), 20)
        if joints is not None:
            joint4 = float(joints[3])
            block_arm = sample_arm if sample_arm in (0, 1) else arm
            start = 4 if block_arm == 0 else 10
            arm_joints = [float(v) for v in joints[start:start + 6]]

    if tcp_position is None:
        validity = 'tcp_pose_unavailable'
    elif sample_arm not in (0, 1) or sample_arm != arm:
        validity = 'arm_mismatch'
    elif _stale(tcp_entry):
        validity = 'tcp_pose_unavailable'
    elif base_position is None or _stale(base_entry):
        validity = 'base_pose_unavailable'
    elif _stale(joint_entry):
        validity = 'lift_changed_between_reads'
    elif joint4 is None:
        validity = 'joint4_unavailable'
    else:
        validity = 'valid'

    sample = {
        'arm': int(sample_arm) if sample_arm in (0, 1) else None,
        'tcp_position_m': None if tcp_position is None else [float(v) for v in tcp_position],
        'base_position_m': None if base_position is None else [float(v) for v in base_position],
        'joint4_m': joint4,
        'arm_joints_rad': arm_joints,
        'validity': validity,
    }
    return {
        'arm': int(arm),
        'requested_seat_position_m': [float(v) for v in requested],
        'calibration_samples': [sample],
        'joint4_travel_range_m': [0.0, 0.46],
    }
