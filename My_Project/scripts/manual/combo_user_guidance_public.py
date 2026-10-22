"""Public policy helpers, flattened into each frozen combo program.

Only RGB-D geometry, robot proprioception and the public action API are used.
The host-side builder installs these after the older helper definitions.
"""


def guidance_checked_hand(position, quaternion_xyzw, arm):
    if not check_object_in_hand(arm=arm):
        return False
    position = np.asarray(position, dtype=float)
    current, current_q = get_current_eef_pose(arm=arm)
    if (np.linalg.norm(np.asarray(current)-position) <= .008
            and (Rotation.from_quat(current_q).inv()
                 * Rotation.from_quat(quaternion_xyzw)).magnitude() <= math.radians(3)):
        return True
    try:
        # Do not move the common lift while the other arm carries a payload.
        move_hand((position, quaternion_xyzw), arm=arm,
                  allow_lift=not check_object_in_hand(arm=1-arm))
    except (ValueError, RuntimeError, TimeoutError):
        return False
    actual, actual_q = get_current_eef_pose(arm=arm)
    return bool(check_object_in_hand(arm=arm)
                and np.linalg.norm(np.asarray(actual)-position) <= .02
                and (Rotation.from_quat(actual_q).inv()
                     * Rotation.from_quat(quaternion_xyzw)).magnitude() <= math.radians(7))


def guidance_elevated_path(held, target, clearance_z=None):
    """Raise, cross above the obstacle, then lower; never fold through it."""
    arm = held['arm']
    start, q = get_current_eef_pose(arm=arm)
    start, target = np.asarray(start, dtype=float), np.asarray(target, dtype=float)
    if not np.isfinite(np.r_[start, target]).all():
        return False
    height = max(float(start[2]), float(target[2]),
                 float(clearance_z) if clearance_z is not None else float(start[2])+.08)
    # A small number of meaningful waypoints rather than tiny settling moves.
    raised = start.copy(); raised[2] = height
    above = target.copy(); above[2] = height
    midpoint = (raised+above)/2
    for waypoint in (raised, midpoint, above, target):
        actual = np.asarray(get_current_eef_pose(arm=arm)[0], dtype=float)
        if np.linalg.norm(waypoint-actual) > .008:
            if not guidance_checked_hand(waypoint, q, arm):
                return False
        if not check_object_in_hand(arm=arm):
            return False
    return True


def guidance_current_carry_ready(arm):
    if not check_object_in_hand(arm=arm):return False
    memo=globals().get('GUIDANCE_CARRY_LAST',{}).get(arm)
    if memo is None:return False
    base,_,yaw=get_robot_position()
    tcp,q=get_current_eef_pose(arm=arm)
    delta=np.asarray(tcp)-np.asarray(base);c,s=math.cos(yaw),math.sin(yaw)
    xy=np.array([c*delta[0]+s*delta[1],-s*delta[0]+c*delta[1]])
    relative_q=Rotation.from_rotvec([0.,0.,-yaw])*Rotation.from_quat(q)
    return bool(np.linalg.norm(xy-np.asarray(memo['xy']))<=.03
        and float(tcp[2])>=float(memo['z'])-.02
        and (relative_q.inv()*Rotation.from_quat(memo['q_base'])).magnitude()<=math.radians(7.))


