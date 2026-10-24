"""Privileged geometry for tool validation, never used by an agent campaign.

Only observations/target construction use simulator state. Every physical
motion still goes through the normal public tool API.
"""
import math
import os
import time
import numpy as np
from scipy.spatial.transform import Rotation, Slerp

import tools_common as tc


def signed_joint_delta(lower, upper, amount, closing_delta=None):
    """Joint travel in its actual frame, independent of the robot's viewpoint."""
    if closing_delta is not None:
        return float(closing_delta)
    return -min(amount,abs(lower)) if abs(lower)>abs(upper) else min(amount,abs(upper))


def choose_handle_mesh(candidates):
    """Prefer a protruding small part over a large rotated panel's AABB."""
    small=[item for item in candidates if max(item[2])<.35 and np.prod(item[2])<.001]
    return min(small or candidates,key=lambda value:value[0])


def delegate_handle_dock(task_module,name,center,angle_offset,axis):
    """Resolve a reused skill alias before returning to the composed world."""
    actual=getattr(task_module,'WORLD_ALIASES',{}).get(name,name)
    return bool(task_module.HANDLE_DOCK(actual,center,angle_offset,axis=axis))


def mesh_bounds_at_body_pose(vertices,mesh_world,body_world,position,quaternion_wxyz):
    """Replace only the USD body's rigid pose, preserving composed scale."""
    authored=np.asarray(body_world,dtype=float).copy()
    authored[:3,:3]/=np.linalg.norm(authored[:3,:3],axis=0)
    live=np.eye(4);live[:3,:3]=Rotation.from_quat(tc.to_xyzw(quaternion_wxyz)).as_matrix()
    live[:3,3]=np.asarray(position)
    transform=live@np.linalg.inv(authored)@np.asarray(mesh_world)
    points=np.asarray(vertices)@transform[:3,:3].T+transform[:3,3]
    return points.min(0),points.max(0)


def hinge_orbit_delta(base_xy, base_yaw, anchor_xy, angle_rad):
    """Robot-local navigation delta for a rigid rotation about a door hinge."""
    cosine,sine=math.cos(angle_rad),math.sin(angle_rad)
    rotation=np.array([[cosine,-sine],[sine,cosine]])
    base=np.asarray(base_xy,dtype=float)
    anchor=np.asarray(anchor_xy,dtype=float)
    shift=anchor+rotation@(base-anchor)-base
    forward=np.array([math.cos(base_yaw),math.sin(base_yaw)])
    left=np.array([-math.sin(base_yaw),math.cos(base_yaw)])
    return float(shift@forward),float(shift@left),float(angle_rad)


def closing_dock_direction(axis, handle, anchor, closing_delta):
    """Stand opposite the handle's closing tangent so a push closes the door."""
    tangent=np.cross(np.asarray(axis),np.asarray(handle)-np.asarray(anchor))[:2]
    norm=float(np.linalg.norm(tangent))
    if norm<1e-8:
        raise ValueError('Door handle has no horizontal hinge radius')
    return (-1. if closing_delta>=0 else 1.)*tangent/norm


def hinge_chassis_delta(tcp, anchor, axis, angle_rad, base_yaw):
    """Pure chassis translation for a held TCP's next hinge-arc chord."""
    tcp=np.asarray(tcp,dtype=float)
    anchor=np.asarray(anchor,dtype=float)
    next_tcp=anchor+Rotation.from_rotvec(np.asarray(axis)*angle_rad).apply(tcp-anchor)
    shift=(next_tcp-tcp)[:2]
    forward=np.array([math.cos(base_yaw),math.sin(base_yaw)])
    left=np.array([-math.sin(base_yaw),math.cos(base_yaw)])
    return float(shift@forward),float(shift@left),next_tcp


def orbit_open_hinge(backend,world,tools,name,anchor,axis,initial_rotation,delta,arm,record,
                     step_degrees=6.,follow_handle=None,payload_contact=None):
    """Rotate chassis and the closed hand together about the real hinge."""
    if abs(float(axis[2]))<.99:return False
    start,_,start_yaw=tools['get_robot_position']();start=np.asarray(start,dtype=float).copy()
    if follow_handle is not None:
        hand,hand_q=tools['get_current_eef_pose'](arm=arm)
        initial_hand=np.asarray(hand).copy();initial_hand_rotation=Rotation.from_quat(hand_q)
    def progress():
        _,q=world.get_pose(name,env_id=0)
        if hasattr(q,'detach'):q=q.detach().cpu().numpy()
        return math.degrees(float((Rotation.from_quat(tc.to_xyzw(q))*initial_rotation.inv()).as_rotvec()@axis))
    def contact():
        s=backend.get_gripper_diagnostic_snapshot(arm);names=s.get('contact_object_names',[])
        force=np.asarray(s.get('force_norms_by_finger_and_object',[]))
        return bool(s.get('gripper_closed_command') and name in names and force.ndim==2
                    and np.any(force[:,names.index(name)]>.1))
    initial_progress=progress();stalled=0
    for step in range(32):
        if backend.task_completed():return True
        if not contact():return False
        if payload_contact is not None and not payload_contact():return False
        before=progress();remaining=float(delta-before)
        if abs(remaining)<2.:return bool(backend.task_completed())
        relative=math.radians(before-initial_progress+float(np.clip(remaining,-step_degrees,step_degrees)))
        yaw_delta=float(axis[2])*relative
        c,s=math.cos(yaw_delta),math.sin(yaw_delta)
        goal=np.asarray(anchor)[:2]+np.array([[c,-s],[s,c]])@(start[:2]-np.asarray(anchor)[:2])
        wanted_yaw=float(start_yaw+yaw_delta)
        if not backend.navigation_pose_is_free([*goal,wanted_yaw],footprint_scope='body'):
            record('oracle_hinge_orbit_blocked',dict(arm=arm,step=step,door_progress_deg=before,
                   goal=[*goal,wanted_yaw],physical_motion_performed=False))
            return False
        base,_,yaw=tools['get_robot_position']();shift=goal-np.asarray(base)[:2]
        turn=math.atan2(math.sin(wanted_yaw-yaw),math.cos(wanted_yaw-yaw))
        result=tools['navigate_relative'](forward_m=float(shift@np.array([math.cos(yaw),math.sin(yaw)])),
            lateral_m=float(shift@np.array([-math.sin(yaw),math.cos(yaw)])),delta_yaw=turn)
        retained=contact();followed=None
        if result.get('success') and retained and follow_handle is not None:
            # Track the commanded next hinge angle. Chasing the spring door's
            # lagging measured pose after the base settles can pull it closed.
            planned=Rotation.from_rotvec(np.asarray(axis)*relative)
            followed=bool(follow_handle(np.asarray(anchor)+planned.apply(initial_hand-np.asarray(anchor)),
                                       (planned*initial_hand_rotation).as_quat(),arm))
            retained=contact()
        after=progress();gain=math.copysign(1.,delta)*(after-before)
        payload_retained=True if payload_contact is None else bool(payload_contact())
        record('oracle_hinge_base_orbit',dict(arm=arm,step=step,door_before_deg=before,
            door_after_deg=after,actual_named_handle_contact=retained,target_base=[*goal,wanted_yaw],
            result=result,shared_lift_fixed=True,arm_targets_preserved=follow_handle is None,
            planned_hinge_hand_refined=followed,payload_contact_after=payload_retained))
        if not result.get('success') or not retained or followed is False or not payload_retained:return False
        if backend.task_completed():return True
        stalled=stalled+1 if gain<.25 else 0
        if stalled>=3:return False
    return bool(backend.task_completed())


def recover_free_arms(tools,allowed,order=(0,1),open_before_home=True):
    """Recover only free arms; a manipulation retry must retain the payload."""
    recovered={}
    for arm in dict.fromkeys(order):
        if arm not in allowed:continue
        if open_before_home:tools['open_gripper'](arm=arm)
        recovered[arm]=tc.home(arm)
        if not open_before_home:tools['open_gripper'](arm=arm)
    return recovered


def linear_chassis_pull(backend,world,tools,name,axis,remaining,arm,record):
    """Translate a real closed-handle grasp without exhausting arm extension."""
    def position():
        value=world.get_pose(name,env_id=0)[0]
        return np.asarray(value.detach().cpu() if hasattr(value,'detach') else value,dtype=float)
    before=position().copy();axis=np.asarray(axis);stalled=0
    for step in range(24):
        if backend.task_completed():return True
        if not tools['check_object_in_hand'](arm=arm):return False
        travelled=float((position()-before)@axis);todo=float(remaining-travelled)
        if abs(todo)<.003:return bool(backend.task_completed())
        delta=axis*float(np.clip(todo,-.02,.02));_,_,yaw=tools['get_robot_position']()
        result=tools['navigate_relative'](forward_m=float(delta[:2]@np.array([math.cos(yaw),math.sin(yaw)])),
                   lateral_m=float(delta[:2]@np.array([-math.sin(yaw),math.cos(yaw)])))
        after=float((position()-before)@axis)
        record('oracle_slider_chassis_pull',dict(step=step,object=name,actual_joint_travel_m=after,
               requested_remaining_m=todo,result=result,hand_kept_closed=True))
        if not result.get('success'):return False
        stalled=stalled+1 if abs(after-travelled)<.001 else 0
        if stalled>=3:return False
    return bool(backend.task_completed())


def staged_cup_grasp(pregrasp_pose, grasp_pose, object_name, arm, tools,
                     geometry, measured_pose, linear_move, record, finish_grasp=None,
                     staging_extra_height=.08,staging_fallback=None):
    """Orient outside the cup, then approach without a free-space wrist sweep."""
    grasp, q_xyzw = (np.asarray(value, dtype=float) for value in grasp_pose)
    pre, _ = pregrasp_pose
    rotation = Rotation.from_quat(q_xyzw)
    forward = rotation.apply([1., 0., 0.])
    initial_position, initial_quaternion = measured_pose(object_name)
    initial_position = np.asarray(initial_position, dtype=float)
    initial_rotation = Rotation.from_quat(tc.to_xyzw(initial_quaternion))
    cup = geometry(object_name)
    far = grasp-.18*forward
    staging = far.copy()
    staging[2] = max(float(staging[2])+staging_extra_height, float(cup['points'][:, 2].max())+.05)

    def failure(reason):
        record('oracle_cup_safe_pregrasp_failure', {'reason': reason, 'arm': arm})
        return dict(success=False, object_name=object_name, arm=arm,
                    pregrasp_reached=False, grasp_reached=False,
                    gripper_closed=False, postgrasp_lift_reached=False,
                    object_retained=False, retention_established=False,
                    failure_phase='manual_safe_pregrasp', failure_code=reason)

    def unchanged(phase):
        position, quaternion = measured_pose(object_name)
        displacement = float(np.linalg.norm(np.asarray(position)-initial_position))
        angle = math.degrees((initial_rotation.inv()*Rotation.from_quat(tc.to_xyzw(quaternion))).magnitude())
        record('oracle_cup_safe_pregrasp_object_check', dict(
            phase=phase, arm=arm, position=np.asarray(position).tolist(),
            displacement_m=displacement, rotation_deg=angle,
            unchanged=displacement<=.003 and angle<=3.))
        return displacement<=.003 and angle<=3.

    record('oracle_cup_safe_pregrasp_targets', dict(arm=arm,
        staging=staging.tolist(), far_pregrasp=far.tolist(),
        pregrasp=np.asarray(pre).tolist(), grasp=grasp.tolist(),
        quaternion_xyzw=q_xyzw.tolist(), free_space_standoff_m=.18))
    if not tools['move_hand']((staging, q_xyzw), arm=arm, allow_lift=True):
        reached=bool(staging_fallback and staging_fallback((staging,q_xyzw),arm))
        record('oracle_safe_staging_normal_ik_fallback',dict(arm=arm,reached=reached,
               same_world_target=staging.tolist(),normal_public_joint_motion=True))
        if not reached:return failure('SAFE_STAGING_NOT_REACHED')
    if not unchanged('after_free_space_staging'):
        return failure('CUP_MOVED_DURING_SAFE_STAGING')
    # Keep the acquired wrist orientation and the lift carriage fixed during
    # lowering and short approach. Each segment uses normal IK/joint tools.
    current, actual_q = tools['get_current_eef_pose'](arm=arm)
    orientation_error = math.degrees((Rotation.from_quat(actual_q).inv()*rotation).magnitude())
    if orientation_error>5.:
        return failure('SAFE_STAGING_ORIENTATION_NOT_REACHED')
    for phase, target in (('lower_behind_cup', far), ('approach_to_pregrasp', np.asarray(pre))):
        current, _ = tools['get_current_eef_pose'](arm=arm)
        current = np.asarray(current)
        count = max(1, math.ceil(float(np.linalg.norm(target-current))/.015))
        for index in range(1, count+1):
            waypoint = current+(target-current)*(index/count)
            if not linear_move(waypoint, q_xyzw, arm):
                return failure('SAFE_APPROACH_NOT_REACHED')
            if not unchanged(phase):
                return failure('CUP_MOVED_BEFORE_CONTACT_APPROACH')
    # This public sequence still performs real finger closure, the original
    # measured10cm lift and physical contact verification. It starts from an
    # already oriented pregrasp instead of planning from home beside the cup.
    if finish_grasp is not None:
        return finish_grasp(pregrasp_pose, grasp_pose, object_name, arm)
    return tools['grasp_object'](pregrasp_pose, grasp_pose, object_name, arm=arm)


