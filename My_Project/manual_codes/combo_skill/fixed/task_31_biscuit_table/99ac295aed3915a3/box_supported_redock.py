"""Bounded ordinary base motion before a strictly checked box descent."""
import math
import numpy as np
from scipy.spatial.transform import Rotation
from fast_planning_ik import FastPlanningKinematics
import tools_common as tc


def plan(kin,full,arm,origin,rotation,tcp,centre,quaternion,desired,delta):
    """Hold carriage and wrist, realign XY, then descend in15mm steps."""
    future=np.asarray(origin)+np.asarray(delta);start=np.asarray(tcp)+delta
    lower=np.asarray(tcp)+np.asarray(desired)-centre
    upper=lower.copy();upper[2]=tcp[2]
    q=np.asarray(full)[4+6*arm:10+6*arm].copy();rows=[]
    orientation=rotation.inv()*Rotation.from_quat(quaternion)
    for phase,goal in enumerate((upper,lower)):
        count=max(1,math.ceil(float(np.linalg.norm(goal-start))/.015))
        for fraction in np.linspace(1/count,1.,count):
            point=start+(goal-start)*fraction
            target=np.eye(4);target[:3,3]=rotation.inv().apply(point-future)
            target[:3,:3]=orientation.as_matrix()
            solution=kin.solve(arm,target,q,float(full[3]),position_tolerance=.004,orientation_tolerance_degrees=3.)
            jump=float(np.max(np.abs(solution-q)))
            if jump>.35:raise RuntimeError('Supported box arm branch exceeds0.35rad')
            command=np.asarray(full).copy();command[4+6*arm:10+6*arm]=solution
            rows.append(dict(command=command,point=point,phase=phase,joint_step_rad=jump));q=solution
        start=goal
    return rows


