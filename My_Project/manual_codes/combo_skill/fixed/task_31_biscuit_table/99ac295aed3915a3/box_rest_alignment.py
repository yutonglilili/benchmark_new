"""Align a held rectangular carton with the tray before lowering."""
import math
import numpy as np
from scipy.spatial.transform import Rotation
from fast_planning_ik import FastPlanningKinematics
import tools_common as tc


def plan(kin,full,arm,origin,base_rotation,tcp,hand,live,receiver):
    pivot=np.asarray(live['position']);body=Rotation.from_quat(tc.to_xyzw(live['quaternion_wxyz']))
    tray=Rotation.from_quat(tc.to_xyzw(receiver['quaternion_wxyz']))
    bounds=tray.inv().apply(receiver['corners']-receiver['position']);extent=np.ptp(bounds,axis=0)
    xy=receiver['corners'][:,:2]-np.mean(receiver['corners'][:,:2],axis=0)
    _,vectors=np.linalg.eigh(xy.T@xy);forward=np.r_[vectors[:,-1],0.]
    choices=[];errors=[];start=4+6*arm;floor=float(receiver['corners'][:,2].max())+.020
    from box_tray_support_geometry import fit
    support_cache={}
    centered=tray.inv().apply(live['corners']-pivot)
    current_margin=float(np.min((extent[:2]-np.ptp(centered,axis=0)[:2])/2+.01))
    if (abs(float(body.apply([0.,0.,1.])[2]))>=math.cos(math.radians(5.)) and current_margin>=.015
            and fit(live,receiver,Rotation.identity())['supported']):
        return dict(rows=[],pivot=pivot,pivot_mode='no_motion',coupled_carriage=False,alignment_mode='already_level',
            goal_body_quaternion_xyzw=body.as_quat(),rotation_degrees=0.,tray_long_axis_world=forward,
            predicted_centered_native_xy_margin_m=current_margin)
    projected=body.apply([1.,0.,0.]);projected[2]=0.
    headings=[]
    if np.linalg.norm(projected)>.2:
        current_heading=projected/np.linalg.norm(projected)
        headings.append(('level_current_yaw',current_heading))
        for degrees in (15.,-15.,30.,-30.,45.,-45.,60.,-60.,75.,-75.,90.):
            heading=Rotation.from_euler('z',degrees,degrees=True).apply(current_heading)
            headings.append(('intermediate_yaw_'+str(degrees),heading))
    headings.append(('tray_long_axis',forward))
    # Prefer a small leveling turn when it leaves at least20mm original
    # footprint reserve; a long yaw turn adds avoidable grip disturbance.
    level=Rotation.from_euler('z',math.atan2(float(projected[1]),float(projected[0])))
    leveling_delta=level*body.inv();leveled=tray.inv().apply(leveling_delta.apply(live['corners']-pivot))
    leveling_margin=float(np.min((extent[:2]-np.ptp(leveled,axis=0)[:2])/2+.01))
    if leveling_margin>=.020:headings.sort(key=lambda row:row[0]!='level_current_yaw')
    for kind,heading in headings:
        for direction in [1.,-1.]:
            for up in [1.,-1.]:
                x=direction*heading;z=np.array([0.,0.,up]);goal=Rotation.from_matrix(np.column_stack((x,np.cross(z,x),z)))
                delta=goal*body.inv();choices.append((kind,delta.magnitude(),goal,delta))
    attempts=[(mode,*choice)for kind,_ in headings for mode in [False,True]
              for choice in sorted([c for c in choices if c[0]==kind],key=lambda x:x[1])]
    for coupled,kind,angle,goal,delta in attempts:
        final=tray.inv().apply(delta.apply(live['corners']-pivot))
        margin=float(np.min((extent[:2]-np.ptp(final,axis=0)[:2])/2+.01))
        if margin<.015:continue
        key=tuple(np.round(goal.as_quat(),12))
        if key not in support_cache:support_cache[key]=fit(live,receiver,delta)
        support=support_cache[key]
        if not support['supported']:continue
        for pivot_name,axis_point in [('native_centre',pivot),('fixed_tcp',tcp)]:
            count=max(1,math.ceil(angle/math.radians(5.)));q=full[start:start+6].copy();lift=float(full[3]);rows=[];failure=None
            for fraction in np.linspace(1/count,1.,count):
                turn=Rotation.from_rotvec(delta.as_rotvec()*fraction);orientation=turn*hand
                point=axis_point+turn.apply(tcp-axis_point);corners=axis_point+turn.apply(live['corners']-axis_point)
                if float(corners[:,2].min())<floor:failure='Turn not above receiver rim+20mm';break
                target=np.eye(4);target[:3,3]=base_rotation.inv().apply(point-origin)
                target[:3,:3]=(base_rotation.inv()*orientation).as_matrix()
                try:
                    if coupled:
                        solution,next_lift=kin.solve_arm_and_lift(arm,target,q,lift,position_tolerance=.004,orientation_tolerance_degrees=3.)
                    else:
                        solution=kin.solve(arm,target,q,lift,position_tolerance=.004,orientation_tolerance_degrees=3.)
                        next_lift=lift
                    jump=float(np.max(abs(solution-q)))
                    if jump>.30:raise RuntimeError('Rest alignment arm branch>.30rad')
                    if abs(next_lift-lift)>.025:raise RuntimeError('Rest alignment carriage step>25mm')
                except RuntimeError as error:failure=str(error);break
                rows.append(dict(point=point,quaternion=orientation.as_quat(),joints=solution,joint_step_rad=jump,
                    commanded_lift_m=next_lift,lift_step_m=abs(next_lift-lift),predicted_native_centre=axis_point+turn.apply(pivot-axis_point)));q=solution;lift=next_lift
            if failure:errors.append(pivot_name+': '+failure);continue
            return dict(rows=rows,pivot=pivot,pivot_mode=pivot_name,coupled_carriage=coupled,alignment_mode=kind,authored_flat_support_fit=support,goal_body_quaternion_xyzw=goal.as_quat(),
                rotation_degrees=math.degrees(angle),tray_long_axis_world=forward,predicted_centered_native_xy_margin_m=margin)
    raise RuntimeError('No complete held carton rest alignment: '+str(errors))


