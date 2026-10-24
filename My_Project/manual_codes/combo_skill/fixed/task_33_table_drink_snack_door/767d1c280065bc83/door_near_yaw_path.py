"""Preflight a whole body turn and approach while retaining the door TCP."""
import math
import numpy as np
from scipy.spatial.transform import Rotation


def fine_turn_command(turn,phase):
    """Stay inside original1deg gate or request the smallest public turn."""
    deadband=.75 if phase=='approach'else .55
    if abs(turn)<=math.radians(deadband):return 0.
    request=3.5 if phase=='turn'and abs(turn)>math.radians(1.)else 3.05
    return math.copysign(math.radians(request),turn)


def approach_goal(origin,corners,quaternion,margin=.55):
    q=Rotation.from_quat(quaternion);yaw=math.atan2(q.as_matrix()[1,0],q.as_matrix()[0,0])
    rotation=Rotation.from_euler('z',yaw);centre=np.mean(corners,axis=0)
    local=rotation.inv().apply(corners-centre);point=rotation.inv().apply(origin-centre)
    nearest=point.copy();nearest[:2]=np.clip(point[:2],local.min(0)[:2],local.max(0)[:2])
    offset=point-nearest;offset[2]=0.;distance=float(np.linalg.norm(offset))
    goal=np.asarray(origin).copy()
    if distance>margin:goal+=rotation.apply(-offset*(distance-margin)/distance)
    return goal,distance


def plan(kin,full,holder,origin,base_rotation,hand,hand_rotation,corners,target_quaternion,delta_yaw,planning_distance=.55,angle_step_degrees=1.5,translation_step_m=.015):
    goal,distance=approach_goal(origin,corners,target_quaternion,margin=planning_distance)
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
        count=max(1,math.ceil(abs(delta_yaw)/math.radians(angle_step_degrees)))
        for turn in np.linspace(delta_yaw/count,delta_yaw,count):append(origin,turn,'turn')
    count=max(1,math.ceil(float(np.linalg.norm(goal-origin))/translation_step_m))
    for fraction in np.linspace(1/count,1.,count):append(origin+(goal-origin)*fraction,delta_yaw,'approach')
    return dict(rows=rows,goal=goal,starting_near_distance_m=distance,delta_yaw_rad=delta_yaw)