def recover(policy,obj,target):
    from omni.physx import get_physx_scene_query_interface
    hold=policy.held.get(obj)
    if not hold or hold.get('release_attempted')or not policy.payload_contact(obj):return False
    if getattr(policy,'receiver_door_hold',None)or hold.get('bimanual'):return False
    arm=hold['arm'];kin=FastPlanningKinematics();receiver=policy.geometry(target)
    canonical=hold.get('carrier_orientation_in_base_xyzw')
    if canonical is None:return False
    def snapshot():
        live=policy.geometry(obj);base,bq,yaw=policy.backend.get_base_pose_world()
        tcp,q=policy.tools['get_current_eef_pose'](arm=arm)
        rotation=Rotation.from_quat(tc.to_xyzw(bq))
        return dict(live=live,base=np.asarray(base),yaw=yaw,rotation=rotation,tcp=np.asarray(tcp),
            quaternion=(rotation*Rotation.from_quat(canonical)).as_quat(),
            full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float))
    state=snapshot();live=state['live'];bottom=float(live['corners'][:,2].min())
    lo,hi=receiver['corners'].min(0),receiver['corners'].max(0)
    # Lateral motion must occur above the receiving rim, before any opening.
    if bottom<float(hi[2])+.010:return False
    start=live['position'].copy();start[2]=bottom-.02
    hit=get_physx_scene_query_interface().raycast_closest(tuple(start),(0.,0.,-1.),float(start[2]-lo[2]+.06))
    if not hit.get('hit'):return False
    floor=float(hit['position'][2])
    if not float(lo[2])-.02<=floor<=float(hi[2])+.015:return False
    original_centre=live['position'].copy();desired=original_centre.copy()
    desired[2]-=max(0.,bottom-floor-.006)
    attempts=[];chosen=None
    # Whole trajectories are checked before each hypothetical ordinary move.
    for forward,lateral in((-.03,0.),(-.04,0.),(-.03,-.02),(-.03,.02),(.0,-.03),(.0,.03),(-.06,0.)):
        yaw=state['yaw'];delta=np.array([math.cos(yaw)*forward-math.sin(yaw)*lateral,
            math.sin(yaw)*forward+math.cos(yaw)*lateral,0.])
        pose=state['base']+delta
        if not policy.backend.navigation_pose_is_free([*pose[:2],yaw],footprint_scope='body'):continue
        try:
            rows=plan(kin,state['full'],arm,state['base'],state['rotation'],state['tcp'],
                state['live']['position'],state['quaternion'],desired,delta)
        except RuntimeError as error:
            attempts.append(dict(forward_m=forward,lateral_m=lateral,error=str(error)));continue
        chosen=(forward,lateral,rows);break
    if chosen is None:
        policy.event('box_supported_redock_unavailable',object=obj,attempts=attempts);return False
    forward,lateral,predicted=chosen
    result=policy.tools['navigate_relative'](forward_m=forward,lateral_m=lateral)
    if not policy.payload_contact(obj):return False
    after=snapshot();actual_translation=float(np.linalg.norm(after['base'][:2]-state['base'][:2]))
    # Actual navigation (including a partial False) is never equated with the
    # proposal: re-plan both entire arm phases at its actual measured pose.
    try:
        rows=plan(kin,after['full'],arm,after['base'],after['rotation'],after['tcp'],
            after['live']['position'],after['quaternion'],desired,np.zeros(3))
    except RuntimeError as error:
        policy.event('box_supported_actual_dock_rejected',object=obj,navigation=result,
            actual_translation_m=actual_translation,error=str(error));return False
    policy.event('box_supported_redock_preflight',object=obj,target=target,navigation=result,
        actual_translation_m=actual_translation,requested_forward_m=forward,requested_lateral_m=lateral,
        actual_waypoints=len(rows),maximum_arm_joint_step_rad=max(x['joint_step_rad']for x in rows),
        model_position_tolerance_m=.004,actual_position_acceptance_m=.005,actual_support_z=floor,
        original_native_predicate_unchanged=True,full_arm_collision_preflight=False)
    desired_orientation=Rotation.from_quat(after['quaternion']);lift=float(after['full'][3])
    for i,row in enumerate(rows):
        if not policy.payload_contact(obj):return False
        command=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float).copy()
        command[3]=lift;command[4+6*arm:10+6*arm]=row['command'][4+6*arm:10+6*arm]
        public=bool(policy.tools['move_to_joint_positions'](command,max_steps=100,settle_steps=8))
        tcp,q=policy.tools['get_current_eef_pose'](arm=arm)
        distance=float(np.linalg.norm(np.asarray(tcp)-row['point']))
        angle=math.degrees((desired_orientation.inv()*Rotation.from_quat(q)).magnitude())
        actual_lift=float(policy.tools['get_current_joint_positions']()[3]);contact=policy.payload_contact(obj)
        policy.event('box_supported_redock_arm_step',object=obj,step=i,phase=row['phase'],
            public_tool_reached=public,actual_tcp_error_m=distance,actual_orientation_error_deg=angle,
            actual_lift_m=actual_lift,commanded_lift_m=lift,payload_contact_after=contact)
        if not contact or distance>.005 or angle>5. or abs(actual_lift-lift)>.005:return False
    policy.backend._settle_robot(15)
    end=policy.geometry(obj);gap=float(end['corners'][:,2].min())-floor
    inside=bool(np.all(end['corners'][:,:2].min(0)>=lo[:2]-.005)
        and np.all(end['corners'][:,:2].max(0)<=hi[:2]+.005))
    xy_error=float(np.linalg.norm(end['position'][:2]-desired[:2]));contact=policy.payload_contact(obj)
    valid=bool(contact and inside and -.005<=gap<=.015 and xy_error<=.012)
    policy.event('box_supported_redock_ready',object=obj,target=target,native_bbox_support_gap_m=gap,
        centre_xy_error_m=xy_error,inside_original_manual_xy_region=inside,payload_contact_after=contact,
        release_allowed=valid,original_native_predicate_unchanged=True)
    return valid
