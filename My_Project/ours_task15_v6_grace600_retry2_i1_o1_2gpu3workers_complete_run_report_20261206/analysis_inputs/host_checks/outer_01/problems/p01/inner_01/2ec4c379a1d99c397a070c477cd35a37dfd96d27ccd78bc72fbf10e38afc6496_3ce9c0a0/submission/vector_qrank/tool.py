"""Vectorised grasp-candidate ordering for p01 (lift2 / orange cup).

Reusable function: ``run(inputs) -> dict``.

Scores one recorded ``sample_grasp_pose`` return with the frozen dimensionless
quality

    Q = 0.5 * s_v + 0.3 * s_h + 0.2 * s_c
    s_v = a_z with a = (pregrasp - grasp) / ||pregrasp - grasp||
    s_h = (z - z_min) / (z_max - z_min) if z_max - z_min >= 1e-9 else 1.0
    m   = componentwise median of grasp x, y (sorted element (K-1)//2)
    c   = hypot(x - m_x, y - m_y);  s_c = 1 - c / c_max if c_max >= 1e-9 else 1.0

and returns ``ranking`` (descending Q, ties by ascending index),
``best_index = ranking[0]`` and that candidate's unit approach axis.

Method (this candidate): the same contract evaluated as fixed-shape float64
arrays -- one (K,3) stack, element-wise norms, ``np.sort`` for the two medians,
``np.where`` for the two degenerate-set fallbacks and ``np.lexsort`` for the
ordering, so cost is dominated by O(K log K) inside one vectorised sort instead
of a Python-level loop.  A pure-Python path is kept as a fallback when NumPy is
unavailable, so the tool degrades but never changes its answer.

Rejection branch: no candidates at all, structurally unusable candidates
(missing/ragged/non-finite positions, duplicate indices) or degenerate ones
(||pregrasp - grasp|| <= 1e-9) -> declared public-input insufficiency, never a
fabricated index.
"""

import math

try:  # NumPy is part of the deployed runtime; the fallback keeps the tool usable.
    import numpy as np
except Exception:  # pragma: no cover - defensive
    np = None

MIN_AXIS_NORM_M = 1e-9
SPREAD_EPS = 1e-9
W_VERTICAL = 0.5
W_HEIGHT = 0.3
W_CENTRALITY = 0.2


class _Unusable(Exception):
    """Public input cannot support an ordering -> rejection branch."""


def _vector(value, size, label):
    if hasattr(value, "tolist") and not isinstance(value, (list, tuple)):
        try:
            value = value.tolist()
        except Exception as exc:  # pragma: no cover
            raise _Unusable(label + " is not a numeric sequence") from exc
    if not isinstance(value, (list, tuple)):
        raise _Unusable(label + " is not a sequence")
    items = list(value)
    if len(items) < size:
        raise _Unusable(label + " needs at least %d components" % size)
    out = []
    for item in items[:size]:
        try:
            number = float(item)
        except (TypeError, ValueError) as exc:
            raise _Unusable(label + " has a non-numeric component") from exc
        if not math.isfinite(number):
            raise _Unusable(label + " has a non-finite component")
        out.append(number)
    return out


def _parse(inputs):
    if hasattr(inputs, "__dict__") and not isinstance(inputs, dict):
        inputs = vars(inputs)
    if not isinstance(inputs, dict):
        raise _Unusable("input must be an object carrying candidates")
    rows = inputs.get("candidates")
    if rows is None and isinstance(inputs.get("inputs"), dict):
        rows = inputs["inputs"].get("candidates")
    if rows is None:
        raise _Unusable("input carries no candidates field")
    if hasattr(rows, "tolist") and not isinstance(rows, (list, tuple)):
        rows = rows.tolist()
    if not isinstance(rows, (list, tuple)):
        raise _Unusable("candidates must be a list")
    if len(rows) == 0:
        raise _Unusable("sample_grasp_pose returned no candidates for this capture")

    indices, pregrasps, grasps, seen = [], [], [], set()
    for position, row in enumerate(rows):
        if hasattr(row, "__dict__") and not isinstance(row, dict):
            row = vars(row)
        if not isinstance(row, dict):
            raise _Unusable("candidate %d is not an object" % position)
        try:
            index = int(row.get("index", position))
        except (TypeError, ValueError) as exc:
            raise _Unusable("candidate %d has a non-integer index" % position) from exc
        if index in seen:
            raise _Unusable("duplicate candidate index %d" % index)
        seen.add(index)
        indices.append(index)
        pregrasps.append(_vector(row.get("pregrasp_position"), 3, "pregrasp_position"))
        grasps.append(_vector(row.get("grasp_position"), 3, "grasp_position"))
    return indices, pregrasps, grasps


