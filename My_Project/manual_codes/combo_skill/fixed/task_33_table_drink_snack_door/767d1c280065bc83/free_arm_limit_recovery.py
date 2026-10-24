"""Command a tiny normal free-arm retreat before a strict planner home."""
import math
import numpy as np
from scipy.spatial.transform import Rotation
from robolab.core.motion.lift2_model import Lift2Kinematics,FULL_JOINT_NAMES


def bounded_target(full,arm,kin):
    full=np.asarray(full,dtype=float);start=4+6*arm;free=set(range(start,start+6))
    target=full.copy();changed=[]
    for index in range(3,16):
        name=FULL_JOINT_NAMES[index];limit=kin._urdf.joint_map[name].limit
        lo,hi=float(limit.lower),float(limit.upper);q=float(full[index]);violation=max(lo-q,q-hi,0.)
        if violation<=1e-6:continue
        if index not in free:raise RuntimeError('Out-of-limit carriage or nonfree arm: '+name)
        if violation>.010:raise RuntimeError('Free-arm violation exceeds10mrad: '+name)
        target[index]=float(np.clip(q,lo+.010,hi-.010));changed.append(name)
    if not changed:return None,[]
    if float(np.max(abs(target-full)))>.035:raise RuntimeError('Recovery command exceeds35mrad')
    return target,changed


def recover(policy,arm):
    if arm in policy.payload_arms()|policy.support_arms():return False
    kin=Lift2Kinematics();before=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float)
    try:command,changed=bounded_target(before,arm,kin)
    except RuntimeError as error:
        policy.event('free_arm_limit_recovery_rejected',arm=arm,error=str(error));return False
    if command is None:return True
    diagnostic=policy.backend.get_gripper_diagnostic_snapshot(arm)
    if diagnostic['gripper_closed_command']or np.any(np.asarray(diagnostic['force_norms_by_finger_and_object'])>.1):
        policy.event('free_arm_limit_recovery_rejected',arm=arm,error='Free fingers still closed or contacting a task object');return False
    if not all(policy.payload_contact(obj)for obj in policy.held):return False
    carriers={a:policy.tools['get_current_eef_pose'](arm=a)for a in policy.payload_arms()}
    public=bool(policy.tools['move_to_joint_positions'](command,max_steps=60,settle_steps=6))
    after=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float)
    try:remaining,_=bounded_target(after,arm,kin);inside=remaining is None
    except RuntimeError:inside=False
    errors={}
    for a,(point,q)in carriers.items():
        actual,aq=policy.tools['get_current_eef_pose'](arm=a)
        errors[a]=dict(translation_m=float(np.linalg.norm(np.asarray(actual)-point)),
            rotation_deg=math.degrees((Rotation.from_quat(q).inv()*Rotation.from_quat(aq)).magnitude()))
    retained=all(policy.payload_contact(obj)for obj in policy.held)
    stable=all(e['translation_m']<=.005 and e['rotation_deg']<=5. for e in errors.values())
    policy.event('free_arm_limit_recovery_result',arm=arm,joints=changed,
        measured_positions_before=before,normal_command_targets=command,measured_positions_after=after,
        public_tool_reached=public,actual_joints_inside_original_bounds=inside,
        carrier_pose_errors=errors,payload_contacts_retained=retained,
        original_limits_and_planner_unchanged=True,
        scope='Normal <=35mrad free-arm actuator target to original bounds+10mrad margin, never a pose/joint-state write. Carriage and held-arm targets stay at measured starting values; actual carrier5mm/5degree/contact gates required.')
    return bool(inside and stable and retained)
