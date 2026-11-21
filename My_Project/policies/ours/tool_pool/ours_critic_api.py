"""Numerical primitives shared by isolated critic processes."""

from types import SimpleNamespace
import numpy as np


class ReferenceUnavailable(ValueError):
    pass


def vector(value):
    a = np.asarray(value, dtype=float)
    if not np.isfinite(a).all():
        raise ValueError("nonfinite input")
    return a


def difference(a, b):
    a, b = vector(a), vector(b)
    if a.shape != b.shape:
        raise ValueError("incompatible shapes")
    return a - b


def direction_angle(a, b, directed=True):
    a, b = vector(a), vector(b)
    n = np.linalg.norm(a) * np.linalg.norm(b)
    if n == 0:
        raise ValueError("zero direction")
    dot = float(np.dot(a, b) / n)
    return float(np.arccos(np.clip(dot if directed else abs(dot), -1, 1)))


def quaternion_angle(q, r, symmetries=(), order="WXYZ"):
    from scipy.spatial.transform import Rotation

    def rotation(x):
        x = vector(x)
        if order not in ("WXYZ", "XYZW") or x.shape != (4,):
            raise ValueError("invalid quaternion")
        return Rotation.from_quat(x[[1, 2, 3, 0]] if order == "WXYZ" else x)

    a, b = rotation(q), rotation(r)
    return min(float((a.inv() * x).magnitude()) for x in [b, *[b * rotation(g) for g in symmetries]])


def overlap(a, b):
    a, b = np.asarray(a), np.asarray(b)
    if a.dtype != bool or b.dtype != bool or a.shape != b.shape:
        raise ValueError("incompatible masks")
    n = int((a & b).sum())
    u = int((a | b).sum())
    return dict(
        intersection=n,
        union=u,
        iou=n / u if u else None,
        precision=n / int(a.sum()) if a.any() else None,
        recall=n / int(b.sum()) if b.any() else None,
    )


def point_to_set_distance(p, points):
    points = vector(points)
    if len(points) == 0 or points.shape[1:] != vector(p).shape:
        raise ValueError("invalid point set")
    return float(np.min(np.linalg.norm(points - p, axis=-1)))


def interval_violation(x, lo, hi):
    if np.any(np.asarray(lo) > hi):
        raise ValueError("invalid interval")
    return np.maximum(lo - vector(x), 0) + np.maximum(vector(x) - hi, 0)


atoms = SimpleNamespace(
    difference=difference,
    norm=lambda v, p=2, axis=None: np.linalg.norm(vector(v), ord=p, axis=axis),
    l2_distance=lambda a, b: float(np.linalg.norm(difference(a, b).reshape(-1))),
    direction_angle=direction_angle,
    quaternion_angle=quaternion_angle,
    overlap=overlap,
    point_to_set_distance=point_to_set_distance,
    interval_violation=interval_violation,
    membership=lambda x, values: x in values,
    equal=np.array_equal,
    mean=np.mean,
    min=np.min,
    max=np.max,
    sum=np.sum,
    clip=np.clip,
)
