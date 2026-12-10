"""Candidate 03 - drawer front-panel plane frame with a cyclic Jacobi eigensolver.

Method
------
1. Decode the declared inputs (plain lists / numpy rows, or the published
   transport wrappers) into a finite float64 (N, 3) world-frame cloud.
2. centroid_world = arithmetic mean of the N recorded points.
3. Form the symmetric 3x3 population covariance (divisor N) of the centred
   points and diagonalize it with a deterministic cyclic Jacobi rotation
   sweep implemented here: each (p, q) pair is rotated by
   tan(theta) = sign(tau) / (|tau| + sqrt(1 + tau^2)) with
   tau = (C_qq - C_pp) / (2 C_pq), which annihilates C_pq; the accumulated
   rotations are the eigenvectors. Sweeps repeat until the off-diagonal mass is
   negligible, so the result is the same symmetric eigen-decomposition the
   contract declares, without calling a library eigensolver.
4. normal_world is the unit eigenvector of the smallest diagonal entry.
   Sign is fixed for determinism (largest |component| positive, ties within
   1e-12 in x, y, z order); either antipodal direction is acceptable.
5. offset_m = normal_world . centroid_world; signed distances
   d_i = normal_world . p_i - offset_m; inlier_count counts |d_i| <= band_m,
   inlier_fraction = inlier_count / point_count; plane_tilt_deg =
   degrees(acos(clamp(|normal_z|, 0, 1))).

The residual band is a declared task parameter, never a fitted quantity. A
collinear / zero-extent cloud, whose thin axis is not unique, is reported
through the declared rejection branch. No robot, perception, file or network
access and no randomness: deterministic float64 arithmetic only.
"""

import base64
import io
import math

import numpy as np

__all__ = ["run"]

_DTYPE = np.float64
_MIN_POINTS = 8
_SIGN_TIE = 1e-12
_RANK_EPS = 1e-12
_MAX_SWEEPS = 64


# --------------------------------------------------------------------------- #
# input decoding                                                              #
# --------------------------------------------------------------------------- #
def _decode(value):
    """Restore plain values and the published transport wrappers."""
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
            array = np.asarray([_decode(item) for item in value.get("items", [])],
                               dtype=_DTYPE)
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
    """Coerce the recorded cloud into a finite float64 (N, 3) array."""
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
    if array.shape[0] < _MIN_POINTS:
        raise ValueError("points_world_m requires at least the declared minimum of 8 points")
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


def _count(value, rows):
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("point_count must be an integer") from exc
    if number != int(rows):
        raise ValueError("point_count does not equal the number of recorded points")
    return number


def _clean(number):
    value = float(number)
    return 0.0 if value == 0.0 else value


def _signed_axis(vector):
    """Largest-|component| positive; exact/within-tie ties take first x, y, z."""
    magnitudes = [abs(float(vector[0])), abs(float(vector[1])), abs(float(vector[2]))]
    largest = max(magnitudes)
    index = 0
    for candidate in (0, 1, 2):
        if magnitudes[candidate] >= largest - _SIGN_TIE:
            index = candidate
            break
    sign = 1.0 if float(vector[index]) >= 0.0 else -1.0
    return np.asarray(vector, dtype=_DTYPE) * sign


def _rejection(reason):
    return {"plane_declared": False, "reason": str(reason)}


