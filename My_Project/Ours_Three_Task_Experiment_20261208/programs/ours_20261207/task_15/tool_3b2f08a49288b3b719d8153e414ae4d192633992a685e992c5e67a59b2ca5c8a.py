"""Grasp-pair validator: scipy frame construction with a numpy fallback.

This candidate derives the world TCP +Z approach axis by building the full
requested rotation frame of the normalised XYZW grasp quaternion
(scipy.spatial.transform.Rotation.from_quat, xyzw order) and reading column 2.
If SciPy is unavailable the same column is formed explicitly from the numpy
quaternion formula, and an internal cross-check prefers the explicit column
whenever the two routes disagree beyond 1e-9 (round-off only).

Declared rule, exactly as in the frozen contract:
  approach_axis_world   unit third rotation-matrix column (no sign flip),
  approach_standoff_m   Euclidean distance between the requested positions,
  approach_verticality  |axis_z| in [0, 1],
  pair_valid            dot(pregrasp - grasp, axis) >= 0.02 m
                        and 0.03 m <= standoff <= 0.15 m
                        and verticality >= 0.5   (all inclusive).

A zero-norm grasp quaternion returns nulls for all four fields; nulls mean
"not determined" and are never used for a computed false verdict.
"""

import numpy as np

try:  # tolerated: the numpy formula below is the declared fallback
    from scipy.spatial.transform import Rotation as _Rotation
except Exception:  # pragma: no cover - depends on the deployed image
    _Rotation = None

SIDE_MIN_M = 0.02
STANDOFF_MIN_M = 0.03
STANDOFF_MAX_M = 0.15
VERTICALITY_MIN = 0.5


def _field(obj, name):
    try:
        return obj[name]
    except (TypeError, KeyError, IndexError):
        return getattr(obj, name)


def _array(value, n):
    out = np.asarray(list(value), dtype=np.float64).reshape(-1)
    if out.size < n:
        raise ValueError("short vector for declared field")
    return out[:n]


def _null_report():
    return {
        "approach_axis_world": None,
        "approach_standoff_m": None,
        "approach_verticality": None,
        "pair_valid": None,
    }


def _explicit_column(x, y, z, w):
    """Third column of the XYZW unit-quaternion rotation matrix."""
    return np.array(
        [
            2.0 * (x * z + y * w),
            2.0 * (y * z - x * w),
            1.0 - 2.0 * (x * x + y * y),
        ],
        dtype=np.float64,
    )


def _axis_from_scipy(unit_q):
    if _Rotation is None:
        return None
    try:
        matrix = _Rotation.from_quat([float(v) for v in unit_q]).as_matrix()
        column = np.asarray(matrix, dtype=np.float64)[:, 2]
    except Exception:  # pragma: no cover - defensive
        return None
    if column.shape != (3,) or not np.all(np.isfinite(column)):
        return None
    return column


def run(inputs):
    q = _array(_field(inputs, "grasp_quaternion_xyzw"), 4)
    norm = float(np.linalg.norm(q))
    if not np.isfinite(norm) or norm <= 0.0:
        return _null_report()
    unit_q = q / norm

    explicit = _explicit_column(
        float(unit_q[0]), float(unit_q[1]), float(unit_q[2]), float(unit_q[3])
    )
    axis = _axis_from_scipy(unit_q)
    if axis is None or float(np.max(np.abs(axis - explicit))) > 1e-9:
        axis = explicit  # declared formula wins over a divergent library route

    pre = _array(_field(inputs, "pregrasp_position_world"), 3)
    grasp = _array(_field(inputs, "grasp_position_world"), 3)
    delta = pre - grasp

    standoff = float(np.sqrt(float(np.dot(delta, delta))))
    side = float(np.dot(delta, axis))
    verticality = float(abs(axis[2]))

    valid = bool(
        (side >= SIDE_MIN_M)
        and (STANDOFF_MIN_M <= standoff <= STANDOFF_MAX_M)
        and (verticality >= VERTICALITY_MIN)
    )

    return {
        "approach_axis_world": [float(axis[0]), float(axis[1]), float(axis[2])],
        "approach_standoff_m": standoff,
        "approach_verticality": verticality,
        "pair_valid": valid,
    }
