def guidance25_extract_with_other_hand(fixture_arm):
    arm=1-fixture_arm
    if not check_object_in_hand(arm=fixture_arm)or check_object_in_hand(arm=arm):return None
    # Observe now, while the drawer remains fully pulled. Do not navigate,
    # restore lift or run the old source approach with a hand on its handle.
    if not guidance25_raise_retained_carriage(fixture_arm,.40):return None
    source=guidance25_visible_apple_retaining_drawer(fixture_arm)
    fixture=geometry_of('drawer on the dining table')
    if source is None or fixture is None:return None
    points=np.asarray(source['points'],dtype=float);rim=np.asarray(fixture['points'],dtype=float)
    if any(p.ndim!=2 or p.shape[1]!=3 or len(p)<4 or not np.isfinite(p).all()for p in(points,rim)):return None
    if np.max(np.ptp(points,axis=0))>.12:return None
    grasp=np.asarray(source['position'],dtype=float)
    base=np.asarray(get_robot_position()[0],dtype=float)
    forward=normalize_xy(grasp[:2]-base[:2])
    # Lean the wrist outward while descending from above, leaving room
    # for the finger backs at the drawer roof edge. After grasping, lift
    # vertically clear before retracting; the fixture hand stays attached.
    approach=math.cos(math.radians(60.0))*forward+np.array([0.,0.,-math.sin(math.radians(60.0))])
    closing=np.array([-forward[1],forward[0],0.])
    qxy=Rotation.from_matrix(np.column_stack([approach,closing,np.cross(approach,closing)])).as_quat()
    radius=max(.03,.5*float(np.max(np.ptp(points,axis=0))))
    clearance=max(float(np.percentile(rim[:,2],95))+radius+.06,float(grasp[2])+.14)
    pre=grasp.copy();pre[2]=clearance
    if open_gripper(arm=arm)is False:return None
    if not guidance25_checked_empty_hand(pre,qxy,arm,fixture_arm):return None
    # The commanded approach stays vertical; a midpoint keeps the descending
    # wrist aligned before the final contact goal, without moving the lift.
    middle=(pre+grasp)/2.
    if not guidance25_checked_empty_hand(middle,qxy,arm,fixture_arm):return None
    if not guidance25_checked_empty_hand(grasp,qxy,arm,fixture_arm):return None
    if close_gripper(arm=arm)is False:return None
    if not check_object_in_hand(arm=arm)or not check_object_in_hand(arm=fixture_arm):return None
    actual,actual_q=get_current_eef_pose(arm=arm)
    held=dict(arm=arm,index='public_dual_hand_top_down',
        grasp=(np.asarray(actual,dtype=float),to_wxyz(actual_q)),
        source_geometry=source,lift_done=False,drawer_withdrawn=False)
    start=np.asarray(actual,dtype=float).copy()
    segments=max(1,int(math.ceil(max(0.,float(clearance-start[2]))/.03)))
    for index in range(1,segments+1):
        raised=start.copy();raised[2]=start[2]+(clearance-start[2])*index/segments
        if not guidance_checked_hand(raised,actual_q,arm):return None
        if not check_object_in_hand(arm=fixture_arm):return None
        if index in(1,segments):save_current_observation('combo25_incremental_extraction_'+str(index))
    held.update(lift_done=True,drawer_withdrawn=True)
    save_current_observation('combo25_apple_clear_before_drawer_release')
    return held
