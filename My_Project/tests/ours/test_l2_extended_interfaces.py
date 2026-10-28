from types import SimpleNamespace

import numpy as np
from policies.ours.inner.measurements import candidate_pose_check, candidate_trajectory_check
from policies.ours.privileged.scene import PrivilegedScene
from policies.ours.privileged.types import Stamp


class Backend:
    def __init__(self):
        self.clock = Stamp(0, 4, 4, .2)
        self._camera_ids = ['head_camera']
        self._robot_ids = ['lift2']

    def stamp(self):
        return self.clock

    def begin_read(self):
        pass

    def camera_state(self, camera):
        return {'camera_id': camera, 'availability': {'pose': 'available'}, 'intrinsic_matrix': None}, 'fixture_camera'

    def part_structure(self, entity):
        return {'entity_id': entity, 'parts': [{'prim_path': '/object', 'is_mesh': True}],
                'semantic_labels': 'not_provided'}, 'fixture_structure'

    def robot_state(self, robot):
        return {'robot_id': robot, 'links': [], 'availability': {'links': 'unavailable'}}, 'fixture_robot'


def test_extended_l2_queries_are_atomic_readings_and_catalogued():
    backend = Backend()
    scene = object.__new__(PrivilegedScene)
    scene._backend = backend
    scene.entities = {'object': '/object'}
    scene.joints = {}
    assert scene.get_camera_state('head_camera').data['camera_id'] == 'head_camera'
    assert scene.get_part_structure('object').data['semantic_labels'] == 'not_provided'
    assert scene.get_robot_state('lift2').data['robot_id'] == 'lift2'
    catalog = scene.scene_catalog()
    assert catalog['cameras'] == ['head_camera'] and catalog['robots'] == ['lift2']


class CollisionScene:
    def get_collision_geometry(self, *, detail):
        assert detail == 'bounds'
        return SimpleNamespace(data={'shapes': [{'prim_path': '/wall',
            'bounds_world': np.array([[0., 0., 0.], [1., 1., 1.]])}]})


def test_l2_candidate_checks_remain_conservative_point_and_sampled_path_checks():
    scene = CollisionScene()
    blocked = candidate_pose_check(scene, {'position': [.5, .5, .5]})
    free = candidate_pose_check(scene, {'position': [2., 2., 2.]})
    assert not blocked['collision_free'] and free['collision_free']
    path = candidate_trajectory_check(scene, [[2., 2., 2.], [.5, .5, .5]])
    assert not path['collision_free'] and path['first_violation_index'] == 1
