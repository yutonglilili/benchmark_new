"""Candidate 01 - total-least-squares plane frame from the population covariance.

Method
------
1. Decode the declared public inputs (plain JSON rows, numpy rows or the
   published transport wrappers) into a finite float64 (N, 3) cloud.
2. centroid = arithmetic mean of the N recorded world points.
3. Form the population covariance (divisor N) of the centred points,
   C = (1/N) * sum (p - centroid)(p - centroid)^T, and eigen-decompose it with
   ``numpy.linalg.eigh`` (symmetric solver, ascending spectrum).
4. normal_world = unit eigenvector of the smallest eigenvalue, sign-fixed by
   making its largest-|component| positive (ties within 1e-12 resolved in
   x, y, z order). spreads_m = sqrt of the three eigenvalues in descending
   order, in metres.
5. Signed distances d_i = (p_i - centroid) . normal, RMS residual
   sqrt(mean d_i^2), inlier count of |d_i| <= band_m, inlier fraction, and the
   tilt degrees(acos(clamp(|normal_z|, 0, 1))) in [0, 90].

The band is a declared task parameter, never a fitted value; no point is
synthesised and an unusable cloud raises ValueError instead of reporting a
plane. No robot call, model call, file access or randomness: deterministic
float64 arithmetic only.
"""

import base64
import io
import math

import numpy as np

__all__ = ["run"]

_DTYPE = np.float64
_SIGN_TIE = 1e-12
_MIN_POINTS = 8


# --------------------------------------------------------------------------- #
# decoding of plain values and the published transport wrappers                #
# --------------------------------------------------------------------------- #
def _decode(value):
    if isinstance(value, dict):
        kind = value.get("__ours_type__")
        if kind == "ndarray":
            data = base64.b64decode(value["npy"], validate=True)
            return np.load(io.BytesIO(data), allow_pickle=False)
        if kind == "dict":
            return {key: _decode(item) for key, item in value["items"].items()}
        if kind in ("list", "tuple"):
            items = [_decode(item) for item in value["items"]]
            return tuple(items) if kind == "tuple" else items
        if kind == "float":
            return float(value["value"])
        if value.get("__ours_array__") is True:
            array = np.asarray(value.get("items", []), dtype=_DTYPE)
            shape = value.get("shape")
            if shape:
                array = array.reshape(tuple(int(n) for n in shape))
            return array
        if "__ours_tuple__" in value:
            return tuple(_decode(item) for item in value["__ours_tuple__"])
        return {key: _decode(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_decode(item) for item in value]
    return value


def _matrix(value):
    """Coerce one recorded point cloud into a finite float64 (N, 3) array."""
    if isinstance(value, np.ndarray):
        array = np.asarray(value, dtype=_DTYPE)
    else:
        if not isinstance(value, (list, tuple)):
            raise ValueError("points_world_m must be an array of [x, y, z] rows")
        rows = []
        for row in value:
            if isinstance(row, np.ndarray):
                row = row.tolist()
            if not isinstance(row, (list, tuple)) or len(row) != 3:
                raise ValueError("every points_world_m row must hold exactly 3 numbers")
            try:
                rows.append([float(row[0]), float(row[1]), float(row[2])])
            except (TypeError, ValueError) as exc:
                raise ValueError("points_world_m row holds a non-numeric coordinate") from exc
        array = np.asarray(rows, dtype=_DTYPE)
    if array.ndim != 2 or array.shape[1] != 3:
        raise ValueError("points_world_m must be a 2-D (N, 3) array")
    if not np.isfinite(array).all():
        raise ValueError("points_world_m contains a non-finite coordinate")
    return array


def _number(value, label):
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("non-numeric " + label) from exc
    if not math.isfinite(number):
        raise ValueError("recorded " + label + " is not finite")
    return number


def _clean(number):
    value = float(number)
    return 0.0 if value == 0.0 else value


# --------------------------------------------------------------------------- #
# plane frame                                                                  #
# --------------------------------------------------------------------------- #
def _signed_axis(vector):
    """Largest-|component| positive; ties within 1e-12 take the first x, y, z index."""
    magnitudes = [abs(float(vector[0])), abs(float(vector[1])), abs(float(vector[2]))]
    largest = max(magnitudes)
    index = 0
    for candidate in (0, 1, 2):
        if magnitudes[candidate] >= largest - _SIGN_TIE:
            index = candidate
            break
    sign = 1.0 if float(vector[index]) >= 0.0 else -1.0
    return np.asarray(vector, dtype=_DTYPE) * sign


def run(inputs):
    payload = _decode(inputs)
    if not isinstance(payload, dict):
        raise ValueError("inputs must be the declared object")
    for key in ("target_label", "points_world_m", "band_m"):
        if key not in payload:
            raise ValueError("missing declared input: " + key)
    label = payload["target_label"]
    if not isinstance(label, str) or not label.strip():
        raise ValueError("target_label must be a nonempty string")

    points = _matrix(payload["points_world_m"])
    band = _number(payload["band_m"], "band_m")
    if band <= 0.0:
        raise ValueError("band_m must be strictly positive")

    count = int(points.shape[0])
    if count < _MIN_POINTS:
        raise ValueError("points_world_m requires at least the declared minimum of 8 points")

    centroid = points.mean(axis=0)
    centered = points - centroid
    covariance = centered.T @ centered / float(count)
    covariance = 0.5 * (covariance + covariance.T)
    if not np.isfinite(covariance).all():
        raise ValueError("degenerate scatter matrix: covariance is not finite")

    eigenvalues, eigenvectors = np.linalg.eigh(covariance)
    if float(eigenvalues[2]) <= 0.0 or not np.isfinite(eigenvalues).all():
        raise ValueError("degenerate scatter matrix: the cloud has no second moment")

    normal = np.asarray(eigenvectors[:, 0], dtype=_DTYPE)
    norm = float(np.linalg.norm(normal))
    if not math.isfinite(norm) or norm <= 0.0:
        raise ValueError("degenerate scatter matrix: no thin-axis direction")
    normal = _signed_axis(normal / norm)

    spreads = [_clean(math.sqrt(max(float(value), 0.0))) for value in eigenvalues[::-1]]

    distances = centered @ normal
    rms = math.sqrt(float(np.mean(distances * distances)))
    inlier_count = int(np.count_nonzero(np.abs(distances) <= band))
    vertical = min(1.0, max(0.0, abs(float(normal[2]))))
    tilt = math.degrees(math.acos(vertical))

    return {
        "target_label": label,
        "point_count": count,
        "centroid_world_m": [_clean(value) for value in centroid],
        "normal_world": [_clean(value) for value in normal],
        "spreads_m": spreads,
        "rms_residual_m": _clean(rms),
        "inlier_count": inlier_count,
        "inlier_fraction": _clean(inlier_count / float(count)),
        "tilt_from_world_vertical_deg": _clean(tilt),
    }
