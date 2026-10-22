def guidance27_empty_retreat(arm,approach):
    """Clear a released can using planned vertical waypoints before folding."""
    if check_object_in_hand(arm=arm):return False
    position,qxy=get_current_eef_pose(arm=arm)
    position=np.asarray(position,dtype=float)
    approach=np.asarray(approach,dtype=float)
    if (position.shape!=(3,)or approach.shape!=(3,)
            or not np.isfinite(np.r_[position,approach,qxy]).all()):return False
    height=max(float(approach[2]),float(position[2])+.10)
    if height-position[2]>.20:return False
    for fraction in(1/3,2/3,1.):
        if check_object_in_hand(arm=arm):return False
        target=position.copy();target[2]+=fraction*(height-position[2])
        if not move_hand((target,qxy),arm=arm,allow_lift=True):return False
        actual,actual_q=get_current_eef_pose(arm=arm)
        if (np.linalg.norm(np.asarray(actual)-target)>.015
                or (Rotation.from_quat(actual_q).inv()*Rotation.from_quat(qxy)).magnitude()>math.radians(7.)):
            return False
    return True
