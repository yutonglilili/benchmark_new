"""Use ordinary base translation to make a low box descent reachable."""
import math
import numpy as np
from scipy.spatial.transform import Rotation
from fast_planning_ik import FastPlanningKinematics
from box_supported_redock import plan
from box_mesh_supported_release import xy_margin
import tools_common as tc

def near_candidate(point,receiver,limit=.575):
    q=receiver['quaternion_wxyz'];w,x,y,z=q
    yaw=math.atan2(2.*(w*z+x*y),1.-2.*(y*y+z*z))
    rotation=Rotation.from_euler('z',yaw).inv()
    centre=np.asarray(receiver['position']);corners=rotation.apply(receiver['corners']-centre)
    local=rotation.apply(np.r_[point,centre[2]]-centre)[:2]
    gap=np.maximum(corners[:,:2].min(0)-local,local-corners[:,:2].max(0)).clip(0.)
    return bool(np.linalg.norm(gap)<=limit)



def recover(policy,obj,target):
    from omni.physx import get_physx_scene_query_interface
    hold=policy.held.get(obj)
    if not hold or hold.get('release_attempted')or hold.get('bimanual')or getattr(policy,'receiver_door_hold',None)or not policy.payload_contact(obj):return False
    arm=hold['arm'];kin=FastPlanningKinematics();receiver=policy.geometry(target)
    def snapshot():
        live=policy.geometry(obj);base,bq,yaw=policy.backend.get_base_pose_world()
        tcp,q=policy.tools['get_current_eef_pose'](arm=arm)
        return dict(live=live,base=np.asarray(base),yaw=yaw,rotation=Rotation.from_quat(tc.to_xyzw(bq)),tcp=np.asarray(tcp),quaternion=np.asarray(q),full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float))
    state=snapshot();live=state['live'];points=tc.geometry_of(obj)['points'];bottom=float(points[:,2].min())
    lo,hi=receiver['corners'].min(0),receiver['corners'].max(0)
    if bottom<float(hi[2])+.010:return False
    origin=receiver['position'].copy();origin[2]=bottom-.020
    hit=get_physx_scene_query_interface().raycast_closest(tuple(origin),(0.,0.,-1.),float(max(.005,origin[2]-lo[2]+.06)))
    if not hit.get('hit'):return False
    floor=float(hit['position'][2])
    if not float(lo[2])-.02<=floor<=float(hi[2])+.015:return False
    desired=receiver['position'].copy();desired[2]=floor+live['position'][2]-bottom+.001
    proposed=dict(live);proposed['corners']=live['corners']+desired-live['position']
    if xy_margin(proposed,receiver)<.015:return False
    yaw=state['yaw'];forward_axis=np.array([math.cos(yaw),math.sin(yaw),0.]);left_axis=np.array([-math.sin(yaw),math.cos(yaw),0.])
    attempts=[];filtered=[];chosen=None
    for forward in(.03,.06,.09,.12,.18,.24,.30,-.03,-.06,-.09,-.12,0.):
        if chosen:break
        for lateral in(0.,-.04,.04,-.08,.08,-.12,.12,-.18,.18):
            middle=state['base']+lateral*left_axis;goal=middle+forward*forward_axis
            body_clear=True
            for left,right in((state['base'],middle),(middle,goal)):
                for fraction in np.linspace(0.,1.,max(2,math.ceil(float(np.linalg.norm(right-left))/.010)+1)):
                    point=left+(right-left)*fraction
                    near_ok=near_candidate(point[:2],receiver)
                    body_ok=policy.backend.navigation_pose_is_free([*point[:2],yaw],footprint_scope='body')
                    if not near_ok or not body_ok:
                        filtered.append(dict(forward_m=forward,lateral_m=lateral,first_rejected_point=point.tolist(),near_planning_reserve_pass=bool(near_ok),original_body_clearance_pass=bool(body_ok)))
                        body_clear=False;break
                if not body_clear:break
            if not body_clear:continue
            try:rows=plan(kin,state['full'],arm,state['base'],state['rotation'],state['tcp'],live['position'],state['quaternion'],desired,goal-state['base'])
            except RuntimeError as error:
                attempts.append(dict(forward_m=forward,lateral_m=lateral,error=str(error)));continue
            chosen=(middle,goal,forward,lateral,rows);break
    if chosen is None:
        policy.event('box_translated_dock_unavailable',object=obj,attempts=attempts,filtered_candidates=filtered);return False
    middle,goal,forward,lateral,rows=chosen
    policy.event('box_translated_dock_preflight',object=obj,forward_m=forward,lateral_m=lateral,model_waypoints=len(rows),model_position_tolerance_m=.004,actual_position_limit_m=.005,queried_floor_z=floor,full_robot_world_clearance_proven=False,filtered_candidates=filtered)
    for waypoint in(middle,goal):
        for iteration in range(24):
            if not policy.payload_contact(obj):return False
            current,_,actual_yaw=policy.backend.get_base_pose_world();shift=waypoint[:2]-np.asarray(current)[:2]
            if np.linalg.norm(shift)<=.012:break
            if not near_candidate(np.asarray(current)[:2],receiver):return False
            shift*=min(1.,.03/max(float(np.linalg.norm(shift)),1e-12))
            f=np.array([math.cos(actual_yaw),math.sin(actual_yaw)]);l=np.array([-f[1],f[0]])
            navigation=policy.tools['navigate_relative'](forward_m=float(shift@f),lateral_m=float(shift@l))
            policy.event('box_translated_dock_base_step',object=obj,iteration=iteration,navigation=navigation,payload_contact_after=policy.payload_contact(obj))
            if not policy.payload_contact(obj):return False
        else:return False
    after=snapshot()
    if not policy.near(target):return False
    try:rows=plan(kin,after['full'],arm,after['base'],after['rotation'],after['tcp'],after['live']['position'],after['quaternion'],desired,np.zeros(3))
    except RuntimeError as error:
        policy.event('box_translated_actual_dock_rejected',object=obj,error=str(error));return False
    orientation=Rotation.from_quat(after['quaternion']);lift=float(after['full'][3])
    for index,row in enumerate(rows):
        if not policy.payload_contact(obj):return False
        command=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float).copy();command[3]=lift
        command[4+6*arm:10+6*arm]=row['command'][4+6*arm:10+6*arm]
        reached=policy.tools['move_to_joint_positions'](command,max_steps=100,settle_steps=8)
        tcp,q=policy.tools['get_current_eef_pose'](arm=arm);error=float(np.linalg.norm(np.asarray(tcp)-row['point']))
        angle=math.degrees((orientation.inv()*Rotation.from_quat(q)).magnitude());lift_error=abs(float(policy.tools['get_current_joint_positions']()[3]-lift));contact=policy.payload_contact(obj)
        policy.event('box_translated_dock_arm_step',object=obj,step=index,phase=row['phase'],public_reached=bool(reached),actual_tcp_error_m=error,actual_orientation_error_deg=angle,carriage_error_m=lift_error,payload_contact_after=contact)
        if error>.005 or angle>5. or lift_error>.005 or not contact:return False
    policy.backend._settle_robot(15)
    end=policy.geometry(obj);bottom=float(tc.geometry_of(obj)['points'][:,2].min());gap=bottom-floor
    margin=xy_margin(end,receiver);error=float(np.linalg.norm(end['position'][:2]-desired[:2]))
    ready=bool(policy.payload_contact(obj)and -.003<=gap<=.006 and margin>=.003 and error<=.012)
    policy.event('box_translated_dock_ready',object=obj,actual_mesh_gap_m=gap,original_native_xy_margin_m=margin,actual_xy_error_m=error,release_allowed=ready)
    return ready
