"""Let an actual closed-hand fixture constraint settle through normal physics."""
import math
import numpy as np
from release_clearance_and_sampling import snapshot


def hold_and_recheck(policy,name,obj,target):
    hold=getattr(policy,'receiver_door_hold',None)
    if not hold or hold['object']!=target:return False
    arm=hold['arm'];dt=float(policy.backend.env.step_dt)
    window=max(2,math.ceil(1./dt)+1);maximum=max(window,math.ceil(8./dt))
    history=[];evidence=[];stable=False;reason='original native or stability gate never passed'
    for step in range(1,maximum+1):
        if not policy.contact_on(arm,target,require_closed=True):
            reason='actual fixture contact lost';break
        if any(policy.contact_on(a,obj)for a in(0,1)):
            reason='payload finger contact returned';break
        policy.backend._settle_robot(1)
        row=snapshot(policy,obj,target);history.append(row)
        if step<=60 or step%15==0:evidence.append(row)
        recent=history[-window:]
        if len(recent)<window:continue
        positions=np.asarray([x['com_pose_world_xyz_wxyz'][:3]for x in recent])
        speeds=np.asarray([np.linalg.norm(x['native_com_velocity_world'][:3])for x in recent])
        raw_speeds=np.asarray([np.linalg.norm(x['raw_physx_velocity_world'][:3])for x in recent])
        spread=float(np.max(np.linalg.norm(positions-positions.mean(0),axis=1)))
        if (float(speeds.max())<=.1 and float(raw_speeds.max())<=.1 and spread<=.003 and policy.done(name)
                and policy.contact_on(arm,target,require_closed=True)
                and not any(policy.contact_on(a,obj)for a in(0,1))):
            stable=True;reason='original native placement plus measured one-second stability';break
    policy.event('closed_drawer_physical_hold_audit',object=obj,target=target,arm=arm,
        normal_hold_steps=len(history),physics_step_dt_s=dt,stable=stable,reason=reason,
        samples=evidence,original_native_placement=policy.done(name),
        original_full_task_success=bool(policy.status()[1]),
        actual_fixture_contact_now=policy.contact_on(arm,target,require_closed=True),
        original_predicates_unchanged=True,
        scope='Ordinary handle grip and normal physics hold. Any success is conditional on a real remaining fixture grasp; no velocity/pose/cache/native-state writes.')
    return stable
