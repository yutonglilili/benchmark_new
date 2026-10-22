import numpy as np
import pytest
import json
import hashlib
from scipy.spatial.transform import Rotation

from policies.ours.pose_api import Pose, PublicPoseAPI


@pytest.mark.parametrize('angles', [(0, 0, 0), (.2, -.4, .8), (0, 0, 1.57), (-1., .6, -2.)])
def test_object_and_native_adapters_preserve_rotation_in_the_same_schema(angles):
    rotation = Rotation.from_euler('xyz', angles)
    xyzw = rotation.as_quat()
    wxyz = xyzw[[3, 0, 1, 2]]
    position = np.array([2., -3., .7])
    native = Pose.from_privileged({'position': position, 'quaternion_wxyz': wxyz,
                                   'reference_point': 'entity_origin', 'prim_path': '/object'})
    observed = Pose.object((position, wxyz, None, np.ones((5, 3)), None))['pose']
    for pose in (native, observed):
        np.testing.assert_array_equal(pose['quaternion_xyzw'], xyzw)
        np.testing.assert_allclose(Pose.rotation(pose), rotation.as_matrix(), atol=1e-14)
        np.testing.assert_array_equal(pose['position'], position)
        assert pose['pose_format'] == 'ours.pose/v1'
        assert pose['frame'] == 'world' and pose['position_unit'] == 'm'
        assert 'quaternion_wxyz' not in pose
    assert native['reference_point'] != observed['reference_point']
    assert not native['quaternion_xyzw'].flags.writeable


def test_robot_uses_returned_heading_and_rejects_a_misdeclared_source_order():
    yaw = .8
    q = Rotation.from_euler('z', yaw).as_quat()
    api = PublicPoseAPI(get_robot_position=lambda: (np.zeros(3), q, np.array(yaw)))
    pose = api.get_robot_pose()
    assert Pose.heading(pose) == yaw
    np.testing.assert_allclose(Pose.rotation(pose)[:, 0], [np.cos(yaw), np.sin(yaw), 0])
    with pytest.raises(ValueError, match='disagrees'):
        Pose.robot((np.zeros(3), q[[3, 0, 1, 2]], yaw))


def test_public_grasp_to_motion_argument_keeps_exact_xyzw_values():
    p = np.array([1., 2., 3.])
    q = Rotation.from_euler('xyz', [.2, -.8, .5]).as_quat()
    result = Pose.grasps(([(p, q)], [(p, -q)]))
    for pose, expected in [(result['pregrasp_poses'][0], q), (result['grasp_poses'][0], -q)]:
        xyz, orientation = Pose.move_hand_argument(pose)
        np.testing.assert_array_equal(xyz, p)
        np.testing.assert_array_equal(orientation, expected)
        np.testing.assert_allclose(Pose.rotation(pose), Rotation.from_quat(q).as_matrix())


def test_unavailable_observation_is_not_a_zero_pose():
    assert Pose.object((None,)*5)['pose'] is None
    assert Pose.grasps((None, None)) == {'pregrasp_poses': None, 'grasp_poses': None}


def test_conflicting_tags_and_wrong_units_are_rejected():
    with pytest.raises(ValueError, match='conflicting'):
        Pose.from_privileged({'position': np.zeros(3), 'quaternion_xyzw': [0,0,0,1],
                             'quaternion_wxyz': [1,0,0,0], 'reference_point': 'origin'})
    p = Pose.world(np.zeros(3), [0,0,0,1], reference_point='origin')
    with pytest.raises(ValueError, match='world/metres/XYZW/radians'):
        Pose.validate(p | {'angle_unit': 'deg'})


@pytest.mark.parametrize('q', [[0,0,0,0], [0,0,0,2], [0,0,np.nan,1], [0,0,1]])
def test_invalid_quaternions_are_not_silently_normalized_or_repaired(q):
    with pytest.raises(ValueError):
        Pose.world([0,0,0], q, reference_point='origin')


