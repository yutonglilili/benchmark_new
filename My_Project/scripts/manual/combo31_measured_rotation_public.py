def guidance31_vertical_carry(held):
    if not GUIDANCE31_PREVIOUS_CARRY(held):return False
    if held.get('index')!='public_side_edge':return True
    arm=held['arm']
    if not check_object_in_hand(arm=arm) or check_object_in_hand(arm=1-arm):return False
    position,qxy=get_current_eef_pose(arm=arm)
    position=np.asarray(position,dtype=float);initial_position=position.copy()
    current=Rotation.from_quat(qxy)
    closing=current.apply([0.,1.,0.]);closing[2]=0.
    length=float(np.linalg.norm(closing))
    if length<.7:return False
    closing/=length;up=np.array([0.,0.,1.])
    desired=Rotation.from_matrix(np.column_stack([up,closing,np.cross(up,closing)]))
    delta=current.inv()*desired
    steps=0 if delta.magnitude()<=math.radians(7.) else max(1,int(math.ceil(delta.magnitude()/math.radians(30.))))
    def measure(target_q):
        actual,actual_q=get_current_eef_pose(arm=arm)
        actual=np.asarray(actual,dtype=float)
        error=float(np.linalg.norm(actual-position))
        angle=(Rotation.from_quat(actual_q).inv()*Rotation.from_quat(target_q)).magnitude()
        retained=bool(check_object_in_hand(arm=arm))
        bounded=bool(np.linalg.norm(actual-initial_position)<=.04)
        return actual,actual_q,error,angle,retained,bounded
    for step in range(1,steps+1):
        if not check_object_in_hand(arm=arm):return False
        target_q=(current*Rotation.from_rotvec((step/steps)*delta.as_rotvec())).as_quat()
        before,before_q=get_current_eef_pose(arm=arm)
        move_hand((position,target_q),arm=arm,allow_lift=True)
        actual,actual_q,error,angle,retained,bounded=measure(target_q)
        # This is a coarse retained transport posture, not a grasp/release
        # endpoint. Keep useful measured progress rather than repeatedly
        # chasing a25mm offset after the native trajectory flag is False.
        if not(retained and bounded and error<=.035 and angle<=math.radians(7.)):
            changed=(Rotation.from_quat(before_q).inv()*Rotation.from_quat(actual_q)).magnitude()
            if not(retained and bounded and error<=.04 and angle<=math.radians(10.) and changed>=math.radians(2.)):
                return False
            move_hand((position,target_q),arm=arm,allow_lift=True)
            actual,actual_q,error,angle,retained,bounded=measure(target_q)
            if not(retained and bounded and error<=.035 and angle<=math.radians(7.)):return False
        # Re-anchor the next rotation at the achieved pose; total drift
        # remains bounded against the original point across all steps.
        position=actual.copy()
    if not guidance31_compact_transport(arm):return False
    base,_,yaw=get_robot_position();actual,actual_q=get_current_eef_pose(arm=arm)
    offset=np.asarray(actual)-np.asarray(base);c,s=math.cos(yaw),math.sin(yaw)
    globals().setdefault('GUIDANCE_CARRY_LAST',{})[arm]=dict(
        xy=np.array([c*offset[0]+s*offset[1],-s*offset[0]+c*offset[1]]),
        z=float(actual[2]),q_base=(Rotation.from_rotvec([0.,0.,-yaw])
                                  *Rotation.from_quat(actual_q)).as_quat())
    return True