# --------------------------------------------------------------------------- #
# deterministic cyclic Jacobi eigen-decomposition of a symmetric 3x3 matrix    #
# --------------------------------------------------------------------------- #
def _jacobi_eigh(matrix):
    a = np.array(matrix, dtype=_DTYPE, copy=True)
    a = 0.5 * (a + a.T)
    vectors = np.eye(3, dtype=_DTYPE)
    for _ in range(_MAX_SWEEPS):
        off = abs(a[0, 1]) + abs(a[0, 2]) + abs(a[1, 2])
        scale = abs(a[0, 0]) + abs(a[1, 1]) + abs(a[2, 2])
        if off <= 1e-300 or off <= 1e-16 * scale:
            break
        for p, q in ((0, 1), (0, 2), (1, 2)):
            apq = float(a[p, q])
            if abs(apq) <= 1e-300:
                continue
            app = float(a[p, p])
            aqq = float(a[q, q])
            tau = (aqq - app) / (2.0 * apq)
            if tau >= 0.0:
                t = 1.0 / (tau + math.sqrt(1.0 + tau * tau))
            else:
                t = -1.0 / (-tau + math.sqrt(1.0 + tau * tau))
            c = 1.0 / math.sqrt(1.0 + t * t)
            s = t * c
            a[p, p] = app - t * apq
            a[q, q] = aqq + t * apq
            a[p, q] = 0.0
            a[q, p] = 0.0
            for k in range(3):
                if k == p or k == q:
                    continue
                akp = float(a[k, p])
                akq = float(a[k, q])
                a[k, p] = c * akp - s * akq
                a[p, k] = a[k, p]
                a[k, q] = s * akp + c * akq
                a[q, k] = a[k, q]
            vp = vectors[:, p].copy()
            vq = vectors[:, q].copy()
            vectors[:, p] = c * vp - s * vq
            vectors[:, q] = s * vp + c * vq
    return np.diag(a).copy(), vectors


# --------------------------------------------------------------------------- #
# plane frame                                                                  #
# --------------------------------------------------------------------------- #
def run(inputs):
    payload = _decode(inputs)
    if not isinstance(payload, dict):
        raise ValueError("inputs must be the declared object")
    for key in ("target_label", "points_world_m", "point_count", "band_m"):
        if key not in payload:
            raise ValueError("missing declared input: " + key)

    label = payload["target_label"]
    if not isinstance(label, str) or not label.strip():
        raise ValueError("target_label must be a nonempty string")

    points = _matrix(payload["points_world_m"])
    point_count = _count(payload["point_count"], points.shape[0])
    band = _number(payload["band_m"], "band_m")
    if band <= 0.0:
        raise ValueError("band_m must be strictly positive")

    centroid = points.mean(axis=0)
    centered = points - centroid
    covariance = centered.T @ centered / float(point_count)
    covariance = 0.5 * (covariance + covariance.T)
    if not np.isfinite(covariance).all():
        raise ValueError("degenerate scatter matrix: covariance is not finite")

    eigenvalues, eigenvectors = _jacobi_eigh(covariance)
    if not np.isfinite(eigenvalues).all():
        raise ValueError("degenerate scatter matrix: eigenvalues are not finite")
    order = np.argsort(eigenvalues)
    smallest = int(order[0])
    middle = int(order[1])
    largest = int(order[2])
    if float(eigenvalues[largest]) <= 0.0:
        return _rejection("the recorded cloud has no spatial extent, so no plane can be declared")
    if float(eigenvalues[middle]) <= _RANK_EPS * float(eigenvalues[largest]):
        return _rejection("the recorded cloud is collinear, so the plane normal is not uniquely determined")

    normal = np.asarray(eigenvectors[:, smallest], dtype=_DTYPE)
    norm = float(np.linalg.norm(normal))
    if not math.isfinite(norm) or norm <= 0.0:
        raise ValueError("degenerate scatter matrix: no thin-axis direction")
    normal = _signed_axis(normal / norm)

    offset = float(np.dot(normal, centroid))
    distances = points @ normal - offset
    inlier_count = int(np.count_nonzero(np.abs(distances) <= band))
    vertical = min(1.0, max(0.0, abs(float(normal[2]))))

    return {
        "plane_declared": True,
        "target_label": label,
        "normal_world": [_clean(value) for value in normal],
        "offset_m": _clean(offset),
        "centroid_world": [_clean(value) for value in centroid],
        "inlier_count": inlier_count,
        "inlier_fraction": _clean(inlier_count / float(point_count)),
        "plane_tilt_deg": _clean(math.degrees(math.acos(vertical))),
    }
