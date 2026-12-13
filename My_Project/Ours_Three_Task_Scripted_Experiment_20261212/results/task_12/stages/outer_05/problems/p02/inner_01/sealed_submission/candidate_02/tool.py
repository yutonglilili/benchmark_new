import math
import numpy as np

_PAD_LOW = 0.0005
_PAD_HIGH = 0.0435
_COSINE_MIN = 0.5
_BASE_MIN = 0.015
_DIRECTION_EPS = 1e-9
_MEAN_ROTATION_EPS = 1e-9
_ZERO_AXIS_EPS = 1e-12
_DEFAULT_POSITION_TOLERANCE = 0.015
_DEFAULT_ORIENTATION_TOLERANCE = 0.08726646259971647


def _array(value, size):
    if value is None:
        return None
    try:
        arr = np.asarray(list(value), dtype=float)
    except (TypeError, ValueError):
        return None
    if arr.shape != (size,):
        return None
    if not bool(np.all(np.isfinite(arr))):
        return None
    return arr


def _number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _unit(vec):
    if vec is None:
        return None
    length = float(np.linalg.norm(vec))
    if length <= 0.0:
        return None
    return vec / length


def _multiply(a, b):
    ax, ay, az, aw = float(a[0]), float(a[1]), float(a[2]), float(a[3])
    bx, by, bz, bw = float(b[0]), float(b[1]), float(b[2]), float(b[3])
    return np.array(
        [
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz,
        ],
        dtype=float,
    )


def _conjugate(q):
    return np.array([-float(q[0]), -float(q[1]), -float(q[2]), float(q[3])], dtype=float)


def _canonical(q):
    if float(q[3]) < 0.0:
        return -q
    return q


def _angle(q):
    return 2.0 * math.atan2(float(np.linalg.norm(q[:3])), float(q[3]))


