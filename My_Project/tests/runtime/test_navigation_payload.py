from types import SimpleNamespace
import itertools
import numpy as np
import pytest
import torch

from robolab.core.navigation.agent_tool import payload, runtime_map
from robolab.core.navigation.agent_tool.footprint import PlanarFootprint
from robolab.core.navigation.agent_tool.occupancy_grid import OccupancyGrid
from robolab.core.navigation.agent_tool.map_builder import ObstacleRecord
from robolab.core.runtime.isaac_lift2 import IsaacLift2Runtime


@pytest.mark.parametrize('closed,fingers,registered,expected',[
    (True,2,True,('can',)),(False,2,True,()),(True,1,True,()),
    (True,2,False,()),(True,0,True,())])
def test_payload_requires_closed_bilateral_contact_and_rigid_registry(closed,fingers,registered,expected):
    forces=np.zeros((1,2,2,3));forces[0,:fingers,0,0]=1.
    # An unregistered fixture cannot qualify. Registered joint-constrained
    # rigid links are excluded by the separate runtime joint-filter test.
    forces[0,:,1,0]=1.
    scene=SimpleNamespace(rigid_objects={'can':object()}if registered else {},
        sensors={'left_gripper__all_objs':SimpleNamespace(data=SimpleNamespace(force_matrix_w=forces))})
    runtime=SimpleNamespace(env=SimpleNamespace(scene=scene),
        env_cfg=SimpleNamespace(contact_object_list=['can','door']),
        dynamic_object_names=('can','door'),_gripper_closed_command={0:closed},
        _arm_name=lambda arm:'left'if arm==0 else'right')
    assert payload.carried_rigid_names(runtime)==expected


def test_payload_in_robot_envelope_still_collides_with_a_real_wall():
    corners=np.array(list(itertools.product([.35,.55],[-.05,.05],[.8,.9])))
    polygons=payload.payload_polygons({'can':corners},[0,0],0.)
    body=PlanarFootprint((np.array([[-.1,-.1],[.1,-.1],[.1,.1],[-.1,.1]]),))
    carried=PlanarFootprint(body.polygons_xy+polygons)
    grid=OccupancyGrid(.02,(-1.,-1.),np.zeros((150,150),bool))
    grid.rasterize_aabb((.38,-.1),(.6,.1),layer='occupied')
    assert not body.collides(grid,(0.,0.,0.))
    assert carried.collides(grid,(0.,0.,0.))
    moved=payload.payload_polygons({'can':corners+[3.,4.,0.]},[3.,4.],0.)
    np.testing.assert_allclose(moved[0],polygons[0])


def test_contact_identity_can_match_dynamic_prim_path_without_name_filter():
    forces=np.ones((1,2,1,3))
    scene=SimpleNamespace(rigid_objects={'can':SimpleNamespace(cfg=SimpleNamespace(
        prim_path='/World/envs/env_0/scene/root/can'))},sensors={
        'left_gripper__all_objs':SimpleNamespace(data=SimpleNamespace(force_matrix_w=forces))})
    runtime=SimpleNamespace(env=SimpleNamespace(scene=scene),
        env_cfg=SimpleNamespace(contact_object_list=['can']),dynamic_object_names=(),
        dynamic_object_prim_paths=('/root/can',),_gripper_closed_command={0:True},
        _arm_name=lambda arm:'left')
    assert payload.carried_rigid_names(runtime)==('can',)


