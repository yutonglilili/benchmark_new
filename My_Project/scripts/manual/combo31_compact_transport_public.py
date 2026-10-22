def guidance31_compact_transport(arm):
    """Keep the upright edge pinch above and nearer the mobile base."""
    if not check_object_in_hand(arm=arm) or check_object_in_hand(arm=1-arm):return False
    base,_,yaw=get_robot_position()
    actual,qxy=get_current_eef_pose(arm=arm)
    base=np.asarray(base,dtype=float);actual=np.asarray(actual,dtype=float)
    if base.shape!=(3,) or actual.shape!=(3,) or not np.isfinite(np.r_[base,actual,yaw]).all():return False
    c,s=math.cos(yaw),math.sin(yaw)
    side=.17 if arm==0 else -.17
    target=np.array([base[0]+c*.16-s*side,base[1]+s*.16+c*side,
                     max(float(actual[2]),float(base[2])+1.05)])
    if np.linalg.norm(target-actual)>.35:return False
    if np.linalg.norm(target-actual)>.015:
        if not move_hand((target,qxy),arm=arm,allow_lift=True):return False
    position,quaternion=get_current_eef_pose(arm=arm)
    if (not check_object_in_hand(arm=arm)
            or np.linalg.norm(np.asarray(position)-target)>.02
            or (Rotation.from_quat(quaternion).inv()*Rotation.from_quat(qxy)).magnitude()>math.radians(7.)):
        return False
    save_current_observation('combo31_compact_upright_transport')
    return True
