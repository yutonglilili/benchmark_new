"""Ordinary body translation and strict joint feedback close a retained door."""
import math
import numpy as np,trimesh
from scipy.spatial.transform import Rotation
from held_path_weighted_continuity_ik import WeightedContinuityKinematics
from retained_door_close_world import CloseWorld
import tools_common as tc

def build(kin,full,arm,base,rotation,hand,hand_rotation,anchor,axis,delta,body_free,surfaces):
    sl=slice(4+6*arm,10+6*arm);base=np.asarray(base);full=np.asarray(full)
    yaw=math.atan2(rotation.as_matrix()[1,0],rotation.as_matrix()[0,0]);world=CloseWorld(kin,arm,anchor,axis,surfaces);attempts=[]
    # These are common ordinary body motions, never benchmark-seed poses.
    for forward,lateral,degrees in ((.10,.25,0.),(.05,.25,0.),(.15,.25,0.),(.10,.20,0.),(.10,.30,0.),(.10,.25,-15.),(.10,.15,-30.)):
        shift=rotation.apply([forward,lateral,0.]);previous=full.copy();previous_angle=0.;rows=[];minimum={};error=None
        count=max(1,math.ceil(abs(math.degrees(delta))/.5))
        for fraction in np.linspace(1/count,1.,count):
            point_body=base+fraction*shift;br=Rotation.from_euler('z',degrees*fraction,degrees=True)*rotation
            if not body_free([*point_body[:2],yaw+math.radians(degrees*fraction)]):error='Original body7check';break
            value=world.evaluate(previous,point_body,br,previous_angle)
            if not value['clear']:error='Body-first '+str(value);break
            turn=Rotation.from_rotvec(axis*delta*fraction);point=anchor+turn.apply(hand-anchor);orientation=turn*hand_rotation;target=np.eye(4);target[:3,3]=br.inv().apply(point-point_body);target[:3,:3]=(br.inv()*orientation).as_matrix()
            try:q=kin.solve(arm,target,previous[sl],float(full[3]),position_tolerance=.002,orientation_tolerance_degrees=3.)
            except RuntimeError as exc:error=str(exc);break
            jump=float(abs(q-previous[sl]).max())
            if jump>.20:error='Original.20rad branch';break
            command=full.copy();command[sl]=q;angle=delta*fraction
            for f in np.linspace(0,1,max(1,math.ceil(jump/.04))+1):
                value=world.evaluate(previous+(command-previous)*f,point_body,br,previous_angle+(angle-previous_angle)*f)
                for name,gap in value['minimum'].items():minimum[name]=min(minimum.get(name,float('inf')),gap)
                if not value['clear']:error='Joint-chord '+str(value);break
            if error:break
            rows.append(dict(command=command,base_world=point_body,body_relative_yaw_rad=math.radians(degrees*fraction),point=point,quaternion=orientation.as_quat(),closing_angle_rad=angle,joint_step_rad=jump));previous=command;previous_angle=angle
        if error:attempts.append(dict(forward_m=forward,lateral_m=lateral,yaw_deg=degrees,error=error,completed=len(rows)));continue
        # Retain the dense path. Its <=0.5deg hinge/body increments minimize
        # temporary handle displacement while ordinary base feedback settles.
        return dict(rows=rows,forward_m=forward,lateral_m=lateral,yaw_deg=degrees,minimum=minimum,attempts=attempts,world=world)
    raise RuntimeError('No whole retained close pose/self/world/body path: '+str(attempts))

