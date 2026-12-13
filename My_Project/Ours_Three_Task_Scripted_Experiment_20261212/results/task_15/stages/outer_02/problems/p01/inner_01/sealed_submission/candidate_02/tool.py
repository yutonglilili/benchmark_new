import math

EPS = 1e-9
REACH_MIN_M = 0.10
REACH_MAX_M = 0.65
ARM_MAX_ABOVE_BASE_M = 0.35
TCP_MIN_ABOVE_BASE_M = 0.02
JOINT4_MAX_M = 0.46
JOINT4_RANGE_TOL_M = 0.001
MIN_APPROACH_HORIZONTAL = 0.5


def _number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _seq(value, size):
    if not isinstance(value, (list, tuple)) or len(value) != size:
        return None
    items = []
    for element in value:
        got = _number(element)
        if got is None:
            return None
        items.append(got)
    return items


def _base(value):
    if not isinstance(value, dict):
        return None
    fields = [_number(value.get(key)) for key in ("x", "y", "z", "yaw_rad")]
    if any(field is None for field in fields):
        return None
    return fields


class _Scene(object):
    def __init__(self, inputs):
        data = inputs if isinstance(inputs, dict) else {}
        self.position = _seq(data.get("target_position_world_m"), 3)
        self.raw_quaternion = _seq(data.get("target_quaternion_xyzw"), 4)
        self.quaternion = self._unit(self.raw_quaternion)
        self.base = _base(data.get("base"))
        self.joint4 = _number(data.get("joint4_position_m"))
        held = data.get("payload_held")
        self.payload = held if isinstance(held, bool) else None
        self.inset = _number(data.get("commanded_inset_depth_m"))
        limits = data.get("correction_limits")
        limits = limits if isinstance(limits, dict) else {}
        self.shift_budget = _number(limits.get("base_translation_max_m"))
        self.min_inset = _number(limits.get("min_inset_depth_m"))
        probe = data.get("pose_probe")
        self.probe = probe if isinstance(probe, dict) else None
        raw_status = self.probe.get("status") if self.probe is not None else None
        self.probe_status = raw_status if raw_status in ("found", "not_found", "unavailable") else None
        self.probe_usable = self.probe_status in ("found", "not_found")
        self.joint4_valid = (self.joint4 is not None
                             and -JOINT4_RANGE_TOL_M - EPS <= self.joint4
                             and self.joint4 <= JOINT4_MAX_M + JOINT4_RANGE_TOL_M + EPS)
        self.remaining = (max(0.0, JOINT4_MAX_M - self.joint4)
                          if self.joint4_valid else None)
        self.forward = None
        self.lateral = None
        self.radius = None
        self.height = None
        if self.position is not None and self.base is not None:
            dx = self.position[0] - self.base[0]
            dy = self.position[1] - self.base[1]
            cos_yaw = math.cos(self.base[3])
            sin_yaw = math.sin(self.base[3])
            self.forward = cos_yaw * dx + sin_yaw * dy
            self.lateral = -sin_yaw * dx + cos_yaw * dy
            self.radius = math.hypot(self.forward, self.lateral)
            self.height = self.position[2] - self.base[2]

    @staticmethod
    def _unit(raw):
        if raw is None:
            return None
        norm = math.sqrt(sum(item * item for item in raw))
        if norm <= EPS:
            return None
        return [item / norm for item in raw]

    def approach_axis(self):
        if self.quaternion is None:
            return None
        x, y, z, w = self.quaternion
        return (1.0 - 2.0 * (y * y + z * z),
                2.0 * (x * y + z * w),
                2.0 * (x * z - y * w))


class _Envelope(object):
    ORDER = ("beyond_max_reach", "inside_min_reach",
             "below_min_tcp_height", "joint4_headroom_insufficient")

    def __init__(self, scene):
        self.scene = scene
        self.violation = None
        if scene.radius is not None:
            for name in self.ORDER:
                if self._holds(name):
                    self.violation = name
                    break

    def _holds(self, name):
        scene = self.scene
        if name == "beyond_max_reach":
            return scene.radius > REACH_MAX_M + EPS
        if name == "inside_min_reach":
            return scene.radius < REACH_MIN_M - EPS
        if name == "below_min_tcp_height":
            return scene.height < TCP_MIN_ABOVE_BASE_M - EPS
        if name == "joint4_headroom_insufficient":
            return (scene.remaining is not None
                    and scene.height > ARM_MAX_ABOVE_BASE_M + scene.remaining + EPS)
        return False

    @property
    def radius_violation(self):
        return self.violation in ("beyond_max_reach", "inside_min_reach")


def _base_candidate(scene, violation):
    if scene.radius is None or scene.radius <= EPS:
        return None
    unit_forward = scene.forward / scene.radius
    unit_lateral = scene.lateral / scene.radius
    if violation == "beyond_max_reach":
        gap = scene.radius - REACH_MAX_M
        direction = 1.0
    else:
        gap = REACH_MIN_M - scene.radius
        direction = -1.0
    shift = [direction * gap * unit_forward, direction * gap * unit_lateral]
    magnitude = math.hypot(shift[0], shift[1])
    return {"kind": "base_translation",
            "base_translation_robot_m": shift,
            "retract_along_approach_m": None,
            "resulting_target_position_world_m": list(scene.position),
            "resulting_radius_m": math.hypot(scene.forward - shift[0],
                                             scene.lateral - shift[1]),
            "within_limits": bool(scene.shift_budget is not None
                                  and magnitude <= scene.shift_budget + EPS)}