class _Estimator:
    def __init__(self, inputs):
        data = inputs if isinstance(inputs, dict) else {}
        position_tolerance = _number(data.get("position_tolerance_m"))
        orientation_tolerance = _number(data.get("orientation_tolerance_rad"))
        self.position_tolerance = (
            position_tolerance if position_tolerance is not None else _DEFAULT_POSITION_TOLERANCE
        )
        self.orientation_tolerance = (
            orientation_tolerance if orientation_tolerance is not None else _DEFAULT_ORIENTATION_TOLERANCE
        )
        raw = data.get("legs")
        try:
            raw = list(raw)
        except TypeError:
            raw = []
        self.legs = [leg if isinstance(leg, dict) else {} for leg in raw]
        self.records = [self._record(leg) for leg in self.legs]

    @staticmethod
    def _record(leg):
        measured_position = _array(leg.get("measured_after_position_m"), 3)
        commanded_position = _array(leg.get("commanded_position_m"), 3)
        measured_rotation = _unit(_array(leg.get("measured_after_quaternion_xyzw"), 4))
        commanded_rotation = _unit(_array(leg.get("commanded_quaternion_xyzw"), 4))
        residual = None
        if measured_position is not None and commanded_position is not None:
            residual = measured_position - commanded_position
        delta = None
        if measured_rotation is not None and commanded_rotation is not None:
            delta = _canonical(_unit(_multiply(measured_rotation, _conjugate(commanded_rotation))))
        return {
            "measured_position": measured_position,
            "commanded_position": commanded_position,
            "measured_rotation": measured_rotation,
            "commanded_rotation": commanded_rotation,
            "residual": residual,
            "delta": delta,
            "delta_angle": _angle(delta) if delta is not None else None,
            "pads": _array(leg.get("finger_joint_angles_rad"), 2),
            "gripper": leg.get("gripper_command"),
            "ik": leg.get("ik_target_available"),
        }

    def _position_block(self):
        total = len(self.records)
        usable = [rec for rec in self.records if rec["residual"] is not None]
        measured = sum(1 for rec in self.records if rec["measured_position"] is not None)
        if total == 0:
            reason = "no_legs"
        elif measured == 0:
            reason = "no_measured_leg"
        elif not usable:
            reason = "nonfinite_commanded_goal"
        else:
            reason = None
        block = {
            "last_xyz": None,
            "last_norm": None,
            "mean_xyz": None,
            "scatter": None,
            "base": None,
            "corrected": None,
            "reason": reason,
            "corrected_reason": reason,
            "predicted_reason": reason,
        }
        if not usable:
            return block
        last = usable[-1]["residual"]
        block["last_xyz"] = [float(x) for x in last]
        block["last_norm"] = float(np.linalg.norm(last))
        mean = np.mean(np.vstack([rec["residual"] for rec in usable]), axis=0)
        block["mean_xyz"] = [float(x) for x in mean]
        if len(usable) >= 2:
            deviations = [rec["residual"] - mean for rec in usable]
            block["scatter"] = float(
                math.sqrt(sum(float(np.dot(d, d)) for d in deviations) / len(usable))
            )
        else:
            block["predicted_reason"] = "insufficient_legs"
        if math.hypot(float(mean[0]), float(mean[1])) >= _BASE_MIN:
            block["base"] = [-float(mean[0]), -float(mean[1]), 0.0]
        else:
            block["base"] = [0.0, 0.0, 0.0]
        reference = self.records[-1]["commanded_position"]
        if reference is None:
            block["corrected_reason"] = "nonfinite_commanded_goal"
        else:
            block["corrected"] = [float(reference[k] - mean[k]) for k in range(3)]
        return block

    def _orientation_block(self):
        total = len(self.records)
        usable = [rec for rec in self.records if rec["delta"] is not None]
        measured = [rec for rec in self.records if rec["measured_rotation"] is not None]
        if total == 0:
            reason = "no_legs"
        elif not measured:
            reason = "quaternion_missing"
        elif not usable:
            reason = "nonfinite_commanded_goal"
        else:
            summed = np.sum(np.vstack([rec["delta"] for rec in usable]), axis=0)
            if float(np.linalg.norm(summed)) <= _MEAN_ROTATION_EPS:
                reason = "mean_rotation_undefined"
            else:
                reason = None
        block = {
            "last_angle": None,
            "mean_angle": None,
            "axis": None,
            "axis_reason": reason,
            "scatter": None,
            "corrected": None,
            "reason": reason,
            "corrected_reason": reason,
            "predicted_reason": reason,
        }
        if reason is not None:
            return block
        mean = _canonical(_unit(np.sum(np.vstack([rec["delta"] for rec in usable]), axis=0)))
        mean_angle = _angle(mean)
        block["last_angle"] = float(usable[-1]["delta_angle"])
        block["mean_angle"] = float(mean_angle)
        xyz = float(np.linalg.norm(mean[:3]))
        block["axis_reason"] = None
        if mean_angle > _ZERO_AXIS_EPS:
            block["axis"] = [float(mean[0] / xyz), float(mean[1] / xyz), float(mean[2] / xyz)]
        else:
            block["axis_reason"] = "axis_undefined_zero_rotation"
        if len(usable) >= 2:
            block["scatter"] = float(
                math.sqrt(
                    sum((rec["delta_angle"] - mean_angle) ** 2 for rec in usable) / len(usable)
                )
            )
        else:
            block["predicted_reason"] = "insufficient_orientation"
        reference = self.records[-1]["commanded_rotation"]
        if reference is None:
            block["corrected_reason"] = "nonfinite_commanded_goal"
        else:
            corrected = _canonical(_unit(_multiply(_conjugate(mean), reference)))
            block["corrected"] = [float(x) for x in corrected]
        return block

    @staticmethod
    def _cosine(a, b):
        na = float(np.linalg.norm(a))
        nb = float(np.linalg.norm(b))
        if na <= _DIRECTION_EPS or nb <= _DIRECTION_EPS:
            return 1.0
        return float(np.dot(a, b)) / (na * nb)

    @staticmethod
    def _pads_ok(arr):
        if arr is None:
            return False
        return all(_PAD_LOW < float(x) < _PAD_HIGH for x in arr)

    def _classification(self):
        total = len(self.records)
        usable = [rec for rec in self.records if rec["residual"] is not None]
        oriented = [rec for rec in self.records if rec["delta"] is not None]
        measured = sum(1 for rec in self.records if rec["measured_position"] is not None)
        tol_p = self.position_tolerance
        tol_r = self.orientation_tolerance
        if total == 0:
            return "unknown", "no_legs"
        if self.records[-1]["ik"] is False:
            return "pose_infeasible", "ik_solver_no_target"
        if not usable:
            if measured > 0:
                return "unknown", "nonfinite_commanded_goal"
            return "unknown", "no_measured_leg"
        last = usable[-1]
        last_norm = float(np.linalg.norm(last["residual"]))
        last_angle = float(oriented[-1]["delta_angle"]) if oriented else None
        if last_norm <= tol_p and last_angle is None:
            return "unknown", "orientation_unmeasured"
        if last_norm <= tol_p and last_angle <= tol_r:
            return "reached", "within_tolerance"
        if last_norm <= tol_p:
            return "tracking_shortfall", "orientation_dominant"
        if len(usable) == 1:
            return "unknown", "insufficient_legs"
        previous = usable[-2]
        previous_norm = float(np.linalg.norm(previous["residual"]))
        cosine = self._cosine(last["residual"], previous["residual"])
        pads_inside = (
            self.records[-1]["gripper"] == "closed"
            and self._pads_ok(last["pads"])
            and self._pads_ok(previous["pads"])
        )
        if pads_inside and last_norm > tol_p and previous_norm > tol_p and cosine >= _COSINE_MIN:
            return "contact_blocked", "pad_contact_inside_stroke"
        if previous_norm > tol_p and cosine >= _COSINE_MIN:
            return "tracking_shortfall", "repeated_directional_shortfall"
        return "tracking_shortfall", "inconsistent_shortfall"

    def output(self):
        position = self._position_block()
        orientation = self._orientation_block()
        classification, classification_reason = self._classification()
        if classification == "reached":
            action = "close_gripper"
        elif classification == "pose_infeasible":
            action = "replan_ik"
        elif classification == "contact_blocked":
            action = "stop_and_verify"
        elif classification == "tracking_shortfall":
            base = position["base"]
            if base is not None and float(np.linalg.norm(base)) >= _BASE_MIN:
                action = "move_base"
            else:
                action = "retry_corrected_goal"
        else:
            action = "collect_more_legs"
        return {
            "classification": classification,
            "classification_reason": classification_reason,
            "legs_commanded": len(self.records),
            "legs_measured": sum(1 for rec in self.records if rec["measured_position"] is not None),
            "last_position_residual_xyz_m": position["last_xyz"],
            "last_position_residual_m": position["last_norm"],
            "last_orientation_residual_rad": orientation["last_angle"],
            "mean_position_residual_xyz_m": position["mean_xyz"],
            "mean_orientation_error_rad": orientation["mean_angle"],
            "mean_orientation_axis_unit": orientation["axis"],
            "corrected_goal_position_m": position["corrected"],
            "corrected_goal_quaternion_xyzw": orientation["corrected"],
            "predicted_position_residual_m": position["scatter"],
            "predicted_orientation_residual_rad": orientation["scatter"],
            "suggested_base_translation_m": position["base"],
            "recommended_action": action,
            "unavailable_reason": {
                "last_position_residual_xyz_m": position["reason"],
                "last_position_residual_m": position["reason"],
                "mean_position_residual_xyz_m": position["reason"],
                "suggested_base_translation_m": position["reason"],
                "corrected_goal_position_m": position["corrected_reason"],
                "predicted_position_residual_m": position["predicted_reason"],
                "last_orientation_residual_rad": orientation["reason"],
                "mean_orientation_error_rad": orientation["reason"],
                "mean_orientation_axis_unit": orientation["axis_reason"],
                "corrected_goal_quaternion_xyzw": orientation["corrected_reason"],
                "predicted_orientation_residual_rad": orientation["predicted_reason"],
            },
        }


def run(inputs):
    return _Estimator(inputs).output()