def guidance_carry(held):
    """Payload-safe posture above and in front of the measured empty home."""
    arm = held['arm']
    if not check_object_in_hand(arm=arm):
        return False
    if guidance_current_carry_ready(arm):return True
    base, _, yaw = get_robot_position()
    tcp, _ = get_current_eef_pose(arm=arm)
    forward = np.array([math.cos(yaw), math.sin(yaw), 0.])
    side = np.array([-math.sin(yaw), math.cos(yaw), 0.])
    reference = GUIDANCE_EMPTY_HOME.get(arm)
    if reference is None:
        # Conservative default is farther from the body than the old25cm fold.
        local = np.array([.36, .27 if arm == 0 else -.27, 1.05])
    else:
        local = np.asarray(reference).copy()
        local[0] = max(.34, local[0]+.08)
        local[1] = math.copysign(max(.24, abs(local[1])), 1 if arm == 0 else -1)
        # Empty-home calibration stores height relative to its measured lift.
        # Reusing its old WORLD height after a low pickup invents a large lift.
        joints = np.asarray(get_current_joint_positions(), dtype=float)
        if joints.shape != (20,) or not np.isfinite(joints).all():
            return False
        local[2] += float(joints[3])+.10
    target = np.asarray(base, dtype=float)+local[0]*forward+local[1]*side
    target[2] = max(float(tcp[2]), float(local[2]))
    # The grasp/extraction stage has already lifted the payload. A full
    # vertical climb at maximum arm extension can be unreachable with lift
    # already at its limit. Fold inward while gaining height instead.
    start = np.asarray(tcp, dtype=float)
    _, q = get_current_eef_pose(arm=arm)
    protect_other=bool(check_object_in_hand(arm=1-arm))
    first = start+.33*(target-start)
    second = start+.67*(target-start)
    rise = float(target[2]-start[2])
    first[2] = start[2]+.25*rise+min(.03, .25*rise)
    second[2] = start[2]+.65*rise+min(.03, .25*rise)
    for waypoint in (first, second, target):
        if not guidance_checked_hand(waypoint, q, arm):
            actual,actual_q=get_current_eef_pose(arm=arm)
            actual=np.asarray(actual,dtype=float)
            if actual.shape!=(3,)or not np.isfinite(actual).all():return False
            # Carrying is a coarse transport posture, not a precision grasp
            # or release. Keep a measured nearby retained endpoint rather
            # than rejecting useful progress for centimetres of servo error.
            if (not check_object_in_hand(arm=arm)
                    or np.linalg.norm(actual[:2]-waypoint[:2])>.04
                    or abs(float(actual[2]-waypoint[2]))>.04
                    or float(actual[2])<float(start[2])-.005
                    or (Rotation.from_quat(actual_q).inv()*Rotation.from_quat(q)).magnitude()>math.radians(12.)):
                return False
        if protect_other and not check_object_in_hand(arm=1-arm):return False
    current_base,_,current_yaw=get_robot_position()
    actual,actual_q=get_current_eef_pose(arm=arm)
    delta=np.asarray(actual)-np.asarray(current_base)
    c,s=math.cos(current_yaw),math.sin(current_yaw)
    globals().setdefault('GUIDANCE_CARRY_LAST',{})[arm]=dict(
        xy=np.array([c*delta[0]+s*delta[1],-s*delta[0]+c*delta[1]]),
        z=float(actual[2]),q_base=(Rotation.from_rotvec([0.,0.,-current_yaw])
                                  *Rotation.from_quat(actual_q)).as_quat())
    return True


def guidance_home(arm=0, **kwargs):
    # Never send a held payload into the robot's empty-hand home envelope.
    if check_object_in_hand(arm=arm):
        return guidance_carry({'arm': arm})
    globals().get('GUIDANCE_CARRY_LAST',{}).pop(arm,None)
    result = GUIDANCE_RAW_HOME(arm=arm, **kwargs)
    if result:
        base, _, yaw = get_robot_position()
        tcp, _ = get_current_eef_pose(arm=arm)
        delta = np.asarray(tcp)-np.asarray(base)
        joints = np.asarray(get_current_joint_positions(), dtype=float)
        if joints.shape == (20,) and np.isfinite(joints).all():
            GUIDANCE_EMPTY_HOME[arm] = np.array([
                math.cos(yaw)*delta[0]+math.sin(yaw)*delta[1],
                -math.sin(yaw)*delta[0]+math.cos(yaw)*delta[1],
                float(tcp[2])-float(joints[3])])
        else:
            GUIDANCE_EMPTY_HOME.pop(arm, None)
    return result


