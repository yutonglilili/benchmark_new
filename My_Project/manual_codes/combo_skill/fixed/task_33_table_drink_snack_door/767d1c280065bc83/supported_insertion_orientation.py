"""Remeasure support for ordinary alternative wrist orientations before motion."""
import numpy as np
from scipy.spatial.transform import Rotation

def targets(live,receiver,tcp,hand,rotation,relative,old_targets,centre_floor,footprint_support,inside,occupied,corridor):
    """Only original supported grid XY, rechecked for the rotated live bounds."""
    local=hand.inv().apply(np.asarray(live['corners'])-tcp)
    local_centre=hand.inv().apply(np.asarray(live['position'])-tcp)
    shape=(rotation*relative).apply(local-local_centre);half=np.ptp(shape,axis=0)*.5
    rows=[];rejected=[];seen=[];upper=float(np.asarray(receiver['corners'])[:,2].max());lower=float(np.asarray(receiver['corners'])[:,2].min())
    for original in old_targets:
        point=np.asarray(original,dtype=float).copy()
        if any(np.linalg.norm(point[:2]-previous)<1e-6 for previous in seen):continue
        seen.append(point[:2].copy());probe=point.copy();probe[2]=min(upper-.005,max(point[2]+.04,lower+.025))
        floor=centre_floor(probe,max(.02,float(probe[2]-lower+.05)))
        if floor is None:rejected.append(dict(xy=point[:2].tolist(),reason='No original collision support ray'));continue
        floor=footprint_support(point,half,float(floor))
        if floor is None:rejected.append(dict(xy=point[:2].tolist(),reason='Original9ray padded support failed'));continue
        point[2]=floor-float(shape[:,2].min())+.006
        prospective=dict(live,position=point,corners=shape+point,points=shape+point)
        if not inside(prospective,receiver,point):rejected.append(dict(xy=point[:2].tolist(),reason='Original oriented inside_bounds5mm'));continue
        if not occupied(prospective,point):rejected.append(dict(xy=point[:2].tolist(),reason='Original other payload clearance'));continue
        if not corridor(point,half):rejected.append(dict(xy=point[:2].tolist(),reason='Original rotated payload side corridor'));continue
        rows.append(dict(point=point,support_z_m=float(floor),prospective_corners=prospective['corners']))
    return rows,rejected,local_centre

def search(policy,obj,target,kin,full,arm,base,rotation,tcp,hand_q,live,receiver,desired,canonical,inward,guard,surfaces):
    from held_outside_joint_path import build
    from live_geometry import live_triangles,LiveDoorQuery
    import carb
    from omni.physx import get_physx_scene_query_interface
    hold=policy.receiver_door_hold;path,triangles=live_triangles(policy.task.MOVABLE[hold['object']],policy.geometry(hold['object']))
    query=LiveDoorQuery(get_physx_scene_query_interface(),path,triangles)
    def centre_floor(point,length):
        hit=query.raycast_closest(carb.Float3(*map(float,point)),carb.Float3(0.,0.,-1.),float(length))
        return float(hit['position'][2])if hit.get('hit')and float(hit.get('normal',[0.,0.,1.])[2])>=.8 else None
    others=[policy.geometry(spec['object'])for spec in policy.task.STAGES.values()if spec['kind']=='place'and spec['target']==target and spec['object']!=obj]
    old_targets=[np.asarray(desired),*getattr(policy,'_supported_receiver_targets',{}).get((obj,target),[])]
    hand=Rotation.from_quat(hand_q);attempts=[];tangent=np.cross([0.,0.,1.],inward)
    offsets=((0.,0.,10.),(0.,0.,-10.),(0.,0.,5.),(0.,0.,-5.),(0.,0.,15.),(0.,0.,-15.),(0.,5.,0.),(0.,-5.,0.),(5.,0.,0.),(-5.,0.,0.))
    for offset in offsets:
        relative=Rotation.from_quat(canonical)*Rotation.from_euler('xyz',offset,degrees=True)
        options,rejected,local_centre=targets(live,receiver,tcp,hand,rotation,relative,old_targets,centre_floor,lambda point,half,floor:policy.side_support(query,point,half,floor),policy.inside_bounds,lambda source,point:policy.destination_clears_payloads(source,point,others),lambda point,half:policy.side_corridor_clear(query,point,receiver['corners'],inward,tangent,half))
        feasible=[];endpoints=[]
        for row in options:
            point=row['point']-(rotation*relative).apply(local_centre);matrix=np.eye(4);matrix[:3,3]=rotation.inv().apply(point-base);matrix[:3,:3]=relative.as_matrix()
            try:
                q=kin.solve(arm,matrix,full[4+6*arm:10+6*arm],float(full[3]),position_tolerance=.002,orientation_tolerance_degrees=3.)
                gaps={name:dict(zip(('gap_m','link'),item.clearance(q)))for name,item in guard.guards.items()}
                clear=all(value['gap_m']>=.015 for value in gaps.values());endpoints.append(dict(point=row['point'],clear=clear,gaps=gaps))
                if clear:feasible.append(row['point'])
            except RuntimeError as exc:endpoints.append(dict(point=row['point'],clear=False,error=str(exc)))
        policy.event('supported_insertion_orientation_preflight',object=obj,local_wrist_euler_offset_deg=offset,original_grid_xy_support_rejections=rejected,original9ray_padded_supported_candidates=len(options),strict2mm3deg_and_both15mm_endpoints=endpoints,scope='Fresh original native corners, original support/corridor/inside/other-payload checks. Pure preflight before any new motion; endpoint is not complete path or physical success.')
        if not feasible:attempts.append(dict(offset_deg=offset,supported=len(options),feasible_endpoints=0));continue
        try:chosen=build(kin,full,arm,base,rotation,tcp,hand_q,live,receiver,feasible[0],relative.as_quat(),inward,guard,surfaces,supported_targets=feasible[1:])
        except RuntimeError as exc:attempts.append(dict(offset_deg=offset,error=str(exc)));continue
        exact=guard.verify_full(chosen['rows'])
        if not exact['clear']:attempts.append(dict(offset_deg=offset,unbounded_whole_guard=exact));continue
        chosen['selected_carrier_orientation_in_base_xyzw']=relative.as_quat()
        policy.event('supported_insertion_orientation_whole_path',object=obj,local_wrist_euler_offset_deg=offset,selected_original_supported_centre=chosen['desired_native_centre'],waypoints=len(chosen['rows']),original_complete_unbounded_door_and_cabinet_guard=exact,prior_attempts=attempts,scope='Whole original2mm3deg/.35rad/fixedq4 path, complete original door AND cabinet15mm samples plus outside hardware/self/payload guards. Original physical tracking/contact and unchanged native judge still required. No physical steps added by preflight.')
        return chosen
    raise RuntimeError('No complete originally supported alternative wrist path: '+str(attempts))
