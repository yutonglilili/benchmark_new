def run(inputs):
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

    q = tcp["quaternion_wxyz"]
    qw = float(q[0])
    qx = float(q[1])
    qy = float(q[2])
    qz = float(q[3])
    qnorm = math.sqrt(qw * qw + qx * qx + qy * qy + qz * qz)
    approach_yaw = None
    if math.isfinite(qnorm) and qnorm > 0.0:
        qw = qw / qnorm
        qx = qx / qnorm
        qy = qy / qnorm
        qz = qz / qnorm
        ax = 1.0 - 2.0 * (qy * qy + qz * qz)
        ay = 2.0 * (qx * qy + qw * qz)
        if math.hypot(ax, ay) > HORIZONTAL_AXIS_MIN:
            approach_yaw = math.atan2(ay, ax)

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
    candidates = []

    for forward_m in FORWARD_OFFSETS_M:
        for lateral_m in LATERAL_OFFSETS_M:
            bx = x0 + forward_m * cos_yaw - lateral_m * sin_yaw
            by = y0 + forward_m * sin_yaw + lateral_m * cos_yaw
            radius = math.hypot(tx - bx, ty - by)
            position_residual = max(0.0, radius - REACH_MAX_M) + max(0.0, REACH_MIN_M - radius)

            if points:
                clearance = min(math.hypot(px - bx, py - by) for px, py in points) - FOOTPRINT_RADIUS_M
                clearance_ok = bool(clearance >= REQUIRED_CLEARANCE_M)
                clearance_sigma = CLEARANCE_SIGMA_M
                clearance_reason = None
            else:
                clearance = None
                clearance_ok = None
                clearance_sigma = None
                clearance_reason = "furniture_surface_unavailable"

            for yaw_offset in YAW_OFFSETS_RAD:
                psi = wrap_angle(yaw + yaw_offset)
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

                candidates.append({
                    "arm": arm,
                    "forward_m": float(forward_m),
                    "lateral_m": float(lateral_m),
                    "yaw_rad": float(yaw_offset),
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

    def rank_key(candidate):
        score = candidate["score_m"]
        return (
            score is None,
            0.0 if score is None else score,
            abs(candidate["forward_m"]) + abs(candidate["lateral_m"]) + abs(candidate["yaw_rad"]),
            candidate["forward_m"],
            candidate["lateral_m"],
            candidate["yaw_rad"],
        )

    candidates.sort(key=rank_key)

    if any(candidate["feasible"] for candidate in candidates):
        verdict = "placement_found"
    elif any(candidate["seat_orientation_residual_rad"] is None for candidate in candidates):
        verdict = "reach_unverifiable"
    elif any(candidate["reach_ok"] and candidate["clearance_ok"] is None for candidate in candidates):
        verdict = "clearance_unverifiable"
    else:
        verdict = "no_placement_within_bounds"

    return {
        "verdict": verdict,
        "placements": candidates[:3],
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
