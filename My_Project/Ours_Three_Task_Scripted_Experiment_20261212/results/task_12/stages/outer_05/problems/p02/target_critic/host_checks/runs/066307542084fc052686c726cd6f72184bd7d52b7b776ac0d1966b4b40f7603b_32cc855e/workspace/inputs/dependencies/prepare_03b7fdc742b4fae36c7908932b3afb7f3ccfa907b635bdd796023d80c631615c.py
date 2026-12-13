from ours_public_api import InputUnavailable
import numpy as np

def _vec3(v):
    if v is None:
        return None
    try:
        a = np.asarray(v, dtype=float).reshape(-1)
    except Exception:
        return None
    if a.shape != (3,) or not bool(np.isfinite(a).all()):
        return None
    return [float(a[0]), float(a[1]), float(a[2])]

def _cloud(v, cap):
    if isinstance(v, dict):
        v = v.get('points')
    if v is None:
        return None
    try:
        a = np.asarray(v, dtype=float)
    except Exception:
        return None
    if a.ndim != 2 or a.shape[1] != 3:
        return None
    a = a[np.isfinite(a).all(axis=1)]
    if a.shape[0] == 0:
        return None
    if cap and a.shape[0] > cap:
        idx = np.unique(np.linspace(0, a.shape[0] - 1, cap).astype(int))
        a = a[idx]
    return [[float(r[0]), float(r[1]), float(r[2])] for r in a]

def _parts(obs):
    if isinstance(obs, dict):
        if 'points' in obs or 'position' in obs:
            return True, _vec3(obs.get('position')), obs.get('points')
        inner = obs.get('observation')
        if isinstance(inner, (dict, list, tuple)):
            return _parts(inner)
        return False, None, None
    if isinstance(obs, (list, tuple)) and len(obs) == 5:
        return True, _vec3(obs[0]), obs[3]
    return False, None, None

def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable('public anchor context is not a mapping')
    obs = context.get('observation')
    if obs is None:
        raise InputUnavailable('anchor get_object_pose return is unavailable')
    known, centre, handle = _parts(obs)
    if not known:
        raise InputUnavailable('anchor get_object_pose return not recognised')
    door = None
    gap = None
    b = context.get('public_bindings')
    bound = b.get('door_panel') if isinstance(b, dict) else None
    if isinstance(bound, dict):
        raw = bound.get('public_call_gap')
        try:
            gap = None if raw is None else int(raw)
        except Exception:
            gap = None
        if bound.get('status') == 'available':
            inner = bound.get('context')
            if isinstance(inner, dict):
                ok, _c, door_raw = _parts(inner.get('observation'))
                if ok:
                    door = door_raw
    return {
        'handle_points_m': _cloud(handle, 400),
        'door_points_m': _cloud(door, 600),
        'observed_obb_center_m': centre,
        'door_call_gap': gap,
        'door_capture_time_s': None,
        'handle_capture_time_s': None,
        'required_clearance_m': 0.006,
        'point_sigma_m': None,
        'plane_sigma_m': None,
    }