def install(backend, task_module, tools, record):
    from pxr import Gf, Usd, UsdGeom, UsdPhysics
    import omni.usd
    from robolab.core.world.world_state import get_world
    from robolab.tasks.single_skill_tasks import _usd_joint
    stage = omni.usd.get_context().get_stage()
    original_world = get_world(backend.env)
    class AliasedWorld:
        def __getattr__(self,name):
            return getattr(original_world,name)
        def get_pose(self,name,**kwargs):
            return original_world.get_pose(getattr(task_module,'WORLD_ALIASES',{}).get(name,name),**kwargs)
        def get_bbox(self,name,**kwargs):
            return original_world.get_bbox(getattr(task_module,'WORLD_ALIASES',{}).get(name,name),**kwargs)
    world = AliasedWorld()
    origin = backend.env.scene.env_origins[0].detach().cpu().numpy()
    movable = dict(task_module.MOVABLE)
    targets = dict(task_module.TARGETS)
    names = movable | targets
    task_id=int(task_module.__name__.split('task_')[-1].split('_')[0])

    def alias(phrase):
        if phrase in names:
            return phrase
        if 'door' in movable:
            return 'door'
        if 'drawer' in movable:
            return 'drawer'
        if 'basket' in movable:
            return 'basket'
        for token, key in [('cabinet','cabinet'), ('wooden box','cabinet'), ('storage','box'),
                           ('box','box'), ('bowl','bowl'), ('can','can'), ('cup','cup'),
                           ('plate','plate'), ('table','table')]:
            if token in phrase and key in names:
                return key
        if not movable and 'target' in targets:
            return 'target'
        return None

    def runtime_prim(path):
        return stage.GetPrimAtPath('/World/envs/env_0/scene'+path.removeprefix('/root'))

    def geometry(phrase):
        key = alias(phrase)
        if key is not None:
            actual_key = getattr(task_module, 'WORLD_ALIASES', {}).get(key, key)
            corners, center = world.get_bbox(actual_key, env_id=0)
            pos, quat = world.get_pose(actual_key, env_id=0)
            corners = np.asarray(corners)+origin
            center = np.asarray(center)+origin
            quat = np.asarray(quat.detach().cpu())
        else:
            path = '/root/furnished_living_and_dining/dining_table'
            prim = runtime_prim(path)
            if not prim.IsValid():
                raise ValueError(f'No oracle geometry for {phrase!r}')
            bounds = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_]).ComputeWorldBound(prim).ComputeAlignedRange()
            lo, hi = np.asarray(bounds.GetMin()), np.asarray(bounds.GetMax())
            corners = np.array([[x,y,z] for x in (lo[0],hi[0]) for y in (lo[1],hi[1]) for z in (lo[2],hi[2])])
            center = corners.mean(axis=0)
            quat = np.array([1.,0.,0.,0.])
        # Densify the actual bounds to make the shared point-cloud geometry
        # routines usable without SAM3, depth noise, or Molmo.
        lo, hi = corners.min(axis=0), corners.max(axis=0)
        points = np.array([[x,y,z] for x in np.linspace(lo[0],hi[0],9)
                           for y in np.linspace(lo[1],hi[1],9) for z in (lo[2],hi[2])])
        if key in movable:
            body=runtime_prim(movable[key])
            cache=UsdGeom.XformCache()
            authored=cache.GetLocalToWorldTransform(body)
            current=np.eye(4)
            current[:3,:3]=Rotation.from_quat(tc.to_xyzw(quat)).as_matrix()
            current[:3,3]=np.asarray(pos.detach().cpu())+origin
            authored_np=np.asarray(authored).T
            # Preserve authored scale while replacing only the rigid pose.
            scales=np.linalg.norm(authored_np[:3,:3],axis=0)
            authored_rigid=authored_np.copy()
            authored_rigid[:3,:3]/=scales
            correction=current@np.linalg.inv(authored_rigid)
            samples=[]
            for prim in Usd.PrimRange(body):
                if not prim.IsA(UsdGeom.Mesh):
                    continue
                vertices=np.asarray(UsdGeom.Mesh(prim).GetPointsAttr().Get())
                if not len(vertices):
                    continue
                vertices=vertices[::max(1,len(vertices)//4000)]
                transform=correction@np.asarray(cache.GetLocalToWorldTransform(prim)).T
                samples.append(vertices@transform[:3,:3].T+transform[:3,3])
            if samples:
                points=np.concatenate(samples)
        return {'name': key or phrase, 'position':center, 'quaternion_wxyz':quat,
                'extent':hi-lo, 'points':points, 'corners':corners}

    bowl_variant={'attempt':0}
    airfryer_variant={'fallback':False,'initial_position':None}
    open_door_variant={'offset':0.}
    microwave_close_variant={'fallback':False,'initial_rotation':None,'phase_started':None}

    def candidates(phrase):
        obj = geometry(phrase)
        center = obj['position'].copy()
        if obj['name']=='banana':
            pts=obj['points'];xy=pts[:,:2]-pts[:,:2].mean(axis=0)
            _,basis=np.linalg.eigh(xy.T@xy)
            along=xy@basis[:,-1]
            band=pts[(along>=np.percentile(along,40))&(along<=np.percentile(along,60))]
            center=np.median(band,axis=0)
        elif obj['name']=='cup' and task_id==19:
            # The handle shifts the whole-mug bbox midpoint away from the
            # body. Pinch the dense body surface, retaining the chosen roll.
            center[:2]=np.median(obj['points'][:,:2],axis=0)
        elif obj['name']=='bowl':
            # Pinch material at the near rim, never the empty bowl centre.
            pts=obj['points']
            rim=pts[pts[:,2]>=np.percentile(pts[:,2],85)]
            base_xy=np.asarray(tools['get_robot_position']()[0])[:2]
            distances=np.linalg.norm(rim[:,:2]-base_xy,axis=1)
            center=np.median(rim[distances<=np.percentile(distances,15)],axis=0)
            # Seat both pads on the rim wall instead of its knife edge.  A
            # 1 cm inward shift and 1.5 cm depth preserved the requested
            # horizontal/top-down grasp while preventing the bowl from
            # slipping during grasp_object's mandatory 10 cm lift.
            inward=obj['position'][:2]-center[:2]
            norm=max(float(np.linalg.norm(inward)),1e-9)
            center[:2]+=.010*inward/norm
            center[2]-=.015
        base = tools['get_robot_position']()[0]
        forward = tc.normalize_xy(center[:2]-base[:2])
        lateral = np.array([-forward[1],forward[0],0.])
        # The opening/closing axis spans the object's short horizontal axis.
        # For the banana this is the requested 90-degree wrist turn: the two
        # fingers straddle its sides instead of approaching its two ends.
        xy = obj['points'][:,:2]-obj['points'][:,:2].mean(axis=0)
        _, vectors = np.linalg.eigh(xy.T@xy)
        jaw = np.array([*vectors[:,0],0.])
        if obj['name']=='bowl':
            # A top-down bowl grasp must keep the two fingers horizontal in
            # the robot's left/right direction.  Following the local rim
            # tangent made the wrist yaw change with the sampled bowl pose and
            # produced the unwanted 90-degree flange roll seen in Task 16.
            jaw=lateral
            # With a left/right opening axis, pinch the matching *side* rim.
            # The earlier near/front rim was tangential to this jaw axis, so
            # both pads could touch yet the bowl slid 4.8 cm during lift.
            rim=obj['points'][obj['points'][:,2]>=np.percentile(obj['points'][:,2],85)]
            projection=(rim[:,:2]-obj['position'][:2])@lateral[:2]
            signed_projection=projection*(-1. if bowl_variant['attempt']==1 else 1.)
            side=rim[signed_projection>=np.percentile(signed_projection,85)]
            center=np.median(side,axis=0)
            inward=obj['position'][:2]-center[:2]
            center[:2]+=.012*inward/max(float(np.linalg.norm(inward)),1e-9)
            center[2]-=.020+.003*bowl_variant['attempt']
        down = np.array([0.,0.,-1.])
        top_q = tc._quat_wxyz_from_matrix(np.column_stack((down,jaw,np.cross(down,jaw))))
        def tilted_top(angle_deg):
            approach=(math.cos(math.radians(angle_deg))*down+
                      math.sin(math.radians(angle_deg))*forward)
            opening=jaw-np.dot(jaw,approach)*approach
            opening/=np.linalg.norm(opening)
            return tc._quat_wxyz_from_matrix(
                np.column_stack((approach,opening,np.cross(approach,opening))))
        near_top_q=tilted_top(15)
        front_down_q=tilted_top(30)
        front_q = tc.rotate_wxyz(tc.horizontal_wxyz(forward), lateral, math.pi/4)
        horizontal_q = tc.horizontal_wxyz(forward)
        if task_id==0:
            center[2]=max(float(center[2]),float(obj['points'][:,2].min())+.04)
        if getattr(task_module,'HORIZONTAL_ALONG_OBJECT',False):
            along=np.array([-jaw[1],jaw[0],0.])
            if np.dot(along,forward)<0:along=-along
            horizontal_q=tc.horizontal_wxyz(along)
        if task_id==7:
            center[:2]=np.median(obj['points'][:,:2],axis=0)
            center[2]=float(obj['points'][:,2].min())+.035
            record('oracle_cup_body_candidate',{'grasp':center.tolist(),
                'strategy':'horizontal_lower_body_pinch'})
        poses=[]
        pre_orientations=[]
        # Try the requested vertical grasp first. Only if it is infeasible,
        # permit the same jaw direction tilted 15, then 30 degrees toward the
        # object.  The 30-degree candidate is the least-invasive escape from a
        # vertical-wrist singularity and remains a front-down grasp; it is not
        # a horizontal substitution.
        selected = ((top_q,near_top_q,front_down_q) if task_id in (1,5,16,19) else
                    (horizontal_q,) if task_id == 7 else (top_q,front_q,horizontal_q))
        if task_id == 15:
            # The can's nearly circular footprint makes its PCA axis unstable.
            # Keep the opening horizontal and the TCP pointing forward/down.
            jaw=lateral
            selected=tuple(tilted_top(angle) for angle in (45,55,65))
        for q in selected:
            if task_id==19:
                # Prefer the equivalent wrist roll that repeatedly reached
                # the drawer cup without pushing it onto the rim.
                poses.append((center.copy(),tc.rotate_wxyz(q,tc._approach_vector(q),math.pi)))
                poses.append((center.copy(),q))
                continue
            poses.append((center.copy(),q))
            # Task 16 uses one fixed horizontal jaw orientation.  Rotating the
            # wrist about the vertical approach axis adds no new antipodal
            # grasp for a symmetric parallel gripper and made the diagnostic
            # motion visually and kinematically inconsistent.
            if task_id not in (7,15,16):
                poses.append((center.copy(),tc.rotate_wxyz(q,tc._approach_vector(q),math.pi)))
        if task_id == 15:
            pre_orientations=[q for _,q in poses]
        elif task_id == 16:
            # Preserve the exact jaw orientation between pregrasp and grasp.
            # The fallback candidates only tilt the approach toward the robot;
            # they never roll the gripper around the downward approach axis.
            pre_orientations=[q for _,q in poses]
        elif task_id == 19:
            # Preserve each candidate's wrist orientation through the narrow
            # drawer opening.  The old independent pregrasp rotation forced a
            # large wrist turn beside the rim and made otherwise valid top-
            # down grasps intermittently infeasible.
            pre_orientations=[q for _,q in poses]
        else:
            pre_orientations=[q for _,q in poses]
        clearance=.10 if task_id==7 else .06 if task_id in (1,5) else .08 if task_id in (15,16,19) else .06
        pres = [(p-clearance*tc._approach_vector(q),pre_q.copy())
                for (p,q),pre_q in zip(poses,pre_orientations)]
        if task_id in (15,16,19):
            container=geometry('box' if task_id in (15,16) else 'drawer')
            rim=float(container['points'][:,2].max())
            # Clear the container rim without forcing the TCP to an
            # unreachable high pose. Three centimetres is enough for a
            # collision-free vertical approach here.
            pres=[(np.array([p[0],p[1],max(p[2],rim+.03)]),q) for p,q in pres]
        record('oracle_grasp_candidates', {'object':obj['name'],
            'poses':[(p.tolist(),q.tolist()) for p,q in poses],
            'pregrasps':[(p.tolist(),q.tolist()) for p,q in pres],
            'quaternion_order':'wxyz'})
        return pres, poses

    cabinet_support={}
    def cabinet_opening(source):
        """Privileged ray bundle through an empty opening, including clearance."""
        import carb
        from omni.physx import get_physx_scene_query_interface
        cabinet=geometry('cabinet')
        lo,hi=cabinet['points'].min(0),cabinet['points'].max(0)
        base=np.asarray(tools['get_robot_position']()[0])
        # The insertion keeps the current chassis/wrist heading. Rays aimed
        # at the cabinet centre tested a different diagonal corridor, leaving
        # the opened hand beside the sliding panel during actual insertion.
        _,_,yaw=tools['get_robot_position']()
        forward=np.array([math.cos(yaw),math.sin(yaw),0.])
        lateral=np.array([-forward[1],forward[0],0.])
        extent=np.ptp(source['points'],axis=0)
        # Fully open finger colliders extend 8.2 cm from the TCP along the jaw
        # axis. Reserve 9.5 cm per side for that envelope and grasp drift, not
        # only the cup's approximately 5.8 cm circumscribed half-width.
        half_width=max(.095,.5*np.linalg.norm(extent[:2]))
        half_height=.5*extent[2]
        free=[]
        query=get_physx_scene_query_interface()
        probe=cabinet['position'].copy(); probe[2]=hi[2]+.5
        probe_hit=query.raycast_closest(carb.Float3(*map(float,probe)),
            carb.Float3(0.,0.,-1.),float(hi[2]-lo[2]+1.))
        if not probe_hit['hit']:
            raise RuntimeError('Cabinet ray query did not detect its top/shelf; refusing an unverified empty corridor')
        front_projection=float((cabinet['corners']@forward).min())
        z_values=np.linspace(lo[2]+.025+half_height,hi[2]-.025-half_height,9)
        if z_values[0]<=z_values[-1] and np.all((hi-lo)[:2]>2*half_width):
            for x in np.linspace(lo[0]+half_width,hi[0]-half_width,7):
                for y,z in ((y,z) for y in np.linspace(lo[1]+half_width,hi[1]-half_width,7) for z in z_values):
                    point=np.array([x,y,z])
                    clear=True
                    for sideways in (-half_width,0.,half_width):
                        for vertical in (-half_height,0.,half_height):
                            end=point+sideways*lateral+np.array([0.,0.,vertical])
                            depth=max(.01,float(end@forward)-front_projection)+.06
                            start=end-depth*forward
                            hit=query.raycast_closest(carb.Float3(*map(float,start)),
                                carb.Float3(*map(float,forward)),depth)
                            if hit['hit']:
                                clear=False
                                break
                        if not clear:break
                    if clear:free.append(point)
        selected=min(free,key=lambda p:np.linalg.norm(p-base)) if free else None
        if selected is not None:
            support=query.raycast_closest(carb.Float3(*map(float,selected)),
                carb.Float3(0.,0.,-1.),float(selected[2]-lo[2]+.10))
            if not support['hit']:
                record('oracle_cabinet_support_failure',{'slot':selected.tolist()})
                return None
            cabinet_support['floor_z']=float(support['position'][2])
            selected[2]=max(float(selected[2]),cabinet_support['floor_z']+half_height+.012)
            record('oracle_cabinet_support',{'position':list(support['position']),
                'collider':str(support.get('collision',support.get('rigidBody'))),
                'selected_object_center':selected.tolist(),
                'cabinet_bbox_bottom_z':float(lo[2])})
        record('oracle_cabinet_opening',{'candidate_count':441,'clear_candidates':len(free),
            'object_envelope_m':extent.tolist(),'ray_bundle_half_width_m':half_width,
            'selected_object_center':None if selected is None else selected.tolist(),
            'method':'nine_physx_rays_per_horizontal_insertion_corridor'})
        return selected

    def ik_line(target, quaternion_xyzw, arm, *, step=.05, include_lift=True):
        """Execute a fixed-wrist Cartesian line through the public IK tools."""
        start,_=tools['get_current_eef_pose'](arm=arm)
        start=np.asarray(start,dtype=float)
        target=np.asarray(target,dtype=float)
        count=max(1,int(math.ceil(np.linalg.norm(target-start)/step)))
        for fraction in np.linspace(1/count,1.,count):
            point=start+(target-start)*fraction
            if not tc.try_move_to(point,tc.to_wxyz(quaternion_xyzw),arm=arm,
                                  max_steps=60,settle_steps=6,
                                  include_lift=include_lift):
                return False
        return True

    def ik_pose_line(target, quaternion_xyzw, arm, *, include_lift=True):
        start,start_q=tools['get_current_eef_pose'](arm=arm)
        start=np.asarray(start,dtype=float)
        target=np.asarray(target,dtype=float)
        rotations=Rotation.from_quat([start_q,quaternion_xyzw])
        angle=float((rotations[0].inv()*rotations[1]).magnitude())
        count=max(1,int(math.ceil(np.linalg.norm(target-start)/.025)),
                  int(math.ceil(angle/math.radians(15))))
        interpolation=Slerp([0.,1.],rotations)
        for fraction in np.linspace(1/count,1.,count):
            if not tc.try_move_to(start+(target-start)*fraction,
                    tc.to_wxyz(interpolation(fraction).as_quat()),arm=arm,
                    max_steps=80,settle_steps=6,include_lift=include_lift):
                return False
        return True

    def navigate(phrase, **kwargs):
        obj = geometry(phrase)
        center = obj['position']
        handle_dock=getattr(task_module,'HANDLE_DOCK',None);handle_axis=None
        if handle_dock is not None and obj['name'] in movable:
            fixture=joint_geometry();center=fixture[-1];handle_axis=fixture[3]
        elif task_id in (23,28,30,31,33,35,40) and obj['name'] in movable and (
                task_id!=30 or airfryer_variant['fallback']):
            # Dock relative to the handle, not the middle of the drawer box.
            # Otherwise pulling a long drawer leaves the wrist too close to
            # the shoulder well before the required opening displacement.
            center=joint_geometry()[-1]
        base = np.asarray(tools['get_robot_position']()[0])
        record('oracle_navigation_geometry', {'object':obj['name'],
            'center':center.tolist(), 'bounds':obj['corners'].tolist(), 'base':base.tolist()})
        if handle_dock is not None:
            return delegate_handle_dock(task_module,obj['name'],center,open_door_variant['offset'],handle_axis)
        angle = math.atan2(base[1]-center[1],base[0]-center[0])
        if task_id==30 and airfryer_variant['fallback']:
            _,_,_,axis,_,_=joint_geometry()
            push=tc.normalize_xy(axis[:2])[:2]
            left=np.array([-push[1],push[0]])
            yaw=math.atan2(push[1],push[0])
            # Align the primary left shoulder with the handle instead of
            # placing the handle between the shoulders. The old centre dock
            # made both arms cross the chassis before a long closing push.
            for distance in (.48,.52,.56,.60):
                xy=center[:2]-distance*push-.22*left
                goal=[*xy,yaw]
                if not backend.navigation_pose_is_reachable(goal,footprint_scope='body',yaw_bins=8):
                    continue
                prepared=backend._prepared_navigation_plan
                route={'success':True,'goal_pose_world_xyyaw':goal,'footprint_scope':'body',
                    'footprint_joint_positions':prepared['joint_positions'].tolist()}
                record('oracle_airfryer_shoulder_dock',{'goal':goal,'distance_m':distance,
                    'shoulder_lateral_offset_m':.22})
                result=tools['navigate_to_pose'](route)
                if result.get('requested_goal_reached'):
                    tools['save_current_observation']('after_navigation')
                    return True
                return False
        if task_id==40 and microwave_close_variant['fallback']:
            live,joint,_,axis,anchor,handle=joint_geometry()
            current_root=Rotation.from_quat(tc.to_xyzw(live['quaternion_wxyz']))
            progressed=math.degrees(float(np.dot((current_root*
                microwave_close_variant['initial_rotation'].inv()).as_rotvec(),axis)))
            remaining=float(task_module.REFERENCE.delta)-progressed
            closed_handle=anchor+Rotation.from_rotvec(axis*math.radians(remaining)).apply(handle-anchor)
            for distance in (.36,.40,.44,.48,.52):
                goal=[float(closed_handle[0]+.23),float(handle[1]+distance),-math.pi/2]
                if not backend.navigation_pose_is_reachable(goal,footprint_scope='body',yaw_bins=8):
                    continue
                prepared=backend._prepared_navigation_plan
                route={'success':True,'goal_pose_world_xyyaw':goal,'footprint_scope':'body',
                    'footprint_joint_positions':prepared['joint_positions'].tolist()}
                record('oracle_microwave_residual_right_shoulder_dock',{'goal':goal,
                    'actual_remaining_deg':remaining,'closed_handle':closed_handle.tolist()})
                result=tools['navigate_to_pose'](route)
                if result.get('requested_goal_reached'):
                    tools['save_current_observation']('after_navigation')
                    return True
                return False
        closing_outward=None
        if task_id==40:
            _,_,_,axis,anchor,handle=joint_geometry()
            closing_outward=closing_dock_direction(axis,handle,anchor,float(task_module.REFERENCE.delta))
            angle=math.atan2(closing_outward[1],closing_outward[0])
        if task_id in (31,33):
            angle+=open_door_variant['offset']
        angles=[angle+x for x in (0.,.26,-.26,.52,-.52,1.05,-1.05,math.pi)]
        angles += [0.,math.pi/2,math.pi,-math.pi/2]
        distances=(.48,.52,.56,.58,.65,.75,.90) if task_id in (1,5,7,15,16,19,28,31,35) else (.58,.65,.75,.90)
        for distance in distances:
            for theta in angles:
                if closing_outward is not None and np.dot(
                    np.array([math.cos(theta),math.sin(theta)]),closing_outward)<.25:
                    continue
                xy = center[:2]+distance*np.array([math.cos(theta),math.sin(theta)])
                goal = [*xy, math.atan2(center[1]-xy[1],center[0]-xy[0])]
                if not backend.navigation_pose_is_reachable(goal, footprint_scope='body', yaw_bins=8):
                    continue
                prepared = backend._prepared_navigation_plan
                route = {'success':True, 'goal_pose_world_xyyaw':goal,
                         'footprint_scope':'body', 'footprint_joint_positions':prepared['joint_positions'].tolist()}
                record('oracle_navigation_goal', {'object':obj['name'],'goal':goal})
                result = tools['navigate_to_pose'](route)
                if result.get('requested_goal_reached'):
                    tools['save_current_observation']('after_navigation')
                    if task_id==7:
                        cabinet_opening(geometry('cup'))
                    return True
                # One exact retry handles a settled but unconfirmed endpoint.
                if result.get('distance_from_requested_goal_m',1.) < .08:
                    return bool(tools['navigate_to_pose'](goal).get('requested_goal_reached'))
                return False
        record('oracle_navigation_failure', {'object':obj['name'],'reason':'no collision-free dock'})
        return False

    def joint_geometry():
        name,path = next(iter(movable.items()))
        body = runtime_prim(path)
        joints = [p for p in Usd.PrimRange(body) if p.IsA(UsdPhysics.Joint)]
        if not joints:
            raise ValueError(f'No joint under {path}')
        joint = joints[0]
        fixed = stage.GetPrimAtPath(joint.GetRelationship('physics:body0').GetTargets()[0])
        axis = np.asarray(_usd_joint._joint_axis_world(stage,joint))
        anchor = np.asarray(_usd_joint._joint_anchor_world(joint,fixed))
        obj = geometry(name)
        # Find handle mesh using authored part names; otherwise use the front
        # protruding edge of the exact moving-part bounds.
        meshes = [p for p in Usd.PrimRange(body) if p.IsA(UsdGeom.Mesh)]
        handles = [p for p in meshes if any(k in str(p.GetPath()).lower() for k in ('handle','knob'))]
        cache=UsdGeom.XformCache()
        authored_body=np.asarray(cache.GetLocalToWorldTransform(body)).T
        root,body_q=world.get_pose(name,env_id=0)
        if hasattr(root,'detach'):root=root.detach().cpu().numpy()
        if hasattr(body_q,'detach'):body_q=body_q.detach().cpu().numpy()
        root=np.asarray(root)+origin;body_q=np.asarray(body_q)
        def live_bounds(mesh):
            # Fabric may leave USD at the closed pose when a fresh closing
            # policy is installed. Compare the USD body's own rigid frame
            # with its actual actor pose; never pair a rest handle with a
            # newly opened body reference or apply a live pose twice.
            vertices=np.asarray(UsdGeom.Mesh(mesh).GetPointsAttr().Get())
            return mesh_bounds_at_body_pose(vertices,np.asarray(cache.GetLocalToWorldTransform(mesh)).T,
                                            authored_body,root,body_q)
        if handles:
            selected_handle=handles[0]
            if task_id==30 and airfryer_variant['fallback']:
                base=np.asarray(tools['get_robot_position']()[0])
                approach=tc.normalize_xy(obj['position'][:2]-base[:2])
                # E_handle is a U-shaped frame; E_hendle1 is its front bar.
                # Pushing at the frame's centre asks the open fingers to pass
                # through that bar. Use the frontmost named handle surface.
                selected_handle=min(handles,key=lambda mesh:float(
                    np.dot(sum(live_bounds(mesh))*.5-base,approach)))
            lo,hi=live_bounds(selected_handle)
            grasp=(lo+hi)/2
        else:
            base = np.asarray(tools['get_robot_position']()[0])
            forward=tc.normalize_xy(obj['position'][:2]-base[:2])
            # Meshes in these assets often have hashed names. Select the
            # frontmost protruding mesh rather than the whole drawer's centre
            # (which is several cm below its handle).
            candidates=[]
            for mesh in meshes:
                lo,hi=live_bounds(mesh)
                center=(lo+hi)/2
                front_distance=float(np.dot(center-base,forward)-np.dot(hi-lo,np.abs(forward))*.5)
                candidates.append((front_distance,center,hi-lo))
            if not candidates:
                raise ValueError('No mesh bounds for handle')
            # A rotated drawer panel's world AABB can protrude farther than
            # its handle. Prefer a small handle/knob mesh, then its proximity;
            # never use the broad panel merely because its AABB is nearer.
            _,grasp,extent=choose_handle_mesh(candidates)
        record('oracle_joint_geometry', {'object':name,'axis':axis.tolist(),'anchor':anchor.tolist(),
            'grasp':grasp.tolist(),'joint':str(joint.GetPath()),
            'target_geometry':'original_mesh_at_live_body_pose','actual_body_root':root.tolist(),
            'usd_body_root':authored_body[:3,3].tolist()})
        return obj,joint,fixed,axis,anchor,grasp

    def articulate(phrase, amount, arm=0, direction=1., **kwargs):
        if os.environ.get('ROBOLAB_ORACLE_VIOLENT_HANDLE_POKE') == '1':
            # Test-only: move the chassis close enough that the ordinary arm
            # can actually reach the fixture before commanding the deliberate
            # 6 cm overrun.  Without this, the test only exercises IK failure.
            violent_approach=.06 if task_id==21 else .12
            approach=tools['navigate_relative'](forward_m=violent_approach)
            record('oracle_violent_handle_base_approach', {
                'forward_m': violent_approach,
                'result': approach,
            })
        if task_id==30 and not airfryer_variant['fallback']:
            approach=tools['navigate_relative'](forward_m=.10)
            record('oracle_airfryer_close_base_approach',{'forward_m':.10,'result':approach})
        initial_obj,joint,_,axis,_,initial_grasp=joint_geometry()
        initial_position,initial_quaternion=world.get_pose(initial_obj['name'],env_id=0)
        if hasattr(initial_position,'detach'):
            initial_position=initial_position.detach().cpu().numpy()
        if hasattr(initial_quaternion,'detach'):
            initial_quaternion=initial_quaternion.detach().cpu().numpy()
        initial_position=np.asarray(initial_position,dtype=float).copy()
        initial_rotation=Rotation.from_quat(tc.to_xyzw(initial_quaternion))
        lower=float(joint.GetAttribute('physics:lowerLimit').Get())
        upper=float(joint.GetAttribute('physics:upperLimit').Get())
        reference=getattr(task_module,'REFERENCE',None)
        delta=signed_joint_delta(lower,upper,amount,
            float(reference.delta) if direction<0 and reference is not None else None)
        if task_id == 30 and not joint.IsA(UsdPhysics.RevoluteJoint) and direction < 0:
            # The air-fryer basket previously stopped 3.6 cm outside the
            # 2-cm success tolerance because the TCP target ended exactly at
            # the nominal joint limit.  Command a 5-cm geometric overshoot;
            # the asset joint limit remains the physical stop, while the hand
            # continues applying closing pressure until the predicate fires.
            delta += math.copysign(.05, delta)
            record('oracle_airfryer_close_overshoot', {
                'nominal_delta_m': float(reference.delta),
                'commanded_delta_m': delta,
                'overshoot_m': .05,
            })
        if task_id==30:
            if airfryer_variant['initial_position'] is None:
                airfryer_variant['initial_position']=initial_position.copy()
            elif airfryer_variant['fallback']:
                completed_travel=float(np.dot(initial_position-airfryer_variant['initial_position'],axis))
                delta-=completed_travel
                record('oracle_airfryer_residual_push',{'previous_physical_travel_m':completed_travel,
                    'remaining_command_m':delta,'normal_front_bar_redock':True})
        if task_id==40:
            if microwave_close_variant['initial_rotation'] is None:
                microwave_close_variant['initial_rotation']=initial_rotation
                microwave_close_variant['phase_started']=time.monotonic()
            elif microwave_close_variant['fallback']:
                progressed=math.degrees(float(np.dot((initial_rotation*
                    microwave_close_variant['initial_rotation'].inv()).as_rotvec(),axis)))
                delta-=progressed
                record('oracle_microwave_residual_close',{'previous_actual_travel_deg':progressed,
                    'remaining_command_deg':delta,'scene_or_object_reset':False})
        revolute=joint.IsA(UsdPhysics.RevoluteJoint)
        hold_closed_slider=(not revolute and direction<0
            and getattr(task_module,'KEEP_SLIDER_HANDLE_AFTER_CLOSE',False))
        # Task 31 starts from its task-specific lowered working height.  Keep
        # that platform fixed during the handle arc so CuRobo cannot trade a
        # horizontal reach residual for a hard joint4-limit violation.
        preserve_platform=getattr(task_module,'PRESERVE_SHARED_LIFT',False)
        allow_platform=task_id not in (31,33) and not preserve_platform
        def contact_move(p,quat,selected_arm,max_steps=60):
            reached=tc.try_move_to(p,quat,arm=selected_arm,max_steps=max_steps,
                                   include_lift=allow_platform)
            if reached:
                return True
            actual,actual_q=tools['get_current_eef_pose'](arm=selected_arm)
            error=float(np.linalg.norm(np.asarray(actual)-p))
            angle=float((Rotation.from_quat(actual_q).inv()*Rotation.from_quat(tc.to_xyzw(quat))).magnitude())
            # A contacted handle constrains the TCP. A small residual is
            # usable by this manual policy; retain the public tool's failure
            # and the measured residual instead of altering its tolerance.
            # Task 31's small round knob contacts the fingertips while the TCP
            # (between/behind the pads) remains about 4.4 cm from its mesh
            # centre.  Accept that measured contact geometry; all other
            # fixtures keep the stricter 2.5 cm TCP criterion.
            position_limit=.025
            accepted=error<=position_limit and angle<=math.radians(15 if task_id in (31,33) else 10)
            record('oracle_contact_motion',{'position_error_m':error,
                'orientation_error_deg':math.degrees(angle),'continue':accepted})
            return accepted
        def recover_open_cabinet_dock(cycle,selected_arm):
            # Try another normal dock/platform combination after a physical
            # acquisition failure. Repeating the same unreachable fixed-base
            # pose consumed all cycles without testing another grasp side.
            recover_free_arms(tools,getattr(task_module,'FREE_ARMS',(0,1)),(selected_arm,1-selected_arm))
            height=((.20,.10,.25,.15) if task_id==31 else (.30,.38,.26,.34))[cycle%4]
            if preserve_platform:height=float(np.asarray(tools['get_current_joint_positions']())[3])
            open_door_variant['offset']=(.26,-.26,.52,-.52)[cycle%4]
            lifted=True if preserve_platform else tools['move_lift'](height)
            redocked=navigate(initial_obj['name']) if lifted else False
            if redocked and not preserve_platform:
                lifted=tools['move_lift'](height)
            actual_height=float(np.asarray(tools['get_current_joint_positions']())[3])
            record('oracle_open_cabinet_acquisition_recovery',{'cycle':cycle,
                'task_id':task_id,'platform_height_m':height,'actual_platform_height_m':actual_height,
                'platform_reached':lifted,'dock_angle_offset_rad':open_door_variant['offset'],
                'navigation_reached':redocked,'normal_tool_motion_only':True,
                'shared_lift_preserved_for_payload':preserve_platform})
            return redocked
        # These policies deliberately use the arm selected for the reachable
        # side of the fixture.  Falling through to the opposite arm after a
        # contacted push/pull both loses the physical progress and can start
        # CuRobo from the other arm's joint limit (Task 30 exposed this).
        fixed_arm_tasks={38:1}
        arms=(fixed_arm_tasks[task_id],) if task_id in fixed_arm_tasks else (arm,1-arm)
        if task_id==33 or (task_id==40 and microwave_close_variant['fallback']):
            # The microwave closing tangent leaves the right shoulder nearer
            # the final closed handle; the left wrist hit its reach boundary
            # while the required chassis follow overlapped the cabinet.
            arms=(1,0)
        arms=tuple(a for a in arms if a in getattr(task_module,'FREE_ARMS',(0,1)))
        for candidate_arm in arms:
            if candidate_arm!=arms[0]:
                # A failed contact motion may leave the first arm against a
                # limit. Restore it through normal joint control before the
                # other arm's collision-aware planner reads the full state.
                tools['open_gripper'](arm=arms[0])
                recovered=tc.home(arms[0])
                record('oracle_arm_switch_recovery',{'arm':arms[0],'reached':recovered})
            cycles=8 if task_id in (31,33,35) and direction>0 else 6 if revolute and (direction>0 or task_id==40) else 1
            holding_handle=False
            retreat_pending=False
            last_follow_grasp=np.asarray(initial_grasp,dtype=float).copy()
            for cycle in range(cycles):
                if task_id==40 and not microwave_close_variant['fallback'] and (
                        time.monotonic()-microwave_close_variant['phase_started']>600.):
                    return False
                if backend.task_completed():
                    return True
                obj,joint,_,axis,anchor,grasp=joint_geometry()
                base=np.asarray(tools['get_robot_position']()[0])
                normal=np.cross(axis,grasp-anchor) if revolute else axis.copy()
                forward=tc.normalize_xy(normal[:2])
                if np.dot(forward,grasp-base)<0:
                    forward=-forward
                if task_id==40:
                    # Its vertical handle can be contacted from the north;
                    # keep a wrist pose that also reaches its closed location.
                    forward=tc.normalize_xy(grasp[:2]-base[:2])
                grasp=grasp-.008*forward
                q=tc.horizontal_wxyz(forward)
                if task_id==31:
                    # Start at the actual knob centre. The previous permanent
                    # 2.5 cm jaw-axis offset put one finger on the panel and
                    # made an asymmetric hold. Small alternatives apply only
                    # after an unsuccessful contact/arc, without seed branching.
                    jaw_axis=np.array([-forward[1],forward[0],0.])
                    grasp=grasp+(0.,.015,-.015)[cycle%3]*jaw_axis
                # Drawer bars are clamped with the jaw axis rotated about the
                # approach direction.  The air-fryer has a wide U-shaped
                # handle: that rotation puts the open fingers *inside* the U,
                # where opening wedges against its side posts.  Keep the
                # native horizontal pose so the jaws close across the handle
                # bar thickness instead of hooking its interior.
                if not revolute and task_id not in (25,30):
                    q=tc.rotate_wxyz(q,forward,math.pi/2)
                if os.environ.get('ROBOLAB_ORACLE_VIOLENT_HANDLE_POKE') == '1':
                    # Test-only abuse case: retain the normal reachable jaw
                    # orientation, but command the TCP six centimetres through
                    # the handle/panel. This isolates rigid-body contact from
                    # an unrelated orientation/IK failure.
                    grasp=grasp+.06*forward
                    record('oracle_violent_handle_poke', {
                        'arm': candidate_arm,
                        'overshoot_m': .06,
                        'target': grasp.tolist(),
                    })
                remaining=delta
                if revolute:
                    current_rotation=Rotation.from_quat(tc.to_xyzw(obj['quaternion_wxyz']))
                    world_delta=current_rotation*initial_rotation.inv()
                    travelled=math.degrees(float(np.dot(world_delta.as_rotvec(),axis)))
                    remaining=delta-travelled
                    record('oracle_joint_resume',{'cycle':cycle,'travelled_deg':travelled,
                        'remaining_deg':remaining,'arm':candidate_arm,'grasp':grasp.tolist()})
                    if abs(remaining)<=2.0:
                        break
                if not holding_handle:
                    if retreat_pending and task_id in (31,33,35,40):
                        # Open the door in short workspace-sized sections.
                        # Keep the fingers closed while the chassis follows
                        # the handle's *measured displacement*.  Releasing
                        # first allowed spring-loaded doors to lose 10--20
                        # degrees while the arm planned a reacquisition.
                        record('oracle_door_follow_clearance',{
                            'cycle':cycle,'gripper_opened':False,
                            'arm_retraction':'base_follows_handle_displacement'})
                        # Follow the handle's measured planar displacement,
                        # not the chassis' local backwards axis.  Which world
                        # direction looks "backwards" changes as a hinged door
                        # swings.  Cap each chassis correction so it remains a
                        # short, inspectable manipulation step.
                        world_shift=np.asarray(grasp[:2]-last_follow_grasp[:2],dtype=float)
                        shift_norm=float(np.linalg.norm(world_shift))
                        max_follow=.12
                        if shift_norm>max_follow:
                            world_shift*=max_follow/shift_norm
                        _,_,base_yaw=tools['get_robot_position']()
                        base_forward=np.array([math.cos(base_yaw),math.sin(base_yaw)])
                        base_lateral=np.array([-math.sin(base_yaw),math.cos(base_yaw)])
                        forward_m=float(np.dot(world_shift,base_forward))
                        lateral_m=float(np.dot(world_shift,base_lateral))
                        follow_result=tools['navigate_relative'](
                            forward_m=forward_m,lateral_m=lateral_m,delta_yaw=0.0)
                        followed=bool(follow_result.get('success'))
                        record('oracle_door_follow_dock',{
                            'cycle':cycle,'world_handle_shift':world_shift.tolist(),
                            'relative_forward_m':forward_m,
                            'relative_lateral_m':lateral_m,
                            'reached':followed,'result':follow_result,
                            'live_grasp':grasp.tolist()})
                        if followed:
                            last_follow_grasp=np.asarray(grasp,dtype=float).copy()
                        maintained=False
                        try:
                            maintained=bool(tools['check_object_in_hand'](
                                arm=candidate_arm))
                        except Exception:
                            pass
                        record('oracle_door_follow_contact',{
                            'cycle':cycle,'contact_detected':maintained,
                            'reacquire_required':not maintained})
                        retreat_pending=False
                        if maintained:
                            holding_handle=True
                        elif task_id in (31,33,35,40):
                            # Once the fingers lose the handle, reset the arm
                            # and dock at its live position. Continuing from a
                            # folded workspace-boundary posture repeats the
                            # same unreachable pregrasp and can push the door
                            # shut with the back of the hand.
                            tools['open_gripper'](arm=candidate_arm)
                            recovered=tc.home(candidate_arm)
                            redocked=(recover_open_cabinet_dock(cycle,candidate_arm) if task_id in (31,33)
                                      else navigate(obj['name']) if recovered else False)
                            record('oracle_lost_handle_redock',{'cycle':cycle,
                                'arm':candidate_arm,'arm_home':recovered,
                                'navigation_reached':redocked})
                            if not redocked:
                                break
                            continue
                    if not holding_handle:
                        tools['open_gripper'](arm=candidate_arm)
                        # At the close dock, a 10 cm retreat puts the TCP inside
                        # the shoulder's minimum reach. The drawer bar only needs
                        # a short straight approach before a closing push.
                        pre=grasp-(.03 if (task_id in (31,33,35) and cycle>0) or (task_id==28 and direction<0) else .10)*forward
                        try:
                            moved=tools['move_hand']((pre,tc.to_xyzw(q)),arm=candidate_arm,
                                                      allow_lift=allow_platform)
                        except ValueError as error:
                            if 'start state exceeds hard joint limits' not in str(error):
                                raise
                            # Contact can leave a measured joint just outside
                            # its limit. Restore both free arms normally and
                            # rebuild the handle target on the next cycle.
                            tools['open_gripper'](arm=candidate_arm)
                            recovered=tc.home(candidate_arm)
                            other_recovered=recover_free_arms(tools,getattr(task_module,'FREE_ARMS',(0,1)),
                                                              (1-candidate_arm,)).get(1-candidate_arm)
                            record('oracle_contact_limit_home_recovery',{
                                'arm':candidate_arm,'error':str(error),
                                'active_home':recovered,'other_home':other_recovered})
                            retreat_pending=False
                            continue
                        if not moved:
                            start_p,start_q=tools['get_current_eef_pose'](arm=candidate_arm)
                            start_p=np.asarray(start_p)
                            rotations=Rotation.from_quat([start_q,tc.to_xyzw(q)])
                            angle=(rotations[0].inv()*rotations[1]).magnitude()
                            count=max(1,int(math.ceil(np.linalg.norm(pre-start_p)/.06)),
                                      int(math.ceil(angle/math.radians(20))))
                            record('oracle_pregrasp_fallback',{'arm':candidate_arm,'segments':count,
                                'method':'solve_ik_and_short_cartesian_steps','planner_failed':True,
                                'include_lift':allow_platform})
                            interpolation=Slerp([0.,1.],rotations)
                            for fraction in np.linspace(1/count,1.,count):
                                p=start_p+(pre-start_p)*fraction
                                quat=tc.to_wxyz(interpolation(fraction).as_quat())
                                if not tc.try_move_to(p,quat,arm=candidate_arm,max_steps=40,
                                                      settle_steps=4,include_lift=allow_platform):
                                    break
                            else:
                                moved=True
                        contacted=moved and contact_move(grasp,q,candidate_arm)
                        if moved and not contacted and task_id == 31:
                            # At the low platform setting the left wrist can stop
                            # a few centimetres short although its orientation is
                            # correct.  Translate the collision-checked chassis by
                            # that measured residual instead of stretching the arm
                            # against its joint limit, then finish the short dock.
                            actual,_=tools['get_current_eef_pose'](arm=candidate_arm)
                            error=grasp-np.asarray(actual)
                            _,_,yaw=tools['get_robot_position']()
                            forward_axis=np.array([math.cos(yaw),math.sin(yaw)])
                            lateral_axis=np.array([-math.sin(yaw),math.cos(yaw)])
                            forward_m=float(np.clip(np.dot(error[:2],forward_axis),-.08,.08))
                            lateral_m=float(np.clip(np.dot(error[:2],lateral_axis),-.08,.08))
                            correction=tools['navigate_relative'](
                                forward_m=forward_m,lateral_m=lateral_m)
                            record('oracle_door31_base_dock_correction',{
                                'tcp_error_xy':error[:2].tolist(),
                                'forward_m':forward_m,'lateral_m':lateral_m,
                                'result':correction})
                            if correction.get('success'):
                                contacted=contact_move(grasp,q,candidate_arm)
                            if not contacted:
                                actual,actual_q=tools['get_current_eef_pose'](arm=candidate_arm)
                                residual=float(np.linalg.norm(np.asarray(actual)-grasp))
                                residual_angle=float((Rotation.from_quat(actual_q).inv()*
                                    Rotation.from_quat(tc.to_xyzw(q))).magnitude())
                                contacted=residual<=.05 and residual_angle<=math.radians(10)
                                record('oracle_door31_fingertip_contact_acceptance',{
                                    'position_error_m':residual,
                                    'orientation_error_deg':math.degrees(residual_angle),
                                    'continue':contacted})
                        if not contacted:
                            if task_id in (31,33):
                                recover_open_cabinet_dock(cycle,candidate_arm)
                            continue
                        if direction>0 or hold_closed_slider or (task_id==30 and airfryer_variant['fallback']) or (
                                task_id==40 and not microwave_close_variant['fallback']):
                            closed=bool(tools['close_gripper'](arm=candidate_arm))
                            contact=closed and bool(
                                tools['check_object_in_hand'](arm=candidate_arm))
                            record('oracle_handle_contact',{'arm':candidate_arm,'contact_detected':contact,
                                'cycle':cycle,'object':obj['name']})
                            if not contact and (direction>0 or hold_closed_slider):
                                # Reacquire before pulling through an empty grasp.
                                holding_handle=False
                                if task_id in (31,33):
                                    recover_open_cabinet_dock(cycle,candidate_arm)
                                continue
                            holding_handle=contact
                            if (holding_handle and getattr(task_module,'KEEP_HANDLE_AFTER_OPEN',False)
                                    and backend.task_completed()):
                                return True
                elif revolute:
                    # Resume from the measured TCP/door state without opening
                    # the fingers.  This is crucial for the microwave: the old
                    # code released the handle immediately after a partial arc.
                    actual_p,actual_q=tools['get_current_eef_pose'](arm=candidate_arm)
                    grasp=np.asarray(actual_p,dtype=float)
                    q=tc.to_wxyz(actual_q)
                    record('oracle_handle_resume',{'arm':candidate_arm,'cycle':cycle,
                        'remaining_deg':remaining,'tcp':grasp.tolist()})
                if revolute and direction>0 and task_id in (31,33,35):
                    if getattr(task_module,'HINGE_BASE_ORBIT',False):
                        if orbit_open_hinge(backend,world,tools,obj['name'],anchor,axis,
                                            initial_rotation,delta,candidate_arm,record,
                                            step_degrees=getattr(task_module,'HINGE_ORBIT_STEP_DEG',6.),
                                            follow_handle=getattr(task_module,'HANDLE_FOLLOW_MOVE',None),
                                            payload_contact=getattr(task_module,'PRESERVED_PAYLOAD_CONTACT',None)):return True
                        holding_handle=bool(tools['check_object_in_hand'](arm=candidate_arm))
                        if not holding_handle:
                            retreat_pending=True
                            continue
                    stalled=0
                    for chassis_step in range(32):
                        if backend.task_completed():
                            return True
                        _,rotation_now=world.get_pose(obj['name'],env_id=0)
                        if hasattr(rotation_now,'detach'):
                            rotation_now=rotation_now.detach().cpu().numpy()
                        travelled=math.degrees(float(np.dot((
                            Rotation.from_quat(tc.to_xyzw(rotation_now))*
                            initial_rotation.inv()).as_rotvec(),axis)))
                        remaining=delta-travelled
                        if abs(remaining)<2.:
                            break
                        if not tools['check_object_in_hand'](arm=candidate_arm):
                            holding_handle=False
                            retreat_pending=True
                            break
                        tcp,_=tools['get_current_eef_pose'](arm=candidate_arm)
                        _,_,yaw=tools['get_robot_position']()
                        angle=math.radians(float(np.clip(remaining,-6.,6.)))
                        forward_m,lateral_m,next_tcp=hinge_chassis_delta(
                            tcp,anchor,axis,angle,float(yaw))
                        result=tools['navigate_relative'](forward_m=forward_m,
                            lateral_m=lateral_m,delta_yaw=0.)
                        _,rotation_after=world.get_pose(obj['name'],env_id=0)
                        if hasattr(rotation_after,'detach'):
                            rotation_after=rotation_after.detach().cpu().numpy()
                        after=math.degrees(float(np.dot((
                            Rotation.from_quat(tc.to_xyzw(rotation_after))*
                            initial_rotation.inv()).as_rotvec(),axis)))
                        gain=math.copysign(1.,delta)*(after-travelled)
                        record('oracle_fixed_wrist_hinge_translation',{
                            'arm':candidate_arm,'cycle':cycle,'step':chassis_step,
                            'travelled_before_deg':travelled,'travelled_after_deg':after,
                            'requested_handle_step_deg':math.degrees(angle),
                            'target_tcp':next_tcp.tolist(),'forward_m':forward_m,
                            'lateral_m':lateral_m,'result':result})
                        if backend.task_completed():
                            return True
                        if not result.get('success'):
                            break
                        stalled=stalled+1 if gain<.25 else 0
                        if stalled>=3:
                            record('oracle_fixed_wrist_hinge_stall',{
                                'cycle':cycle,'travelled_deg':after})
                            break
                    last_follow_grasp=np.asarray(joint_geometry()[-1],dtype=float).copy()
                    if not holding_handle:
                        continue
                # Handle acquisition itself can move a drawer or door. Start
                # the commanded path at the measured TCP and subtract that
                # physical progress from the remaining joint travel. Comparing
                # the first push against zero used to abort closing trials
                # merely because acquisition had opened the fixture slightly.
                live_position,live_quaternion=world.get_pose(obj['name'],env_id=0)
                if hasattr(live_position,'detach'):
                    live_position=live_position.detach().cpu().numpy()
                    live_quaternion=live_quaternion.detach().cpu().numpy()
                if revolute:
                    live_travelled=math.degrees(float(np.dot((
                        Rotation.from_quat(tc.to_xyzw(live_quaternion))*
                        initial_rotation.inv()).as_rotvec(),axis)))
                else:
                    live_travelled=float(np.dot(np.asarray(live_position)-initial_position,axis))
                remaining=delta-live_travelled
                actual_p,actual_q=tools['get_current_eef_pose'](arm=candidate_arm)
                grasp=np.asarray(actual_p,dtype=float)
                q=tc.to_wxyz(actual_q)
                record('oracle_joint_path_start',{'cycle':cycle,'travelled':live_travelled,
                    'remaining':remaining,'tcp':grasp.tolist(),
                    'unit':'degrees' if revolute else 'metres'})
                if not revolute and ((direction>0 and getattr(task_module,'CHASSIS_PULL_OPEN',False))
                        or hold_closed_slider):
                    followed=linear_chassis_pull(backend,world,tools,obj['name'],axis,remaining,candidate_arm,record)
                    if followed:return True
                    if not hold_closed_slider:return False
                    # Body following can reach the original obstacle boundary before
                    # the prismatic joint is closed. Keep the actual handle contact
                    # and use the remaining original arm trajectory from this pose.
                    if not tools['check_object_in_hand'](arm=candidate_arm):return False
                    live_position,_=world.get_pose(obj['name'],env_id=0)
                    if hasattr(live_position,'detach'):live_position=live_position.detach().cpu().numpy()
                    live_travelled=float(np.dot(np.asarray(live_position)-initial_position,axis))
                    remaining=delta-live_travelled
                    actual_p,actual_q=tools['get_current_eef_pose'](arm=candidate_arm)
                    grasp=np.asarray(actual_p,dtype=float);q=tc.to_wxyz(actual_q)
                    record('oracle_slider_chassis_to_arm_handoff',dict(object=obj['name'],
                        actual_total_joint_travel_m=live_travelled,actual_remaining_m=remaining,
                        actual_tcp=grasp.tolist(),actual_quaternion_wxyz=np.asarray(q,dtype=float).tolist(),
                        fixture_contact_observed=True,native_navigation_obstacles_unchanged=True,
                        scope='Original arm closing path starts at actual post-follow pose. No further body command or forced collision passage. Contact is original any-finger observation, not bilateral proof.'))
                if revolute:
                    total=math.radians(remaining)
                    # The microwave has a closing torque: overly fine steps
                    # let it spring shut while the controller settles.  Eight
                    # degree chords remain only ~5 cm at its handle radius and
                    # preserve contact while reaching the 80-degree predicate.
                    step_deg=8.0 if task_id in (31,33,35) else 4.0
                    count=max(6,int(math.ceil(abs(remaining)/step_deg)))
                    poses=[(anchor+Rotation.from_rotvec(axis*total*f).apply(grasp-anchor),
                            tc.rotate_wxyz(q,axis,total*f)) for f in np.linspace(1/count,1.,count)]
                else:
                    count=max(4,int(math.ceil(abs(remaining)/.025)))
                    poses=[(grasp+axis*remaining*f,q) for f in np.linspace(1/count,1.,count)]
                record('oracle_joint_command',{'joint':str(joint.GetPath()),
                    'signed_delta':remaining,'unit':'degrees' if revolute else 'metres',
                    'arm':candidate_arm,'cycle':cycle})
                direction_sign=1.0 if delta>=0 else -1.0
                best_signed_progress=direction_sign*live_travelled
                command_start_progress=best_signed_progress
                pose_index=0
                for p,quat in poses:
                    if task_id==40 and not microwave_close_variant['fallback'] and (
                            time.monotonic()-microwave_close_variant['phase_started']>600.):
                        return False
                    pose_index+=1
                    reached=contact_move(p,quat,candidate_arm,max_steps=80)
                    if not reached and task_id==40:
                        # Preserve a reached push posture when the requested
                        # door-following wrist rotation meets an arm limit.
                        # Move only to the same physical arc point, with the
                        # currently measured orientation; retain real verdicts.
                        _,current_q=tools['get_current_eef_pose'](arm=candidate_arm)
                        alternative=tc.to_wxyz(current_q)
                        reached=contact_move(p,alternative,candidate_arm,max_steps=80)
                        record('oracle_microwave_close_wrist_relief',{
                            'cycle':cycle,'target':np.asarray(p).tolist(),
                            'orientation_wxyz':alternative.tolist(),'motion_reached':reached})
                    pos,rot=world.get_pose(obj['name'],env_id=0)
                    if hasattr(pos,'detach'):
                        pos=pos.detach().cpu().numpy()
                    if hasattr(rot,'detach'):
                        rot=rot.detach().cpu().numpy()
                    if revolute:
                        live_rotation=Rotation.from_quat(tc.to_xyzw(rot))
                        live_travelled=math.degrees(float(np.dot(
                            (live_rotation*initial_rotation.inv()).as_rotvec(),axis)))
                        progress_unit='degrees'
                        minimum_progress=.25 if direction>0 and abs(live_travelled)>65. else 1.0
                        regression_tolerance=2.0
                    else:
                        # A prismatic drawer does not rotate.  The previous
                        # generic branch measured its quaternion delta, always
                        # observed ~0 degrees, and falsely declared a stall
                        # after three otherwise successful pull waypoints.
                        live_travelled=float(np.dot(
                            np.asarray(pos,dtype=float)-initial_position,axis))
                        progress_unit='metres'
                        minimum_progress=.01
                        regression_tolerance=.01
                    signed_progress=direction_sign*live_travelled
                    record('oracle_joint_progress',{'object':obj['name'],'position':pos.tolist(),
                        'quaternion_wxyz':rot.tolist(),'command_xyz':p.tolist(),'reached':reached,
                        'task_success':bool(backend.task_completed()),'cycle':cycle,
                        'travelled':live_travelled,'travelled_unit':progress_unit})
                    if backend.task_completed():
                        return True
                    # Once the fingers have slipped off an opening door, later
                    # circular TCP targets can contact its back face and undo
                    # valid progress.  Preserve the best measured joint angle
                    # and reacquire from the live handle instead.
                    if signed_progress < best_signed_progress-regression_tolerance:
                        record('oracle_joint_regression_stop',{
                            'cycle':cycle,'best_signed_progress':best_signed_progress,
                            'current_signed_progress':signed_progress,
                            'progress_unit':progress_unit})
                        holding_handle=False
                        retreat_pending=True
                        break
                    best_signed_progress=max(best_signed_progress,signed_progress)
                    if revolute and direction>0 and not tools['check_object_in_hand'](arm=candidate_arm):
                        record('oracle_handle_lost_during_arc',{'cycle':cycle,
                            'pose_index':pose_index,'travelled_deg':live_travelled})
                        holding_handle=False
                        retreat_pending=True
                        break
                    if reached and pose_index>=3 and best_signed_progress-command_start_progress<minimum_progress:
                        record('oracle_joint_stall_stop',{
                            'cycle':cycle,'pose_index':pose_index,
                            'signed_progress':signed_progress,
                            'progress_since_command_start':signed_progress-command_start_progress,
                            'progress_unit':progress_unit})
                        holding_handle=False
                        retreat_pending=revolute and (direction>0 or task_id==40)
                        break
                    if not reached:
                        if revolute and direction>0 and task_id in (31,33,35):
                            # Follow the failed TCP target with a pure chassis
                            # translation while the fingers stay closed. The
                            # navigation controller translates before turning,
                            # so a combined hinge orbit breaks the grasp during
                            # its intermediate path even if its endpoint is exact.
                            actual,_=tools['get_current_eef_pose'](arm=candidate_arm)
                            correction_xy=(np.asarray(p)-np.asarray(actual))[:2]
                            correction_norm=float(np.linalg.norm(correction_xy))
                            if correction_norm>.10:
                                correction_xy*=.10/correction_norm
                            _,_,yaw=tools['get_robot_position']()
                            forward_axis=np.array([math.cos(yaw),math.sin(yaw)])
                            lateral_axis=np.array([-math.sin(yaw),math.cos(yaw)])
                            correction=tools['navigate_relative'](
                                forward_m=float(correction_xy@forward_axis),
                                lateral_m=float(correction_xy@lateral_axis),delta_yaw=0.)
                            holding_handle=bool(correction.get('success')) and bool(
                                tools['check_object_in_hand'](arm=candidate_arm))
                            record('oracle_door_workspace_translation',{
                                'target_residual_xy_m':correction_xy.tolist(),
                                'result':correction,'contact_detected':holding_handle})
                            retreat_pending=not holding_handle
                            break
                        # A live grasp can reach the arm's workspace boundary
                        # before the door reaches its target. Follow the handle
                        # with the chassis even while bilateral contact holds;
                        # repeating the same arc from the same base cannot
                        # resolve the IK residual.
                        if revolute and (direction>0 or task_id==40):
                            holding_handle=False
                            retreat_pending=True
                        break
                if backend.task_completed():
                    if direction>0 and not getattr(task_module,'KEEP_HANDLE_AFTER_OPEN',False):
                        tools['open_gripper'](arm=candidate_arm)
                    return True
                if direction>0 and holding_handle:
                    contact_now=False
                    try:
                        contact_now=bool(tools['check_object_in_hand'](arm=candidate_arm))
                    except Exception:
                        pass
                    record('oracle_handle_after_partial_arc',{
                        'arm':candidate_arm,'cycle':cycle,
                            'holding_command':True,'contact_detected':contact_now,
                        'task_success':False})
                    # Keep a live grasp closed across residual arcs.  If the
                    # fingers have physically lost the handle, reacquire its
                    # newly rotated live position on the next cycle rather
                    # than continuing an empty circular motion.
                    if not contact_now:
                        holding_handle=False
                        retreat_pending=True
        return False

    tc.geometry_of = geometry
    tc.ensure_visible = geometry
    tc.grasp_candidates = candidates
    # Manual feasibility uses normal atomic grasp or explicit IK/joint
    # motion, physical finger closure and measured lift. Synthetic retention
    # joints remain disabled in the runtime for both execution modes.
    grasp_mode=os.environ.get('ROBOLAB_MANUAL_GRASP_MODE','atomic')
    if grasp_mode not in ('atomic','ik'):
        raise ValueError(f'Unknown manual grasp mode: {grasp_mode}')
    tc.USE_ATOMIC_GRASP = grasp_mode=='atomic'
    # Continue only an object_retained physical hold after a measured lift.
    # Preserve the public grasp result and every failed contact/lift attempt;
    # this option never establishes a synthetic attachment.
    tc.ACCEPT_PHYSICAL_HELD_WITHOUT_RETENTION = task_id in (16,19)
    tc.RECOVER_GRASP_FAILURE = task_id==19
    tc.RECOVER_GRASP_LIFT_HEIGHT = .34 if task_id==19 else None
    if task_id==16:
        original_bowl_execute=tc._execute_grasp
        original_bowl_rim=tc._grasp_bowl_rim
        def recover_bowl_grasp(name,arm_preference,prefer_top_down=False):
            held=original_bowl_execute(name,arm_preference,prefer_top_down)
            if held is not None or backend.task_completed():
                return held
            for attempt,sideways in ((1,.04),(2,-.08)):
                bowl_variant['attempt']=attempt
                recover_free_arms(tools,getattr(task_module,'FREE_ARMS',(0,1)),(arm_preference,1-arm_preference))
                tools['move_lift'](.34)
                result=tools['navigate_relative'](lateral_m=sideways)
                record('oracle_bowl_grasp_recovery',{'attempt':attempt,
                    'lateral_m':sideways,'result':result,'deeper_pinch_m':.003*attempt,
                    'opposite_rim':attempt==1})
                if not result.get('success'):
                    continue
                tc._grasp_bowl_rim=lambda *args,**kwargs:None
                held=original_bowl_execute(name,arm_preference,prefer_top_down)
                if held is not None or backend.task_completed():
                    return held
            return None
        tc._execute_grasp=recover_bowl_grasp
    if task_id==7:
        cup_motion_tools=dict(tools)
        def measured_cup_pose(name):
            position, quaternion = world.get_pose(alias(name), env_id=0)
            return np.asarray(position.detach().cpu())+origin, np.asarray(quaternion.detach().cpu())
        def cup_approach_waypoint(position, q_xyzw, arm):
            return tc.try_move_to(position, tc.to_wxyz(q_xyzw), arm=arm,
                                  max_steps=60, settle_steps=3, include_lift=False)
        def finish_cup_contact(pregrasp_pose, grasp_pose, object_name, arm):
            grasp, q_xyzw = (np.asarray(value, dtype=float) for value in grasp_pose)
            current, _ = cup_motion_tools['get_current_eef_pose'](arm=arm)
            current=np.asarray(current)
            count=max(1,math.ceil(float(np.linalg.norm(grasp-current))/.01))
            for index in range(1,count+1):
                target=current+(grasp-current)*(index/count)
                if not cup_approach_waypoint(target,q_xyzw,arm):
                    record('oracle_cup_contact_approach_failure',{'arm':arm,'step':index})
                    return dict(success=False,gripper_closed=False,object_retained=False,
                                failure_phase='manual_contact_approach')
            bottom_before=float(geometry(object_name)['points'][:,2].min())
            closed=cup_motion_tools['close_gripper'](arm=arm)
            contact_before=bool(cup_motion_tools['check_object_in_hand'](arm=arm))
            before=backend.get_gripper_diagnostic_snapshot(arm)
            if not contact_before:
                record('oracle_cup_physical_close_failure',{'arm':arm,
                    'close_tool_result':closed,'contact':before})
                cup_motion_tools['open_gripper'](arm=arm)
                position,quat=cup_motion_tools['get_current_eef_pose'](arm=arm)
                approach=Rotation.from_quat(quat).apply([1.,0.,0.])
                ik_line(np.asarray(position)-.14*approach,quat,arm,step=.015,include_lift=False)
                return dict(success=False,gripper_closed=False,object_retained=False,
                            failure_phase='manual_physical_close')
            lifted=cup_motion_tools['lift_arm'](arm=arm)
            contact_after=bool(cup_motion_tools['check_object_in_hand'](arm=arm))
            after=backend.get_gripper_diagnostic_snapshot(arm)
            bottom_after=float(geometry(object_name)['points'][:,2].min())
            gained=bottom_after-bottom_before
            held=bool(lifted and contact_after and gained>=.06)
            record('oracle_cup_manual_physical_lift',{'arm':arm,
                'public_atomic_grasp_used':False,'close_tool_result':closed,
                'lift_tool_result':lifted,'object_bottom_before_m':bottom_before,
                'object_bottom_after_m':bottom_after,'measured_object_lift_m':gained,
                'contact_before':before,'contact_after':after,'physical_hold_verified':held})
            return dict(success=held,gripper_closed=True,postgrasp_lift_reached=bool(lifted),
                object_retained=contact_after,retention_established=False,
                manual_staged_contact_grasp=True,
                failure_phase=None if held else 'manual_physical_lift')
        def safe_cup_atomic(pregrasp_pose, grasp_pose, object_name, arm=0):
            return staged_cup_grasp(pregrasp_pose, grasp_pose, object_name, arm,
                cup_motion_tools, geometry, measured_cup_pose, cup_approach_waypoint, record,
                finish_grasp=finish_cup_contact)
        tc.grasp_object=safe_cup_atomic
        tools['grasp_object']=safe_cup_atomic
        body_cup_execute=tc._execute_grasp
        def recover_cup_body_grasp(name,arm_preference,prefer_top_down=False):
            held=body_cup_execute(name,arm_preference,False)
            if held is not None or backend.task_completed():
                return held
            for attempt,height,sideways in ((1,.26,.05),(2,.34,-.10)):
                recover_free_arms(tools,getattr(task_module,'FREE_ARMS',(0,1)),open_before_home=False)
                tools['move_lift'](height)
                tc.RECOVER_GRASP_LIFT_HEIGHT=height
                result=tools['navigate_relative'](lateral_m=sideways)
                record('oracle_cup_body_recovery',{'attempt':attempt,'height':height,
                    'lateral_m':sideways,'navigation_result':result})
                if not result.get('success'):
                    continue
                held=body_cup_execute(name,arm_preference,False)
                if held is not None or backend.task_completed():
                    return held
            return None
        tc._execute_grasp=recover_cup_body_grasp
    if task_id==19:
        original_drawer_execute=tc._execute_grasp
        def recover_drawer_grasp(name,arm_preference,prefer_top_down=False):
            held=original_drawer_execute(name,arm_preference,prefer_top_down)
            if held is not None or backend.task_completed():
                return held
            for attempt,height,sideways in ((1,.30,.05),(2,.26,-.10)):
                recover_free_arms(tools,getattr(task_module,'FREE_ARMS',(0,1)),open_before_home=False)
                tc.RECOVER_GRASP_LIFT_HEIGHT=height
                lifted=tools['move_lift'](height)
                shifted=tools['navigate_relative'](lateral_m=sideways) if lifted else {'success':False}
                record('oracle_drawer_grasp_dock_recovery',{'attempt':attempt,
                    'platform_height_m':height,'lateral_m':sideways,'navigation':shifted,
                    'scene_or_object_reset':False})
                if not shifted.get('success'):
                    continue
                held=original_drawer_execute(name,arm_preference,prefer_top_down)
                if held is not None or backend.task_completed():
                    return held
            return None
        tc._execute_grasp=recover_drawer_grasp
    # 0/15/30-degree front-down approaches, each with both equivalent wrist
    # rolls.  Keep all six available to both grasp_object and explicit IK.
    tc.MAX_GRASP_CANDIDATES = 4 if task_id==19 else 6
    tc.PREFERRED_GRASP_TILT_DEG = 30 if task_id==7 else 15 if task_id==19 else None
    tc.navigate_to = navigate
    # Keep room transfer/observation navigation even with global object state.
    # These named points are reached by navigation, never by teleportation.
    def enter_room(room):
        context=tools['get_room_context']()
        current=context.get('current_room')
        if current==room:
            return True
        # Travel through named transfer points and execute every returned
        # route. A "transfer" is a navigation waypoint, never a teleport.
        if current=='bedroom' and room in ('living_room','dining_room'):
            destinations=['bedroom.transfer','living_room.transfer']
            if room=='dining_room':
                destinations.append('dining_room.transfer')
        else:
            destinations=[room+'.transfer']
        for destination in destinations:
            route=tools['get_room_navigation_route'](destination)
            record('oracle_room_route',{'destination':destination,'route':route,
                'execution':'navigate_to_pose'})
            if not route.get('success'):
                return False
            result=tools['navigate_to_pose'](route)
            record('oracle_room_route_execution',{'destination':destination,'result':result})
            if not result.get('requested_goal_reached'):
                return False
            tools['save_current_observation']('room_'+destination.replace('.','_'))
        # Transfer points stage the subsequent object docking and can lie
        # outside the destination room polygon. Every requested route must
        # reach its goal; navigate() then reaches the actual task target.
        return True
    tc.enter_room = enter_room
    if task_id in (1,5,7,15,16,19):
        # Do not silently undo the specified grasp style with a generic fallback.
        tc._open_top_grasp = lambda *args,**kwargs: None
    tc.pull_open = lambda phrase,distance,**kw: articulate(phrase,distance,direction=1.,**kw)
    tc.push_closed = lambda phrase,distance,**kw: articulate(phrase,distance,direction=-1.,**kw)
    if task_id==30:
        def close_airfryer_with_recovery(phrase,amount,**kwargs):
            if articulate(phrase,amount,direction=-1.,**kwargs):
                return True
            recover_free_arms(tools,getattr(task_module,'FREE_ARMS',(0,1)))
            airfryer_variant['fallback']=True
            if not navigate(phrase):
                return False
            record('oracle_airfryer_recovery_policy',{
                'primary':'previous_verified_open_hand_push',
                'fallback':'front_bar_shoulder_aligned_closed_hand_residual_push',
                'scene_or_object_reset':False})
            return articulate(phrase,amount,direction=-1.,**kwargs)
        tc.push_closed=close_airfryer_with_recovery
    tc.swing_door = articulate
    if task_id==40:
        def close_microwave_with_two_docks(phrase,amount,arm=0,direction=-1.,**kwargs):
            if articulate(phrase,amount,arm=arm,direction=direction,**kwargs):
                return True
            recover_free_arms(tools,getattr(task_module,'FREE_ARMS',(0,1)))
            microwave_close_variant['fallback']=True
            if not navigate(phrase):
                return False
            record('oracle_microwave_closing_recovery_policy',{
                'primary':'tangent_dock_closed_hand_rotation_following_push',
                'fallback':'right_shoulder_residual_dock_open_hand_push',
                'scene_or_object_reset':False})
            return articulate(phrase,amount,arm=1,direction=direction,**kwargs)
        tc.swing_door=close_microwave_with_two_docks

    original_place=tc.place_held
    def place_near_side(held,source,target_points,**kwargs):
        points=np.asarray(target_points)
        if task_id in (15,16,19):
            # grasp_out_and_place_on narrows a tabletop to the nearest 30%
            # before calling place_held.  Here that nearest strip is exactly
            # where the source box/drawer protrudes, so its bounds have the
            # drawer-rim height rather than the dining-table height.  Recover
            # the complete privileged table surface and choose from its true
            # top plane below.
            surface=geometry('table')
            points=np.asarray(surface['points'])
            top=float(points[:,2].max())
            points=points[points[:,2]>=top-.01]
        lo,hi=points.min(axis=0),points.max(axis=0)
        tcp,_=tools['get_current_eef_pose'](arm=held['arm'])
        if task_id in (1,5,15,19):
            # Keep the successful wrist posture. Redundant whole-arm planning
            # previously lost the cup and stopped the banana beside the plate.
            # Transport with short chassis translations, then lower joint4.
            live=geometry(source['name'])
            if task_id in (1,5):
                landing=(lo[:2]+hi[:2])*.5
                if task_id==5:
                    extra=max(0.,float(hi[2])+.04-float(live['points'][:,2].min()))
                    if extra>.005:
                        current,quat=tools['get_current_eef_pose'](arm=held['arm'])
                        raised=np.asarray(current).copy();raised[2]+=extra
                        if not ik_line(raised,quat,held['arm'],step=.025,include_lift=True):
                            actual_bottom=float(geometry(source['name'])['points'][:,2].min())
                            clear=actual_bottom>=float(hi[2])+.012
                            record('oracle_carry_clearance_residual',{'requested_raise_m':extra,
                                'actual_object_bottom_z':actual_bottom,'basket_rim_z':float(hi[2]),
                                'collision_clearance_sufficient':clear})
                            if not clear:
                                return False
                    live=geometry(source['name'])
                    box=geometry('box')
                    rotation=Rotation.from_quat(tc.to_xyzw(box['quaternion_wxyz']))
                    local=rotation.inv().apply(box['corners']-box['position'])
                    low,high=local.min(0),local.max(0)
                    half=.5*np.ptp(live['points'],axis=0)[:2]
                    margin=np.minimum(half+.025,.4*(high-low)[:2])
                    candidates_xy=[]
                    base,_,yaw=tools['get_robot_position']()
                    for x in np.linspace(low[0]+margin[0],high[0]-margin[0],7):
                        for y in np.linspace(low[1]+margin[1],high[1]-margin[1],7):
                            point=box['position']+rotation.apply([x,y,0.])
                            goal=np.asarray(base)[:2]+point[:2]-live['position'][:2]
                            if backend.navigation_pose_is_free([*goal,float(yaw)],footprint_scope='body'):
                                candidates_xy.append(point[:2])
                    if not candidates_xy:
                        record('oracle_carry_failure',{'reason':'no collision-free chassis landing over basket'})
                        return False
                    landing=min(candidates_xy,key=lambda p:np.linalg.norm(p-live['position'][:2]))
                    record('oracle_basket_supported_landing',{'landing_xy':landing.tolist(),
                        'collision_free_candidates':len(candidates_xy),
                        'body_docking_checked':True})
            else:
                container=geometry('box' if task_id==15 else 'drawer')
                c_lo,c_hi=container['points'].min(axis=0),container['points'].max(axis=0)
                half=(live['points'].max(axis=0)-live['points'].min(axis=0))[:2]*.5
                interior=points[(points[:,0]>=lo[0]+half[0]+.025)&
                                (points[:,0]<=hi[0]-half[0]-.025)&
                                (points[:,1]>=lo[1]+half[1]+.025)&
                                (points[:,1]<=hi[1]-half[1]-.025)]
                # Land beside the drawer. A point behind it requires a torso
                # advance into the table and cannot be carried by this dock.
                outside_margin=float(task_module.common.CONTAINER_TOLERANCE)+.03
                outside=(interior[:,0]<c_lo[0]-half[0]-outside_margin)|(
                         interior[:,0]>c_hi[0]+half[0]+outside_margin)
                interior=interior[outside]
                if not len(interior):
                    record('oracle_carry_failure',{'reason':'no supported landing outside drawer'})
                    return False
                landing=interior[np.argmin(np.linalg.norm(interior[:,:2]-live['position'][:2],axis=1)),:2]
                extra=max(0.,float(c_hi[2])+.04-float(live['points'][:,2].min()))
                if extra>.005:
                    current,quat=tools['get_current_eef_pose'](arm=held['arm'])
                    raised=np.asarray(current).copy();raised[2]+=extra
                    joint4=float(np.asarray(tools['get_current_joint_positions']())[3])
                    reached=(tools['move_lift'](joint4+extra) if task_id==19 and joint4+extra<=.46
                             else ik_line(raised,quat,held['arm'],step=.025,include_lift=True))
                    if not reached and task_id==19:
                        # An equivalent wrist roll can free an arm limit while
                        # retaining the physical pinch. Screen the raised pose
                        # with normal IK, then execute a bounded pose line.
                        for roll_deg in (15.,-15.,30.,-30.,60.,-60.):
                            if not tools['check_object_in_hand'](arm=held['arm']):
                                return False
                            current,quat=tools['get_current_eef_pose'](arm=held['arm'])
                            current=np.asarray(current)
                            actual_bottom=float(geometry(source['name'])['points'][:,2].min())
                            target=current.copy()
                            target[2]+=max(0.,float(c_hi[2])+.035-actual_bottom)
                            approach=Rotation.from_quat(quat).apply([1.,0.,0.])
                            alternative=tc.rotate_wxyz(tc.to_wxyz(quat),approach,
                                                      math.radians(roll_deg))
                            try:
                                tools['solve_ik'](target,alternative,arm=held['arm'],include_lift=True)
                            except Exception as error:
                                record('oracle_extraction_roll_ik_failed',{
                                    'roll_deg':roll_deg,'error':str(error)})
                                continue
                            moved=ik_pose_line(target,tc.to_xyzw(alternative),held['arm'])
                            after_bottom=float(geometry(source['name'])['points'][:,2].min())
                            clear=after_bottom>=float(c_hi[2])+.012
                            record('oracle_extraction_roll_clearance',{'roll_deg':roll_deg,
                                'motion_reached':moved,'actual_object_bottom_z':after_bottom,
                                'container_rim_z':float(c_hi[2]),'collision_clearance_sufficient':clear})
                            if clear:
                                reached=True
                                break
                    if not reached:
                        actual_bottom=float(geometry(source['name'])['points'][:,2].min())
                        clear=actual_bottom>=float(c_hi[2])+.012
                        record('oracle_extraction_clearance_residual',{'requested_raise_m':extra,
                            'actual_object_bottom_z':actual_bottom,'container_rim_z':float(c_hi[2]),
                            'collision_clearance_sufficient':clear})
                        if not clear:
                            return False
                # The tabletop point cloud has coarse rows. Its nearest
                # sampled row asks the torso to advance into the table even
                # though a supported landing exists near the front edge.
                retreat=tools['navigate_relative'](forward_m=-.06)
                record('oracle_drawer_carry_clearance',{'forward_m':-.06,'result':retreat})
                if not retreat.get('success'):
                    return False
                live=geometry(source['name'])
                landing[1]=float(np.clip(live['position'][1],
                    lo[1]+half[1]+.03,hi[1]-half[1]-.03))
            for step in range(8):
                live=geometry(source['name'])
                shift=landing-live['position'][:2]
                if np.linalg.norm(shift)<.012:
                    break
                shift*=min(1.,.10/max(float(np.linalg.norm(shift)),1e-9))
                _,_,yaw=tools['get_robot_position']()
                result=tools['navigate_relative'](
                    forward_m=float(shift@np.array([math.cos(yaw),math.sin(yaw)])),
                    lateral_m=float(shift@np.array([-math.sin(yaw),math.cos(yaw)])))
                record('oracle_fixed_wrist_carry',{'step':step,'landing_xy':landing.tolist(),
                    'object_center':live['position'].tolist(),'world_shift':shift.tolist(),'result':result})
                if not result.get('success'):
                    return False
            live=geometry(source['name'])
            bottom=float(live['points'][:,2].min())
            joint4=float(np.asarray(tools['get_current_joint_positions']())[3])
            landing_z=float(lo[2] if task_id==5 else hi[2])
            lower=max(0.,joint4-max(0.,bottom-landing_z-.015))
            record('oracle_carry_lower',{'joint4_from':joint4,'joint4_to':lower,
                'object_bottom_z':bottom,'surface_z':landing_z})
            if not tools['move_lift'](lower):
                return False
            tools['open_gripper'](arm=held['arm'])
            backend._settle_robot(30)
            if task_id==19 and not backend.task_completed():
                retreat=tools['navigate_relative'](forward_m=-.05)
                record('oracle_drawer_open_hand_horizontal_retreat',{
                    'forward_m':-.05,'result':retreat})
                backend._settle_robot(60)
            if not backend.task_completed():
                joint4=float(np.asarray(tools['get_current_joint_positions']())[3])
                retreat=tools['move_lift'](min(.46,joint4+.08))
                record('oracle_placement_open_hand_retreat',{'joint4_from':joint4,
                    'joint4_to':min(.46,joint4+.08),'reached':retreat})
            backend._settle_robot(180)
            return bool(backend.task_completed())
        if task_id==5:
            if not navigate('box'):
                return False
            box=geometry('box')
            rim=float(box['points'][:,2].max())
            floor=float(box['points'][:,2].min())
            box_lo,box_hi=box['points'].min(axis=0),box['points'].max(axis=0)
            base=np.asarray(tools['get_robot_position']()[0])
            forward=tc.normalize_xy(box['position'][:2]-base[:2])
            lateral=np.array([-forward[1],forward[0],0.])
            forward_q=tc.horizontal_wxyz(forward)
            down=np.array([0.,0.,-1.])
            down_q=tc._quat_wxyz_from_matrix(
                np.column_stack((down,lateral,np.cross(down,lateral))))
            live=geometry(source['name'])
            tcp,actual_xyzw=tools['get_current_eef_pose'](arm=held['arm'])
            local=Rotation.from_quat(actual_xyzw).inv().apply(
                live['points']-np.asarray(tcp))
            landing=np.clip(box['position'][:2],box_lo[:2]+.085,box_hi[:2]-.085)
            outside=landing-.14*forward[:2]
            rotations=Slerp([0.,1.],Rotation.from_quat(
                [tc.to_xyzw(forward_q),tc.to_xyzw(down_q)]))
            # Cross the rim horizontally, then pitch into the basket while
            # descending. The held object's live envelope sets TCP height.
            last_q_xyzw=None
            last_offset=None
            for fraction in (0.,.3,.55,.65):
                q_xyzw=rotations([fraction]).as_quat()[0]
                offset=Rotation.from_quat(q_xyzw).apply(local)
                desired_xy=outside+(landing-outside)*fraction
                bottom=(rim+.04 if fraction<1. else floor+.025)
                target=np.array([*(desired_xy-np.median(offset[:,:2],axis=0)),
                                 bottom-float(offset[:,2].min())])
                record('oracle_can_basket_transition',{'fraction':fraction,
                    'tcp':target.tolist(),'orientation_xyzw':q_xyzw.tolist(),
                    'object_bottom_z':bottom,'basket_rim_z':rim})
                if not tools['move_hand']((target,q_xyzw),arm=held['arm'],allow_lift=True):
                    record('oracle_can_basket_failed',{'fraction':fraction})
                    return False
                last_q_xyzw,last_offset=q_xyzw,offset
            # 72% wrist rotation is outside this dock's measured joint range;
            # the 65% pose is already front/down. Descend only after the can
            # has crossed the rim, preserving that feasible orientation.
            for step,bottom in enumerate((rim+.02,floor+.025),start=1):
                target=np.array([*(landing-np.median(last_offset[:,:2],axis=0)),
                                 bottom-float(last_offset[:,2].min())])
                record('oracle_can_basket_descent',{'step':step,
                    'tcp':target.tolist(),'orientation_xyzw':last_q_xyzw.tolist(),
                    'object_bottom_z':bottom,'basket_rim_z':rim})
                if not tools['move_hand']((target,last_q_xyzw),arm=held['arm'],allow_lift=True):
                    record('oracle_can_basket_descent_failed',{'step':step})
                    return False
            tools['open_gripper'](arm=held['arm'])
            backend._settle_robot(60)
            if backend.task_completed():
                return True
            # Clear both fingers from the released can; wrist IK is singular
            # at this low basket pose, so retreat the chassis instead.
            tools['navigate_relative'](forward_m=-.10)
            backend._settle_robot(60)
            return bool(backend.task_completed())
        if task_id==15:
            held_now=geometry(source['name'])
            container=geometry('box')
            extra=max(.03,float(container['points'][:,2].max())+.03-float(held_now['points'][:,2].min()))
            raised=np.asarray(tcp).copy(); raised[2]+=extra
            _,actual_q=tools['get_current_eef_pose'](arm=held['arm'])
            record('oracle_extra_clearance',{'task':task_id,'raise_m':extra,'target':raised.tolist()})
            if not tools['move_hand']((raised,actual_q),arm=held['arm'],allow_lift=True):
                record('oracle_extra_clearance_failed',{'target':raised.tolist(),
                    'continue_to_place':True})
            # Once grasp_object has lifted the can above the rim, move the
            # mobile base backward instead of asking an already high platform
            # for still more vertical travel. Actual finger contact supports
            # the can during this short clearance motion.
            retreat=tools['navigate_relative'](forward_m=-.12)
            record('oracle_container_clearance_retreat',{
                'task':task_id,'forward_m':-.12,'result':retreat})
            if not retreat.get('success'):
                return False
            if task_id==5:
                # The source can and receiving basket are separated by nearly
                # half a metre. Dock at the basket with the can already held
                # instead of asking an outstretched arm to cross that gap.
                if not navigate('box'):
                    return False
                tcp,_=tools['get_current_eef_pose'](arm=held['arm'])
        elif task_id==7:
            slot=cabinet_opening(geometry(source['name']))
            if slot is None:
                return False
            current,quat=tools['get_current_eef_pose'](arm=held['arm'])
            live=geometry(source['name'])
            offset=live['position']-np.asarray(current)
            raised=np.asarray(current).copy()
            raised[2]+=float(slot[2]-live['position'][2])
            record('oracle_cup_vertical_alignment',{'target':raised.tolist(),
                'object_slot':slot.tolist(),'orientation_xyzw':np.asarray(quat).tolist()})
            q4=float(np.asarray(tools['get_current_joint_positions']())[3])
            target_lift=float(np.clip(q4+raised[2]-float(current[2]),0.,.46))
            if abs(target_lift-q4)>.003:
                carriage=tools['move_lift'](target_lift)
                record('oracle_cup_carry_carriage_alignment',{'from_m':q4,
                    'to_m':target_lift,'reached':carriage,'wrist_joints_preserved':True})
                if not carriage:
                    return False
                current,quat=tools['get_current_eef_pose'](arm=held['arm'])
                live=geometry(source['name'])
                raised=np.asarray(current).copy()
                raised[2]+=float(slot[2]-live['position'][2])
            if not ik_line(raised,quat,held['arm'],step=.025,include_lift=False):
                return False
            # Carry out of the pickup area before crossing the cabinet side
            # wall. Keep all arm joints and the horizontal wrist posture fixed.
            _,_,base_yaw=tools['get_robot_position']()
            carry_forward=np.array([math.cos(base_yaw),math.sin(base_yaw),0.])
            cabinet=geometry('cabinet')
            cabinet_front=float(np.min(cabinet['points']@carry_forward))
            live=geometry(source['name'])
            cup_front=float(np.max(live['points']@carry_forward))
            tcp,q_xyzw=tools['get_current_eef_pose'](arm=held['arm'])
            finger_corners=np.array([[x,y,z] for x in (-.077,.013)
                for y in (-.082,.082) for z in (-.031,.031)])
            fingers=Rotation.from_quat(q_xyzw).apply(finger_corners)+np.asarray(tcp)
            finger_front=float(np.max(fingers@carry_forward))
            retreat_m=max(.16,max(cup_front,finger_front)-cabinet_front+.035)
            result=tools['navigate_relative'](forward_m=-retreat_m)
            record('oracle_cup_measured_front_clearance',{'retreat_m':retreat_m,
                'cup_front_projection':cup_front,'finger_front_projection':finger_front,
                'cabinet_front_projection':cabinet_front,'clearance_margin_m':.035,
                'forward_world':carry_forward.tolist(),'result':result})
            if not result.get('success'):
                return False
            _,_,yaw=tools['get_robot_position']()
            left=np.array([-math.sin(yaw),math.cos(yaw)])
            for step in range(5):
                live=geometry(source['name'])
                sideways=float((slot[:2]-live['position'][:2])@left)
                if abs(sideways)<.01:
                    break
                sideways=float(np.clip(sideways,-.08,.08))
                result=tools['navigate_relative'](lateral_m=sideways)
                record('oracle_cup_fixed_wrist_alignment',{'step':step,
                    'lateral_m':sideways,'object_center':live['position'].tolist(),'result':result})
                if not result.get('success'):
                    return False
            for step in range(6):
                live=geometry(source['name'])
                _,_,base_yaw=tools['get_robot_position']()
                forward_xy=np.array([math.cos(base_yaw),math.sin(base_yaw)])
                distance=float((slot[:2]-live['position'][:2])@forward_xy)
                if distance<.008:
                    break
                advance=min(.08,distance)
                result=tools['navigate_relative'](forward_m=advance)
                record('oracle_cup_base_insert',{'step':step,'forward_m':advance,
                    'remaining_forward_m':distance,'result':result})
                if not result.get('success'):
                    break
            current,quat=tools['get_current_eef_pose'](arm=held['arm'])
            live=geometry(source['name'])
            drift=float(np.linalg.norm(live['position']-np.asarray(current)-offset))
            record('oracle_cup_physical_transport',{'object_center':live['position'].tolist(),
                'relative_grasp_drift_m':drift,'slot':slot.tolist()})
            if drift>.045:
                return False
            # Correct only the short final residual at fixed platform height.
            target=np.asarray(current)+(slot-live['position'])
            if np.linalg.norm(target-np.asarray(current))>.012:
                if not ik_line(target,quat,held['arm'],step=.025,include_lift=False):
                    return False
            # The cup must rest on the cabinet floor before opening. Releasing
            # high in the opening let it perch on an open finger, so every
            # withdrawal carried it back out even at the full jaw aperture.
            live=geometry(source['name'])
            cabinet=geometry('cabinet')
            floor=cabinet_support['floor_z']
            bottom=float(live['points'][:,2].min())
            joint4=float(np.asarray(tools['get_current_joint_positions']())[3])
            target_lift=max(0.,joint4-max(0.,bottom-floor-.008))
            lowered=tools['move_lift'](target_lift)
            record('oracle_cup_floor_descent',{'object_bottom_z':bottom,
                'cabinet_floor_z':floor,'joint4_from':joint4,'joint4_to':target_lift,
                'reached':lowered})
            if not lowered:
                return False
            if held.get('physical_expansion_grasp'):
                # Closing removes the internal expansion pressure. Withdraw
                # the now-narrow fingers through the mouth before settling.
                tools['close_gripper'](arm=held['arm'])
                current,quat=tools['get_current_eef_pose'](arm=held['arm'])
                approach=Rotation.from_quat(quat).apply([1.,0.,0.])
                cleared=ik_line(np.asarray(current)-.08*approach,quat,
                                held['arm'],step=.02,include_lift=False)
                tools['check_object_in_hand'](arm=held['arm'])
                record('oracle_cup_inner_release',{'fingers_closed_for_release':True,
                    'withdrawal_m':.08,'withdrawal_reached':cleared,
                    'contact_after':backend.get_gripper_diagnostic_snapshot(held['arm'])})
                backend._settle_robot(180)
                return bool(backend.task_completed())
            tools['open_gripper'](arm=held['arm'])
            backend._settle_robot(60)
            current,quat=tools['get_current_eef_pose'](arm=held['arm'])
            snapshot=backend.get_gripper_diagnostic_snapshot(held['arm'])
            def cup_touching(snapshot):
                forces=np.asarray(snapshot.get('force_norms_by_finger_and_object',[]))
                names=snapshot.get('contact_object_names',[])
                return forces.ndim==2 and any(
                    source['name']==name and bool(np.any(forces[:,i]>.1))
                    for i,name in enumerate(names))
            if cup_touching(snapshot):
                live=geometry(source['name'])
                jaw=Rotation.from_quat(np.asarray(quat)).apply([0.,1.,0.])
                shift=float(np.clip((live['position']-np.asarray(current))@jaw,-.035,.035))
                if abs(shift)>.004:
                    centered=ik_line(np.asarray(current)+shift*jaw,quat,
                                    held['arm'],step=.012,include_lift=False)
                    record('oracle_cup_release_jaw_centering',{'distance_m':shift,'motion_reached':centered,
                        'contact_before':snapshot,'normal_tool_motion_only':True})
                    backend._settle_robot(60)
                    current,quat=tools['get_current_eef_pose'](arm=held['arm'])
                    snapshot=backend.get_gripper_diagnostic_snapshot(held['arm'])
            if cup_touching(snapshot):
                live=geometry(source['name'])
                cup_top=float(live['points'][:,2].max())
                joint4=float(np.asarray(tools['get_current_joint_positions']())[3])
                requested_raise=max(0.,cup_top+.040-float(current[2]))
                ceiling=float(cabinet['points'][:,2].max())
                raise_m=max(0.,min(requested_raise,.46-joint4,ceiling-.040-float(current[2])))
                if raise_m>.008:
                    reached=tools['move_lift'](joint4+raise_m)
                    record('oracle_cup_measured_rim_unhook',{'cup_top_z':cup_top,
                        'requested_raise_m':requested_raise,'executed_raise_m':raise_m,
                        'ceiling_z':ceiling,'reached':reached})
                    backend._settle_robot(60)
                    current,quat=tools['get_current_eef_pose'](arm=held['arm'])
                    snapshot=backend.get_gripper_diagnostic_snapshot(held['arm'])
            if cup_touching(snapshot):
                # An opened finger can remain caught against the mug wall.
                # Straight withdrawal then drags the cup out of the cabinet.
                # Clear sideways along the jaw axis before withdrawing.
                live=geometry(source['name'])
                jaw=Rotation.from_quat(np.asarray(quat)).apply([0.,1.,0.])
                shift=float(np.clip((live['position']-np.asarray(current))@jaw,-.035,.035))
                cleared=ik_line(np.asarray(current)+shift*jaw,quat,
                                held['arm'],step=.025,include_lift=False)
                record('oracle_cup_open_finger_clearance',{'jaw_world':jaw.tolist(),
                    'distance_m':shift,'reached':cleared,
                    'contact_before':snapshot})
                backend._settle_robot(60)
                if not cleared:
                    return False
                current,quat=tools['get_current_eef_pose'](arm=held['arm'])
                snapshot=backend.get_gripper_diagnostic_snapshot(held['arm'])
                if cup_touching(snapshot):
                    current,quat=tools['get_current_eef_pose'](arm=held['arm'])
                    joint4=float(np.asarray(tools['get_current_joint_positions']())[3])
                    raise_m=max(0.,min(.08,.46-joint4,
                        float(cabinet['points'][:,2].max())-float(current[2])-.035))
                    if raise_m>.01:
                        reached=tools['move_lift'](joint4+raise_m)
                        record('oracle_cup_open_hand_lift',{'raise_m':raise_m,'reached':reached})
                        backend._settle_robot(60)
                    snapshot=backend.get_gripper_diagnostic_snapshot(held['arm'])
                    if cup_touching(snapshot):
                        record('oracle_cup_release_failure',{'reason':'opened finger still touching cup',
                            'contact':snapshot})
                        return False
            forward=tc._approach_vector(tc.to_wxyz(quat))
            ik_line(np.asarray(current)-.10*forward,quat,held['arm'],step=.025,include_lift=False)
            backend._settle_robot(180)
            return bool(backend.task_completed())
        object_half=(source['points'].max(axis=0)-source['points'].min(axis=0))[:2]*.5
        margin=np.minimum(object_half+.025,(hi-lo)[:2]*.4)
        # target_points may be a non-convex subset of a large tabletop (the
        # source container has already been removed from it).  Clamping into
        # its global AABB can therefore select the excluded hole itself and
        # put the object straight back into the box/drawer.  Select an actual
        # sampled tabletop point nearest the held TCP, then clamp only within
        # a small local patch around that verified point.
        tcp_xy=np.asarray(tcp)[:2]
        valid=points[np.isfinite(points).all(axis=1)]
        if len(valid) and task_id in (15,16,19):
            container_name='box' if task_id in (15,16) else 'drawer'
            container_xy=np.asarray(geometry(container_name)['position'][:2])
            surface_xy=np.median(valid[:,:2],axis=0)
            _,_,base_yaw=tools['get_robot_position']()
            left=np.array([-math.sin(base_yaw),math.cos(base_yaw)])
            # Move laterally away from the source container.  Moving farther
            # toward the tabletop centre asks an already extended arm for
            # another 30--40 cm, whereas a sideways landing can be reached by
            # place_held's collision-checked base translation.
            desired=container_xy+.32*left
            landing=np.asarray(valid[np.argmin(np.linalg.norm(valid[:,:2]-desired,axis=1)),:2])
            record('oracle_takeout_landing',{
                'container':container_name,'container_xy':container_xy.tolist(),
                'surface_center_xy':surface_xy.tolist(),'desired_xy':desired.tolist(),
                'selected_xy':landing.tolist()})
        elif len(valid):
            landing=np.asarray(valid[np.argmin(np.linalg.norm(valid[:,:2]-tcp_xy,axis=1)),:2])
        else:
            landing=np.clip(tcp_xy,lo[:2]+margin,hi[:2]-margin)
        # A small patch inside the true receiving bounds selects the near
        # reachable landing region; height comes from the true container.
        patch=np.array([[x,y,z] for x in (landing[0]-.005,landing[0]+.005)
                        for y in (landing[1]-.005,landing[1]+.005) for z in (lo[2],hi[2])])
        record('oracle_placement_region',{'landing_xy':landing.tolist(),'target_lower':lo.tolist(),'target_upper':hi.tolist()})
        # The take-out tasks start at the far rim of the dining table.  Carry
        # the retained object over the selected, sampled tabletop point with
        # the mobile base before asking the arm for the vertical release.  A
        # lateral-only correction left cans at the table AABB boundary: the
        # fallback then opened correctly but the object rolled onto the floor.
        if task_id in (15,16):
            live_center=np.asarray(geometry(source['name'])['position'])
            delta_xy=landing-live_center[:2]
            _,_,carry_yaw=tools['get_robot_position']()
            carry_forward=np.array([math.cos(carry_yaw),math.sin(carry_yaw)])
            carry_left=np.array([-math.sin(carry_yaw),math.cos(carry_yaw)])
            forward_m=float(np.dot(delta_xy,carry_forward))
            lateral_m=float(np.dot(delta_xy,carry_left))
            carry_result=tools['navigate_relative'](
                forward_m=forward_m,lateral_m=lateral_m)
            record('oracle_takeout_base_carry',{
                'object_center_xy':live_center[:2].tolist(),
                'landing_xy':landing.tolist(),'forward_m':forward_m,
                'lateral_m':lateral_m,'result':carry_result})
            if not carry_result.get('success'):
                return False
        if task_id in (1,5):
            kwargs['strict_orientation']=True
        placed=original_place(held,source,patch,**kwargs)
        if placed:
            return True
        # Base repositioning can already carry a retained object over the
        # receiving footprint even when the subsequent CuRobo approach reports
        # an IK failure (task 01 is a concrete example).  In that state the
        # correct physical action is to release, not to leave a valid placement
        # glued to the gripper.  This remains guarded by live object geometry
        # and never teleports either body.
        held_now=geometry(source['name'])
        center=np.asarray(held_now['position'])
        xy_inside=bool(np.all(center[:2]>=lo[:2]) and np.all(center[:2]<=hi[:2]))
        z_near=bool(held_now['points'][:,2].min()<=hi[2]+.12)
        record('oracle_release_after_base_reposition',{'xy_inside':xy_inside,
            'z_near':z_near,'object_center':center.tolist()})
        if xy_inside and z_near:
            tools['open_gripper'](arm=held['arm'])
            # Terminal predicates require a released, stationary object on
            # the surface.  Evaluate after the physical drop has settled, not
            # on the first frame in which the fingers open.
            backend._settle_robot(180)
            return bool(backend.task_completed())
        return False
    tc.place_held=place_near_side
    record('oracle_mode', {'enabled':True,'perception_services_used':False,
        'grasp_mode':grasp_mode,'task_objects':names})
