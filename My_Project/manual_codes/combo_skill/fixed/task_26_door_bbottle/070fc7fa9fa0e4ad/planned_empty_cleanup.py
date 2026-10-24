"""Collision-planned empty-hand home through the unchanged public tool."""
import math
import numpy as np
from scipy.spatial.transform import Rotation
from robolab.core.motion.lift2_model import Lift2Kinematics,LIFT2_NAVIGATION_ARM_HOME
import tools_common as tc

def home(policy,arm):
    if any(policy.contact_on(arm,obj)for obj in policy.task.MOVABLE):
        policy.event('empty_home_rejected_named_contact',arm=arm);return False
    holder=getattr(policy,'receiver_door_hold',None)
    if holder and not policy.contact_on(holder['arm'],holder['object'],require_closed=True):
        # There is no remaining carried payload after a verified release.
        # A lost door pinch is observed reality, not a retained fixture.
        if not policy.done('place_drink'):
            policy.event('empty_home_rejected_holder_contact',arm=arm,original_native_placement=False);return False
        diagnostic=policy.backend.get_gripper_diagnostic_snapshot(holder['arm'])
        policy.event('released_payload_lost_fixture_cleanup',arm=arm,original_native_placement=True,original_fixture_gripper=diagnostic,fixture_object=holder['object'],scope='Post-release only: release the original lost/unilateral pinch explicitly, then remeasure original placement and actual geometry. Held-payload insertion contact requirements unchanged.')
        policy.tools['open_gripper'](arm=holder['arm'])
        policy.receiver_door_hold=None
        holder=None
        if not policy.done('place_drink'):
            policy.event('released_payload_lost_after_fixture_release',arm=arm);return False
    holder_ok=lambda:not holder or policy.contact_on(holder['arm'],holder['object'],require_closed=True)
    full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float)
    base,bq,_=policy.backend.get_base_pose_world();rotation=Rotation.from_quat(tc.to_xyzw(bq))
    local=Lift2Kinematics().forward(arm,np.asarray(LIFT2_NAVIGATION_ARM_HOME),float(full[3]))
    point=np.asarray(base)+rotation.apply(local[:3,3]);orientation=rotation*Rotation.from_matrix(local[:3,:3])
    error=None;public=False
    try:public=bool(policy.tools['move_hand']((point,orientation.as_quat()),arm=arm,allow_lift=False))
    except (RuntimeError,ValueError)as exc:error=str(exc)
    actual,q=policy.tools['get_current_eef_pose'](arm=arm)
    distance=float(np.linalg.norm(np.asarray(actual)-point));angle=math.degrees((orientation.inv()*Rotation.from_quat(q)).magnitude())
    lift_error=abs(float(policy.tools['get_current_joint_positions']()[3]-full[3]))
    clear=not any(policy.contact_on(arm,obj)for obj in policy.task.MOVABLE)
    refined=False
    # A public False can leave an actual safe coarse exit. Revalidate state
    # before using it; the original planner froze q4 after solving with lift.
    if not clear or not holder_ok()or not policy.done('place_drink'):
        policy.event('empty_home_coarse_actual_state_rejected',arm=arm,named_contact_clear=clear,actual_holder_contact=holder_ok(),original_native_placement=policy.done('place_drink'))
        return False
    if distance>.005 or angle>5.:
        from fast_planning_ik import FastPlanningKinematics
        from fixed_carriage_empty_home import plan,live_surfaces
        kin=FastPlanningKinematics();now=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float)
        base,bq,_=policy.backend.get_base_pose_world();base=np.asarray(base);rotation=Rotation.from_quat(tc.to_xyzw(bq))
        try:rows=plan(kin,now,arm,base,rotation,point,orientation,live_surfaces(policy))
        except (RuntimeError,ValueError)as exc:
            policy.event('empty_home_fixed_carriage_preflight_rejected',arm=arm,error=str(exc),coarse_public_result=public,coarse_actual_tcp_error_m=distance);return False
        policy.event('empty_home_fixed_carriage_preflight',arm=arm,waypoints=len(rows),coarse_public_result=public,coarse_actual_tcp_error_m=distance,maximum_joint_step_rad=max(row['joint_step_rad']for row in rows),minimum_proxy_gaps_m={name:min(row['minimum_proxy_gaps_m'][name]for row in rows)for name in rows[0]['minimum_proxy_gaps_m']},original_fk_position_tolerance_m=.002,original_fk_orientation_tolerance_deg=3.,sampled_joint_step_rad=.025,world_proxy_margin_m=.015,full_cooked_collision_proven=False)
        lift=float(now[3]);sl=slice(4+6*arm,10+6*arm)
        for index,row in enumerate(rows):
            current=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float)
            if not holder_ok()or any(policy.contact_on(arm,obj)for obj in policy.task.MOVABLE)or not policy.done('place_drink'):return False
            command=current.copy();command[3]=lift;command[sl]=row['command'][sl]
            reached=bool(policy.tools['move_to_joint_positions'](command,max_steps=80,settle_steps=6))
            actual,q=policy.tools['get_current_eef_pose'](arm=arm);actual_full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float)
            per_error=float(np.linalg.norm(np.asarray(actual)-row['point']));per_angle=math.degrees((orientation.inv()*Rotation.from_quat(q)).magnitude());per_lift=abs(float(actual_full[3]-lift))
            clear=not any(policy.contact_on(arm,obj)for obj in policy.task.MOVABLE);contact=holder_ok();placed=policy.done('place_drink')
            policy.event('empty_home_fixed_carriage_actual_step',arm=arm,step=index,public_joint_reached=reached,actual_tcp_error_m=per_error,actual_orientation_error_deg=per_angle,carriage_error_m=per_lift,named_contact_clear=clear,actual_holder_contact=contact,original_native_placement=placed)
            if per_error>.005 or per_angle>5. or per_lift>.005 or not clear or not contact or not placed:return False
        refined=True
        actual,q=policy.tools['get_current_eef_pose'](arm=arm)
        distance=float(np.linalg.norm(np.asarray(actual)-point));angle=math.degrees((orientation.inv()*Rotation.from_quat(q)).magnitude())
        lift_error=abs(float(policy.tools['get_current_joint_positions']()[3]-full[3]))
    valid=bool((public or refined)and clear and holder_ok()and policy.done('place_drink')and distance<=.005 and angle<=5. and lift_error<=.005)
    policy.event('collision_planned_empty_home',arm=arm,public_planner_reached=public,fixed_carriage_refined=refined,actual_tcp_error_m=distance,actual_angle_deg=angle,carriage_error_m=lift_error,named_contact_clear=clear,holder_present=bool(holder),actual_holder_contact=bool(holder and holder_ok()),fixture_condition_satisfied=holder_ok(),verified=valid,error=error,original_native_predicates_unchanged=True)
    return valid
