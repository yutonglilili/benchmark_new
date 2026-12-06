"""Frozen p01 critic: order sampled grasp candidates by the declared quality Q.

All quantities are computed from the public case input only.  No private
reference, no live robot state and no candidate output is used to build the
answer; the candidate output is only compared with the independently defined
ordering.
"""
import math

from critic_math import score_result, effect_result

WEIGHT_VERTICAL = 0.5
WEIGHT_HEIGHT = 0.3
WEIGHT_CENTRALITY = 0.2
CONCORDANCE_THRESHOLD = 0.9     # gate, matches critic.json
REGRET_SCALE = 0.05             # score shaping only
MIN_AXIS_NORM_M = 1e-9


def _unwrap(value):
    """Accept the prepared case input whether or not the Host kept the wrapper."""
    if hasattr(value, "inputs"):
        value = value.inputs
    if isinstance(value, dict) and isinstance(value.get("inputs"), dict):
        inner = value["inputs"]
        if isinstance(inner.get("candidates"), list):
            return inner
    return value


def _finite_vector(value, size):
    if not isinstance(value, (list, tuple)) or len(value) != size:
        return None
    try:
        numbers = [float(item) for item in value]
    except (TypeError, ValueError):
        return None
    return numbers if all(math.isfinite(item) for item in numbers) else None


def _candidates(inputs):
    if not isinstance(inputs, dict):
        return None
    rows = inputs.get("candidates")
    if not isinstance(rows, list):
        return None
    parsed = []
    for position, row in enumerate(rows):
        if not isinstance(row, dict):
            return None
        grasp = _finite_vector(row.get("grasp_position"), 3)
        pregrasp = _finite_vector(row.get("pregrasp_position"), 3)
        quaternion = _finite_vector(row.get("quaternion_xyzw"), 4)
        if grasp is None or pregrasp is None or quaternion is None:
            return None
        index = row.get("index")
        if isinstance(index, bool) or not isinstance(index, int) or index < 0:
            index = position
        parsed.append({"index": index, "grasp": grasp, "pregrasp": pregrasp})
    return parsed


def _quality(rows):
    """Return (Q per row, approach axis per row) in input order, or None if degenerate."""
    count = len(rows)
    if count == 0:
        return None
    axes, vertical = [], []
    for row in rows:
        delta = [row["pregrasp"][k] - row["grasp"][k] for k in range(3)]
        norm = math.sqrt(sum(component * component for component in delta))
        if not math.isfinite(norm) or norm < MIN_AXIS_NORM_M:
            return None
        axes.append([component / norm for component in delta])
        vertical.append(delta[2] / norm)
    heights = [row["grasp"][2] for row in rows]
    low, high = min(heights), max(heights)
    height_score = [((value - low) / (high - low)) if high - low >= MIN_AXIS_NORM_M else 1.0
                    for value in heights]
    xs = sorted(row["grasp"][0] for row in rows)
    ys = sorted(row["grasp"][1] for row in rows)
    middle = (count - 1) // 2
    median_x, median_y = xs[middle], ys[middle]
    offsets = [math.hypot(row["grasp"][0] - median_x, row["grasp"][1] - median_y) for row in rows]
    largest = max(offsets)
    centrality = [(1.0 - value / largest) if largest >= MIN_AXIS_NORM_M else 1.0 for value in offsets]
    quality = [WEIGHT_VERTICAL * v + WEIGHT_HEIGHT * h + WEIGHT_CENTRALITY * c
               for v, h, c in zip(vertical, height_score, centrality)]
    return quality, axes


def _true_order(rows, quality):
    return sorted(range(len(rows)), key=lambda position: (-quality[position], rows[position]["index"]))


def _permutation(reported, indices):
    if not isinstance(reported, list) or len(reported) != len(indices) or len(set(indices)) != len(indices):
        return None
    if any(isinstance(item, bool) or not isinstance(item, int) or item not in indices for item in reported):
        return None
    if len(set(reported)) != len(reported):
        return None
    return reported


