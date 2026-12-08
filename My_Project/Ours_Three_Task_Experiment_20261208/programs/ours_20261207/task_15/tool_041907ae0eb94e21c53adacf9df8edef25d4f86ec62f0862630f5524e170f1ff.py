"""Array-vectorised screen of one recorded sample_grasp_pose candidate pair list.

Same frozen rule as the scalar variant, evaluated as whole-array algebra:
positions are stacked into (n, 3) float64 matrices, the approach direction is the
row-wise unit delta, and the tilt is the row-wise arccos of the clamped world
down-component of that direction.  Quaternion norms are row norms over the four
recorded XYZW components (the recorded quaternions are never normalised in
place).  Viability is a boolean mask over the declared inclusive bounds, and the
selected index is the first True entry of the mask restricted to the
minimum-tilt tie window.
"""

import numpy as np

GAP_MIN_M = 0.03
GAP_MAX_M = 0.18
TILT_MAX_DEG = 45.0
TILT_TIE_TOL_DEG = 1e-6
QUAT_NORM_TOL = 1e-3


def _stack(entries, width):
    """(len(entries), width) float64 matrix from recorded dicts or pairs."""
    rows = []
    for entry in entries:
        if isinstance(entry, dict):
            raw = entry["position"] if width == 3 else entry["quaternion_xyzw"]
        elif isinstance(entry, (tuple, list)) and len(entry) == 2 and not np.isscalar(entry[0]):
            raw = entry[0] if width == 3 else entry[1]
        else:
            raw = entry
        vec = np.asarray(raw, dtype=np.float64).reshape(-1)
        if vec.size < width:
            raise ValueError("recorded vector is shorter than %d entries" % width)
        rows.append(vec[:width])
    if not rows:
        return np.zeros((0, width), dtype=np.float64)
    matrix = np.vstack(rows)
    if not np.all(np.isfinite(matrix)):
        raise ValueError("recorded vector holds a non-finite entry")
    return matrix


def _emit(n, tilts, viable, selected, max_err, reason):
    return {
        "n_candidates": int(n),
        "tilts_deg": [float(t) for t in np.asarray(tilts, dtype=np.float64).reshape(-1)],
        "n_viable": int(len(viable)),
        "viable_indices": [int(i) for i in viable],
        "selected_index": int(selected),
        "max_quat_norm_error": float(max_err),
        "reason_code": str(reason),
    }


def run(inputs):
    pre_raw = list(inputs.get("pregrasp_candidates") or [])
    grasp_raw = list(inputs.get("grasp_candidates") or [])

    if len(pre_raw) == 0 or len(grasp_raw) == 0:
        return _emit(0, [], [], -1, 0.0, "no_candidates")

    n = min(len(pre_raw), len(grasp_raw))
    if len(pre_raw) != len(grasp_raw):
        return _emit(n, [], [], -1, 0.0, "mismatched_length")

    p_pre = _stack(pre_raw, 3)
    p_grasp = _stack(grasp_raw, 3)
    q_pre = _stack(pre_raw, 4)
    q_grasp = _stack(grasp_raw, 4)

    delta = p_grasp - p_pre
    gap = np.sqrt(np.einsum("ij,ij->i", delta, delta))

    safe = gap > 0.0
    inv = np.zeros_like(gap)
    inv[safe] = 1.0 / gap[safe]
    down_component = -(delta[:, 2] * inv)          # -u_z, zero where gap == 0
    cos_tilt = np.clip(down_component, -1.0, 1.0)
    tilts = np.degrees(np.arccos(cos_tilt))
    tilts = np.where(safe, tilts, 180.0)           # zero standoff has no direction

    qerr = np.maximum(
        np.abs(np.sqrt(np.einsum("ij,ij->i", q_pre, q_pre)) - 1.0),
        np.abs(np.sqrt(np.einsum("ij,ij->i", q_grasp, q_grasp)) - 1.0),
    )
    max_err = float(np.max(qerr)) if n else 0.0

    mask = (
        safe
        & (gap >= GAP_MIN_M)
        & (gap <= GAP_MAX_M)
        & (tilts <= TILT_MAX_DEG)
        & (qerr <= QUAT_NORM_TOL)
    )
    viable = [int(i) for i in np.flatnonzero(mask)]

    if not viable:
        return _emit(n, tilts, viable, -1, max_err, "no_viable_candidate")

    t_min = float(np.min(tilts[mask]))
    window = mask & (tilts <= t_min + TILT_TIE_TOL_DEG)
    selected = int(np.flatnonzero(window)[0])
    return _emit(n, tilts, viable, selected, max_err, "ok")
