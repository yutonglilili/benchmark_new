def guidance29_view_turn(correction):
    """Compensate the documented navigation yaw tolerance using own pose.

    A requested correction smaller than the arrival tolerance can be a no-op.
    Use a bounded margin, then reobserve rather than assuming exact motion.
    No navigator, collision policy, or physical parameters are changed.
    """
    correction=float(correction)
    if not math.isfinite(correction)or abs(correction)<=.03:
        return dict(success=False,failure_code='VIEW_TURN_NOT_REQUESTED')
    command=math.copysign(min(.18,abs(correction)+math.radians(3.5)),correction)
    before,_,yaw=get_robot_position()
    result=navigate_relative(delta_yaw=command)
    after,_,actual_yaw=get_robot_position()
    turned=math.atan2(math.sin(actual_yaw-yaw),math.cos(actual_yaw-yaw))
    directed_turn=turned*math.copysign(1.,correction)
    verified=(np.linalg.norm(np.asarray(after)[:2]-np.asarray(before)[:2])<=.005
        and .01<=directed_turn<=abs(command)+.01)
    result=dict(result)
    # A partial execution remains a failed navigation request. Empty-hand
    # camera positioning may reobserve a useful, measured change without
    # claiming the endpoint was reached or retrying the motion blindly.
    result['view_change_verified']=bool(verified and (
        result.get('success') or result.get('failure_code')=='NAVIGATION_EXECUTION_FAILED'))
    result['measured_view_turn_rad']=float(turned)
    if result.get('success')and not verified:
        result.update(success=False,failure_code='VIEW_TURN_STALLED')
    return result


def guidance29_prepare_view():
    if check_object_in_hand(arm=0)or check_object_in_hand(arm=1):return None
    initial_scene=guidance29_current_scene()
    if initial_scene is not None:return initial_scene
    needs_heading=True
    retreated_for_view=False
    for attempt in range(4):
        if needs_heading:
            # Whole-appliance geometry is only a coarse initial bearing.
            # After image feedback, qualify the current handle directly;
            # a failed body segmentation must not discard that observation.
            body=geometry_of('microwave')
            if body is None:return guidance29_current_scene()
            base,_,yaw=get_robot_position();base=np.asarray(base,dtype=float)
            delta=np.asarray(body['position'])[:2]-base[:2]
            if np.linalg.norm(delta)<.1:return None
            heading=math.atan2(delta[1],delta[0])
            error=math.atan2(math.sin(heading-yaw),math.cos(heading-yaw))
            if abs(error)>.08:
                # Camera reframing uses the public exact relative docking
                # navigator. The broad world-goal tool also explores fallback
                # poses and a full arm footprint, which is unnecessary here.
                before,_,before_yaw=get_robot_position()
                moved=guidance29_view_turn(error)
                if not moved.get('success'):
                    if moved.get('view_change_verified'):
                        needs_heading=False
                        continue
                    if retreated_for_view or not guidance29_checked_view_retreat(moved,before,before_yaw):return None
                    retreated_for_view=True
                    needs_heading=True
                    continue
        needs_heading=False
        scene=guidance29_current_scene()
        if scene is not None:return scene
        mask=GUIDANCE29_LAST_MASK
        if attempt==3:return None
        if mask is not None:
            yy,xx=np.nonzero(mask)
            if len(xx)<8:return None
            pixel=np.array([np.mean(xx),np.mean(yy)],dtype=float)
        else:
            point=globals().get('GUIDANCE29_LAST_POINT')
            if point is None:return None
            pixel=np.asarray(point,dtype=float)
            rgb,_=get_env_observation();rgb=np.asarray(rgb)
            if (pixel.shape!=(2,)or not np.isfinite(pixel).all()
                    or np.any(pixel<0)or pixel[0]>=rgb.shape[1]
                    or pixel[1]>=rgb.shape[0]):return None
            mask=np.zeros(rgb.shape[:2],dtype=bool)
        # Bounded image feedback corrects residual camera/base offset using
        # observed pixels; no camera calibration file or hidden pose is read.
        horizontal=float(pixel[0]/mask.shape[1]-.5)
        vertical=float(pixel[1]/mask.shape[0]-.5)
        correction=float(np.clip(-.6*horizontal,-.18,.18))
        if abs(correction)>.03:
            before,_,before_yaw=get_robot_position()
            moved=guidance29_view_turn(correction)
            if not moved.get('success'):
                if moved.get('view_change_verified'):
                    # Both hands were checked empty at entry. Start a fresh
                    # observation instead of treating a partial turn as arrival.
                    continue
                if retreated_for_view or not guidance29_checked_view_retreat(moved,before,before_yaw):return None
                retreated_for_view=True
                continue
        lift=float(get_current_joint_positions()[3])
        desired=float(np.clip(lift-.16*vertical,.05,.46))
        if abs(desired-lift)>.015 and move_lift(desired)is False:return None
    return None


def guidance29_checked_view_retreat(moved,before,before_yaw):
    # A rejected plan did not establish any useful turn. Both hands must
    # still be empty; let the same checked public navigator try one retreat.
    # Never reinterpret an execution failure, contact loss, or path deviation
    # as permission to move backward.
    if (check_object_in_hand(arm=0)or check_object_in_hand(arm=1)
            or moved.get('failure_code')not in('GOAL_IN_COLLISION','NO_COLLISION_FREE_PATH','START_IN_COLLISION')
            or moved.get('planner',{}).get('executed')is not False):return False
    after,_,after_yaw=get_robot_position()
    if (np.linalg.norm(np.asarray(after)[:2]-np.asarray(before)[:2])>.005
            or abs(math.atan2(math.sin(after_yaw-before_yaw),math.cos(after_yaw-before_yaw)))>.03):return False
    return bool(navigate_relative(forward_m=-.15).get('success'))
