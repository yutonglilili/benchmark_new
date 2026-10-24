"""Original collision-aware motion for a held cup and retained door hand."""
import math
import numpy as np
from scipy.spatial.transform import Rotation
from fast_planning_ik import FastPlanningKinematics
import tools_common as tc


def endpoint(kin,full,base,base_rotation,current,actual_q,centre,desired,canonical,arm):
    actual=Rotation.from_quat(actual_q)
    orientation=base_rotation*Rotation.from_quat(canonical)
    local_offset=actual.inv().apply(np.asarray(centre)-current)
    point=np.asarray(desired)-orientation.apply(local_offset)
    target=np.eye(4);target[:3,3]=base_rotation.inv().apply(point-base)
    target[:3,:3]=(base_rotation.inv()*orientation).as_matrix()
    start=4+6*arm
    solution=kin.solve(arm,target,full[start:start+6],float(full[3]),
        position_tolerance=.002,orientation_tolerance_degrees=3.)
    return point,orientation.as_quat(),solution


def insert(policy,obj,target,desired):
    from outside_receiver_reconfiguration import insert as bounded_insert
    from original_arm_contacts import observe
    with observe(policy):
        return bounded_insert(policy,obj,target,desired)
