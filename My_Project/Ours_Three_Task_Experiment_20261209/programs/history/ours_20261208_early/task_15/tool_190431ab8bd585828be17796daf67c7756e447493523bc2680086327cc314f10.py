"""Candidate 03 - insertion frame by explicit quaternion action on the OBB axes.

Independent derivation of the same frozen contract: the rotation matrix is never
materialised. Each OBB axis is obtained by rotating the corresponding basis vector
with the Hamilton product pair ``q (x) (0, e_i) (x) q*`` for the normalised
recorded WXYZ quaternion, so axis i is exactly column i of R(q). The three world
axes are then compared with the declared rules (up = largest |z|, ascending scan
with a strict ``>`` test so an exact tie keeps the lowest index; lateral = the
larger recorded extent of the two remaining axes, ties to the lowest index;
approach = the remaining axis). The yaw is taken from the lateral axis with a
modulo canonicalisation onto (-pi, pi], and the verdict is the declared
tilt / point-count / maximum-dimension ladder.

Everything reported is derived from the recorded OBB only. A context that cannot
be audited (missing, non-numeric, non-finite or zero-length quaternion) yields the
declared ``insufficient_evidence`` report instead of an invented frame.
"""

from __future__ import annotations

import math

MIN_POINT_COUNT = 60
MAX_DIMENSION_M = 0.95
TILT_LIMIT_RAD = 0.30

REQUIRED_FIELDS = ("target_entity", "point_count", "quaternion_wxyz",
                   "extent_m", "center_world")

_TWO_PI = 2.0 * math.pi
_REJECTION = {"status": "insufficient_evidence"}


class ContextError(ValueError):
    """The recorded OBB context cannot be audited."""


def _decode(value):
    """Decode a public transport wrapper left around the recorded values."""
    if isinstance(value, dict):
        kind = value.get("__ours_type__")
        if kind == "dict":
            return {key: _decode(item) for key, item in value.get("items", {}).items()}
        if kind == "list":
            return [_decode(item) for item in value.get("items", [])]
        if kind == "float":
            return float(value["value"])
        if kind == "int":
            return int(value["value"])
        return {key: _decode(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_decode(item) for item in value]
    return value


def _as_float(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ContextError("value is not a plain number")
    number = float(value)
    if not math.isfinite(number):
        raise ContextError("value is not finite")
    return number


def _as_triple(value, label):
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ContextError("%s must hold exactly three numbers" % label)
    return [_as_float(item) for item in value]


def _as_quaternion(value):
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)) or len(value) != 4:
        raise ContextError("quaternion_wxyz must hold exactly four numbers")
    quaternion = [_as_float(item) for item in value]
    length = math.sqrt(sum(component * component for component in quaternion))
    if not math.isfinite(length) or length <= 0.0:
        raise ContextError("quaternion_wxyz has zero or non-finite length")
    return [component / length for component in quaternion]


def _as_point_count(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ContextError("point_count is not a plain count")
    if isinstance(value, float) and (not math.isfinite(value) or value != math.floor(value)):
        raise ContextError("point_count is not an integer count")
    count = int(value)
    if count < 1:
        raise ContextError("point_count is not positive")
    return count


def _hamilton(left, right):
    lw, lx, ly, lz = left
    rw, rx, ry, rz = right
    return (lw * rw - lx * rx - ly * ry - lz * rz,
            lw * rx + lx * rw + ly * rz - lz * ry,
            lw * ry - lx * rz + ly * rw + lz * rx,
            lw * rz + lx * ry - ly * rx + lz * rw)


def _rotate(quaternion, vector):
    """Rotate a world vector by the unit quaternion: v' = q (0, v) q*."""
    w, x, y, z = quaternion
    conjugate = (w, -x, -y, -z)
    rotated = _hamilton(_hamilton(quaternion, (0.0, vector[0], vector[1], vector[2])),
                        conjugate)
    return (rotated[1], rotated[2], rotated[3])


def _wrap(angle):
    """Canonical angle in (-pi, pi]; equivalent to folding into [0, 2*pi)."""
    folded = math.fmod(angle, _TWO_PI)
    if folded < 0.0:
        folded += _TWO_PI
    if folded > math.pi:
        folded -= _TWO_PI
    return folded


def _cos_to_angle(cosine):
    clamped = abs(cosine)
    if clamped > 1.0:
        clamped = 1.0
    return math.acos(clamped)


def _insertion_frame(quaternion, extent, point_count):
    axes = [_rotate(quaternion, (1.0, 0.0, 0.0)),
            _rotate(quaternion, (0.0, 1.0, 0.0)),
            _rotate(quaternion, (0.0, 0.0, 1.0))]
    for axis in axes:
        for component in axis:
            if not math.isfinite(component):
                raise ContextError("rotated OBB axis is non-finite")

    up = 0
    magnitude = abs(axes[0][2])
    for index in (1, 2):
        candidate = abs(axes[index][2])
        if candidate > magnitude:  # exact ties keep the lowest index
            up, magnitude = index, candidate

    others = [index for index in (0, 1, 2) if index != up]
    lateral, approach = others
    if extent[others[1]] > extent[others[0]]:  # exact ties keep the lowest index
        lateral, approach = others[1], others[0]

    up_world_z = axes[up][2]
    tilt = _cos_to_angle(up_world_z)
    lateral_axis = axes[lateral]
    yaw = _wrap(math.atan2(lateral_axis[1], lateral_axis[0]))
    approach_axis = axes[approach]

    largest_dimension = max(abs(value) for value in extent)
    admissible = bool(tilt <= TILT_LIMIT_RAD
                      and point_count >= MIN_POINT_COUNT
                      and largest_dimension <= MAX_DIMENSION_M)

    return {
        "up_axis_index": int(up),
        "lateral_axis_index": int(lateral),
        "approach_axis_index": int(approach),
        "tilt_rad": float(tilt),
        "cabinet_yaw_rad": float(yaw),
        "up_world_z": float(up_world_z),
        "approach_world": [float(approach_axis[0]),
                           float(approach_axis[1]),
                           float(approach_axis[2])],
        "frame_admissible": admissible,
    }


def run(inputs):
    """Return the declared insertion frame or the declared rejection report."""
    recorded = _decode(inputs)
    if not isinstance(recorded, dict):
        return dict(_REJECTION)

    problems = [name for name in REQUIRED_FIELDS if name not in recorded]
    if problems:
        return dict(_REJECTION)
    entity = recorded["target_entity"]
    if not isinstance(entity, str) or not entity.strip():
        return dict(_REJECTION)

    try:
        point_count = _as_point_count(recorded["point_count"])
        extent = _as_triple(recorded["extent_m"], "extent_m")
        # The recorded centre belongs to the audited context, not to the frame.
        _as_triple(recorded["center_world"], "center_world")
        quaternion = _as_quaternion(recorded["quaternion_wxyz"])
        frame = _insertion_frame(quaternion, extent, point_count)
    except ContextError:
        return dict(_REJECTION)
    except (ValueError, TypeError, ArithmeticError):
        return dict(_REJECTION)

    numbers = [frame["tilt_rad"], frame["cabinet_yaw_rad"], frame["up_world_z"]]
    numbers.extend(frame["approach_world"])
    for number in numbers:
        if not math.isfinite(number):
            return dict(_REJECTION)
    return frame
