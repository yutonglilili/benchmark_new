def run(inputs):
    import heapq
    import math

    FOOTPRINT_RADIUS_M = 0.421
    REACH_MAX_M = 0.80
    REACH_MIN_M = 0.25
    TCP_Z_AT_JOINT4_ZERO_M = 0.85
    JOINT4_MIN_M = 0.0
    JOINT4_MAX_M = 0.46
    REQUIRED_CLEARANCE_M = 0.05
    POSITION_OK_M = 0.030
    ORIENTATION_OK_RAD = 0.20
    HORIZONTAL_AXIS_MIN = 0.10
    POSITION_SIGMA_M = 0.010
    ORIENTATION_SIGMA_RAD = 0.05
    CLEARANCE_SIGMA_M = 0.005
    FORWARD_OFFSETS_M = (-0.20, -0.10, 0.0, 0.10, 0.20)
    LATERAL_OFFSETS_M = (-0.20, -0.10, 0.0, 0.10, 0.20)
    YAW_OFFSETS_RAD = (-0.30, -0.15, 0.0, 0.15, 0.30)

    def wrap_angle(value):
        return (value + math.pi) % (2.0 * math.pi) - math.pi

    arm = int(inputs["arm"])
    base = inputs["base"]
    x0 = float(base["x_m"])
    y0 = float(base["y_m"])
    z0 = float(base["z_m"])
    yaw = float(base["yaw_rad"])

    tcp = inputs["tcp_target"]
    tx = float(tcp["position_m"][0])
    ty = float(tcp["position_m"][1])
    tz = float(tcp["position_m"][2])

    qv = [float(value) for value in tcp["quaternion_wxyz"]]
    qw, qx, qy, qz = qv[0], qv[1], qv[2], qv[3]
    approach_yaw = None
    if all(math.isfinite(value) for value in qv):
        norm = math.sqrt(qw * qw + qx * qx + qy * qy + qz * qz)
        if norm > 0.0:
            qw = qw / norm
            qx = qx / norm
            qy = qy / norm
            qz = qz / norm
            rotation = (
                (1.0 - 2.0 * (qy * qy + qz * qz), 2.0 * (qx * qy - qw * qz), 2.0 * (qx * qz + qw * qy)),
                (2.0 * (qx * qy + qw * qz), 1.0 - 2.0 * (qx * qx + qz * qz), 2.0 * (qy * qz - qw * qx)),
                (2.0 * (qx * qz - qw * qy), 2.0 * (qy * qz + qw * qx), 1.0 - 2.0 * (qx * qx + qy * qy)),
            )
            axis_x = rotation[0][0]
            axis_y = rotation[1][0]
            if math.hypot(axis_x, axis_y) > HORIZONTAL_AXIS_MIN:
                approach_yaw = math.atan2(axis_y, axis_x)

    raw_joint4 = tz - z0 - TCP_Z_AT_JOINT4_ZERO_M
    joint4_m = min(max(raw_joint4, JOINT4_MIN_M), JOINT4_MAX_M)
    joint4_in_range = bool(JOINT4_MIN_M <= raw_joint4 <= JOINT4_MAX_M)

    points = []
    for point in inputs["furniture_points_m"]:
        try:
            px = float(point[0])
            py = float(point[1])
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        if math.isfinite(px) and math.isfinite(py):
            points.append((px, py))

    cos_yaw = math.cos(yaw)
    sin_yaw = math.sin(yaw)
    rows = []

    for df in FORWARD_OFFSETS_M:
        for dl in LATERAL_OFFSETS_M:
            bx = x0 + df * cos_yaw - dl * sin_yaw
            by = y0 + df * sin_yaw + dl * cos_yaw
            planar_radius = math.hypot(tx - bx, ty - by)
            position_residual = max(0.0, planar_radius - REACH_MAX_M) + max(0.0, REACH_MIN_M - planar_radius)

            if points:
                nearest = min(math.hypot(px - bx, py - by) for px, py in points)
                clearance = nearest - FOOTPRINT_RADIUS_M
                clearance_ok = bool(clearance >= REQUIRED_CLEARANCE_M)
                clearance_sigma = CLEARANCE_SIGMA_M
                clearance_reason = None
            else:
                clearance = None
                clearance_ok = None
                clearance_sigma = None
                clearance_reason = "furniture_surface_unavailable"

            for dyaw in YAW_OFFSETS_RAD:
                psi = wrap_angle(yaw + dyaw)
                if approach_yaw is None:
                    orientation_residual = None
                    orientation_sigma = None
                    score = None
                    orientation_reason = "approach_axis_vertical"
                else:
                    orientation_residual = abs(wrap_angle(approach_yaw - psi))
                    orientation_sigma = ORIENTATION_SIGMA_RAD
                    score = position_residual + 0.25 * orientation_residual
                    orientation_reason = None

                reach_ok = bool(
                    position_residual <= POSITION_OK_M
                    and orientation_residual is not None
                    and orientation_residual <= ORIENTATION_OK_RAD
                    and joint4_in_range
                )
                feasible = bool(reach_ok and clearance_ok is True)

                rows.append({
                    "arm": arm,
                    "forward_m": float(df),
                    "lateral_m": float(dl),
                    "yaw_rad": float(dyaw),
                    "seat_position_residual_m": float(position_residual),
                    "seat_position_residual_sigma_m": POSITION_SIGMA_M,
                    "seat_orientation_residual_rad": None if orientation_residual is None else float(orientation_residual),
                    "seat_orientation_residual_sigma_rad": orientation_sigma,
                    "joint4_m": float(joint4_m),
                    "joint4_in_range": joint4_in_range,
                    "clearance_m": None if clearance is None else float(clearance),
                    "clearance_sigma_m": clearance_sigma,
                    "clearance_ok": clearance_ok,
                    "reach_ok": reach_ok,
                    "feasible": feasible,
                    "score_m": None if score is None else float(score),
                    "unavailable_reason": {
                        "seat_position_residual_m": None,
                        "seat_orientation_residual_rad": orientation_reason,
                        "clearance_m": clearance_reason,
                    },
                })

    def key(row):
        score = row["score_m"]
        return (
            score is None,
            0.0 if score is None else score,
            abs(row["forward_m"]) + abs(row["lateral_m"]) + abs(row["yaw_rad"]),
            row["forward_m"],
            row["lateral_m"],
            row["yaw_rad"],
        )

    placements = heapq.nsmallest(3, rows, key=key)

    if any(row["feasible"] for row in rows):
        verdict = "placement_found"
    elif any(row["seat_orientation_residual_rad"] is None for row in rows):
        verdict = "reach_unverifiable"
    elif any(row["reach_ok"] and row["clearance_ok"] is None for row in rows):
        verdict = "clearance_unverifiable"
    else:
        verdict = "no_placement_within_bounds"

    return {
        "verdict": verdict,
        "placements": placements,
        "search_bounds": {
            "forward_m": 0.20,
            "lateral_m": 0.20,
            "yaw_rad": 0.30,
            "joint4_range_m": [0.0, 0.46],
        },
        "required_clearance_m": REQUIRED_CLEARANCE_M,
        "footprint_radius_m": FOOTPRINT_RADIUS_M,
        "motion_commanded": False,
    }
