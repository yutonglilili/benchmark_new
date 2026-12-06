"""Grasp decision by learned-prefix trust plus recorded-pair consistency audit.

The recorded lift2.sample_grasp_pose bundle is not a quality-sorted list: the
first `graspnet_top_k` entries are the direction-filtered diverse learned
proposals and the remaining entries are geometric templates.  This tool audits
each recorded pair for internal consistency before choosing one index:

  * standoff residual   r_s = ||p_grasp - p_pregrasp|| - pregrasp_distance_m,
  * axial consistency   the pregrasp must sit opposite the grasp's own
                        approach axis (TCP +X, first rotation column), so the
                        lateral part of (p_pregrasp - p_grasp) must be ~0,
  * descent consistency the pregrasp must not be below the grasp, i.e. the
                        recorded pair must approach downward,
  * top-down feasibility of the grasp orientation (approach axis within
    35 deg of world -Z) with the standoff within 2 mm.

Selection is in two stages: first the consistent, feasible candidates inside
the learned prefix are considered (the policy already trusted that ordering),
then the consistent and feasible templates, then all consistent candidates,
and finally the whole recorded list ordered by a normalised violation score.
The chosen candidate's recorded poses are emitted verbatim; the tool never
invents or mixes poses and never omits the decision.
"""

import math

TILT_LIMIT_DEG = 35.0
STANDOFF_LIMIT_MM = 2.0
LATERAL_LIMIT_MM = 5.0
DESCENT_TOLERANCE_M = 0.005


def _numbers(values, count):
    out = [float(v) for v in list(values)]
    if len(out) != count:
        raise ValueError("recorded value does not have %d components" % count)
    for value in out:
        if not math.isfinite(value):
            raise ValueError("recorded value has a non-finite component")
    return out


def _unit_quaternion(quaternion):
    norm = math.sqrt(sum(component * component for component in quaternion))
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    return [component / norm for component in quaternion]


def _approach_axis(quaternion):
    unit = _unit_quaternion(quaternion)
    if unit is None:
        return None
    x, y, z, w = unit
    return [1.0 - 2.0 * (y * y + z * z),
            2.0 * (x * y + z * w),
            2.0 * (x * z - y * w)]


def _tilt_deg(axis):
    if axis is None:
        return None
    length = math.sqrt(sum(component * component for component in axis))
    if length <= 0.0:
        return None
    return math.degrees(math.acos(max(-1.0, min(1.0, -axis[2] / length))))


def _analyse(candidate, standoff_reference):
    grasp = _numbers(candidate["grasp_position_world"], 3)
    pregrasp = _numbers(candidate["pregrasp_position_world"], 3)
    grasp_q = _numbers(candidate["grasp_quaternion_xyzw"], 4)
    pregrasp_q = _numbers(candidate["pregrasp_quaternion_xyzw"], 4)
    axis = _approach_axis(grasp_q)
    tilt = _tilt_deg(axis)
    link = [pregrasp[i] - grasp[i] for i in range(3)]
    gap = math.sqrt(sum(component * component for component in link))
    standoff_mm = 1000.0 * abs(gap - standoff_reference)
    lateral_mm = 0.0
    if axis is not None and gap > 0.0:
        axis_length = math.sqrt(sum(component * component for component in axis))
        unit_axis = [component / axis_length for component in axis]
        axial = sum(link[i] * (-unit_axis[i]) for i in range(3))
        lateral = [link[i] - axial * (-unit_axis[i]) for i in range(3)]
        lateral_mm = 1000.0 * math.sqrt(sum(component * component for component in lateral))
    descent_m = pregrasp[2] - grasp[2]
    feasible = (tilt is not None and tilt <= TILT_LIMIT_DEG
                and standoff_mm <= STANDOFF_LIMIT_MM)
    consistent = (lateral_mm <= LATERAL_LIMIT_MM
                  and descent_m >= -DESCENT_TOLERANCE_M)
    if tilt is None:
        penalty = 2.0 + standoff_mm / STANDOFF_LIMIT_MM + lateral_mm / LATERAL_LIMIT_MM
    else:
        penalty = (max(0.0, tilt - TILT_LIMIT_DEG) / TILT_LIMIT_DEG
                   + max(0.0, standoff_mm - STANDOFF_LIMIT_MM) / STANDOFF_LIMIT_MM
                   + max(0.0, lateral_mm - LATERAL_LIMIT_MM) / LATERAL_LIMIT_MM
                   + max(0.0, -descent_m - DESCENT_TOLERANCE_M) / DESCENT_TOLERANCE_M)
    return {
        "grasp_position": grasp,
        "pregrasp_position": pregrasp,
        "grasp_quaternion": grasp_q,
        "pregrasp_quaternion": pregrasp_q,
        "tilt": float("inf") if tilt is None else tilt,
        "standoff_mm": standoff_mm,
        "lateral_mm": lateral_mm,
        "feasible": feasible,
        "consistent": consistent,
        "penalty": penalty,
    }


def run(inputs):
    proposals = list(inputs["candidates"])
    if not proposals:
        raise ValueError("recorded sample_grasp_pose bundle has no proposals")
    reference = float(inputs["pregrasp_distance_m"])
    try:
        prefix_size = int(inputs["graspnet_top_k"])
    except (TypeError, ValueError):
        prefix_size = 0
    prefix_size = max(0, min(prefix_size, len(proposals)))

    rows = [_analyse(proposal, reference) for proposal in proposals]
    for index, row in enumerate(rows):
        row["index"] = index

    def ranked(pool):
        return sorted(pool, key=lambda r: (round(r["lateral_mm"], 6), r["tilt"],
                                           r["standoff_mm"], r["index"]))

    prefix_ok = [r for r in rows[:prefix_size] if r["feasible"] and r["consistent"]]
    template_ok = [r for r in rows[prefix_size:] if r["feasible"] and r["consistent"]]
    any_consistent = [r for r in rows if r["consistent"]]
    any_feasible = [r for r in rows if r["feasible"]]

    pools = (prefix_ok, template_ok, any_consistent, any_feasible)
    chosen = None
    for pool in pools:
        if pool:
            chosen = ranked(pool)[0]
            break
    if chosen is None:                       # least-bad recorded index, no rejection
        chosen = min(rows, key=lambda r: (r["penalty"], r["index"]))

    return {
        "selected_index": int(chosen["index"]),
        "grasp_pose": {"position_world": [float(c) for c in chosen["grasp_position"]],
                       "quaternion_xyzw": [float(c) for c in chosen["grasp_quaternion"]]},
        "pregrasp_pose": {"position_world": [float(c) for c in chosen["pregrasp_position"]],
                          "quaternion_xyzw": [float(c) for c in chosen["pregrasp_quaternion"]]},
    }
