"""Fixed-lift reconfiguration in front of the cabinet, then insertion."""
import math
import itertools
import numpy as np
from scipy.spatial.transform import Rotation
from fast_planning_ik import FastPlanningKinematics
import tools_common as tc


def build(kin,full,arm,base,rotation,tcp,hand_q,live,receiver,desired,canonical,inward,gripper_path_clear=None):
    full=np.asarray(full,dtype=float);tcp=np.asarray(tcp);desired=np.asarray(desired)
    hand=Rotation.from_quat(hand_q);orientation=rotation*Rotation.from_quat(canonical)
    local_corners=hand.inv().apply(live['corners']-tcp);local_centre=hand.inv().apply(live['position']-tcp)
    lo,hi=receiver['corners'].min(0),receiver['corners'].max(0)
    bounds=np.asarray([[x,y,z]for x in(lo[0],hi[0])for y in(lo[1],hi[1])for z in(lo[2],hi[2])])
    front=float(np.min(bounds@inward));start=4+6*arm;failures=[]
    def ik(point,initial,relative=canonical):
        goal=np.eye(4);goal[:3,3]=rotation.inv().apply(point-base);goal[:3,:3]=Rotation.from_quat(relative).as_matrix()
        return kin.solve(arm,goal,initial,float(full[3]),position_tolerance=.002,orientation_tolerance_degrees=3.)
    def payload_clearance(q):
        fk=kin.forward(arm,q,float(full[3]));r=rotation*Rotation.from_matrix(fk[:3,:3]);world=base+rotation.apply(fk[:3,3])
        return front-float(np.max((r.apply(local_corners)+world)@inward))
    tangent=np.cross([0.,0.,1.],inward)
    for retreat in (0.,.12,.20,.28):
        prefix=[];initial=full[start:start+6].copy();prefix_minimum=1e3;retreat_failed=False
        if retreat:
            relative=(rotation.inv()*hand).as_quat();count=math.ceil(retreat/.015)
            for fraction in np.linspace(1/count,1.,count):
                point=tcp-retreat*fraction*inward
                try:
                    q=ik(point,initial,relative);jump=float(np.max(abs(q-initial)))
                    if jump>.35:raise RuntimeError('Retreat joint step>.35rad')
                    prefix_minimum=min(prefix_minimum,payload_clearance(q))
                    if prefix_minimum<.005:raise RuntimeError('Retreat payload front clearance<5mm')
                    prefix.append(dict(joints=q,point=point,quaternion=hand_q,phase='straight_outside_retreat',maximum_joint_step_rad=jump));initial=q
                except RuntimeError as error:failures.append(str(error));retreat_failed=True;break
            if retreat_failed:continue
            if gripper_path_clear is not None and not gripper_path_clear(prefix)['clear']:continue
        for lateral_shift,distance in itertools.product((0.,.08,-.08,.16,-.16),(.25,.30,.35,.40,.45,.50,.55,.60)):
            entry=desired-distance*inward+lateral_shift*tangent;point=entry-orientation.apply(local_centre)
            try:joints=ik(point,initial)
            except RuntimeError as error:failures.append(str(error));continue
            delta=joints-initial;count=max(1,math.ceil(float(np.max(abs(delta)))/.12));rows=list(prefix);minimum=prefix_minimum
            for fraction in np.linspace(1/count,1.,count):
                q=initial+fraction*delta;fk=kin.forward(arm,q,float(full[3]))
                r=rotation*Rotation.from_matrix(fk[:3,:3]);world=base+rotation.apply(fk[:3,3]);minimum=min(minimum,payload_clearance(q))
                rows.append(dict(joints=q,point=world,quaternion=r.as_quat(),phase='outside_joint_reconfiguration',maximum_joint_step_rad=float(np.max(abs(delta)))/count))
            if minimum<.005:continue
            if gripper_path_clear is not None and not gripper_path_clear(rows)['clear']:continue
            targetpoint=desired-orientation.apply(local_centre);count=max(1,math.ceil(float(np.linalg.norm(targetpoint-point))/.015))
            q=joints.copy();error=None
            for fraction in np.linspace(1/count,1.,count):
                world=point+(targetpoint-point)*fraction
                try:
                    solution=ik(world,q);jump=float(np.max(abs(solution-q)))
                    if jump>.35:raise RuntimeError('Insertion joint step>.35rad')
                except RuntimeError as failure:error=str(failure);break
                rows.append(dict(joints=solution,point=world,quaternion=orientation.as_quat(),phase='cartesian_insertion',maximum_joint_step_rad=jump));q=solution
            if error:failures.append(error);continue
            door_clearance=None
            if gripper_path_clear is not None:
                door_clearance=gripper_path_clear(rows)
                if not door_clearance['clear']:
                    failures.append('Carrier arm/door clearance: '+str(door_clearance));continue
            return dict(door_clearance=door_clearance,rows=rows,entry=entry,entry_distance_m=distance,lateral_entry_shift_m=lateral_shift,retreat_distance_m=retreat,minimum_outside_payload_clearance_m=minimum,fixed_lift_m=float(full[3]))
    raise RuntimeError('No complete outside reconfiguration and strict insertion path: '+str(failures[-3:]))


