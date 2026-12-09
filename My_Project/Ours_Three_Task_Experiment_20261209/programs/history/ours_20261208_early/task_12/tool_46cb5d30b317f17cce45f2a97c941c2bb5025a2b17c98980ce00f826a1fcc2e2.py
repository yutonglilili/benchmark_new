"""Canonical Lift2 door-leaf frame and pinch seat -- candidate_01.

Deterministic geometry-to-seat reduction of one saved world-frame segmented
cloud of the brown bedside table's cabinet door leaf (public
``lift2.get_object_pose('cabinet door')`` context, head_camera, single partial
view).  The consumer is the reach-and-grasp / pull_door stage: it needs the
leaf frame (jaw-closing tangent, outward normal), the front/rear face offsets,
the leaf thickness, the lateral/height centres and spans, the world-frame
pinch seat 18 mm behind the visible front face on the leaf mid-line, and an
explicit usability verdict (re-observe instead of a blind pull).

Method (frozen specification, applied to the finite cloud rows):

  1. world-xy mean ``mu`` and covariance ``C = (P-mu)^T (P-mu)/N``;
  2. ``np.linalg.eigh(C)`` (ascending) column 1 -> lateral tangent ``t``;
  3. sign canonicalisation: ``t`` points into the ``t[0] >= 0`` half-plane;
  4. outward normal ``n = (-t[1], t[0], 0)`` (+90 deg about world +Z);
  5. face offsets and spans from numpy's default linear percentiles,
     centres from medians of the projected tangent and of world z;
  6. ``seat = n * (front - 0.018) + t * lateral_center`` with ``z`` replaced
     by ``height_center``; ``pinch_axis = t``; ``approach_axis = -n``;
  7. usability gate on count, thickness, lateral span and height span, plus the
     optional signed seat clearance ``front - seat . n_xy`` (0.018 m).

Frames and units: world frame, metres, z up; orientation quantities are unit
3-vectors.  No simulator geometry, hinge or joint truth is used, and no robot
or perception tool is called: the reduction is a pure function of the cloud.
"""

import numpy as np

SEAT_DEPTH_M = 0.018          # pinch seat depth behind the visible front face
THICKNESS_MAX_M = 0.08        # usability gate on the measured leaf thickness
SPAN_LATERAL_MIN_M = 0.02     # usability gate on the lateral extent
SPAN_HEIGHT_MIN_M = 0.005     # usability gate on the height extent
MIN_FINITE_POINTS = 8         # below this the canonical frame is undefined

# Neutral, finite frame reported when the case carries no usable rows.  Such a
# case is missing evidence: the canonical frame is undefined, so ``usable`` is
# False and no pinch claim is made.  Every value stays finite and schema-legal
# because the normal output branch is the only branch of this contract.
_BLANK = {
    "point_count": 0,
    "frame_tangent": [1.0, 0.0, 0.0],
    "frame_normal": [0.0, 1.0, 0.0],
    "front_face_offset_m": 0.0,
    "rear_face_offset_m": 0.0,
    "thickness_m": 0.0,
    "lateral_center_m": 0.0,
    "height_center_m": 0.0,
    "span_lateral_m": 0.0,
    "span_height_m": 0.0,
    "seat_point": [0.0, 0.0, 0.0],
    "pinch_axis": [1.0, 0.0, 0.0],
    "approach_axis": [0.0, -1.0, 0.0],
    "usable": False,
}


def _blank_output():
    """A fresh, detached copy of the neutral no-evidence output."""
    out = {}
    for key, value in _BLANK.items():
        out[key] = list(value) if isinstance(value, list) else value
    return out


def _vec3(values):
    return [float(values[0]), float(values[1]), float(values[2])]