def test_navigation_footprint_never_includes_free_props_in_either_scope():
    runtime=object.__new__(IsaacLift2Runtime)
    body=PlanarFootprint((np.array([[-.1,-.1],[.1,-.1],[.1,.1],[-.1,.1]]),))
    shape=np.array([[.2,-.1],[.4,-.1],[.4,.1],[.2,.1]])
    current={'signature':('can',1),'polygons':(shape,)}
    builds=[]
    runtime.get_joint_positions=lambda:np.zeros(20)
    runtime._navigation_payload_snapshot=lambda:current
    runtime._agent_navigation_footprint_cache=None
    runtime._agent_navigation_footprint_cache_key=None
    runtime._agent_navigation_footprint_model=SimpleNamespace(build=lambda joints:builds.append(1)or body,
        build_body=lambda joints:body)
    first=runtime._agent_navigation_footprint()
    current={'signature':('other',2),'polygons':(shape+[.1,0.],)}
    assert runtime._agent_navigation_footprint()is first and len(builds)==1
    for scope in(False,True):
        for included in(False,True,None):
            assert len(runtime._agent_navigation_footprint(body_only=scope,include_payload=included).polygons_xy)==1


def test_runtime_excludes_jointed_registered_rigids_from_contact_payloads(monkeypatch):
    runtime=object.__new__(IsaacLift2Runtime)
    runtime._navigation_jointed_rigid_names=frozenset({'door'})
    monkeypatch.setattr(payload,'carried_rigid_names',lambda r:('can','door'))
    assert runtime._navigation_carried_rigid_names()==('can',)


def _record(name,lower,upper,path=None):
    return ObstacleRecord(name=name,prim_path=path or'/'+name,lower=lower,upper=upper,
        category='obstacle',reason='test')


@pytest.mark.parametrize('cached',[False,True])
def test_map_omits_only_held_dynamic_body_and_restores_it_on_release(monkeypatch,tmp_path,cached):
    walls=[_record('wall',(0.,0.,0.),(4.,.1,1.)),
        _record('far',(0.,3.9,0.),(4.,4.,1.))]
    movable=[_record('can',(1.,1.,.5),(1.2,1.2,.7)),
        _record('door',(2.,2.,0.),(2.2,2.5,1.))]
    monkeypatch.setattr(runtime_map,'_collect_live_stage_records',lambda *a:walls+movable)
    monkeypatch.setattr(runtime_map,'_collect_scene_entity_records',lambda *a:movable)
    scene=tmp_path/'scene.usda';scene.write_text('immutable-test-scene')
    config=runtime_map.RuntimeNavigationMapConfig(persistent_cache_dir=str(tmp_path/'cache')if cached else None,
        dynamic_object_names=('can','door'),robot_footprint_radius=0.,safety_margin=0.)
    static=runtime_map.RuntimeNavigationStaticLayer()
    held,_=runtime_map.build_runtime_navigation_map(object(),config=config,static_layer=static,scene=str(scene),
        carried_object_names=('can',))
    assert not held.occupied[held.world_to_grid((1.1,1.1))]
    assert held.occupied[held.world_to_grid((2.1,2.2))]
    released,_=runtime_map.build_runtime_navigation_map(object(),config=config,static_layer=static,scene=str(scene))
    assert released.occupied[released.world_to_grid((1.1,1.1))]
    assert released.occupied[released.world_to_grid((2.1,2.2))]
    assert not held.occupied[held.world_to_grid((1.1,1.1))]
    if cached:assert not static.grid.occupied[static.grid.world_to_grid((1.1,1.1))]
    assert not payload.record_is_carried(_record('other',(0,0,0),(1,1,1),'/can_frame/mesh'),(),('/can',))
    assert payload.record_is_carried(_record('mesh',(0,0,0),(1,1,1),'/World/envs/env_0/can/mesh'),(),('/can',))


