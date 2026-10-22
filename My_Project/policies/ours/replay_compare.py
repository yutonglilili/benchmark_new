"""Frozen, type-aware reference comparisons; similarity is not task quality."""
import math


def missing_output_reference(case):
    """Recorder failure is absence of a label, not an algorithm contradiction."""
    return (not case.get('output_replayable') and not case.get('tool_error')
            and bool(case.get('recording_error')))


def validate_comparison(value):
    if not isinstance(value, dict) or set(value) - {'mode', 'atol', 'rtol', 'position_path', 'rotation_path'}:
        raise ValueError('invalid replay_comparison')
    if value.get('mode', 'exact') not in {'exact', 'numeric', 'unsigned_axis', 'quaternion', 'pose', 'pointcloud'}:
        raise ValueError('unsupported replay comparison mode')
    for key in ('atol', 'rtol'):
        if key in value and (type(value[key]) not in (int, float) or not math.isfinite(value[key]) or value[key] < 0):
            raise ValueError('comparison tolerances must be finite and nonnegative')
    if value.get('mode') == 'pose' and not all(isinstance(value.get(k), list) for k in ('position_path', 'rotation_path')):
        raise ValueError('pose comparison requires explicit position and rotation paths')


def at_path(value, path):
    for key in path:
        value = value[key]
    return value


def equivalent(encoded_a, encoded_b, spec):
    from .runtime import decode
    import numpy as np
    comparison = spec.get('replay_comparison', {})
    validate_comparison(comparison)
    mode = comparison.get('mode', 'exact')
    if mode == 'exact':
        return encoded_a == encoded_b
    atol, rtol = comparison.get('atol', 1e-8), comparison.get('rtol', 1e-6)
    a, b = decode(encoded_a), decode(encoded_b)

    def numeric(x, y):
        if isinstance(x, dict) and isinstance(y, dict):
            return x.keys() == y.keys() and all(numeric(x[k], y[k]) for k in x)
        if isinstance(x, (list, tuple)) and isinstance(y, (list, tuple)):
            return type(x) is type(y) and len(x) == len(y) and all(numeric(i, j) for i, j in zip(x, y))
        if x is None or y is None or isinstance(x, (str, bool)) or isinstance(y, (str, bool)):
            return type(x) is type(y) and x == y
        x, y = np.asarray(x), np.asarray(y)
        return x.shape == y.shape and bool(np.isfinite(x).all() and np.isfinite(y).all()
                                          and np.allclose(x, y, atol=atol, rtol=rtol))

    def quaternion(x, y):
        x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
        if x.shape != (4,) or y.shape != (4,) or not np.isfinite(x).all() or not np.isfinite(y).all():
            return False
        # Norm is part of reproduction; q and -q represent the same rotation.
        return bool(np.allclose(x, y, atol=atol, rtol=rtol) or np.allclose(x, -y, atol=atol, rtol=rtol))

    try:
        if mode == 'numeric':
            return numeric(a, b)
        if mode == 'unsigned_axis':
            return numeric(a, b) or numeric(a, -np.asarray(b))
        if mode == 'quaternion':
            return quaternion(a, b)
        if mode == 'pose':
            return numeric(at_path(a, comparison['position_path']), at_path(b, comparison['position_path'])) and quaternion(
                at_path(a, comparison['rotation_path']), at_path(b, comparison['rotation_path']))
        if mode == 'pointcloud':
            x = np.asarray(a.points if hasattr(a, 'points') else a, dtype=float)
            y = np.asarray(b.points if hasattr(b, 'points') else b, dtype=float)
            if x.shape != y.shape or x.ndim != 2 or x.shape[1] != 3 or not np.isfinite(x).all() or not np.isfinite(y).all():
                return False
            if not len(x):
                return True
            # Sort actual point multisets, preserving duplicates. Nearest-neighbor
            # distance alone can confuse [p,p,q] with [p,q,q].
            ix = np.lexsort(x.T[::-1]); iy = np.lexsort(y.T[::-1])
            if not numeric(x[ix], y[iy]):
                return False
            for name in ('colors', 'normals'):
                if hasattr(a, name) or hasattr(b, name):
                    ax, by = np.asarray(getattr(a, name, [])), np.asarray(getattr(b, name, []))
                    if ax.shape != by.shape or (len(ax) and not numeric(ax[ix], by[iy])):
                        return False
            return True
    except (ValueError, TypeError, KeyError, IndexError):
        return False
    return False