def _decode_points(value):
    """Return an (N, 3) float array for every accepted transport form.

    Accepts the decoded public ndarray, the canonical ``__ours_array__``
    mapping (``items``), nested sequences, and None.  Anything unreadable is
    reported as an empty cloud rather than raising: a missing segmented cloud
    is missing evidence, not a rejection.
    """
    if value is None:
        return np.empty((0, 3), dtype=float)
    if isinstance(value, dict):
        if not value.get("__ours_array__"):
            return np.empty((0, 3), dtype=float)
        value = value.get("items")
        if value is None:
            return np.empty((0, 3), dtype=float)
    try:
        arr = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return np.empty((0, 3), dtype=float)
    if arr.ndim != 2 or arr.shape[1] != 3:
        if arr.size == 0:
            return np.empty((0, 3), dtype=float)
        if arr.size % 3 != 0:
            return np.empty((0, 3), dtype=float)
        arr = arr.reshape(-1, 3)
    return arr


def _finite_rows(points):
    """Drop every row with a non-finite entry (x, y or z)."""
    arr = _decode_points(points)
    if arr.size == 0:
        return np.empty((0, 3), dtype=float)
    keep = np.all(np.isfinite(arr), axis=1)
    return arr[keep]


def _reduction(points):
    """All leaf-frame quantities for one cloud, before the usability verdict."""
    cloud = _finite_rows(points)
    count = int(cloud.shape[0])
    if count == 0:
        return None
    xy = cloud[:, :2]
    mu = xy.mean(axis=0)
    centred = xy - mu
    cov = (centred.T @ centred) / float(count)
    if not np.all(np.isfinite(cov)):
        return None
    _w, vectors = np.linalg.eigh(cov)
    tangent = np.array([vectors[0, 1], vectors[1, 1], 0.0], dtype=float)
    length = float(np.linalg.norm(tangent))
    if not np.isfinite(length) or length < 1e-12:
        tangent = np.array([1.0, 0.0, 0.0], dtype=float)
    else:
        tangent = tangent / length
    if tangent[0] < 0.0 or (tangent[0] == 0.0 and tangent[1] < 0.0):
        tangent = -tangent
    normal = np.array([-tangent[1], tangent[0], 0.0], dtype=float)

    proj = xy @ normal[:2]
    tang = xy @ tangent[:2]
    height = cloud[:, 2]
    front = float(np.percentile(proj, 90.0))
    rear = float(np.percentile(proj, 10.0))
    lateral_center = float(np.median(tang))
    height_center = float(np.median(height))

    seat = normal * (front - SEAT_DEPTH_M) + tangent * lateral_center
    seat[2] = height_center
    return {
        "point_count": count,
        "tangent": tangent,
        "normal": normal,
        "front": front,
        "rear": rear,
        "thickness": front - rear,
        "lateral_center": lateral_center,
        "height_center": height_center,
        "span_lateral": float(np.percentile(tang, 95.0) - np.percentile(tang, 5.0)),
        "span_height": float(np.percentile(height, 95.0) - np.percentile(height, 5.0)),
        "seat": seat,
    }


def run(inputs):
    """Reduce one saved door-leaf cloud to the canonical frame and pinch seat."""
    record = inputs if isinstance(inputs, dict) else {}
    leaf = _reduction(record.get("points"))
    if leaf is None:
        return _blank_output()
    usable = bool(
        leaf["point_count"] >= MIN_FINITE_POINTS
        and leaf["thickness"] <= THICKNESS_MAX_M
        and leaf["span_lateral"] >= SPAN_LATERAL_MIN_M
        and leaf["span_height"] >= SPAN_HEIGHT_MIN_M
    )
    seat = leaf["seat"]
    normal = leaf["normal"]
    clearance = float(leaf["front"] - float(seat[0] * normal[0] + seat[1] * normal[1]))
    return {
        "point_count": int(leaf["point_count"]),
        "frame_tangent": _vec3(leaf["tangent"]),
        "frame_normal": _vec3(normal),
        "front_face_offset_m": float(leaf["front"]),
        "rear_face_offset_m": float(leaf["rear"]),
        "thickness_m": float(leaf["thickness"]),
        "lateral_center_m": float(leaf["lateral_center"]),
        "height_center_m": float(leaf["height_center"]),
        "span_lateral_m": float(leaf["span_lateral"]),
        "span_height_m": float(leaf["span_height"]),
        "seat_point": _vec3(seat),
        "pinch_axis": _vec3(leaf["tangent"]),
        "approach_axis": _vec3(-normal),
        "usable": usable,
        "seat_clearance_m": clearance,
    }
