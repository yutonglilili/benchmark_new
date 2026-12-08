"""Exact point-cloud to Lift2 top-down grasp frame conversion (pure Python).

The recorded partial-view OBB centre, OBB quaternion and OBB extent are
informational only: the grasp frame is rebuilt from the segmented world point
cloud by the declared recipe.  Only the Python standard library is used.
"""

import math


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _quat_xyzw_from_matrix(r):
    """Shepperd's largest-component method, returning a unit (x, y, z, w)."""
    r00, r01, r02 = r[0]
    r10, r11, r12 = r[1]
    r20, r21, r22 = r[2]
    trace = r00 + r11 + r22
    if trace > 0.0:
        s = math.sqrt(trace + 1.0) * 2.0
        qw = 0.25 * s
        qx = (r21 - r12) / s
        qy = (r02 - r20) / s
        qz = (r10 - r01) / s
    elif r00 > r11 and r00 > r22:
        s = math.sqrt(1.0 + r00 - r11 - r22) * 2.0
        qw = (r21 - r12) / s
        qx = 0.25 * s
        qy = (r01 + r10) / s
        qz = (r02 + r20) / s
    elif r11 > r22:
        s = math.sqrt(1.0 + r11 - r00 - r22) * 2.0
        qw = (r02 - r20) / s
        qx = (r01 + r10) / s
        qy = 0.25 * s
        qz = (r12 + r21) / s
    else:
        s = math.sqrt(1.0 + r22 - r00 - r11) * 2.0
        qw = (r10 - r01) / s
        qx = (r02 + r20) / s
        qy = (r12 + r21) / s
        qz = 0.25 * s
    norm = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    qx, qy, qz, qw = qx / norm, qy / norm, qz / norm, qw / norm
    if qw < 0.0:
        qx, qy, qz, qw = -qx, -qy, -qz, -qw
    return (qx, qy, qz, qw)


def run(inputs):
    points = inputs["points_world"]
    first = points[0]
    x_lo = x_hi = float(first[0])
    y_lo = y_hi = float(first[1])
    z_lo = z_hi = float(first[2])
    for p in points[1:]:
        x = float(p[0])
        y = float(p[1])
        z = float(p[2])
        if x < x_lo:
            x_lo = x
        if x > x_hi:
            x_hi = x
        if y < y_lo:
            y_lo = y
        if y > y_hi:
            y_hi = y
        if z < z_lo:
            z_lo = z
        if z > z_hi:
            z_hi = z

    fraction = float(inputs["grasp_depth_fraction"])
    standoff = float(inputs["pregrasp_standoff_m"])

    width_x = x_hi - x_lo
    width_y = y_hi - y_lo
    if width_x <= width_y:
        closing = (1.0, 0.0, 0.0)
        closing_width = width_x
    else:
        closing = (0.0, 1.0, 0.0)
        closing_width = width_y

    approach = (0.0, 0.0, -1.0)
    binormal = _cross(approach, closing)
    rotation = ((approach[0], closing[0], binormal[0]),
                (approach[1], closing[1], binormal[1]),
                (approach[2], closing[2], binormal[2]))
    quat = _quat_xyzw_from_matrix(rotation)

    grasp = [(x_lo + x_hi) / 2.0,
             (y_lo + y_hi) / 2.0,
             z_hi - fraction * (z_hi - z_lo)]
    pregrasp = [grasp[0], grasp[1], grasp[2] + standoff]

    return {
        "grasp_position_world": [float(v) for v in grasp],
        "pregrasp_position_world": [float(v) for v in pregrasp],
        "approach_axis_world": [float(v) for v in approach],
        "closing_axis_world": [float(v) for v in closing],
        "grasp_quaternion_xyzw": [float(v) for v in quat],
        "closing_width_m": float(closing_width),
    }
