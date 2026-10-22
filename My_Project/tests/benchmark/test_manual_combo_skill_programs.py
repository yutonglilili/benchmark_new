"""Regression checks for combo-only adapters that failed in physical preflight."""
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np

DIRECTORY=Path(__file__).resolve().parents[2]/'manual_codes/combo_skill'
sys.path.insert(0,str(DIRECTORY))
spec=importlib.util.spec_from_file_location('manual_combo_oracle',DIRECTORY/'oracle.py')
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
import fast_planning_ik as fast_ik
sys.path.remove(str(DIRECTORY))


def test_grasp_evidence_serializes_nested_arrays_without_aborting_the_policy():
    received=[]
    policy=object.__new__(module.ComboPolicy)
    policy.record=lambda label,value: received.append((label,value))
    policy.event('grasp_result',held={'grasp':(np.ones(3),np.zeros(4))},valid=np.bool_(True))
    encoded=json.dumps(received)
    assert json.loads(encoded)[0][1]['held']['grasp'][0]==[1.,1.,1.]
    assert received[0][1]['valid'] is True


def test_motion_milestone_does_not_replace_full_task_success():
    backend=SimpleNamespace(task_completed=lambda:False,other_attribute='normal runtime')
    policy=SimpleNamespace(backend=backend,done=lambda name:name=='open_drawer')
    motion=module.StageBackend(policy,'open_drawer')
    assert motion.task_completed()
    assert not backend.task_completed()
    assert motion.other_attribute=='normal runtime'


def test_open_drawer_motion_exposes_contents_without_changing_task_threshold(monkeypatch):
    from robolab.tasks.combo_skill_tasks import evaluation
    requested=[]
    monkeypatch.setattr(evaluation,'joint_open',lambda *args: requested.append(args[-1]) or np.array([True]))
    policy=object.__new__(module.ComboPolicy)
    policy.world=object()
    spec={'kind':'open','object':'drawer','fixed':'base','threshold':.12}
    policy.task=SimpleNamespace(STAGES={'open':spec,'pick':{'kind':'grasp','after':['open']}},
                                REFERENCES={'drawer':{'revolute':False}})
    policy.done=lambda _:False
    assert policy.motion_goal_done('open')
    assert requested==[.18]
    assert spec['threshold']==.12
    assert not policy.done('open')


def test_door_motion_can_finish_before_guarded_milestone_and_redocking(monkeypatch):
    from robolab.tasks.combo_skill_tasks import evaluation
    monkeypatch.setattr(evaluation,'joint_open',lambda *args:np.array([True]))
    policy=object.__new__(module.ComboPolicy)
    policy.world=object()
    policy.task=SimpleNamespace(STAGES={'open':{'kind':'open','object':'door','fixed':'cabinet','threshold':60}},
                                REFERENCES={'door':{'revolute':True}})
    policy.done=lambda _:False
    assert module.StageBackend(policy,'open').task_completed()
    assert not policy.done('open')


def test_combo33_opening_margin_preserves_original_success_threshold(monkeypatch):
    from robolab.tasks.combo_skill_tasks import evaluation
    requested=[]
    monkeypatch.setattr(evaluation,'joint_open',lambda *args:requested.append(args[-1]) or np.array([True]))
    policy=object.__new__(module.ComboPolicy);policy.world=object()
    spec={'kind':'open','object':'door','fixed':'cabinet','threshold':60.}
    policy.task=SimpleNamespace(TASK_KEY='Task_33_table_drink_snack_door',STAGES={'open_door':spec},
                                REFERENCES={'door':{'revolute':True}})
    assert policy.motion_goal_done('open_door')
    assert requested==[75.]
    assert spec['threshold']==60.


def test_already_open_drawer_requires_real_closed_hand_contact_for_support(monkeypatch):
    from robolab.tasks.combo_skill_tasks import evaluation
    monkeypatch.setattr(evaluation,'joint_open',lambda *args:np.array([True]))
    policy=object.__new__(module.ComboPolicy);policy.world=object()
    policy.task=SimpleNamespace(STAGES={'open':{'kind':'open','object':'drawer','fixed':'base','threshold':.12}},
                                REFERENCES={'drawer':{'revolute':False}})
    policy._joint_support_goal=dict(stage='open',object='drawer',arms=(0,1))
    state={0:dict(gripper_closed_command=False,contact_object_names=['drawer'],
                  force_norms_by_finger_and_object=[[0.],[0.]]),
           1:dict(gripper_closed_command=False,contact_object_names=['drawer'],
                  force_norms_by_finger_and_object=[[3.2],[0.]])}
    policy.backend=SimpleNamespace(get_gripper_diagnostic_snapshot=lambda arm:state[arm])
    assert policy.contact_on(1,'drawer')
    assert not policy.motion_goal_done('open')
    state[1]['gripper_closed_command']=True
    assert policy.motion_goal_done('open')


def test_initial_source_visit_uses_authored_anchor_after_object_falls():
    import torch
    from robolab.tasks.combo_skill_tasks.evaluation import navigation_near
    def corners(center,half):
        return np.asarray(center)+np.array([[x,y,z] for x in (-half[0],half[0]) for y in (-half[1],half[1]) for z in (-half[2],half[2])])
    actual=np.array([3.9,-.7,.05]);initial=np.array([5.3,-.7,.97]);base=np.array([4.5,-1.1,0.])
    anchor={'corners':corners(initial,[.04,.04,.03]).tolist(),'quaternion':[1.,0.,0.,0.]}
    class World:
        def get_pose(self,name):
            return torch.tensor(base if name=='robot' else actual).reshape(1,3),torch.tensor([[1.,0.,0.,0.]])
        def get_bbox(self,name):
            return torch.tensor(corners(actual,[.04,.04,.03])).unsqueeze(0),torch.tensor(actual).reshape(1,3)
    policy=object.__new__(module.ComboPolicy);policy.world=World();policy.held={}
    policy.task=SimpleNamespace(REFERENCES={'navigation_anchors':{'potato':anchor}},STAGES={})
    policy.geometry=lambda _:dict(position=actual,corners=corners(actual,[.04,.04,.03]),quaternion_wxyz=np.array([1.,0.,0.,0.]))
    policy.event=lambda *args,**kw:None
    def travel(route):
        base[:2]=route['goal_pose_world_xyyaw'][:2]
        return {'requested_goal_reached':True}
    policy.tools={'get_robot_position':lambda:(base.copy(),None,0.),'navigate_to_pose':travel}
    policy.backend=SimpleNamespace(env=SimpleNamespace(scene=SimpleNamespace(env_origins=torch.zeros(1,3))),
        navigation_pose_is_reachable=lambda *args,**kw:True,
        _prepared_navigation_plan={'joint_positions':np.zeros(20)},_settle_robot=lambda _:None)
    assert policy.navigate('potato',anchor='initial')
    assert navigation_near(policy.world,'potato',anchor=anchor)[0]
    assert not navigation_near(policy.world,'potato')[0]


def test_surface_planner_rejects_support_below_original_height_tolerance(monkeypatch):
    events=[]
    policy=_surface_policy(monkeypatch,.83,events)
    assert policy.placement_target('fanta','desk','surface') is None
    assert any(e[0]=='asset_or_access_suspicion' for e in events)


def test_surface_planner_uses_real_support_matching_original_surface(monkeypatch):
    events=[]
    policy=_surface_policy(monkeypatch,.86,events)
    target=policy.placement_target('fanta','desk','surface')
    assert target is not None
    # The can's0.15m height must clear the physically queried0.86m plane.
    assert .86 <= target[2]-.075 <= .88


def test_small_can_release_descends_to_measured_tray_support(monkeypatch):
    events=[]
    policy=_surface_policy(monkeypatch,.87,events)
    live=policy.geometry('fanta')
    tray=policy.geometry('desk')
    tray['corners'][:,2]=np.where(tray['corners'][:,2]>.43,.90,.87)
    calls=[]
    def descend(obj,desired):
        calls.append(np.asarray(desired).copy())
        delta=desired-live['position']
        live['corners']+=delta
        live['position']=np.asarray(desired).copy()
        return True
    policy.object_center_to=descend
    policy.backend=SimpleNamespace(_settle_robot=lambda _:None)
    assert policy.supported_redbull_release('fanta','desk')
    assert len(calls)==1
    assert abs(live['corners'][:,2].min()-.876)<1e-8
    assert calls[0][:2].tolist()==[0.,0.]


def test_small_can_release_rejects_unrelated_support_above_tray(monkeypatch):
    events=[]
    policy=_surface_policy(monkeypatch,1.1,events)
    policy.object_center_to=lambda *args: (_ for _ in ()).throw(AssertionError('must not descend'))
    assert not policy.supported_redbull_release('fanta','desk')


def test_tray_contact_can_stop_ik_descent_in_a_physically_releasable_region(monkeypatch):
    events=[]
    policy=_surface_policy(monkeypatch,.87,events)
    live=policy.geometry('fanta');tray=policy.geometry('desk')
    tray['corners'][:,2]=np.where(tray['corners'][:,2]>.43,.90,.87)
    def descend(obj,desired):
        delta=np.array([0.,0.,-.03])
        live['corners']+=delta;live['position']+=delta
        return False
    policy.object_center_to=descend
    policy.backend=SimpleNamespace(_settle_robot=lambda _:None)
    assert policy.supported_redbull_release('fanta','desk')
    assert not events[-1][1]['motion_reached']
    assert events[-1][1]['contact_limited_release']


def test_holding_receiver_door_preserves_shared_lift_during_payload_adjustment():
    policy=object.__new__(module.ComboPolicy)
    policy.task=SimpleNamespace(STAGES={})
    policy.held={'drink':{'arm':1}}
    policy.receiver_door_hold={'object':'door','arm':0}
    position=np.array([0.,0.,1.])
    policy.geometry=lambda _:dict(position=position.copy())
    requests=[]
    policy.tools={
        'get_current_eef_pose':lambda **kw:(position.copy(),[0.,0.,0.,1.]),
        'get_current_joint_positions':lambda:np.array([0.,0.,0.,.30]),
        'move_lift':lambda *args: (_ for _ in ()).throw(AssertionError('shared lift would disturb held door'))}
    policy.payload_contact=lambda _:True
    policy.event=lambda *a,**kw:None
    def move(target,arm,**kw):
        requests.append((np.asarray(target).copy(),arm))
        position[:]=target
        return True
    policy.move_tcp=move
    assert policy.object_center_to('drink',np.array([.03,0.,1.05]))
    assert requests[0][1]==1
    np.testing.assert_allclose(requests[0][0],[.03,0.,1.05])


def test_grasp_attempts_leave_the_drawer_supporting_hand_closed(monkeypatch):
    tc=module.tc
    opened=[]
    monkeypatch.setattr(tc,'ALLOWED_GRASP_ARMS',(1,))
    monkeypatch.setattr(tc,'have',lambda name:name=='grasp_object')
    monkeypatch.setattr(tc,'grasp_candidates',lambda name:([([0.,0.,1.],[1.,0.,0.,0.])],
                                                           [([0.,0.,.9],[1.,0.,0.,0.])]))
    monkeypatch.setattr(tc,'open_gripper',lambda arm:opened.append(arm),raising=False)
    monkeypatch.setattr(tc,'grasp_object',lambda *args,**kwargs:{'success':False},raising=False)
    monkeypatch.setattr(tc,'RECOVER_GRASP_FAILURE',False)
    assert tc._execute_grasp('snack',0) is None
    assert opened==[1]


def test_supported_drawer_grasp_requires_measured_object_lift():
    policy=object.__new__(module.ComboPolicy)
    policy.geometry=lambda _:dict(position=np.array([0.,0.,.8]))
    policy.move_tcp=lambda *args,**kwargs:True
    policy.contact_on=lambda *args:True
    policy.event=lambda *args,**kwargs:None
    policy.backend=SimpleNamespace(_settle_robot=lambda _:None)
    policy.tools={'close_gripper':lambda **kw:None,
                  'get_current_eef_pose':lambda **kw:([0.,0.,.8],[0.,0.,0.,1.])}
    result=policy.grasp_with_fixed_support(None,([0.,0.,.8],[0.,0.,0.,1.]),'snack',1)
    assert result['postgrasp_lift_reached']
    assert result['object_retained']
    assert not result['success']


def test_rotated_box_corner_pinches_use_shallow_adjacent_faces():
    from scipy.spatial.transform import Rotation
    rotation=Rotation.from_euler('z',37,degrees=True)
    center=np.array([1.,2.,1.1]);half=np.array([.10,.09,.05])
    corners=center+rotation.apply(np.array([[x,y,z] for x in (-half[0],half[0])
                for y in (-half[1],half[1]) for z in (-half[2],half[2])]))
    policy=object.__new__(module.ComboPolicy)
    policy.geometry=lambda _:dict(position=center,corners=corners,
                                  quaternion_wxyz=module.tc.to_wxyz(rotation.as_quat()))
    policy.tools={'get_robot_position':lambda:([0.,0.,0.],None,0.)}
    candidates=policy.box_corner_candidates('biscuit')
    assert len(candidates)==4
    for point,approach in candidates:
        local=rotation.inv().apply(point-center)
        assert np.all(np.abs(local[:2])<half[:2])
        assert np.max(half[:2]-np.abs(local[:2]))<.015
        assert abs(point[2]-center[2])<1e-8
        assert abs(approach[2])<1e-8
        assert np.dot(approach[:2],center[:2]-point[:2])>0


def test_door_acquisition_recovery_keeps_payload_hand_closed_and_stationary(monkeypatch):
    actions=[]
    closed={0:True,1:False}
    def opening(arm):
        actions.append(('open',arm));closed[arm]=False
    monkeypatch.setattr(module.oracle_motions.tc,'home',lambda arm:actions.append(('home',arm)) or True)
    recovered=module.oracle_motions.recover_free_arms({'open_gripper':opening},(1,),order=(1,0))
    assert recovered=={1:True}
    assert closed[0]
    assert actions==[('open',1),('home',1)]


