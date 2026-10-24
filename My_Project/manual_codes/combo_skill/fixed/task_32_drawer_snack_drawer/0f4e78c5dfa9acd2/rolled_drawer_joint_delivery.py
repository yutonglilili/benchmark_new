"""Normally carry the rolled cup along a guarded joint arc to a release pose."""
import math
import numpy as np
import trimesh
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation
from fast_planning_ik import FastPlanningKinematics
from coupled_held_body_world import CoupledHeldWorld
from above_rim_drawer_release import gripper_rim_clearance
from live_geometry import live_triangles
import tools_common as tc


def floor_support(surface, combined, bottom, rim, native_lower):
    """Authored-mesh preflight only; original actual PhysX ready remains mandatory."""
    xy=np.unique(np.round(combined[:,:2],6),axis=0)
    hull=xy[ConvexHull(xy).vertices]
    samples=hull[np.linspace(0,len(hull)-1,min(8,len(hull)),dtype=int)]
    samples=np.vstack((samples,combined[:,:2].mean(0)))
    triangles=np.asarray(surface.vertices)[surface.faces];a,b,c=triangles[:,0],triangles[:,1],triangles[:,2]
    e1=b-a;e2=c-a;direction=np.array([0.,0.,-1.]);cross=np.cross(np.broadcast_to(direction,e2.shape),e2);det=(e1*cross).sum(1);valid=abs(det)>1e-10
    inv=np.divide(1.,det,out=np.zeros_like(det),where=valid);normals=np.cross(e1,e2);normals/=np.maximum(np.linalg.norm(normals,axis=1)[:,None],1e-12);heights=[]
    for point in samples:
        origin=np.r_[point,rim+.08];offset=origin-a;u=inv*(offset*cross).sum(1);q=np.cross(offset,e1);v=inv*(q*direction).sum(1);distance=inv*(e2*q).sum(1)
        mask=valid&(u>=-1e-8)&(v>=-1e-8)&(u+v<=1.+1e-8)&(distance>=0.)&(distance<=rim-native_lower+.15)
        if not mask.any():raise RuntimeError('No original authored target floor at predicted footprint')
        ids=np.flatnonzero(mask);i=int(ids[np.argmin(distance[ids])]);height=float(origin[2]-distance[i]);drop=bottom-height
        if not(native_lower-.015<=height<rim-.035 and abs(float(normals[i,2]))>=.8 and 0.<=drop<=.160):
            raise RuntimeError('Original support/drop preflight '+str(dict(height=height,drop=drop,normal_z=float(normals[i,2]))))
        heights.append(height)
    if max(heights)-min(heights)>.008:raise RuntimeError('Original floor spread8mm preflight')
    return dict(samples=len(heights),maximum_drop_m=bottom-min(heights),floor_spread_m=max(heights)-min(heights),scope='Authored triangle support approximation only, final original native PhysX ready required')


