def guidance_arc_base_move(goal):
    """Complete a small retained arc endpoint with bounded public feedback."""
    goal=np.asarray(goal,dtype=float)
    if goal.shape!=(3,)or not np.isfinite(goal).all():return dict(success=False,failure_code='INVALID_ARC_BASE_GOAL')
    held=[arm for arm in (0,1)if check_object_in_hand(arm=arm)]
    previous=None
    result=dict(success=False)
    for attempt in range(3):
        base,_,yaw=get_robot_position();base=np.asarray(base,dtype=float)
        delta=goal[:2]-base[:2];angle=math.atan2(math.sin(float(goal[2])-yaw),math.cos(float(goal[2])-yaw))
        if not np.isfinite(np.r_[base,yaw]).all()or np.linalg.norm(delta)>1. or abs(angle)>math.radians(45):
            return dict(success=False,failure_code='ARC_BASE_STEP_OUT_OF_RANGE')
        if attempt:
            # Retry only the remaining world-goal error, never the original
            # relative command. The shared strict arrival gate stays intact.
            if len(held)!=1 or not check_object_in_hand(arm=held[0]):return result
            score=float(np.linalg.norm(delta)/.002+abs(angle)/math.radians(.25))
            if np.linalg.norm(delta)>.02 or abs(angle)>math.radians(3.):return result
            if previous is not None and score>=previous-.1:return result
            previous=score
        c,s=math.cos(yaw),math.sin(yaw)
        result=navigate_relative(forward_m=float(c*delta[0]+s*delta[1]),
            lateral_m=float(-s*delta[0]+c*delta[1]),delta_yaw=angle,
            final_xy_tolerance=.002,final_yaw_tolerance=math.radians(.25))
        if result.get('success'):return result
        planner=result.get('planner')or{}
        if (result.get('failure_code')!='NAVIGATION_EXECUTION_FAILED'
                or planner.get('executed')is not True
                or planner.get('failure_reason')!='execution_timeout'):return result
        after,_,after_yaw=get_robot_position()
        movement=float(np.linalg.norm(np.asarray(after)[:2]-base[:2]))
        turned=abs(math.atan2(math.sin(after_yaw-yaw),math.cos(after_yaw-yaw)))
        if movement<.0005 and turned<math.radians(.1):return result
    return result
