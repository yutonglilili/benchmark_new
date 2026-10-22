from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from scripts.assets.build_single_skill_seeds import (  # noqa: E402
    _mesh_top_boundary_segments,
    _nearest_boundary_clearance,
    _support_polygons_near_height,
)


def _square(x0: float, y0: float, x1: float, y1: float) -> np.ndarray:
    return np.asarray(((x0, y0), (x1, y0), (x1, y1), (x0, y1)), dtype=float)


def test_adjacent_top_faces_do_not_expose_internal_support_seam() -> None:
    polygons = [_square(0.0, 0.0, 1.0, 1.0), _square(1.0, 0.0, 2.0, 1.0)]

    segments = _mesh_top_boundary_segments(polygons)

    assert len(segments) == 6
    assert not any(
        np.allclose(start, (1.0, 0.0)) and np.allclose(end, (1.0, 1.0))
        or np.allclose(start, (1.0, 1.0)) and np.allclose(end, (1.0, 0.0))
        for start, end in segments
    )


def test_concave_support_keeps_the_real_inner_boundary() -> None:
    # Three tiles form an L.  A convex hull would incorrectly fill the missing
    # upper-right quadrant and report its diagonal as a usable support edge.
    polygons = [
        _square(0.0, 0.0, 1.0, 1.0),
        _square(1.0, 0.0, 2.0, 1.0),
        _square(0.0, 1.0, 1.0, 2.0),
    ]

    segments = _mesh_top_boundary_segments(polygons)
    result = _nearest_boundary_clearance(
        np.asarray((0.90, 1.50)), np.asarray((0.05, 0.05)), segments
    )

    assert result is not None
    center_distance, object_clearance = result
    assert np.isclose(center_distance, 0.10)
    assert np.isclose(object_clearance, 0.05)


def test_nearest_boundary_clearance_accounts_for_object_half_extent() -> None:
    segments = _mesh_top_boundary_segments([_square(0.0, 0.0, 1.0, 1.0)])

    result = _nearest_boundary_clearance(
        np.asarray((0.20, 0.50)), np.asarray((0.03, 0.08)), segments
    )

    assert result is not None
    assert np.isclose(result[0], 0.20)
    assert np.isclose(result[1], 0.17)


def test_support_height_uses_work_surface_instead_of_raised_rim() -> None:
    work_surface = _square(0.0, 0.0, 1.0, 1.0)
    raised_rim = _square(0.0, 0.0, 1.0, 0.02)

    nearby = _support_polygons_near_height(
        [(0.852, work_surface), (0.902, raised_rim)],
        object_bottom_z=0.857,
    )

    assert len(nearby) == 1
    assert np.isclose(nearby[0][0], 0.005)
    assert np.array_equal(nearby[0][1], work_surface)


def test_support_height_rejects_real_penetration() -> None:
    surface = _square(0.0, 0.0, 1.0, 1.0)

    assert not _support_polygons_near_height(
        [(0.91, surface)], object_bottom_z=0.857
    )