def _quality_terms(grasps, pregrasps):
    """s_v, s_h, s_c and the raw direction vectors for the parsed candidates."""
    k = len(grasps)
    if np is not None:
        g = np.asarray(grasps, dtype=np.float64)
        p = np.asarray(pregrasps, dtype=np.float64)
        d = p - g
        norm = np.sqrt(d[:, 0] * d[:, 0] + d[:, 1] * d[:, 1] + d[:, 2] * d[:, 2])
        z = g[:, 2]
        spread = float(z.max() - z.min())
        if spread >= SPREAD_EPS:
            s_h = (z - float(z.min())) / spread
        else:
            s_h = np.ones(k, dtype=np.float64)
        median_x = float(np.sort(g[:, 0])[(k - 1) // 2])
        median_y = float(np.sort(g[:, 1])[(k - 1) // 2])
        c = np.hypot(g[:, 0] - median_x, g[:, 1] - median_y)
        c_max = float(c.max()) if k else 0.0
        if c_max >= SPREAD_EPS:
            s_c = 1.0 - c / c_max
        else:
            s_c = np.ones(k, dtype=np.float64)
        s_v = d[:, 2] / norm
        return s_v, s_h, s_c, d, norm

    d = [[pregrasps[i][j] - grasps[i][j] for j in range(3)] for i in range(k)]
    norm = [math.sqrt(row[0] * row[0] + row[1] * row[1] + row[2] * row[2]) for row in d]
    z = [row[2] for row in grasps]
    z_min, z_max = min(z), max(z)
    spread = z_max - z_min
    s_h = [(row - z_min) / spread if spread >= SPREAD_EPS else 1.0 for row in z]
    median_x = sorted(row[0] for row in grasps)[(k - 1) // 2]
    median_y = sorted(row[1] for row in grasps)[(k - 1) // 2]
    c = [math.hypot(row[0] - median_x, row[1] - median_y) for row in grasps]
    c_max = max(c)
    s_c = [1.0 - value / c_max if c_max >= SPREAD_EPS else 1.0 for value in c]
    s_v = [row[2] / n for row, n in zip(d, norm)]
    return s_v, s_h, s_c, d, norm


def _order(parsed):
    indices, pregrasps, grasps = parsed
    s_v, s_h, s_c, d, norm = _quality_terms(grasps, pregrasps)

    if np is not None:
        s_v = np.asarray(s_v, dtype=np.float64)
        s_h = np.asarray(s_h, dtype=np.float64)
        s_c = np.asarray(s_c, dtype=np.float64)
        norm = np.asarray(norm, dtype=np.float64)
        if float(norm.min()) <= MIN_AXIS_NORM_M:
            bad = int(np.argmin(norm))
            raise _Unusable("candidate %d has no approach axis (||d|| <= %g)"
                            % (indices[bad], MIN_AXIS_NORM_M))
        quality = W_VERTICAL * s_v + W_HEIGHT * s_h + W_CENTRALITY * s_c
        if not bool(np.all(np.isfinite(quality))):
            raise _Unusable("candidate set produced a non-finite quality")
        index_array = np.asarray(indices, dtype=np.int64)
        # lexsort: last key is primary -> descending Q, ties by ascending index.
        order = np.lexsort((index_array, -quality))
        ranking = [int(index_array[i]) for i in order]
        best_slot = int(order[0])
        best_axis = [float(d[best_slot][j] / norm[best_slot]) for j in range(3)]
        return {"ranking": ranking, "best_index": ranking[0],
                "approach_axis": best_axis, "rejected": False}

    scored = []
    for slot, index in enumerate(indices):
        if not (norm[slot] > MIN_AXIS_NORM_M):
            raise _Unusable("candidate %d has no approach axis (||d|| <= %g)"
                            % (index, MIN_AXIS_NORM_M))
        quality = (W_VERTICAL * s_v[slot] + W_HEIGHT * s_h[slot]
                   + W_CENTRALITY * s_c[slot])
        if not math.isfinite(quality):
            raise _Unusable("candidate %d has a non-finite quality" % index)
        scored.append((quality, index, slot))
    ranked = sorted(scored, key=lambda item: (-item[0], item[1]))
    _, best_index, best_slot = ranked[0]
    best_axis = [float(d[best_slot][j] / norm[best_slot]) for j in range(3)]
    return {"ranking": [item[1] for item in ranked], "best_index": int(best_index),
            "approach_axis": best_axis, "rejected": False}


def _rejection(reason):
    return {"rejected": True,
            "reason": str(reason) or "no grasp-candidate ordering could be produced",
            "ranking": None, "best_index": None, "approach_axis": None}


def run(inputs):
    """Rank one recorded sample_grasp_pose return (see module docstring)."""
    try:
        return _order(_parse(inputs))
    except _Unusable as exc:
        return _rejection(exc)
    except (ArithmeticError, TypeError, ValueError) as exc:  # numerical guard
        return _rejection("public-input insufficiency: " + repr(exc))
