"""Translate a physically held box rearward without the home-pose wrist turn."""
import math
import numpy as np
from scipy.spatial.transform import Rotation
from fast_planning_ik import FastPlanningKinematics
import tools_common as tc


def plan(kin,arm,full,local,orientation,goal):
    """Preflight every waypoint and reject a branch change before moving."""
    full=np.asarray(full,dtype=float);local=np.asarray(local,dtype=float)
    goal=np.asarray(goal,dtype=float);start=4+6*arm
    previous=full[start:start+6].copy()
    count=max(1,math.ceil(float(np.linalg.norm(goal-local))/.015))
    rows=[]
    for fraction in np.linspace(1/count,1.,count):
        point=local+(goal-local)*fraction
        target=np.eye(4);target[:3,3]=point;target[:3,:3]=orientation.as_matrix()
        solution=kin.solve(arm,target,previous,float(full[3]),
            position_tolerance=.002,orientation_tolerance_degrees=3.)
        change=float(np.max(np.abs(solution-previous)))
        if change>.30:raise RuntimeError('Box translation arm branch change exceeds0.30rad')
        command=full.copy();command[start:start+6]=solution
        rows.append(dict(command=command,point=point,max_joint_step_rad=change))
        previous=solution
    return rows


def tuck(policy):
    obj='biscuit'
    if obj not in policy.held or not policy.payload_contact(obj):return False
    hold=policy.held[obj];arm=hold['arm']
    origin,base_q,_=policy.backend.get_base_pose_world()
    origin=np.asarray(origin);rotation=Rotation.from_quat(tc.to_xyzw(base_q))
    tcp,q=policy.tools['get_current_eef_pose'](arm=arm)
    local=rotation.inv().apply(np.asarray(tcp)-origin)
    orientation=rotation.inv()*Rotation.from_quat(q)
    hold['carrier_orientation_in_base_xyzw']=orientation.as_quat()
    if local[0]<=.365:
        policy.event('box_fixed_orientation_compact',object=obj,arm=arm,
            already_compact=True,actual_tcp_in_base=local,contact_after=True)
        return True
    full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float)
    kin=FastPlanningKinematics();selected=None
    for forward in (.36,.40,.44):
        if forward>=local[0]-.01:continue
        goal=local.copy();goal[0]=forward
        try:rows=plan(kin,arm,full,local,orientation,goal)
        except RuntimeError as error:
            policy.event('box_fixed_orientation_tuck_preflight',object=obj,arm=arm,
                target_tcp_in_base=goal,all_waypoints_feasible=False,error=str(error))
            continue
        policy.event('box_fixed_orientation_tuck_preflight',object=obj,arm=arm,
            target_tcp_in_base=goal,all_waypoints_feasible=True,waypoints=len(rows),
            max_joint_step_rad=max(row['max_joint_step_rad']for row in rows),
            fixed_lift_m=float(full[3]),model_position_tolerance_m=.002,
            model_orientation_tolerance_deg=3.,collision_checked=False)
        selected=rows;break
    if selected is None:return False
    before=policy.geometry(obj)['root'].copy()
    desired_hand=rotation*orientation
    for index,row in enumerate(selected,1):
        if not policy.payload_contact(obj):return False
        reached=bool(policy.tools['move_to_joint_positions'](row['command'],max_steps=100,settle_steps=8))
        actual,actual_q=policy.tools['get_current_eef_pose'](arm=arm)
        position_error=float(np.linalg.norm(np.asarray(actual)-(origin+rotation.apply(row['point']))))
        angle=math.degrees((desired_hand.inv()*Rotation.from_quat(actual_q)).magnitude())
        actual_lift=float(policy.tools['get_current_joint_positions']()[3])
        contact=policy.payload_contact(obj)
        policy.event('box_fixed_orientation_tuck_step',object=obj,arm=arm,step=index,
            segments=len(selected),tool_reached=reached,actual_tcp_error_m=position_error,
            actual_orientation_error_deg=angle,payload_contact_after=contact,
            actual_lift_m=actual_lift,commanded_lift_m=float(full[3]))
        if not contact or position_error>.010 or angle>5. or abs(actual_lift-full[3])>.010:return False
    policy.event('box_fixed_orientation_compact',object=obj,arm=arm,
        already_compact=False,before_root=before,after_root=policy.geometry(obj)['root'],
        fingers_opened=False,orientation_preserved_in_base=True,
        carrier_orientation_in_base_xyzw=hold['carrier_orientation_in_base_xyzw'])
    return policy.payload_contact(obj)