def _retract_candidate(scene):
    axis = scene.approach_axis()
    if axis is None:
        return None
    ax, ay, az = axis
    if math.hypot(ax, ay) < MIN_APPROACH_HORIZONTAL:
        return None
    along = scene.forward * ax + scene.lateral * ay
    if along <= 0.0:
        return None
    horizontal_sq = ax * ax + ay * ay
    constant = scene.forward * scene.forward + scene.lateral * scene.lateral - REACH_MAX_M * REACH_MAX_M
    discriminant = along * along - horizontal_sq * constant
    if discriminant < 0.0:
        return None
    travel = (along - math.sqrt(discriminant)) / horizontal_sq
    if not math.isfinite(travel) or travel <= 0.0:
        return None
    if scene.inset is None or scene.min_inset is None:
        within = False
    else:
        within = travel <= max(0.0, scene.inset - scene.min_inset) + EPS
    return {"kind": "approach_retract",
            "base_translation_robot_m": None,
            "retract_along_approach_m": travel,
            "resulting_target_position_world_m": [scene.position[0] - travel * ax,
                                                  scene.position[1] - travel * ay,
                                                  scene.position[2] - travel * az],
            "resulting_radius_m": math.hypot(scene.forward - travel * ax,
                                             scene.lateral - travel * ay),
            "within_limits": bool(within)}


def _select(scene, envelope):
    if not envelope.radius_violation or scene.radius is None:
        return None
    base = _base_candidate(scene, envelope.violation)
    retract = (_retract_candidate(scene)
               if envelope.violation == "beyond_max_reach" else None)
    ordered = (retract, base) if scene.payload is True else (base, retract)
    available = [item for item in ordered if item is not None]
    for item in available:
        if item["within_limits"]:
            return item
    return available[0] if available else None


def _status(scene, envelope, correction):
    if scene.radius is None:
        return "unknown"
    if envelope.radius_violation:
        if correction is not None and correction["within_limits"]:
            return "correction_required"
        return "infeasible"
    if envelope.violation is not None:
        return "infeasible"
    if scene.remaining is None or not scene.probe_usable:
        return "unknown"
    if scene.probe_status == "not_found":
        return "infeasible"
    if scene.position is None or scene.quaternion is None or scene.base is None:
        return "unknown"
    return "feasible"


def _reachable_reason(scene, envelope, status):
    if status == "feasible":
        return None
    if scene.position is None or scene.quaternion is None:
        return "target_pose_unavailable"
    if scene.base is None:
        return "base_pose_unavailable"
    if envelope.violation is not None:
        return "envelope_violation"
    if scene.remaining is None:
        return "joint_state_unavailable"
    if not scene.probe_usable:
        return "pose_probe_unavailable"
    return "pose_probe_not_found"


def _residual(scene, key):
    if not scene.probe_usable:
        return None, "pose_probe_unavailable"
    value = scene.probe.get(key)
    if value is None:
        return None, "probe_residual_not_reported"
    got = _number(value)
    if got is None or got < 0.0:
        return None, "probe_residual_invalid"
    return got, None


def run(inputs):
    scene = _Scene(inputs)
    envelope = _Envelope(scene)
    correction = _select(scene, envelope)
    status = _status(scene, envelope, correction)

    if status in ("feasible", "unknown"):
        binding_limit = None
    elif envelope.violation is not None:
        binding_limit = envelope.violation
    else:
        binding_limit = "pose_probe_not_found"

    if status == "feasible":
        reachable_pose = {"position_world_m": list(scene.position),
                          "quaternion_xyzw": list(scene.raw_quaternion)}
    else:
        reachable_pose = None

    residual_position, residual_position_reason = _residual(scene, "position_error_m")
    residual_orientation, residual_orientation_reason = _residual(scene, "orientation_error_deg")

    if scene.position is None:
        radius_reason = "target_position_unavailable"
        height_reason = "target_position_unavailable"
    elif scene.base is None:
        radius_reason = "base_pose_unavailable"
        height_reason = "base_pose_unavailable"
    else:
        radius_reason = None
        height_reason = None

    if scene.joint4 is None:
        remaining_reason = "joint_state_unavailable"
    elif not scene.joint4_valid:
        remaining_reason = "joint4_out_of_range"
    else:
        remaining_reason = None

    return {
        "status": status,
        "binding_limit": binding_limit,
        "joint4_travel_remaining_m": scene.remaining,
        "target_radius_m": scene.radius,
        "tcp_height_above_base_m": scene.height,
        "reachable_pose": reachable_pose,
        "residual_position_error_m": residual_position,
        "residual_orientation_error_deg": residual_orientation,
        "correction": correction,
        "unavailable_reason": {
            "target_radius_m": radius_reason,
            "tcp_height_above_base_m": height_reason,
            "joint4_travel_remaining_m": remaining_reason,
            "reachable_pose": _reachable_reason(scene, envelope, status),
            "residual_position_error_m": residual_position_reason,
            "residual_orientation_error_deg": residual_orientation_reason,
            "correction": None if correction is not None else "no_admissible_correction",
        },
    }
