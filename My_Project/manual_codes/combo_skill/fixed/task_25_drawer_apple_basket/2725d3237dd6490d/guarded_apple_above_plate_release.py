"""A bounded normal gravity release when the wrist cannot descend to support.

No physical object or robot state is assigned. Original public finger opening,
ordinary settling, final geometry/velocity/release/native conditions remain.
"""
import math
import numpy as np,trimesh
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation
from coupled_held_body_world import CoupledHeldWorld
from fast_planning_ik import FastPlanningKinematics
from apple_facet_feedback import facet_tilt,refine
from live_collision_triangles import live_triangles
import tools_common as tc

def assess(kin,full,arm,base,rotation,live,receiver,surfaces,visual_points,floor_hits,normal):
    visual_points=np.asarray(visual_points);combined=np.vstack((visual_points,live['corners'],surfaces['payload'].vertices));rr=Rotation.from_quat(tc.to_xyzw(receiver['quaternion_wxyz'])).inv();box=rr.apply(np.asarray(receiver['corners'])-receiver['position']);local=rr.apply(combined-receiver['position']);margin=float(min((local[:,:2].min(0)-box[:,:2].min(0)).min(),(box[:,:2].max(0)-local[:,:2].max(0)).min()));bottom=float(visual_points[:,2].min());opening=[];world=CoupledHeldWorld(kin,arm,1-arm,surfaces,full,base,rotation,np.vstack((live['corners'],surfaces['payload'].vertices)))
    for fraction in np.linspace(0.,1.,9):
        command=np.asarray(full).copy();sl=slice(16+2*arm,18+2*arm);command[sl]=full[sl]+fraction*(.044-full[sl]);opening.append(dict(fraction=float(fraction),geometry=world.evaluate(command,base,rotation)))
    floors=[float(x['support_z'])for x in floor_hits];drops=[bottom-z for z in floors];spread=max(floors)-min(floors)if floors else None;tilt=facet_tilt(Rotation.from_quat(tc.to_xyzw(live['quaternion_wxyz'])),normal);physical=bool(margin>=.005 and len(floors)==9 and spread<=.008 and min(drops)>=0. and max(drops)<=.080 and all(abs(float(x['normal_z']))>=.8 for x in floor_hits)and all(x['geometry']['clear']for x in opening))
    return dict(physical_release_preflight_clear=physical,selected_facet_tilt_deg=tilt,original_facet_gate_deg=1.,minimum_combined_mesh_native_target_xy_reserve_m=margin,actual_visual_bottom_z=bottom,original_physical_floor_hits=floor_hits,maximum_actual_mesh_gravity_drop_m=max(drops)if drops else None,maximum_allowed_gravity_drop_m=.080,physical_floor_height_spread_m=spread,finger_opening9=opening)

