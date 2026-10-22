import sys
from enum import Enum
from types import SimpleNamespace

import numpy as np
import pytest

from policies.ours.privileged.backend import IsaacBackend
from policies.ours.privileged.types import PrivilegedDataError


def backend(monkeypatch):
    class ContactSensor:pass
    monkeypatch.setitem(sys.modules,'isaaclab.sensors',SimpleNamespace(ContactSensor=ContactSensor))
    class ObjectType(Enum):
        Invalid = 0
        RigidBody = 1
    monkeypatch.setitem(sys.modules,'omni.physics.tensors',SimpleNamespace(ObjectType=ObjectType))
    b=IsaacBackend.__new__(IsaacBackend);b.prefix='/World/envs/env_0';b._groups={'left'}
    b.entities={'left':b.prefix+'/finger_.*'}
    b._runtime_path=lambda p:p
    b.resolve=lambda name:SimpleNamespace(GetPath=lambda:b.prefix+'/'+name)
    b.stamp=lambda:SimpleNamespace(episode_step=34)
    s=ContactSensor();s.is_initialized=True
    s.cfg=SimpleNamespace(prim_path=b.entities['left'],filter_prim_paths_expr=[b.prefix+'/bowl'])
    s.contact_physx_view=SimpleNamespace(sensor_paths=[b.prefix+'/finger_0',b.prefix+'/finger_1'],
        get_contact_force_matrix=lambda dt:np.array([[[3.,0,0]],[[-3.,0,0]]]))
    def late_pair(*args):raise AssertionError('a newly created pair view must not replace the already initialized single-env sensor')
    b._contact_details=SimpleNamespace(forces=late_pair,read=lambda *args:[])
    b.env=SimpleNamespace(num_envs=1,scene=SimpleNamespace(sensors={'left':s}),sim=SimpleNamespace(
        get_physics_dt=lambda:0.01,
        physics_sim_view=SimpleNamespace(device_ordinal=0,get_object_type=lambda path:ObjectType.RigidBody)))
    return b,s


def test_first_force_read_uses_initialized_exact_single_env_native_tensor(monkeypatch):
    b,_=backend(monkeypatch);data,source=b.contact('left','bowl')
    assert source=='physics_contact_sensor' and data['force_view']=='single_environment_configured_sensor'
    np.testing.assert_array_equal(data['normal_forces_world'],[[3,0,0],[-3,0,0]])
    assert data['force_threshold_exceeded']  # Opposite fingers must not cancel.
    reverse,_=b.contact('bowl','left')
    np.testing.assert_array_equal(reverse['normal_forces_world'],-data['normal_forces_world'])


def test_unready_sensor_or_inconsistent_native_tensor_is_not_reported_as_zero(monkeypatch):
    b,s=backend(monkeypatch);s.is_initialized=False
    with pytest.raises(PrivilegedDataError,match='needs a physics step'):b.contact('left','bowl')
    s.is_initialized=True;b.stamp=lambda:SimpleNamespace(episode_step=0)
    with pytest.raises(PrivilegedDataError,match='needs a physics step'):b.contact('left','bowl')
    b.stamp=lambda:SimpleNamespace(episode_step=34)
    s.contact_physx_view.get_contact_force_matrix=lambda dt:np.zeros((1,1,3))
    with pytest.raises(PrivilegedDataError,match='dimensions'):b.contact('left','bowl')


def test_multiple_envs_keep_exact_pair_views_without_wildcard_force_mix(monkeypatch):
    b,s=backend(monkeypatch);b.env.num_envs=2
    def ambiguous(*args):raise AssertionError('do not use clone wildcard sensor matrix')
    s.contact_physx_view.get_contact_force_matrix=ambiguous
    b._contact_details.forces=lambda paths,target:np.array([[1.,0,0],[0,2,0]])
    data,_=b.contact('left','bowl')
    assert data['force_view']=='exact_environment_pair_view'
    np.testing.assert_array_equal(data['normal_forces_world'],[[1,0,0],[0,2,0]])


@pytest.mark.parametrize('detail', ['forces', 'points'])
def test_unregistered_gpu_filter_zero_matrix_is_unavailable(monkeypatch, detail):
    b, sensor = backend(monkeypatch)
    object_type = sys.modules['omni.physics.tensors'].ObjectType
    b.env.sim.physics_sim_view.get_object_type = lambda path: object_type.Invalid
    sensor.contact_physx_view.get_contact_force_matrix = lambda dt: np.zeros((2,1,3))
    with pytest.raises(PrivilegedDataError) as error:
        b.contact('left','bowl',detail=detail)
    assert error.value.code == 'contact_filter_unavailable'


def test_native_filter_type_query_failure_is_not_silently_accepted(monkeypatch):
    b, _ = backend(monkeypatch)
    def failed(path):
        raise RuntimeError('native type unavailable')
    b.env.sim.physics_sim_view.get_object_type = failed
    with pytest.raises(PrivilegedDataError, match='native type unavailable'):
        b.contact('left','bowl')