def choose(kin,full,arm,base,rotation,tcp,hand,live,receiver,surfaces,desired,event):
    full=np.asarray(full).copy();sl=slice(4+6*arm,10+6*arm);root=np.asarray(live['root']);centre=np.asarray(live['position'])
    world=CoupledHeldWorld(kin,arm,1-arm,surfaces,full,base,rotation,np.vstack((live['corners'],surfaces['payload'].vertices)))
    first=world.evaluate(full,base,rotation)
    if not first['clear']:raise RuntimeError('Actual rolled start full geometry '+str(first))
    lo,hi=np.asarray(receiver['corners']).min(0),np.asarray(receiver['corners']).max(0);rim=float(hi[2]);failures=[]
    reference=world.hand(full,base,rotation)
    for yaw in(0.,15.,-15.,30.,-30.,45.,-45.,60.,-60.,90.,-90.):
        turn=Rotation.from_euler('z',yaw,degrees=True)
        for raise_m in(.025,.020,.030,.010,0.):
            point=np.asarray(desired).copy();point[2]+=raise_m;future_root=point-turn.apply(centre-root);goal_tcp=future_root+turn.apply(np.asarray(tcp)-root);goal_hand=turn*hand
            mat=np.eye(4);mat[:3,3]=rotation.inv().apply(goal_tcp-base);mat[:3,:3]=(rotation.inv()*goal_hand).as_matrix()
            try:
                q,height=kin.solve_arm_and_lift(arm,mat,full[sl],float(full[3]),position_tolerance=.002,orientation_tolerance_degrees=3.)
                final=full.copy();final[sl]=q;final[3]=height;last=world.evaluate(final,base,rotation)
                if not last['clear']:raise RuntimeError('Original endpoint world/self '+str(last))
                opening=gripper_rim_clearance(kin,final,arm,base,rotation,rim)
                if not opening['clear']:raise RuntimeError('Original9opening/10mmrim '+str(opening))
                delta=world.hand(final,base,rotation)@np.linalg.inv(reference);vertices=surfaces['payload'].vertices@delta[:3,:3].T+delta[:3,3];corners=np.asarray(live['corners'])@delta[:3,:3].T+delta[:3,3];combined=np.vstack((corners,vertices));bottom=float(vertices[:,2].min());margin=float(min(np.min(combined[:,:2].min(0)-lo[:2]),np.min(hi[:2]-combined[:,:2].max(0))))
                if bottom<rim+.020 or margin<.005:raise RuntimeError('Original release20mmaboveRim/5mmXY '+str(dict(bottom_minus_rim=bottom-rim,xy_margin=margin)))
                support=floor_support(surfaces['target_drawer'],combined,bottom,rim,float(lo[2]))
                count=max(1,math.ceil(float(abs(final[sl]-full[sl]).max())/.025),math.ceil(abs(float(final[3]-full[3]))/.002));minimum={}
                for fraction in np.linspace(0.,1.,count+1):
                    value=world.evaluate(full+(final-full)*fraction,base,rotation)
                    for key,gap in value['minimum'].items():minimum[key]=min(minimum.get(key,float('inf')),gap)
                    if not value['clear']:raise RuntimeError('Original whole joint arc '+str(value))
            except RuntimeError as error:
                failures.append(dict(yaw_deg=yaw,raise_m=raise_m,error=str(error)));continue
            # Every interpolated command is normal original joint hardware;
            # its independent original FK supplies the expected actual pose.
            segments=max(1,math.ceil(float(abs(final[sl]-full[sl]).max())/.080),math.ceil(abs(float(final[3]-full[3]))/.010));rows=[]
            for fraction in np.linspace(1/segments,1.,segments):
                command=full+(final-full)*fraction;t=world.hand(command,base,rotation)
                rows.append(dict(command=command,point=t[:3,3],orientation=Rotation.from_matrix(t[:3,:3])))
            event('rolled_drawer_delivery_complete_preflight',yaw_deg=yaw,raise_m=raise_m,desired_native_centre=point,
                  rows=len(rows),whole_joint_chord_samples=count+1,minimum_proxy_gaps_m=minimum,
                  original9finger_opening=opening,original_authored_floor_preflight=support,prior_rejections=failures,
                  scope='Original2mm3deg endpoint and fulljointarc self/named4fixtures/carriednative+authored5mm, '
                        '0.025rad/2mmlift collision samples; commands<=0.080rad/10mmlift. Normal worldZyaw/height target selection, '
                        'not changed native predicates. Joint arc curves the cup path to avoid rejected straight Cartesian self path. '
                        'Original actual PhysX9ray/10mmrim/160mmdrop/nativevelocity/close still mandatory.')
            return dict(rows=rows,desired=point,opening=opening,support=support)
    raise RuntimeError('No original guarded rolled cup joint delivery '+str(failures[-12:]))


