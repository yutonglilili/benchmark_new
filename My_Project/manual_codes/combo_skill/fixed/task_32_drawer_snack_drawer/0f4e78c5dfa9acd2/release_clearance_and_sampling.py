"""Normal body clearance and same-step COM/actor evidence after real release."""
import math
import numpy as np
from scipy.spatial.transform import Rotation
import tools_common as tc


def near_candidate(point,receiver,limit=.575):
    q=receiver['quaternion_wxyz'];w,x,y,z=q
    yaw=math.atan2(2.*(w*z+x*y),1.-2.*(y*y+z*z))
    rotation=Rotation.from_euler('z',yaw).inv()
    centre=np.asarray(receiver['position']);corners=rotation.apply(receiver['corners']-centre)
    local=rotation.apply(np.r_[point,centre[2]]-centre)[:2]
    gap=np.maximum(corners[:,:2].min(0)-local,local-corners[:,:2].max(0)).clip(0.)
    return bool(np.linalg.norm(gap)<=limit)


def snapshot(policy,obj,target):
    body=policy.backend.env.scene.rigid_objects[obj];data=body.data
    def values(tensor):return tensor.detach().cpu().numpy().tolist()
    actor=values(data.root_pose_w[0]);com=values(data.root_com_pose_w[0])
    velocity=values(policy.world.get_velocity(obj,env_id=0))
    raw=values(body.root_physx_view.get_velocities()[0])
    return dict(sim_step=int(policy.backend._sim_step_count),
        actor_pose_world_xyz_wxyz=actor,com_pose_world_xyz_wxyz=com,
        native_com_velocity_world=velocity,raw_physx_velocity_world=raw,
        target_native_com_velocity_world=values(policy.world.get_velocity(target,env_id=0)),
        asset_timestamp_s=float(data._sim_timestamp),
        cached_com_velocity_timestamp_s=float(data._root_com_vel_w.timestamp))


def clear_and_settle(policy,name,obj,target):
    if any(policy.contact_on(arm,obj)for arm in(0,1)):
        policy.event('released_body_clearance_blocked',object=obj,reason='Named finger contact remains')
        return False
    receiver=policy.geometry(target);base,_,yaw=policy.tools['get_robot_position']()
    base=np.asarray(base);forward=np.array([math.cos(yaw),math.sin(yaw)])
    clearance=None
    for distance in(.12,.08,.04):
        point=base[:2]-distance*forward
        if not near_candidate(point,receiver):continue
        if not policy.backend.navigation_pose_is_free([*point,float(yaw)],footprint_scope='body'):continue
        result=policy.tools['navigate_relative'](forward_m=-distance)
        after,_,_=policy.tools['get_robot_position']()
        clearance=dict(requested_backwards_m=distance,result=result,
            actual_base_translation_m=float(np.linalg.norm(np.asarray(after)[:2]-base[:2])),
            original_near_guard_after=policy.near(target))
        break
    policy.event('released_body_clearance',object=obj,target=target,
        movement=clearance,original_native_near_limit_m=.6,
        planning_near_reserve_m=.025,original_native_predicate_unchanged=True)
    if clearance and not clearance['original_near_guard_after']:return False
    dt=float(policy.backend.env.step_dt)
    window=max(2,math.ceil(1./dt)+1);maximum=max(window,math.ceil(8./dt))
    history=[];evidence=[];stable=False
    for step in range(1,maximum+1):
        # These are ordinary hold/physics steps, never pose/velocity writes.
        policy.backend._settle_robot(1)
        row=snapshot(policy,obj,target);history.append(row)
        if step<=60 or step%15==0:evidence.append(row)
        if any(policy.contact_on(arm,obj)for arm in(0,1)):
            policy.event('released_settle_contact_returned',object=obj,sample=row)
            break
        recent=history[-window:]
        if len(recent)==window:
            positions=np.asarray([x['com_pose_world_xyz_wxyz'][:3]for x in recent])
            speeds=np.asarray([np.linalg.norm(x['native_com_velocity_world'][:3])for x in recent])
            spread=float(np.max(np.linalg.norm(positions-positions.mean(0),axis=1)))
            if float(speeds.max())<=.1 and spread<=.003 and policy.done(name):
                stable=True;break
    policy.event('released_same_step_com_actor_audit',object=obj,target=target,
        physics_step_dt_s=dt,normal_hold_steps=len(history),stable_original_native_placement=stable,
        stable_window_seconds=(window-1)*dt,required_original_speed_limit_m_s=.1,
        actual_com_spread_limit_m=.003,original_predicates_unchanged=True,
        samples=evidence,
        scope='Read-only same-step actor/COM/native and raw PhysX velocity. Body retreat and added normal hold time both differ from source138; this does not isolate a collider or prove a cache defect.')
    return stable