def align_once(policy,obj,target):
    if obj not in policy.held or not policy.payload_contact(obj):return False
    hold=policy.held[obj]
    if hold.get('box_rest_aligned'):return True
    if hold.get('release_attempted')or hold.get('bimanual')or getattr(policy,'receiver_door_hold',None):return False
    arm=hold['arm'];full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float)
    tcp,q=policy.tools['get_current_eef_pose'](arm=arm);base,bq,_=policy.backend.get_base_pose_world()
    receiver=policy.geometry(target);live=policy.geometry(obj)
    from live_geometry import live_triangles
    _,payload_triangles=live_triangles(policy.task.MOVABLE[obj],live)
    live['mesh_points']=np.unique(payload_triangles.reshape(-1,3),axis=0)
    _,receiver['support_triangles']=live_triangles(policy.task.TARGETS[target],receiver)
    try:result=plan(FastPlanningKinematics(),full,arm,np.asarray(base),Rotation.from_quat(tc.to_xyzw(bq)),np.asarray(tcp),Rotation.from_quat(q),live,receiver)
    except RuntimeError as error:
        policy.event('box_rest_alignment_unavailable',object=obj,error=str(error));return False
    policy.event('box_rest_alignment_complete_preflight',object=obj,waypoints=len(result['rows']),
        rotation_degrees=result['rotation_degrees'],tray_long_axis_world=result['tray_long_axis_world'],alignment_mode=result['alignment_mode'],pivot_mode=result['pivot_mode'],
        predicted_centered_native_xy_margin_m=result['predicted_centered_native_xy_margin_m'],
        goal_body_quaternion_xyzw=result['goal_body_quaternion_xyzw'],full_arm_collision_preflight=False,
        coupled_carriage=result['coupled_carriage'],maximum_carriage_step_m=max((x['lift_step_m']for x in result['rows']),default=0.),
        original_model_precision_m=.004,actual_tcp_gate_m=.005,
        authored_flat_support_fit=result.get('authored_flat_support_fit'),
        cooked_contact_or_native_success_not_proven=True)
    lift=float(full[3]);start=4+6*arm
    for index,row in enumerate(result['rows']):
        if not policy.payload_contact(obj):return False
        command=full.copy();command[3]=row['commanded_lift_m'];command[start:start+6]=row['joints']
        public=bool(policy.tools['move_to_joint_positions'](command,max_steps=100,settle_steps=8))
        actual,aq=policy.tools['get_current_eef_pose'](arm=arm)
        error=float(np.linalg.norm(np.asarray(actual)-row['point']))
        angle=math.degrees((Rotation.from_quat(row['quaternion']).inv()*Rotation.from_quat(aq)).magnitude())
        measured=float(policy.tools['get_current_joint_positions']()[3]);contact=policy.payload_contact(obj)
        live=policy.geometry(obj);pivot_error=float(np.linalg.norm(live['position']-row['predicted_native_centre']))
        clear=float(live['corners'][:,2].min())>=float(receiver['corners'][:,2].max())+.020
        policy.event('box_rest_alignment_step',object=obj,step=index,public_tool_reached=public,
            actual_tcp_error_m=error,actual_orientation_error_deg=angle,commanded_carriage_error_m=abs(measured-row['commanded_lift_m']),
            payload_pivot_error_m=pivot_error,payload_contact_after=contact,above_rim_margin=clear)
        if not contact or error>.005 or angle>5. or abs(measured-row['commanded_lift_m'])>.005 or pivot_error>.015 or not clear:return False
    actual=Rotation.from_quat(tc.to_xyzw(policy.geometry(obj)['quaternion_wxyz']))
    angle=math.degrees((Rotation.from_quat(result['goal_body_quaternion_xyzw']).inv()*actual).magnitude())
    policy.event('box_rest_alignment_ready',object=obj,actual_body_goal_error_deg=angle,payload_contact_after=policy.payload_contact(obj))
    if angle>5. or not policy.payload_contact(obj):return False
    policy.remember_carrier_orientation(obj);hold['box_rest_aligned']=True
    return True


