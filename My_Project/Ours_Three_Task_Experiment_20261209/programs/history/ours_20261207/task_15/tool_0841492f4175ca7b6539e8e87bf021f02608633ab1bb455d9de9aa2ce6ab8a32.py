"""Prompt-selected SAM3 detection audit (numpy matrix implementation).

Frozen contract (p01, perception): for one recorded ``get_object_pose``
detection decide, by the declared class-conditional rule, whether the
segmented world cloud plus OBB extent is an admissible grasp target
(cup class) or container (container class), name the first failing rule and
report the descriptors the caller needs.

Frames/units: world-frame metres, no frame conversion, no angles, point
order irrelevant.  ``obb_center_world`` is accepted by the input schema but
deliberately not consumed: the contract states the OBB placement inside that
box is not part of the contract, so only the cloud and the extents carry
information for the decision and the descriptors.
"""

from __future__ import annotations

import numpy as np

# Declared rule constants (inclusive comparisons).
CUP_MIN_POINTS = 18
CUP_MAX_EXTENT_M = 0.16
CONTAINER_MIN_POINTS = 60
CONTAINER_MAX_EXTENT_M = 0.95
MIN_EXTENT_M = 0.004

CUP_TOKENS = ("cup", "mug")
CONTAINER_TOKENS = ("cabinet", "box")

CLASS_CUP = "cup"
CLASS_CONTAINER = "container"


def _fields(inputs):
    """Read the four declared input fields from a mapping or attribute record."""
    if isinstance(inputs, dict):
        return inputs
    if hasattr(inputs, "keys"):
        return {key: inputs[key] for key in inputs.keys()}
    return {name: getattr(inputs, name, None) for name in
            ("label", "points", "obb_center_world", "obb_extent_m")}


def classify_label(label):
    """Declared class rule: 'cup'/'mug' -> cup, else 'cabinet'/'box' -> container."""
    if not isinstance(label, str):
        return None
    text = label.strip().lower()
    if not text:
        return None
    if any(token in text for token in CUP_TOKENS):
        return CLASS_CUP
    if any(token in text for token in CONTAINER_TOKENS):
        return CLASS_CONTAINER
    return None


def _finite_matrix(points):
    """(N,3) float64 view of the finite rows; None when nothing is measurable."""
    try:
        matrix = np.asarray(points, dtype=np.float64)
    except (TypeError, ValueError):
        return np.zeros((0, 3), dtype=np.float64)
    if matrix.ndim != 2 or matrix.shape[1] != 3:
        return np.zeros((0, 3), dtype=np.float64)
    keep = np.isfinite(matrix).all(axis=1)
    return matrix[keep]


def cloud_summary(points):
    """Return (n_points, centroid_world) over the finite cloud rows."""
    matrix = _finite_matrix(points)
    count = int(matrix.shape[0])
    if count == 0:
        return count, None
    centroid = matrix.mean(axis=0)
    return count, [float(centroid[0]), float(centroid[1]), float(centroid[2])]


def extent_summary(extent):
    """Return (max_extent_m, min_extent_m); (None, None) when unmeasurable."""
    if extent is None:
        return None, None
    try:
        values = np.asarray(extent, dtype=np.float64).ravel()
    except (TypeError, ValueError):
        return None, None
    if values.size != 3 or not bool(np.isfinite(values).all()):
        return None, None
    return float(values.max()), float(values.min())


def decide(kind, count, max_extent, min_extent):
    """First failing rule in the declared priority order, else 'ok'."""
    if kind is None:
        return "class_not_requested"
    if kind == CLASS_CUP:
        required_points, allowed_extent = CUP_MIN_POINTS, CUP_MAX_EXTENT_M
    else:
        required_points, allowed_extent = CONTAINER_MIN_POINTS, CONTAINER_MAX_EXTENT_M
    if count < required_points:
        return "insufficient_points"
    if max_extent > allowed_extent:
        return "extent_too_large"
    if min_extent < MIN_EXTENT_M:
        return "degenerate_extent"
    return "ok"


def run(inputs):
    """Audit one recorded detection.  Pure deterministic geometry, no I/O."""
    fields = _fields(inputs)
    label = fields.get("label")
    points = fields.get("points")

    # Null cloud == the recorded call returned five Nones: no measurement claim.
    if points is None:
        return {"error_code": "no_detection"}

    count, centroid = cloud_summary(points)
    max_extent, min_extent = extent_summary(fields.get("obb_extent_m"))

    if max_extent is None or min_extent is None:
        # Cloud present but the OBB extent is absent/non-finite: the size rules
        # cannot be applied, so the decision is declared unmeasured.
        return {
            "accepted": None,
            "reason_code": "unmeasured",
            "n_points": None,
            "max_extent_m": None,
            "centroid_world": None,
        }

    reason_code = decide(classify_label(label), count, max_extent, min_extent)
    return {
        "accepted": reason_code == "ok",
        "reason_code": reason_code,
        "n_points": int(count),
        "max_extent_m": float(max_extent),
        "centroid_world": centroid,
    }
