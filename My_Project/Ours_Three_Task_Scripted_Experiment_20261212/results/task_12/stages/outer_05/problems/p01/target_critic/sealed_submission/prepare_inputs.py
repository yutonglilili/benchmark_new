from ours_public_api import InputUnavailable
import numpy as np


def _parts(obs):
    if isinstance(obs, dict):
        if 'points' in obs:
            return True, obs.get('points')
        if 'position' in obs:
            return True, None
        inner = obs.get('observation')
        if isinstance(inner, (dict, list, tuple)):
            return _parts(inner)
        return False, None
    if isinstance(obs, (list, tuple)) and len(obs) == 5:
        return True, obs[3]
    return False, None


def _rows(value):
    if value is None:
        return []
    try:
        arr = np.asarray(value, dtype=float)
    except Exception:
        return []
    if arr.size == 0:
        return []
    if arr.ndim == 1:
        if arr.size % 3 != 0:
            return []
        arr = arr.reshape((-1, 3))
    if arr.ndim != 2 or arr.shape[1] != 3:
        return []
    arr = arr[np.isfinite(arr).all(axis=1)]
    if arr.shape[0] == 0:
        return []
    return [[float(row[0]), float(row[1]), float(row[2])] for row in arr]


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable('public anchor context is not a mapping')
    obs = context.get('observation')
    if obs is None:
        raise InputUnavailable('anchor get_object_pose return is unavailable')
    known, points = _parts(obs)
    if not known:
        raise InputUnavailable('anchor get_object_pose return not recognised')
    # An empty list is the real no-detection observation and is answered in-band
    # (decision='reject', reject_reason='no_detection'), never refused here.
    # The public API publishes no point resolution, arc or radius limits, so the
    # caller's own nulls are preserved instead of being invented.
    return {'handle_points_m': _rows(points),
            'point_resolution_m': None,
            'min_bar_radius_m': None,
            'max_bar_radius_m': None,
            'min_arc_coverage_rad': None}
