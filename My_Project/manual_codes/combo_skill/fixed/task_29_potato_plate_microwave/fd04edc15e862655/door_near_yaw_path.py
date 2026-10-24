"""Preflight a whole body turn and approach while retaining the door TCP."""
import math
import numpy as np
from scipy.spatial.transform import Rotation


def approach_goal(origin,corners,quaternion,margin=.55):
    q=Rotation.from_quat(quaternion);yaw=math.atan2(q.as_matrix()[1,0],q.as_matrix()[0,0])
    rotation=Rotation.from_euler('z',yaw);centre=np.mean(corners,axis=0)
    local=rotation.inv().apply(corners-centre);point=rotation.inv().apply(origin-centre)
    nearest=point.copy();nearest[:2]=np.clip(point[:2],local.min(0)[:2],local.max(0)[:2])
    offset=point-nearest;offset[2]=0.;distance=float(np.linalg.norm(offset))
    goal=np.asarray(origin).copy()
    if distance>margin:goal+=rotation.apply(-offset*(distance-margin)/distance)
    return goal,distance


def plan(kin,full,holder,origin,base_rotation,hand,hand_rotation,corners,target_quaternion,delta_yaw):
    goal,distance=approach_goal(origin,corners,target_quaternion)
    q=full[4+6*holder:10+6*holder].copy();rows=[];start=4+6*holder
    def append(point,turn,phase):
        nonlocal q
        rotation=Rotation.from_euler('z',turn)*base_rotation
        matrix=np.eye(4);matrix[:3,3]=rotation.inv().apply(hand-point)
        matrix[:3,:3]=(rotation.inv()*hand_rotation).as_matrix()
        solution=kin.solve(holder,matrix,q,float(full[3]),position_tolerance=.003,orientation_tolerance_degrees=3.)
        jump=float(np.max(abs(solution-q)))
        if jump>.20:raise RuntimeError('Door-retention joint step>.20rad')
        rows.append(dict(base_world=point.copy(),relative_yaw_rad=turn,holder_joints=solution,joint_step_rad=jump,phase=phase));q=solution
    if abs(delta_yaw)>1e-8:
        count=max(1,math.ceil(abs(delta_yaw)/math.radians(1.5)))
        for turn in np.linspace(delta_yaw/count,delta_yaw,count):append(origin,turn,'turn')
    count=max(1,math.ceil(float(np.linalg.norm(goal-origin))/.015))
    for fraction in np.linspace(1/count,1.,count):append(origin+(goal-origin)*fraction,delta_yaw,'approach')
    return dict(rows=rows,goal=goal,starting_near_distance_m=distance,delta_yaw_rad=delta_yaw)


