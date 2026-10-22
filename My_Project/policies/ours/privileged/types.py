"""Immutable SI/world readings; poses use named Ours pose v1 XYZW fields."""
from dataclasses import dataclass
from typing import Any

import numpy as np


class PrivilegedDataError(RuntimeError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(f"{code}: {message}")


@dataclass(frozen=True)
class Stamp:
    env_id: int
    sim_step: int
    episode_step: int
    simulation_time_s: float


def freeze(value):
    """Return detached arrays: callers cannot modify simulator buffers."""
    if isinstance(value, np.ndarray):
        value = value.copy()
        value.flags.writeable = False
    elif isinstance(value, dict):
        # A result owns this mapping; no mapping aliases simulator internals.
        value = {k: freeze(v) for k, v in value.items()}
    elif isinstance(value, (list, tuple)):
        value = tuple(freeze(v) for v in value)
    return value


def validate_numbers(value, *, allow_infinity=False):
    """Reject invalid live values; unbounded authored limits are explicit facts."""
    if isinstance(value, np.ndarray) and np.issubdtype(value.dtype, np.number):
        valid = not np.isnan(value).any() if allow_infinity else np.isfinite(value).all()
        if not valid:
            raise PrivilegedDataError("invalid_numeric_data", "nonfinite live reading")
    elif isinstance(value, (float, np.floating)):
        if np.isnan(value) or (not allow_infinity and not np.isfinite(value)):
            raise PrivilegedDataError("invalid_numeric_data", "nonfinite live reading")
    elif isinstance(value, dict):
        for child in value.values():
            validate_numbers(child, allow_infinity=allow_infinity)
    elif isinstance(value, (list, tuple)):
        for child in value:
            validate_numbers(child, allow_infinity=allow_infinity)


@dataclass(frozen=True, repr=False)
class Reading:
    data: Any
    stamp: Stamp
    source: str

    def to_dict(self, *, max_chars=8192, max_items=8, offset=0):
        """Bounded text summary; full numerical data remains in ``data``.

        ``offset`` pages the top-level meshes/shapes collection. Array
        ``data_path`` fields are JSON pointers rooted at this reading's data.
        """
        from .output import summarize
        return summarize(self, max_chars=max_chars, max_items=max_items, offset=offset)

    def to_json(self, **options):
        import json
        return json.dumps(self.to_dict(**options), allow_nan=False)

    def __repr__(self):
        return self.to_json()

    def save(self, output_dir, **summary_options):
        """Lossless snapshot files plus a bounded summary with file references."""
        from .output import save
        return save(self, output_dir, **summary_options)

    @classmethod
    def load(cls, manifest_path):
        from .output import load
        return load(manifest_path)