def align(policy,obj,target):
    """Stopped slips require a fresh real body/hand binding, never old rows."""
    from live_geometry import live_triangles
    from box_tray_support_geometry import fit
    for attempt in range(3):
        if obj not in policy.held or not policy.payload_contact(obj):return False
        before=int(policy.backend._sim_step_count)
        reached=align_once(policy,obj,target)
        if reached:
            live=policy.geometry(obj);receiver=policy.geometry(target)
            _,triangles=live_triangles(policy.task.MOVABLE[obj],live)
            live['mesh_points']=np.unique(triangles.reshape(-1,3),axis=0)
            _,receiver['support_triangles']=live_triangles(policy.task.TARGETS[target],receiver)
            actual_fit=fit(live,receiver,Rotation.identity())
            policy.event('box_rest_measured_final_support_fit',object=obj,attempt=attempt,
                actual_authored_support_fit=actual_fit,
                original_physical_support_queries_still_required=True)
            if actual_fit['supported']:return True
            # This is manual planning bookkeeping only. No native milestone,
            # pose, velocity or cached world geometry is changed.
            policy.held[obj].pop('box_rest_aligned',None)
        moved=int(policy.backend._sim_step_count)>before
        hold=policy.held.get(obj)
        live=policy.geometry(obj);receiver=policy.geometry(target)
        clear=float(live['corners'][:,2].min())>=float(receiver['corners'][:,2].max())+.020
        contact=bool(hold and policy.payload_contact(obj))
        can_replan=bool(moved and hold and not hold.get('release_attempted')
            and not hold.get('bimanual')and not getattr(policy,'receiver_door_hold',None)
            and contact and clear)
        policy.event('box_rest_measured_replan',object=obj,attempt=attempt,
            original_attempt_reached=reached,physics_moved=moved,
            named_finger_contact_remains=contact,above_original_rim_20mm=clear,
            replan_allowed=can_replan and attempt<2,
            scope='A failed original15mm pivot/5mm TCP/5degree body check stays failed. Replan remaining goal from actual body and hand after real motion, at most3attempts; no stale remaining rows or relaxed gates.')
        if not can_replan:return False
    return False
