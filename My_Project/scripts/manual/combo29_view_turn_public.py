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
