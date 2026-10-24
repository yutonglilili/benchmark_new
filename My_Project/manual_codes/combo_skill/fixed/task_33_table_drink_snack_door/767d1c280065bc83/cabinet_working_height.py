"""Lower a parked held object before the free arm acquires a cabinet door."""
import math
import numpy as np
from live_geometry import live_triangles


def actual_mesh_bottom(policy,obj):
    # Explicit task body path plus current measured rigid pose. The active
    # single-skill adapter can map unknown payload phrases to its door.
    _,triangles=live_triangles(policy.task.MOVABLE[obj],policy.geometry(obj))
    if not len(triangles):raise RuntimeError('No authored payload mesh: '+obj)
    return float(np.min(triangles[:,:,2]))


def lower(policy,door,target,height=.34):
    if not policy.held or getattr(policy,'receiver_door_hold',None):return False
    initial=float(policy.tools['get_current_joint_positions']()[3]);wanted=min(initial,float(height))
    floor=float(policy.geometry(target)['corners'][:,2].min())
    for obj in policy.held:
        if not policy.payload_contact(obj):return False
        bottom=actual_mesh_bottom(policy,obj)
        wanted=max(wanted,initial+floor+.04-bottom)
    if wanted>initial+.001:
        policy.event('cabinet_working_height_rejected',reason='parked_payload_already_below_floor_reserve');return False
    wanted=min(initial,wanted)
    if initial-wanted>.005:
        for arm in (0,1):
            if arm not in policy.payload_arms() and policy.contact_on(arm,door,require_closed=True):
                policy.event('cabinet_working_height_rejected',reason='free_arm_still_holds_door');return False
    count=max(1,math.ceil((initial-wanted)/.025))
    for step in range(1,count+1):
        if not all(policy.payload_contact(obj)for obj in policy.held):return False
        requested=initial+(wanted-initial)*step/count
        public=bool(policy.tools['move_lift'](float(requested)))
        actual=float(policy.tools['get_current_joint_positions']()[3]);contact=all(policy.payload_contact(obj)for obj in policy.held)
        clearances={obj:actual_mesh_bottom(policy,obj)-floor for obj in policy.held}
        policy.event('cabinet_working_height_step',step=step,segments=count,requested_lift_m=requested,actual_lift_m=actual,
            public_tool_reached=public,payload_contact_after=contact,actual_mesh_floor_clearances_m=clearances,
            original_receiver_native_floor_z=floor,free_arm_has_not_acquired_door=True)
        if not contact or abs(actual-requested)>.010 or min(clearances.values())<.025:return False
    return True
