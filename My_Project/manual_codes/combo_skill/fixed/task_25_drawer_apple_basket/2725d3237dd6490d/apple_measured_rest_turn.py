"""Preflight a real post-grasp carriage, retreat and facet turn together."""
import math
import numpy as np
from scipy.spatial.transform import Rotation
from fast_planning_ik import FastPlanningKinematics
from apple_regrasp import rest_orientation
import tools_common as tc


def plan(kin,arm,full,origin,base_r,tcp,hand,root,body,normal,outward,lift_delta,retreat,spin=0.):
    full=np.asarray(full,dtype=float);arm_slice=slice(4+6*arm,10+6*arm)
    previous=full[arm_slice].copy();lift=float(np.clip(full[3]+lift_delta,0.,.46))
    rows=[]
    def solve(point,orientation,height,phase):
        nonlocal previous
        target=np.eye(4);target[:3,3]=base_r.inv().apply(point-origin)
        target[:3,:3]=(base_r.inv()*orientation).as_matrix()
        solution=kin.solve(arm,target,previous,height,position_tolerance=.002,orientation_tolerance_degrees=3.)
        change=float(np.max(np.abs(solution-previous)))
        if change>.35:raise RuntimeError('Actual apple turn branch change exceeds0.35rad')
        command=full.copy();command[3]=height;command[arm_slice]=solution
        rows.append(dict(command=command,point=np.asarray(point),orientation=orientation,
            phase=phase,max_joint_step_rad=change));previous=solution
    # Compensate the arm while changing carriage height: the held apple stays
    # at its measured world position rather than following the carriage.
    count=max(1,math.ceil(abs(lift-full[3])/.015))
    for f in np.linspace(1/count,1.,count):solve(tcp,hand,float(full[3]+(lift-full[3])*f),'carriage_compensation')
    translation=retreat*np.asarray(outward);count=max(1,math.ceil(retreat/.015))
    for f in np.linspace(1/count,1.,count):solve(tcp+translation*f,hand,lift,'retreat')
    desired=Rotation.from_euler('z',spin,degrees=True)*rest_orientation(body,normal)
    delta=desired*body.inv();pivot=root+translation
    count=max(1,math.ceil(delta.magnitude()/math.radians(4.)))
    for f in np.linspace(1/count,1.,count):
        turn=Rotation.from_rotvec(delta.as_rotvec()*f)
        solve(pivot+turn.apply(tcp-root),turn*hand,lift,'turn')
    return desired,rows


def orient(policy,obj):
    held=policy.held[obj]
    if held.get('apple_rest_oriented'):return policy.payload_contact(obj)
    if not policy.payload_contact(obj):return False
    live=policy.geometry(obj);body=Rotation.from_quat(tc.to_xyzw(live['quaternion_wxyz']))
    normal=held.get('apple_rest_normal_body')
    if normal is None:return False
    arm=held['arm'];tcp,q=policy.tools['get_current_eef_pose'](arm=arm)
    tcp=np.asarray(tcp);hand=Rotation.from_quat(q)
    origin,base_q,_=policy.backend.get_base_pose_world();origin=np.asarray(origin)
    base_r=Rotation.from_quat(tc.to_xyzw(base_q));full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float)
    outward=np.asarray(held.get('apple_pre_turn_shift_world',-hand.apply([1.,0.,0.])),dtype=float).copy()
    outward[2]=0.;length=float(np.linalg.norm(outward))
    if length<1e-6:return False
    outward/=length;kin=FastPlanningKinematics();selected=None;rejected=[];attempts=0
    for spin in(0.,15.,-15.,30.,-30.):
        for lift_delta in(0.,.025,-.025,.05,-.05,.10,-.10,.15):
            for retreat in(0.,.02,.04,.06,.08,.10,.12):
                attempts+=1
                try:
                    desired,rows=plan(kin,arm,full,origin,base_r,tcp,hand,live['root'],body,normal,
                        outward,lift_delta,retreat,spin)
                except RuntimeError as error:
                    if len(rejected)<8:rejected.append(dict(lift_delta_m=lift_delta,retreat_m=retreat,spin_deg=spin,error=str(error)))
                    continue
                selected=dict(desired=desired,rows=rows,lift_delta=lift_delta,retreat=retreat,spin=spin);break
            if selected:break
        if selected:break
    if selected is None:
        policy.event('apple_measured_turn_preflight',complete_path_feasible=False,attempts=attempts,
            rejected_examples=rejected,physical_motion_performed=False)
        return False
    policy.event('apple_measured_turn_preflight',complete_path_feasible=True,attempts=attempts,
        lift_delta_m=selected['lift_delta'],retreat_m=selected['retreat'],spin_deg=selected['spin'],
        waypoints=len(selected['rows']),maximum_joint_step_rad=max(r['max_joint_step_rad']for r in selected['rows']),
        model_position_tolerance_m=.002,model_orientation_tolerance_deg=3.,
        full_arm_collision_preflight=False,original_collisions_enabled=True)
    for index,row in enumerate(selected['rows'],1):
        if not policy.payload_contact(obj):return False
        command=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float).copy()
        command[3]=row['command'][3];command[4+6*arm:10+6*arm]=row['command'][4+6*arm:10+6*arm]
        reached=bool(policy.tools['move_to_joint_positions'](command,max_steps=100,settle_steps=8))
        actual,actual_q=policy.tools['get_current_eef_pose'](arm=arm)
        distance=float(np.linalg.norm(np.asarray(actual)-row['point']))
        angle=math.degrees((row['orientation'].inv()*Rotation.from_quat(actual_q)).magnitude())
        lift=float(policy.tools['get_current_joint_positions']()[3]);contact=policy.payload_contact(obj)
        policy.event('apple_measured_turn_step',step=index,phase=row['phase'],public_tool_reached=reached,
            actual_tcp_error_m=distance,actual_wrist_error_deg=angle,payload_contact_after=contact,
            actual_lift_m=lift,commanded_lift_m=float(command[3]),fingers_opened=False)
        if not contact or distance>.010 or angle>5. or abs(lift-command[3])>.010:return False
    actual=Rotation.from_quat(tc.to_xyzw(policy.geometry(obj)['quaternion_wxyz']))
    error=math.degrees((selected['desired'].inv()*actual).magnitude());contact=policy.payload_contact(obj)
    policy.event('apple_rest_orientation',preflight_feasible=True,physical_motion_performed=True,
        measured_postgrasp_path=True,desired_body_quaternion_wxyz=tc.to_wxyz(selected['desired'].as_quat()),
        actual_body_orientation_error_deg=error,contact_after=contact,support_stability_proven=False)
    if not contact or error>8.:return False
    held.pop('apple_pre_turn_shift_world',None);held.pop('apple_pre_turn_goal_world',None)
    from apple_precise_rest_motion import orient as refine
    if not refine(policy,obj):return False
    policy.remember_carrier_orientation(obj);held['apple_rest_oriented']=True
    return True