def guidance_drawer_grasp(arm, name='snack container'):
    if name != 'apple':
        return GUIDANCE_RAW_DRAWER_GRASP(arm, name=name)
    source = combo_grasp_geometry(name)
    fixture = geometry_of('drawer on the dining table')
    if source is None or fixture is None:
        return None
    points = np.asarray(source['points'], dtype=float)
    rim = np.asarray(fixture['points'], dtype=float)
    if len(points) < 4 or len(rim) < 4 or not np.isfinite(np.r_[points.ravel(), rim.ravel()]).all():
        return None
    grasp = np.asarray(source['position'], dtype=float).copy()
    base = np.asarray(get_robot_position()[0], dtype=float)
    forward = normalize_xy(grasp[:2]-base[:2])
    # Gripper local+X is its approach axis. Point it vertically down.
    approach = np.array([0., 0., -1.])
    closing = np.array([-forward[1], forward[0], 0.])
    qxy = Rotation.from_matrix(np.column_stack([
        approach, closing, np.cross(approach, closing)])).as_quat()
    radius = max(.03, .5*float(np.max(np.ptp(points, axis=0))))
    clearance = max(float(np.percentile(rim[:, 2], 95))+radius+.06,
                    float(grasp[2])+.14)
    for candidate in (arm, 1-arm):
        if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):
            return None
        if open_gripper(arm=candidate) is False:
            return None
        pre = grasp.copy(); pre[2] = clearance
        if not move_hand((pre, qxy), arm=candidate):
            # A failed approach may have moved; recover before switching arms.
            if not combo_empty_drawer_recovery(candidate):
                return None
            continue
        if not move_grasp_contact_with_feedback(grasp, to_wxyz(qxy), candidate):
            if not combo_empty_drawer_recovery(candidate):
                return None
            continue
        if close_gripper(arm=candidate) is False or not check_object_in_hand(arm=candidate):
            if open_gripper(arm=candidate) is False or not combo_empty_drawer_recovery(candidate):
                return None
            continue
        actual, actual_q = get_current_eef_pose(arm=candidate)
        held = dict(arm=candidate, index='public_top_down_drawer',
                    grasp=(np.asarray(actual), to_wxyz(actual_q)),
                    source_geometry=source, lift_done=False)
        # First extract vertically with unchanged XY. Only then move inward.
        raised = np.asarray(actual, dtype=float).copy(); raised[2] = clearance
        if not guidance_checked_hand(raised, actual_q, candidate):
            return None
        held.update(lift_done=True, drawer_withdrawn=True)
        save_current_observation('combo_apple_vertical_drawer_clearance')
        return held
    return None


def guidance_front_place(held, source, target_points, top_down=True, **options):
    if not top_down:
        points = np.asarray(target_points, dtype=float)
        center = options.get('target_center')
        center = np.median(points[:, :2], axis=0) if center is None else np.asarray(center)[:2]
        forward = front_entry_direction(points, center, get_robot_position()[0][:2])
        desired = horizontal_wxyz(forward)
        # Orient outside the mouth before a horizontal insertion. The older
        # placer then computes payload offsets from the ORIGINAL grasp frame.
        tcp, q = get_current_eef_pose(arm=held['arm'])
        if (Rotation.from_quat(q).inv()*Rotation.from_quat(to_xyzw(desired))).magnitude() > math.radians(7):
            if not guidance_checked_hand(np.asarray(tcp), to_xyzw(desired), held['arm']):
                return False
        held['placement_quaternion_wxyz'] = desired
        options['strict_orientation'] = True
    return GUIDANCE_RAW_PLACE(held, source, target_points, top_down=top_down, **options)


def guidance_microwave_view():
    """Useful door/handle geometry is sufficient; a cropped roof is harmless."""
    for attempt in range(3):
        panel = geometry_of('microwave door')
        handle = geometry_of('microwave door handle')
        if panel is not None and handle is not None and handle_fits_panel(panel, handle):
            save_current_observation('combo_microwave_usable_door_geometry')
            return True
        if attempt == 2 or check_object_in_hand(arm=0) or check_object_in_hand(arm=1):
            return False
        body = geometry_of('microwave')
        if body is None:
            return False
        base, _, yaw = get_robot_position()
        delta = np.asarray(body['position'])[:2]-np.asarray(base)[:2]
        distance = float(np.linalg.norm(delta))
        if distance < .05:
            return False
        rgb, _ = get_env_observation()
        mask = select_visible_mask('microwave', verify_point=True, text_prompt='microwave', rgb=rgb)
        retreat = 0.
        if mask is not None:
            mask = np.asarray(mask, dtype=bool)
            if mask.shape == np.asarray(rgb).shape[:2]:
                yy, xx = np.nonzero(mask)
            else:
                yy, xx = np.array([]), np.array([])
            if len(xx) >= 12:
                # Pixel span/range gives a bounded perspective correction.
                occupancy = max((xx.max()-xx.min()+1)/mask.shape[1],
                                (yy.max()-yy.min()+1)/mask.shape[0])
                retreat = float(np.clip(distance*(occupancy/.75-1.), 0., .22))
                vertical_error = float(np.mean(yy)/mask.shape[0]-.5)
                lift = float(get_current_joint_positions()[3])
                desired = float(np.clip(lift-.16*vertical_error, .05, .46))
                if abs(desired-lift) > .015 and move_lift(desired) is False:
                    return False
        heading = math.atan2(delta[1], delta[0])
        goal = np.asarray(base)[:2]-retreat*delta/distance
        result = navigate_to_pose([float(goal[0]), float(goal[1]), heading])
        if not result.get('success'):
            return False
    return False


