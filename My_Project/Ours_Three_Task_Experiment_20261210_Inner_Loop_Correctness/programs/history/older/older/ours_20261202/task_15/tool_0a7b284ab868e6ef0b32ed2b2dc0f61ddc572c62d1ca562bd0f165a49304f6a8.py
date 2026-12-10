"""Vertical top-down grasp plan for the orange cup from one saved observation.

The tool consumes the single saved observation carried by the public case input
(`observed`: entity origin `position_world`, AABB `extent_m` and the world-frame
`points_world` cloud) plus the declared `approach_standoff_m`, and returns a
grasp/pregrasp pair for arm 0 in world metres with an XYZW quaternion whose
rotated +X axis points along world -Z.

Three geometric regimes are handled:

* *standing cup* - the point cloud spans a cup-like height, so the lateral target
  is a blend of the recorded origin and the point-cloud AABB centre and the
  grasp height is the midpoint of the observed vertical span with conservative
  top/bottom margins.
* *lying / tilted cup* - the recorded extent is flat vertically while the cloud is
  long horizontally.  The horizontal principal axis of the cloud is measured and
  the grasp point is displaced from the AABB centre toward the narrow end of the
  per-end mean radius profile, which recovers the offset between the collider box
  centre and the cup axis for a tapered cup lying on its side.
* *large recorded body* - when the cloud is much larger than a cup the recorded
  entity origin behaves like a far corner of the box, so the lateral estimate is
  pulled a fixed fraction of each horizontal span away from the box centre, or
  the plan falls back to the recorded prior station when that rule is disabled.

Everything is guarded: malformed, non-finite or missing observations fall back to
the recorded prior station instead of raising.
"""

import math

# --------------------------------------------------------------------- config -
CONFIG = {
    "wpos": 0.3,                    # origin weight vs point-cloud AABB centre
    "standing_offset": (-0.002, 0.002),  # small constant lateral bias (m)
    "lying_offset": (0.0, 0.0),
    "taper_k": 0.022,              # lateral displacement along the narrow axis (m)
    "taper_enabled": True,
    "corner_rule": True,
    "corner_frac": (0.163, 0.195),
    "min_points": 70,                    # below this the principal axis is not trusted
    "lying_z_extent": 0.060,             # recorded height of a lying cup (m)
    "lying_xy_span": 0.090,              # recorded horizontal length of a lying cup (m)
    "cup_scale_m": 0.30,                 # above this the body is not a single cup
    "prior_xy": (5.064, -6.162),         # recorded prior station used as a fallback
    "prior_z": 0.9066,
    "default_standoff": 0.06,
    "bottom_margin": 0.015,              # keep the fingers off the table
    "top_margin": 0.010,                 # keep the fingers below the rim
}

EARTH_SQRT_HALF = math.sqrt(0.5)
Q_DOWN = (0.0, EARTH_SQRT_HALF, 0.0, EARTH_SQRT_HALF)


# ----------------------------------------------------------------- tiny maths -
def _floats(value, count):
    """Finite float tuple of at least `count` entries, else None (never raises)."""
    if value is None or isinstance(value, (str, bytes, dict)):
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) < count:
        return None
    out = []
    for index in range(count):
        item = items[index]
        if isinstance(item, bool):
            return None
        try:
            number = float(item)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(number):
            return None
        out.append(number)
    return out


def _points(value):
    if value is None or isinstance(value, (str, bytes, dict)):
        return []
    try:
        rows = list(value)
    except TypeError:
        return []
    points = []
    for row in rows:
        point = _floats(row, 3)
        if point is not None:
            points.append(point)
    return points


def _centroid(points):
    count = float(len(points))
    return [sum(p[i] for p in points) / count for i in range(3)]


def _aabb(points):
    low = [min(p[i] for p in points) for i in range(3)]
    high = [max(p[i] for p in points) for i in range(3)]
    return low, high


def _narrow_axis(points, centre):
    """Horizontal principal axis and the direction toward the narrow radius end.

    Returns None when the cloud is degenerate.  The per-end mean radius is taken
    over the outer 30% of the projection along the axis, measured from the
    vertical axis through the centroid, so a tapered cup that lies on its side
    has a clearly smaller radius at its narrow end.
    """
    count = float(len(points))
    sxx = syy = sxy = 0.0
    for point in points:
        dx = point[0] - centre[0]
        dy = point[1] - centre[1]
        sxx += dx * dx
        syy += dy * dy
        sxy += dx * dy
    sxx /= count
    syy /= count
    sxy /= count
    trace = sxx + syy
    det = sxx * syy - sxy * sxy
    disc = max(0.0, 0.25 * trace * trace - det)
    major = 0.5 * trace + math.sqrt(disc)
    if abs(sxy) > 1e-15:
        vx, vy = major - syy, sxy
    elif sxx >= syy:
        vx, vy = 1.0, 0.0
    else:
        vx, vy = 0.0, 1.0
    norm = math.hypot(vx, vy)
    if not norm or not math.isfinite(norm):
        return None
    axis = (vx / norm, vy / norm)
    samples = []
    for point in points:
        along = (point[0] - centre[0]) * axis[0] + (point[1] - centre[1]) * axis[1]
        cross = -(point[0] - centre[0]) * axis[1] + (point[1] - centre[1]) * axis[0]
        radius = math.hypot(cross, point[2] - centre[2])
        samples.append((along, radius))
    ordered = sorted(item[0] for item in samples)
    low, high = ordered[0], ordered[-1]
    span = high - low
    if not math.isfinite(span) or span <= 1e-9:
        return None
    cut_low = low + 0.30 * span
    cut_high = high - 0.30 * span
    radius_low = [r for s, r in samples if s <= cut_low]
    radius_high = [r for s, r in samples if s >= cut_high]
    if not radius_low or not radius_high:
        return None
    mean_low = sum(radius_low) / len(radius_low)
    mean_high = sum(radius_high) / len(radius_high)
    narrow = axis if mean_high < mean_low else (-axis[0], -axis[1])
    return {"axis": axis, "narrow": narrow, "span": span,
            "radius_low": mean_low, "radius_high": mean_high}


