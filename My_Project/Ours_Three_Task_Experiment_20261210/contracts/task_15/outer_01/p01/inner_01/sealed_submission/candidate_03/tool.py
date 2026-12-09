"""candidate_03 -- validated grasp-hypothesis search with an explicit refusal.

Decision method (generate -> validate -> rank):
  1. the cloud is cleaned (finite check, robust geometric-median centre, MAD trim)
     so single-view stragglers cannot steer the decision;
  2. a deterministic hypothesis set is generated from *measured* geometry:
       - one canonical top-down hypothesis anchored on the medoid of the observed
         upper band (approach = world -Z), and
       - normal-aligned hypotheses: for a deterministic subset of measured surface
         points a local k-nearest-neighbour PCA patch gives the surface normal;
         only top-facing, locally planar patches are kept and the approach is the
         inward normal, i.e. the gripper descends along the observed surface;
  3. every hypothesis is pushed through hard admissibility gates (approach never
     points upward, the gripper centre stays between the observed bottom and the
     observed top, the predicted jaw aperture across the chosen closing axis is
     inside a feasible parallel-jaw window, and the pregrasp point stays above the
     observed support height);
  4. the admissible hypotheses are ranked by a documented cost (downwardness of the
     approach for reachability, centring on the observed surface for stability,
     and jaw aperture) and the cheapest one is returned;
  5. when no hypothesis survives the gates the tool refuses with ``no_geometry``.

Contract handling: malformed / non-finite / out-of-frame / numerically degenerate
observations are contract errors (ValueError); a valid surface that is too sparse
or too small, or from which no hypothesis is admissible, returns ``no_geometry``.
"""

from __future__ import annotations

import math

import numpy as np

_WORLD_UP = np.array([0.0, 0.0, 1.0], dtype=float)
_DOWN = np.array([0.0, 0.0, -1.0], dtype=float)
_STANDOFF_MIN_M = 0.03
_STANDOFF_MAX_M = 0.18
_MIN_POINTS = 6
_MIN_SPAN_M = 0.02
_DEGENERATE_SPAN_M = 1.0e-6
_MAX_DEPTH_M = 0.015
_MIN_DEPTH_M = 0.001
_NEIGHBOURS = 8
_PATCH_MAX_POINTS = 48
_PATCH_SCAN = 64
_MIN_APPROACH_DOWN = 0.25
_MAX_PLANARITY = 0.08
_APERTURE_MIN_M = 0.008
_APERTURE_SCALE_M = 0.120  # aperture preference scale; not a published jaw limit
_WEIGHT_TILT = 1.0
_WEIGHT_CENTRE = 1.0
_WEIGHT_APERTURE = 0.5


# --------------------------------------------------------------------------- #
# decoding helpers
# --------------------------------------------------------------------------- #
def _numeric(value, name):
    if isinstance(value, dict) and value.get("__ours_array__"):
        value = value.get("items")
    try:
        return np.asarray(value, dtype=float)
    except (TypeError, ValueError) as exc:
        raise ValueError("input_contract_error: %s must be numeric" % name) from exc


def _points(value):
    pts = _numeric(value, "object_points")
    if pts.ndim != 2 or pts.shape[1] != 3 or pts.shape[0] < 1:
        raise ValueError("input_contract_error: object_points must be (N>=1, 3)")
    if not np.all(np.isfinite(pts)):
        raise ValueError("input_contract_error: object_points contains non-finite values")
    span = float(np.max(np.ptp(pts, axis=0))) if pts.shape[0] > 1 else 0.0
    if span < _DEGENERATE_SPAN_M:
        raise ValueError("input_contract_error: object_points is numerically degenerate")
    return pts


def _vector(value, size, name):
    vec = _numeric(value, name).reshape(-1)
    if vec.size != size:
        raise ValueError("input_contract_error: %s must have %d entries" % (name, size))
    if not np.all(np.isfinite(vec)):
        raise ValueError("input_contract_error: %s contains non-finite values" % name)
    return vec


def _rotation_wxyz(value):
    quat = _vector(value, 4, "object_orientation_wxyz")
    norm = float(np.linalg.norm(quat))
    if norm < 1.0e-9:
        raise ValueError("input_contract_error: object_orientation_wxyz has zero norm")
    w, x, y, z = (quat / norm).tolist()
    return np.array(
        [
            [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - w * z), 2.0 * (x * z + w * y)],
            [2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - w * x)],
            [2.0 * (x * z - w * y), 2.0 * (y * z + w * x), 1.0 - 2.0 * (x * x + y * y)],
        ],
        dtype=float,
    )


