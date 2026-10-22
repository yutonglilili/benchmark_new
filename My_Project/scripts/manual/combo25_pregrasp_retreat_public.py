def guidance25_precontact_retreat(grasp):
    """Widen a cramped empty-hand approach without a fixed18cm retreat."""
    if check_object_in_hand(arm=0)or check_object_in_hand(arm=1):
        return dict(success=False)
    position,_,yaw=get_robot_position()
    delta=np.asarray(grasp,dtype=float)-np.asarray(position,dtype=float)
    if delta.shape!=(3,)or not np.isfinite(delta).all():return dict(success=False)
    forward=np.array([math.cos(yaw),math.sin(yaw),0.])
    reach=float(delta@forward)
    # Leave an8cm precontact gap outside the torso, without needlessly
    # putting the final grasp near full arm extension. The navigator still
    # checks the complete requested retreat against its ordinary footprint.
    retreat=float(np.clip(.50-reach,0.,.18))
    if retreat<.02:return dict(success=False)
    return navigate_relative(forward_m=-retreat)
