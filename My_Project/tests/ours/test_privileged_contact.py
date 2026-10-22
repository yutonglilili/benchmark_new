"""Reject unavailable/partial native contact data rather than invent truth."""
from types import SimpleNamespace

import numpy as np
import pytest

from policies.ours.privileged.contact import ContactDetails
from policies.ours.privileged.types import PrivilegedDataError


def reader(count=1, start=0, step=2):
    detail = object.__new__(ContactDetails)
    detail.capacity, detail.created_step = 4, 1
    force = np.array([[2.], [0.], [0.], [0.]])
    points = np.array([[1., 2., 3.], [0., 0., 0.], [0., 0., 0.], [0., 0., 0.]])
    normals = np.array([[0., 0., 1.], [0., 0., 0.], [0., 0., 0.], [0., 0., 0.]])
    packet = (force, points, normals, np.zeros((4, 1)), np.array([[count]]), np.array([[start]]))
    detail.backend = SimpleNamespace(stamp=lambda: SimpleNamespace(sim_step=step),
                                     env=SimpleNamespace(sim=SimpleNamespace(get_physics_dt=lambda: .01)))
    detail.views = {("a", "b"): SimpleNamespace(get_contact_data=lambda dt: packet)}
    return detail, packet


def test_native_contacts_preserve_values_and_do_not_invent_shape_or_friction():
    detail, packet = reader()
    row = detail.read(["a"], "b")[0]
    np.testing.assert_array_equal(row["points_world"], packet[1][:1])
    np.testing.assert_array_equal(row["normal_force_n"], [2.])
    assert row["count"] == 1
    assert not row["shape_identity_available"] and not row["friction_available"]
    packet[1][0] = 100
    np.testing.assert_array_equal(row["points_world"], [[1., 2., 3.]])


def test_empty_native_contact_is_distinct_from_unavailable():
    detail, _ = reader(count=0)
    assert detail.read(["a"], "b")[0]["points_world"].shape == (0, 3)
    with pytest.raises(PrivilegedDataError, match="contact_details_unavailable"):
        detail.read(["unknown"], "b")
    fresh, _ = reader(step=1)
    with pytest.raises(PrivilegedDataError, match="contact_details_unavailable"):
        fresh.read(["a"], "b")


@pytest.mark.parametrize("count,start", [(4, 0), (3, 2), (-1, 0), (1, -1)])
def test_native_capacity_exhaustion_is_not_silent_truncation(count, start):
    detail, _ = reader(count=count, start=start)
    with pytest.raises(PrivilegedDataError, match="contact_buffer_exhausted"):
        detail.read(["a"], "b")


def test_invalid_native_contact_values_are_rejected():
    detail, packet = reader()
    packet[1][0, 0] = np.nan
    with pytest.raises(PrivilegedDataError, match="invalid_contact_data"):
        detail.read(["a"], "b")


def test_force_only_view_does_not_fake_unavailable_contact_points():
    detail, _ = reader()
    detail.capacity = 0
    detail.views[("a", "b")].get_contact_force_matrix = lambda dt: np.array([[[1., 2., 3.]]])
    np.testing.assert_array_equal(detail.forces(["a"], "b"), [[1., 2., 3.]])
    with pytest.raises(PrivilegedDataError, match="contact_details_unavailable"):
        detail.read(["a"], "b")
