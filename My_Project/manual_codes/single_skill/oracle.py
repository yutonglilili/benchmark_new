"""Privileged geometry for tool validation, never used by an agent campaign.

Only observations/target construction use simulator state. Every physical
motion still goes through the normal public tool API.
"""
import math
import os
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


def install(backend, task_module, tools, record):
    from pxr import Gf, Usd, UsdGeom, UsdPhysics
    import omni.usd
    from robolab.core.world.world_state import get_world
    from robolab.tasks.single_skill_tasks import _usd_joint
    stage = omni.usd.get_context().get_stage()
    world = get_world(backend.env)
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
            corners, center = world.get_bbox(key, env_id=0)
            pos, quat = world.get_pose(key, env_id=0)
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

    def candidates(phrase):
        obj = geometry(phrase)
        center = obj['position'].copy()
        if obj['name']=='banana':
            pts=obj['points'];xy=pts[:,:2]-pts[:,:2].mean(axis=0)
            _,basis=np.linalg.eigh(xy.T@xy)
            along=xy@basis[:,-1]
            band=pts[(along>=np.percentile(along,40))&(along<=np.percentile(along,60))]
            center=np.median(band,axis=0)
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
            side=rim[projection>=np.percentile(projection,85)]
            center=np.median(side,axis=0)
            inward=obj['position'][:2]-center[:2]
            center[:2]+=.012*inward/max(float(np.linalg.norm(inward)),1e-9)
            center[2]-=.020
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
            poses.append((center.copy(),q))
            # Task 16 uses one fixed horizontal jaw orientation.  Rotating the
            # wrist about the vertical approach axis adds no new antipodal
            # grasp for a symmetric parallel gripper and made the diagnostic
            # motion visually and kinematically inconsistent.
            if task_id not in (15,16):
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
        clearance=.06 if task_id in (1,5) else .08 if task_id in (15,16,19) else .06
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

    def cabinet_opening(source):
        """Privileged ray bundle through an empty opening, including clearance."""
        import carb
        from omni.physx import get_physx_scene_query_interface
        cabinet=geometry('cabinet')
        lo,hi=cabinet['points'].min(0),cabinet['points'].max(0)
        base=np.asarray(tools['get_robot_position']()[0])
        forward=tc.normalize_xy(cabinet['position'][:2]-base[:2])
        lateral=np.array([-forward[1],forward[0],0.])
        extent=np.ptp(source['points'],axis=0)
        half_width=max(.05,.5*np.linalg.norm(extent[:2]))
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

    def navigate(phrase, **kwargs):
        obj = geometry(phrase)
        center = obj['position']
        if task_id in (23,31) and obj['name'] in movable:
            # Dock relative to the handle, not the middle of the drawer box.
            # Otherwise pulling a long drawer leaves the wrist too close to
            # the shoulder well before the required opening displacement.
            center=joint_geometry()[-1]
        base = np.asarray(tools['get_robot_position']()[0])
        record('oracle_navigation_geometry', {'object':obj['name'],
            'center':center.tolist(), 'bounds':obj['corners'].tolist(), 'base':base.tolist()})
        angle = math.atan2(base[1]-center[1],base[0]-center[0])
        angles=[angle+x for x in (0.,.26,-.26,.52,-.52,1.05,-1.05,math.pi)]
        angles += [0.,math.pi/2,math.pi,-math.pi/2]
        distances=(.48,.52,.56,.58,.65,.75,.90) if task_id in (1,5,7,15,16,19,31) else (.58,.65,.75,.90)
        for distance in distances:
            for theta in angles:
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

    handle_references={}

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
        def live_bounds(mesh):
            # The mesh is already composed below the articulated body in the
            # live stage.  Applying a second body-pose correction displaced
            # Task 31's knob from 33 cm to 51 cm from its hinge and Task 35's
            # handle outside the microwave.  Query the composed live world
            # bound directly, matching the earlier policy that physically
            # moved these doors.
            bound=UsdGeom.BBoxCache(
                Usd.TimeCode.Default(),[UsdGeom.Tokens.default_]
            ).ComputeWorldBound(mesh).ComputeAlignedRange()
            return np.asarray(bound.GetMin()),np.asarray(bound.GetMax())
        if handles:
            lo,hi=live_bounds(handles[0])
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
        # Fabric does not necessarily write the moving articulation pose back
        # into USD, so BBoxCache remains at the authored handle position after
        # a partial pull.  Store the correct composed rest point once, then
        # propagate it with the live rigid-body pose reported by the task
        # world.  This makes residual cycles regrasp the *current* handle
        # instead of pulling the door back toward its closed pose.
        reference=handle_references.get(name)
        current_rotation=Rotation.from_quat(tc.to_xyzw(obj['quaternion_wxyz']))
        if reference is None:
            handle_references[name]={
                'position':obj['position'].copy(),
                'rotation':current_rotation,
                'grasp':grasp.copy(),
            }
        else:
            local=reference['rotation'].inv().apply(
                reference['grasp']-reference['position'])
            grasp=obj['position']+current_rotation.apply(local)
        record('oracle_joint_geometry', {'object':name,'axis':axis.tolist(),'anchor':anchor.tolist(),'grasp':grasp.tolist(),'joint':str(joint.GetPath())})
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
        if task_id == 30:
            # The generic navigation dock leaves the chassis about 52 cm from
            # the basket handle.  Closing requires another 11--16 cm of reach
            # away from the robot, which put joint5 beyond its hard limit.
            # Move the collision-checked mobile base 10 cm closer before
            # touching the basket; this keeps the entire push in mid-range.
            approach=tools['navigate_relative'](forward_m=.10)
            record('oracle_airfryer_close_base_approach',{
                'forward_m':.10,'result':approach})
            # The full-footprint planner may correctly refuse because this is
            # already the closest collision-safe chassis pose.  That is not a
            # manipulation failure; continue with the arm from the safe dock.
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
        revolute=joint.IsA(UsdPhysics.RevoluteJoint)
        # Task 31 starts from its task-specific lowered working height.  Keep
        # that platform fixed during the handle arc so CuRobo cannot trade a
        # horizontal reach residual for a hard joint4-limit violation.
        allow_platform=task_id!=31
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
            accepted=error<=position_limit and angle<=math.radians(10)
            record('oracle_contact_motion',{'position_error_m':error,
                'orientation_error_deg':math.degrees(angle),'continue':accepted})
            return accepted
        # These policies deliberately use the arm selected for the reachable
        # side of the fixture.  Falling through to the opposite arm after a
        # contacted push/pull both loses the physical progress and can start
        # CuRobo from the other arm's joint limit (Task 30 exposed this).
        fixed_arm_tasks={30:0,31:0,33:1,35:0,38:1}
        arms=(fixed_arm_tasks[task_id],) if task_id in fixed_arm_tasks else (arm,1-arm)
        for candidate_arm in arms:
            cycles=6 if revolute and direction>0 else 1
            holding_handle=False
            retreat_pending=False
            last_follow_grasp=np.asarray(initial_grasp,dtype=float).copy()
            for cycle in range(cycles):
                if backend.task_completed():
                    return True
                obj,joint,_,axis,anchor,grasp=joint_geometry()
                base=np.asarray(tools['get_robot_position']()[0])
                normal=np.cross(axis,grasp-anchor) if revolute else axis.copy()
                forward=tc.normalize_xy(normal[:2])
                if np.dot(forward,grasp-base)<0:
                    forward=-forward
                grasp=grasp-.008*forward
                q=tc.horizontal_wxyz(forward)
                if task_id==31:
                    # The round knob is narrower than the gripper opening and
                    # the asset BBox centre appears off-centre in the left
                    # wrist camera.  Probe both sides of the closing axis on
                    # successive reacquisition cycles instead of repeating
                    # the same non-contacting arc.
                    jaw_axis=np.array([-forward[1],forward[0],0.])
                    grasp=grasp+.025*jaw_axis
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
                    if retreat_pending and task_id in (31,33,35):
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
                            'cycle':cycle,'bilateral':maintained,
                            'reacquire_required':not maintained})
                        retreat_pending=False
                        if maintained:
                            holding_handle=True
                            continue
                    tools['open_gripper'](arm=candidate_arm)
                    pre=grasp-.10*forward
                    moved=tools['move_hand']((pre,tc.to_xyzw(q)),arm=candidate_arm,
                                              allow_lift=allow_platform)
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
                        continue
                    if direction>0:
                        closed=bool(tools['close_gripper'](arm=candidate_arm))
                        contact=closed and bool(
                            tools['check_object_in_hand'](arm=candidate_arm))
                        record('oracle_handle_contact',{'arm':candidate_arm,'bilateral':contact,
                            'cycle':cycle,'object':obj['name']})
                        if not contact:
                            # Never apply a pull/arc through an empty or
                            # numerically rejected grasp.  close_gripper now
                            # returns False after unloading asymmetric or
                            # overloaded contact, so continuing here would let
                            # an open fingertip hook the handle and manufacture
                            # a false-positive articulation result.
                            holding_handle=False
                            continue
                        holding_handle=True
                elif revolute:
                    # Resume from the measured TCP/door state without opening
                    # the fingers.  This is crucial for the microwave: the old
                    # code released the handle immediately after a partial arc.
                    actual_p,actual_q=tools['get_current_eef_pose'](arm=candidate_arm)
                    grasp=np.asarray(actual_p,dtype=float)
                    q=tc.to_wxyz(actual_q)
                    record('oracle_handle_resume',{'arm':candidate_arm,'cycle':cycle,
                        'remaining_deg':remaining,'tcp':grasp.tolist()})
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
                best_signed_progress=max(0.0,direction_sign*(delta-remaining))
                pose_index=0
                for p,quat in poses:
                    pose_index+=1
                    reached=contact_move(p,quat,candidate_arm,max_steps=80)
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
                        minimum_progress=1.0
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
                    if pose_index>=3 and best_signed_progress<minimum_progress:
                        record('oracle_joint_stall_stop',{
                            'cycle':cycle,'pose_index':pose_index,
                            'signed_progress':signed_progress,
                            'progress_unit':progress_unit})
                        holding_handle=False
                        break
                    if not reached:
                        break
                if backend.task_completed():
                    if direction>0:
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
                        'holding_command':True,'bilateral_contact':contact_now,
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
    # Manual feasibility runs execute the requested low-level sequence:
    # IK/joint motion, physical finger closure and lift. They do not use the
    # atomic grasp tool's post-lift retention joint.
    grasp_mode=os.environ.get('ROBOLAB_MANUAL_GRASP_MODE','atomic')
    if grasp_mode not in ('atomic','ik'):
        raise ValueError(f'Unknown manual grasp mode: {grasp_mode}')
    tc.USE_ATOMIC_GRASP = grasp_mode=='atomic'
    # Task 16 can remain in measured bilateral contact after the verified lift
    # while narrowly missing the optional retention-joint thresholds.  The
    # manual policy may continue that real physical hold; the public
    # grasp_object result and its failed retention evidence remain unchanged.
    tc.ACCEPT_PHYSICAL_HELD_WITHOUT_RETENTION = task_id==16
    # 0/15/30-degree front-down approaches, each with both equivalent wrist
    # rolls.  Keep all six available to both grasp_object and explicit IK.
    tc.MAX_GRASP_CANDIDATES = 6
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
        return tools['get_room_context']().get('current_room')==room
    tc.enter_room = enter_room
    if task_id in (1,5,7,15,16,19):
        # Do not silently undo the specified grasp style with a generic fallback.
        tc._open_top_grasp = lambda *args,**kwargs: None
    tc.pull_open = lambda phrase,distance,**kw: articulate(phrase,distance,direction=1.,**kw)
    tc.push_closed = lambda phrase,distance,**kw: articulate(phrase,distance,direction=-1.,**kw)
    tc.swing_door = articulate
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
            # for still more vertical travel.  The verified retention joint
            # keeps the can attached during this short clearance motion.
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
            def snapshot_gripper(phase):
                record('oracle_cup_gripper_state',{'phase':phase,
                    'finger_joint_positions_rad':backend._gripper_joint_positions(held['arm']).tolist(),
                    'closed_command':bool(backend._gripper_closed_command[held['arm']]),
                    'retention':bool(backend._grasp_retention[held['arm']])})
            snapshot_gripper('after_grasp')
            _,actual_q=tools['get_current_eef_pose'](arm=held['arm'])
            approach=tc._approach_vector(tc.to_wxyz(actual_q))
            start=np.asarray(tcp)
            # First clear the cup and both fingers from the pickup area. Keep
            # the exact horizontal grasp orientation throughout.
            for distance in (.10,.20):
                retreat=start-distance*approach
                record('oracle_cup_retreat',{'distance_m':distance,'target':retreat.tolist()})
                if not ik_line(retreat,actual_q,held['arm'],step=.05,include_lift=True):
                    return False
            snapshot_gripper('after_retreat')
            slot=cabinet_opening(geometry(source['name']))
            if slot is None:
                return False
            cabinet=geometry('cabinet')
            base=np.asarray(tools['get_robot_position']()[0])
            insertion=tc.normalize_xy(cabinet['position'][:2]-base[:2])
            front_projection=float((cabinet['corners']@insertion).min())
            source_now=geometry(source['name'])
            tcp_now,_=tools['get_current_eef_pose'](arm=held['arm'])
            object_from_tcp=source_now['position']-np.asarray(tcp_now)
            outside_object=slot+(front_projection-.12-float(slot@insertion))*insertion
            outside_tcp=outside_object-object_from_tcp
            target_tcp=slot-object_from_tcp
            record('oracle_cup_insertion',{'outside_tcp':outside_tcp.tolist(),
                'inside_tcp':target_tcp.tolist(),'object_slot':slot.tolist(),
                'orientation_xyzw':np.asarray(actual_q).tolist()})
            def near_line(target, quaternion, *, include_lift):
                if ik_line(target,quaternion,held['arm'],step=.05,include_lift=include_lift):
                    return True
                actual,_=tools['get_current_eef_pose'](arm=held['arm'])
                error=float(np.linalg.norm(np.asarray(actual)-np.asarray(target)))
                record('oracle_near_line_accept',{'target':np.asarray(target).tolist(),
                    'actual':np.asarray(actual).tolist(),'position_error_m':error,
                    'include_lift':include_lift,'continue':error<=.08})
                return error<=.08
            if not near_line(outside_tcp,actual_q,include_lift=True):
                return False
            current_base=np.asarray(tools['get_robot_position']()[0])
            current_tcp=np.asarray(tools['get_current_eef_pose'](arm=held['arm'])[0])
            yaw=float(tools['get_robot_position']()[2])
            error=outside_tcp[:2]-current_tcp[:2]
            forward_axis=np.array([math.cos(yaw),math.sin(yaw)])
            lateral_axis=np.array([-math.sin(yaw),math.cos(yaw)])
            forward_correction=float(np.clip(np.dot(error,forward_axis),-.26,.26))
            lateral_correction=float(np.clip(np.dot(error,lateral_axis),-.26,.26))
            record('oracle_cup_base_alignment_geometry',{
                'base_xy':current_base[:2].tolist(),'tcp_xy':current_tcp[:2].tolist(),
                'outside_tcp_xy':outside_tcp[:2].tolist(),
                'forward_m':forward_correction,'lateral_m':lateral_correction})
            if math.hypot(forward_correction,lateral_correction)>.03:
                align=tools['navigate_relative'](forward_m=forward_correction,
                    lateral_m=lateral_correction)
                record('oracle_cup_base_lateral_align',{
                    'forward_m':forward_correction,'distance_m':lateral_correction,
                    'result':align})
                if not align.get('success'):
                    return False
            snapshot_gripper('after_right_alignment')
            # Navigation changes the base/world TCP pose while the retention
            # constraint carries the cup with the hand. Recompute the TCP
            # offset from the live cup instead of reusing pre-advance world
            # coordinates. The cabinet bearing also changes after lateral
            # alignment; its old projection makes the outside point unreachable.
            base=np.asarray(tools['get_robot_position']()[0])
            insertion=tc.normalize_xy(cabinet['position'][:2]-base[:2])
            front_projection=float((cabinet['corners']@insertion).min())
            source_now=geometry(source['name'])
            tcp_now,_=tools['get_current_eef_pose'](arm=held['arm'])
            object_from_tcp=source_now['position']-np.asarray(tcp_now)
            outside_object=slot+(front_projection-.12-float(slot@insertion))*insertion
            outside_tcp=outside_object-object_from_tcp
            target_tcp=slot-object_from_tcp
            record('oracle_cup_insertion_recomputed',{
                'outside_tcp':outside_tcp.tolist(),'inside_tcp':target_tcp.tolist(),
                'object_slot':slot.tolist()})
            if not near_line(outside_tcp,actual_q,include_lift=False):
                return False
            # Once aligned outside the opening, insert on a straight line
            # without allowing the platform to change height.
            for fraction in (.25,.50,.75,1.0):
                waypoint=outside_tcp+(target_tcp-outside_tcp)*fraction
                if not near_line(waypoint,actual_q,include_lift=False):
                    return False
                if fraction == .50:
                    carry_advance=tools['navigate_relative'](forward_m=.06)
                    record('oracle_cup_insertion_base_advance',{
                        'distance_m':.06,'result':carry_advance})
                    if not carry_advance.get('success'):
                        return False
                elif fraction == .75:
                    carry_advance=tools['navigate_relative'](forward_m=.06)
                    record('oracle_cup_insertion_base_advance',{
                        'distance_m':.06,'result':carry_advance})
                    if not carry_advance.get('success'):
                        # The body reached its collision-safe limit. The cup
                        # is already inside the cabinet bounds at this point;
                        # release here and let the benchmark predicate decide.
                        record('oracle_cup_maximum_safe_depth',{
                            'fraction':fraction,'release_here':True})
                        break
            tools['open_gripper'](arm=held['arm'])
            # Let the retention joint disappear before retracting the open
            # fingers.  Move only the wrist back along the insertion axis: a
            # chassis retreat swept the released cup out of the cabinet.
            backend._settle_robot(30)
            released_tcp=np.asarray(tools['get_current_eef_pose'](arm=held['arm'])[0])
            # Once fully open, retract horizontally along the exact reverse
            # of the insertion direction.  This is the simple task strategy:
            # reach straight into the cabinet, release, then pull the hand
            # straight back without moving the chassis.
            opening_axis=Rotation.from_quat(np.asarray(actual_q)).apply([0.,1.,0.])
            opening_axis=opening_axis/max(np.linalg.norm(opening_axis),1e-9)
            clear_tcp=released_tcp-.12*insertion
            cleared=near_line(clear_tcp,actual_q,include_lift=False)
            record('oracle_cup_release_clearance',{
                'released_tcp':released_tcp.tolist(),'clear_tcp':clear_tcp.tolist(),
                'opening_axis':opening_axis.tolist(),'direction':'horizontal_out',
                'cleared':bool(cleared)})
            backend._settle_robot(180)
            from robolab.tasks.single_skill_tasks import common as task_common
            inside,_=task_common._inside_oriented_box(
                world,source['name'],'cabinet',task_common.CONTAINER_TOLERANCE,0)
            obj_lo,obj_hi,obj_center=task_common._bounds(world,source['name'],0)
            cab_lo,cab_hi,cab_center=task_common._bounds(world,'cabinet',0)
            velocity=world.get_velocity(source['name'],env_id=0)
            is_released=task_common.released(backend.env,object=source['name'],env_id=0)
            def plain(value):
                if hasattr(value,'detach'):
                    value=value.detach().cpu().numpy()
                array=np.asarray(value)
                return bool(array.item()) if array.size==1 else array.tolist()
            record('oracle_cup_terminal_diagnostic',{
                'inside':plain(inside),'released':plain(is_released),
                'linear_speed_mps':float(np.linalg.norm(np.asarray(plain(velocity))[:3])),
                'object_min':plain(obj_lo),'object_max':plain(obj_hi),
                'object_center':plain(obj_center),'cabinet_min':plain(cab_lo),
                'cabinet_max':plain(cab_hi),'cabinet_center':plain(cab_center)})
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
