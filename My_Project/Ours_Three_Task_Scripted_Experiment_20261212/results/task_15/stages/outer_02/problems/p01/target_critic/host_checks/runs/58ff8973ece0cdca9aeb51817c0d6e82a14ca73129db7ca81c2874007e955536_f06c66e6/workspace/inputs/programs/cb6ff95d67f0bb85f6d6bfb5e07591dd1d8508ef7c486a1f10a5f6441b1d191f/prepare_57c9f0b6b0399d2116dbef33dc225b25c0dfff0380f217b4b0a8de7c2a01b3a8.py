import numpy as np
from ours_public_api import InputUnavailable


def _arr(value, shape):
    try:
        a = np.asarray(value, dtype=float)
    except Exception:
        return None
    if a.shape != shape:
        return None
    if not np.all(np.isfinite(a)):
        return None
    return a


def _obs(binding):
    if not isinstance(binding, dict):
        return None
    ctx = binding.get('context')
    if isinstance(ctx, dict):
        return ctx.get('observation')
    return None


def _pair_lists(value):
    if not isinstance(value, (list, tuple)) or len(value) < 2:
        return None
    first = value[0]
    second = value[1]
    if not isinstance(first, (list, tuple)) or not isinstance(second, (list, tuple)):
        return None
    if len(first) == 0 or len(second) == 0:
        return None
    return first, second


def _candidate(item):
    out = {'pregrasp_position': None,
           'pregrasp_quaternion_xyzw': None,
           'grasp_position': None,
           'grasp_quaternion_xyzw': None,
           'ik_probe': None}
    try:
        pregrasp = item[0]
        grasp = item[1]
        pp = _arr(pregrasp[0], (3,))
        pq = _arr(pregrasp[1], (4,))
        gp = _arr(grasp[0], (3,))
        gq = _arr(grasp[1], (4,))
    except Exception:
        return out
    if pp is not None:
        out['pregrasp_position'] = [float(v) for v in pp]
    if pq is not None and float(np.linalg.norm(pq)) > 1e-6:
        out['pregrasp_quaternion_xyzw'] = [float(v) for v in pq]
    if gp is not None:
        out['grasp_position'] = [float(v) for v in gp]
    if gq is not None and float(np.linalg.norm(gq)) > 1e-6:
        out['grasp_quaternion_xyzw'] = [float(v) for v in gq]
    return out


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable('public context unavailable')
    bindings = context.get('public_bindings')
    if not isinstance(bindings, dict):
        bindings = {}
    lists = _pair_lists(_obs(bindings.get('candidates')))
    if lists is None:
        lists = _pair_lists(context.get('observation'))
    if lists is None:
        raise InputUnavailable('no aligned pregrasp/grasp candidate lists in the public context')
    pregrasp_list, grasp_list = lists
    count = min(len(pregrasp_list), len(grasp_list))
    if count <= 0:
        raise InputUnavailable('aligned candidate lists are empty')
    candidates = [_candidate([pregrasp_list[i], grasp_list[i]]) for i in range(count)]

    points = None
    extent = None
    obj = _obs(bindings.get('object'))
    if isinstance(obj, (list, tuple)) and len(obj) >= 4:
        ext = _arr(obj[2], (3,))
        if ext is not None:
            extent = [float(v) for v in ext]
        raw = obj[3]
        if raw is not None:
            try:
                pts = np.asarray(raw, dtype=float)
            except Exception:
                pts = None
            if pts is not None and pts.ndim == 2 and pts.shape[1] >= 3:
                pts = pts[:, :3]
                pts = pts[np.all(np.isfinite(pts), axis=1)]
                if pts.shape[0] >= 3:
                    points = [[float(v) for v in row] for row in pts]

    joints = None
    raw_joints = _obs(bindings.get('joints'))
    if raw_joints is not None:
        try:
            j = np.asarray(raw_joints, dtype=float).reshape(-1)
        except Exception:
            j = None
        if j is not None and j.size >= 20 and bool(np.all(np.isfinite(j[:20]))):
            joints = [float(v) for v in j[:20]]

    gaps = []
    for candidate in candidates:
        if candidate['pregrasp_position'] is not None and candidate['grasp_position'] is not None:
            pp = np.asarray(candidate['pregrasp_position'], dtype=float)
            gp = np.asarray(candidate['grasp_position'], dtype=float)
            gaps.append(float(np.linalg.norm(pp - gp)))
    if not gaps:
        raise InputUnavailable('no finite pregrasp/grasp pair was observed')

    return {'candidates': candidates,
            'object_points': points,
            'object_extent_m': extent,
            'joint_positions': joints,
            'approach_offset_m': float(np.median(np.asarray(gaps, dtype=float)))}
