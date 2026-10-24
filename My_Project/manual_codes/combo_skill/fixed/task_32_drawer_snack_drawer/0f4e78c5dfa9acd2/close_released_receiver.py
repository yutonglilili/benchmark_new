"""Finish normal drawer motion after a released, geometrically contained cup."""
import numpy as np
from scipy.spatial.transform import Rotation


def inside_geometry(payload,receiver):
    w,x,y,z=receiver['quaternion_wxyz'];inverse=Rotation.from_quat([x,y,z,w]).inv()
    centre=np.asarray(receiver['position'])
    local=inverse.apply(np.asarray(payload['corners'])-centre)
    bounds=inverse.apply(np.asarray(receiver['corners'])-centre)
    lo,hi=local.min(0),local.max(0);tlo,thi=bounds.min(0),bounds.max(0)
    return bool(np.all(lo[:2]>=tlo[:2]-.01)and np.all(hi[:2]<=thi[:2]+.01)
        and lo[2]>=tlo[2]-.01 and hi[2]<=thi[2]+.01)


def close_and_recheck(policy,name,obj,target):
    held=policy.held.get(obj)
    if not held or not held.get('release_attempted'):return False
    if any(policy.contact_on(a,obj)for a in(0,1)):return False
    if not inside_geometry(policy.geometry(obj),policy.geometry(target)):return False
    attempted=getattr(policy,'_released_receiver_close_attempts',set())
    if obj in attempted:return False
    closing=next((n for n,s in policy.task.STAGES.items()if s['kind']=='close'and s['object']==target),None)
    if closing is None:return False
    attempted.add(obj);policy._released_receiver_close_attempts=attempted
    # Internal bookkeeping follows the observed physical release. This never
    # marks the original placement milestone or fabricates zero velocity.
    policy.held.pop(obj)
    policy.event('released_cup_before_receiver_close',object=obj,target=target,
        physical_geometry_inside=True,actual_finger_contacts=False,
        original_native_placement_before=policy.done(name),
        native_placement_milestone_not_forced=True,ghost_payload_bookkeeping_removed=True,
        scope='Try the remaining ordinary target drawer motion to change physical contact, then re-evaluate the unmodified native placement. Geometry alone is never success.')
    policy._hold_released_target_drawer=True
    try:
        closed=policy.joint_stage(closing,policy.task.STAGES[closing])
    finally:
        policy._hold_released_target_drawer=False
    hold=getattr(policy,'receiver_door_hold',None)
    if hold and hold['object']==target and policy.contact_on(hold['arm'],target,require_closed=True):
        from fixture_hold_recheck import hold_and_recheck
        return hold_and_recheck(policy,name,obj,target)
    policy.backend._settle_robot(60)
    native=policy.done(name)
    policy.event('released_cup_after_receiver_close',object=obj,target=target,
        original_close_stage_result=bool(closed),original_live_placement=bool(native),
        original_full_task_success=bool(policy.status()[1]),geometry=policy.geometry(obj),
        original_predicates_unchanged=True)
    return bool(native)
