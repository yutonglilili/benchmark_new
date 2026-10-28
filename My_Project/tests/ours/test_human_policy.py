from types import SimpleNamespace
import importlib.util

import numpy as np

from policies.ours.config import resolve_method
from policies.ours.inner.evidence import publish_cases
from policies.ours.inner.evaluate import candidate_boundary
from policies.ours.l3 import HumanPolicy


class _FakeReading:
    def __init__(self, data):
        self.data = data
        self.source = 'fixture'
        self.stamp = {'sim_step': 1}


class _FakeL2:
    def __init__(self):
        self.poses = {
            'microwave': {'position': [1., 2., .5], 'quaternion_xyzw': [0., 0., 0., 1.]},
        }

    def get_pose(self, entity_id):
        return _FakeReading(self.poses[entity_id])

    def get_surface_geometry(self, entity_id):
        center = np.asarray(self.poses[entity_id]['position'])
        extent = np.asarray([.4, .2, .3])
        lo, hi = center - extent, center + extent
        points = np.asarray([[x, y, z] for x in (lo[0], hi[0])
                             for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        return _FakeReading({'meshes': [{'vertices_world': points}]})

    def get_part_structure(self, entity_id):
        return _FakeReading({'parts': []})

    def get_robot_state(self, robot_id='robot'):
        return _FakeReading({'root_pose': self.poses['microwave']})

    def check_candidate_pose(self, candidate):
        return {'collision_free': True, 'candidate_position': candidate['position']}


class _RichL2:
    """Small recorded-style scene for the manual-code geometry priors."""
    def __init__(self):
        self.poses = {
            'panel': {'position': [0., 0., .5], 'quaternion_xyzw': [0., 0., 0., 1.]},
            'item': {'position': [0., 0., .2], 'quaternion_xyzw': [0., 0., 0., 1.]},
            'support': {'position': [0., 0., 0.], 'quaternion_xyzw': [0., 0., 0., 1.]},
            'robot': {'position': [2., 0., .4], 'quaternion_xyzw': [0., 0., 0., 1.]},
        }

    @staticmethod
    def _box(lo, hi):
        values = [[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1])
                  for z in (lo[2], hi[2])]
        return {'meshes': [{'vertices_world': np.asarray(values, dtype=float)}]}

    def get_pose(self, entity_id):
        return _FakeReading(self.poses[entity_id])

    def get_surface_geometry(self, entity_id):
        if entity_id == 'panel':
            return _FakeReading(self._box([-.05, -.4, 0.], [.05, .4, 1.]))
        if entity_id == 'item':
            return _FakeReading(self._box([-.3, -.08, 0.], [.3, .08, .2]))
        return _FakeReading(self._box([-.8, -.5, 0.], [.8, .5, .2]))

    def get_part_structure(self, entity_id):
        return _FakeReading({'parts': []})

    def get_robot_state(self, robot_id='robot'):
        return _FakeReading({'root_pose': self.poses['robot']})

    def get_joint_axis(self, joint_id):
        return _FakeReading({'kind': 'revolute', 'point_world': [0., 0., .5],
                             'direction_world': [0., 0., 1.]})

    def check_candidate_pose(self, candidate):
        return {'collision_free': True}


def test_human_policy_expresses_asset_specific_grasp_and_place_priors():
    policy = HumanPolicy()
    microwave = {'asset_family': 'microwave', 'structure_type': 'hinged_door'}
    drawer = {'structure_type': 'drawer', 'articulation_type': 'prismatic'}
    assert policy.select_operable_target(microwave)['recommendation']['preferred_part'] == 'front_handle'
    assert policy.recommend_grasp_pose(microwave)['recommendation']['orientation_template'] == 'horizontal_leading'
    assert policy.recommend_place_pose(microwave)['recommendation']['orientation_template'] == 'horizontal_leading'
    assert policy.recommend_grasp_pose(drawer)['recommendation']['orientation_template'] == 'top_down'
    assert policy.recommend_place_pose({'asset_family': 'container'})['recommendation']['orientation_template'] == 'container_bottom_support'
    assert policy.recommend_docking_pose(drawer)['recommendation']['dock_side'] == 'drawer_front'
    assert policy.recommend_fallback(microwave)['recommendation']['orientation_template'] == 'side_leading'


def test_human_policy_is_unknown_without_a_matching_experience_rule():
    result = HumanPolicy().recommend_grasp_pose({'asset_family': 'unseen_asset'})
    assert result['status'] == 'unknown'
    assert result['recommendation'] is None
    assert result['confidence'] == 0.


def test_human_policy_instantiates_rule_with_l2_geometry():
    policy = HumanPolicy()
    descriptor = {'asset_family': 'microwave', 'structure_type': 'hinged_door', 'asset_id': 'microwave'}
    result = policy.recommend_grasp_pose(descriptor, scene=_FakeL2(), asset_id='microwave')
    assert result['status'] == 'ok'
    assert result['grasp_pose']['pose_format'] == 'ours.pose/v1'
    assert result['grasp_pose']['frame'] == 'world'
    assert result['contact_point_world'] == [1.4, 2.0, 0.5]
    assert result['validation']['collision_free'] is True


def test_manual_geometry_priors_compute_topdown_rim_and_support_dock():
    policy, scene = HumanPolicy(), _RichL2()
    elongated = policy.recommend_grasp_pose(
        {'asset_family': 'banana', 'object_family': 'elongated', 'object_id': 'item'}, scene=scene)
    assert elongated['status'] == 'ok'
    assert elongated['contact_construction'] == 'topdown_principal'
    # The manual convention is TCP local +X toward the object (world down).
    from policies.ours.l3 import _quat_matrix
    assert np.allclose(_quat_matrix(elongated['grasp_pose']['quaternion_xyzw'])[:, 0], [0., 0., -1.])

    bowl = policy.recommend_grasp_pose(
        {'asset_family': 'bowl', 'object_id': 'item'}, scene=scene)
    assert bowl['status'] == 'ok' and bowl['contact_construction'] == 'rim_radial'
    assert bowl['contact_point_world'][2] == .2

    dock = policy.recommend_docking_pose(
        {'asset_family': 'banana', 'asset_id': 'item', 'support_id': 'support',
         'target_id': 'item'}, scene=scene, asset_id='item', support_id='support', target_id='item')
    assert dock['status'] == 'ok'
    assert dock['dock_construction'] == 'support_near_edge'
    assert dock['requires_refinement'] is True


def test_operable_target_uses_l2_joint_axis_for_operation_direction():
    policy, scene = HumanPolicy(), _RichL2()
    result = policy.select_operable_target(
        {'structure_type': 'hinged_door', 'articulation_type': 'revolute',
         'asset_id': 'panel', 'joint_id': 'hinge'}, scene=scene, asset_id='panel')
    assert result['status'] == 'ok'
    assert result['target']['operation_mode'] == 'revolute_tangent'
    assert np.allclose(result['target']['operation_direction_world'], [0., 1., 0.])


def test_human_policy_publication_is_opt_in_and_candidate_import_is_denied(tmp_path):
    def publish(workspace, name, value, *, text=False):
        path = workspace / 'inputs' / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value if text else __import__('json').dumps(value))
        return 'inputs/' + name

    disabled = SimpleNamespace(seeds={'development': [1, 2, 3, 4]}, settings={'inner_mode': 'privileged'}, publish=publish)
    publish_cases(disabled, tmp_path / 'disabled', 'cases', {'cases': [], 'executions': []})
    assert not (tmp_path / 'disabled/inputs/human_policy.py').exists()

    enabled = SimpleNamespace(seeds={'development': [1, 2, 3, 4]},
                              settings={'inner_mode': 'privileged', 'human_policy_enabled': True,
                                        'human_policy_ruleset': 'builtin_v1'}, publish=publish)
    publish_cases(enabled, tmp_path / 'enabled', 'cases', {'cases': [], 'executions': []})
    assert (tmp_path / 'enabled/inputs/human_policy.py').is_file()
    assert (tmp_path / 'enabled/inputs/human_policy_rules.json').is_file()
    assert (tmp_path / 'enabled/inputs/human_policy_manifest.json').is_file()
    spec = importlib.util.spec_from_file_location('published_human_policy', tmp_path / 'enabled/inputs/human_policy.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    # A rule can be loaded without scene facts, but concrete poses require an
    # L2 scene at the call site.
    assert module.HumanPolicy().recommend_grasp_pose({'asset_family': 'microwave', 'structure_type': 'hinged_door'})['status'] == 'strategy_only'

    candidate = tmp_path / 'candidate.py'
    for source in ('from human_policy import HumanPolicy\ndef run(inputs): return 1\n',
                   'from l3 import HumanPolicy\ndef run(inputs): return 1\n',
                   'open("inputs/human_policy.py").read()\ndef run(inputs): return 1\n'):
        candidate.write_text(source)
        assert candidate_boundary(candidate)
    assert resolve_method({'human_policy_enabled': True})['human_policy_ruleset'] == 'builtin_v1'
