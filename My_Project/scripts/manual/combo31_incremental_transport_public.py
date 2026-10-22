def guidance31_vertical_carry(held):
    if not GUIDANCE31_PREVIOUS_CARRY(held):return False
    if held.get('index')!='public_side_edge':return True
    arm=held['arm']
    if not check_object_in_hand(arm=arm)or check_object_in_hand(arm=1-arm):return False
    position,qxy=get_current_eef_pose(arm=arm)
    position=np.asarray(position,dtype=float)
    current=Rotation.from_quat(qxy)
    closing=current.apply([0.,1.,0.]);closing[2]=0.
    length=float(np.linalg.norm(closing))
    if length<.7:return False
    closing/=length
    up=np.array([0.,0.,1.])
    desired=Rotation.from_matrix(np.column_stack([up,closing,np.cross(up,closing)]))
    delta=current.inv()*desired
    if delta.magnitude()<=math.radians(7.):return True
    # The near-end pinch leaves a long package projecting beyond the hand.
    # Turn that projection upward after withdrawing/folding clear of the
    # source. The public planner may coordinate lift; do not force joint IK
    # after its failure on this large orientation change.
    # Bound each wrist change instead of asking for a 45-degree coupled
    # rotation in one plan while retaining a near-edge pinch.
    steps=max(1,int(math.ceil(delta.magnitude()/math.radians(30.))))
    for step in range(1,steps+1):
        fraction=step/steps
        if not check_object_in_hand(arm=arm):return False
        target_q=(current*Rotation.from_rotvec(fraction*delta.as_rotvec())).as_quat()
        before,before_q=get_current_eef_pose(arm=arm)
        moved=move_hand((position,target_q),arm=arm,allow_lift=True)
        if not moved:
            actual,actual_q=get_current_eef_pose(arm=arm)
            position_error=float(np.linalg.norm(np.asarray(actual)-position))
            remaining=(Rotation.from_quat(actual_q).inv()*Rotation.from_quat(target_q)).magnitude()
            changed=(Rotation.from_quat(before_q).inv()*Rotation.from_quat(actual_q)).magnitude()
            # One new public plan may finish a measured partial rotation.
            # Never force joint IK, retry stationary planning failures, or
            # continue after losing the held object.
            if (not check_object_in_hand(arm=arm) or position_error>.04
                    or remaining>math.radians(10.) or changed<math.radians(2.)):
                return False
            if not move_hand((position,target_q),arm=arm,allow_lift=True):return False
        actual,actual_q=get_current_eef_pose(arm=arm)
        if (not check_object_in_hand(arm=arm)
                or np.linalg.norm(np.asarray(actual)-position)>.02
                or (Rotation.from_quat(actual_q).inv()*Rotation.from_quat(target_q)).magnitude()>math.radians(7.)):
            return False
    base,_,yaw=get_robot_position();actual,actual_q=get_current_eef_pose(arm=arm)
    offset=np.asarray(actual)-np.asarray(base);c,s=math.cos(yaw),math.sin(yaw)
    globals().setdefault('GUIDANCE_CARRY_LAST',{})[arm]=dict(
        xy=np.array([c*offset[0]+s*offset[1],-s*offset[0]+c*offset[1]]),
        z=float(actual[2]),q_base=(Rotation.from_rotvec([0.,0.,-yaw])
                                  *Rotation.from_quat(actual_q)).as_quat())
    return True
