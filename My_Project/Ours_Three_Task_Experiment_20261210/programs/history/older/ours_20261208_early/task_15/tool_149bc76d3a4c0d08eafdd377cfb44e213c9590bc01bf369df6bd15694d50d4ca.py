"""Candidate 03 - declarative gate-table audit of one recorded cup detection.

Same frozen contract, expressed as data rather than as an if/elif chain: the
recorded observation is validated against a small field table, the three ladder
measurements are reduced with ``functools.reduce`` (per-axis column extremes,
maximum magnitude, maximum span), and the fixed verdict order
too_few_points -> extent_too_large -> span_too_large is walked as a declared
tuple of gate records until the first one fires.

Reported values are the recorded point count (the count the gate uses, not the
number of stride-subsampled rows), ``max(abs(extent_m))`` in metres and the
largest per-axis peak-to-peak span of the recorded world-frame cloud in metres.
Nothing is clipped, repaired or defaulted; an observation that cannot be audited
yields the declared ``insufficient_evidence`` rejection report.
"""

from __future__ import annotations

import base64
import io
import math
from functools import reduce

# Declared critic constants of the frozen contract.
MIN_POINTS = 18
MAX_DIM_M = 0.16
SPAN_FACTOR = 2.2
SPAN_LIMIT_M = SPAN_FACTOR * MAX_DIM_M  # 0.352 m span gate

FIELD_ORDER = ("target_entity", "point_count", "extent_m", "points_world")

REJECTION = {"status": "insufficient_evidence"}


class MalformedObservation(ValueError):
    """A recorded value cannot be audited as it was recorded."""


def _unwrap(value):
    """Recursively restore values carried in the public transport wrapper."""
    if isinstance(value, dict):
        tag = value.get("__ours_type__")
        if tag is None:
            return {key: _unwrap(item) for key, item in value.items()}
        if tag == "dict":
            table = value.get("items") or {}
            if not isinstance(table, dict):
                raise MalformedObservation("encoded mapping lacks an item table")
            return {key: _unwrap(item) for key, item in table.items()}
        if tag in ("list", "tuple"):
            table = value.get("items")
            if not isinstance(table, list):
                raise MalformedObservation("encoded sequence lacks an item list")
            entries = [_unwrap(item) for item in table]
            return tuple(entries) if tag == "tuple" else entries
        if tag == "float":
            return float(value.get("value"))
        if tag == "ndarray":
            import numpy

            data = base64.b64decode(value["npy"], validate=True)
            return numpy.load(io.BytesIO(data), allow_pickle=False)
        return {key: _unwrap(item) for key, item in value.items()
                if key != "__ours_type__"}
    if isinstance(value, (list, tuple)):
        return [_unwrap(item) for item in value]
    return value


def _rows(value, label):
    if value is None or isinstance(value, (str, bytes, dict, complex)):
        raise MalformedObservation(label + " is not a sequence")
    try:
        entries = list(value)
    except TypeError:
        raise MalformedObservation(label + " is not a sequence")
    return entries


def _real(value, label):
    if value is None or isinstance(value, (bool, str, bytes, complex)):
        raise MalformedObservation(label + " is not a real number")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise MalformedObservation(label + " is not a real number")
    if not math.isfinite(number):
        raise MalformedObservation(label + " is not finite")
    return number


def _recorded_count(value):
    """Nonnegative integral recorded count, kept exactly as recorded."""
    number = _real(value, "point_count") if not isinstance(value, bool) else None
    if number is None:
        raise MalformedObservation("point_count is not an integer")
    if number < 0.0 or number != math.floor(number):
        raise MalformedObservation("point_count is not a nonnegative integer")
    return int(number)


def _extent_vector(value):
    entries = _rows(value, "extent_m")
    if len(entries) != 3:
        raise MalformedObservation("extent_m is not a 3-vector")
    return tuple(_real(item, "extent_m[%d]" % index)
                 for index, item in enumerate(entries))


def _cloud(value):
    entries = _rows(value, "points_world")
    if not entries:
        raise MalformedObservation("points_world is empty")
    cloud = []
    for index, row in enumerate(entries):
        cells = _rows(row, "points_world[%d]" % index)
        if len(cells) != 3:
            raise MalformedObservation("points_world[%d] is not 3-D" % index)
        cloud.append(tuple(_real(cell, "points_world[%d][%d]" % (index, axis))
                           for axis, cell in enumerate(cells)))
    return cloud


def _extent_maximum(extent):
    """max(abs(extent_m)) reduced over the recorded components."""
    magnitudes = [reduce(max, (abs(item),), 0.0) for item in extent]
    return reduce(max, magnitudes, 0.0)


def _cloud_span(cloud):
    """max over axes of (column maximum - column minimum)."""
    columns = list(zip(*cloud))
    highs = [reduce(max, column) for column in columns]
    lows = [reduce(min, column) for column in columns]
    spans = [high - low for high, low in zip(highs, lows)]
    return reduce(max, spans)


# Declared ladder, in the frozen order. Each gate is (name, measurement, limit,
# comparison); the walk stops at the first comparison that is true.
GATE_TABLE = (
    ("too_few_points", "point_count", MIN_POINTS, lambda value, limit: value < limit),
    ("extent_too_large", "extent_max_m", MAX_DIM_M, lambda value, limit: value > limit),
    ("span_too_large", "cloud_span_m", SPAN_LIMIT_M, lambda value, limit: value > limit),
)


def _first_failing_gate(measurements):
    for name, key, limit, fails in GATE_TABLE:
        if fails(measurements[key], limit):
            return name
    return "none"


def run(inputs):
    """Audit one recorded cup detection; see the module docstring."""
    try:
        recorded = _unwrap(inputs)
    except MalformedObservation:
        return dict(REJECTION)
    if not isinstance(recorded, dict):
        return dict(REJECTION)
    missing = [field for field in FIELD_ORDER if field not in recorded]
    if missing:
        return dict(REJECTION)

    entity = recorded["target_entity"]
    if not isinstance(entity, str) or not entity.strip():
        return dict(REJECTION)

    try:
        point_count = _recorded_count(recorded["point_count"])
        extent = _extent_vector(recorded["extent_m"])
        cloud = _cloud(recorded["points_world"])
    except MalformedObservation:
        return dict(REJECTION)

    measurements = {
        "point_count": point_count,
        "extent_max_m": _extent_maximum(extent),
        "cloud_span_m": _cloud_span(cloud),
    }
    if not math.isfinite(measurements["extent_max_m"]) or\
            not math.isfinite(measurements["cloud_span_m"]):
        return dict(REJECTION)

    rejected_by = _first_failing_gate(measurements)
    return {
        "usable": bool(rejected_by == "none"),
        "rejected_by": rejected_by,
        "point_count": int(measurements["point_count"]),
        "extent_max_m": float(measurements["extent_max_m"]),
        "cloud_span_m": float(measurements["cloud_span_m"]),
    }
