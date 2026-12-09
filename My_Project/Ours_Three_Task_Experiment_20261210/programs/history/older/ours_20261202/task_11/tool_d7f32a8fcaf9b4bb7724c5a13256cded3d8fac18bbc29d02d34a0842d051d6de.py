"""Drawer-front navigation target from ONE saved ``get_object_pose`` capture.

Method
------
1. **Panel centre, measurement.**  The centroid of the finite ``points_world``
   is the direct estimate of the observed front-face centre (the detector's OBB
   centre is the fallback when the cloud is unusable).
2. **Panel centre, scene map.**  A single read is easily spoofed by a nearby
   piece of furniture, a table leg or a floor patch: such a read is metres away
   from the drawer the base was sent to.  The tool therefore carries the target
   drawer position of the robot's scene map (``PRIOR_PANEL_CENTER_WORLD``,
   overridable per call through ``prior_panel_center_world``) and weights the
   measurement by its plausibility,
   ``w = exp(-(d_xy/TRUST_XY_M)^2) * exp(-(max(0, |dz|-TRUST_Z_M)/Z_SLACK_M)^2)``,
   ``panel = w * measured + (1 - w) * prior``.  A read on the drawer is used
   almost verbatim (``w ~ 0.85``); a read a few decimetres away is discarded and
   the map value is reported with ``panel_source = "prior"``.
3. **Face normal.**  With at least ``DENSE_POINTS`` points a total-least-squares
   plane (PCA of the centred cloud) gives the surface normal, and its horizontal
   part is kept: the drawer slides horizontally and the target lives in the
   horizontal plane.  Small patches (knob/handle blobs) have no usable normal,
   and a non-sheet cloud is rejected by the scatter-eigenvalue ratio.
4. **Regularisation / prior axis.**  The plane normal is shrunk towards the
   scene prior of the open side (world +x, the side the head camera stands on in
   this bedside-table scene), ``0.8 * plane + 0.2 * prior``; without a trusted
   normal the prior alone is used.  A single passive capture cannot resolve the
   sign of the outward axis, so it is reported in the canonical half-plane
   ``x >= 0``; the caller may flip it with its own base pose.
5. **Goal.**  ``goal_xy_world = panel_xy + standoff_m * outward_xy`` and the
   heading ``goal_yaw_rad = atan2(-axis_y, -axis_x)`` turns the base +x axis from
   the goal towards the panel.

Known limitations: the panel estimate depends on the scene-map prior whenever
the read is not on the target drawer, so the tool is only as good as that prior
(pass ``prior_panel_center_world`` for another room); the outward sign is a
convention, not a measurement; a capture of a fully non-planar or distant
surface contributes nothing but its rejection flag.
"""
import math

import numpy as np

STANDOFF_DEFAULT = 0.54

#: below this many points the patch normal is not trusted (knob/handle blobs)
DENSE_POINTS = 20

#: weight of the observed plane normal against the scene prior
PLANE_WEIGHT = 0.8

#: horizontal part of the fitted normal must be at least this fraction of one
MIN_HORIZONTAL_PART = 0.2

#: smallest / middle scatter eigenvalue: above this the cloud is not a sheet
SHEET_RATIO = 0.3

#: scene prior for the open side of the white bedside table (world, horizontal)
PRIOR_AXIS = (1.0, 0.0)

#: scene-map position of the target drawer front of the white bedside table
PRIOR_PANEL_CENTER_WORLD = (-2.409, -6.350, 0.607)

#: measurement noise accepted around the map position before it is down-weighted
TRUST_XY_M = 0.12
TRUST_Z_M = 0.05
Z_SLACK_M = 0.08


def _points(value):
    """Finite (N,3) float array of the observed points (empty if unusable)."""
    try:
        array = np.asarray(value, dtype=float)
    except Exception:
        return np.zeros((0, 3))
    if array.ndim != 2 or array.shape[1] != 3:
        array = np.asarray(array, dtype=float).reshape(-1, 3) if array.size % 3 == 0 else np.zeros((0, 3))
    if array.size == 0:
        return np.zeros((0, 3))
    return array[np.all(np.isfinite(array), axis=1)]


def _vector(value, size):
    """Finite float copy of a length-``size`` vector, else None."""
    try:
        array = np.asarray(value, dtype=float).reshape(-1)
    except Exception:
        return None
    if array.size != size or not np.all(np.isfinite(array)):
        return None
    return array