def capture(policy,obj,target):
    full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float);base,q,_=policy.backend.get_base_pose_world();base=np.asarray(base);rotation=Rotation.from_quat(tc.to_xyzw(q));surfaces={};apple_path=None
    for alias in('drawer','drawer_base','plate',obj):
        path,tri=live_triangles((policy.task.MOVABLE|policy.task.TARGETS)[alias],policy.geometry(alias),collision_only=(alias==obj));tri=np.asarray(tri).reshape(-1,3,3)
        if not len(tri):raise RuntimeError('Missing original release surface '+alias)
        surfaces['payload'if alias==obj else alias]=trimesh.Trimesh(vertices=tri.reshape(-1,3),faces=np.arange(tri.size//3).reshape(-1,3),process=False)
        if alias==obj:apple_path=path
    return full,base,rotation,surfaces,policy.geometry(obj),policy.geometry(target),np.asarray(tc.geometry_of(obj)['points']),apple_path

def inspect(policy,obj,target):
    from omni.physx import get_physx_scene_query_interface
    held=policy.held[obj];normal=held.get('apple_rest_normal_body')
    if normal is None or not policy.payload_contact(obj):raise RuntimeError('Missing actual retained oriented apple')
    full,base,rotation,surfaces,live,receiver,visual,path=capture(policy,obj,target);xy=np.unique(np.round(np.vstack((visual[:,:2],np.asarray(live['corners'])[:,:2],surfaces['payload'].vertices[:,:2])),6),axis=0);hull=xy[ConvexHull(xy).vertices];sample=hull[np.linspace(0,len(hull)-1,8,dtype=int)];sample=np.vstack((sample,np.asarray(live['position'])[:2]));bottom=float(visual[:,2].min());lower=float(np.asarray(receiver['corners'])[:,2].min());query=get_physx_scene_query_interface();expected=(policy.task.MOVABLE|policy.task.TARGETS)[target].split('/root/')[-1];hits=[]
    for point in sample:
        origin=np.r_[point,bottom-.002];found=[]
        def callback(value):
            paths=(str(value.collision),str(value.rigid_body))
            if any(x==prefix or x.startswith(prefix+'/')for x in paths for prefix in(path,'/World/envs/env_0/robot')):return True
            found.append(dict(distance=float(value.distance),support_z=float(origin[2]-value.distance),normal_z=float(value.normal[2]),collision=paths[0],rigid_body=paths[1],xy=point.tolist()));return True
        query.raycast_all(tuple(origin),(0.,0.,-1.),max(.02,float(origin[2]-lower+.06)),callback,True);hit=min(found,key=lambda x:x['distance'])if found else None
        if hit is None or expected not in hit['collision']+' '+hit['rigid_body']:raise RuntimeError('Nine-point original physical tray support not verified: '+str(hit))
        hits.append(hit)
    return assess(FastPlanningKinematics(),full,held['arm'],base,rotation,live,receiver,surfaces,visual,hits,normal)

def prepare(policy,obj,target,nominal_hand):
    try:
        result=inspect(policy,obj,target)
        if not result['physical_release_preflight_clear']:
            policy.event('apple_above_plate_release_rejected',reason='Original5mmself/world/opening/footprint or9ray<=80mmdrop',preflight=result);return False
        from guarded_apple_short_drop_lowering import lower
        if not lower(policy,obj,target,result):return False
        result=inspect(policy,obj,target)
        if result['selected_facet_tilt_deg']>1.:
            normal=policy.held[obj]['apple_rest_normal_body']
            # The descent has changed the measured wrist and payload pose.
            # Anchor this bounded feedback cycle at that measured endpoint.
            _,actual_hand_q=policy.tools['get_current_eef_pose'](arm=policy.held[obj]['arm'])
            current_nominal=Rotation.from_quat(actual_hand_q)
            policy.event('apple_lower_endpoint_feedback_anchor',actual_facet_tilt_deg=result['selected_facet_tilt_deg'],nominal_hand_source='fresh_measured_after_short_lower',planned_to_measured_wrist_deg=math.degrees((nominal_hand.inv()*current_nominal).magnitude()),original_cumulative_feedback_bound_deg=3.,original_actual_facet_gate_deg=1.)
            if not refine(policy,obj,FastPlanningKinematics(),normal,current_nominal):return False
            policy.remember_carrier_orientation(obj);result=inspect(policy,obj,target)
        if not result['physical_release_preflight_clear']or result['selected_facet_tilt_deg']>1. or result['maximum_actual_mesh_gravity_drop_m']>.035:
            policy.event('apple_above_plate_release_rejected',reason='Original1degactualfacet orfullopening guard',preflight=result);return False
        policy.held[obj]['bounded_above_plate_release']=True
        policy.event('apple_above_plate_release_preflight',preflight=result,original_native_predicate_unchanged=True,scope='Ordinary<=80mmgravitydrop atoriginalnative/mesh5mminwardfootprint, originalselectedfacet<=1deg, originalPhysX9trayrays andfullrobotself/3fixtures/carried5mmthrough9finger-openingpositions. No wristdescentintoplate, no velocity/pose/propertywrites. Originalheldsettle/actualpublicopen/settle/withdrawal/nativefinalspeed and drawerclosure stillrequired.')
        return True
    except(RuntimeError,ValueError)as error:policy.event('apple_above_plate_release_rejected',error=str(error));return False

def recheck(policy,obj,target):
    try:
        result=inspect(policy,obj,target);okay=bool(result['physical_release_preflight_clear']and result['selected_facet_tilt_deg']<=1. and result['maximum_actual_mesh_gravity_drop_m']<=.035 and policy.payload_contact(obj));policy.event('apple_above_plate_release_after_hold_recheck',ready=okay,preflight=result);return okay
    except(RuntimeError,ValueError)as error:policy.event('apple_above_plate_release_recheck_rejected',error=str(error));return False
