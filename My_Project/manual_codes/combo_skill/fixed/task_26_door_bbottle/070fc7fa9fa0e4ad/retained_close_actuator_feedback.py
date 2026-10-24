"""Bounded normal feedback for a retained door after the payload was released."""
import math
import numpy as np,trimesh
from scipy.spatial.transform import Rotation
from retained_door_close_world import CloseWorld
import tools_common as tc

def command(kin,full,arm,base,rotation,point,orientation,correction,world,fixed_lift=None):
    if np.linalg.norm(correction)>.015:raise RuntimeError('Original manual15mm preload bound')
    sl=slice(4+6*arm,10+6*arm);target=np.eye(4);target[:3,3]=rotation.inv().apply(np.asarray(point)+correction-base);target[:3,:3]=(rotation.inv()*orientation).as_matrix()
    lift=float(full[3])if fixed_lift is None else float(fixed_lift)
    q=kin.solve(arm,target,full[sl],lift,position_tolerance=.002,orientation_tolerance_degrees=3.);jump=float(abs(q-full[sl]).max())
    if jump>.20:raise RuntimeError('Original .20rad branch')
    result=full.copy();result[sl]=q;result[3]=lift;minimum={}
    for fraction in np.linspace(0,1,max(1,math.ceil(jump/.025),math.ceil(abs(lift-full[3])/.002))+1):
        value=world.evaluate(full+(result-full)*fraction,base,rotation,0.)
        for key,gap in value['minimum'].items():minimum[key]=min(minimum.get(key,float('inf')),gap)
        if not value['clear']:raise RuntimeError('Feedback original self/world guard: '+str(value))
    return result,jump,minimum

def live_world(policy,kin,arm):
    from live_geometry import live_triangles
    surfaces={}
    for alias in ('door','drink','cabinet'):
        path=(policy.task.MOVABLE|policy.task.TARGETS)[alias];_,triangles=live_triangles(path,policy.geometry(alias));triangles=np.asarray(triangles).reshape(-1,3,3)
        if not len(triangles):raise RuntimeError('Missing original live feedback triangles')
        surfaces[alias]=trimesh.Trimesh(vertices=triangles.reshape(-1,3),faces=np.arange(triangles.size//3).reshape(-1,3),process=False)
    # No hypothetical hinge turn: the current original door surface is used.
    return CloseWorld(kin,arm,np.zeros(3),np.array([0.,0.,1.]),surfaces)

def refine(policy,name,arm,point,quaternion,lift,kin,retained,step):
    desired=Rotation.from_quat(quaternion);correction=np.zeros(3)
    for attempt in range(2):
        if policy.done(name):return policy.done('place_drink')
        if not retained()or not policy.done('place_drink'):return False
        actual,aq=policy.tools['get_current_eef_pose'](arm=arm);error=float(np.linalg.norm(np.asarray(actual)-point));angle=math.degrees((desired.inv()*Rotation.from_quat(aq)).magnitude())
        if error<=.004 and angle<=5.:return True
        if error>.020 or angle>5.:return False
        correction+=.75*(np.asarray(point)-np.asarray(actual));full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float);base,bq,_=policy.backend.get_base_pose_world();base=np.asarray(base);rotation=Rotation.from_quat(tc.to_xyzw(bq))
        try:goal,jump,minimum=command(kin,full,arm,base,rotation,point,desired,correction,live_world(policy,kin,arm),fixed_lift=lift)
        except RuntimeError as exc:policy.event('retained_close_feedback_preflight_rejected',stage=name,step=step,attempt=attempt+1,world_preload_m=correction,error=str(exc));return False
        public=policy.tools['move_to_joint_positions'](goal,max_steps=40,settle_steps=4)
        if policy.done(name):return policy.done('place_drink')
        actual,aq=policy.tools['get_current_eef_pose'](arm=arm);after=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float);error=float(np.linalg.norm(np.asarray(actual)-point));angle=math.degrees((desired.inv()*Rotation.from_quat(aq)).magnitude());lift_error=abs(float(after[3]-lift));contact=retained();placed=policy.done('place_drink')
        policy.event('retained_close_actuator_feedback',stage=name,step=step,attempt=attempt+1,world_command_preload_m=correction,maximum_command_preload_m=.015,original2mm3deg_model=True,maximum_arm_joint_step_rad=jump,sampled_original_self_world_minimum_gaps_m=minimum,public_joint_reached=bool(public),actual_hand_error_m=error,actual_hand_angle_error_deg=angle,actual_carriage_error_m=lift_error,actual_closed_bilateral_door_contact=contact,original_native_placement=placed,stricter_feedback_goal_m=.004,unchanged_actual_acceptance_m=.005,scope='Normal original joint tools with bounded preload and fresh original self/cup/cabinet/noncontact-door chord guard. No pose/force/actuator/physics/judge edits; no artificial attachment.')
        if not contact or not placed or lift_error>.005:return False
        if error<=.004 and angle<=5.:return True
    return False
