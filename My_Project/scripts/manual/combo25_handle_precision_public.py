def guidance25_align_open_handle(grasp, quaternion, handle, arm):
    """Refine an empty-hand pinch from public TCP error before closing."""
    if handle is None or check_object_in_hand(arm=0) or check_object_in_hand(arm=1):
        return False
    goal=np.asarray(grasp,dtype=float)
    points=np.asarray(handle['points'],dtype=float)
    desired=Rotation.from_quat(to_xyzw(quaternion))
    if (goal.shape!=(3,) or points.ndim!=2 or points.shape[1]!=3
            or len(points)<4 or not np.isfinite(np.r_[goal,points.ravel()]).all()):return False
    # The observed bar must fit the open fingers. A reacquired mask including
    # the whole drawer cannot become a valid pinch merely by having a median.
    jaw=desired.apply([0.,1.,0.])
    if float(np.ptp(points@jaw))>.065:return False
    base,_,yaw=get_robot_position();base=np.asarray(base,dtype=float)
    original=np.asarray(get_current_joint_positions(),dtype=float)
    if original.shape!=(20,)or not np.isfinite(original).all():return False
    fingers=original[16+2*arm:18+2*arm]
    if float(np.min(fingers))<.040:return False
    protected=slice(10,16)if arm==0 else slice(4,10)
    for attempt in range(3):
        if check_object_in_hand(arm=0)or check_object_in_hand(arm=1):return False
        position,qxy=get_current_eef_pose(arm=arm)
        residual=goal-np.asarray(position,dtype=float)
        error=desired.inv().apply(residual)
        angle=(Rotation.from_quat(qxy).inv()*desired).magnitude()
        if not np.isfinite(residual).all()or angle>math.radians(7.):return False
        if abs(float(error[0]))<=.003 and np.linalg.norm(error[1:])<=.004:return True
        if attempt==2 or np.linalg.norm(residual)>.025:return False
        # Existing IK accepts centimetre-scale endpoint error. A bounded
        # feedback target can remove that residual without changing its API.
        correction=residual*min(1.,.012/max(float(np.linalg.norm(residual)),1e-12))
        try:
            try_move_to(goal+correction,quaternion,arm=arm,include_lift=False,
                        max_steps=40,settle_steps=3)
        except (ValueError,RuntimeError,TimeoutError):return False
        reached,_=get_current_eef_pose(arm=arm)
        if np.linalg.norm(np.asarray(reached)-np.asarray(position))<.0005:return False
        after=np.asarray(get_current_joint_positions(),dtype=float)
        current,_,current_yaw=get_robot_position()
        if (after.shape!=(20,)or not np.isfinite(after).all()
                or abs(float(after[3]-original[3]))>.002
                or np.max(np.abs(after[protected]-original[protected]))>.02
                or np.linalg.norm(np.asarray(current)[:2]-base[:2])>.005
                or abs(math.atan2(math.sin(current_yaw-yaw),math.cos(current_yaw-yaw)))>.03):return False
    return False