def _concordance(reported, true_order, rows):
    """Fraction of index pairs ordered like the descending-Q order."""
    count = len(rows)
    if count < 2:
        return 1.0
    rank = {index: position for position, index in enumerate(true_order)}
    reported_rank = {index: position for position, index in enumerate(reported)}
    concordant = total = 0
    for first in range(count):
        for second in range(first + 1, count):
            one, two = first, second
            true_first = one if rank[one] < rank[two] else two
            reported_first = one if reported_rank[one] < reported_rank[two] else two
            concordant += 1 if true_first == reported_first else 0
            total += 1
    return concordant / total


def _measure(output, inputs):
    """Independent measurements from the public input and the reported ordering."""
    rows = _candidates(_unwrap(inputs))
    if not rows:
        return None
    computed = _quality(rows)
    if computed is None:
        return None
    quality, axes = computed
    if not isinstance(output, dict) or output.get("rejected") is True:
        return None
    indices = [row["index"] for row in rows]
    reported = _permutation(output.get("ranking"), indices)
    if reported is None:
        return None
    position = {index: slot for slot, index in enumerate(indices)}
    true_order = _true_order(rows, quality)
    best = output.get("best_index")
    if isinstance(best, bool) or not isinstance(best, int) or best not in indices:
        return None
    if reported[0] != best:
        return None
    best_quality = quality[position[best]]
    optimum = max(quality)
    axis = _finite_vector(output.get("approach_axis"), 3)
    axis_error = None
    if axis is not None:
        expected_axis = axes[position[best]]
        axis_error = math.sqrt(sum((axis[k] - expected_axis[k]) ** 2 for k in range(3)))
    measurements = {
        "optimal_index_ok": 1.0 if best_quality >= optimum - 1e-12 else 0.0,
        "rank_concordance": _concordance(reported, true_order, rows),
        "quality_regret": max(0.0, optimum - best_quality),
    }
    if axis_error is not None:
        measurements["approach_axis_error"] = axis_error
    return measurements


def classify_case(case, api):
    inputs = _unwrap(getattr(case, "inputs", None) if not isinstance(case, dict) else case.get("inputs"))
    rows = _candidates(inputs)
    if rows is None:
        return {"evaluation_status": "expected_rejection",
                "reason": "recorded public input does not carry decodable grasp candidates"}
    if not rows:
        return {"evaluation_status": "expected_rejection",
                "reason": "recorded sample_grasp_pose call returned no grasp candidate"}
    if _quality(rows) is None:
        return {"evaluation_status": "expected_rejection",
                "reason": "a recorded candidate has no finite approach axis (pregrasp equals grasp)"}
    return {"evaluation_status": "quality",
            "reason": "recorded public candidates with decodable world-frame poses"}


def evaluate(output, case, api):
    inputs = getattr(case, "inputs", None) if not isinstance(case, dict) else case.get("inputs")
    measurements = _measure(output, inputs)
    if measurements is None:
        return score_result(0.0, False, {})
    concordance = measurements["rank_concordance"]
    regret = measurements["quality_regret"]
    score = 0.5 * max(0.0, concordance) + 0.5 * (1.0 / (1.0 + regret / REGRET_SCALE))
    ready = bool(measurements["optimal_index_ok"] == 1.0 and concordance >= CONCORDANCE_THRESHOLD)
    return score_result(score, ready, measurements)


def check_effect(event, api):
    if getattr(event, "goal_kind", None) != "output_quality":
        return effect_result("unknown", reason="p01 declares only an output-quality check")
    subjects = getattr(event, "subjects", None) or []
    if not subjects:
        return effect_result("unknown", reason="no subject output at the checkpoint")
    subject = subjects[0]
    measurements = _measure(getattr(subject, "output", None), getattr(subject, "inputs", None))
    if measurements is None:
        return effect_result("fail", {}, "output does not expose a decodable candidate ordering")
    ready = bool(measurements["optimal_index_ok"] == 1.0
                 and measurements["rank_concordance"] >= CONCORDANCE_THRESHOLD)
    return effect_result("pass" if ready else "fail", measurements,
                         "same public-input ordering rule as evaluate")