def test_recorded_public_pose_arrays_are_verified_and_normalized(tmp_path):
    from policies.ours.evidence import publish_pose_records
    api = tmp_path/'api'
    def array(name, value):
        path = api/name
        path.parent.mkdir(parents=True, exist_ok=True)
        value = np.asarray(value, dtype=float)
        np.save(path, value)
        return {'array': {'path':name, 'shape':list(value.shape), 'dtype':str(value.dtype),
                          'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}}
    q = Rotation.from_euler('z', .8).as_quat()
    for name, result in [
        ('get_robot_position', [array('robot_xyz.npy',[1,2,3]), array('robot_q.npy',q), array('yaw.npy',.8)]),
        ('get_object_pose', [array('object_xyz.npy',[2,3,4]), array('object_q.npy',q[[3,0,1,2]]), None, None, None]),
    ]:
        path = api/'operations'/name/'manifest.json'
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({'operation_id':name, 'public_name':name, 'result':result}))
    directory = tmp_path/'trial';directory.mkdir()
    source_bytes = (api/'operations/get_object_pose/manifest.json').read_bytes()
    result = json.loads(publish_pose_records(directory, api).read_text())
    assert [r['status'] for r in result['records']] == ['ok','ok']
    for row in result['records']:
        np.testing.assert_array_equal(row['pose']['quaternion_xyzw'], q)
        assert 'quaternion_wxyz' not in row['pose']
    assert (api/'operations/get_object_pose/manifest.json').read_bytes() == source_bytes


def test_recorded_pose_cannot_load_an_unhashed_or_private_array(tmp_path):
    from policies.ours.evidence import publish_pose_records
    api=tmp_path/'api';path=api/'operations/robot/manifest.json';path.parent.mkdir(parents=True)
    secret=tmp_path/'secret.npy';np.save(secret,np.zeros(3))
    value={'array':{'path':'../secret.npy','sha256':hashlib.sha256(secret.read_bytes()).hexdigest(),
                    'shape':[3],'dtype':'float64'}}
    path.write_text(json.dumps({'operation_id':'robot','public_name':'get_robot_position',
                                'result':[value,[0,0,0,1],0]}))
    directory=tmp_path/'trial';directory.mkdir()
    record=json.loads(publish_pose_records(directory,api).read_text())['records'][0]
    assert record['status']=='unavailable' and 'integrity' in record['reason']
    assert 'pose' not in record


def test_pose_view_survives_real_readonly_publication_and_inner_copy(tmp_path):
    from types import SimpleNamespace
    from policies.ours.evidence import public_execution_view
    from policies.ours.inner.evidence import publish_cases
    from policies.ours.campaign import OursCampaign
    from robolab.benchmark.aspire_workspace import publish_development_evidence

    native = tmp_path/'native'; trial = native/'oracle/run/trial'; trial.mkdir(parents=True)
    (trial/'trace.json').write_text('[]')
    api = trial.parent/'agent_evidence'
    operation = api/'operations/get_robot_position_000001'; operation.mkdir(parents=True)
    (operation/'manifest.json').write_text(json.dumps({'operation_id':operation.name,
        'public_name':'get_robot_position', 'result':[[1,2,3],[0,0,0,1],0]}))
    (api/'evidence-index.jsonl').write_text('{}\n')
    private = native/'ours_privileged'; private.mkdir(); (private/'secret.txt').write_text('PRIVATE')
    outer = tmp_path/'outer'; inner = tmp_path/'inner'
    for workspace in (outer, inner):
        for name in ('inputs','outputs','evidence'): (workspace/name).mkdir(parents=True)
    destination = outer/'evidence/execution'
    publish_development_evidence(native, destination)
    published = destination/'oracle/run/trial'
    assert published.stat().st_mode & 0o222 == 0
    execution = {'id':'actual-execution', 'seed':1, 'success':False,
                 'public_evidence_dir':str(published.relative_to(outer))}
    first = public_execution_view(outer, execution, max_bytes=100_000)
    pose_file = outer/first['public_paths']['poses']
    assert pose_file.is_relative_to(outer/'evidence/ours_pose_records')
    assert not (published/'poses.json').exists()
    content, modified = pose_file.read_bytes(), pose_file.stat().st_mtime_ns
    # Outer review and repeat shared publication must leave sealed native
    # evidence and the separate immutable derived record intact.
    publish_development_evidence(native, destination)
    second = public_execution_view(outer, execution, max_bytes=100_000)
    assert second['public_paths']['poses'] == first['public_paths']['poses']
    assert pose_file.read_bytes() == content and pose_file.stat().st_mtime_ns == modified
    assert published.stat().st_mode & 0o222 == 0
    owner = SimpleNamespace(seeds={'development':[1,2,3,4]}, settings={'max_trace_bytes':100_000},
                            publish=OursCampaign.publish)
    for stage in ('first','second'):
        relative = publish_cases(owner, inner, stage, {'cases':[], 'executions':[execution]}, public_workspace=outer)
        copied = json.loads((inner/relative).read_text())['executions'][0]['execution_evidence']
        target = inner/copied['public_paths']['poses']
        assert target.read_bytes() == content and target.stat().st_mode & 0o222 == 0
    assert not (destination/'ours_privileged').exists()