def test_low_table_candidates_align_with_shoulder_and_start_with_reachable_tilt():
    from scipy.spatial.transform import Rotation
    policy=object.__new__(module.ComboPolicy)
    position=np.array([1.,2.,.406])
    yaw=-1.62
    policy.geometry=lambda _:dict(position=position.copy())
    policy.tools={'get_robot_position':lambda:(np.zeros(3),None,yaw)}
    pre,grasp=policy.low_table_candidates('snack')
    forward=Rotation.from_quat(module.tc.to_xyzw(grasp[0][1])).apply([1.,0.,0.])
    np.testing.assert_allclose(forward,[np.cos(yaw)/np.sqrt(2),np.sin(yaw)/np.sqrt(2),-1/np.sqrt(2)],atol=1e-8)
    np.testing.assert_allclose(pre[0][0],position-.10*forward)
    np.testing.assert_allclose(position,[1.,2.,.406])


def test_floor_potato_uses_real_mesh_equator_and_axis_instead_of_cached_bbox(monkeypatch):
    from scipy.spatial.transform import Rotation
    policy=object.__new__(module.ComboPolicy)
    yaw=1.36;axis=np.array([np.cos(yaw),np.sin(yaw),0.])
    point=np.array([4.16,-1.60,.050]);q=module.tc.horizontal_wxyz(axis)
    mesh=Rotation.from_euler('z',yaw).apply(np.array([[x,y,z] for x in (-.07,.07) for y in (-.025,.025) for z in (-.02,.02)]))+point
    monkeypatch.setattr(module.tc,'geometry_of',lambda _:dict(points=mesh))
    policy.tools={'get_robot_position':lambda:(np.zeros(3),None,yaw)}
    pre,grasp=policy.floor_potato_candidates('potato')
    rotation=Rotation.from_quat(module.tc.to_xyzw(grasp[0][1]))
    forward=rotation.apply([1.,0.,0.]);jaw=rotation.apply([0.,1.,0.])
    assert abs(forward[2]+1.)<1e-8
    # Even when the approach is vertical, the jaw axis comes from mesh XY.
    assert abs(jaw@axis)<1e-8
    assert abs(jaw@axis)<1e-8
    np.testing.assert_allclose(grasp[0][0],point)
    np.testing.assert_allclose(pre[0][0],point-.10*forward)


def test_open_finger_is_centered_before_cabinet_withdrawal():
    policy=object.__new__(module.ComboPolicy)
    touching=[True];moves=[]
    policy.contact_on=lambda *args:touching[0]
    policy.tools={'get_current_eef_pose':lambda **kw:([0.,0.,1.07],[0.,0.,0.,1.])}
    policy.geometry=lambda _:dict(position=np.array([0.,.015,1.07]))
    def move(point,arm,step):
        moves.append(np.asarray(point));touching[0]=False;return True
    policy.move_tcp=move
    policy.backend=SimpleNamespace(_settle_robot=lambda _:None)
    policy.event=lambda *args,**kwargs:None
    assert policy.clear_released_fingers('snack','cabinet',1)
    np.testing.assert_allclose(moves[0],[0.,.015,1.07])


def test_unreleased_finger_retry_does_not_transport_an_open_hand():
    policy=object.__new__(module.ComboPolicy)
    policy.held={'snack':{'arm':1,'release_attempted':True}}
    policy.clear_released_fingers=lambda *args:False
    policy.tools={}
    assert not policy.place_stage('place_snack',{'object':'snack','target':'cabinet','mode':'inside'})
    assert policy.held['snack']['release_attempted']


def test_initial_receiver_visit_raises_payload_before_transport():
    policy=object.__new__(module.ComboPolicy);events=[]
    policy.held={'snack':{'arm':0}}
    policy.task=SimpleNamespace(STAGES={'place':{'kind':'place','object':'snack','target':'cabinet','mode':'inside'}})
    policy.tools={'navigate_relative':lambda **kw:events.append('source_clear') or {'success':True}}
    policy.event=lambda *args,**kw:None
    policy.prepare_delivery=lambda *args:events.append('raise') or True
    policy.navigate=lambda *args,**kw:events.append('navigate') or True
    policy.backend=SimpleNamespace(_settle_robot=lambda _:None)
    policy.done=lambda _:True
    assert policy.navigate_stage('navigate_to_cabinet',{'object':'cabinet'})
    assert events==['raise','source_clear','navigate']


def _surface_policy(monkeypatch,support_height,events):
    def corners(center,half):
        return np.asarray(center)+np.array([[x,y,z] for x in (-half[0],half[0]) for y in (-half[1],half[1]) for z in (-half[2],half[2])])
    query=SimpleNamespace(raycast_closest=lambda start,direction,length:{'hit':True,
        'position':[start[0],start[1],support_height],'distance':abs(start[2]-support_height)})
    monkeypatch.setitem(sys.modules,'carb',SimpleNamespace(Float3=lambda *values:values))
    monkeypatch.setitem(sys.modules,'omni.physx',SimpleNamespace(get_physx_scene_query_interface=lambda:query))
    policy=object.__new__(module.ComboPolicy);policy.held={'fanta':{'arm':0}}
    policy.task=SimpleNamespace(TASK_KEY='Task_30_fenda_desk')
    policy.event=lambda name,**values:events.append((name,values))
    policy.tools={'get_current_eef_pose':lambda **kw:([.1,0.,1.05],[0.,0.,0.,1.])}
    objects={'fanta':dict(name='fanta',position=np.array([0.,0.,1.]),corners=corners([0.,0.,1.],[.03,.03,.075]),quaternion_wxyz=np.array([1.,0.,0.,0.])),
             'desk':dict(name='desk',position=np.array([0.,0.,.43]),corners=corners([0.,0.,.43],[.30,.78,.43]),quaternion_wxyz=np.array([1.,0.,0.,0.]))}
    policy.geometry=objects.__getitem__
    return policy


def test_side_shelf_requires_support_under_the_whole_payload(monkeypatch):
    import types
    monkeypatch.setitem(sys.modules,'carb',types.SimpleNamespace(Float3=lambda *x:list(x)))
    class Shelf:
        def __init__(self,width):self.width=width
        def raycast_closest(self,start,direction,distance):
            if abs(start[0])>self.width:return {'hit':False}
            return {'hit':True,'position':[start[0],start[1],1.], 'normal':[0.,0.,1.]}
    # A narrow lip supports the centre ray, but cannot support a60mm box.
    assert module.ComboPolicy.side_support(Shelf(.01),np.array([0.,0.,1.1]),np.array([.03,.03,.03]),1.) is None
    assert module.ComboPolicy.side_support(Shelf(.10),np.array([0.,0.,1.1]),np.array([.03,.03,.03]),1.)==1.


def test_prepare_preserves_both_hands_of_a_cooperative_payload():
    policy=object.__new__(module.ComboPolicy)
    policy.held={'biscuit':dict(arm=0,arms=[0,1],bimanual=True)}
    calls=[]
    policy.tools={'open_gripper':lambda **kw:calls.append(('open',kw)),
                  'goto_home_joint_position':lambda **kw:calls.append(('home',kw))}
    policy.prepare()
    assert policy.payload_arms()=={0,1}
    assert calls==[]


def test_opposed_box_cross_section_is_collinear_for_rotated_mesh():
    spec=importlib.util.spec_from_file_location('manual_combo_bimanual',DIRECTORY/'bimanual.py')
    cooperative=importlib.util.module_from_spec(spec);spec.loader.exec_module(cooperative)
    points=np.array([[x,y,z] for x in (-.1,.1) for y in (-.09,.09) for z in (-.05,.05)])
    rotation=module.Rotation.from_euler('z',.37)
    center=np.array([3.,-2.,1.])
    lo,hi,z=cooperative.section(rotation.apply(points)+center,center,.91)
    assert lo<0<hi
    assert abs(lo+hi)<1e-8
    assert abs(z)<1e-8


def test_round_can_jaws_stay_horizontal_at_a_tilted_approach():
    policy=object.__new__(module.ComboPolicy)
    policy.tools={'get_robot_position':lambda:(np.zeros(3),None,.27)}
    point=np.array([1.,2.,.95])
    pre,grasps=policy.upright_can_candidates('redbull',lambda _:([None],[(point,np.array([1.,0.,0.,0.]))]))
    for position,q in grasps:
        rotation=module.Rotation.from_quat(module.tc.to_xyzw(q))
        assert abs(rotation.apply([0.,1.,0.])[2])<1e-9
        assert rotation.apply([1.,0.,0.])[2]<-.7
        assert np.array_equal(position,point)


def test_payload_lift_stops_on_contact_loss_before_more_empty_hand_motion():
    policy=object.__new__(module.ComboPolicy)
    policy.task=SimpleNamespace(STAGES={})
    policy.held={'potato':{'arm':1}}
    policy.geometry=lambda _:dict(position=np.array([0.,0.,.16]))
    heights=[]
    policy.payload_contact=lambda _:not heights
    policy.event=lambda *a,**kw:None
    policy.tools={'get_current_eef_pose':lambda **kw:(np.array([0.,0.,.17]),[0.,0.,0.,1.]),
                  'get_current_joint_positions':lambda:np.array([0.,0.,0.,.10]),
                  'move_lift':lambda h:heights.append(h) or True}
    assert not policy.object_center_to('potato',np.array([0.,0.,1.02]))
    assert len(heights)==1
    assert .10<heights[0]<=.125


def test_mesh_narrow_axis_can_fit_when_world_bbox_dimensions_are_larger():
    points=np.array([[x,y,z] for x in (-.117,.117) for y in (-.0378,.0378) for z in (-.0506,.0506)])
    points=module.Rotation.from_euler('z',.71).apply(points)+np.array([5.,-6.,1.08])
    assert np.ptp(points,axis=0).min()>.10
    center,jaw,forward,width=module.ComboPolicy.mesh_box_grasp_frame(points)
    assert abs(width-.0756)<1e-8
    assert abs(jaw@forward)<1e-8
    np.testing.assert_allclose(center,[5.,-6.,1.08])


def test_real_strip_support_can_hold_centre_without_full_footprint_support(monkeypatch):
    events=[];policy=_surface_policy(monkeypatch,.798,events)
    def ray(start,direction,length):
        z=.86 if abs(start[0])<=.012 else .798
        return {'hit':True,'position':[start[0],start[1],z],'distance':abs(start[2]-z)}
    query=SimpleNamespace(raycast_closest=ray)
    monkeypatch.setitem(sys.modules,'omni.physx',SimpleNamespace(get_physx_scene_query_interface=lambda:query))
    point=policy.placement_target('fanta','desk','surface')
    assert point is not None
    assert abs(point[0])<.012
    assert abs(point[2]-.941)<1e-8
    assert any(e[0]=='rail_supported_surface_selected' for e in events)
    # A line of contact or an offset patch cannot support the centre in2D.
    assert policy.contact_support_margin([[0.,-.02],[0.,0.],[0.,.02]]) is None
    assert policy.contact_support_margin([[.01,-.01],[.02,-.01],[.02,.01],[.01,.01]])<0


def test_lower_box_staging_keeps_full_standoff_and_clearance_above_box():
    policy=module.oracle_motions
    q=module.Rotation.from_euler('y',60,degrees=True).as_quat()
    point=np.array([0.,0.,1.08]);forward=module.Rotation.from_quat(q).apply([1.,0.,0.])
    samples=[]
    tools={'move_hand':lambda pose,**kw:samples.append(np.asarray(pose[0])) or False}
    arguments=((point-.10*forward,q),(point,q),'biscuit',0,tools,
               lambda _:dict(points=np.array([[0.,0.,1.03],[0.,0.,1.14]])),
               lambda _:(np.zeros(3),np.array([1.,0.,0.,0.])),None,lambda *a:None)
    policy.staged_cup_grasp(*arguments,staging_extra_height=0.)
    policy.staged_cup_grasp(*arguments)
    assert samples[0][2]>=1.19
    np.testing.assert_allclose(samples[0],point-.18*forward)
    assert abs(samples[1][2]-samples[0][2]-.08)<1e-9


def test_insertion_clearance_is_rechecked_after_selecting_a_lower_shelf(monkeypatch):
    monkeypatch.setitem(sys.modules,'carb',SimpleNamespace(Float3=lambda *x:list(x)))
    class Cabinet:
        def raycast_closest(self,start,direction,distance):
            return dict(hit=start[2]<1.02)
    points=np.array([[0.,0.,.85],[.8,.3,1.3]])
    args=(points,np.array([1.,0.,0.]),np.array([0.,1.,0.]),np.array([.04,.04,.03]))
    assert module.ComboPolicy.side_corridor_clear(Cabinet(),np.array([.3,.15,1.08]),*args)
    assert not module.ComboPolicy.side_corridor_clear(Cabinet(),np.array([.3,.15,.90]),*args)


def test_closed_panel_normal_is_reconstructed_after_the_door_swings_open():
    rotation=module.Rotation.from_euler('z',.51)
    root=np.array([4.,-6.,.8]);hinge=np.array([-.2,.2,.15]);offset=np.array([.2,0.,0.])
    opened=rotation*module.Rotation.from_euler('z',90,degrees=True)
    door_root=root+rotation.apply(hinge)
    receiver=dict(root=root,position=root+rotation.apply([0.,0.,.15]),quaternion_wxyz=module.tc.to_wxyz(rotation.as_quat()))
    door=dict(root=door_root,position=door_root+opened.apply(offset),quaternion_wxyz=module.tc.to_wxyz(opened.as_quat()))
    reference=dict(closed_position=hinge,closed_quaternion=[1.,0.,0.,0.])
    inward=module.ComboPolicy.closed_receiver_inward(receiver,door,reference)
    np.testing.assert_allclose(inward,rotation.apply([0.,-1.,0.]),atol=1e-8)


def test_inside_goal_rejects_empty_aabb_corner_outside_rotated_receiver():
    rotation=module.Rotation.from_euler('z',45,degrees=True)
    receiver=dict(position=np.array([0.,0.,1.]),quaternion_wxyz=module.tc.to_wxyz(rotation.as_quat()),
                  corners=rotation.apply(np.array([[x,y,z] for x in (-.4,.4) for y in (-.12,.12) for z in (-.2,.2)]))+[0.,0.,1.])
    source=dict(position=np.zeros(3),corners=np.array([[x,y,z] for x in (-.03,.03) for y in (-.03,.03) for z in (-.03,.03)]))
    assert module.ComboPolicy.inside_bounds(source,receiver,[.05,.05,1.])
    assert not module.ComboPolicy.inside_bounds(source,receiver,[.30,-.30,1.])


