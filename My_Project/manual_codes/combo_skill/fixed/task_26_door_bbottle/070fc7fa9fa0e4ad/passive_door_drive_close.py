"""Release a real door pinch, withdraw normally, observe the original drive."""
import math
import numpy as np,trimesh
from scipy.spatial.transform import Rotation
from held_path_weighted_continuity_ik import WeightedContinuityKinematics
from retained_door_close_world import CloseWorld
import tools_common as tc

def build_retreat(kin,full,arm,base,rotation,anchor,axis,delta,surfaces,body_free):
    full=np.asarray(full);base=np.asarray(base);world=CloseWorld(kin,arm,anchor,axis,surfaces)
    allowed=set(world.allowed_door_contacts);centre=np.mean(surfaces['cabinet'].bounds,axis=0)
    away=base[:2]-centre[:2];away/=max(float(np.linalg.norm(away)),1e-8)
    yaw=math.atan2(rotation.as_matrix()[1,0],rotation.as_matrix()[0,0]);attempts=[]
    for distance in(.12,.18,.24,.30,.36):
        for degrees in(0.,-30.,30.,-60.,60.):
            shift=Rotation.from_euler('z',degrees,degrees=True).apply(np.r_[away*distance,0.]);minimum={};error=None
            for fraction in np.linspace(0.,1.,max(2,math.ceil(distance/.005)+1)):
                point=base+shift*fraction
                if not body_free([*point[:2],yaw]):error='original body7map';break
                world.allowed_door_contacts=allowed if distance*fraction<=.030 else set()
                value=world.evaluate(full,point,rotation,0.)
                for key,gap in value['minimum'].items():minimum[key]=min(minimum.get(key,float('inf')),gap)
                if not value['clear']:error=dict(phase='withdrawal',fraction=float(fraction),detail=value);break
            if not error:
                world.allowed_door_contacts=set()
                for angle in np.linspace(0.,delta,max(2,math.ceil(abs(math.degrees(delta)))+1)):
                    value=world.evaluate(full,base+shift,rotation,float(angle))
                    for key,gap in value['minimum'].items():minimum[key]=min(minimum.get(key,float('inf')),gap)
                    if not value['clear']:error=dict(phase='panel_sweep_at_retreat_goal',angle_deg=math.degrees(angle),detail=value);break
            if error:attempts.append(dict(distance_m=distance,offset_deg=degrees,error=error));continue
            return dict(shift=shift,distance_m=distance,offset_deg=degrees,minimum=minimum,attempts=attempts)
    raise RuntimeError('No original model/body safe open-hand retreat: '+str(attempts))

