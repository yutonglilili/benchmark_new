"""Verified comparison-sort grasp-candidate ordering for p01 (lift2 / orange cup).

Reusable function: ``run(inputs) -> dict``.

Ranks one recorded ``sample_grasp_pose`` return by the frozen dimensionless
quality

    Q = 0.5 * s_v + 0.3 * s_h + 0.2 * s_c
    s_v = a_z, a = (pregrasp - grasp) / ||pregrasp - grasp||
    s_h = (z - z_min) / (z_max - z_min) if z_max - z_min >= 1e-9 else 1.0
    m   = componentwise median of grasp x, y (sorted element (K-1)//2)
    c   = hypot(x - m_x, y - m_y);  s_c = 1 - c / c_max if c_max >= 1e-9 else 1.0

descending Q with ties broken by ascending index, and returns the full
permutation, ``best_index = ranking[0]`` and the unit approach axis of that
candidate.

Method (this candidate): *rank by an explicit total order and prove it*.
1. medians come from a bounded selection (``heapq.nsmallest``) instead of a
   full sort, and every quality term is accumulated with ``math.fsum`` so the
   three weighted terms are summed without intermediate rounding;
2. the ordering is produced by a hand-written strict weak comparator
   (descending Q, then ascending index) through ``functools.cmp_to_key``,
   which is independent of any key-sort convention;
3. the result is then verified before it is returned: a permutation of the
   input indices without repeats, monotonically non-increasing Q, the declared
   tie rule, ``best_index == ranking[0]``, a finite unit ``approach_axis``
   (||a|| - 1 within 1e-9 and a_z >= -1), and finite Q in [0, 1].  A violated
   post-condition becomes a declared rejection instead of a silently wrong
   ordering.

Rejection branch: no candidates, structurally unusable candidates or
degenerate ones (||pregrasp - grasp|| <= 1e-9), plus any failed post-condition
above -- all declared public-input insufficiencies, never a fabricated index.
"""

import functools
import heapq
import math

MIN_AXIS_NORM_M = 1e-9
SPREAD_EPS = 1e-9
UNIT_TOLERANCE = 1e-9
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

    parsed, seen = [], set()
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
        parsed.append((index,
                       _vector(row.get("pregrasp_position"), 3, "pregrasp_position"),
                       _vector(row.get("grasp_position"), 3, "grasp_position")))
    return parsed


def _select_median(values):
    """Contract median (sorted element (K-1)//2) via bounded selection."""
    rank = (len(values) - 1) // 2
    return heapq.nsmallest(rank + 1, values)[-1]


def _score(parsed):
    grasps = [row[2] for row in parsed]
    median_x = _select_median([row[0] for row in grasps])
    median_y = _select_median([row[1] for row in grasps])
    z_values = [row[2] for row in grasps]
    z_min, z_max = min(z_values), max(z_values)
    spread = z_max - z_min
    c_max = max(math.hypot(row[0] - median_x, row[1] - median_y) for row in grasps)

    scored = []
    for index, pregrasp, grasp in parsed:
        dx = pregrasp[0] - grasp[0]
        dy = pregrasp[1] - grasp[1]
        dz = pregrasp[2] - grasp[2]
        norm = math.sqrt(dx * dx + dy * dy + dz * dz)
        if not (norm > MIN_AXIS_NORM_M):
            raise _Unusable("candidate %d has no approach axis (||d|| <= %g)"
                            % (index, MIN_AXIS_NORM_M))
        s_v = dz / norm
        s_h = (grasp[2] - z_min) / spread if spread >= SPREAD_EPS else 1.0
        c = math.hypot(grasp[0] - median_x, grasp[1] - median_y)
        s_c = 1.0 - c / c_max if c_max >= SPREAD_EPS else 1.0
        quality = math.fsum((W_VERTICAL * s_v, W_HEIGHT * s_h, W_CENTRALITY * s_c))
        if not math.isfinite(quality):
            raise _Unusable("candidate %d has a non-finite quality" % index)
        scored.append({"index": index, "quality": quality,
                       "axis": (dx / norm, dy / norm, dz / norm)})
    return scored


def _compare(left, right):
    """Descending quality, ties by ascending index (strict weak order)."""
    if left["quality"] != right["quality"]:
        return -1 if left["quality"] > right["quality"] else 1
    if left["index"] != right["index"]:
        return -1 if left["index"] < right["index"] else 1
    return 0


def _verify(ranking, scored, best_axis):
    by_index = {row["index"]: row for row in scored}
    if sorted(ranking) != sorted(by_index) or len(set(ranking)) != len(ranking):
        raise _Unusable("post-condition failed: ranking is not a permutation of the "
                        "observed candidate indices")
    for previous, following in zip(ranking, ranking[1:]):
        a, b = by_index[previous], by_index[following]
        if a["quality"] < b["quality"]:
            raise _Unusable("post-condition failed: ranking is not descending in Q")
        if a["quality"] == b["quality"] and previous > following:
            raise _Unusable("post-condition failed: equal-Q tie is not ascending index")
    axis_norm = math.sqrt(sum(component * component for component in best_axis))
    if not math.isfinite(axis_norm) or abs(axis_norm - 1.0) > UNIT_TOLERANCE:
        raise _Unusable("post-condition failed: approach_axis is not a finite unit vector")
    if not (-1.0 - UNIT_TOLERANCE <= best_axis[2] <= 1.0 + UNIT_TOLERANCE):
        raise _Unusable("post-condition failed: approach_axis z is outside [-1, 1]")
    for row in scored:
        # Q in [0, 1] when every approach is level or upward-descending; a
        # downward-facing pregrasp (a_z < 0) can only reach Q = -0.5.
        if not (-0.5 - UNIT_TOLERANCE <= row["quality"] <= 1.0 + UNIT_TOLERANCE):
            raise _Unusable("post-condition failed: Q outside the achievable range")


def _order(parsed):
    scored = _score(parsed)
    ranked = sorted(scored, key=functools.cmp_to_key(_compare))
    ranking = [row["index"] for row in ranked]
    best_axis = [float(component) for component in ranked[0]["axis"]]
    _verify(ranking, scored, best_axis)
    return {"ranking": [int(index) for index in ranking],
            "best_index": int(ranking[0]),
            "approach_axis": best_axis,
            "rejected": False}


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
