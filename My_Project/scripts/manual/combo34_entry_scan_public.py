def combo34_scan_room_entry(room,names):
    """Inspect two nearby empty-hand headings before a distant observation stop."""
    if check_object_in_hand(arm=0)or check_object_in_hand(arm=1):return False
    initial,_,initial_yaw=get_robot_position();initial=np.asarray(initial,dtype=float)
    for index,offset in enumerate((math.pi/6,-math.pi/6)):
        _,_,yaw=get_robot_position()
        turn=math.atan2(math.sin(initial_yaw+offset-yaw),math.cos(initial_yaw+offset-yaw))
        moved=navigate_relative(delta_yaw=turn)
        if not moved.get('success'):return False
        actual,_,_=get_robot_position()
        if np.linalg.norm(np.asarray(actual,dtype=float)[:2]-initial[:2])>.02:return False
        save_current_observation('combo34_room_entry_heading_scan_'+room+'_'+str(index))
        if any(combo_query(name)is not None for name in names):return True
    return False
