GUIDANCE29_SEGMENT_ARC=guidance_body_arc_open


def guidance29_regrasped_open(object_name,degrees,arm,observed=None):
    """Regrasp short arcs; verify cumulative opening from fresh leaf normals."""
    if object_name!='microwave door'or float(degrees)<=22.:
        return GUIDANCE29_SEGMENT_ARC(object_name,degrees,arm,observed)
    if check_object_in_hand(arm=0)or check_object_in_hand(arm=1):return False
    scene=observed if observed is not None else guidance29_prepare_view()
    if scene is None:return False
    def leaf_normal(current):
        base,_,_=get_robot_position()
        panel,handle=current
        forward,_=panel_frame(panel['points'],np.median(handle['points'],axis=0),np.asarray(base)[:2])
        normal=np.asarray(forward,dtype=float)[:2]
        norm=float(np.linalg.norm(normal))
        if normal.shape!=(2,)or not np.isfinite(normal).all()or norm<.9:return None
        return normal/norm
    initial=leaf_normal(scene)
    if initial is None:return False
    goal=math.radians(min(80.,float(degrees)));progress=0.
    # Allow a sixth short arc if the leaf relaxes after release. Stop as
    # soon as the fresh measured opening reaches the requested clearance.
    for attempt in range(6):
        if progress>=goal-math.radians(5.):return True
        requested=min(20.,math.degrees(goal-progress))
        view_lift=float(get_current_joint_positions()[3])
        if not math.isfinite(view_lift)or not -.005<=view_lift<=.465:return False
        view_lift=float(np.clip(view_lift,0.,.46))
        globals()['COMBO_LAST_FIXTURE_ARM']=None
        # Return status is not accumulated as angle. The new frame below
        # determines whether even a partially completed arc made progress.
        GUIDANCE29_SEGMENT_ARC(object_name,requested,arm,scene)
        selected=globals().get('COMBO_LAST_FIXTURE_ARM')
        if selected not in(0,1)or check_object_in_hand(arm=1-selected):return False
        if open_gripper(arm=selected)is False:return False
        current,qxy=get_current_eef_pose(arm=selected)
        outward=Rotation.from_quat(qxy).apply([1.,0.,0.])
        # A straight8cm withdrawal can enter the torso workspace. Both hands
        # are now empty: raise first, then take a shorter step off the bar,
        # permitting the public planner to use the shared lift as needed.
        raised=np.asarray(current,dtype=float)+np.array([0.,0.,.04])
        for escape in(raised,raised-.04*outward):
            guidance_public_waypoint((escape,qxy),arm=selected,allow_lift=True)
            actual,actual_q=get_current_eef_pose(arm=selected)
            if (np.linalg.norm(np.asarray(actual)-escape)>.02
                    or (Rotation.from_quat(actual_q).inv()*Rotation.from_quat(qxy)).magnitude()>math.radians(7.)):return False
        if not home(selected):return False
        # Empty-hand contact/escape planning may change the shared lift. The
        # next camera view must start at its previously usable height, rather
        # than inheriting the low handle-contact posture under the counter.
        if check_object_in_hand(arm=0)or check_object_in_hand(arm=1):return False
        if abs(float(get_current_joint_positions()[3])-view_lift)>.015:
            if move_lift(view_lift)is False:return False
        fresh=guidance29_prepare_view()
        if fresh is None:return False
        normal=leaf_normal(fresh)
        if normal is None:return False
        if float(normal@initial)<0:normal=-normal
        measured=abs(math.atan2(float(initial[0]*normal[1]-initial[1]*normal[0]),float(initial@normal)))
        # A radically larger observed turn is a changed/mixed surface, not
        # a certificate that a short commanded arc opened the leaf further.
        if measured>progress+math.radians(requested+10.):return False
        if measured<progress+math.radians(5.):return False
        progress=measured;scene=fresh
        _log('Fresh public microwave leaf opening='+str(round(math.degrees(progress),1)))
        save_current_observation('combo29_regrasp_verified_'+str(attempt))
    return bool(progress>=goal-math.radians(5.))


guidance_body_arc_open=guidance29_regrasped_open