def _quaternion_xyzw(rot):
    r = np.asarray(rot, dtype=float)
    trace = float(r[0, 0] + r[1, 1] + r[2, 2])
    if trace > 0.0:
        s = math.sqrt(trace + 1.0) * 2.0
        w, x, y, z = 0.25 * s, (r[2, 1] - r[1, 2]) / s, (r[0, 2] - r[2, 0]) / s, (r[1, 0] - r[0, 1]) / s
    elif r[0, 0] > r[1, 1] and r[0, 0] > r[2, 2]:
        s = math.sqrt(1.0 + r[0, 0] - r[1, 1] - r[2, 2]) * 2.0
        w, x, y, z = (r[2, 1] - r[1, 2]) / s, 0.25 * s, (r[0, 1] + r[1, 0]) / s, (r[0, 2] + r[2, 0]) / s
    elif r[1, 1] > r[2, 2]:
        s = math.sqrt(1.0 + r[1, 1] - r[0, 0] - r[2, 2]) * 2.0
        w, x, y, z = (r[0, 2] - r[2, 0]) / s, (r[0, 1] + r[1, 0]) / s, 0.25 * s, (r[1, 2] + r[2, 1]) / s
    else:
        s = math.sqrt(1.0 + r[2, 2] - r[0, 0] - r[1, 1]) * 2.0
        w, x, y, z = (r[1, 0] - r[0, 1]) / s, (r[0, 2] + r[2, 0]) / s, (r[1, 2] + r[2, 1]) / s, 0.25 * s
    quat = np.array([x, y, z, w], dtype=float)
    norm = float(np.linalg.norm(quat))
    if not math.isfinite(norm) or norm < 1.0e-9:
        raise ValueError("grasp_decision_error: could not build a unit TCP quaternion")
    quat = quat / norm
    if quat[3] < 0.0:
        quat = -quat
    return quat


def _unit(vec, name):
    vec = np.asarray(vec, dtype=float).reshape(3)
    norm = float(np.linalg.norm(vec))
    if not math.isfinite(norm) or norm < 1.0e-9:
        raise ValueError("grasp_decision_error: degenerate %s" % name)
    return vec / norm


# --------------------------------------------------------------------------- #
# robust cloud preparation
# --------------------------------------------------------------------------- #
def _geometric_median(points, iterations=32, tol=1.0e-10):
    estimate = points.mean(axis=0)
    for _ in range(iterations):
        offsets = points - estimate
        distances = np.linalg.norm(offsets, axis=1)
        distances = np.maximum(distances, 1.0e-12)
        weights = 1.0 / distances
        updated = (points * weights[:, None]).sum(axis=0) / weights.sum()
        if float(np.linalg.norm(updated - estimate)) <= tol:
            estimate = updated
            break
        estimate = updated
    return estimate


def _trim(points):
    """Drop single-view stragglers using a MAD gate around the geometric median."""
    if points.shape[0] < 8:
        return points
    center = _geometric_median(points)
    distances = np.linalg.norm(points - center, axis=1)
    median = float(np.median(distances))
    mad = float(np.median(np.abs(distances - median)))
    if mad <= 0.0:
        return points
    keep = distances <= median + 4.0 * mad
    trimmed = points[keep]
    if trimmed.shape[0] < max(_MIN_POINTS, 0.5 * points.shape[0]):
        return points
    return trimmed


# --------------------------------------------------------------------------- #
# local surface patch
# --------------------------------------------------------------------------- #
def _local_patch(points, index):
    offsets = points - points[index]
    squared = np.einsum("ij,ij->i", offsets, offsets)
    count = int(points.shape[0])
    k = min(_NEIGHBOURS, count)
    order = np.lexsort((np.arange(count), squared))[:k]
    patch = points[np.sort(order)]
    if patch.shape[0] < 4:
        return None
    centered = patch - patch.mean(axis=0)
    covariance = (centered.T @ centered) / float(patch.shape[0])
    values, vectors = np.linalg.eigh(covariance)
    total = float(values.sum())
    if total <= 0.0:
        return None
    normal = _unit(vectors[:, 0], "patch normal")
    planarity = float(values[0] / total)
    if float(normal[2]) < 0.0:
        normal = -normal  # orient the patch normal upward (visible top-facing side)
    return dict(patch=patch, normal=normal, planarity=planarity)


