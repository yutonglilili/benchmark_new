GUIDANCE26_PREVIOUS_BROWN_SWING=_validated_brown_swing_door


def guidance26_brown_arc(object_name,degrees,arm=0,segments=8,direction=1.,observed=None):
    """Use retained arm/base arc control after the original public observer."""
    if object_name!='brown cabinet door'or direction<=0:
        return GUIDANCE26_PREVIOUS_BROWN_SWING(object_name,degrees,arm=arm,
            segments=segments,direction=direction,observed=observed)
    if check_object_in_hand(arm=0)or check_object_in_hand(arm=1):return False
    scene=observed if observed is not None else _validated_brown_observe_door(object_name)
    if scene is None:return False
    tcp,_=get_current_eef_pose(arm=arm)
    lift=float(get_current_joint_positions()[3])
    desired=float(np.clip(lift+float(np.median(scene[1]['points'][:,2]))-float(tcp[2]),.05,.46))
    if abs(desired-lift)>.015:
        if move_lift(desired)is False:return False
        scene=_validated_brown_observe_door(object_name)
        if scene is None:return False
    return guidance_body_arc_open(object_name,80.,arm,scene)


_validated_brown_swing_door=guidance26_brown_arc