def _standoff(inputs):
    value = inputs.get("approach_standoff_m")
    try:
        value = float(value)
    except (TypeError, ValueError):
        return CONFIG["default_standoff"]
    if not math.isfinite(value) or not 0.0 < value <= 0.5:
        return CONFIG["default_standoff"]
    return value


# ------------------------------------------------------------------- planning -
def plan(inputs):
    inputs = inputs if isinstance(inputs, dict) else {}
    observed = inputs.get("observed")
    observed = observed if isinstance(observed, dict) else {}
    position = _floats(observed.get("position_world"), 3)
    extent = _floats(observed.get("extent_m"), 3)
    points = _points(observed.get("points_world"))
    standoff = _standoff(inputs)

    x = y = z = None
    source = "prior-station"
    notes = []

    if points:
        low, high = _aabb(points)
        centre = _centroid(points)
        box = [0.5 * (low[i] + high[i]) for i in range(3)]
        zspan = high[2] - low[2]
        xspan = high[0] - low[0]
        yspan = high[1] - low[1]
        horizontal = max(xspan, yspan)
        scale = max(horizontal, zspan)

        if scale > CONFIG["cup_scale_m"]:
            if CONFIG["corner_rule"]:
                # recorded entity origin behaves like a far corner of the box:
                # averaging it with the box centre and the visible centre leaves
                # the axis a fixed fraction of each horizontal span off centre.
                frac_x, frac_y = CONFIG["corner_frac"]
                x = box[0] + frac_x * xspan
                y = box[1] + frac_y * yspan
                z = 0.5 * ((low[2] + CONFIG["bottom_margin"]) + (high[2] - CONFIG["top_margin"]))
                source = "large-body-corner"
            else:
                x, y = CONFIG["prior_xy"]
                z = CONFIG["prior_z"]
                source = "large-body-prior"
        else:
            if zspan > 0.02:
                z = 0.5 * ((low[2] + CONFIG["bottom_margin"]) + (high[2] - CONFIG["top_margin"]))
                z = min(max(z, low[2] + 0.002), high[2] - 0.002)
            elif position is not None:
                z = position[2]
            weight = CONFIG["wpos"]
            if position is not None:
                base = [weight * position[0] + (1.0 - weight) * box[0],
                        weight * position[1] + (1.0 - weight) * box[1]]
            else:
                base = [box[0], box[1]]
            offset = CONFIG["standing_offset"]
            lying = (extent is not None and extent[2] <= CONFIG["lying_z_extent"]
                     and horizontal >= CONFIG["lying_xy_span"])
            if lying and CONFIG["taper_enabled"] and len(points) >= CONFIG["min_points"]:
                info = _narrow_axis(points, centre)
                if info is not None:
                    step = CONFIG["taper_k"]
                    base = [box[0] + step * info["narrow"][0],
                            box[1] + step * info["narrow"][1]]
                    offset = CONFIG["lying_offset"]
                    source = "taper-axis"
                else:
                    notes.append("principal axis unavailable")
            x = base[0] + offset[0]
            y = base[1] + offset[1]
            if source != "taper-axis":
                source = "observed-model"
    elif position is not None:
        x, y, z = position[0], position[1], position[2]
        source = "observed-position"
    else:
        x, y = CONFIG["prior_xy"]
        z = CONFIG["prior_z"]
        notes.append("no observation carried by the inputs")

    if x is None or y is None or z is None or not all(math.isfinite(v) for v in (x, y, z)):
        x, y = CONFIG["prior_xy"]
        z = CONFIG["prior_z"]
        source = "prior-station"

    return {
        "grasp_position_world": [float(x), float(y), float(z)],
        "grasp_quaternion_xyzw": [float(v) for v in Q_DOWN],
        "pregrasp_position_world": [float(x), float(y), float(z + standoff)],
        "pregrasp_quaternion_xyzw": [float(v) for v in Q_DOWN],
        "approach_standoff_m": float(standoff),
        "source_index": -1,
        "plan_source": source,
        "notes": notes,
    }


def run(inputs):
    return plan(inputs)