def _closing_from_patch(patch, approach):
    centered = patch - patch.mean(axis=0)
    projected = centered - np.outer(centered @ approach, approach)
    covariance = (projected.T @ projected) / float(max(patch.shape[0], 1))
    values, vectors = np.linalg.eigh(covariance + 1.0e-15 * np.eye(3))
    for column in np.argsort(values):
        candidate = vectors[:, int(column)]
        candidate = candidate - float(np.dot(candidate, approach)) * approach
        if float(np.linalg.norm(candidate)) > 1.0e-6:
            return _unit(candidate, "closing axis")
    fallback = np.cross(approach, _WORLD_UP)
    if float(np.linalg.norm(fallback)) < 1.0e-6:
        fallback = np.cross(approach, np.array([1.0, 0.0, 0.0]))
    return _unit(fallback, "closing axis")


# --------------------------------------------------------------------------- #
# hypothesis construction
# --------------------------------------------------------------------------- #
def _depth_from_anchor(anchor, target, approach, depth_cap, z_bottom):
    """Bounded approach depth past a measured anchor toward the medial target."""
    residual = -float(np.dot(np.asarray(anchor, dtype=float) - target, approach))
    cap = min(max(depth_cap, 0.0),
              (float(anchor[2]) - z_bottom) / max(-float(approach[2]), 1.0e-9))
    cap = max(cap, 0.0)
    depth = min(max(residual, 0.0), cap)
    return max(depth, min(_MIN_DEPTH_M, cap))


def _surface_grasp_point(points, target, approach, depth_cap, z_bottom):
    """Measured surface anchor plus the bounded approach depth closest to target."""
    offsets = points - target
    residual = -(offsets @ approach)
    caps = np.full(points.shape[0], max(depth_cap, 0.0), dtype=float)
    caps = np.minimum(caps, (points[:, 2] - z_bottom) / max(-float(approach[2]), 1.0e-9))
    caps = np.maximum(caps, 0.0)
    depth = np.clip(residual, 0.0, caps)
    depth = np.maximum(depth, np.minimum(_MIN_DEPTH_M, caps))
    grasp = points + depth[:, None] * approach
    distance = np.linalg.norm(grasp - target, axis=1)
    order = np.lexsort((np.arange(points.shape[0]), distance))
    return grasp[int(order[0])]


def _hypothesis(points, grasp, approach, closing, z_bottom, z_top,
                standoff, name, planarity, centre, char_size):
    approach = _unit(approach, "approach axis")
    if float(approach[2]) > -_MIN_APPROACH_DOWN:
        return None  # the approach would point upward or be too shallow
    closing = closing - float(np.dot(closing, approach)) * approach
    if float(np.linalg.norm(closing)) < 1.0e-6:
        return None
    closing = _unit(closing, "closing axis")

    along = points @ closing
    aperture = float(along.max() - along.min())
    if aperture < _APERTURE_MIN_M:
        return None  # the closing direction does not span a grippable cross-section

    grasp = np.asarray(grasp, dtype=float)
    if grasp[2] > z_top or grasp[2] < z_bottom:
        return None
    pregrasp = grasp - standoff * approach
    if pregrasp[2] < z_bottom - 1.0e-9:
        return None  # the approach corridor would cross the support

    tilt = float(math.acos(max(-1.0, min(1.0, float(np.dot(approach, _DOWN))))))
    centring = float(np.linalg.norm(grasp - centre))
    cost = (
        _WEIGHT_TILT * (tilt / (0.5 * math.pi))
        + _WEIGHT_CENTRE * (centring / max(char_size, 1.0e-6))
        + _WEIGHT_APERTURE * (aperture / _APERTURE_SCALE_M)
    )
    return dict(
        name=name,
        approach=approach,
        closing=closing,
        grasp=grasp,
        pregrasp=pregrasp,
        planarity=float(planarity),
        aperture=aperture,
        cost=float(cost),
    )