def _navigation_runtime(tmp_path,monkeypatch,drop):
    runtime=object.__new__(IsaacLift2Runtime)
    runtime.env=SimpleNamespace(device='cpu')
    runtime.viser_debug=False;runtime.evaluation_mode='standard';runtime.output_dir=tmp_path
    runtime._navigation_cache_metadata=None;runtime._prepared_navigation_plan=None
    runtime._last_terminated=False;runtime._last_truncated=False
    runtime._torch=torch;runtime._action=torch.zeros((1,3));runtime._object_in_hand={0:'can'}
    runtime.schema=SimpleNamespace(terms={'base':'base'})
    runtime._term_slice=lambda *a:slice(0,3)
    runtime._check_execution=lambda:None
    runtime._begin_base_motion_camera_throttle=lambda:None
    runtime._end_base_motion_camera_throttle=lambda:None
    runtime._agent_navigation_origin=lambda:np.zeros(2)
    runtime.get_joint_positions=lambda:np.zeros(20)
    runtime.get_sim_step_dt=lambda:.1
    position=np.array([1.,1.,0.]);state={'steps':0,'map_calls':0,'scopes':[],'commands':[]}
    runtime.get_base_pose_world=lambda:(position.copy(),np.array([0,0,0,1.]),0.)
    def step():
        state['commands'].append(runtime._action[0].numpy().copy())
        position[:2]+=runtime._action[0,:2].numpy()*.1;state['steps']+=1
    runtime._step_base_once=step
    def map_():
        state['map_calls']+=1
        return OccupancyGrid(.02,(0.,0.),np.zeros((200,200),bool)),[],True
    runtime._agent_navigation_map=map_
    runtime._navigation_payload_snapshot=lambda:dict(names=('can',),signature=('can',))
    runtime._navigation_carried_rigid_names=lambda:payload.carried_rigid_names(runtime)
    def footprint(joints=None,body_only=False,include_payload=None):
        state['scopes'].append((body_only,include_payload))
        return PlanarFootprint((np.array([[-.05,-.05],[.05,-.05],[.05,.05],[-.05,.05]]),))
    runtime._agent_navigation_footprint=footprint
    monkeypatch.setattr(payload,'carried_rigid_names',lambda r:()if drop and state['steps']else('can',))
    return runtime,state


def test_contact_loss_stops_brakes_and_refreshes_map_without_following_route(tmp_path,monkeypatch):
    runtime,state=_navigation_runtime(tmp_path,monkeypatch,drop=True)
    result=runtime.navigate_to_pose([1.5,1.,0.])
    assert not result['reached'] and result['failure_code']=='PAYLOAD_CONTACT_LOST'
    assert state['steps']==2  # One movement step, then the existing zero-command brake.
    assert state['map_calls']==2
    np.testing.assert_array_equal(state['commands'][-1],np.zeros(3))


def test_body_navigation_preserves_body_scope_and_contact_monitoring(tmp_path,monkeypatch):
    runtime,state=_navigation_runtime(tmp_path,monkeypatch,drop=False)
    result=runtime.navigate_to_pose([1.5,1.,0.],footprint_scope='body')
    assert result['reached']
    assert state['scopes']==[(True,True)]
    assert result['footprint_scope']=='body'


@pytest.mark.parametrize('blocked', [False, True])
def test_navigation_reports_refreshed_map_metadata_on_success_and_planning_failure(
        tmp_path, monkeypatch, blocked):
    runtime, _ = _navigation_runtime(tmp_path, monkeypatch, drop=False)
    previous = {'carried_record_count': 0, 'status': 'miss'}
    current = {'carried_record_count': 1, 'status': 'hit'}
    runtime._navigation_cache_metadata = previous

    def refreshed_map():
        grid = OccupancyGrid(.02, (0., 0.), np.zeros((200, 200), bool))
        if blocked:
            grid.rasterize_aabb((1.4, .8), (1.7, 1.2), layer='occupied')
        runtime._navigation_cache_metadata = current
        grid.metadata['navigation_cache'] = current
        return grid, [], True

    runtime._agent_navigation_map = refreshed_map
    result = runtime.navigate_to_pose([1.5, 1., 0.])
    assert result['navigation_cache'] == current
    assert result['navigation_cache'] is not current
    assert previous == {'carried_record_count': 0, 'status': 'miss'}
    assert result['reached'] is (not blocked)
    if blocked:
        assert result['failure_code'] == 'GOAL_IN_COLLISION'


