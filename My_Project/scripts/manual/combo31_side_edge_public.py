def guidance31_side_edge_plan(source,base):
    points=np.asarray(source['points'],dtype=float)
    if points.ndim!=2 or points.shape[1]!=3 or len(points)<12 or not np.isfinite(points).all():return None
    _,axes=np.linalg.eigh(np.cov(points[:,:2].T))
    approach=np.r_[axes[:,1],0.]
    if float(approach[:2]@(np.asarray(source['position'])[:2]-np.asarray(base)[:2]))<0:approach=-approach
    closing=np.cross([0.,0.,1.],approach)
    along=np.percentile(points@approach,[5,95]);thin=np.percentile(points@closing,[5,95])
    if along[1]-along[0]<.08 or not .015<=thin[1]-thin[0]<=.06:return None
    # Pinch25mm inside the near edge. At the middle of a broad package,
    # the palm enters the solid box before its finger pads reach contact.
    grasp=(along[0]+.025)*approach+float(np.mean(thin))*closing
    # A top-heavy view biases the pixel median upward. Use the observed
    # vertical bounds for a body pinch below that dense top surface.
    grasp[2]=float(np.mean(np.percentile(points[:,2],[5,95])))
    qxy=Rotation.from_matrix(np.column_stack([approach,closing,np.cross(approach,closing)])).as_quat()
    return grasp-.08*approach,grasp,qxy,approach


def guidance31_side_edge_grasp(arm):
    if check_object_in_hand(arm=0)or check_object_in_hand(arm=1):return None
    if abs(float(get_current_joint_positions()[3])-.34)>.008:
        if move_lift(.34)is False:return None
    attempted=False
    def checked(point,qxy,candidate):
        if guidance31_top_pose(point,qxy,candidate):return True
        actual,actual_q=get_current_eef_pose(arm=candidate)
        if (np.linalg.norm(np.asarray(actual)-point)>.03
                or (Rotation.from_quat(actual_q).inv()*Rotation.from_quat(qxy)).magnitude()>math.radians(7.)):return False
        try_move_to(point,to_wxyz(qxy),arm=candidate,include_lift=False,max_steps=60,settle_steps=3)
        actual,actual_q=get_current_eef_pose(arm=candidate)
        return bool(np.linalg.norm(np.asarray(actual)-point)<=.015
            and (Rotation.from_quat(actual_q).inv()*Rotation.from_quat(qxy)).magnitude()<=math.radians(7.))
    for candidate in(arm,1-arm):
        source=combo_query('biscuit box')
        if source is None:return None
        plan=guidance31_side_edge_plan(source,get_robot_position()[0])
        if plan is None:return None
        pre,grasp,qxy,approach=plan
        raised=grasp+np.array([0.,0.,.04]);withdrawn=raised-.12*approach
        try:
            for point in(pre,grasp,raised,withdrawn):
                if solve_ik(point,to_wxyz(qxy),arm=candidate,include_lift=False)is None:
                    raise ValueError('No public IK solution for side-edge endpoint')
        except (ValueError,RuntimeError,TimeoutError):continue
        held=None;attempted=True
        try:
            if open_gripper(arm=candidate)is False:continue
            if not checked(pre,qxy,candidate)or not checked(grasp,qxy,candidate):continue
            if close_gripper(arm=candidate)is False or not check_object_in_hand(arm=candidate):continue
            joints=np.asarray(get_current_joint_positions(),dtype=float)
            if joints.shape!=(20,)or not np.isfinite(joints).all():continue
            fingers=joints[16+2*candidate:18+2*candidate]
            if not(np.all(fingers>.002)and np.all(fingers<.043)):continue
            contact,contact_q=get_current_eef_pose(arm=candidate)
            held=dict(arm=candidate,index='public_side_edge',grasp=(np.asarray(contact),to_wxyz(contact_q)),source_geometry=source,preserve_pinch=True,lift_done=False)
            for distance in(.02,.04):
                point=np.asarray(contact)+np.array([0.,0.,distance])
                if not checked(point,contact_q,candidate)or not check_object_in_hand(arm=candidate):
                    raise RuntimeError('Side-edge package lift did not retain a checked pinch')
            actual,actual_q=get_current_eef_pose(arm=candidate)
            if not checked(np.asarray(actual)-.12*approach,actual_q,candidate)or not check_object_in_hand(arm=candidate):
                raise RuntimeError('Side-edge package withdrawal was not reached with contact')
            held.update(lift_done=True,source_withdrawn=True)
            save_current_observation('combo31_side_edge_lift_and_clearance')
            return held
        finally:
            if held is None:
                open_gripper(arm=candidate)
                current,current_q=get_current_eef_pose(arm=candidate)
                if not checked(np.asarray(current)-.08*approach,current_q,candidate)or not home(candidate):
                    raise RuntimeError('No checked exit after side-edge package attempt')
    if attempted:raise RuntimeError('No retained side-edge pinch; stop before generic retries')
    return None


combo_biscuit_side_grasp=guidance31_side_edge_grasp