def test_failed_payload_parking_retries_do_not_accumulate_lateral_drift():
    policy=object.__new__(module.ComboPolicy);policy.held={'potato':dict(arm=1)}
    live=np.array([0.,0.,1.]);goals=[]
    policy.geometry=lambda name:dict(position=live.copy() if name=='potato' else np.array([0.,0.,1.]))
    policy.tools={'get_robot_position':lambda:(np.zeros(3),None,0.)}
    policy.payload_contact=lambda _:True
    policy.event=lambda *a,**kw:None
    def miss(obj,point):
        goals.append(point.copy());live[:]=point+[.01,0.,0.]
        return False
    policy.object_center_to=miss
    assert not policy.park_receiver_payload('potato','microwave')
    assert not policy.park_receiver_payload('potato','microwave')
    np.testing.assert_allclose(goals[:3],goals[3:])
    assert [round(g[2],2) for g in goals[:3]]==[1.20,1.14,1.08]


def test_ik_staging_fallback_still_rejects_object_collision_before_grasp():
    positions=iter([np.zeros(3),np.array([.02,0.,0.])]);fallback=[]
    q=module.Rotation.from_euler('y',60,degrees=True).as_quat();point=np.array([0.,0.,1.08])
    result=module.oracle_motions.staged_cup_grasp((point+[0.,0.,.1],q),(point,q),'biscuit',0,
        {'move_hand':lambda *a,**kw:False},lambda _:dict(points=np.array([[0.,0.,1.14]])),
        lambda _:(next(positions),np.array([1.,0.,0.,0.])),None,lambda *a:None,
        staging_fallback=lambda pose,arm:fallback.append(pose) or True)
    assert len(fallback)==1
    assert not result['success']
    assert result['failure_code']=='CUP_MOVED_DURING_SAFE_STAGING'


def test_chassis_drawer_pull_requires_actual_joint_progress_and_keeps_hand_closed():
    motions=module.oracle_motions
    for follows in (True,False):
        position=np.zeros(3);calls=[]
        backend=SimpleNamespace(task_completed=lambda:position[0]>=.18-1e-8)
        world=SimpleNamespace(get_pose=lambda *a,**kw:(position.copy(),np.array([1.,0.,0.,0.])))
        def navigate(**kw):
            calls.append(kw)
            if follows:position[0]+=kw['forward_m']
            return {'success':True}
        tools={'check_object_in_hand':lambda **kw:True,'get_robot_position':lambda:(np.zeros(3),None,0.),
               'navigate_relative':navigate}
        result=motions.linear_chassis_pull(backend,world,tools,'drawer',np.array([1.,0.,0.]),.19,0,lambda *a:None)
        assert result is follows
        assert len(calls)<=10 if follows else len(calls)==3
        assert all(abs(c['forward_m'])<=.02 for c in calls)


def test_banana_keeps_horizontal_jaw_while_tilting_along_fruit_axis(monkeypatch):
    policy=object.__new__(module.ComboPolicy)
    points=np.array([[x,y,z] for x in np.linspace(-.1,.1,21) for y in (-.02,.02) for z in (.87,.90)])
    points=module.Rotation.from_euler('z',.6).apply(points)+[5.,-1.,0.]
    monkeypatch.setattr(module.tc,'geometry_of',lambda _:dict(points=points))
    policy.tools={'get_robot_position':lambda:(np.array([4.,-1.,0.]),None,0.)}
    _,grasps=policy.banana_level_jaw_candidates('banana')
    for _,q in grasps:
        rotation=module.Rotation.from_quat(module.tc.to_xyzw(q))
        assert abs(rotation.apply([0.,1.,0.])[2])<1e-8
        assert rotation.apply([1.,0.,0.])[2]<=-.86


def test_tray_recovery_reacquires_real_object_and_is_bounded_per_episode():
    policy=object.__new__(module.ComboPolicy);events=[]
    policy.task=SimpleNamespace(TASK_KEY='Task_27_banana_redbull_plate_basket',STAGES={
        'pick':dict(kind='grasp',object='banana'),'place':dict(kind='place',object='banana')})
    policy.held={'banana':dict(arm=0,release_attempted=True)}
    policy.done=lambda _:False
    policy.tools={'open_gripper':lambda **kw:None}
    policy.payload_contact=lambda obj:obj in policy.held and not policy.held[obj].get('release_attempted')
    policy.event=lambda *a,**kw:events.append(a[0])
    def regrasp(*args):policy.held['banana']=dict(arm=0)
    policy.grasp_stage=regrasp
    failures={'place':2}
    assert policy.recover_tray_payloads(failures)
    assert failures['place']==0 and policy._tray_recoveries['banana']==1
    policy.held['banana']['release_attempted']=True
    assert policy.recover_tray_payloads(failures)
    assert policy._tray_recoveries['banana']==2
    policy.held['banana']['release_attempted']=True
    assert policy.recover_tray_payloads(failures)
    assert 'banana' not in policy.held and failures['place']==2
    assert policy._tray_recoveries['banana']==2
    assert 'tray_reacquire_exhausted' in events


def test_planner_does_not_treat_transient_final_milestone_as_current_success(monkeypatch):
    import robolab.tasks.combo_skill_tasks as combo_package
    import robolab.tasks.single_skill_tasks as single_package
    from robolab.tasks.combo_skill_tasks import evaluation
    common=SimpleNamespace(evaluate=None);single=SimpleNamespace(released=None)
    monkeypatch.setattr(combo_package,'common',common,raising=False)
    monkeypatch.setattr(single_package,'common',single,raising=False)
    historical={'pick':np.array([True]),'place':np.array([True])}
    monkeypatch.setattr(common,'evaluate',lambda *a,**kw:(historical,np.array([False])))
    monkeypatch.setattr(single,'released',lambda *a,**kw:np.array([True]))
    monkeypatch.setattr(evaluation,'placement',lambda *a,**kw:np.array([False]))
    policy=object.__new__(module.ComboPolicy)
    policy.world=object();policy.backend=SimpleNamespace(env=object())
    policy.task=SimpleNamespace(TASK_KEY='test',REFERENCES={},SCORED_STAGES=('place',),STAGES={
        'pick':dict(kind='grasp',object='banana'),
        'place':dict(kind='place',object='banana',target='basket',mode='tray',final=True)})
    planning,success=policy.status()
    assert planning=={'pick':True,'place':False} and not success
    assert bool(historical['place'][0])


def test_tray_recovery_can_fetch_previously_released_object_after_final_state_changes():
    policy=object.__new__(module.ComboPolicy);policy.held={}
    policy.task=SimpleNamespace(TASK_KEY='Task_27_banana_redbull_plate_basket',STAGES={
        'pick':dict(kind='grasp',object='banana'),'place':dict(kind='place',object='banana')})
    policy.done=lambda name:name=='pick'
    policy.tools={'open_gripper':lambda **kw:None}
    policy.event=lambda *a,**kw:None
    policy.payload_contact=lambda obj:obj in policy.held
    policy.grasp_stage=lambda *a:policy.held.update(banana=dict(arm=0))
    failures={'place':2}
    assert policy.recover_tray_payloads(failures)
    assert failures['place']==0 and policy._tray_recoveries['banana']==1


def test_payload_reorientation_rejects_unreachable_path_before_any_motion():
    policy=object.__new__(module.ComboPolicy);policy.held={'banana':dict(arm=0)}
    policy.geometry=lambda _:dict(quaternion_wxyz=np.array([1.,0.,0.,0.]),root=np.array([0.,0.,1.]))
    policy.payload_contact=lambda _:True;events=[]
    policy.event=lambda *a,**kw:events.append(kw)
    def unreachable(*a,**kw):raise RuntimeError('Original IK rejected wrist turn')
    policy.tools={'get_current_eef_pose':lambda **kw:([.02,0.,1.],[0.,0.,0.,1.]),'solve_ik':unreachable}
    assert policy.orient_banana_for_rest('banana')
    assert events[-1]['physical_motion_performed'] is False


def test_drawer_extraction_rejects_tcp_motion_without_actual_payload_lift(monkeypatch):
    policy=object.__new__(module.ComboPolicy);point=np.array([1.,0.,.8]);current=point.copy()
    policy.geometry=lambda _:dict(position=point.copy(),root=point.copy(),corners=np.array([[.9,-.2,.7],[1.2,.2,.9]]))
    policy.task=SimpleNamespace(STAGES={'open_source':dict(fixed='cabinet')})
    monkeypatch.setattr(module.tc,'geometry_of',lambda _:dict(points=np.array([point.copy()])))
    policy.backend=SimpleNamespace(_settle_robot=lambda _:None)
    policy.event=lambda *a,**kw:None
    policy.tools={'close_gripper':lambda **kw:True,'get_current_eef_pose':lambda **kw:(current.copy(),[0.,0.,0.,1.])}
    policy.contact_on=lambda *a,**kw:True
    monkeypatch.setattr(module.tc,'try_move_to',lambda *a,**kw:True)
    def move(target,*a,**kw):
        point[0]=target[0];current[:]=target
        return True
    policy.move_tcp=move
    result=policy.extract_drawer_payload((point,[0.,0.,0.,1.]),(point,[0.,0.,0.,1.]),'snack',0,'open_source')
    assert result['postgrasp_lift_reached']
    assert not result['success']


def test_free_arm_home_preserves_lift_and_does_not_bypass_failed_collision_plan():
    policy=object.__new__(module.ComboPolicy);policy.held={'drink':dict(arm=1)}
    policy.payload_contact=lambda _:True;calls=[]
    policy.backend=SimpleNamespace(get_base_pose_world=lambda:(np.array([1.,2.,.234]),np.array([1.,0.,0.,0.]),0.))
    policy.event=lambda *a,**kw:None
    policy.tools={'get_current_joint_positions':lambda:[0.,0.,0.,.37],
                  'move_hand':lambda pose,**kw:calls.append(kw) or False}
    assert not policy.safe_free_home(0)
    assert calls==[dict(arm=0,allow_lift=False)]
    assert not policy.safe_free_home(1)
    assert len(calls)==1


def test_exposed_drawer_payload_lifts_without_pulling_it_into_front_panel(monkeypatch):
    policy=object.__new__(module.ComboPolicy);point=np.array([.8,0.,.8]);moves=[]
    policy.geometry=lambda _:dict(root=point.copy(),position=point.copy(),corners=np.array([[.9,-.2,.7],[1.2,.2,.9]]))
    policy.task=SimpleNamespace(STAGES={'open_source':dict(fixed='cabinet')})
    policy.backend=SimpleNamespace(_settle_robot=lambda _:None)
    policy.event=lambda *a,**kw:None
    policy.tools={'close_gripper':lambda **kw:True,'get_current_eef_pose':lambda **kw:(point.copy(),[0.,0.,0.,1.])}
    policy.contact_on=lambda *a,**kw:True
    monkeypatch.setattr(module.tc,'try_move_to',lambda *a,**kw:True)
    monkeypatch.setattr(module.tc,'geometry_of',lambda _:dict(points=np.array([point.copy()])))
    def move(target,*a,**kw):moves.append(target-point);point[:]=target;return True
    policy.move_tcp=move
    result=policy.extract_drawer_payload(None,(point.copy(),[0.,0.,0.,1.]),'snack',0,'open_source')
    assert result['success']
    np.testing.assert_allclose(np.asarray(moves)[:,:2],0.)
    np.testing.assert_allclose(moves[-1],[0.,0.,.10])


def test_live_door_query_preserves_fixed_obstacles_and_actual_open_door_geometry():
    class Query:
        def raycast_all(self,origin,direction,length,callback,both_sides):
            for collider,distance in [('/door/mesh',.2),('/wall/mesh',.8)]:
                callback(SimpleNamespace(collision=collider,rigid_body=collider.rsplit('/',1)[0],
                                         distance=distance,normal=[-1.,0.,0.]))
    triangles=np.array([[[.5,-1.,-1.],[.5,1.,-1.],[.5,0.,1.]]])
    query=module.LiveDoorQuery(Query(),'/door',triangles)
    hit=query.raycast_closest([0.,0.,0.],[1.,0.,0.],1.)
    assert hit['distance']==.5 and hit['collision']=='/door/live_original_triangles'
    query.triangles=triangles+[2.,0.,0.]
    hit=query.raycast_closest([0.,0.,0.],[1.,0.,0.],1.)
    assert hit['distance']==.8 and hit['collision']=='/wall/mesh'
    assert query.ignored_authored_door_hits==2


def test_precise_contact_pose_keeps_original_carriage_and_checks_measured_tcp(monkeypatch):
    from robolab.core.motion import lift2_model
    requested=[]
    def solve(*args,**kwargs):requested.append(kwargs);return np.zeros(6)
    monkeypatch.setattr(lift2_model,'Lift2Kinematics',lambda:SimpleNamespace(solve=solve))
    policy=object.__new__(module.ComboPolicy);targets=[]
    policy.backend=SimpleNamespace(get_base_pose_world=lambda:(np.zeros(3),np.array([1.,0.,0.,0.]),0.))
    policy.event=lambda *a,**kw:None
    full=np.zeros(20);full[3]=.37
    policy.tools={'get_current_eef_pose':lambda **kw:(np.zeros(3),[0.,0.,0.,1.]),
                  'get_current_joint_positions':lambda:full,
                  'move_to_joint_positions':lambda joints,**kw:targets.append(joints.copy()) or True}
    assert not policy.precise_open_hand_pose(np.array([.02,0.,0.]),[0.,0.,0.,1.],0)
    assert targets[0][3]==.37
    np.testing.assert_allclose(targets[0][16:18],[.044,.044])
    assert requested[0]==dict(position_tolerance=.002,orientation_tolerance_degrees=3.)


def test_held_potato_ik_tolerance_still_requires_measured_five_mm_accuracy(monkeypatch):
    from robolab.core.motion import lift2_model
    requested=[]
    def solve(*args,**kwargs):requested.append(kwargs);return np.zeros(6)
    monkeypatch.setattr(lift2_model,'Lift2Kinematics',lambda:SimpleNamespace(solve=solve))
    for residual,accepted in ((.004,True),(.006,False)):
        policy=object.__new__(module.ComboPolicy);policy.held={'potato':{'arm':1}}
        policy.task=SimpleNamespace(TASK_KEY='Task_29_potato_plate_microwave')
        policy.backend=SimpleNamespace(get_base_pose_world=lambda:(np.zeros(3),[1.,0.,0.,0.],0.))
        policy.event=lambda *a,**kw:None
        point=np.zeros(3);target=np.array([.02,0.,0.]);joints=np.zeros(20);joints[3]=.46
        def move(command,**kw):
            assert command[3]==.46
            np.testing.assert_array_equal(command[16:],joints[16:])
            point[:]=target-[residual,0.,0.];return False
        policy.tools={'get_current_eef_pose':lambda **kw:(point.copy(),[0.,0.,0.,1.]),
                      'get_current_joint_positions':lambda:joints.copy(),'move_to_joint_positions':move}
        assert policy.precise_hand_pose(target,[0.,0.,0.,1.],1,open_fingers=False) is accepted
    assert all(k['position_tolerance']==.004 for k in requested)