def test_body_docking_excludes_free_prop_while_preserving_body_clearance(tmp_path,monkeypatch):
    runtime,_=_navigation_runtime(tmp_path,monkeypatch,drop=False)
    body=PlanarFootprint((np.array([[-.1,-.1],[.1,-.1],[.1,.1],[-.1,.1]]),))
    carried=np.array([[.75,-.05],[.85,-.05],[.85,.05],[.75,.05]])
    runtime._navigation_payload_snapshot=lambda:dict(names=('can',),signature=('can',),polygons=(carried,))
    runtime._agent_navigation_footprint_model=SimpleNamespace(build=lambda joints:body,build_body=lambda joints:body)
    runtime._agent_navigation_footprint_cache=None
    runtime._agent_navigation_footprint_cache_key=None
    runtime._agent_navigation_footprint=IsaacLift2Runtime._agent_navigation_footprint.__get__(runtime)
    grid=OccupancyGrid(.02,(0.,0.),np.zeros((200,200),bool))
    grid.rasterize_aabb((1.75,.85),(1.9,1.15),layer='occupied')
    runtime._agent_navigation_map=lambda:(grid,[],True)
    assert not body.collides(grid,(1.,1.,0.))
    assert runtime.navigation_pose_is_free([1.,1.,0.],footprint_scope='body')
    assert len(runtime._agent_navigation_footprint(body_only=True).polygons_xy)==1
    assert not runtime.navigation_pose_is_free([1.8,1.,0.],footprint_scope='body')


def test_body_route_preparation_and_execution_reuse_robot_only_plan(tmp_path,monkeypatch):
    from robolab.core.navigation.agent_tool import se2_planner
    runtime,state=_navigation_runtime(tmp_path,monkeypatch,drop=False)
    original=se2_planner.plan_footprint_path
    calls=[]
    def plan(*args,**kwargs):
        calls.append(1)
        return original(*args,**kwargs)
    monkeypatch.setattr(se2_planner,'plan_footprint_path',plan)
    goal=[1.5,1.,0.]
    assert runtime.navigation_pose_is_reachable(goal,footprint_scope='body')
    assert runtime._prepared_navigation_plan['payload_included'] is False
    assert runtime.navigate_to_pose(goal,footprint_scope='body')['reached']
    assert len(calls)==1
    assert all(include_payload is True for _,include_payload in state['scopes'])


@pytest.mark.parametrize('forward',[0., .006])
def test_sub_three_degree_turn_executes_with_requested_strict_tolerance(tmp_path,monkeypatch,forward):
    import math
    runtime,state=_navigation_runtime(tmp_path,monkeypatch,drop=False)
    pose=np.array([1.,1.,0.])
    runtime._object_in_hand={}
    runtime._navigation_payload_snapshot=lambda:dict(names=(),signature=())
    runtime.get_base_pose_world=lambda:(np.r_[pose[:2],0.],np.array([1.,0.,0.,0.]),pose[2])
    def step():
        action=runtime._action[0].numpy().copy()
        state['commands'].append(action)
        c,s=math.cos(pose[2]),math.sin(pose[2])
        pose[:2]+=np.array([c*action[0]-s*action[1],s*action[0]+c*action[1]])*.1
        pose[2]+=action[2]*.1
        state['steps']+=1
    runtime._step_base_once=step
    result=runtime.navigate_to_pose([1.+forward,1.,.015],final_xy_tolerance=.002,
        final_yaw_tolerance=math.radians(.25),footprint_scope='body')
    assert result['reached']
    assert any(abs(action[2])>0. for action in state['commands'])
    assert abs(pose[2]-.015)<=math.radians(.25)
    assert np.linalg.norm(pose[:2]-[1.+forward,1.])<=.002


def test_default_relative_tolerance_keeps_small_turn_zero_motion(tmp_path,monkeypatch):
    import math
    runtime,state=_navigation_runtime(tmp_path,monkeypatch,drop=False)
    result=runtime.navigate_to_pose([1.,1.,.015],final_xy_tolerance=.01,
        final_yaw_tolerance=math.radians(3.),footprint_scope='body')
    assert result['reached'] and result['zero_motion']
    assert not state['commands']
