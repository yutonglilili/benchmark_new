def guidance_arc_base_move(goal):
    """Use the shared public endpoint tolerances for retained-hinge steps."""
    goal=np.asarray(goal,dtype=float)
    if goal.shape!=(3,)or not np.isfinite(goal).all():
        return dict(success=False,failure_code='INVALID_ARC_BASE_GOAL')
    base,_,yaw=get_robot_position()
    delta=goal[:2]-np.asarray(base,dtype=float)[:2]
    c,s=math.cos(yaw),math.sin(yaw)
    angle=math.atan2(math.sin(float(goal[2])-yaw),math.cos(float(goal[2])-yaw))
    if np.linalg.norm(delta)>1. or abs(angle)>math.radians(45):
        return dict(success=False,failure_code='ARC_BASE_STEP_OUT_OF_RANGE')
    # This tightens arrival only. The public planner still decides whether
    # motion is safe/reachable; its failure and contact-loss results propagate.
    # Serial chassis/arm commands do not promise a continuous gripper arc.
    return navigate_relative(forward_m=float(c*delta[0]+s*delta[1]),
        lateral_m=float(-s*delta[0]+c*delta[1]),delta_yaw=angle,
        final_xy_tolerance=.002,final_yaw_tolerance=math.radians(.25))
