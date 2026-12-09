"""Evaluation of a grasp-candidate execution ordering.

The candidate sees only the recorded public lift2.sample_grasp_pose pairs; this
critic re-derives the physical approach geometry of the chosen candidate from
those same public poses. No private reference, past outcome or scene truth is
used, and passing the gate is a necessary geometric screen only.
"""
import math

from critic_math import score_result, effect_result

PRECISION = 6


def _candidates(case):
    inputs = case.inputs
    grasp = inputs.get("grasp_poses")
    pregrasp = inputs.get("pregrasp_poses")
    if not isinstance(grasp, list) or not isinstance(pregrasp, list):
        return None
    if not grasp or len(grasp) != len(pregrasp):
        return None
    for row in grasp:
        if not isinstance(row, list) or len(row) != 7:
            return None
        if not all(type(v) in (int, float) and math.isfinite(v) for v in row):
            return None
    return grasp


def _down_component(row):
    """Downward component of the TCP approach axis (+X) of an XYZW quaternion."""
    x, y, z, w = (float(v) for v in row[3:7])
    norm = math.sqrt(x * x + y * y + z * z + w * w)
    if not norm or not math.isfinite(norm):
        return None
    x, y, z, w = x / norm, y / norm, z / norm, w / norm
    # R[2,0] = 2(xz + yw); world down is -Z, approach axis is R[:,0].
    return round(-2.0 * (x * z + y * w), PRECISION)


def _ranking(output, count):
    raw = output.get("ranked_indices") if isinstance(output, dict) else None
    if not isinstance(raw, list) or not raw:
        return None
    indices = []
    for value in raw:
        if type(value) is not int or isinstance(value, bool) or value < 0 or value >= count:
            return None
        if value in indices:
            return None
        indices.append(value)
    return indices


def classify_case(case, api):
    grasp = _candidates(case)
    if grasp is None:
        return {"evaluation_status": "unscorable",
                "reason": "no aligned public candidate poses in this recorded sampler context"}
    return {"evaluation_status": "quality",
            "reason": "aligned recorded sample_grasp_pose candidate pairs are available"}


def _measure(output, case, api):
    grasp = _candidates(case)
    if grasp is None:
        return None, None
    ranking = _ranking(output, len(grasp))
    if ranking is None:
        return None, None
    top = _down_component(grasp[ranking[0]])
    if top is None:
        return None, None
    second = _down_component(grasp[ranking[1]]) if len(ranking) > 1 else top
    if second is None:
        return None, None
    return top, second


def evaluate(output, case, api):
    top, second = _measure(output, case, api)
    if top is None:
        return score_result(0.0, False, {})
    measurements = {"top_choice_down_component": top,
                    "second_choice_down_component": second}
    score = (top + 1.0) / 2.0
    ready = top >= api.parameters["min_top_choice_down_component"]
    return score_result(score, ready, measurements)


def check_effect(event, api):
    if event.goal_kind != "output_quality":
        return effect_result("unknown", reason="only the declared output-quality checkpoint is implemented")
    subjects = event.subjects or []
    if not subjects:
        return effect_result("unknown", reason="no evaluated subject output at this checkpoint")
    subject = subjects[0]
    top, second = _measure(subject.output, type("_Case", (), {"inputs": subject.inputs})(), api)
    if top is None:
        return effect_result("unknown", reason="ranked_indices or candidate poses unusable")
    measurements = {"top_choice_down_component": top, "second_choice_down_component": second}
    passed = top >= api.parameters["min_top_choice_down_component"]
    return effect_result("pass" if passed else "fail", measurements,
                         "same public pose geometry as evaluate")
