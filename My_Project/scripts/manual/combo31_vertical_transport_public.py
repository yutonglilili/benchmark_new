"""Public package posture and transport-failure handling for task31."""
GUIDANCE31_PREVIOUS_CARRY=guidance_carry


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
    for fraction in(.5,1.):
        if not check_object_in_hand(arm=arm):return False
        target_q=(current*Rotation.from_rotvec(fraction*delta.as_rotvec())).as_quat()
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


def enter_room(room,observe=False):
    context=get_room_context()
    if context.get('current_room')==room:return True
    names=sorted(n for n in context.get('destinations_world_xyyaw',{}).get(room,{})
                 if n.startswith('observation'))if observe else []
    destination=room+'.'+(names[0]if names else'transfer')
    for attempt in range(2):
        route=get_room_navigation_route(destination)
        if not route.get('success'):return False
        result=navigate_to_pose(route)
        if result.get('requested_goal_reached'):return True
        if result.get('failure_code')=='PAYLOAD_CONTACT_LOST':
            save_current_observation('combo31_transport_contact_lost')
            return False
    return False


guidance_carry=guidance31_vertical_carry
combo_compact_carry=guidance31_vertical_carry
combo_compact_carry_arm_only=guidance31_vertical_carry