def recover(policy,name,spec):
    """Use ordinary body moves and measured door-arm corrections."""
    import tools_common as tc
    from fast_planning_ik import FastPlanningKinematics
    hold=getattr(policy,'receiver_door_hold',None)
    if not hold or len(policy.held)!=1:return False
    obj=next(iter(policy.held));carrier=policy.held[obj]['arm'];holder=hold['arm']
    if carrier==holder or policy.held[obj].get('release_attempted'):return False
    def retained():
        return bool(policy.payload_contact(obj) and policy.contact_on(holder,hold['object'],require_closed=True)
                    and policy.receiver_live_open(name))
    if not retained():return False
    target=policy.task.STAGES[spec['near']]['object']
    if policy.near(target):return True
    hand,quaternion=policy.receiver_support_pose();hand=np.asarray(hand);hand_rotation=Rotation.from_quat(quaternion)
    origin,bq,yaw=policy.backend.get_base_pose_world();origin=np.asarray(origin);rotation=Rotation.from_quat(tc.to_xyzw(bq))
    full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float);lift=float(full[3])
    receiver=policy.geometry(target);payload=policy.geometry(obj);kin=FastPlanningKinematics();selected=None;failures=[]
    for degrees in [0.,-15.,15.,-30.,30.,-45.,45.,-60.,60.,-90.,90.,-120.,120.]:
        try:proposal=plan(kin,full,holder,origin,rotation,hand,hand_rotation,
            receiver['corners'],tc.to_xyzw(receiver['quaternion_wxyz']),math.radians(degrees))
        except RuntimeError as error:
            failures.append(dict(delta_yaw_deg=degrees,error=str(error)));continue
        clear=True
        for row in proposal['rows']:
            future_yaw=yaw+row['relative_yaw_rad'];future=row['base_world']
            if not policy.backend.navigation_pose_is_free([*future[:2],future_yaw],footprint_scope='body'):
                clear=False;failures.append(dict(delta_yaw_deg=degrees,error='original_body_occupancy_blocked'));break
            moved=(Rotation.from_euler('z',row['relative_yaw_rad'])).apply(payload['corners']-origin)+future
            if float(moved[:,2].min())<float(receiver['corners'][:,2].min())+.010:
                clear=False;failures.append(dict(delta_yaw_deg=degrees,error='payload_height_below_receiver_floor_reserve'));break
        if clear:selected=proposal;break
    if selected is None:
        policy.event('held_door_near_whole_path_unavailable',stage=name,attempts=failures);return False
    policy.event('held_door_near_complete_preflight',stage=name,object=obj,holder_arm=holder,
        waypoints=len(selected['rows']),delta_yaw_deg=math.degrees(selected['delta_yaw_rad']),
        starting_original_footprint_distance_m=selected['starting_near_distance_m'],
        planning_distance_m=.55,original_native_near_m=policy.task.STAGES[spec['near']].get('max_distance',.6),
        original_model_position_tolerance_m=.003,maximum_holder_joint_step_rad=max(x['joint_step_rad']for x in selected['rows']),
        original_body_map_checked=True,carried_payload_collision_sweep_proven=False,
        full_arm_collision_preflight=False,original_native_predicate_unchanged=True)
    for index,row in enumerate(selected['rows']):
        if not retained():return False
        base,_,actual_yaw=policy.tools['get_robot_position']();base=np.asarray(base)
        desired_yaw=yaw+row['relative_yaw_rad'];delta=row['base_world'][:2]-base[:2]
        turn=math.atan2(math.sin(desired_yaw-actual_yaw),math.cos(desired_yaw-actual_yaw))
        control_turn=turn+(math.copysign(math.radians(2.0),turn) if abs(turn)>math.radians(.05)else 0.)
        control_yaw=actual_yaw+control_turn
        if not policy.backend.navigation_pose_is_free([*row['base_world'][:2],control_yaw],footprint_scope='body'):return False
        result=policy.tools['navigate_relative'](
            forward_m=float(delta@np.array([math.cos(actual_yaw),math.sin(actual_yaw)])),
            lateral_m=float(delta@np.array([-math.sin(actual_yaw),math.cos(actual_yaw)])),delta_yaw=control_turn)
        if not retained():
            policy.event('held_door_near_contact_lost',stage=name,step=index,phase=row['phase']);return False
        # Re-solve at the actual body pose, never execute a hypothetical dock's
        # saved joints after navigation error or a partial public False.
        after,aq,_=policy.backend.get_base_pose_world();actual_rotation=Rotation.from_quat(tc.to_xyzw(aq))
        current=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float)
        matrix=np.eye(4);matrix[:3,3]=actual_rotation.inv().apply(hand-np.asarray(after))
        matrix[:3,:3]=(actual_rotation.inv()*hand_rotation).as_matrix();start=4+6*holder
        try:solution=kin.solve(holder,matrix,current[start:start+6],lift,position_tolerance=.003,orientation_tolerance_degrees=3.)
        except RuntimeError as error:
            policy.event('held_door_near_actual_pose_ik_rejected',stage=name,step=index,error=str(error));return False
        if np.max(abs(solution-current[start:start+6]))>.20:return False
        command=current.copy();command[3]=lift;command[start:start+6]=solution
        command[4+6*carrier:10+6*carrier]=full[4+6*carrier:10+6*carrier]
        public=bool(policy.tools['move_to_joint_positions'](command,max_steps=40,settle_steps=6))
        actual,hq=policy.tools['get_current_eef_pose'](arm=holder)
        error=float(np.linalg.norm(np.asarray(actual)-hand));angle=math.degrees((hand_rotation.inv()*Rotation.from_quat(hq)).magnitude())
        holder_feedback_used=False
        if .008<error<=.020 and angle<=5. and retained():
            from fixture_pose_feedback import refine
            holder_feedback_used=True
            feedback_result=refine(policy,hand,hand_rotation.as_quat(),holder,.008,
                fixed_command_state=full)
            actual,hq=policy.tools['get_current_eef_pose'](arm=holder)
            error=float(np.linalg.norm(np.asarray(actual)-hand))
            angle=math.degrees((hand_rotation.inv()*Rotation.from_quat(hq)).magnitude())
            policy.event('held_door_near_holder_feedback',stage=name,step=index,
                stricter_feedback_goal_m=.008,unchanged_actual_holder_gate_m=.010,
                feedback_goal_reached=feedback_result,actual_holder_tcp_error_m=error,
                maximum_normal_command_preload_m=.015,original_model_precision_to_command_goal_m=.003,
                scope='Reuse bounded Task26normal joint feedback. Nominal3mm held-path preflight is unchanged; corrected actuator goal may differ from nominal anchor by<=15mm. Actual original10mm/5degree hand/contact/body/carriage gates remain mandatory.')
        actual_full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float)
        lift_error=abs(float(actual_full[3]-lift));carrier_error=float(np.max(abs(actual_full[4+6*carrier:10+6*carrier]-full[4+6*carrier:10+6*carrier])))
        final_base,_,final_yaw=policy.backend.get_base_pose_world()
        pose_error=float(np.linalg.norm(np.asarray(final_base)[:2]-row['base_world'][:2]));yaw_error=abs(math.atan2(math.sin(final_yaw-desired_yaw),math.cos(final_yaw-desired_yaw)))
        contact=retained();near=policy.near(target)
        policy.event('held_door_near_path_step',stage=name,step=index,phase=row['phase'],navigation=result,
            public_joint_reached=public,holder_feedback_used=holder_feedback_used,manual_desired_yaw_rad=desired_yaw,public_commanded_yaw_rad=control_yaw,
            unchanged_public_yaw_tolerance_deg=3.,manual_goal_compensation_deg=2.0,actual_holder_tcp_error_m=error,actual_holder_orientation_error_deg=angle,
            actual_carriage_error_m=lift_error,actual_carrier_arm_error_rad=carrier_error,
            actual_body_xy_error_m=pose_error,actual_body_yaw_error_rad=yaw_error,
            payload_and_door_retained_and_open=contact,original_near_guard_reached=near)
        if not contact or error>.010 or angle>5. or lift_error>.005 or carrier_error>.035 or pose_error>.012 or yaw_error>math.radians(1.):return False
    policy.backend._settle_robot(6)
    return bool(retained()and policy.near(target))