def test_coupled_payload_turn_rejects_large_carriage_jump_before_moving():
    policy=object.__new__(module.ComboPolicy);policy.held={'banana':dict(arm=0)}
    policy.geometry=lambda _:dict(quaternion_wxyz=np.array([1.,0.,0.,0.]),root=np.array([0.,0.,1.]))
    policy.payload_contact=lambda _:True;events=[]
    policy.event=lambda *a,**kw:events.append(kw)
    current=np.zeros(20);current[3]=.4
    def solve(*a,include_lift=False,**kw):
        if not include_lift:raise RuntimeError('Fixed carriage cannot turn')
        goal=current.copy();goal[3]=.6;return goal
    policy.tools={'get_current_eef_pose':lambda **kw:([.02,0.,1.],[0.,0.,0.,1.]),
        'get_current_joint_positions':lambda:current,'solve_ik':solve}
    assert policy.orient_banana_for_rest('banana')
    assert not events[-1]['physical_motion_performed']
    assert any('excessive carriage' in r['error'] for r in events[-1]['rejected'])


def test_thin_long_box_is_pinched_at_near_end_with_palm_outside_box():
    center=np.array([0.,0.,1.08]);jaw=np.array([0.,1.,0.]);axis=np.array([1.,0.,0.])
    for body_heading in (0.,np.pi/2,np.pi):
        _,grasps=module.ComboPolicy.box_grasp_poses(center,jaw,axis,body_heading,half_length=.117,towards=np.array([1.,0.,0.]))
        point,q=grasps[0];rotation=module.Rotation.from_quat(module.tc.to_xyzw(q))
        np.testing.assert_allclose(point,[-.092,0.,1.08])
        assert (point+rotation.apply([-.077,0.,0.]))[0]<-.117
        np.testing.assert_allclose(rotation.apply([1.,0.,0.]),[1.,0.,0.],atol=1e-8)


def test_banana_descent_uses_actual_mesh_not_shifted_native_bottom(monkeypatch):
    events=[];policy=_surface_policy(monkeypatch,.87,events)
    live=policy.geometry('fanta');tray=policy.geometry('desk')
    policy.geometry=lambda key:live if key=='banana' else tray
    tray['corners'][:,2]=np.where(tray['corners'][:,2]>.43,.90,.87)
    actual=live['corners'].copy();actual[:,2]-=.0245
    monkeypatch.setattr(module.tc,'geometry_of',lambda _:dict(points=actual.copy()))
    calls=[]
    def descend(obj,desired):
        delta=desired-live['position'];calls.append(delta.copy())
        actual[:]+=delta;live['corners']+=delta;live['position']+=delta
        return True
    policy.object_center_to=descend
    policy.backend=SimpleNamespace(_settle_robot=lambda _:None)
    assert policy.supported_redbull_release('banana','desk')
    assert abs(actual[:,2].min()-.871)<1e-8
    assert abs(live['corners'][:,2].min()-.8955)<1e-8
    assert events[-1][1]['descent_geometry']=='actual_mesh'


def test_opaque_trashcan_probe_releases_above_rim_without_commanding_inside_collider(monkeypatch):
    events=[];policy=_surface_policy(monkeypatch,.86,events)
    can=policy.geometry('fanta');bin=policy.geometry('desk')
    policy.geometry=lambda name:can if name=='fanta' else bin
    policy.task=SimpleNamespace(TASK_KEY='Task_34_fenda_redbull_trashcan',STAGES={})
    policy.tools['get_robot_position']=lambda:(np.array([1.,0.,0.]),None,0.)
    point=policy.placement_target('fanta','trashcan','inside')
    assert point[2]-.075>float(bin['corners'][:,2].max())
    assert any(name=='opaque_container_drop_witness' for name,_ in events)
    # An ordinary closed drawer still requires finding its real opening.
    assert policy.placement_target('fanta','target_drawer','inside') is None


def test_fine_body_dock_checks_actual_pose_after_nominal_navigation_success():
    for follows in (False,True):
        policy=object.__new__(module.ComboPolicy);state={'yaw':.10};calls=[]
        policy.event=lambda *a,**kw:None
        def navigate(**kw):
            calls.append(kw)
            if follows:state['yaw']+=kw['delta_yaw']
            return dict(success=True)
        policy.tools={'get_robot_position':lambda:(np.zeros(3),None,state['yaw']),
                      'navigate_relative':navigate}
        assert policy.refine_body_dock([0.,0.,0.]) is follows
        assert len(calls)==(1 if follows else 3)
        assert all(abs(c['delta_yaw'])<=np.pi/4 for c in calls)


def test_end_box_grasp_requires_actual_object_lift_and_preserves_public_tool_result():
    for rises in (False,True):
        policy=object.__new__(module.ComboPolicy);point=np.array([0.,0.,1.08]);events=[]
        policy.geometry=lambda _:dict(root=point.copy())
        policy.precise_open_hand_pose=lambda *a:True
        policy.contact_on=lambda *a,**kw:True
        policy.event=lambda *a,**kw:events.append(kw)
        policy.backend=SimpleNamespace(_settle_robot=lambda _:None)
        def lift(**kw):
            if rises:point[2]+=.10
            return False
        policy.tools={'get_current_eef_pose':lambda **kw:(point.copy(),[0.,0.,0.,1.]),
                      'close_gripper':lambda **kw:True,'lift_arm':lift}
        result=policy.grasp_box_end(None,(point.copy(),[0.,0.,0.,1.]),'biscuit',0)
        assert result['success'] is rises
        assert not result['postgrasp_lift_reached']
        assert events[-1]['physical_hold_verified'] is rises


def test_held_receiver_uses_live_original_open_threshold_after_planning_margin_relaxes(monkeypatch):
    from robolab.tasks.combo_skill_tasks import evaluation
    angle={'value':69.}
    monkeypatch.setattr(evaluation,'joint_open',lambda *args:np.array([angle['value']>=args[-1]]))
    policy=object.__new__(module.ComboPolicy);policy.world=object()
    spec=dict(kind='open',object='door',fixed='cabinet',threshold=60.)
    policy.task=SimpleNamespace(TASK_KEY='Task_33_table_drink_snack_door',STAGES={'open':spec},
                               REFERENCES={'door':dict(revolute=True)})
    assert not policy.motion_goal_done('open')
    assert policy.receiver_live_open('open')
    angle['value']=59.
    assert not policy.receiver_live_open('open')
    assert spec['threshold']==60.


def test_box_transport_tuck_preserves_lift_other_arm_and_closed_fingers():
    from robolab.core.motion.lift2_model import LIFT2_NAVIGATION_ARM_HOME
    policy=object.__new__(module.ComboPolicy);policy.held={'biscuit':{'arm':1}}
    actual=np.linspace(0.,.7,20);actual[3]=.46;initial=actual.copy();commands=[]
    policy.tools={'get_current_joint_positions':lambda:actual.copy()}
    def move(command,**kwargs):
        commands.append(command.copy());actual[:]=command;return True
    policy.tools['move_to_joint_positions']=move
    policy.payload_contact=lambda _:True
    policy.geometry=lambda _:dict(position=np.array([1.,2.,1.1]))
    policy.event=lambda *a,**kw:None
    assert policy.tuck_box_for_transport()
    for command in commands:
        np.testing.assert_array_equal(command[:10],initial[:10])
        np.testing.assert_array_equal(command[16:],initial[16:])
    all_commands=[initial,*commands]
    assert max(np.max(np.abs(b[10:16]-a[10:16])) for a,b in zip(all_commands,all_commands[1:]))<=.12+1e-10
    np.testing.assert_allclose(actual[10:16],LIFT2_NAVIGATION_ARM_HOME,atol=1e-12)


def test_box_transport_tuck_stops_immediately_on_named_contact_loss():
    policy=object.__new__(module.ComboPolicy);policy.held={'biscuit':{'arm':0}}
    actual=np.ones(20);calls=[]
    policy.tools={'get_current_joint_positions':lambda:actual.copy()}
    def move(command,**kwargs):
        actual[:]=command;calls.append(command);return True
    policy.tools['move_to_joint_positions']=move
    policy.payload_contact=lambda _:not calls
    policy.geometry=lambda _:dict(position=np.array([1.,2.,1.1]))
    policy.event=lambda *a,**kw:None
    assert not policy.tuck_box_for_transport()
    assert len(calls)==1


def test_drawer_closure_clears_source_then_tucks_before_lowering_with_contact():
    policy=object.__new__(module.ComboPolicy);policy.held={'snack':{'arm':0,'delivery_prepared':'target'}}
    joints=np.zeros(20);joints[3]=.46;calls=[];events=[]
    policy.payload_contact=lambda _:True
    def back(**kwargs):calls.append('back');return {'success':True}
    def tuck(obj):
        assert policy.held[obj]['source_cleared'];calls.append('tuck');return True
    def lift(height):
        assert calls[:2]==['back','tuck']
        assert 0<=joints[3]-height<=.025+1e-9
        calls.append('lower');joints[3]=height;return False
    policy.tuck_payload=tuck
    policy.tools={'navigate_relative':back,'get_current_joint_positions':lambda:joints.copy(),'move_lift':lift}
    policy.event=lambda name,**kw:events.append((name,kw))
    assert policy.compact_payload_for_drawer_closure('snack')
    assert abs(joints[3]-.10)<1e-10
    assert policy.held['snack']['drawer_closure_compact']
    assert 'delivery_prepared' not in policy.held['snack']
    count=len(calls)
    assert policy.compact_payload_for_drawer_closure('snack')
    assert len(calls)==count


def test_drawer_closure_does_not_lower_carriage_after_tuck_contact_loss():
    policy=object.__new__(module.ComboPolicy);policy.held={'snack':{'arm':0,'source_cleared':True}}
    policy.tuck_payload=lambda _:False
    policy.tools={}
    assert not policy.compact_payload_for_drawer_closure('snack')
    assert not policy.held['snack'].get('drawer_closure_compact')


def test_receiver_handle_dock_uses_free_shoulder_and_actual_handle_location():
    policy=object.__new__(module.ComboPolicy);policy.held={'can':{'arm':0}}
    policy.tools={'get_robot_position':lambda:(np.array([1.,2.,0.]),None,0.)}
    calls=[]
    policy.navigate=lambda obj,**kwargs:calls.append((obj,kwargs)) or True
    handle=np.array([1.,3.,1.])
    assert policy.dock_receiver_handle('door',handle,.26)
    obj,kw=calls[-1]
    assert obj=='door' and kw['shoulder_arm']==1
    np.testing.assert_array_equal(kw['dock_point'],handle)
    assert abs(kw['approach_heading']-(np.pi/2+.26))<1e-12
    policy.held['other']={'arm':1}
    assert not policy.dock_receiver_handle('door',handle)
    assert len(calls)==1


def test_second_payload_destination_keeps_clearance_from_first_live_payload():
    corners=np.array([[x,y,z] for x in (-.04,.04) for y in (-.04,.04) for z in (-.05,.05)])
    source=dict(position=np.array([2.,3.,1.]),corners=corners+[2.,3.,1.])
    other=dict(corners=corners+[0.,0.,.8])
    assert not module.ComboPolicy.destination_clears_payloads(source,[0.,0.,.8],[other])
    assert not module.ComboPolicy.destination_clears_payloads(source,[.085,0.,.8],[other])
    assert module.ComboPolicy.destination_clears_payloads(source,[.10,0.,.8],[other])
    assert module.ComboPolicy.destination_clears_payloads(source,[0.,0.,1.],[other])


def test_handle_mesh_tracks_open_body_even_when_policy_starts_after_opening():
    vertices=np.array([[x,y,z] for x in (-.01,.01) for y in (-.04,.04) for z in (-.01,.01)])
    body=np.eye(4);body[:3,3]=[4.,-.4,.8];body[:3,:3]*=2.
    mesh=body.copy();mesh[:3,3]+=np.array([-.2,0.,0.])
    q=module.tc.to_wxyz(module.Rotation.identity().as_quat())
    lo,hi=module.oracle_motions.mesh_bounds_at_body_pose(vertices,mesh,body,[3.82,-.4,.8],q)
    np.testing.assert_allclose((lo+hi)*.5,[3.62,-.4,.8],atol=1e-12)
    np.testing.assert_allclose(hi-lo,[.04,.16,.04],atol=1e-12)
    # If USD already contains this open pose, applying it again is wrong.
    live_body=body.copy();live_body[0,3]-=.18
    live_mesh=mesh.copy();live_mesh[0,3]-=.18
    a,b=module.oracle_motions.mesh_bounds_at_body_pose(vertices,live_mesh,live_body,[3.82,-.4,.8],q)
    np.testing.assert_allclose(a,lo,atol=1e-12);np.testing.assert_allclose(b,hi,atol=1e-12)


def test_rotated_handle_mesh_uses_actual_hinge_orientation_once():
    vertices=np.array([[x,y,z] for x in (-.01,.01) for y in (-.02,.02) for z in (-.01,.01)])
    body=np.eye(4);body[:3,3]=[1.,2.,1.]
    mesh=body.copy();mesh[:3,3]+=[.30,0.,0.]
    turn=module.Rotation.from_euler('z',70.,degrees=True)
    q=module.tc.to_wxyz(turn.as_quat())
    lo,hi=module.oracle_motions.mesh_bounds_at_body_pose(vertices,mesh,body,[1.,2.,1.],q)
    np.testing.assert_allclose((lo+hi)*.5,np.array([1.,2.,1.])+turn.apply([.3,0.,0.]),atol=1e-12)
    assert abs(np.linalg.norm((lo+hi)[:2]*.5-np.array([1.,2.]))-.30)<1e-12


