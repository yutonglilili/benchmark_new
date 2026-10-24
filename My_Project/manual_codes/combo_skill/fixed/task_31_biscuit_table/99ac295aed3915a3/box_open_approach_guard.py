"""Measured approach guard, not a task-success predicate."""
import numpy as np


def obstruction(snapshot,reference,current):
    opening=min(float(x)for x in snapshot['finger_joint_positions_rad'])
    displacement=None if reference is None else float(np.linalg.norm(np.asarray(current)-np.asarray(reference)))
    blocked=bool(snapshot['gripper_closed_command'] or opening<.038
        or(displacement is not None and displacement>.004))
    return blocked,dict(actual_minimum_finger_opening_m=opening,
        payload_displacement_since_candidate_m=displacement,
        planner_fallback_blocked=blocked,original_native_predicate_unchanged=True)


def pose_blocked(goal,poses):
    import math
    return any(np.linalg.norm(np.asarray(goal[:2])-np.asarray(old[:2]))<.08
        and abs(math.atan2(math.sin(goal[2]-old[2]),math.cos(goal[2]-old[2])))<.15
        for old in poses)
