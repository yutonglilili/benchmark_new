def guidance25_raise_retained_carriage(fixture_arm,target_lift):
    """Raise the carriage camera while compensating the retained hand pose.

    The public lift is a vertical prismatic joint. Solve the selected arm for
    a lower TCP with lift locked, then execute that arm solution together
    with the opposite lift increment. Only measured contact/TCP can accept
    the result; never move the base or restore an empty-hand home here.
    """
    anchor,anchor_q=get_current_eef_pose(arm=fixture_arm)
    anchor=np.asarray(anchor,dtype=float);anchor_q=np.asarray(anchor_q,dtype=float)
    if not .0<=float(target_lift)<=.46:return False
    for attempt in range(8):
        if not check_object_in_hand(arm=fixture_arm)or check_object_in_hand(arm=1-fixture_arm):return False
        joints=np.asarray(get_current_joint_positions(),dtype=float)
        if joints.shape!=(20,)or not np.isfinite(joints).all():return False
        rise=min(.06,float(target_lift)-float(joints[3]))
        if rise<=.008:return True
        lower=anchor.copy();lower[2]-=rise
        try:
            target=np.asarray(solve_ik(lower,to_wxyz(anchor_q),arm=fixture_arm,include_lift=False),dtype=float).copy()
        except (ValueError,RuntimeError,TimeoutError):return False
        if target.shape!=(20,)or not np.isfinite(target).all():return False
        # Keep the other arm, wheels and fingers exactly as observed. The
        # public executor also preserves active gripper commands.
        selected=slice(4,10)if fixture_arm==0 else slice(10,16)
        command=joints.copy();command[selected]=target[selected];command[3]+=rise
        try:move_to_joint_positions(command,max_steps=60,settle_steps=3)
        except (ValueError,RuntimeError,TimeoutError):return False
        actual,actual_q=get_current_eef_pose(arm=fixture_arm)
        if (not check_object_in_hand(arm=fixture_arm)
                or np.linalg.norm(np.asarray(actual)-anchor)>.015
                or (Rotation.from_quat(actual_q).inv()*Rotation.from_quat(anchor_q)).magnitude()>math.radians(7)):
            return False
        save_current_observation('combo25_retained_camera_raise_'+str(round(float(command[3]),3)))
    return False


def guidance25_visible_apple_retaining_drawer(fixture_arm):
    for attempt in range(4):
        if not check_object_in_hand(arm=fixture_arm):return None
        source=combo_grasp_geometry('apple')
        if source is not None:return source
        if attempt==3:return None
        lift=float(get_current_joint_positions()[3])
        if lift>=.20-.008:return None
        if not guidance25_raise_retained_carriage(fixture_arm,min(.20,lift+.06)):return None
    return None
