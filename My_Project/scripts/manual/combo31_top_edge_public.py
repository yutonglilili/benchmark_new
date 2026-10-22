def guidance31_top_pose(position,qxy,arm):
    guidance_public_waypoint((position,qxy),arm=arm,allow_lift=False)
    actual,actual_q=get_current_eef_pose(arm=arm)
    return bool(np.linalg.norm(np.asarray(actual)-position)<=.015
        and (Rotation.from_quat(actual_q).inv()*Rotation.from_quat(qxy)).magnitude()<=math.radians(7))


def guidance31_top_clear(pre,qxy,arm):
    current,current_q=get_current_eef_pose(arm=arm)
    raised=np.asarray(current,dtype=float).copy();raised[2]=max(float(raised[2]),float(pre[2]))
    if np.linalg.norm(raised-current)>.008 and not guidance31_top_pose(raised,current_q,arm):return False
    if not guidance31_top_pose(pre,qxy,arm):return False
    return bool(home(arm))


def guidance31_top_edge_grasp(arm):
    """Use arm extraction back to a reached stage; no artificial lift reserve."""
    if check_object_in_hand(arm=0)or check_object_in_hand(arm=1):return None
    if abs(float(get_current_joint_positions()[3])-.44)>.008:
        if move_lift(.44)is False:return None
    def staged_pre_path(pre,qxy,candidate_arm):
        start,start_q=get_current_eef_pose(arm=candidate_arm)
        start=np.asarray(start,dtype=float)
        height=max(float(start[2]),float(pre[2]))
        initial=Rotation.from_quat(start_q)
        turn=(Rotation.from_quat(qxy)*initial.inv()).as_rotvec()
        raised=start.copy();raised[2]=height
        path=[]
        if np.linalg.norm(raised-start)>.008:path.append((raised,np.asarray(start_q)))
        # Stay above the package without adding wrist height under its roof.
        # The higher stage avoided the box but met the overhead cabinet.
        for fraction in(.25,.5,.75,1.):
            point=raised+fraction*(pre-raised)
            orientation=(Rotation.from_rotvec(fraction*turn)*initial).as_quat()
            path.append((point,orientation))
        try:
            for point,orientation in path:
                if solve_ik(point,to_wxyz(orientation),arm=candidate_arm,include_lift=False)is None:return None
        except (ValueError,RuntimeError,TimeoutError):return None
        return path
    for candidate_arm in(arm,1-arm):
        for tilt in(45.,60.,75.):
            for polarity in(1.,-1.):
                if check_object_in_hand(arm=0)or check_object_in_hand(arm=1):return None
                source=combo_query('biscuit box')
                if source is None:return None
                points=np.asarray(source['points'],dtype=float)
                if (points.ndim!=2 or points.shape[1]!=3 or len(points)<12
                        or not np.isfinite(points).all()):return None
                low_z,top=np.percentile(points[:,2],[5,95])
                if not .06<=top-low_z<=.30:return None
                _,axes=np.linalg.eigh(np.cov(points[:,:2].T))
                closing=polarity*np.r_[axes[:,0],0.]
                along=np.r_[axes[:,1],0.]
                thin=np.percentile(points@closing,[5,95])
                width=np.percentile(points@along,[5,95])
                if not .015<=thin[1]-thin[0]<=.06 or width[1]-width[0]<.06:return None
                base=np.asarray(get_robot_position()[0],dtype=float)
                forward=normalize_xy(source['position'][:2]-base[:2])
                horizontal=forward-float(forward@closing)*closing
                if np.linalg.norm(horizontal)<.1:continue
                horizontal=horizontal/np.linalg.norm(horizontal)
                approach=math.cos(math.radians(tilt))*horizontal+np.array([0.,0.,-math.sin(math.radians(tilt))])
                frame=np.column_stack([approach,closing,np.cross(approach,closing)])
                q=to_wxyz(Rotation.from_matrix(frame).as_quat())
                grasp=(float(np.mean(thin))*closing+float(np.mean(width))*along)
                grasp[2]=float(top)-.012
                pre=grasp.copy();pre[2]=float(top)+.025
                try:
                    solve_ik(pre,q,arm=candidate_arm,include_lift=False)
                    solve_ik(grasp,q,arm=candidate_arm,include_lift=False)
                    solve_ik(pre-.12*forward,q,arm=candidate_arm,include_lift=False)
                except (ValueError,RuntimeError,TimeoutError):continue
                qxy=to_xyzw(q);held=None
                path=staged_pre_path(pre,qxy,candidate_arm)
                if path is None:continue
                pre_reached=False
                try:
                    if open_gripper(arm=candidate_arm)is False:continue
                    staged=True
                    for point,orientation in path:
                        if not guidance31_top_pose(point,orientation,candidate_arm):
                            staged=False;break
                    if not staged:continue
                    pre_reached=True
                    if not guidance31_top_pose(grasp,qxy,candidate_arm):
                        # A successful native Cartesian request can finish
                        #25mm above contact. Complete only a small downward
                        # residual from that measured endpoint, never a blind
                        # second full approach or a tolerance-only acceptance.
                        current,current_q=get_current_eef_pose(arm=candidate_arm)
                        residual=grasp-np.asarray(current,dtype=float)
                        angle=(Rotation.from_quat(current_q).inv()*Rotation.from_quat(qxy)).magnitude()
                        if (np.linalg.norm(residual[:2])>.01 or not -.03<=residual[2]<=0.
                                or np.linalg.norm(residual)>.032 or angle>math.radians(7.)):continue
                        try:
                            try_move_to(grasp,to_wxyz(qxy),arm=candidate_arm,
                                include_lift=False,max_steps=60,settle_steps=3)
                        except (ValueError,RuntimeError,TimeoutError):continue
                        actual,actual_q=get_current_eef_pose(arm=candidate_arm)
                        if (np.linalg.norm(np.asarray(actual)-grasp)>.015
                                or (Rotation.from_quat(actual_q).inv()*Rotation.from_quat(qxy)).magnitude()>math.radians(7.)):continue
                    if close_gripper(arm=candidate_arm)is False:continue
                    if not check_object_in_hand(arm=candidate_arm)or not combo_biscuit_pinch_ready(candidate_arm):continue
                    contact,contact_q=get_current_eef_pose(arm=candidate_arm)
                    held=dict(arm=candidate_arm,index='public_top_edge',lift_done=False,
                        grasp=(np.asarray(contact,dtype=float),to_wxyz(contact_q)),source_geometry=source,preserve_pinch=True)
                    # Lift a short distance, then leave the overhead cabinet
                    # horizontally before any higher carrying fold.
                    raised=guidance31_top_pose(pre,qxy,candidate_arm)
                    if not check_object_in_hand(arm=candidate_arm):held=None;continue
                    actual,_=get_current_eef_pose(arm=candidate_arm)
                    if not raised or float(actual[2])-float(contact[2])<.03:
                        raise RuntimeError('Biscuit short extraction lift was not reached')
                    withdrawn=np.asarray(actual,dtype=float)-.12*forward
                    if not guidance31_top_pose(withdrawn,qxy,candidate_arm):
                        raise RuntimeError('Biscuit horizontal withdrawal was not reached')
                    if not check_object_in_hand(arm=candidate_arm):held=None;continue
                    held.update(lift_done=True,source_withdrawn=True)
                    save_current_observation('combo31_top_edge_lift_and_front_clearance')
                    return held
                finally:
                    if held is None:
                        open_gripper(arm=candidate_arm)
                        if not pre_reached:
                            raise RuntimeError('Biscuit staging deviated; stop before retrying across package')
                        if not guidance31_top_clear(pre,qxy,candidate_arm):
                            raise RuntimeError('No checked clear withdrawal after biscuit top-edge attempt')
    return None


combo_biscuit_side_grasp=guidance31_top_edge_grasp