def insert(policy,obj,target,desired):
    hold=getattr(policy,'receiver_door_hold',None)
    if not hold or obj not in policy.held:return False
    payload=policy.held[obj];arm=payload['arm'];holder=hold['arm']
    canonical=payload.get('carrier_orientation_in_base_xyzw')
    if canonical is None or arm==holder:return False
    opening=next(n for n,s in policy.task.STAGES.items()if s['kind']=='open'and s['fixed']==target)
    def retained():
        return bool(policy.payload_contact(obj)and policy.contact_on(holder,hold['object'],require_closed=True)
                    and policy.receiver_live_open(opening))
    if not retained():return False
    full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float)
    current,q=policy.tools['get_current_eef_pose'](arm=arm)
    holder_point,_=policy.tools['get_current_eef_pose'](arm=holder)
    base,bq,_=policy.backend.get_base_pose_world();rotation=Rotation.from_quat(tc.to_xyzw(bq))
    inward=policy.receiver_inward(target)
    if inward is None:return False
    from carrier_door_clearance import CarrierDoorClearance
    from live_geometry import live_triangles
    kin=FastPlanningKinematics()
    _,triangles=live_triangles(policy.task.MOVABLE[hold['object']],policy.geometry(hold['object']))
    guard=CarrierDoorClearance(kin,full,arm,np.asarray(base),rotation,triangles)
    if policy.task.TASK_KEY=='Task_33_table_drink_snack_door':
        from carrier_surface_clearance import CarrierSurfacesClearance
        import trimesh
        complete_surfaces={}
        for alias,key in ((hold['object'],'door'),(target,'cabinet')):
            body_path=(policy.task.MOVABLE|policy.task.TARGETS)[alias]
            _,surface_triangles=live_triangles(body_path,policy.geometry(alias));surface_triangles=np.asarray(surface_triangles).reshape(-1,3,3)
            if not len(surface_triangles):return False
            complete_surfaces[key]=trimesh.Trimesh(vertices=surface_triangles.reshape(-1,3),faces=np.arange(surface_triangles.size//3).reshape(-1,3),process=False)
        guard=CarrierSurfacesClearance(kin,full,arm,np.asarray(base),rotation,complete_surfaces)
    try:path=build(kin,full,arm,np.asarray(base),rotation,np.asarray(current),q,
        policy.geometry(obj),policy.geometry(target),np.asarray(desired),canonical,np.asarray(inward),guard)
    except RuntimeError as error:
        original_error=str(error)
        if policy.task.TASK_KEY!='Task_33_table_drink_snack_door':
            policy.event('outside_receiver_path_rejected',object=obj,error=original_error,door_clearance_attempts=guard.attempts);return False
        from held_outside_joint_path import build as guarded_build
        import trimesh
        surfaces={}
        for alias in (hold['object'],target):
            original_path=(policy.task.MOVABLE|policy.task.TARGETS)[alias]
            _,actual_triangles=live_triangles(original_path,policy.geometry(alias));actual_triangles=np.asarray(actual_triangles).reshape(-1,3,3)
            if not len(actual_triangles):
                policy.event('outside_receiver_path_rejected',object=obj,error='Missing original live fallback surface: '+alias);return False
            key='door'if alias==hold['object']else'cabinet'
            surfaces[key]=trimesh.Trimesh(vertices=actual_triangles.reshape(-1,3),faces=np.arange(actual_triangles.size//3).reshape(-1,3),process=False)
        try:path=guarded_build(kin,full,arm,np.asarray(base),rotation,np.asarray(current),q,policy.geometry(obj),policy.geometry(target),np.asarray(desired),canonical,np.asarray(inward),guard,surfaces,supported_targets=getattr(policy,'_supported_receiver_targets',{}).get((obj,target),[]))
        except RuntimeError as failure:
            policy.event('original_canonical_insertion_whole_path_unavailable',object=obj,error=str(failure),original_joint_chord_error=original_error)
            from supported_insertion_orientation import search
            try:path=search(policy,obj,target,kin,full,arm,np.asarray(base),rotation,np.asarray(current),q,policy.geometry(obj),policy.geometry(target),np.asarray(desired),canonical,np.asarray(inward),guard,surfaces)
            except RuntimeError as final:
                policy.event('outside_receiver_path_rejected',object=obj,error=str(final),original_joint_chord_error=original_error,door_clearance_attempts=guard.attempts);return False
        policy.event('guarded_outside_joint_connector_preflight',object=obj,original_joint_chord_error=original_error,audit=path['outside_rrt'],complete_original_carrier_door_guard=path['door_clearance'],original_physics_and_predicates_unchanged=True,full_cooked_world_collision_proven=False)
    desired=np.asarray(path.get('desired_native_centre',desired))
    if hasattr(guard,'verify_full'):
        exact=guard.verify_full(path['rows'])
        policy.event('outside_and_insertion_complete_unbounded_world_guard',object=obj,target=target,selected_original_supported_centre=desired,clearance=exact,scope='Original full unbounded arm-sphere to original live door AND cabinet,15mm, <=.04rad joint samples, no physics/native/collision changes.')
        if not exact['clear']:return False
    policy.event('outside_receiver_complete_preflight',object=obj,target=target,
        entry_native_centre=path['entry'],entry_distance_m=path['entry_distance_m'],lateral_entry_shift_m=path['lateral_entry_shift_m'],straight_retreat_m=path['retreat_distance_m'],
        minimum_conservative_payload_front_clearance_m=path['minimum_outside_payload_clearance_m'],
        outside_joint_waypoints=sum(x['phase']=='outside_joint_reconfiguration'for x in path['rows']),
        insertion_waypoints=sum(x['phase']=='cartesian_insertion'for x in path['rows']),
        fixed_carriage_m=path['fixed_lift_m'],original_model_precision_m=.002,
        no_single_distant_joint_command=True,full_arm_collision_preflight=False,
        carrier_original_spheres_live_door_clearance=path['door_clearance'],
        clearance_scope='All canonical carrier-arm spheres vs live authored door triangles, joint samples <=.04rad; not cooked/continuous/world collision proof',
        original_physics_and_predicates_unchanged=True)
    lift=float(full[3]);start=4+6*arm
    for index,row in enumerate(path['rows']):
        if not retained():return False
        command=full.copy();command[start:start+6]=row['joints']
        public=bool(policy.tools['move_to_joint_positions'](command,max_steps=100,settle_steps=8))
        actual,aq=policy.tools['get_current_eef_pose'](arm=arm)
        distance=float(np.linalg.norm(np.asarray(actual)-row['point']))
        angle=math.degrees((Rotation.from_quat(row['quaternion']).inv()*Rotation.from_quat(aq)).magnitude())
        holder_actual,_=policy.tools['get_current_eef_pose'](arm=holder)
        holder_error=float(np.linalg.norm(np.asarray(holder_actual)-holder_point))
        after=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float)
        lift_error=abs(float(after[3]-lift));joint_error=float(np.max(abs(after[start:start+6]-row['joints'])));contact=retained()
        policy.event('outside_receiver_path_step',object=obj,step=index,phase=row['phase'],public_tool_reached=public,
            actual_tcp_error_m=distance,actual_orientation_error_deg=angle,actual_arm_joint_error_rad=joint_error,
            holder_tcp_translation_m=holder_error,fixed_carriage_error_m=lift_error,
            payload_and_door_retained_and_open=contact,preflight_joint_step_rad=row['maximum_joint_step_rad'])
        if not contact or distance>.005 or angle>5. or holder_error>.010 or lift_error>.005 or joint_error>.035:return False
    if 'selected_carrier_orientation_in_base_xyzw' in path:
        payload['carrier_orientation_in_base_xyzw']=np.asarray(path['selected_carrier_orientation_in_base_xyzw']).copy()
        policy.event('supported_insertion_verified_orientation_preserved',object=obj,carrier_orientation_in_base_xyzw=payload['carrier_orientation_in_base_xyzw'],selected_original_supported_centre=desired,all_actual_path_rows_passed=True)
    reached=bool(policy.object_center_to(obj,np.asarray(desired))and retained())
    if reached:payload['_selected_supported_insertion_centre']=np.asarray(desired).copy()
    return reached
