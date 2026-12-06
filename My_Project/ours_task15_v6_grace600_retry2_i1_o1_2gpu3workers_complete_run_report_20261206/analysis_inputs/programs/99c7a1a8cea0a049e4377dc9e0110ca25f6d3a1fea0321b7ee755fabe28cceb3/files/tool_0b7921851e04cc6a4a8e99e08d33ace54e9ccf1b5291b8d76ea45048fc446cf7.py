"""Scalar grasp-candidate ordering for p01 (lift2 / orange cup).

Reusable function: ``run(inputs) -> dict``.

The incumbent failure mode is a *fixed index choice* over a per-observation
candidate list, so this tool ranks one recorded ``sample_grasp_pose`` return by
the frozen, scale-free quality

    Q = 0.5 * s_v + 0.3 * s_h + 0.2 * s_c

with, per candidate,
    d       = pregrasp_position - grasp_position          (world frame, metres)
    a       = d / ||d||                                   (retreat direction)
    s_v     = a_z                                         (vertical support)
    z       = grasp_position z
    s_h     = (z - z_min) / (z_max - z_min)  if z_max - z_min >= 1e-9 else 1.0
    m       = componentwise median of grasp x and y (sorted, element (K-1)//2)
    c       = hypot(x - m_x, y - m_y)
    s_c     = 1 - c / c_max                  if c_max >= 1e-9 else 1.0

and orders by descending Q, ties broken by ascending candidate index, then
reports ``best_index = ranking[0]`` and that candidate's unit approach axis.

Method (this candidate): direct, dependency-free scalar transcription of the
contract -- one pass over the candidates with plain Python floats, a full sort
for the medians, ``math.hypot`` / ``math.sqrt`` norms and a key sort on
``(-Q, index)``.  It is the readable reference implementation: no arrays, no
allocation per candidate, identical arithmetic order to the written formula
(``(0.5*s_v + 0.3*s_h) + 0.2*s_c`` in binary64).

Rejection branch: emitted when the capture carries no candidate, when a
candidate is structurally unusable (not an object, missing/ragged/non-finite
position, duplicate index) or degenerate (||d|| <= 1e-9 so no approach axis
exists) -- the same public-input insufficiencies the contract declares, never a
fabricated index.
"""

import math

MIN_AXIS_NORM_M = 1e-9
SPREAD_EPS = 1e-9
W_VERTICAL = 0.5
W_HEIGHT = 0.3
W_CENTRALITY = 0.2


class _Unusable(Exception):
    """Public input cannot support an ordering -> rejection branch."""


def _vector(value, size, label):
    """Coerce a short public vector (list/tuple/ndarray-like) to float64."""
    if hasattr(value, "tolist") and not isinstance(value, (list, tuple)):
        try:
            value = value.tolist()
        except Exception as exc:  # pragma: no cover - defensive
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
    """(index, pregrasp, grasp) tuples in returned order; raises _Unusable."""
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

    parsed, seen = [], set()
    for position, row in enumerate(rows):
        if hasattr(row, "__dict__") and not isinstance(row, dict):
            row = vars(row)
        if not isinstance(row, dict):
            raise _Unusable("candidate %d is not an object" % position)
        raw_index = row.get("index", position)
        try:
            index = int(raw_index)
        except (TypeError, ValueError) as exc:
            raise _Unusable("candidate %d has a non-integer index" % position) from exc
        if index in seen:
            raise _Unusable("duplicate candidate index %d" % index)
        seen.add(index)
        parsed.append((index,
                       _vector(row.get("pregrasp_position"), 3, "pregrasp_position"),
                       _vector(row.get("grasp_position"), 3, "grasp_position")))
    return parsed


def _median(values):
    """Contract median: sorted element (K-1)//2 (never averaged for even K)."""
    ordered = sorted(values)
    return ordered[(len(ordered) - 1) // 2]


def _order(parsed):
    grasps = [row[2] for row in parsed]
    median_x = _median([row[0] for row in grasps])
    median_y = _median([row[1] for row in grasps])
    z_values = [row[2] for row in grasps]
    z_min, z_max = min(z_values), max(z_values)
    spread = z_max - z_min

    offsets, c_max = [], 0.0
    for grasp in grasps:
        c = math.hypot(grasp[0] - median_x, grasp[1] - median_y)
        offsets.append(c)
        if c > c_max:
            c_max = c

    scored = []
    for position, (index, pregrasp, grasp) in enumerate(parsed):
        dx = pregrasp[0] - grasp[0]
        dy = pregrasp[1] - grasp[1]
        dz = pregrasp[2] - grasp[2]
        norm = math.sqrt(dx * dx + dy * dy + dz * dz)
        if not (norm > MIN_AXIS_NORM_M):
            raise _Unusable("candidate %d has no approach axis (||d|| <= %g)"
                            % (index, MIN_AXIS_NORM_M))
        s_v = dz / norm
        s_h = (grasp[2] - z_min) / spread if spread >= SPREAD_EPS else 1.0
        s_c = 1.0 - offsets[position] / c_max if c_max >= SPREAD_EPS else 1.0
        quality = W_VERTICAL * s_v + W_HEIGHT * s_h + W_CENTRALITY * s_c
        if not math.isfinite(quality):
            raise _Unusable("candidate %d has a non-finite quality" % index)
        scored.append((quality, index, [dx / norm, dy / norm, dz / norm]))

    # Descending Q, ties by ascending index (stable key sort, unique indices).
    ranked = sorted(scored, key=lambda item: (-item[0], item[1]))
    best_index, best_axis = ranked[0][1], ranked[0][2]
    return {
        "ranking": [item[1] for item in ranked],
        "best_index": int(best_index),
        "approach_axis": [float(value) for value in best_axis],
        "rejected": False,
    }


def _rejection(reason):
    return {
        "rejected": True,
        "reason": str(reason) or "no grasp-candidate ordering could be produced",
        "ranking": None,
        "best_index": None,
        "approach_axis": None,
    }


def run(inputs):
    """Rank one recorded sample_grasp_pose return (see module docstring)."""
    try:
        return _order(_parse(inputs))
    except _Unusable as exc:
        return _rejection(exc)
    except (ArithmeticError, TypeError, ValueError) as exc:  # numerical guard
        return _rejection("public-input insufficiency: " + repr(exc))
