def combo28_pitch_compact_carry(held):
    """Level the retained wrist before a compact above/front transport pose."""
    arm=held['arm']
    if not check_object_in_hand(arm=arm)or check_object_in_hand(arm=1-arm):return False
    if held.get('combo28_pitch_compact_done')and guidance_current_carry_ready(arm):return True
    if not COMBO28_PREVIOUS_CARRY(held):return False
    base,_,yaw=get_robot_position();anchor,qxy=get_current_eef_pose(arm=arm)
    anchor=np.asarray(anchor,dtype=float)
    if anchor.shape!=(3,)or not np.isfinite(np.r_[anchor,yaw]).all():return False
    relative=Rotation.from_rotvec([0.,0.,-yaw])*Rotation.from_quat(qxy)
    roll,pitch,heading=relative.as_euler('xyz')
    steps=max(1,int(math.ceil(abs(float(pitch))/math.radians(20.))))
    if steps>5:return False
    for fraction in np.linspace(1./steps,1.,steps):
        current,_=get_current_eef_pose(arm=arm);current=np.asarray(current,dtype=float)
        desired=(Rotation.from_rotvec([0.,0.,yaw])*Rotation.from_euler('xyz',[roll,pitch*(1-float(fraction)),heading])).as_quat()
        move_hand((current,desired),arm=arm,allow_lift=True)
        actual,actual_q=get_current_eef_pose(arm=arm);actual=np.asarray(actual,dtype=float)
        if (not check_object_in_hand(arm=arm)or not np.isfinite(actual).all()
                or np.linalg.norm(actual-current)>.03 or np.linalg.norm(actual-anchor)>.04
                or(Rotation.from_quat(actual_q).inv()*Rotation.from_quat(desired)).magnitude()>math.radians(7.)):return False
    base,_,yaw=get_robot_position();base=np.asarray(base,dtype=float)
    current,qxy=get_current_eef_pose(arm=arm);current=np.asarray(current,dtype=float)
    if base.shape!=(3,)or current.shape!=(3,)or not np.isfinite(np.r_[base,current,yaw]).all():return False
    c,s=math.cos(yaw),math.sin(yaw);side=.17 if arm==0 else -.17
    target=np.array([base[0]+c*.20-s*side,base[1]+s*.20+c*side,max(float(current[2]),float(base[2])+1.05)])
    if np.linalg.norm(target-current)>.35:return False
    move_hand((target,qxy),arm=arm,allow_lift=True)
    actual,actual_q=get_current_eef_pose(arm=arm);actual=np.asarray(actual,dtype=float)
    if (not check_object_in_hand(arm=arm)or actual.shape!=(3,)or not np.isfinite(actual).all()
            or np.linalg.norm(actual-target)>.02
            or(Rotation.from_quat(actual_q).inv()*Rotation.from_quat(qxy)).magnitude()>math.radians(7.)):return False
    delta=actual-base
    globals().setdefault('GUIDANCE_CARRY_LAST',{})[arm]=dict(
        xy=np.array([c*delta[0]+s*delta[1],-s*delta[0]+c*delta[1]]),z=float(actual[2]),
        q_base=(Rotation.from_rotvec([0.,0.,-yaw])*Rotation.from_quat(actual_q)).as_quat())
    held['combo28_pitch_compact_done']=True
    save_current_observation('combo28_pitch_then_compact_transport')
    return True


COMBO28_PREVIOUS_CARRY=combo_compact_carry
combo_compact_carry=combo28_pitch_compact_carry
combo_compact_carry_arm_only=combo28_pitch_compact_carry