def test_mesh_centered_grasp_translates_entire_approach_without_rotating_it(monkeypatch):
    policy=object.__new__(module.ComboPolicy);native=np.array([1.,2.,.753]);actual=np.array([.996,2.005,.767])
    policy.geometry=lambda _:dict(position=native.copy())
    policy.mesh_box_grasp_frame=lambda _: (actual.copy(),None,None,None)
    policy.event=lambda *a,**kw:None
    monkeypatch.setattr(module.tc,'geometry_of',lambda _:dict(points=np.zeros((8,3))))
    q=np.array([1.,0.,0.,0.]);pre=native+[0.,0.,.10]
    p,g=policy.mesh_centered_candidates('apple',lambda _:([(pre,q)],[(native.copy(),q)]))
    np.testing.assert_allclose(g[0][0],actual)
    np.testing.assert_allclose(p[0][0]-g[0][0],[0.,0.,.10])
    np.testing.assert_array_equal(p[0][1],q);np.testing.assert_array_equal(g[0][1],q)


def test_box_pregrasp_feedback_corrects_tracking_bias_without_relaxing_actual_gate(monkeypatch):
    from robolab.core.motion import lift2_model
    def solve(arm,target,*args,**kwargs):return np.r_[target[:3,3],np.zeros(3)]
    monkeypatch.setattr(lift2_model,'Lift2Kinematics',lambda:SimpleNamespace(solve=solve))
    for responds in (True,False):
        policy=object.__new__(module.ComboPolicy);policy.task=SimpleNamespace(TASK_KEY='Task_31_biscuit_table')
        policy.backend=SimpleNamespace(get_base_pose_world=lambda:(np.zeros(3),[1.,0.,0.,0.],0.))
        policy.event=lambda *a,**kw:None
        actual=np.zeros(3);joints=np.zeros(20);joints[3]=.4;initial=joints.copy();commands=[]
        target=np.array([.1,0.,0.]);bias=np.array([.006,0.,0.])
        def move(command,**kwargs):
            commands.append(command.copy());joints[:]=command
            actual[:]=(command[4:7] if responds else target)-bias
            return False
        policy.tools={'get_current_eef_pose':lambda **kw:(actual.copy(),[0.,0.,0.,1.]),
                      'get_current_joint_positions':lambda:joints.copy(),'move_to_joint_positions':move}
        assert policy.precise_open_hand_pose(target,[0.,0.,0.,1.],0) is responds
        assert len(commands)==(2 if responds else 3)
        for c in commands:
            np.testing.assert_array_equal(c[:4],initial[:4]);np.testing.assert_array_equal(c[10:16],initial[10:16])
        assert np.linalg.norm(actual-target)<=.005 if responds else np.linalg.norm(actual-target)>.005


def test_receiver_working_height_lowers_in_small_steps_and_stops_on_payload_loss():
    for loses in (False,True):
        policy=object.__new__(module.ComboPolicy);policy.held={'drink':{'arm':0}}
        joints=np.linspace(0.,.5,20);joints[3]=.46;commands=[]
        policy.payload_contact=lambda _:not (loses and commands)
        policy.event=lambda *a,**kw:None
        def move(height):
            assert 0<=joints[3]-height<=.025+1e-12
            joints[3]=height;commands.append(height);return True
        policy.tools={'get_current_joint_positions':lambda:joints.copy(),'move_lift':move}
        assert policy.lower_receiver_working_height(.30) is (not loses)
        if loses:assert len(commands)==1
        else:assert abs(joints[3]-.30)<1e-12


def test_held_drawer_close_docks_on_actual_handle_along_joint_axis():
    policy=object.__new__(module.ComboPolicy);policy.task=SimpleNamespace(TASK_KEY='Task_32_drawer_snack_drawer')
    policy.held={'snack':{'arm':0}};policy.tools={'get_robot_position':lambda:([4.3,-.4,.23],None,0.)}
    calls=[];policy.navigate=lambda obj,**kw:calls.append((obj,kw)) or True
    handle=np.array([4.7,-.38,.826]);axis=np.array([.99,-.13,0.])
    assert policy.dock_receiver_handle('source_drawer',handle,.52,axis=axis)
    obj,kw=calls[-1]
    assert obj=='source_drawer'and kw['shoulder_arm']==1
    np.testing.assert_array_equal(kw['dock_point'],handle)
    assert abs(kw['approach_heading']-np.arctan2(axis[1],axis[0]))<1e-12


def test_compact_potato_parking_requires_a_real_retained_translation():
    for retains in (True,False):
        policy=object.__new__(module.ComboPolicy);policy.task=SimpleNamespace(TASK_KEY='Task_29_potato_plate_microwave')
        policy.held={'potato':{'arm':1}};policy.tools={};calls=[]
        policy.compact_payload_without_rotation=lambda obj:calls.append(('translate',obj)) or retains
        policy.payload_contact=lambda _:retains
        policy.geometry=lambda _:dict(position=np.array([1.,2.,1.1]))
        policy.event=lambda *a,**kw:None
        assert policy.park_receiver_payload('potato','microwave') is retains
        assert bool(policy.held['potato'].get('receiver_parked')) is retains
        if retains:
            assert policy.park_receiver_payload('potato','microwave')
            assert calls==[('translate','potato')]
        else:assert calls==[('translate','potato')]


def test_hinge_orbit_refines_actual_door_relative_hand_pose_and_honors_failure():
    for accepts in (True,False):
        base=np.array([0.,-.65,0.]);yaw=[0.];calls=[];hand=np.array([.1,.3,1.])
        rotation=lambda:module.Rotation.from_euler('z',yaw[0])
        world=SimpleNamespace(get_pose=lambda *a,**kw:(np.zeros(3),module.tc.to_wxyz(rotation().as_quat())))
        backend=SimpleNamespace(task_completed=lambda:np.degrees(yaw[0])>=75.-1e-8,
            navigation_pose_is_free=lambda *a,**kw:True,
            get_gripper_diagnostic_snapshot=lambda arm:dict(gripper_closed_command=True,
                contact_object_names=['door'],force_norms_by_finger_and_object=[[10.],[10.]]))
        def navigate(**kw):
            f=np.array([np.cos(yaw[0]),np.sin(yaw[0])]);left=np.array([-f[1],f[0]])
            base[:2]+=kw['forward_m']*f+kw['lateral_m']*left;yaw[0]+=kw['delta_yaw']
            return {'success':True}
        def refine(point,q,arm):
            assert arm==1
            np.testing.assert_allclose(point,rotation().apply(hand),atol=1e-12)
            np.testing.assert_allclose(module.Rotation.from_quat(q).as_matrix(),rotation().as_matrix(),atol=1e-12)
            calls.append(point.copy());return accepts
        tools={'get_robot_position':lambda:(base.copy(),None,yaw[0]),'navigate_relative':navigate,
               'get_current_eef_pose':lambda **kw:(hand.copy(),[0.,0.,0.,1.])}
        result=module.oracle_motions.orbit_open_hinge(backend,world,tools,'door',np.zeros(3),np.array([0.,0.,1.]),
            module.Rotation.identity(),80.,1,lambda *a:None,step_degrees=3.,follow_handle=refine,payload_contact=lambda:True)
        assert result is accepts
        assert 20<=len(calls)<=27 if accepts else len(calls)==1


def test_fixture_hold_accuracy_is_independent_from_narrow_grasp_accuracy(monkeypatch):
    from robolab.core.motion import lift2_model
    requested=[]
    def solve(*a,**kw):
        requested.append(kw)
        if kw['position_tolerance']<.0024:raise RuntimeError('Actual preflight residual2.4mm')
        return np.zeros(6)
    monkeypatch.setattr(lift2_model,'Lift2Kinematics',lambda:SimpleNamespace(solve=solve))
    policy=object.__new__(module.ComboPolicy);policy.task=SimpleNamespace(TASK_KEY='Task_33_table_drink_snack_door')
    policy.backend=SimpleNamespace(get_base_pose_world=lambda:(np.zeros(3),[1.,0.,0.,0.],0.))
    policy.event=lambda *a,**kw:None
    target=np.array([.02,0.,0.]);actual=np.zeros(3)
    def move(*a,**kw):actual[:]=target-[.006,0.,0.];return False
    policy.tools={'get_current_joint_positions':lambda:np.zeros(20),'move_to_joint_positions':move,
                  'get_current_eef_pose':lambda **kw:(actual.copy(),[0.,0.,0.,1.])}
    assert policy.precise_hand_pose(target,[0.,0.,0.,1.],1,open_fingers=False,position_limit=.010)
    assert not policy.precise_open_hand_pose(target,[0.,0.,0.,1.],1)
    assert [k['position_tolerance']for k in requested]==[.003,.002]


def test_box_pregrasp_tries_collision_planner_after_large_tracking_residual(monkeypatch):
    from robolab.core.motion import lift2_model
    monkeypatch.setattr(lift2_model,'Lift2Kinematics',lambda:SimpleNamespace(solve=lambda *a,**kw:np.zeros(6)))
    policy=object.__new__(module.ComboPolicy);policy.task=SimpleNamespace(TASK_KEY='Task_31_biscuit_table')
    policy.backend=SimpleNamespace(get_base_pose_world=lambda:(np.zeros(3),[1.,0.,0.,0.],0.))
    policy.event=lambda *a,**kw:None
    target=np.array([.03,0.,0.]);actual=np.zeros(3);plans=[]
    def move(*a,**kw):actual[:]=target-[.018,0.,0.];return False
    def plan(pose,**kwargs):plans.append(kwargs);actual[:]=pose[0];return True
    policy.tools={'get_current_joint_positions':lambda:np.zeros(20),'move_to_joint_positions':move,
                  'get_current_eef_pose':lambda **kw:(actual.copy(),[0.,0.,0.,1.]),'move_hand':plan}
    assert policy.precise_open_hand_pose(target,[0.,0.,0.,1.],1)
    assert plans==[dict(arm=1,allow_lift=False)]


def test_hinge_hand_targets_advance_past_measured_door_lag():
    base=np.array([0.,-.65,0.]);yaw=[0.];angle=[0.];targets=[];hand=np.array([.1,.3,1.])
    door=lambda:module.Rotation.from_euler('z',angle[0])
    world=SimpleNamespace(get_pose=lambda *a,**kw:(np.zeros(3),module.tc.to_wxyz(door().as_quat())))
    backend=SimpleNamespace(task_completed=lambda:np.degrees(angle[0])>=75.-1e-8,
        navigation_pose_is_free=lambda *a,**kw:True,
        get_gripper_diagnostic_snapshot=lambda arm:dict(gripper_closed_command=True,
            contact_object_names=['door'],force_norms_by_finger_and_object=[[10.],[10.]]))
    def navigate(**kw):
        f=np.array([np.cos(yaw[0]),np.sin(yaw[0])]);left=np.array([-f[1],f[0]])
        base[:2]+=kw['forward_m']*f+kw['lateral_m']*left
        yaw[0]+=kw['delta_yaw'];angle[0]+=.5*kw['delta_yaw']
        return {'success':True}
    def refine(point,q,arm):
        wanted=module.Rotation.from_quat(q).as_euler('xyz')[2]
        assert wanted>angle[0]+.001
        np.testing.assert_allclose(point,module.Rotation.from_euler('z',wanted).apply(hand),atol=1e-12)
        angle[0]=wanted;targets.append(wanted);return True
    tools={'get_robot_position':lambda:(base.copy(),None,yaw[0]),'navigate_relative':navigate,
           'get_current_eef_pose':lambda **kw:(hand.copy(),[0.,0.,0.,1.])}
    assert module.oracle_motions.orbit_open_hinge(backend,world,tools,'door',np.zeros(3),np.array([0.,0.,1.]),
        module.Rotation.identity(),80.,1,lambda *a:None,step_degrees=3.,follow_handle=refine)
    assert abs(targets[0]-np.deg2rad(3.))<1e-12


def test_reused_drawer_alias_is_resolved_before_composed_world_navigation():
    native_world={'source_drawer':object()};calls=[]
    def dock(name,center,offset,axis=None):
        calls.append(native_world[name]);return True
    fixture=SimpleNamespace(WORLD_ALIASES={'drawer':'source_drawer'},HANDLE_DOCK=dock)
    assert module.oracle_motions.delegate_handle_dock(fixture,'drawer',np.ones(3),0.,np.array([1.,0.,0.]))
    assert calls==[native_world['source_drawer']]


def test_failed_native_placement_releases_ghost_payload_only_after_fingers_clear():
    policy=object.__new__(module.ComboPolicy)
    policy.task=SimpleNamespace(TASK_KEY='Task_25_drawer_apple_basket')
    policy.held={'apple':{'arm':0,'release_attempted':True}};touching=[True];events=[]
    policy.contact_on=lambda arm,obj:arm==0 and touching[0]
    policy.finish_placement=lambda obj:policy.held.pop(obj)
    policy.event=lambda name,**kw:events.append((name,kw))
    policy.finish_verified_release('apple',False)
    assert 'apple'in policy.held
    touching[0]=False
    policy.finish_verified_release('apple',False)
    assert 'apple'not in policy.held
    assert events[-1][1]['original_native_placement_reached'] is False


def test_box_grasp_executes_the_screened_roll_instead_of_first_equivalent_roll():
    policy=object.__new__(module.ComboPolicy);policy._box_dock={'candidate':7}
    pre=[(np.array([i,0.,1.]),np.array([1.,0.,0.,0.]))for i in range(14)]
    grasp=[(p+[.1,0.,0.],q)for p,q in pre]
    policy.narrow_box_candidates=lambda _: (pre,grasp)
    selected_pre,selected_grasp=policy.validated_box_candidates('biscuit')
    assert len(selected_pre)==len(selected_grasp)==1
    np.testing.assert_array_equal(selected_pre[0][0],pre[7][0])
    np.testing.assert_array_equal(selected_grasp[0][0],grasp[7][0])


def test_closed_payload_precision_keeps_fingers_and_other_arm_commands(monkeypatch):
    from robolab.core.motion import lift2_model
    monkeypatch.setattr(lift2_model,'Lift2Kinematics',lambda:SimpleNamespace(solve=lambda *a,**kw:np.zeros(6)))
    policy=object.__new__(module.ComboPolicy);targets=[];full=np.linspace(0.,.4,20);initial=full.copy()
    policy.backend=SimpleNamespace(get_base_pose_world=lambda:(np.zeros(3),np.array([1.,0.,0.,0.]),0.))
    policy.event=lambda *a,**kw:None
    policy.tools={'get_current_eef_pose':lambda **kw:(np.zeros(3),[0.,0.,0.,1.]),
                  'get_current_joint_positions':lambda:full,
                  'move_to_joint_positions':lambda joints,**kw:targets.append(joints.copy())or True}
    assert not policy.precise_hand_pose(np.array([.02,0.,0.]),[0.,0.,0.,1.],0,open_fingers=False)
    np.testing.assert_array_equal(targets[0][10:],initial[10:])
    np.testing.assert_array_equal(targets[0][:4],initial[:4])