def close(policy,name,spec):
    hold=getattr(policy,'receiver_door_hold',None)
    if not hold or policy.held or not policy.done('place_drink'):return False
    arm=hold['arm'];door=hold['object']
    def retained():
        snapshot=policy.backend.get_gripper_diagnostic_snapshot(arm)
        return bool(snapshot['gripper_closed_command']and door in snapshot['bilateral_contact_objects'])
    if not retained():return False
    from pxr import Usd,UsdGeom
    from robolab.tasks.single_skill_tasks import _usd_joint
    from live_geometry import live_triangles
    full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float);base,bq,yaw=policy.backend.get_base_pose_world();base=np.asarray(base);rotation=Rotation.from_quat(tc.to_xyzw(bq));hand,hq=policy.tools['get_current_eef_pose'](arm=arm);hand=np.asarray(hand);hand_rotation=Rotation.from_quat(hq)
    fixed=spec['fixed'];cabinet=policy.geometry(fixed);geometry=policy.geometry(door);reference=policy.task.REFERENCES[door]
    closed=Rotation.from_quat(tc.to_xyzw(cabinet['quaternion_wxyz']))*Rotation.from_quat(tc.to_xyzw(reference['closed_quaternion']))
    stage=Usd.Stage.Open(policy.task.SCENE_PATH);path=policy.task.JOINTS[door][1];joint=stage.GetPrimAtPath(path);fixed_prim=stage.GetPrimAtPath(joint.GetRelationship('physics:body0').GetTargets()[0]);anchor=np.asarray(_usd_joint._joint_anchor_world(joint,fixed_prim));axis=np.asarray(_usd_joint._joint_axis_world(stage,joint))
    authored=np.asarray(UsdGeom.XformCache().GetLocalToWorldTransform(stage.GetPrimAtPath(policy.task.TARGETS[fixed]))).T;rigid=authored.copy();rigid[:3,:3]/=np.linalg.norm(rigid[:3,:3],axis=0);actual=np.eye(4);actual[:3,:3]=Rotation.from_quat(tc.to_xyzw(cabinet['quaternion_wxyz'])).as_matrix();actual[:3,3]=cabinet['root'];correction=actual@np.linalg.inv(rigid);anchor=correction[:3,:3]@anchor+correction[:3,3];axis=correction[:3,:3]@axis;axis/=np.linalg.norm(axis)
    delta=float((closed*Rotation.from_quat(tc.to_xyzw(geometry['quaternion_wxyz'])).inv()).as_rotvec()@axis)
    if policy.done(name):return True
    # Five-degree setpoint stays inside the unchanged original10degree gate.
    delta-=math.copysign(math.radians(5.),delta)
    surfaces={}
    for alias in ('door','drink','cabinet'):
        body_path=(policy.task.MOVABLE|policy.task.TARGETS)[alias];_,triangles=live_triangles(body_path,policy.geometry(alias));triangles=np.asarray(triangles).reshape(-1,3,3)
        if not len(triangles):return False
        surfaces[alias]=trimesh.Trimesh(vertices=triangles.reshape(-1,3),faces=np.arange(triangles.size//3).reshape(-1,3),process=False)
    kin=WeightedContinuityKinematics();free=lambda pose:policy.backend.navigation_pose_is_free(pose,footprint_scope='body')
    try:path=build(kin,full,arm,base,rotation,hand,hand_rotation,anchor,axis,delta,free,surfaces)
    except RuntimeError as exc:policy.event('retained_door_close_preflight_rejected',stage=name,error=str(exc));return False
    policy.event('retained_door_coupled_close_preflight',stage=name,waypoints=len(path['rows']),body_forward_m=path['forward_m'],body_lateral_m=path['lateral_m'],body_yaw_deg=path['yaw_deg'],hinge_closing_angle_deg=math.degrees(delta),original_native_tolerance_deg=spec['tolerance'],manual_goal_reserve_deg=5.,minimum_sampled_proxy_gaps_m=path['minimum'],prior_attempts=path['attempts'],physics_and_native_predicates_unchanged=True,full_cooked_world_collision_proven=False)
    lift=float(full[3]);sl=slice(4+6*arm,10+6*arm)
    for index,row in enumerate(path['rows']):
        if policy.done(name):return policy.done('place_drink')
        if not retained()or not policy.done('place_drink'):return False
        current,_,actual_yaw=policy.backend.get_base_pose_world();current=np.asarray(current);shift=row['base_world'][:2]-current[:2];length=float(np.linalg.norm(shift))
        if length>.002:shift*=min(.020,length+.009)/length
        else:shift*=0.
        wanted_yaw=yaw+row['body_relative_yaw_rad'];difference=math.atan2(math.sin(wanted_yaw-actual_yaw),math.cos(wanted_yaw-actual_yaw));turn=0. if abs(difference)<=math.radians(.55)else math.copysign(math.radians(3.5 if abs(difference)>math.radians(1.)else 3.05),difference)
        f=np.array([math.cos(actual_yaw),math.sin(actual_yaw)]);left=np.array([-f[1],f[0]])
        navigation=policy.tools['navigate_relative'](forward_m=float(shift@f),lateral_m=float(shift@left),delta_yaw=turn)
        if policy.done(name):return policy.done('place_drink')
        if not retained()or not policy.done('place_drink'):return False
        actual_base,aq,actual_yaw=policy.backend.get_base_pose_world();actual_base=np.asarray(actual_base);actual_rotation=Rotation.from_quat(tc.to_xyzw(aq));now=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float);target=np.eye(4);target[:3,3]=actual_rotation.inv().apply(row['point']-actual_base);target[:3,:3]=(actual_rotation.inv()*Rotation.from_quat(row['quaternion'])).as_matrix()
        try:q=kin.solve(arm,target,now[sl],lift,position_tolerance=.002,orientation_tolerance_degrees=3.)
        except RuntimeError as exc:policy.event('retained_door_close_actual_ik_rejected',stage=name,step=index,error=str(exc));return False
        if float(abs(q-now[sl]).max())>.20:return False
        command=now.copy();command[3]=lift;command[sl]=q
        public=policy.tools['move_to_joint_positions'](command,max_steps=40,settle_steps=4)
        if policy.done(name):return policy.done('place_drink')
        actual_hand,actual_q=policy.tools['get_current_eef_pose'](arm=arm);after=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float);body_now,bq_now,body_yaw=policy.backend.get_base_pose_world();body_now=np.asarray(body_now);error=float(np.linalg.norm(np.asarray(actual_hand)-row['point']));angle=math.degrees((Rotation.from_quat(row['quaternion']).inv()*Rotation.from_quat(actual_q)).magnitude());lift_error=abs(float(after[3]-lift));body_error=float(np.linalg.norm(body_now[:2]-row['base_world'][:2]));yaw_error=abs(math.atan2(math.sin(body_yaw-wanted_yaw),math.cos(body_yaw-wanted_yaw)));contact=retained();placed=policy.done('place_drink')
        if .005<error<=.020 and angle<=5. and lift_error<=.005 and body_error<=.012 and yaw_error<=math.radians(1.) and contact and placed:
            from retained_close_actuator_feedback import refine
            feedback=refine(policy,name,arm,row['point'],row['quaternion'],lift,kin,retained,index)
            if policy.done(name):return policy.done('place_drink')
            actual_hand,actual_q=policy.tools['get_current_eef_pose'](arm=arm);after=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float);body_now,_,body_yaw=policy.backend.get_base_pose_world();body_now=np.asarray(body_now)
            error=float(np.linalg.norm(np.asarray(actual_hand)-row['point']));angle=math.degrees((Rotation.from_quat(row['quaternion']).inv()*Rotation.from_quat(actual_q)).magnitude());lift_error=abs(float(after[3]-lift));body_error=float(np.linalg.norm(body_now[:2]-row['base_world'][:2]));yaw_error=abs(math.atan2(math.sin(body_yaw-wanted_yaw),math.cos(body_yaw-wanted_yaw)));contact=retained();placed=policy.done('place_drink')
            policy.event('retained_close_feedback_result',stage=name,step=index,feedback_goal_reached=bool(feedback),actual_hand_error_m=error,unchanged_actual_hand_gate_m=.005)
        policy.event('retained_door_coupled_close_actual_step',stage=name,step=index,navigation=navigation,public_joint_reached=bool(public),actual_hand_error_m=error,actual_hand_angle_error_deg=angle,actual_carriage_error_m=lift_error,actual_body_xy_error_m=body_error,actual_body_yaw_error_deg=math.degrees(yaw_error),actual_closed_bilateral_door_contact=contact,original_native_placement=placed,original_native_closed=policy.done(name))
        if error>.005 or angle>5. or lift_error>.005 or body_error>.012 or yaw_error>math.radians(1.)or not contact or not placed:return False
    return bool(policy.done(name)and policy.done('place_drink'))