def guidance_arc_base_move(goal):
    """Fine retained-hinge adjustments use the PUBLIC relative navigator."""
    base,_,yaw=get_robot_position()
    delta=np.asarray(goal,dtype=float)[:2]-np.asarray(base,dtype=float)[:2]
    c,s=math.cos(yaw),math.sin(yaw)
    angle=math.atan2(math.sin(float(goal[2])-yaw),math.cos(float(goal[2])-yaw))
    if np.linalg.norm(delta)>1. or abs(angle)>math.radians(45):return dict(success=False)
    return navigate_relative(forward_m=float(c*delta[0]+s*delta[1]),
        lateral_m=float(-s*delta[0]+c*delta[1]),delta_yaw=angle)


def guidance_contact_hinge_refinement(initial_tcp,initial_q,samples,hinge,normal):
    """Refine only hinge depth from retained PUBLIC TCP motion, not assets."""
    if len(samples)<3:return None
    p0=np.asarray(initial_tcp,dtype=float)[:2]
    r0=Rotation.from_quat(initial_q)
    matrices=[];values=[];angles=[]
    for position,quaternion in samples:
        delta=(Rotation.from_quat(quaternion)*r0.inv()).as_matrix()
        angle=math.atan2(float(delta[1,0]),float(delta[0,0]));angles.append(angle)
        c,s=math.cos(angle),math.sin(angle);rotation=np.array([[c,-s],[s,c]])
        matrices.append(np.eye(2)-rotation)
        values.append(np.asarray(position,dtype=float)[:2]-rotation@p0)
    if max(abs(a)for a in angles)<math.radians(15):return None
    A=np.concatenate(matrices);b=np.concatenate(values)
    if not np.isfinite(np.r_[A.ravel(),b]).all():return None
    fitted,_,rank,_=np.linalg.lstsq(A,b,rcond=None)
    if rank<2 or np.linalg.norm(A@fitted-b)/math.sqrt(len(samples))>.012:return None
    normal=np.asarray(normal,dtype=float)[:2]
    norm=float(np.linalg.norm(normal))
    if not .9<norm<1.1:return None
    normal=normal/norm
    correction=float((fitted-np.asarray(hinge))@normal)
    if not .005<abs(correction)<=.06:return None
    # Visible panel width already identifies the far edge. Contact motion
    # corrects the recessed glass/frame depth, not that edge's width position.
    return np.asarray(hinge)+correction*normal


def guidance_retained_arc_hand(position,qxy,arm):
    """Try Cartesian control; never force a joint fallback on a held hinge."""
    if not check_object_in_hand(arm=arm):return False
    try:move_hand((position,qxy),arm=arm,allow_lift=False)
    except (ValueError,RuntimeError,TimeoutError):return False
    actual,actual_q=get_current_eef_pose(arm=arm)
    return bool(check_object_in_hand(arm=arm)
        and np.linalg.norm(np.asarray(actual)-position)<=.02
        and (Rotation.from_quat(actual_q).inv()*Rotation.from_quat(qxy)).magnitude()<=math.radians(7))


def guidance_contact_door_scene(object_name):
    """Current public perception only: never search/navigate while gripping."""
    microwave=globals().get('guidance29_current_scene')
    if object_name=='microwave door'and callable(microwave):return microwave(object_name)
    panel=geometry_of(object_name)
    handle=geometry_of(object_name+' handle')
    if panel is None or handle is None or not handle_fits_panel(panel,handle):return None
    held_arms=[arm for arm in(0,1)if check_object_in_hand(arm=arm)]
    if held_arms:
        point=np.median(np.asarray(handle['points'],dtype=float),axis=0)
        if min(np.linalg.norm(point-np.asarray(get_current_eef_pose(arm=arm)[0]))for arm in held_arms)>.06:
            _log('Ignore a fresh handle candidate away from the retained contact')
            return None
    front=globals().get('combo_vertical_door_front')
    if object_name=='green cabinet door'and callable(front):
        face=front(panel,handle,get_robot_position()[0][:2])
        if face is panel:return None
        panel=face
    return panel,handle


