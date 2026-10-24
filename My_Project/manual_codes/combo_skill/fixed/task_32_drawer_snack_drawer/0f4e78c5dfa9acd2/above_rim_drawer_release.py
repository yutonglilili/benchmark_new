"""Release above the original drawer rim, with the whole opening gripper clear."""
import numpy as np
import yaml
from scipy.spatial import ConvexHull
from robolab.core.motion.lift2_model import Lift2Kinematics,FULL_JOINT_NAMES,resolve_lift2_urdf
from scipy.spatial.transform import Rotation
import tools_common as tc


def gripper_rim_clearance(kin,full,arm,base,rotation,rim):
    full=np.asarray(full,dtype=float);prefix='left_'if arm==0 else'right_'
    links=[prefix+'link'+str(n)for n in((15,16,17,18)if arm==0 else(25,26,27,28))]
    spheres=yaml.safe_load((resolve_lift2_urdf().parents[1]/'curobo/robot.yaml').read_text())['robot_cfg']['kinematics']['collision_spheres']
    start=16+2*arm;minimum=float('inf');closest=None
    for fraction in np.linspace(0.,1.,9):
        q=full.copy();q[start:start+2]=full[start:start+2]+fraction*(.044-full[start:start+2])
        cfg=dict(zip(FULL_JOINT_NAMES,q,strict=True))
        for link in links:
            T=kin.link_transform(link,cfg)
            for item in spheres[link]:
                point=base+rotation.apply(T[:3,:3]@np.asarray(item['center'])+T[:3,3])
                gap=float(point[2]-item['radius']-rim)
                if gap<minimum:minimum=gap;closest=link
    return dict(minimum_wrist_gripper_proxy_rim_clearance_m=minimum,closest_link=closest,
        original_finger_opening_samples=9,required_planning_reserve_m=.010,
        clear=minimum>=.010)


def ready(policy,obj,target,desired):
    from live_geometry import live_triangles
    from omni.physx import get_physx_scene_query_interface
    hold=policy.held.get(obj)
    if not hold or hold.get('release_attempted')or not policy.payload_contact(obj):return False
    arm=hold['arm'];live=policy.geometry(obj);receiver=policy.geometry(target)
    lo,hi=receiver['corners'].min(0),receiver['corners'].max(0)
    body,triangles=live_triangles(policy.task.MOVABLE[obj],live);points=triangles.reshape(-1,3)
    bottom=float(points[:,2].min());rim=float(hi[2]);xy_error=float(np.linalg.norm(live['position'][:2]-np.asarray(desired)[:2]))
    combined=np.vstack((points,live['corners']))
    margin=float(min(np.min(combined[:,:2].min(0)-lo[:2]),np.min(hi[:2]-combined[:,:2].max(0))))
    full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float)
    base,bq,_=policy.backend.get_base_pose_world();rotation=Rotation.from_quat(tc.to_xyzw(bq))
    clearance=gripper_rim_clearance(Lift2Kinematics(),full,arm,np.asarray(base),rotation,rim)
    if not(clearance['clear']and bottom>=rim+.020 and xy_error<=.012 and margin>=.005):
        policy.event('above_rim_drawer_release_rejected',object=obj,reason='actual opening clearance or footprint',
            gripper_clearance=clearance,actual_mesh_bottom_to_rim_m=bottom-rim,
            actual_native_centre_xy_error_m=xy_error,minimum_native_and_mesh_xy_reserve_m=margin)
        return False
    xy=np.unique(np.round(combined[:,:2],6),axis=0)
    try:hull=xy[ConvexHull(xy).vertices]
    except Exception:return False
    sample=hull[np.linspace(0,len(hull)-1,min(8,len(hull)),dtype=int)]
    sample=np.vstack((sample,points[:,:2].mean(0)));query=get_physx_scene_query_interface();rays=[]
    expected=policy.task.MOVABLE[target].split('/root/')[-1]
    for point in sample:
        origin=np.r_[point,rim+.08];hits=[]
        def callback(value):
            paths=(str(value.collision),str(value.rigid_body))
            if any(path==prefix or path.startswith(prefix+'/')for prefix in(body,'/World/envs/env_0/robot')for path in paths):return True
            hits.append(dict(distance=float(value.distance),support_z=float(origin[2]-value.distance),
                normal_z=float(value.normal[2]),collision=paths[0],rigid_body=paths[1]))
            return True
        query.raycast_all(tuple(origin),(0.,0.,-1.),float(rim-lo[2]+.15),callback,True)
        hit=min(hits,key=lambda x:x['distance'])if hits else None
        if not hit or expected not in hit['collision']+' '+hit['rigid_body']:
            policy.event('above_rim_drawer_release_rejected',object=obj,reason='wrong or missing physical floor',sample_xy=point,hit=hit);return False
        gap=bottom-hit['support_z'];hit.update(xy=point,actual_mesh_drop_m=gap);rays.append(hit)
        if not(float(lo[2])-.015<=hit['support_z']<rim-.035 and abs(hit['normal_z'])>=.8 and 0.<=gap<=.160):
            policy.event('above_rim_drawer_release_rejected',object=obj,reason='physical floor or bounded gravity drop',ray=hit);return False
    spread=max(x['support_z']for x in rays)-min(x['support_z']for x in rays)
    valid=bool(spread<=.008 and policy.payload_contact(obj))
    policy.event('above_rim_drawer_release_preflight',object=obj,target=target,release_allowed=valid,
        actual_native_centre_xy_error_m=xy_error,minimum_native_and_mesh_xy_reserve_m=margin,
        actual_mesh_bottom_to_rim_m=bottom-rim,gripper_clearance=clearance,
        original_physical_support_rays=rays,physical_floor_height_spread_m=spread,
        maximum_planned_actual_gravity_drop_m=.160,
        scope='Normal above-rim opening at original geometrically selected XY. Whole wrist/gripper canonical spheres stay>=10mm above native rim throughout9finger-opening samples; payload/native footprint has5mm XY reserve and original physical floor rays. No claim of full-world clearance, actual rest or native success. Existing normal release/withdrawal/native and stability checks still required.')
    return valid