def run(inputs):
    if not isinstance(inputs, dict):
        raise ValueError("input_contract_error: inputs must be an object")

    points_all = _points(inputs.get("object_points"))
    center = _vector(inputs.get("object_center_world"), 3, "object_center_world")
    obb_rotation = _rotation_wxyz(inputs.get("object_orientation_wxyz"))

    label = inputs.get("target_label")
    if not isinstance(label, str) or not label.strip():
        raise ValueError("input_contract_error: target_label must be a non-empty string")

    try:
        standoff = float(inputs.get("pregrasp_standoff_m"))
    except (TypeError, ValueError) as exc:
        raise ValueError("input_contract_error: pregrasp_standoff_m must be a number") from exc
    if not math.isfinite(standoff) or standoff < _STANDOFF_MIN_M or standoff > _STANDOFF_MAX_M:
        raise ValueError("input_contract_error: pregrasp_standoff_m outside [0.03, 0.18]")

    raw_count = int(points_all.shape[0])
    raw_span = float(np.max(np.ptp(points_all, axis=0)))
    if raw_count < _MIN_POINTS or raw_span < _MIN_SPAN_M:
        return {
            "status": "no_geometry",
            "reason": (
                "observed surface for %r is too sparse or too small to decide a grasp "
                "(points=%d, max observed spread=%.4f m)" % (label.strip(), raw_count, raw_span)
            ),
        }

    points = _trim(points_all)
    count = int(points.shape[0])
    if count < _MIN_POINTS:
        return {
            "status": "no_geometry",
            "reason": "robust filtering left too few measured surface points (%d)" % count,
        }

    z_bottom = float(points[:, 2].min())
    z_top = float(points[:, 2].max())
    height = z_top - z_bottom
    if height <= 0.0:
        return {"status": "no_geometry", "reason": "observed surface has no vertical extent"}

    centre = _geometric_median(points)
    char_size = float(np.max(np.ptp(points, axis=0)))
    if not math.isfinite(char_size) or char_size < _MIN_SPAN_M:
        return {"status": "no_geometry", "reason": "observed surface spread is too small to grasp"}

    depth_cap = min(_MAX_DEPTH_M, 0.25 * height)

    hypotheses = []

    # (a) canonical top-down hypothesis: measured anchor plus bounded depth --- #
    top_grasp = _surface_grasp_point(points, centre, _DOWN, depth_cap, z_bottom)
    extents = [
        float((points @ obb_rotation[:, i]).max() - (points @ obb_rotation[:, i]).min())
        for i in range(3)
    ]
    top_closing = None
    for axis_index in np.argsort(np.asarray(extents, dtype=float)):
        projected = obb_rotation[:, int(axis_index)] - float(
            np.dot(obb_rotation[:, int(axis_index)], _DOWN)) * _DOWN
        if float(np.linalg.norm(projected)) > 1.0e-6:
            top_closing = _unit(projected, "closing axis")
            break
    if top_closing is None:
        top_closing = np.array([1.0, 0.0, 0.0], dtype=float)
    top_hypothesis = _hypothesis(points, top_grasp, _DOWN, top_closing,
                                 z_bottom, z_top, standoff, "top_down_medial", 0.0,
                                 centre, char_size)
    if top_hypothesis is not None:
        hypotheses.append(top_hypothesis)

    # (b) normal-aligned hypotheses on top-facing planar patches -------------- #
    if count <= _PATCH_MAX_POINTS:
        indices = list(range(count))
    else:
        indices = sorted({int(round(v)) for v in np.linspace(0, count - 1, _PATCH_SCAN)})
    for index in indices:
        patch = _local_patch(points, index)
        if patch is None or patch["planarity"] > _MAX_PLANARITY:
            continue
        normal = patch["normal"]
        if float(normal[2]) < _MIN_APPROACH_DOWN:
            continue  # not a top-facing patch: the gripper would come from the side
        approach = _unit(-normal, "approach axis")
        closing = _closing_from_patch(patch["patch"], approach)
        anchor = points[index]
        step = _depth_from_anchor(anchor, centre, approach, depth_cap, z_bottom)
        candidate = _hypothesis(points, anchor + step * approach, approach, closing,
                                z_bottom, z_top, standoff, "normal_aligned_%d" % index,
                                patch["planarity"], centre, char_size)
        if candidate is not None:
            hypotheses.append(candidate)

    if not hypotheses:
        return {
            "status": "no_geometry",
            "reason": (
                "no admissible parallel-jaw hypothesis for %r: no top-facing patch or "
                "candidate satisfies the approach, aperture and support-height gates"
                % label.strip()
            ),
        }

    hypotheses.sort(key=lambda h: (round(h["cost"], 12), h["name"]))
    chosen = hypotheses[0]

    closing = _unit(chosen["closing"] - float(np.dot(chosen["closing"], chosen["approach"])) * chosen["approach"],
                    "closing axis")
    binormal = _unit(np.cross(chosen["approach"], closing), "binormal axis")
    tcp_rotation = np.column_stack([chosen["approach"], closing, binormal])
    quaternion = _quaternion_xyzw(tcp_rotation)
    grasp = np.asarray(chosen["grasp"], dtype=float)
    pregrasp = grasp - standoff * chosen["approach"]

    values = np.concatenate([grasp, quaternion, chosen["approach"], closing, pregrasp])
    if not np.all(np.isfinite(values)):
        raise ValueError("grasp_decision_error: non-finite decision value")

    return {
        "grasp_position": [float(v) for v in grasp],
        "grasp_quaternion_xyzw": [float(v) for v in quaternion],
        "approach_axis": [float(v) for v in chosen["approach"]],
        "closing_axis": [float(v) for v in closing],
        "pregrasp_position": [float(v) for v in pregrasp],
        "pregrasp_standoff_m": float(standoff),
    }
