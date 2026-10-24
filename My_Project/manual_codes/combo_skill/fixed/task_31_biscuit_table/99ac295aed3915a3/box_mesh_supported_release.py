"""Finish a real box descent instead of skipping a sub-12mm correction."""
import math
import numpy as np
from scipy.spatial.transform import Rotation
from fast_planning_ik import FastPlanningKinematics
import tools_common as tc


def xy_margin(live,receiver):
    inverse=Rotation.from_quat(tc.to_xyzw(receiver['quaternion_wxyz'])).inv()
    centre=receiver['position'];local=inverse.apply(live['corners']-centre)
    bounds=inverse.apply(receiver['corners']-centre)
    return float(min(np.min(local.min(0)[:2]-bounds.min(0)[:2]+.01),
                     np.min(bounds.max(0)[:2]+.01-local.max(0)[:2])))


def finish(policy,obj,target):
    from omni.physx import get_physx_scene_query_interface
    hold=policy.held.get(obj)
    if (not hold or hold.get('release_attempted') or hold.get('bimanual')
            or getattr(policy,'receiver_door_hold',None) or not policy.payload_contact(obj)):return False
    arm=hold['arm'];kin=FastPlanningKinematics();receiver=policy.geometry(target)
    lo,hi=receiver['corners'].min(0),receiver['corners'].max(0)
    for iteration in range(3):
        live=policy.geometry(obj);points=tc.geometry_of(obj)['points'];bottom=float(points[:,2].min())
        origin=live['position'].copy();origin[2]=min(bottom,float(lo[2]))-.002
        # Start below the box and above the receiver floor: the native box
        # can extend5mm below its actual mesh. Do not raycast through payload.
        origin[2]=bottom-.002
        hit=get_physx_scene_query_interface().raycast_closest(tuple(origin),(0.,0.,-1.),float(max(.005,origin[2]-lo[2]+.06)))
        if not hit.get('hit'):return False
        floor=float(hit['position'][2])
        if not float(lo[2])-.02<=floor<=float(hi[2])+.015:return False
        gap=bottom-floor;margin=xy_margin(live,receiver)
        ready=bool(policy.payload_contact(obj) and -.003<=gap<=.006 and margin>=.003)
        policy.event('box_actual_mesh_support_check',object=obj,iteration=iteration,
            authored_mesh_bottom_z=bottom,queried_support_z=floor,actual_mesh_gap_m=gap,
            original_native_xy_margin_m=margin,release_allowed=ready,
            scope='Authored mesh at actual rigid pose plus original physical ray query; not cooked contact export')
        if ready:return True
        if gap<-.003 or gap>.05 or margin<.003:return False
        full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float)
        current,q=policy.tools['get_current_eef_pose'](arm=arm);current=np.asarray(current)
        base,bq,_=policy.backend.get_base_pose_world();rotation=Rotation.from_quat(tc.to_xyzw(bq))
        desired=current+np.array([0.,0.,.001-gap]);start=4+6*arm
        joints=full[start:start+6].copy();rows=[];count=max(1,math.ceil(float(np.linalg.norm(desired-current))/.008))
        for fraction in np.linspace(1/count,1.,count):
            point=current+(desired-current)*fraction;goal=np.eye(4)
            goal[:3,3]=rotation.inv().apply(point-base)
            goal[:3,:3]=(rotation.inv()*Rotation.from_quat(q)).as_matrix()
            try:solution=kin.solve(arm,goal,joints,float(full[3]),position_tolerance=.004,orientation_tolerance_degrees=3.)
            except RuntimeError as error:
                policy.event('box_actual_mesh_descent_unavailable',object=obj,error=str(error));return False
            jump=float(np.max(abs(solution-joints)))
            if jump>.35:return False
            rows.append((point,solution,jump));joints=solution
        for index,(point,joints,jump) in enumerate(rows):
            if not policy.payload_contact(obj):return False
            command=full.copy();command[start:start+6]=joints
            public=bool(policy.tools['move_to_joint_positions'](command,max_steps=100,settle_steps=8))
            actual,aq=policy.tools['get_current_eef_pose'](arm=arm)
            error=float(np.linalg.norm(np.asarray(actual)-point))
            angle=math.degrees((Rotation.from_quat(q).inv()*Rotation.from_quat(aq)).magnitude())
            actual_full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float)
            lift_error=abs(float(actual_full[3]-full[3]));contact=policy.payload_contact(obj)
            policy.event('box_actual_mesh_descent_step',object=obj,iteration=iteration,step=index,
                public_tool_reached=public,actual_tcp_error_m=error,actual_orientation_error_deg=angle,
                fixed_carriage_error_m=lift_error,maximum_arm_joint_step_rad=jump,payload_contact_after=contact)
            if not contact or error>.005 or angle>5. or lift_error>.005:return False
        policy.backend._settle_robot(15)
    return False