def test_payload_motion_keeps_canonical_grasp_orientation_when_actual_wrist_drifts():
    policy=object.__new__(module.ComboPolicy);calls=[]
    canonical=module.Rotation.from_euler('y',45,degrees=True)
    drifted=module.Rotation.from_euler('xyz',[28.,45.,60.],degrees=True)
    policy.held={'snack':{'arm':0,'carrier_orientation_in_base_xyzw':canonical.as_quat()}}
    base=module.Rotation.from_euler('z',60,degrees=True)
    policy.backend=SimpleNamespace(get_base_pose_world=lambda:(np.zeros(3),module.tc.to_wxyz(base.as_quat()),0.))
    policy.tools={'get_current_eef_pose':lambda **kw:(np.array([0.,0.,1.]),drifted.as_quat())}
    policy.payload_contact=lambda _:True
    policy.precise_hand_pose=lambda point,q,arm,open_fingers:calls.append((q,open_fingers))or True
    assert policy.move_tcp(np.array([.02,0.,1.]),0,payload='snack')
    q,opened=calls[-1]
    assert (module.Rotation.from_quat(q).inv()*base*canonical).magnitude()<1e-9
    assert not opened


def test_sloping_book_queries_do_not_prove_flat_upper_desk_support(monkeypatch):
    events=[];policy=_surface_policy(monkeypatch,.86,events)
    query=SimpleNamespace(raycast_closest=lambda start,direction,length:dict(hit=True,
        position=[start[0],start[1],.86],normal=[.9,0.,.4],distance=abs(start[2]-.86)))
    monkeypatch.setitem(sys.modules,'omni.physx',SimpleNamespace(get_physx_scene_query_interface=lambda:query))
    assert policy.placement_target('fanta','desk','surface')is None
    audit=next(value for name,value in events if name=='rail_supported_surface_audit')
    assert audit['supported_candidates']==0 and audit['rejected_sloping_query_hits']>0


def test_selected_support_probe_serializes_provider_vector_objects(monkeypatch):
    import json
    class FloatVector:
        def __init__(self,*values):self.values=values
        def __len__(self):return len(self.values)
        def __getitem__(self,index):return self.values[index]
        def __iter__(self):return iter(self.values)
    events=[];policy=_surface_policy(monkeypatch,.798,events)
    policy.record=lambda name,value:events.append((name,value))
    policy.event=module.ComboPolicy.event.__get__(policy)
    def ray(start,direction,length):
        z=.86 if abs(start[0])<=.012 else .798
        return dict(hit=True,position=FloatVector(start[0],start[1],z),
                    normal=FloatVector(0.,0.,1.),distance=abs(start[2]-z))
    query=SimpleNamespace(raycast_closest=ray)
    monkeypatch.setitem(sys.modules,'omni.physx',SimpleNamespace(get_physx_scene_query_interface=lambda:query))
    assert policy.placement_target('fanta','desk','surface')is not None
    serialized=json.dumps(events)
    assert 'selected_upper_support_queries'in serialized


def test_receiver_support_anchor_does_not_follow_measured_wrist_drift():
    policy=object.__new__(module.ComboPolicy);policy.receiver_door_hold={'arm':0,'object':'door'}
    actual=np.array([1.,2.,1.06]);q=np.array([0.,0.,0.,1.])
    policy.tools={'get_current_eef_pose':lambda **kw:(actual,q)}
    first,first_q=policy.receiver_support_pose()
    actual[:]+=[.02,0.,.05];q[:]=module.Rotation.from_euler('z',5,degrees=True).as_quat()
    second,second_q=policy.receiver_support_pose()
    np.testing.assert_array_equal(first,second)
    np.testing.assert_array_equal(first_q,second_q)
    second[2]=0.
    assert policy.receiver_support_pose()[0][2]==1.06


def test_receiver_guard_preserves_original_open_condition_before_moving(monkeypatch):
    from robolab.core.motion import lift2_model
    monkeypatch.setattr(lift2_model,'Lift2Kinematics',lambda:object())
    policy=object.__new__(module.ComboPolicy)
    policy.receiver_door_hold={'arm':0,'object':'door'}
    policy.task=SimpleNamespace(STAGES={'arrival':{'object':'microwave'}})
    policy.near=lambda _:True
    policy.contact_on=lambda *a,**kw:True
    policy.receiver_live_open=lambda _:False
    policy.tools={'get_current_eef_pose':lambda **kw:(np.array([1.,2.,1.06]),[0.,0.,0.,1.])}
    assert not policy.redock_receiver_guard('open',{'near':'arrival'})


def test_exposed_drawer_top_grasp_approaches_above_front_panel(monkeypatch):
    policy=object.__new__(module.ComboPolicy)
    rotation=module.Rotation.from_euler('z',.4)
    policy.task=SimpleNamespace(STAGES={'pick':dict(kind='grasp',object='snack',after=['open']),
        'open':dict(kind='open',object='source',fixed='cabinet')},REFERENCES={'source':dict(axis=[1.,0.,0.])})
    policy.geometry=lambda _:dict(quaternion_wxyz=module.tc.to_wxyz(rotation.as_quat()))
    points=np.array([[x,y,z]for x in (0.,.06)for y in (0.,.06)for z in (.74,.84)])
    monkeypatch.setattr(module.tc,'geometry_of',lambda _:dict(points=points))
    policy.event=lambda *a,**kw:None
    pre,grasp=policy.drawer_top_candidates('snack')
    for index in (0,1):
        p,q=grasp[index];r=module.Rotation.from_quat(module.tc.to_xyzw(q))
        np.testing.assert_allclose(r.apply([1.,0.,0.]),[0.,0.,-1.],atol=1e-9)
        np.testing.assert_allclose(pre[index][0]-p,[0.,0.,.1],atol=1e-9)
        assert abs(r.apply([0.,1.,0.])@rotation.apply([1.,0.,0.]))<1e-9


def test_serial_planning_fk_matches_original_urdf_at_joint_limits_and_random_poses():
    FastPlanningKinematics=fast_ik.FastPlanningKinematics
    from robolab.core.motion.lift2_model import Lift2Kinematics
    original=Lift2Kinematics();fast=FastPlanningKinematics();rng=np.random.default_rng(17)
    for arm in (0,1):
        lower,upper=original._limits[arm]
        poses=[(lower,0.),(upper,.46)]+[(rng.uniform(lower,upper),rng.uniform(0.,.46))for _ in range(50)]
        for q,height in poses:
            np.testing.assert_allclose(fast.forward(arm,q,height),original.forward(arm,q,height),atol=1e-12)


def test_planning_ik_independently_checks_original_urdf_before_accepting(monkeypatch):
    import pytest
    FastPlanningKinematics=fast_ik.FastPlanningKinematics
    from robolab.core.motion.lift2_model import Lift2Kinematics
    fast=FastPlanningKinematics();q=np.zeros(6);target=Lift2Kinematics.forward(fast,0,q,.3).copy();target[0,3]+=.1
    monkeypatch.setattr(Lift2Kinematics,'solve',lambda *a,**kw:q)
    with pytest.raises(RuntimeError,match='independent original URDF'):
        fast.solve(0,target,q,.3,position_tolerance=.003,orientation_tolerance_degrees=3.)


def test_accelerated_ik_returns_a_solution_verified_by_original_fk():
    from robolab.core.motion.lift2_model import Lift2Kinematics
    fast=fast_ik.FastPlanningKinematics();original=Lift2Kinematics()
    for arm in (0,1):
        q=np.array([.1,.2,.7,-.9,.1,-.1]);height=.37
        target=original.forward(arm,q,height)
        solution=fast.solve(arm,target,q+.005,height,position_tolerance=.003,orientation_tolerance_degrees=3.)
        actual=original.forward(arm,solution,height)
        assert np.linalg.norm(actual[:3,3]-target[:3,3])<=.003
        assert (module.Rotation.from_matrix(actual[:3,:3])*module.Rotation.from_matrix(target[:3,:3]).inv()).magnitude()<=np.deg2rad(3.)


def test_semantic_desk_witness_keeps_original_height_disagreement_explicit(monkeypatch):
    events=[];policy=_surface_policy(monkeypatch,.798,events)
    policy.actual_desktop_witness=True;policy.task.TARGETS={'desk':'/root/desk'}
    query=SimpleNamespace(raycast_closest=lambda start,direction,length:dict(hit=True,
        position=[start[0],start[1],.798],normal=[0.,0.,1.],distance=abs(start[2]-.798),
        collision='/World/envs/env_0/scene/desk/surface_mesh'))
    monkeypatch.setitem(sys.modules,'omni.physx',SimpleNamespace(get_physx_scene_query_interface=lambda:query))
    desired=policy.placement_target('fanta','desk','surface')
    assert desired is not None
    audit=next(value for name,value in events if name=='semantic_desktop_fallback')
    assert audit['native_height_compatible']is False
    assert abs(audit['height_disagreement_m']-.062)<1e-8
    # Start above the true tabletop so the subsequent downward support ray
    # does not start inside its collision slab or the held can.
    assert desired[2]-.075>.798+.02


def test_semantic_desk_witness_does_not_accept_other_furniture_as_desk(monkeypatch):
    events=[];policy=_surface_policy(monkeypatch,.798,events)
    policy.actual_desktop_witness=True;policy.task.TARGETS={'desk':'/root/desk'}
    query=SimpleNamespace(raycast_closest=lambda start,direction,length:dict(hit=True,
        position=[start[0],start[1],.798],normal=[0.,0.,1.],distance=abs(start[2]-.798),
        collision='/World/envs/env_0/scene/book/surface_mesh'))
    monkeypatch.setitem(sys.modules,'omni.physx',SimpleNamespace(get_physx_scene_query_interface=lambda:query))
    assert policy.placement_target('fanta','desk','surface')is None
    assert not any(name=='semantic_desktop_fallback'for name,_ in events)


def test_hinge_base_orbit_requires_actual_joint_progress_not_tool_success():
    motions=module.oracle_motions
    for follows in (True,False):
        base=np.array([0.,-.65,0.]);yaw=[0.];door=[0.];calls=[];events=[]
        q=lambda:module.tc.to_wxyz(module.Rotation.from_euler('z',door[0],degrees=True).as_quat())
        world=SimpleNamespace(get_pose=lambda *a,**kw:(np.zeros(3),q()))
        backend=SimpleNamespace(task_completed=lambda:door[0]>=75.,
            navigation_pose_is_free=lambda *a,**kw:True,
            get_gripper_diagnostic_snapshot=lambda arm:dict(gripper_closed_command=True,
                contact_object_names=['door'],force_norms_by_finger_and_object=[[10.],[10.]]))
        def navigate(**kw):
            calls.append(kw)
            if follows:
                f=np.array([np.cos(yaw[0]),np.sin(yaw[0])]);left=np.array([-f[1],f[0]])
                base[:2]+=kw['forward_m']*f+kw['lateral_m']*left
                yaw[0]+=kw['delta_yaw'];door[0]=np.degrees(yaw[0])
            return {'success':True}
        tools={'get_robot_position':lambda:(base.copy(),None,yaw[0]),'navigate_relative':navigate}
        result=motions.orbit_open_hinge(backend,world,tools,'door',np.zeros(3),np.array([0.,0.,1.]),
            module.Rotation.identity(),80.,0,lambda *a:events.append(a))
        assert result is follows
        assert len(calls)<=14 if follows else len(calls)==3
        if follows:assert abs(np.linalg.norm(base[:2])-.65)<1e-9


def test_horizontal_receiver_payload_motion_does_not_force_raised_carriage_down():
    policy=object.__new__(module.ComboPolicy);policy.held={'potato':{'arm':1}}
    policy.task=SimpleNamespace(STAGES={'place':dict(kind='place',object='potato',target='microwave',mode='inside')})
    policy.top_entry=lambda _:False
    policy.payload_contact=lambda _:True
    point=np.array([1.,2.,1.03]);joints=np.zeros(20);joints[3]=.46;commands=[]
    policy.geometry=lambda _:dict(position=point.copy())
    policy.tools={'get_current_eef_pose':lambda **kw:(point.copy(),[0.,0.,0.,1.]),
                  'get_current_joint_positions':lambda:joints.copy(),
                  'move_lift':lambda height:commands.append(height)or True}
    policy.event=lambda *a,**kw:None
    policy.support_arms=lambda:set()
    assert policy.object_center_to('potato',point.copy())
    assert not commands


def test_potato_compaction_keeps_orientation_and_refuses_unreachable_paths(monkeypatch):
    for feasible in (True,False):
        policy=object.__new__(module.ComboPolicy)
        canonical=module.Rotation.from_euler('y',90,degrees=True).as_quat()
        policy.held={'potato':dict(arm=1,carrier_orientation_in_base_xyzw=canonical.copy())}
        origin=np.array([4.,-5.,.23]);rotation=module.Rotation.from_euler('z',.6)
        full=np.zeros(20);full[3]=.4034;probes=[];moves=[];retreats=[]
        class Kinematics:
            def solve(self,arm,target,previous,height,**kw):
                probes.append(target.copy())
                assert arm==1 and height==full[3]
                np.testing.assert_allclose(target[:3,:3],module.Rotation.from_quat(canonical).as_matrix())
                if not feasible:raise RuntimeError('Outside arm workspace')
                return previous.copy()
        monkeypatch.setattr(fast_ik,'FastPlanningKinematics',Kinematics)
        policy.backend=SimpleNamespace(get_base_pose_world=lambda:(origin,module.tc.to_wxyz(rotation.as_quat()),.6))
        policy.tools={'get_current_eef_pose':lambda **kw:(origin+rotation.apply([.46,-.26,.80]),canonical),
                      'get_current_joint_positions':lambda:full.copy(),
                      'navigate_relative':lambda **kw:retreats.append(kw)or dict(success=True)}
        policy.payload_contact=lambda _:True;policy.event=lambda *a,**kw:None
        policy.move_tcp=lambda point,arm,**kw:moves.append((point,arm,kw))or True
        assert policy.compact_payload_without_rotation('potato') is feasible
        assert retreats==[dict(forward_m=-.15)]
        assert len(moves)==int(feasible)
        if feasible:
            np.testing.assert_allclose(moves[0][0],origin+rotation.apply([.30,-.35,.80]))
            assert moves[0][2]==dict(step=.015,payload='potato')
        np.testing.assert_array_equal(policy.held['potato']['carrier_orientation_in_base_xyzw'],canonical)