def deliver(policy,obj,target,desired):
    if not policy.payload_contact(obj):return False
    arm=policy.held[obj]['arm'];sl=slice(4+6*arm,10+6*arm);kin=FastPlanningKinematics()
    def snapshot():
        full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float);base,bq,_=policy.backend.get_base_pose_world();base=np.asarray(base);rotation=Rotation.from_quat(tc.to_xyzw(bq));surfaces={}
        for alias in('source_drawer','source_base','target_drawer','target_base',obj):
            _,tri=live_triangles((policy.task.MOVABLE|policy.task.TARGETS)[alias],policy.geometry(alias));tri=np.asarray(tri).reshape(-1,3,3)
            if not len(tri):raise RuntimeError('Missing original surface '+alias)
            surfaces['payload'if alias==obj else alias]=trimesh.Trimesh(vertices=tri.reshape(-1,3),faces=np.arange(tri.size//3).reshape(-1,3),process=False)
        return full,base,rotation,surfaces
    full,base,rotation,surfaces=snapshot();tcp,q=policy.tools['get_current_eef_pose'](arm=arm)
    try:result=choose(kin,full,arm,base,rotation,np.asarray(tcp),Rotation.from_quat(q),policy.geometry(obj),policy.geometry(target),surfaces,np.asarray(desired),policy.event)
    except RuntimeError as error:
        policy.event('rolled_drawer_delivery_preflight_rejected',object=obj,error=str(error),new_joint_motion_performed=False);return False
    for index,row in enumerate(result['rows']):
        if not policy.payload_contact(obj):return False
        now,bp,br,fresh=snapshot();command=now.copy();command[sl]=row['command'][sl];command[3]=row['command'][3]
        jump=float(abs(command[sl]-now[sl]).max());lift_jump=abs(float(command[3]-now[3]))
        if jump>.20 or lift_jump>.015:return False
        live=policy.geometry(obj);world=CoupledHeldWorld(kin,arm,1-arm,fresh,now,bp,br,np.vstack((live['corners'],fresh['payload'].vertices)))
        for fraction in np.linspace(0.,1.,max(1,math.ceil(jump/.025),math.ceil(lift_jump/.002))+1):
            check=world.evaluate(now+(command-now)*fraction,bp,br)
            if not check['clear']:
                policy.event('rolled_drawer_delivery_actual_guard_rejected',step=index,check=check);return False
        public=policy.tools['move_to_joint_positions'](command,max_steps=12,settle_steps=4)
        def measured():
            point,qq=policy.tools['get_current_eef_pose'](arm=arm);after,ab,ar,current=snapshot();live=policy.geometry(obj);check=CoupledHeldWorld(kin,arm,1-arm,current,after,ab,ar,np.vstack((live['corners'],current['payload'].vertices))).evaluate(after,ab,ar)
            return dict(position_error_m=float(np.linalg.norm(np.asarray(point)-row['point'])),rotation_error_deg=math.degrees((row['orientation'].inv()*Rotation.from_quat(qq)).magnitude()),
                        arm_joint_error_rad=float(abs(after[sl]-command[sl]).max()),lift_error_m=abs(float(after[3]-command[3])),body_drift_m=float(np.linalg.norm(ab-base)),
                        body_rotation_error_deg=math.degrees((rotation.inv()*ar).magnitude()),contact=bool(policy.payload_contact(obj)),full_geometry=check)
        actual=measured();tracking=actual['position_error_m']<=.005 and actual['rotation_error_deg']<=5. and actual['arm_joint_error_rad']<=.035
        other=actual['contact']and actual['full_geometry']['clear']and actual['lift_error_m']<=.005 and actual['body_drift_m']<=.012 and actual['body_rotation_error_deg']<=1.
        extra=0
        if other and not tracking:
            policy.backend._settle_robot(12);extra=12;actual=measured()
        policy.event('rolled_drawer_delivery_actual_step',step=index,public_joint_reached=bool(public),additional_normal_hold_steps=extra,actual=actual)
        if not(actual['contact']and actual['full_geometry']['clear']and actual['position_error_m']<=.005 and actual['rotation_error_deg']<=5. and actual['arm_joint_error_rad']<=.035 and actual['lift_error_m']<=.005 and actual['body_drift_m']<=.012 and actual['body_rotation_error_deg']<=1.):return False
    error=float(np.linalg.norm(policy.geometry(obj)['position']-result['desired']));contact=bool(policy.payload_contact(obj));policy.remember_carrier_orientation(obj)
    policy.event('rolled_drawer_delivery_actual_centre',actual_original_native_centre_error_m=error,contact=contact,selected_native_centre=result['desired'])
    if not contact or error>=.012:return False
    policy.held[obj]['_selected_supported_drawer_centre']=result['desired'].copy()
    return True