def guidance_body_arc_open(object_name, degrees, arm, observed=None):
    """Hold the handle through a measured hinge arc with base and arm motion."""
    def balance_pinched_bar(arm):
        # Finger joints are public proprioception. Opposing pad positions
        # estimate a bar's offset from the gripper centre, without object truth.
        joints=np.asarray(get_current_joint_positions(),dtype=float)
        if joints.shape!=(20,)or not np.isfinite(joints).all():return False
        fingers=joints[16+2*arm:18+2*arm]
        if np.any(fingers<=.002)or np.any(fingers>=.04)or not .012<=float(fingers.sum())<=.08:return False
        imbalance=float(fingers[0]-fingers[1])
        if abs(imbalance)<=.008:return True
        if not check_object_in_hand(arm=arm):return False
        tcp,qxy=get_current_eef_pose(arm=arm)
        target=np.asarray(tcp,dtype=float)+Rotation.from_quat(qxy).apply([0.,float(np.clip(.5*imbalance,-.006,.006)),0.])
        try:
            try_move_to(target,to_wxyz(qxy),arm=arm,max_steps=60,settle_steps=3,include_lift=False)
        except (ValueError,RuntimeError,TimeoutError):return False
        actual,actual_q=get_current_eef_pose(arm=arm)
        after=np.asarray(get_current_joint_positions(),dtype=float)
        if after.shape!=(20,)or not np.isfinite(after).all():return False
        fingers_after=after[16+2*arm:18+2*arm]
        return bool(check_object_in_hand(arm=arm)
            and np.linalg.norm(np.asarray(actual)-target)<=.004
            and (Rotation.from_quat(actual_q).inv()*Rotation.from_quat(qxy)).magnitude()<=math.radians(3.)
            and np.all(fingers_after>.002)and np.all(fingers_after<.04)
            and abs(float(fingers_after[0]-fingers_after[1]))<=max(.006,abs(imbalance)-.002))

    if check_object_in_hand(arm=0) or check_object_in_hand(arm=1):
        return False
    scene = observed if observed is not None else guidance_observe_door(object_name)
    if scene is None:
        return False
    panel, handle = scene
    grasp = np.median(handle['points'], axis=0)
    base, _, yaw = get_robot_position()
    forward, hinge = panel_frame(panel['points'], grasp, np.asarray(base)[:2])
    # A body dock can put the handle on the torso centreline only35--40cm
    # away. Its10cm pregrasp then folds either forearm across the chest.
    # Reserve arm reach from the OBSERVED face before contact, not after a
    # failed grasp. Keep the full public footprint/sweep checks.
    separation = float((grasp[:2]-np.asarray(base)[:2])@forward[:2])
    # Microwave readiness already qualifies the current handle view. A
    # second fixed-distance dock discarded that usable view in job425;
    # let checked pregrasp motion determine whether this contact is reachable.
    if separation < .60 and object_name != 'microwave door':
        retreat = .60-separation
        if retreat > .35:
            return False
        goal = np.asarray(base)[:2]-retreat*forward[:2]
        moved = navigate_to_pose([float(goal[0]), float(goal[1]), float(yaw)])
        if not moved.get('success'):
            after,_,after_yaw=get_robot_position()
            if (np.linalg.norm(np.asarray(after)[:2]-np.asarray(base)[:2])>.005
                    or abs(math.atan2(math.sin(after_yaw-yaw),math.cos(after_yaw-yaw)))>.03):
                return False
            # A preferred dock is not a task predicate. If it was rejected
            # without moving, retain the same qualified scene and try its
            # current pregrasp instead of discarding a usable contact pose.
        else:
            scene = guidance_observe_door(object_name)
            if scene is None:
                return False
            panel, handle = scene
            grasp = np.median(handle['points'], axis=0)
            base, _, yaw = get_robot_position()
            forward, hinge = panel_frame(panel['points'], grasp, np.asarray(base)[:2])
    arm = contact_arm_from_observed_pose(grasp, base, yaw, default_arm=arm)
    span = np.ptp(handle['points'], axis=0)
    q = horizontal_wxyz(forward)
    if not handle.get('guidance_vertical_bar',False) and span[2] <= 1.8*max(float(span[0]), float(span[1]), .008):
        q = rotate_wxyz(q, forward, math.pi/2)
    qxy = to_xyzw(q)
    contacted = False
    for candidate in (arm, 1-arm):
        if open_gripper(arm=candidate) is False:
            return False
        staged = True
        for point in (grasp-.10*forward, grasp):
            try:
                result = move_hand((point, qxy), arm=candidate, allow_lift=False)
            except (ValueError, RuntimeError, TimeoutError):
                result = False
            actual, actual_q = get_current_eef_pose(arm=candidate)
            if (not result or np.linalg.norm(np.asarray(actual)-point) > .015
                    or (Rotation.from_quat(actual_q).inv()*Rotation.from_quat(qxy)).magnitude() > math.radians(7)):
                staged = False
                break
        if staged and close_gripper(arm=candidate) is not False and check_object_in_hand(arm=candidate):
            arm = candidate
            globals()['COMBO_LAST_FIXTURE_ARM'] = arm
            contacted = True
            break
        if open_gripper(arm=candidate) is False or not home(candidate):
            return False
    if not contacted:
        return False
    initial_base, _, initial_yaw = get_robot_position()
    initial_base = np.asarray(initial_base, dtype=float)
    initial_tcp, initial_q = get_current_eef_pose(arm=arm)
    initial_tcp = np.asarray(initial_tcp, dtype=float)
    radius = initial_tcp[:2]-hinge
    handle_radius=grasp[:2]-hinge
    handle_offset=Rotation.from_quat(initial_q).inv().apply(grasp-initial_tcp)
    if np.linalg.norm(radius) < .08:
        return False
    tangent = np.array([-radius[1], radius[0]])
    sign = 1. if float(tangent@(initial_base[:2]-initial_tcp[:2])) >= 0 else -1.
    initial_rotation = Rotation.from_quat(initial_q)
    arc_tcp=initial_tcp.copy();arc_rotation=initial_rotation;arc_angle=0.
    samples=[]
    # Small chords approximate the arc. Start with arm motion; checked base
    # translation/yaw assists when the arm cannot cover the next segment.
    target = math.radians(float(np.clip(degrees,1.,80.)))
    steps = int(math.ceil(target/math.radians(7.5)))
    previous = 0.
    for index in range(1, steps+1):
        theta = sign*target*index/steps
        local_theta=theta-arc_angle
        c, s = math.cos(local_theta), math.sin(local_theta)
        rotation = np.array([[c,-s],[s,c]])
        target_tcp = arc_tcp.copy(); target_tcp[:2] = hinge+rotation@radius
        target_q = (Rotation.from_rotvec([0.,0.,local_theta])*arc_rotation).as_quat()
        segment_start, segment_q = get_current_eef_pose(arm=arm)
        reached = guidance_retained_arc_hand(target_tcp, target_q, arm)
        if not reached:
            actual, actual_q = get_current_eef_pose(arm=arm)
            # A rejected arm request permits base assistance only if it did
            # not partly execute or lose the handle. Never stack blind moves.
            if (not check_object_in_hand(arm=arm)
                    or np.linalg.norm(np.asarray(actual)-segment_start)>.005
                    or (Rotation.from_quat(actual_q).inv()*Rotation.from_quat(segment_q)).magnitude()>math.radians(3)):
                return False
            current_radius=np.asarray(segment_start)[:2]-hinge
            segment_angle=math.atan2(float(radius[0]*current_radius[1]-radius[1]*current_radius[0]),float(radius@current_radius))
            remaining=math.atan2(math.sin(local_theta-segment_angle),math.cos(local_theta-segment_angle))
            if abs(remaining)>math.radians(15):return False
            body_start,_,body_start_yaw=get_robot_position()
            for fraction in (.5, 1.):
                body_theta=fraction*remaining
                cb,sb=math.cos(body_theta),math.sin(body_theta)
                body_rotation=np.array([[cb,-sb],[sb,cb]])
                base_xy=hinge+body_rotation@(np.asarray(body_start)[:2]-hinge)
                goal_yaw=math.atan2(math.sin(body_start_yaw+body_theta),math.cos(body_start_yaw+body_theta))
                before,_,before_yaw=get_robot_position()
                moved=guidance_arc_base_move([float(base_xy[0]),float(base_xy[1]),goal_yaw])
                if not check_object_in_hand(arm=arm):return False
                if moved.get('success'):
                    retry_start,retry_q=get_current_eef_pose(arm=arm)
                    reached=guidance_retained_arc_hand(target_tcp,target_q,arm)
                    if reached:break
                    actual,actual_q=get_current_eef_pose(arm=arm)
                    if (not check_object_in_hand(arm=arm)
                            or np.linalg.norm(np.asarray(actual)-np.asarray(retry_start))>.005
                            or (Rotation.from_quat(actual_q).inv()*Rotation.from_quat(retry_q)).magnitude()>math.radians(3)):
                        return False
                    # A completed half adjustment need not make its residual
                    # arm goal feasible. Continue to the full arc adjustment
                    # only after the rejected hand motion stayed stationary.
                    continue
                after,_,after_yaw=get_robot_position()
                actual,actual_q=get_current_eef_pose(arm=arm)
                if (np.linalg.norm(np.asarray(after)[:2]-np.asarray(before)[:2])>.005
                        or abs(math.atan2(math.sin(after_yaw-before_yaw),math.cos(after_yaw-before_yaw)))>.03
                        or np.linalg.norm(np.asarray(actual)-segment_start)>.005
                        or (Rotation.from_quat(actual_q).inv()*Rotation.from_quat(segment_q)).magnitude()>math.radians(3)):
                    return False
            if not reached:return False
        actual,actual_q=get_current_eef_pose(arm=arm)
        samples.append((np.asarray(actual,dtype=float),np.asarray(actual_q,dtype=float)))
        if index==3 and index<steps and object_name=='microwave door':
            corrected=guidance_contact_hinge_refinement(initial_tcp,initial_q,samples,hinge,forward)
            if corrected is not None:
                hinge=corrected
                arc_tcp=np.asarray(actual,dtype=float);arc_rotation=Rotation.from_quat(actual_q);arc_angle=theta
                radius=arc_tcp[:2]-hinge
                handle_radius=grasp[:2]-hinge
                # Re-anchor from the retained measured hand, avoiding a jump
                # onto a newly fitted circle. Success is still independent.
                _log('Refine hinge depth from retained public TCP motion and re-anchor arc')
                save_current_observation('door_arc_public_contact_calibration')
            before_balance,before_q=get_current_eef_pose(arm=arm)
            predicted_handle=np.asarray(before_balance)+Rotation.from_quat(before_q).apply(handle_offset)
            if not balance_pinched_bar(arm):return False
            balanced,balanced_q=get_current_eef_pose(arm=arm)
            if np.linalg.norm(np.asarray(balanced)-np.asarray(before_balance))>.001:
                arc_tcp=np.asarray(balanced,dtype=float);arc_rotation=Rotation.from_quat(balanced_q);arc_angle=theta
                radius=arc_tcp[:2]-hinge
                handle_offset=arc_rotation.inv().apply(predicted_handle-arc_tcp)
                _log('Balance retained bar using public finger openings and re-anchor arc')
                save_current_observation('door_arc_public_pinch_balance')
        if index % 3 == 0 or index == steps:
            fresh = guidance_contact_door_scene(object_name)
            if not check_object_in_hand(arm=arm):return False
            if fresh is None:
                # A hand can occlude its own handle. This is a kinematic
                # estimate from PUBLIC TCP and the observed grasp relation,
                # not a measured door angle or a task-success certificate.
                actual,actual_q=get_current_eef_pose(arm=arm)
                predicted=np.asarray(actual)+Rotation.from_quat(actual_q).apply(handle_offset)
                measured=predicted[:2]-hinge
                _log('Handle not visible; continue retained arc using public TCP estimate')
                save_current_observation('door_arc_contact_estimate_'+str(index))
            else:
                measured = np.median(fresh[1]['points'], axis=0)[:2]-hinge
            if abs(np.linalg.norm(measured)-np.linalg.norm(handle_radius)) > .05:
                return False
            progress = sign*math.atan2(float(handle_radius[0]*measured[1]-handle_radius[1]*measured[0]), float(handle_radius@measured))
            # A static handle or a closing leaf is not successful opening.
            if progress < previous+math.radians(2):
                return False
            previous = progress
    return bool(previous >= max(0.,target-math.radians(5.)))


def guidance_route_carry(destination, route, arm):
    if not check_object_in_hand(arm=arm):return route,False
    if guidance_current_carry_ready(arm):
        # The failed route already used this measured carrying posture.
        # The caller may now try its checked departure retreat.
        return route,True
    if not guidance_carry({'arm': arm}):
        return route, False
    return get_room_navigation_route(destination), True
