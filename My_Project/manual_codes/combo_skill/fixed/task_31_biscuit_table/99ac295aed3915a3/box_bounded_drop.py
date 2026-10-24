"""Ordinary short gravity placement when a flat retained carton cannot lower."""
import math
import numpy as np
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation
import tools_common as tc


def margin(live,receiver):
    inverse=Rotation.from_quat(tc.to_xyzw(receiver['quaternion_wxyz'])).inv()
    bounds=inverse.apply(receiver['corners']-receiver['position'])
    points=inverse.apply(live['corners']-receiver['position'])
    return float(min(np.min(points.min(0)[:2]-bounds.min(0)[:2]+.01),
        np.min(bounds.max(0)[:2]+.01-points.max(0)[:2])))


def release(policy,name,obj,target):
    from omni.physx import get_physx_scene_query_interface
    hold=policy.held.get(obj)
    if not hold or hold.get('release_attempted')or hold.get('bimanual')or getattr(policy,'receiver_door_hold',None):return False
    arm=hold['arm'];receiver=policy.geometry(target)
    def flat_and_held():
        if not policy.payload_contact(obj):return False
        rotation=Rotation.from_quat(tc.to_xyzw(policy.geometry(obj)['quaternion_wxyz']))
        return abs(float(rotation.apply([0.,0.,1.])[2]))>=math.cos(math.radians(5.))
    if not flat_and_held():return False
    for iteration in range(4):
        live=policy.geometry(obj);delta=receiver['position'][:2]-live['position'][:2]
        if np.linalg.norm(delta)<=.006:break
        # The original public navigation accepts requests within10mm without
        # moving. Extend only the requested goal, then enforce the same6mm
        # measured payload-centre and15mm original target-frame reserve gates.
        distance=float(np.linalg.norm(delta))
        shift=delta*(min(.04,distance+.009)/distance)
        base,_,yaw=policy.tools['get_robot_position']();goal=np.asarray(base)[:2]+shift
        if not policy.backend.navigation_pose_is_free([*goal,yaw],footprint_scope='body'):
            policy.event('box_bounded_drop_alignment_blocked',object=obj,iteration=iteration,requested_body_shift_m=shift);return False
        result=policy.tools['navigate_relative'](forward_m=float(shift@np.array([math.cos(yaw),math.sin(yaw)])),
            lateral_m=float(shift@np.array([-math.sin(yaw),math.cos(yaw)])))
        policy.event('box_bounded_drop_alignment',object=obj,iteration=iteration,navigation=result,
            actual_centre_xy_error_m=float(np.linalg.norm(receiver['position'][:2]-policy.geometry(obj)['position'][:2])),
            flat_and_held=flat_and_held())
        if not flat_and_held():return False
    policy.backend._settle_robot(15)
    if not flat_and_held():return False
    live=policy.geometry(obj);xy_error=float(np.linalg.norm(receiver['position'][:2]-live['position'][:2]));reserve=margin(live,receiver)
    policy.event('box_bounded_drop_final_alignment',object=obj,
        actual_centre_xy_error_m=xy_error,native_xy_margin_m=reserve,
        measured_alignment_passed=bool(xy_error<=.006 and reserve>=.015))
    if xy_error>.006 or reserve<.015:return False
    points=np.asarray(tc.geometry_of(obj)['points']);bottom=float(points[:,2].min());lo,hi=receiver['corners'].min(0),receiver['corners'].max(0)
    xy=np.unique(np.round(points[:,:2],6),axis=0)
    try:hull=xy[ConvexHull(xy).vertices]
    except Exception:return False
    # Query the actual projected carton footprint, not the corners of its
    # world AABB, which can extend far outside a rotated slender object.
    indices=np.linspace(0,len(hull)-1,min(8,len(hull)),dtype=int)
    samples=np.vstack((hull[indices],points[:,:2].mean(0)));query=get_physx_scene_query_interface();rays=[]
    expected=policy.task.TARGETS[target].split('/root/')[-1]
    for point in samples:
        start=np.r_[point,bottom-.020];length=float(start[2]-lo[2]+.06)
        if length<=0:return False
        hit=query.raycast_closest(tuple(start),(0.,0.,-1.),length)
        collider=str(hit.get('collision',''));body=str(hit.get('rigidBody',''))
        if not hit.get('hit')or expected not in collider+' '+body:
            policy.event('box_bounded_drop_support_rejected',object=obj,collision=collider,rigid_body=body,expected_target=expected);return False
        support=float(hit['position'][2]);normal=float(hit['normal'][2]);gap=bottom-support
        rays.append(dict(xy=point,support_z=support,normal_z=normal,actual_mesh_drop_m=gap,collision=collider,rigid_body=body))
        if not float(lo[2])-.02<=support<=float(hi[2])+.015 or normal<.9 or not .0<=gap<=.120:return False
    heights=[row['support_z']for row in rays]
    if max(heights)-min(heights)>.004:return False
    if not flat_and_held()or margin(policy.geometry(obj),receiver)<.015:return False
    policy.event('box_bounded_drop_ready',object=obj,target=target,native_xy_margin_m=reserve,
        centre_xy_error_m=xy_error,original_physical_support_rays=rays,
        maximum_actual_mesh_drop_m=max(row['actual_mesh_drop_m']for row in rays),
        original_native_predicate_unchanged=True,scope='Normal gravity placement after actual floor-descent failure; no pose/velocity/cache writes')
    policy.tools['open_gripper'](arm=arm);hold['release_attempted']=True
    if not policy.clear_released_fingers(obj,target,arm):return False
    policy.backend._settle_robot(45)
    current,_=policy.tools['get_current_eef_pose'](arm=arm)
    policy.move_tcp(np.asarray(current)+[0.,0.,.10],arm)
    policy.backend._settle_robot(60)
    reached=policy.done(name)
    policy.event('box_bounded_drop_result',object=obj,target=target,original_native_stage=reached,
        geometry=policy.geometry(obj))
    policy.finish_verified_release(obj,reached)
    return reached