def snapshot(policy,spec):
    from pxr import Usd,UsdGeom
    from robolab.tasks.single_skill_tasks import _usd_joint
    from live_geometry import live_triangles
    cabinet=policy.geometry(spec['fixed']);door=policy.geometry(spec['object']);reference=policy.task.REFERENCES[spec['object']]
    stage=Usd.Stage.Open(policy.task.SCENE_PATH);joint=stage.GetPrimAtPath(policy.task.JOINTS[spec['object']][1]);fixed=stage.GetPrimAtPath(joint.GetRelationship('physics:body0').GetTargets()[0]);anchor=np.asarray(_usd_joint._joint_anchor_world(joint,fixed));axis=np.asarray(_usd_joint._joint_axis_world(stage,joint))
    authored=np.asarray(UsdGeom.XformCache().GetLocalToWorldTransform(stage.GetPrimAtPath(policy.task.TARGETS[spec['fixed']]))).T;rigid=authored.copy();rigid[:3,:3]/=np.linalg.norm(rigid[:3,:3],axis=0)
    actual=np.eye(4);actual[:3,:3]=Rotation.from_quat(tc.to_xyzw(cabinet['quaternion_wxyz'])).as_matrix();actual[:3,3]=cabinet['root'];correction=actual@np.linalg.inv(rigid);anchor=correction[:3,:3]@anchor+correction[:3,3];axis=correction[:3,:3]@axis;axis/=np.linalg.norm(axis)
    closed=Rotation.from_quat(tc.to_xyzw(cabinet['quaternion_wxyz']))*Rotation.from_quat(tc.to_xyzw(reference['closed_quaternion']))
    delta=float((closed*Rotation.from_quat(tc.to_xyzw(door['quaternion_wxyz'])).inv()).as_rotvec()@axis)
    surfaces={}
    for alias in ('door','drink','cabinet'):
        _,triangles=live_triangles((policy.task.MOVABLE|policy.task.TARGETS)[alias],policy.geometry(alias));triangles=np.asarray(triangles).reshape(-1,3,3)
        if not len(triangles):raise RuntimeError('Missing live original '+alias+' triangles')
        surfaces[alias]=trimesh.Trimesh(vertices=triangles.reshape(-1,3),faces=np.arange(triangles.size//3).reshape(-1,3),process=False)
    return anchor,axis,delta,surfaces

def close(policy,name,spec):
    hold=getattr(policy,'receiver_door_hold',None)
    if not hold or policy.held or not policy.done('place_drink'):return False
    from empty_carrier_home_before_door_release import home as clear_empty_carrier
    if not clear_empty_carrier(policy,name,spec):return False
    arm=hold['arm'];kin=WeightedContinuityKinematics();full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float);base,bq,yaw=policy.backend.get_base_pose_world();base=np.asarray(base);rotation=Rotation.from_quat(tc.to_xyzw(bq));free=lambda pose:policy.backend.navigation_pose_is_free(pose,footprint_scope='body')
    if any(policy.contact_on(a,'drink')for a in(0,1)):return False
    diagnostic=policy.backend.get_gripper_diagnostic_snapshot(arm)
    if not(diagnostic['gripper_closed_command']and hold['object']in diagnostic['bilateral_contact_objects']):return False
    anchor,axis,delta,surfaces=snapshot(policy,spec);predicted=full.copy();predicted[16+2*arm:18+2*arm]=.044
    try:
        opening=CloseWorld(kin,arm,anchor,axis,surfaces)
        for fraction in np.linspace(0.,1.,9):
            check=opening.evaluate(full+(predicted-full)*fraction,base,rotation,0.)
            if not check['clear']:raise RuntimeError('Opening chord '+str(check))
        proposal=build_retreat(kin,predicted,arm,base,rotation,anchor,axis,delta,surfaces,free)
    except RuntimeError as exc:policy.event('passive_drive_close_preflight_rejected',stage=name,error=str(exc),before_gripper_release=True);return False
    policy.event('passive_drive_close_preflight',stage=name,distance_m=proposal['distance_m'],offset_deg=proposal['offset_deg'],minimum_proxy_gaps_m=proposal['minimum'],attempts=proposal['attempts'],opening_chord_samples=9,original_drive_properties_unchanged=True,scope='Normal opening predicted then5mm-sampled fixed-joint body exit; original self/body/cup/cabinet/noncontactdoor5mm. Original held fingertip/wrist links allowed only in first30mm escape, then all robot door spheres screened; complete future closing-panel sweep at finalbody. Does not prove cooked shape or simultaneous door/body timing.')
    policy.tools['open_gripper'](arm=arm);policy.receiver_door_hold=None
    if not policy.done('place_drink')or any(policy.contact_on(a,'drink')for a in(0,1)):return False
    # Rebuild after REAL opening and its existing physics steps. Never execute
    # a closed-finger or old-panel-pose prediction after actual drift.
    full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float);base,bq,yaw=policy.backend.get_base_pose_world();base=np.asarray(base);rotation=Rotation.from_quat(tc.to_xyzw(bq));lift=float(full[3]);anchor,axis,delta,surfaces=snapshot(policy,spec)
    try:proposal=build_retreat(kin,full,arm,base,rotation,anchor,axis,delta,surfaces,free)
    except RuntimeError as exc:policy.event('passive_drive_close_after_open_rejected',stage=name,error=str(exc),actual_holder_open=True);return False
    distance=proposal['distance_m'];goal=base+proposal['shift'];travel=0.;count=max(1,math.ceil(distance/.010));initial=base.copy()
    for index in range(count+3):
        if policy.done(name):return policy.done('place_drink')
        if not policy.done('place_drink')or any(policy.contact_on(a,'drink')for a in(0,1)):return False
        bp,bq,byaw=policy.backend.get_base_pose_world();bp=np.asarray(bp);br=Rotation.from_quat(tc.to_xyzw(bq));now=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float)
        travel=float(np.linalg.norm(bp[:2]-initial[:2]));remaining=float(np.linalg.norm(goal[:2]-bp[:2]))
        if remaining<=.010:break
        target=initial+proposal['shift']*min(1.,(travel+.010)/distance);d=target[:2]-bp[:2];length=float(np.linalg.norm(d));d*=min(.020,length+.009)/max(length,1e-9);commanded=bp+np.r_[d,0.]
        if not free([*commanded[:2],byaw]):return False
        aa,ax,dd,live=snapshot(policy,spec);world=CloseWorld(kin,arm,aa,ax,live)
        if travel>.030:world.allowed_door_contacts=set()
        for fraction in np.linspace(0.,1.,5):
            check=world.evaluate(now,bp+(commanded-bp)*fraction,br,0.)
            if not check['clear']:policy.event('passive_drive_close_actual_retreat_guard_rejected',stage=name,step=index,check=check);return False
        f=np.array([math.cos(byaw),math.sin(byaw)]);left=np.array([-f[1],f[0]])
        result=policy.tools['navigate_relative'](forward_m=float(d@f),lateral_m=float(d@left))
        if policy.done(name):return policy.done('place_drink')
        after,aq,ayaw=policy.backend.get_base_pose_world();after=np.asarray(after);actual=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float);placed=policy.done('place_drink');joint_error=float(abs(actual[4:16]-full[4:16]).max());lift_error=abs(float(actual[3]-lift));angle=abs(math.atan2(math.sin(ayaw-yaw),math.cos(ayaw-yaw)));cup_clear=not any(policy.contact_on(a,'drink')for a in(0,1));moved=float(np.linalg.norm(after[:2]-bp[:2]));actual_travel=float(np.linalg.norm(after[:2]-initial[:2]));door_finger_clear=not policy.contact_on(arm,'door')
        policy.event('passive_drive_close_actual_retreat_step',stage=name,step=index,navigation=result,actual_total_translation_m=actual_travel,remaining_to_retreat_goal_m=float(np.linalg.norm(goal[:2]-after[:2])),actual_both_arm_joint_error_rad=joint_error,actual_carriage_error_m=lift_error,actual_yaw_error_deg=math.degrees(angle),actual_door_finger_clear=door_finger_clear,actual_cup_fingers_clear=cup_clear,original_native_placement=placed)
        if not placed or not cup_clear or joint_error>.035 or lift_error>.005 or angle>math.radians(1.)or moved<.001 or(actual_travel>.035 and not door_finger_clear):return False
    else:return False
    # All hand spheres must now clear the current panel AND its entire future
    # original closing sweep. No continuing allowed-contact exception.
    bp,bq,_=policy.backend.get_base_pose_world();bp=np.asarray(bp);br=Rotation.from_quat(tc.to_xyzw(bq));now=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float);aa,ax,dd,live=snapshot(policy,spec);world=CloseWorld(kin,arm,aa,ax,live);world.allowed_door_contacts=set()
    for angle in np.linspace(0.,dd,max(2,math.ceil(abs(math.degrees(dd)))+1)):
        check=world.evaluate(now,bp,br,float(angle))
        if not check['clear']:policy.event('passive_drive_close_actual_sweep_rejected',stage=name,check=check);return False
    dt=float(policy.backend.env.step_dt);samples=[];start_abs=abs(dd);progress_window=max(1,math.ceil(20./dt));limit=math.ceil(120./dt)
    for step in range(1,limit+1):
        policy.backend._settle_robot(1)
        if policy.done(name):return policy.done('place_drink')
        if not policy.done('place_drink')or any(policy.contact_on(a,'drink')or policy.contact_on(a,'door')for a in(0,1)):return False
        if step%15==0:
            cab=policy.geometry(spec['fixed']);door=policy.geometry(spec['object']);ref=policy.task.REFERENCES[spec['object']];closed=Rotation.from_quat(tc.to_xyzw(cab['quaternion_wxyz']))*Rotation.from_quat(tc.to_xyzw(ref['closed_quaternion']));remaining_angle=float((closed*Rotation.from_quat(tc.to_xyzw(door['quaternion_wxyz'])).inv()).as_rotvec()@ax)
            row=dict(normal_hold_s=step*dt,remaining_to_original_closed_deg=math.degrees(remaining_angle),original_native_placement=policy.done('place_drink'),original_native_closed=policy.done(name));samples.append(row)
            if step%150==0:policy.event('passive_drive_close_progress',stage=name,**row)
            if step>=progress_window and start_abs-abs(remaining_angle)<math.radians(.5):policy.event('passive_drive_close_no_original_drive_progress',stage=name,samples=samples,parameters_unchanged=True);return False
    policy.event('passive_drive_close_wait_exhausted',stage=name,samples=samples,maximum_normal_wait_s=120.,original_physics_episode_s=600);return False
