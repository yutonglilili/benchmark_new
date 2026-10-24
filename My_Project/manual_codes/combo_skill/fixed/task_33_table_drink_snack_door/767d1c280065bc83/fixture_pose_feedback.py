"""Bounded normal joint feedback for a physically retained door hand."""
import math
import numpy as np
from scipy.spatial.transform import Rotation
from fast_planning_ik import FastPlanningKinematics
import tools_common as tc


def command(kin,arm,full,base,rotation,point,quaternion,correction):
    if np.linalg.norm(correction)>.015:raise RuntimeError('Fixture correction exceeds15mm')
    target=np.eye(4);target[:3,3]=rotation.inv().apply(np.asarray(point)+correction-base)
    target[:3,:3]=(rotation.inv()*Rotation.from_quat(quaternion)).as_matrix()
    full=np.asarray(full,dtype=float);start=4+6*arm
    solution=kin.solve(arm,target,full[start:start+6],float(full[3]),
        position_tolerance=.003,orientation_tolerance_degrees=3.)
    jump=float(np.max(np.abs(solution-full[start:start+6])))
    if jump>.20:raise RuntimeError('Fixture feedback arm step exceeds0.20rad')
    result=full.copy();result[start:start+6]=solution
    return result,jump


def refine(policy,point,quaternion,arm,position_limit,fixed_command_state=None):
    hold=getattr(policy,'receiver_door_hold',None)
    if not hold or hold['arm']!=arm or not policy.held:return False
    opening=next(n for n,s in policy.task.STAGES.items()if s['kind']=='open'and s['object']==hold['object'])
    def retained():
        return bool(policy.contact_on(arm,hold['object'],require_closed=True)
            and all(policy.payload_contact(obj)for obj in policy.held)
            and policy.receiver_live_open(opening))
    if not retained():return False
    kin=FastPlanningKinematics();correction=np.zeros(3);desired=Rotation.from_quat(quaternion)
    for attempt in range(2):
        actual,q=policy.tools['get_current_eef_pose'](arm=arm)
        distance=float(np.linalg.norm(np.asarray(actual)-point))
        angle=math.degrees((desired.inv()*Rotation.from_quat(q)).magnitude())
        if distance<=position_limit and angle<=5.:return retained()
        if distance>.020 or angle>5. or not retained():return False
        correction+=.75*(np.asarray(point)-actual)
        full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float)
        if fixed_command_state is not None:
            fixed=np.asarray(fixed_command_state,dtype=float)
            full=full.copy();full[3]=fixed[3]
            carrier_start=10 if arm==0 else 4
            full[carrier_start:carrier_start+6]=fixed[carrier_start:carrier_start+6]
        base,base_q,_=policy.backend.get_base_pose_world();base=np.asarray(base)
        rotation=Rotation.from_quat(tc.to_xyzw(base_q))
        try:target,jump=command(kin,arm,full,base,rotation,point,quaternion,correction)
        except RuntimeError as error:
            policy.event('fixture_pose_feedback_rejected',arm=arm,error=str(error),world_correction_m=correction)
            return False
        tool=bool(policy.tools['move_to_joint_positions'](target,max_steps=100,settle_steps=8))
        actual,q=policy.tools['get_current_eef_pose'](arm=arm)
        distance=float(np.linalg.norm(np.asarray(actual)-point))
        angle=math.degrees((desired.inv()*Rotation.from_quat(q)).magnitude())
        contact=retained();lift=float(policy.tools['get_current_joint_positions']()[3])
        policy.event('fixture_pose_feedback',arm=arm,attempt=attempt+1,public_tool_reached=tool,
            world_command_correction_m=correction,actual_tcp_error_m=distance,
            actual_orientation_error_deg=angle,payload_and_door_retained_and_open=contact,
            original_actual_position_limit_m=position_limit,actual_lift_m=lift,
            commanded_lift_m=float(full[3]),maximum_arm_joint_step_rad=jump,
            fingers_opened=False,original_native_predicate_unchanged=True)
        if not contact or abs(lift-full[3])>.010:return False
        if distance<=position_limit and angle<=5.:return True
    return False