def test_two_can_schedule_delivers_first_payload_before_visiting_second_pickup():
    stages={'nav_a':dict(kind='navigate',object='fanta'),
            'nav_b':dict(kind='navigate',object='redbull'),
            'grasp_a':dict(kind='grasp',object='fanta',after=['nav_a']),
            'grasp_b':dict(kind='grasp',object='redbull',after=['nav_b']),
            'trash_a':dict(kind='navigate',object='trashcan',after=['grasp_a']),
            'trash_b':dict(kind='navigate',object='trashcan',after=['grasp_b']),
            'place_a':dict(kind='place',object='fanta',target='trashcan',after=['trash_a']),
            'place_b':dict(kind='place',object='redbull',target='trashcan',after=['trash_b'])}
    policy=object.__new__(module.ComboPolicy);policy.held={};executed=[];done={n:False for n in stages}
    policy.task=SimpleNamespace(TASK_KEY='Task_34_fenda_redbull_trashcan',STAGES=stages,
        TARGETS={'trashcan':'/root/bin'},REFERENCES={'initial_centers':{'fanta':[0.,0.,0.],'redbull':[0.,0.,0.]}})
    policy.backend=SimpleNamespace(env=SimpleNamespace(cfg=SimpleNamespace(episode_length_s=600.)),_settle_robot=lambda _:None)
    policy.tools={'move_lift':lambda _:True};policy.prepare=lambda:None;policy.audit_trashcan=lambda:None
    policy.event=lambda *a,**kw:None;policy.geometry=lambda _:dict(position=np.zeros(3))
    policy.recover_tray_payloads=lambda _:False;policy.status=lambda:(done.copy(),all(done.values()))
    def execute(name,spec):
        executed.append(name);done[name]=True
        if spec['kind']=='grasp':policy.held[spec['object']]={'arm':0}
        if spec['kind']=='place':policy.held.pop(spec['object'])
        return True
    policy.navigate_stage=policy.grasp_stage=policy.place_stage=execute
    assert policy.run()
    assert executed==['nav_a','grasp_a','trash_a','place_a','nav_b','grasp_b','trash_b','place_b']


def test_apple_rest_rotation_does_not_execute_a_partial_unreachable_path(monkeypatch):
    policy=object.__new__(module.ComboPolicy);policy.held={'apple':dict(arm=0)}
    policy.payload_contact=lambda _:True;policy.event=lambda *a,**kw:None
    policy.geometry=lambda _:dict(root=np.array([.5,.2,1.]),quaternion_wxyz=np.array([1.,0.,0.,0.]))
    policy.backend=SimpleNamespace(get_base_pose_world=lambda:(np.zeros(3),np.array([1.,0.,0.,0.]),0.))
    q=np.zeros(20);q[3]=.46;moves=[]
    policy.tools={'get_current_eef_pose':lambda **kw:(np.array([.5,.2,1.]),np.array([0.,0.,0.,1.])),
                  'get_current_joint_positions':lambda:q.copy(),
                  'move_to_joint_positions':lambda *a,**kw:moves.append(a)}
    probes=[]
    class Kinematics:
        def solve(self,arm,target,previous,height,**kw):
            probes.append(target)
            # Every candidate has a feasible first step and unreachable second.
            if len(probes)%2==0:raise RuntimeError('Second waypoint unreachable')
            return previous.copy()
    monkeypatch.setattr(fast_ik,'FastPlanningKinematics',Kinematics)
    assert not policy.orient_apple_for_rest('apple')
    assert len(probes)==20 and not moves
    assert not policy.held['apple'].get('apple_rest_oriented')


def test_closed_source_guard_stops_at_original_radius_and_checks_carrier():
    for retains in (True,False):
        policy=object.__new__(module.ComboPolicy);policy.held={'snack':dict(arm=0)}
        anchor={'corners':'original frozen corners','quaternion':'original frozen quaternion'}
        policy.task=SimpleNamespace(STAGES={'visit':dict(object='source_drawer',anchor='initial')},
            REFERENCES={'navigation_anchors':{'source_drawer':anchor}})
        base=np.array([4.28,-.25,.23]);calls=[]
        def near(target,**kw):
            assert target=='source_drawer' and kw['anchor']is anchor
            return bool(base[0]>=4.33)
        def move(**kw):
            calls.append(kw);base[:2]+=[kw['forward_m'],kw['lateral_m']];return dict(success=True)
        policy.near=near;policy.geometry=lambda _:dict(position=np.array([5.,-.25,.8]))
        policy.payload_contact=lambda _:retains or not calls
        policy.tools={'get_robot_position':lambda:(base.copy(),None,0.),'navigate_relative':move}
        policy.backend=SimpleNamespace(navigation_pose_is_free=lambda *a,**kw:True)
        policy.event=lambda *a,**kw:None
        assert policy.redock_closed_source_guard('close_source',{'near':'visit'})is retains
        assert len(calls)==(2 if retains else 1)
        assert all(set(c)=={'forward_m','lateral_m'}and abs(c['forward_m']-.025)<1e-9 for c in calls)


def test_box_retreat_uses_a_free_outward_direction_and_stops_on_contact_loss():
    for retains in (True,False):
        policy=object.__new__(module.ComboPolicy);policy.held={'biscuit':dict(arm=1)}
        base=np.array([5.67,-5.65,.23]);commands=[];probes=[]
        policy.geometry=lambda _:dict(position=np.array([5.34,-6.10,1.19]))
        policy.payload_contact=lambda _:retains or not commands
        policy.tools={'get_robot_position':lambda:(base.copy(),None,2.4777),
            'navigate_relative':lambda **kw:commands.append(kw)or dict(success=True)}
        def free(goal,**kw):
            assert kw==dict(footprint_scope='body');probes.append(goal)
            return goal[0]<5.72
        policy.backend=SimpleNamespace(navigation_pose_is_free=free)
        policy.event=lambda *a,**kw:None
        assert policy.alternate_box_source_retreat('biscuit')is retains
        assert len(probes)==2 and len(commands)==1
        command=commands[0]
        assert set(command)=={'forward_m','lateral_m'}
        f=np.array([np.cos(2.4777),np.sin(2.4777)]);left=np.array([-f[1],f[0]])
        delta=command['forward_m']*f+command['lateral_m']*left
        assert delta[1]>.17 and np.linalg.norm(delta)<.181


def test_thin_box_pickup_reaches_its_specialist_even_if_generic_dock_fails(monkeypatch):
    policy=object.__new__(module.ComboPolicy);policy.held={};calls=[]
    stages={'grasp':dict(kind='grasp',object='biscuit'),
            'place':dict(kind='place',object='biscuit',target='tray',mode='tray')}
    policy.task=SimpleNamespace(TASK_KEY='Task_31_biscuit_table',STAGES=stages,
                               MOVABLE={'biscuit':'/box'},TARGETS={'tray':'/tray'})
    policy.prepare=lambda **kw:None;policy.tools={'move_lift':lambda _:True}
    policy.geometry=lambda _:dict(corners=np.array([[0.,0.,1.],[1.,1.,1.1]]),position=np.array([.5,.5,1.05]))
    policy.motion_policy=lambda *a,**kw:None
    policy.navigate=lambda *a,**kw:calls.append('generic_dock')or False
    policy.mesh_box_grasp_frame=lambda _: (np.zeros(3),np.array([0.,1.,0.]),np.array([1.,0.,0.]),.035)
    monkeypatch.setattr(module.tc,'geometry_of',lambda _:dict(points=np.zeros((8,3))))
    policy.dock_box_grasp=lambda *a:calls.append('checked_box_dock')or False
    assert not policy.grasp_stage('grasp',stages['grasp'])
    assert calls==['checked_box_dock']


def test_receiver_insertion_rejects_loose_ik_and_docks_with_fixture_contact(monkeypatch):
    policy=object.__new__(module.ComboPolicy)
    policy.task=SimpleNamespace(TASK_KEY='Task_26_door_bbottle')
    policy.held={'drink':dict(arm=0,carrier_orientation_in_base_xyzw=[0.,0.,0.,1.])}
    policy.receiver_door_hold=dict(arm=1,object='door')
    base=np.zeros(3);commands=[];solves=[];full=np.zeros(20);full[3]=.30
    class Kinematics:
        def solve(self,arm,target,initial,height,**kw):
            solves.append((arm,kw['position_tolerance']))
            if arm==0 and base[0]<.02:raise RuntimeError('Final insertion outside strict2mm workspace')
            return initial.copy()
    monkeypatch.setattr(fast_ik,'FastPlanningKinematics',Kinematics)
    def navigate(**kw):
        commands.append(kw);base[:2]+=[kw['forward_m'],kw['lateral_m']];return dict(success=True)
    policy.backend=SimpleNamespace(get_base_pose_world=lambda:(base.copy(),[1.,0.,0.,0.],0.),
        navigation_pose_is_free=lambda *a,**kw:True)
    policy.tools={'get_current_eef_pose':lambda **kw:(np.array([.5,0.,1.]),[0.,0.,0.,1.]),
                  'get_current_joint_positions':lambda:full.copy(),
                  'get_robot_position':lambda:(base.copy(),None,0.),'navigate_relative':navigate,
                  'solve_ik':lambda *a,**kw:np.zeros(20)}
    policy.geometry=lambda _:dict(position=np.array([.5,0.,1.]))
    policy.receiver_support_pose=lambda:(np.array([.3,-.25,1.]),[0.,0.,0.,1.])
    policy.payload_contact=lambda _:True;policy.contact_on=lambda *a,**kw:True
    policy.precise_hand_pose=lambda *a,**kw:True;policy.event=lambda *a,**kw:None
    assert policy.redock_for_insertion('drink',np.array([.8,0.,1.]))
    assert len(commands)==1 and solves==[(0,.002),(1,.003),(0,.002)]


def test_side_regrasp_keeps_jaws_horizontal_after_resting_turn():
    rest=module.Rotation.from_euler('xyz',[-97.1735350973,-7.8761127721,0.],degrees=True)
    for angles in ((-7.,-12.,-30.),(18.,14.,70.),(-15.,8.,150.)):
        body=module.Rotation.from_euler('xyz',angles,degrees=True)
        hand=module.apple_regrasp.side_frame(body)
        assert hand is not None
        desired=module.Rotation.from_euler('z',angles[2],degrees=True)*rest
        final=desired*body.inv()*hand
        np.testing.assert_allclose(final.apply([1.,0.,0.]),[0.,0.,-1.],atol=1e-10)
        assert abs(final.apply([0.,1.,0.])[2])<1e-10
        assert abs(hand.apply([0.,1.,0.])[2])<1e-10


def test_apple_regrasp_retries_do_not_manufacture_a_native_placement(monkeypatch):
    policy=object.__new__(module.ComboPolicy);policy.held={};policy._apple_regrasp_pending=True
    policy.task=SimpleNamespace(TASK_KEY='Task_25_drawer_apple_basket',
        STAGES={'place_apple':dict(kind='place',object='apple')})
    native_done={'place_apple':False};policy.done=lambda name:native_done[name]
    policy.event=lambda *a,**kw:None;attempts=[];failures={'place_apple':1}
    def grasp(p):
        attempts.append(True)
        if len(attempts)==1:return False
        p.held['apple']=dict(arm=0,apple_rest_grasp=True)
        return True
    monkeypatch.setattr(module.apple_regrasp,'regrasp',grasp)
    assert policy.recover_tray_payloads(failures)
    assert not policy.held and failures['place_apple']==1
    assert policy.recover_tray_payloads(failures)
    assert policy.held['apple']['apple_rest_grasp'] and failures['place_apple']==0
    assert native_done=={'place_apple':False}
    assert not policy._apple_regrasp_pending
    assert not policy.recover_tray_payloads(failures)


def test_closed_source_unhook_retracts_free_hand_and_stops_on_carrier_loss():
    for retains in (True,False):
        policy=object.__new__(module.ComboPolicy);policy.held={'snack':dict(arm=0)}
        policy.task=SimpleNamespace(TASK_KEY='Task_32_drawer_snack_drawer',
            STAGES={'close_source':dict(kind='close',object='source_drawer')})
        policy.motion_goal_done=lambda _:True;policy.event=lambda *a,**kw:None
        start=np.array([4.946,-.445,.828]);actual=start.copy();moves=[]
        policy.tools={'get_current_eef_pose':lambda **kw:(actual.copy(),[0.,0.,0.,1.]),
                      'open_gripper':lambda **kw:None}
        def retreat(point,q,arm):
            assert arm==1;moves.append(point.copy());actual[:]=point;return True
        policy.precise_open_hand_pose=retreat
        policy.payload_contact=lambda _:retains or not moves
        assert policy.unhook_closed_source(1)is retains
        assert len(moves)==(7 if retains else 1)
        if retains:np.testing.assert_allclose(actual,start+[-.14,0.,0.])


def test_apple_regrasp_rebinds_geometry_after_a_drawer_operation(monkeypatch):
    import torch
    policy=object.__new__(module.ComboPolicy);policy.held={};context={'object':'drawer'}
    policy.task=SimpleNamespace(STAGES={'place_apple':dict(kind='place',object='apple')},
                               MOVABLE={'apple':'/apple'},TARGETS={'plate':'/plate'})
    policy.contact_on=lambda *a,**kw:False;policy.prepare=lambda:None;policy.event=lambda *a,**kw:None
    def bind(number,movable,targets,stage):
        assert number==1 and movable=={'apple':'/apple'}and stage=='place_apple'
        context['object']='apple'
    policy.motion_policy=bind
    policy.geometry=lambda _:dict(corners=np.zeros((8,3)),root=np.zeros(3))
    policy.world=SimpleNamespace(get_pose=lambda *a,**kw:(torch.zeros(3),torch.tensor([1.,0.,0.,0.])))
    def points(name):
        assert name=='apple' and context['object']=='apple'
        return dict(points=np.zeros((8,3)))
    monkeypatch.setattr(module.tc,'geometry_of',points)
    policy.mesh_box_grasp_frame=lambda _: (np.array([0.,0.,.75]),None,None,None)
    policy.backend=SimpleNamespace(get_base_pose_world=lambda:(np.array([0.,0.,.234]),None,None))
    policy.navigate=lambda *a,**kw:False
    assert not module.apple_regrasp.regrasp(policy)


