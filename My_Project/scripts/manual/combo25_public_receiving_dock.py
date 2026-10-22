def guidance25_public_receiving_dock(held,target,destination):
    """Let the public support/footprint planner choose the receiving dock."""
    arm=held['arm']
    if not check_object_in_hand(arm=arm)or check_object_in_hand(arm=1-arm):return None
    support=combo_query('dining table')
    if support is None:return None
    table=np.asarray(support['points'],dtype=float)
    receiving=np.asarray(destination['points'],dtype=float)
    if any(p.ndim!=2 or p.shape[1]!=3 or len(p)<12 or not np.isfinite(p).all()for p in(table,receiving)):return None
    try:
        goal=np.asarray(get_navigation_pose(table,receiving),dtype=float)
    except (ValueError,RuntimeError,TimeoutError):return None
    if goal.shape!=(3,)or not np.isfinite(goal).all():return None
    position,_,yaw=get_robot_position()
    arrived=(np.linalg.norm(np.asarray(position)[:2]-goal[:2])<=.01
        and abs(math.atan2(math.sin(yaw-goal[2]),math.cos(yaw-goal[2])))<=.03)
    if not arrived:
        result=navigate_to_pose(goal.tolist())
        if not(result.get('requested_goal_reached')or result.get('alternative_candidate_reached')):return None
    if not check_object_in_hand(arm=arm)or check_object_in_hand(arm=1-arm):return None
    # A checked alternative may be useful too. The subsequent public
    # placement IK, not a hardcoded distance-to-plate cap, decides reach.
    fresh=combo_query(target)
    if fresh is None:return None
    points=np.asarray(fresh['points'],dtype=float)
    if points.ndim!=2 or points.shape[1]!=3 or len(points)<12 or not np.isfinite(points).all():return None
    save_current_observation('combo25_public_support_receiving_dock')
    return fresh


combo25_receiving_dock=guidance25_public_receiving_dock
