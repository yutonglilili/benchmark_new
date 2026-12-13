from ours_public_api import InputUnavailable
import numpy as np


def _cloud(v):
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
    return a.tolist() if a.shape[0] else None


def prepare_inputs(context):
    obs = context.get('observation')
    if isinstance(obs, dict):
        pos, pts = obs.get('position'), obs.get('points')
    elif isinstance(obs, (list, tuple)) and len(obs) == 5:
        pos, pts = obs[0], obs[3]
    else:
        raise InputUnavailable('anchor get_object_pose return not recognised')
    centre = None
    if pos is not None:
        try:
            c = np.asarray(pos, dtype=float).reshape(-1)
        except Exception:
            c = None
        if c is not None and c.shape == (3,) and bool(np.isfinite(c).all()):
            centre = c.tolist()
    door = None
    b = (context.get('public_bindings') or {}).get('door_panel') or {}
    if b.get('status') == 'available':
        door = _cloud((b.get('context') or {}).get('observation'))
    return {'handle_points_m': _cloud(pts), 'observed_obb_center_m': centre, 'door_points_m': door}