def test_box_dock_rejects_a_candidate_that_only_passes_looser_than_execution(monkeypatch):
    policy=object.__new__(module.ComboPolicy);context={'bad_dock':True};checked=[]
    class Kinematics:
        def solve(self,arm,target,initial,height,**kw):
            if context['bad_dock']and kw['position_tolerance']<.0024:
                raise RuntimeError('Minimum pose residual2.4mm')
            return np.asarray(initial).copy()
    monkeypatch.setattr(fast_ik,'FastPlanningKinematics',Kinematics)
    points=np.array([[5.3,-6.2,1.04],[5.5,-6.1,1.14]])
    monkeypatch.setattr(module.tc,'geometry_of',lambda _:dict(points=points))
    policy.mesh_box_grasp_frame=lambda _: (np.array([5.4,-6.15,1.09]),np.array([0.,1.,0.]),np.array([1.,0.,0.]),.035)
    good=[4.8,-5.5,-.7]
    policy.backend=SimpleNamespace(get_base_pose_world=lambda:(np.array([*good[:2],.234]),None,None))
    policy.tools={'get_robot_position':lambda:(np.array([*good[:2],.234]),None,good[2])}
    def navigate(*a,**kw):
        checked.append(not kw['pose_filter']([4.9,-5.5,0.]))
        context['bad_dock']=False
        assert kw['pose_filter'](good)
        return True
    policy.navigate=navigate;policy.refine_body_dock=lambda _:True;policy.event=lambda *a,**kw:None
    assert policy.dock_box_grasp('biscuit',np.array([1.,0.,0.]))
    assert checked==[True]


def test_all_proxy_faces_make_final_approach_vertical_and_jaw_axis_horizontal():
    for angles in ((-7.,-12.,-30.),(18.,14.,70.)):
        body=module.Rotation.from_euler('xyz',angles,degrees=True)
        for normal in module.apple_regrasp.REST_NORMALS_BODY:
            hand=module.apple_regrasp.side_frame(body,normal)
            assert hand is not None
            desired=module.apple_regrasp.rest_orientation(body,normal)
            np.testing.assert_allclose(desired.apply(normal),[0.,0.,-1.],atol=1e-10)
            final=desired*body.inv()*hand
            np.testing.assert_allclose(final.apply([1.,0.,0.]),[0.,0.,-1.],atol=1e-10)
            assert abs(final.apply([0.,1.,0.])[2])<1e-10


def test_rim_clearance_tilt_keeps_the_final_palm_above_the_apple():
    for angles in ((-7.,-12.,-30.),(18.,14.,70.)):
        body=module.Rotation.from_euler('xyz',angles,degrees=True)
        for normal in module.apple_regrasp.REST_NORMALS_BODY:
            hand=module.apple_regrasp.side_frame(body,normal,downward_tilt_degrees=15.)
            assert hand is not None
            assert hand.apply([1.,0.,0.])[2]<=-np.sin(np.deg2rad(15.))+1e-10
            final=module.apple_regrasp.rest_orientation(body,normal)*body.inv()*hand
            assert final.apply([1.,0.,0.])[2]<-.5
            assert abs(final.apply([0.,1.,0.])[2])<1e-10


def test_failed_closed_retraction_does_not_start_the_apple_turn():
    policy=object.__new__(module.ComboPolicy)
    shift=np.array([-.08,0.,0.]);calls=[]
    policy.held={'apple':dict(arm=0,apple_rest_grasp=True,apple_pre_turn_shift_world=shift)}
    policy.tools={'get_current_eef_pose':lambda **kw:(np.array([5.,-1.,.9]),[0.,0.,0.,1.])}
    policy.payload_contact=lambda _:not calls
    policy.move_tcp=lambda point,arm,**kw:calls.append((point.copy(),kw))or False
    policy.event=lambda *a,**kw:None
    assert not policy.orient_apple_for_rest('apple')
    assert len(calls)==1 and calls[0][1]['payload']=='apple'
    np.testing.assert_allclose(calls[0][0],[4.92,-1.,.9])
    assert not policy.held['apple'].get('apple_rest_oriented')


def test_box_grasp_uses_the_reached_pose_when_a_dock_grid_would_fail(monkeypatch):
    policy=object.__new__(module.ComboPolicy)
    class Kinematics:
        def solve(self,arm,target,initial,height,**kw):return np.asarray(initial).copy()
    monkeypatch.setattr(fast_ik,'FastPlanningKinematics',Kinematics)
    points=np.array([[5.3,-6.2,1.04],[5.5,-6.1,1.14]])
    monkeypatch.setattr(module.tc,'geometry_of',lambda _:dict(points=points))
    policy.mesh_box_grasp_frame=lambda _: (np.array([5.4,-6.15,1.09]),np.array([0.,1.,0.]),np.array([1.,0.,0.]),.035)
    base=np.array([5.,-5.6,.234])
    policy.backend=SimpleNamespace(get_base_pose_world=lambda:(base.copy(),None,None))
    policy.tools={'get_robot_position':lambda:(base.copy(),None,-1.2)}
    def grid(*a,**kw):raise AssertionError('A reachable existing pose must not depend on a new body route')
    policy.navigate=grid;policy.event=lambda *a,**kw:None
    assert policy.dock_box_grasp('biscuit',np.array([1.,0.,0.]))
    assert policy._box_dock['goal']==[5.,-5.6,-1.2]
    first=(policy._box_dock['arm'],policy._box_dock['candidate'])
    # A physical failure of one wrist pose does not invalidate other checked
    # wrist poses at this already reached body position.
    assert policy.dock_box_grasp('biscuit',np.array([1.,0.,0.]))
    assert (policy._box_dock['arm'],policy._box_dock['candidate'])!=first
    assert policy._box_dock['goal']==[5.,-5.6,-1.2]


def test_top_drawer_release_centers_the_actual_mesh_and_blocks_a_hooked_lift(monkeypatch):
    policy=object.__new__(module.ComboPolicy)
    policy.task=SimpleNamespace(TASK_KEY='Task_32_drawer_snack_drawer',MOVABLE={'snack':'/root/exact_cup'})
    policy.contact_on=lambda *a:True
    policy.tools={'get_current_eef_pose':lambda **kw:(np.array([1.,2.,.43]),[0.,0.,0.,1.])}
    policy.geometry=lambda _:dict(position=np.array([1.,2.09,.43]))
    points=np.array([[.97,1.99,.40],[1.03,2.05,.46]])
    def triangles(path,state):
        assert path=='/root/exact_cup'
        return path,np.array([[points[0],points[1],points[0]]])
    monkeypatch.setattr(module,'live_triangles',triangles)
    def stale_alias(_):raise AssertionError('The previous drawer adapter aliases this name to the wrong body')
    monkeypatch.setattr(module.tc,'geometry_of',stale_alias)
    moves=[];events=[]
    policy.move_tcp=lambda point,*a,**kw:moves.append(point.copy())or True
    policy.backend=SimpleNamespace(_settle_robot=lambda _:None)
    policy.event=lambda label,**kw:events.append((label,kw))
    assert not policy.clear_released_fingers('snack','target_drawer',0)
    assert len(moves)==1
    np.testing.assert_allclose(moves[0],[1.,2.02,.43])
    assert events[-1][1]['upward_withdrawal_blocked']


def test_frontal_box_pinch_fits_only_the_exposed_part_between_the_real_pads():
    points=np.array([[x,y,z]for x in (-.115,.115)for y in (-.0174,.0174)for z in (-.05,.05)])
    points=module.Rotation.from_euler('z',43,degrees=True).apply(points)+[5.,-6.,1.08]
    pres,grasps,details=module.ComboPolicy.frontal_box_grasp_poses(points,0.)
    assert details['full_transverse_box_extent_m']>.18
    assert details['clipped_footprint_width_m']<.078
    assert details['minimum_planned_jaw_clearance_m']>=.005
    assert len(pres)==len(grasps)==6
    from scipy.spatial import ConvexHull
    hull=ConvexHull(points[:,:2]);point=grasps[0][0]
    assert np.all(hull.equations[:,:2]@point[:2]+hull.equations[:,2]<=1e-9)
    assert abs(point[0]-points[:,0].min()-details['front_inset_m'])<1e-9
    for pre,(point,q)in zip(pres,grasps):
        approach=module.Rotation.from_quat(module.tc.to_xyzw(q)).apply([1.,0.,0.])
        np.testing.assert_allclose(pre[0],point-.10*approach)


def test_frontal_box_pinch_rejects_a_broad_face_that_cannot_fit_the_opening():
    points=np.array([[x,y,z]for x in (-.115,.115)for y in (-.0174,.0174)for z in (-.05,.05)])
    points=module.Rotation.from_euler('z',90,degrees=True).apply(points)
    assert module.ComboPolicy.frontal_box_grasp_poses(points,0.)is None


def test_box_front_grasp_aligns_a_shoulder_before_trying_the_aligned_grasp(monkeypatch):
    policy=object.__new__(module.ComboPolicy);base=np.array([0.,0.,.234]);moves=[]
    class Kinematics:
        def solve(self,arm,target,initial,height,**kw):
            # An oblique wrist would work here, but the intended front wrist
            # needs the left shoulder under it before extending the arm.
            if np.allclose(target[:3,:3],np.eye(3))and abs(target[1,3]-.22)>.002:
                raise RuntimeError('Front wrist misses the shoulder workspace')
            return np.asarray(initial).copy()
    monkeypatch.setattr(fast_ik,'FastPlanningKinematics',Kinematics)
    points=np.array([[.5,-.05,1.03],[.6,.05,1.13]])
    monkeypatch.setattr(module.tc,'geometry_of',lambda _:dict(points=points))
    policy.mesh_box_grasp_frame=lambda _: (np.array([.56,0.,1.08]),np.array([0.,1.,0.]),np.array([1.,0.,0.]),.035)
    grasp=(np.array([.56,0.,1.08]),np.array([1.,0.,0.,0.]))
    policy.frontal_box_grasp_poses=lambda *a:([grasp],[grasp],{})
    policy.backend=SimpleNamespace(get_base_pose_world=lambda:(base.copy(),None,None))
    policy.tools={'get_robot_position':lambda:(base.copy(),None,0.)}
    policy.refine_body_dock=lambda _:True;policy.event=lambda *a,**kw:None
    def navigate(*a,**kw):
        assert kw['shoulder_arm']==0 and kw['approach_heading']==0.
        goal=[0.,-.22,0.];assert kw['pose_filter'](goal)
        base[:2]=goal[:2];moves.append(goal);return True
    policy.navigate=navigate
    assert policy.dock_box_grasp('biscuit',np.array([1.,0.,0.]))
    assert len(moves)==1 and policy._box_dock['grasp_family']=='frontal'


def test_top_entry_footprint_includes_the_offset_open_gripper():
    center=np.array([1.,2.,.7])
    source=dict(position=center,corners=center+np.array([[x,y,z]for x in(-.03,.03)for y in(-.03,.03)for z in(-.05,.05)]))
    half=module.ComboPolicy.top_entry_clearance_half(source,center+[.02,.01,0.],[0.,0.,0.,1.])
    assert half[0]>=.067-1e-10 and half[1]>=.102-1e-10


def test_top_drawer_rejects_a_center_clear_drop_if_the_fingers_cross_the_roof(monkeypatch):
    def corners(lo,hi):return np.array([[x,y,z]for x in(lo[0],hi[0])for y in(lo[1],hi[1])for z in(lo[2],hi[2])])
    lo=np.array([-.69,-.294,.247]);hi=np.array([-.22,.081,.355]);events=[]
    class Query:
        def raycast_closest(self,origin,direction,length):
            x,y,z=origin
            if not(lo[0]<=x<=hi[0]and lo[1]<=y<=hi[1]):return dict(hit=False)
            floor=.369 if y<-.23 else .262
            return dict(hit=True,position=[x,y,floor],normal=[0.,0.,1.],collision='roof'if floor>.3 else'drawer_floor')
    monkeypatch.setitem(sys.modules,'carb',SimpleNamespace(Float3=lambda *v:v))
    monkeypatch.setitem(sys.modules,'omni.physx',SimpleNamespace(get_physx_scene_query_interface=lambda:Query()))
    policy=object.__new__(module.ComboPolicy);policy.task=SimpleNamespace(TASK_KEY='Task_32_drawer_snack_drawer')
    policy.held={'snack':dict(arm=0)};center=np.array([.2,-.3,.72]);tcp=center+[0.,0.,.02]
    source=dict(position=center,corners=corners(center-.05,center+.05))
    receiver=dict(position=(lo+hi)*.5,corners=corners(lo,hi))
    policy.geometry=lambda name:source if name=='snack'else receiver
    policy.tools={'get_current_eef_pose':lambda **kw:(tcp.copy(),[0.,0.,0.,1.]),
                  'get_robot_position':lambda:(np.array([.2,-.3,.234]),None,3.)}
    policy.receiver_inward=lambda _:None;policy.event=lambda name,**kw:events.append((name,kw))
    point=policy.placement_target('snack','target_drawer','inside')
    assert point is not None
    half=policy.top_entry_clearance_half(source,tcp,[0.,0.,0.,1.])
    assert point[1]-half[1]>=-.23
    assert np.all(point[:2]-half>=lo[:2])and np.all(point[:2]+half<=hi[:2])
    assert abs(point[2]-(hi[2]+.05+.025))<1e-9
    audit=next(kw for name,kw in events if name=='top_entry_opening_audit')
    assert audit['rays_per_candidate']==9 and audit['supported_candidates']>0


def test_top_drawer_receiver_visit_aligns_the_loaded_shoulder():
    policy=object.__new__(module.ComboPolicy);calls=[]
    policy.task=SimpleNamespace(TASK_KEY='Task_32_drawer_snack_drawer',
        STAGES={'place':dict(kind='place',object='snack',target='target_drawer',mode='inside')})
    policy.held={'snack':dict(arm=0,source_cleared=True)}
    policy.prepare_delivery=lambda *a:True
    policy.navigate=lambda *a,**kw:calls.append(kw)or True
    policy.backend=SimpleNamespace(_settle_robot=lambda _:None);policy.done=lambda _:True
    assert policy.navigate_stage('visit',dict(object='target_drawer'))
    assert calls[0]['shoulder_arm']==0
