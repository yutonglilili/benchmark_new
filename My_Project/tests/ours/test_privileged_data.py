"""Numerical and isolation contracts; live coverage is in the Isaac CLI."""
from types import SimpleNamespace

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from policies.ours.privileged import PrivilegedScene, PrivilegedDataError
from policies.ours.privileged.backend import IsaacBackend, matrix_pose, rotation_without_guessing
from policies.ours.privileged_validation.geometry import joint_coordinate, triangulate_polygons
from policies.ours.privileged.types import Stamp, validate_numbers


@pytest.mark.parametrize('counts,indices', [([], []), ([2], [0, 1]),
                                          ([3], [0, 1]), ([3], [0, 1, 3])])
def test_invalid_mesh_topology_reports_unavailable_with_the_actual_prim(counts, indices):
    backend = object.__new__(IsaacBackend)
    backend._mesh_local = lambda _: {'points': np.eye(3), 'topology': None}
    mesh = SimpleNamespace(
        GetFaceVertexCountsAttr=lambda: SimpleNamespace(Get=lambda: counts),
        GetFaceVertexIndicesAttr=lambda: SimpleNamespace(Get=lambda: indices))
    backend.Geom = SimpleNamespace(Mesh=lambda _: mesh)
    prim = SimpleNamespace(GetPath=lambda: '/World/envs/env_0/scene/bad_mesh')
    with pytest.raises(PrivilegedDataError, match='invalid_geometry.*bad_mesh'):
        backend._mesh(prim)


def joint_reader(kind, axis, value, limits):
    backend = object.__new__(IsaacBackend)
    joint = SimpleNamespace(GetName=lambda: "joint")
    backend._joint = lambda _: joint
    backend._joint_kind_axis = lambda _: (kind, axis)
    backend.env = SimpleNamespace(scene=SimpleNamespace(articulations={}))
    second = np.eye(4)
    if kind == "prismatic":
        second[:3, 3] = axis * value
    else:
        second[:3, :3] = Rotation.from_rotvec(axis * value).as_matrix()
    # A nontrivial world rotation/translation catches world-vs-joint mistakes.
    world = matrix_pose([2, -1, 3], [.707106781, 0, 0, .707106781])
    backend._joint_frame = lambda _, i: world if i == 0 else world @ second
    backend.joint_limits = lambda _: ({"lower": limits[0], "upper": limits[1]}, "test")
    return backend


def analyzed_position(backend, kind, axis):
    return joint_coordinate({"kind": kind, "axis_local": axis,
                             "frame0_world": backend._joint_frame(None, 0),
                             "frame1_world": backend._joint_frame(None, 1)}, backend.joint_limits(None)[0])


@pytest.mark.parametrize("axis", np.eye(3))
@pytest.mark.parametrize("position", [-.15, 0, .15])
def test_prismatic_signed_coordinate(axis, position):
    b = joint_reader("prismatic", axis, position, (-.2, .2))
    data = analyzed_position(b, "prismatic", axis)
    assert data["position"] == pytest.approx(position)
    assert data["translation_residual_m"] < 1e-12
    assert data["rotation_residual_rad"] < 1e-12
    assert data["measurement"] == "geometric_analysis_not_native_joint_state"
    with pytest.raises(PrivilegedDataError, match="joint_state_unavailable"):
        b.joint_position("joint")


@pytest.mark.parametrize("axis", np.eye(3))
@pytest.mark.parametrize("angle", [-1.2, 0, 1.2, 3.5])
def test_revolute_signed_coordinate_and_branch(axis, angle):
    b = joint_reader("revolute", axis, angle, (angle - .1, angle + .1))
    data = analyzed_position(b, "revolute", axis)
    assert data["position"] == pytest.approx(angle)
    assert data["rotation_residual_rad"] < 1e-12


def test_reading_detaches_and_rejects_simulation_progress():
    array = np.ones(3)
    b = SimpleNamespace(stamp=lambda: Stamp(0, 1, 1, .1), pose=lambda _: ({"position": array}, "test"))
    scene = object.__new__(PrivilegedScene)
    scene._backend = b
    result = scene.get_pose("object")
    array[0] = 8
    assert result.data["position"][0] == 1
    with pytest.raises(ValueError):
        result.data["position"][0] = 9
    stamps = iter([Stamp(0, 1, 1, .1), Stamp(0, 2, 2, .2)])
    b.stamp = lambda: next(stamps)
    with pytest.raises(PrivilegedDataError, match="state_changed"):
        scene.get_pose("object")


def test_polygon_topology_and_serialization():
    np.testing.assert_array_equal(triangulate_polygons([4, 3], [0, 1, 2, 3, 3, 2, 4]),
                                  [[0, 1, 2], [0, 2, 3], [3, 2, 4]])
    with pytest.raises(ValueError, match="invalid polygon"):
        triangulate_polygons([3], [0, 1, 2, 3])


def test_off_axis_residual_is_not_hidden():
    b = joint_reader("prismatic", np.array([1, 0, 0]), .1, (-.2, .2))
    original = b._joint_frame
    def displaced(joint, index):
        frame = original(joint, index).copy()
        if index == 1:
            frame[:3, 3] += original(joint, 0)[:3, :3] @ [0, .02, 0]
        return frame
    b._joint_frame = displaced
    assert analyzed_position(b, "prismatic", np.array([1, 0, 0]))["translation_residual_m"] == pytest.approx(.02)


@pytest.mark.parametrize("limits", [(-7, 7), (-np.inf, np.inf)])
def test_geometric_joint_analysis_does_not_invent_angle_branch(limits):
    b = joint_reader("revolute", np.array([1, 0, 0]), 0, limits)
    with pytest.raises(ValueError):
        analyzed_position(b, "revolute", np.array([1, 0, 0]))


def test_geometric_analysis_preserves_limit_violation_without_clamping():
    b = joint_reader("revolute", np.array([1, 0, 0]), .01, (-1, 0))
    data = analyzed_position(b, "revolute", np.array([1, 0, 0]))
    assert data["position"] == pytest.approx(.01)
    assert data["outside_authored_limits"]


def test_pose_rejects_guessed_rotation_for_shear_and_reflection():
    rotation = Rotation.from_euler("xyz", [.3, -.2, .8]).as_matrix()
    matrix = np.eye(4)
    matrix[:3, :3] = rotation @ np.diag([2, 3, 4])
    np.testing.assert_allclose(rotation_without_guessing(matrix), rotation, atol=1e-12)
    matrix[:3, :3] = rotation @ np.array([[1, .2, 0], [0, 1, 0], [0, 0, 1]])
    with pytest.raises(PrivilegedDataError, match="ambiguous_orientation"):
        rotation_without_guessing(matrix)
    matrix[:3, :3] = rotation @ np.diag([-1, 1, 1])
    with pytest.raises(PrivilegedDataError, match="ambiguous_orientation"):
        rotation_without_guessing(matrix)


def test_live_reader_rejects_nonfinite_values_instead_of_returning_them():
    for value in ({"position": np.array([np.nan, 0, 0])}, {"normal_force": np.inf}):
        with pytest.raises(PrivilegedDataError, match="invalid_numeric_data"):
            validate_numbers(value)
    validate_numbers({"lower": -np.inf, "upper": np.inf}, allow_infinity=True)
    with pytest.raises(PrivilegedDataError, match="invalid_numeric_data"):
        validate_numbers({"lower": np.nan}, allow_infinity=True)
