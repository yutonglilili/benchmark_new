"""Candidate 02 - thin-axis plane frame from the SVD of the centred point matrix.

Method
------
1. Decode the recorded case inputs to plain float64 rows.
2. centroid = arithmetic mean of the N world points.
3. Scale the centred cloud by 1/sqrt(N): A = (points - centroid) / sqrt(N),
   so A^T A equals the population covariance without forming it.
4. ``numpy.linalg.svd(A)``: s_i^2 are the covariance eigenvalues (descending),
   the last right singular vector is the thin-axis normal, and s_i are the
   spreads in metres; the smallest singular value is also the RMS distance to
   the fitted plane, which is recomputed explicitly from signed distances.
5. Explicit axis-sign convention (largest-|component| positive, ties within
   1e-12 in x, y, z order), RMS residual, inlier count/fraction at band_m and
   the tilt from world vertical as declared.

No robot call, model call, network or file access; deterministic float64 only.
"""

import base64
import io
import math

import numpy as np

__all__ = ["run"]

_DTYPE = np.float64
_SIGN_TIE = 1e-12


# --------------------------------------------------------------------------- #
# decoding of the public transport wrappers                                    #
# --------------------------------------------------------------------------- #
def _decode_ndarray_payload(payload):
    data = base64.b64decode(payload["npy"], validate=True)
    return np.load(io.BytesIO(data), allow_pickle=False)


def _decode(value):
    """Restore the canonical public codec form or leave plain values alone."""
    if isinstance(value, dict):
        kind = value.get("__ours_type__")
        if kind == "ndarray":
            return _decode_ndarray_payload(value)
        if kind == "dict":
            return {key: _decode(item) for key, item in value["items"].items()}
        if kind in ("list", "tuple"):
            items = [_decode(item) for item in value["items"]]
            return tuple(items) if kind == "tuple" else items
        if kind == "float":
            return float(value["value"])
        if kind == "bytes":
            return base64.b64decode(value["data"], validate=True)
        if value.get("__ours_array__") is True:
            array = np.asarray(value.get("items", []), dtype=_DTYPE)
            shape = value.get("shape")
            if shape:
                array = array.reshape(tuple(int(n) for n in shape))
            return array
        if "__ours_tuple__" in value:
            return tuple(_decode(item) for item in value["__ours_tuple__"])
        return {key: _decode(item) for key, item in value.items()}
    if isinstance(value, np.ndarray):
        return value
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
            rows.append([float(row[0]), float(row[1]), float(row[2])])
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
    """Largest-|component| positive; ties within 1e-12 take first x, y, z index."""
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
    if not isinstance(payload["target_label"], str):
        raise ValueError("target_label must be a string")

    points = _matrix(payload["points_world_m"])
    band = _number(payload["band_m"], "band_m")
    if band <= 0.0:
        raise ValueError("band_m must be strictly positive")

    count = int(points.shape[0])
    if count < 3:
        raise ValueError("points_world_m requires at least three points")

    centroid = points.mean(axis=0)
    centered = points - centroid
    scaled = centered / math.sqrt(float(count))
    if not np.isfinite(scaled).all():
        raise ValueError("centred cloud is not finite")

    _, singular_values, right_vectors = np.linalg.svd(scaled, full_matrices=False)
    if singular_values.shape[0] < 3:
        raise ValueError("degenerate scatter matrix: the cloud has no extent")
    if float(singular_values[0]) <= 0.0:
        raise ValueError("degenerate scatter matrix: the cloud has no extent")

    normal = np.asarray(right_vectors[2], dtype=_DTYPE)
    norm = float(np.linalg.norm(normal))
    if not math.isfinite(norm) or norm <= 0.0:
        raise ValueError("degenerate scatter matrix: no thin-axis direction")
    normal = _signed_axis(normal / norm)

    spreads = [_clean(max(float(value), 0.0)) for value in singular_values]
    distances = centered @ normal
    rms = math.sqrt(float(np.mean(distances * distances)))
    inlier_mask = np.abs(distances) <= band
    inlier_count = int(np.count_nonzero(inlier_mask))
    vertical = min(1.0, max(0.0, abs(float(normal[2]))))
    tilt = math.degrees(math.acos(vertical))

    return {
        "point_count": count,
        "centroid_world_m": [_clean(value) for value in centroid],
        "normal_world": [_clean(value) for value in normal],
        "spreads_m": spreads,
        "rms_residual_m": _clean(rms),
        "inlier_count": inlier_count,
        "inlier_fraction": _clean(inlier_count / float(count)),
        "tilt_from_world_vertical_deg": _clean(tilt),
    }
