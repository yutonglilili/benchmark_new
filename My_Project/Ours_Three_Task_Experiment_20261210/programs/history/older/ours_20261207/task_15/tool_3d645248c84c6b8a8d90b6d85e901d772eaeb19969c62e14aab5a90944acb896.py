"""Scalar admissibility screen and best-first ranker for one recorded
sample_grasp_pose context (frozen p02 margin semantics).

Every recorded aligned pregrasp/grasp pair is scored with the declared four
constraint slacks, all in float64 and in the declared order:

  (1) q = grasp_quaternion_xyzw normalised componentwise; the rotation matrix
      follows the declared xyzw convention and the unit approach axis is its
      first column a = R[:, 0];
  (2) m_down  = (approach_down_component_max - a[2]) / 1.0;
  (3) s       = dot(grasp_position_world - pregrasp_position_world, a) and
      m_stand = min(s - standoff_min_m, standoff_max_m - s)
                / (standoff_max_m - standoff_min_m);
  (4) c       = pregrasp_position_world[2] - grasp_position_world[2] and
      m_clear = (c - pregrasp_clearance_min_m) / pregrasp_clearance_min_m;
  (5) e       = abs(||grasp_quaternion_xyzw|| - 1) and
      m_unit  = (quaternion_norm_tolerance - e) / quaternion_norm_tolerance;
  (6) margin  = min(m_down, m_stand, m_clear, m_unit); admissible iff >= 0.

Only indices are reported: the selected pair index, the ascending admissible
index set and the full best-first ranking.  The implementation is a plain
float64 scalar pass with no third-party dependency; recorded quaternions are
used only for the declared normalisation and are never renormalised in place.
"""

import math

_INF = float("inf")


def _field(obj, name):
    """Read one declared input field from a mapping-like input object."""
    try:
        return obj[name]
    except (TypeError, KeyError, IndexError):
        return getattr(obj, name)


def _opt_field(obj, name, default):
    try:
        return _field(obj, name)
    except (KeyError, AttributeError, TypeError):
        return default


def _aligned_candidates(inputs):
    """Recorded aligned candidate list, tolerating the raw two-list recording."""
    raw = _opt_field(inputs, "candidates", None)
    if raw is not None:
        return list(raw)
    pre = list(_opt_field(inputs, "pregrasp_candidates", []) or [])
    grasp = list(_opt_field(inputs, "grasp_candidates", []) or [])
    merged = []
    for i in range(min(len(pre), len(grasp))):
        merged.append(
            {
                "pregrasp_position_world": pre[i]["position"],
                "pregrasp_quaternion_xyzw": pre[i]["quaternion_xyzw"],
                "grasp_position_world": grasp[i]["position"],
                "grasp_quaternion_xyzw": grasp[i]["quaternion_xyzw"],
            }
        )
    return merged


def _pair_vectors(entry):
    """(pregrasp position, pregrasp quaternion, grasp position, grasp quaternion)."""
    if isinstance(entry, dict):
        if "grasp_position_world" in entry:
            return (
                entry["pregrasp_position_world"],
                entry["pregrasp_quaternion_xyzw"],
                entry["grasp_position_world"],
                entry["grasp_quaternion_xyzw"],
            )
        return (
            entry["position"],
            entry["quaternion_xyzw"],
            entry["position"],
            entry["quaternion_xyzw"],
        )
    pre, grasp = entry
    return (pre[0], pre[1], grasp[0], grasp[1])


def _bounds(inputs):
    return (
        float(_field(inputs, "approach_down_component_max")),
        float(_field(inputs, "standoff_min_m")),
        float(_field(inputs, "standoff_max_m")),
        float(_field(inputs, "pregrasp_clearance_min_m")),
        float(_field(inputs, "quaternion_norm_tolerance")),
    )


def _candidate_margin(entry, down_max, s_min, s_max, c_min, q_tol, span):
    """Declared per-candidate margin for one aligned recorded pair."""
    p_pre, _q_pre, p_grasp, q_grasp = _pair_vectors(entry)
    px, py, pz = float(p_pre[0]), float(p_pre[1]), float(p_pre[2])
    gx, gy, gz = float(p_grasp[0]), float(p_grasp[1]), float(p_grasp[2])
    qx = float(q_grasp[0])
    qy = float(q_grasp[1])
    qz = float(q_grasp[2])
    qw = float(q_grasp[3])

    norm = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    if norm > 0.0 and math.isfinite(norm):
        x = qx / norm
        y = qy / norm
        z = qz / norm
        w = qw / norm
    else:  # no usable rotation: identity axis, unit slack penalised below
        x, y, z, w = 1.0, 0.0, 0.0, 0.0

    ax = 1.0 - 2.0 * (y * y + z * z)
    ay = 2.0 * (x * y + z * w)
    az = 2.0 * (x * z - y * w)

    m_down = (down_max - az) / 1.0

    dx = gx - px
    dy = gy - py
    dz = gz - pz
    standoff = dx * ax + dy * ay + dz * az
    if span > 0.0:
        m_stand = min(standoff - s_min, s_max - standoff) / span
    else:
        m_stand = _INF if s_min <= standoff <= s_max else -_INF

    clearance = pz - gz
    if c_min > 0.0:
        m_clear = (clearance - c_min) / c_min
    else:
        m_clear = _INF if clearance >= 0.0 else -_INF

    if q_tol > 0.0:
        e = abs(norm - 1.0)
        m_unit = (q_tol - e) / q_tol
    else:
        m_unit = _INF if abs(norm - 1.0) <= 0.0 else -_INF

    return min(m_down, m_stand, m_clear, m_unit)


def run(inputs):
    entries = _aligned_candidates(inputs)
    n = len(entries)
    if n == 0:
        return {"best_index": 0, "admissible_indices": [], "ranking": []}

    down_max, s_min, s_max, c_min, q_tol = _bounds(inputs)
    span = s_max - s_min

    margins = [_candidate_margin(e, down_max, s_min, s_max, c_min, q_tol, span) for e in entries]

    # Strictly decreasing margin; candidates whose margins differ by <= 1e-6 are
    # free, so the recorded index is used as a deterministic secondary key.
    order = sorted(range(n), key=lambda i: (-margins[i], i))
    admissible = [i for i in range(n) if margins[i] >= 0.0]

    return {
        "best_index": int(order[0]),
        "admissible_indices": [int(i) for i in admissible],
        "ranking": [int(i) for i in order],
    }