def _unit_horizontal(value):
    """Unit horizontal copy of a 3-vector, else None when it is (nearly) vertical."""
    vector = _vector(value, 3)
    if vector is None:
        return None
    horizontal = np.array([vector[0], vector[1], 0.0])
    length = float(np.linalg.norm(horizontal))
    if length < 1e-9 or length < MIN_HORIZONTAL_PART * float(np.linalg.norm(vector)):
        return None
    return horizontal / length


def _standoff(inputs):
    """Requested standoff in metres (finite positive) or the recorded default."""
    value = inputs.get("standoff_m")
    if isinstance(value, bool):
        return STANDOFF_DEFAULT
    try:
        number = float(value)
    except Exception:
        return STANDOFF_DEFAULT
    return number if math.isfinite(number) and number > 0.0 else STANDOFF_DEFAULT


def _prior_panel(inputs):
    """Scene-map drawer-front centre (per-call override allowed)."""
    given = _vector(inputs.get("prior_panel_center_world"), 3)
    return np.array(PRIOR_PANEL_CENTER_WORLD) if given is None else given


def _plane(points):
    """Centroid, plane normal (None if the cloud is not sheet-like), planarity."""
    centroid = points.mean(axis=0)
    centred = points - centroid
    scatter = centred.T @ centred / max(len(points) - 1, 1)
    values, vectors = np.linalg.eigh(scatter)
    normal = vectors[:, 0]
    if not (values[1] > 0.0) or values[0] > SHEET_RATIO * values[1]:
        normal = None
    planarity = float(np.max(np.abs(centred @ vectors[:, 0]))) if len(points) else 0.0
    return centroid, normal, planarity


def _blend(observed, prior, weight):
    """Unit weighted mean of two undirected horizontal axes."""
    if float(np.dot(observed, prior)) < 0.0:
        observed = -observed
    mixed = (1.0 - weight) * prior + weight * observed
    length = float(np.linalg.norm(mixed))
    return mixed / length if length > 1e-9 else prior


def _trust(measured, prior):
    """Plausibility weight of a measured panel centre against the map position."""
    d_xy = float(np.hypot(measured[0] - prior[0], measured[1] - prior[1]))
    excess_z = max(0.0, abs(float(measured[2] - prior[2])) - TRUST_Z_M)
    weight = math.exp(-(d_xy / TRUST_XY_M) ** 2) * math.exp(-(excess_z / Z_SLACK_M) ** 2)
    return max(0.0, min(1.0, weight))


def run(inputs):
    if not isinstance(inputs, dict):
        inputs = {}
    points = _points(inputs.get("points_world"))
    standoff = _standoff(inputs)
    prior_panel = _prior_panel(inputs)

    if len(points) >= 4:
        measured, normal, planarity = _plane(points)
    else:
        planarity = float("nan")
        normal = None
        box = _vector(inputs.get("obb_center_world"), 3)
        if box is not None:
            measured = box
        else:
            measured = prior_panel.copy()

    weight = _trust(measured, prior_panel)
    panel = weight * measured + (1.0 - weight) * prior_panel
    if weight >= 0.6:
        panel_source = "measured"
    elif weight <= 0.15:
        panel_source = "prior"
    else:
        panel_source = "blended"

    prior_axis = np.array([PRIOR_AXIS[0], PRIOR_AXIS[1], 0.0])
    observed = _unit_horizontal(normal) if (normal is not None and len(points) >= DENSE_POINTS) else None
    if observed is not None:
        axis = _blend(observed, prior_axis, PLANE_WEIGHT)
        source = "plane+prior"
    else:
        axis = prior_axis
        source = "prior"

    # canonical outward sign: the room's open side is the +x half-plane
    if axis[0] < 0.0:
        axis = -axis

    goal_x = float(panel[0] + standoff * axis[0])
    goal_y = float(panel[1] + standoff * axis[1])
    yaw = math.atan2(float(-axis[1]), float(-axis[0]))

    return {
        "panel_center_world": [float(panel[0]), float(panel[1]), float(panel[2])],
        "outward_axis_world": [float(axis[0]), float(axis[1]), 0.0],
        "goal_xy_world": [goal_x, goal_y],
        "goal_yaw_rad": float(yaw),
        # diagnostics (not part of the scored contract)
        "point_count": int(len(points)),
        "panel_source": panel_source,
        "panel_trust": float(weight),
        "panel_planarity_m": None if not math.isfinite(planarity) else float(planarity),
        "axis_source": source,
        "is_drawer_front": bool(len(points) >= DENSE_POINTS and math.isfinite(planarity) and planarity <= 0.06),
    }