def _recover(policy,name,spec):
    """Use ordinary body moves and measured door-arm corrections."""
    import tools_common as tc
    from fast_planning_ik import FastPlanningKinematics
    hold=getattr(policy,'receiver_door_hold',None)
    if not hold or len(policy.held)!=1:return False
    obj=next(iter(policy.held));carrier=policy.held[obj]['arm'];holder=hold['arm']
    if carrier==holder or policy.held[obj].get('release_attempted'):return False
    def retained():
        payload=bool(policy.payload_contact(obj));door_contact=bool(policy.contact_on(holder,hold['object'],require_closed=True));opened=bool(policy.receiver_live_open(name))
        valid=bool(payload and door_contact and opened)
        if not valid and policy.task.TASK_KEY=='Task_33_table_drink_snack_door':
            policy.event('near_original_retention_components',payload_contact=payload,holder_named_door_contact=door_contact,original_door_open=opened,
                original_carrier_gripper=policy.backend.get_gripper_diagnostic_snapshot(carrier),original_holder_gripper=policy.backend.get_gripper_diagnostic_snapshot(holder))
        return valid
    if not retained():return False
    target=policy.task.STAGES[spec['near']]['object']
    if policy.near(target):return True
    hand,quaternion=policy.receiver_support_pose();hand=np.asarray(hand);hand_rotation=Rotation.from_quat(quaternion)
    origin,bq,yaw=policy.backend.get_base_pose_world();origin=np.asarray(origin);rotation=Rotation.from_quat(tc.to_xyzw(bq))
    full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float);lift=float(full[3])
    receiver=policy.geometry(target);payload=policy.geometry(obj);kin=FastPlanningKinematics();selected=None;failures=[]
    planning_distance=.575 if policy.task.TASK_KEY=='Task_33_table_drink_snack_door' else .55
    if policy.task.TASK_KEY=='Task_33_table_drink_snack_door':
        from near_carrier_world import choose
        prepared=choose(policy,name,obj,holder,carrier,hand,hand_rotation,kin)
        if prepared is None:return False
        selected=prepared['selected'];full=prepared['full'];origin=prepared['origin']
        rotation=prepared['rotation'];yaw=prepared['yaw'];kin=prepared['kin']
    else:
        for degrees in [0.,-15.,15.,-30.,30.,-45.,45.,-60.,60.,-90.,90.,-120.,120.]:
            try:proposal=plan(kin,full,holder,origin,rotation,hand,hand_rotation,
                receiver['corners'],tc.to_xyzw(receiver['quaternion_wxyz']),math.radians(degrees),planning_distance=planning_distance)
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
        planning_distance_m=planning_distance,original_native_near_m=policy.task.STAGES[spec['near']].get('max_distance',.6),
        original_model_position_tolerance_m=.003,maximum_holder_joint_step_rad=max(x['joint_step_rad']for x in selected['rows']),
        original_body_map_checked=True,carried_payload_collision_sweep_proven=False,
        full_arm_collision_preflight=False,original_native_predicate_unchanged=True)
    for index,row in enumerate(selected['rows']):
        if not retained():return False
        if policy.task.TASK_KEY=='Task_33_table_drink_snack_door':
            from near_carrier_world import actual_clear
            if not actual_clear(policy,obj,carrier,kin):return False
        base,_,actual_yaw=policy.tools['get_robot_position']();base=np.asarray(base)
        desired_yaw=yaw+row['relative_yaw_rad'];delta=row['base_world'][:2]-base[:2]
        turn=math.atan2(math.sin(desired_yaw-actual_yaw),math.cos(desired_yaw-actual_yaw))
        fine=policy.task.TASK_KEY=='Task_33_table_drink_snack_door'
        yaw_compensation=2.
        control_turn=turn+(math.copysign(math.radians(yaw_compensation),turn) if abs(turn)>math.radians(.05)else 0.)
        if fine:
            control_turn=fine_turn_command(turn,row['phase'])
            yaw_compensation=math.degrees(abs(control_turn)-abs(turn))if control_turn else 0.
        commanded_xy=row['base_world'][:2].copy()
        if fine and row['phase']=='approach'and np.linalg.norm(delta)>.0005:
            commanded_xy+=.009*delta/np.linalg.norm(delta)
        command_delta=commanded_xy-base[:2]
        control_yaw=actual_yaw+control_turn
        if not policy.backend.navigation_pose_is_free([*commanded_xy,control_yaw],footprint_scope='body'):return False
        result=policy.tools['navigate_relative'](
            forward_m=float(command_delta@np.array([math.cos(actual_yaw),math.sin(actual_yaw)])),
            lateral_m=float(command_delta@np.array([-math.sin(actual_yaw),math.cos(actual_yaw)])),delta_yaw=control_turn)
        if not retained():
            policy.event('held_door_near_contact_lost',stage=name,step=index,phase=row['phase']);return False
        if policy.task.TASK_KEY=='Task_33_table_drink_snack_door'and not actual_clear(policy,obj,carrier,kin):return False
        # Re-solve at the actual body pose, never execute a hypothetical dock's
        # saved joints after navigation error or a partial public False.
        after,aq,_=policy.backend.get_base_pose_world();actual_rotation=Rotation.from_quat(tc.to_xyzw(aq))
        current=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float)
        matrix=np.eye(4);matrix[:3,3]=actual_rotation.inv().apply(hand-np.asarray(after))
        matrix[:3,:3]=(actual_rotation.inv()*hand_rotation).as_matrix();start=4+6*holder
        try:solution=kin.solve(holder,matrix,current[start:start+6],lift,position_tolerance=.003,orientation_tolerance_degrees=3.)
        except RuntimeError as error:
            policy.event('held_door_near_actual_pose_ik_rejected',stage=name,step=index,error=str(error));return False
        original_jump=float(np.max(abs(solution-current[start:start+6])))
        if original_jump>.20 and policy.task.TASK_KEY=='Task_33_table_drink_snack_door':
            from held_path_continuity_ik import ContinuityBoundedKinematics
            local=ContinuityBoundedKinematics()
            try:solution=local.solve(holder,matrix,current[start:start+6],lift,position_tolerance=.003,orientation_tolerance_degrees=3.)
            except RuntimeError as error:
                policy.event('held_door_near_actual_continuity_rejected',stage=name,step=index,original_joint_jump_rad=original_jump,error=str(error));return False
            policy.event('held_door_near_actual_continuity_refined',stage=name,step=index,original_joint_jump_rad=original_jump,local_joint_jump_rad=float(np.max(abs(solution-current[start:start+6]))),local_search_radius_rad=.199,original_model_position_tolerance_m=.003,original_orientation_tolerance_deg=3.,attempts=local.local_branch_attempts)
        if np.max(abs(solution-current[start:start+6]))>.20:
            policy.event('held_door_near_actual_branch_rejected',stage=name,step=index,original_joint_jump_rad=original_jump);return False
        command=current.copy();command[3]=lift;command[start:start+6]=solution
        command[4+6*carrier:10+6*carrier]=full[4+6*carrier:10+6*carrier]
        public=bool(policy.tools['move_to_joint_positions'](command,max_steps=8 if fine else 40,settle_steps=3 if fine else 6))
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
            unchanged_public_yaw_tolerance_deg=3.,manual_turn_deadband_deg=(.75 if row['phase']=='approach'else .55)if fine else None,manual_public_relative_turn_deg=math.degrees(control_turn),manual_goal_compensation_deg=yaw_compensation,manual_commanded_xy=commanded_xy,manual_translation_goal_compensation_m=.009 if fine and row['phase']=='approach'else 0.,actual_holder_tcp_error_m=error,actual_holder_orientation_error_deg=angle,
            actual_carriage_error_m=lift_error,actual_carrier_arm_error_rad=carrier_error,
            actual_body_xy_error_m=pose_error,actual_body_yaw_error_rad=yaw_error,
            payload_and_door_retained_and_open=contact,original_near_guard_reached=near)
        if not contact or error>.010 or angle>5. or lift_error>.005 or carrier_error>.035 or pose_error>.012 or yaw_error>math.radians(1.):return False
    policy.backend._settle_robot(6)
    if policy.task.TASK_KEY=='Task_33_table_drink_snack_door':
        samples=[];stable=True
        for _ in range(15):
            if not retained()or not policy.near(target):stable=False;break
            policy.backend._settle_robot(1)
            actual,q=policy.tools['get_current_eef_pose'](arm=holder)
            error=float(np.linalg.norm(np.asarray(actual)-hand))
            angle=math.degrees((hand_rotation.inv()*Rotation.from_quat(q)).magnitude())
            observed=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float)
            lift_error=abs(float(observed[3]-lift));carrier_error=float(np.max(abs(observed[4+6*carrier:10+6*carrier]-full[4+6*carrier:10+6*carrier])))
            contact=retained();near=policy.near(target)
            samples.append(dict(sim_step=int(policy.backend._sim_step_count),actual_holder_global_error_m=error,
                actual_holder_orientation_error_deg=angle,actual_carriage_error_m=lift_error,
                actual_carrier_joint_error_rad=carrier_error,actual_payload_and_door_retained_and_open=contact,
                original_near_guard=near,original_holder_gripper=policy.backend.get_gripper_diagnostic_snapshot(holder)))
            if not contact or not near or error>.010 or angle>5. or lift_error>.005 or carrier_error>.035:stable=False;break
        policy.event('global_holder_post_redock_stability',stage=name,stable=stable,
            observed_normal_control_steps=len(samples),required_control_steps=15,
            normal_control_dt_s=float(policy.backend.env.step_dt),samples=samples,
            scope='Normal15control-step hold after actual redock, same immutable holder anchor/carriage/carrier commands. Original10mm/5degree hand,5mm carriage,.035rad carrier/contact/open/Near gates. No added forces, native or pose/velocity writes. Any-finger contact remains observed, not automatic bilateral-grip proof.')
        return bool(stable and len(samples)==15 and retained()and policy.near(target))
    return bool(retained()and policy.near(target))


def recover(policy,name,spec):
    if policy.task.TASK_KEY=='Task_33_table_drink_snack_door'and getattr(policy,'receiver_door_hold',None):
        from original_arm_contacts import observe
        with observe(policy):return _recover(policy,name,spec)
    return _recover(policy,name,spec)
