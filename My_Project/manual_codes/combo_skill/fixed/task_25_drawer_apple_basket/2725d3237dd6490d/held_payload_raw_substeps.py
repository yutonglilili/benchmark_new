"""Read raw PhysX after existing steps during ordinary held transport."""
import numpy as np
from scipy.spatial.transform import Rotation

def values(value):
    if hasattr(value,'detach'):value=value.detach().cpu().numpy()
    return np.asarray(value).copy()

def observe(policy,obj,function):
    env=policy.backend.env;sim=env.sim;records=[];errors=[];result=None;failure=None
    try:
        body=policy.world.get_body(obj);view=body.root_physx_view;com=values(view.get_coms()[0]);mass=values(view.get_masses()[0]);inertia=values(view.get_inertias()[0])
    except Exception as error:
        policy.event('held_payload_raw_substeps_unavailable',object=obj,error=str(error),original_action_still_executed=True)
        return function()
    original=sim.step;had_override='step'in vars(sim);override=vars(sim).get('step');count=0;limit=1200
    def step(*args,**kwargs):
        nonlocal count
        returned=original(*args,**kwargs);count+=1
        if count<=limit:
            try:
                actor=values(view.get_transforms()[0]);velocity=values(view.get_velocities()[0]);rotation=Rotation.from_quat(actor[3:7]);records.append(dict(existing_physics_step_in_call=count,simulation_current_time_s=float(sim.current_time),backend_control_step_before_return=int(policy.backend._sim_step_count),actor_asset_timestamp_before_scene_update_s=float(body.data._sim_timestamp),actor_pose_world_xyz_xyzw=actor.tolist(),com_position_world=(actor[:3]+rotation.apply(com[:3])).tolist(),raw_com_velocity_world=velocity.tolist()))
            except Exception as error:
                if len(errors)<10:errors.append(dict(existing_physics_step_in_call=count,error=str(error)))
        return returned
    sim.step=step
    try:
        result=function();return result
    except Exception as error:
        failure=repr(error);raise
    finally:
        if had_override:sim.step=override
        else:delattr(sim,'step')
        policy.event('held_payload_raw_substeps',object=obj,original_function_result=result,original_exception=failure,physics_dt_s=float(env.cfg.sim.dt),control_dt_s=float(env.step_dt),original_control_decimation=int(env.cfg.decimation),raw_com_local_xyz_xyzw=com,original_mass=mass,original_inertia=inertia,total_existing_physics_steps=count,captured_physics_steps=len(records),capture_limit_physics_steps=limit,read_errors=errors,samples=records,added_physics_steps=0,scope='Read raw transforms/COM velocities after original sim.step returns before its caller updates scene caches. Captures first<=1200 existing steps, normal function continues unchanged afterwards. No FK/contact sensor reads or pose/action/velocity/property writes. Reusable raw PhysX reads refresh/synchronize buffers, not a proof that all data aliasing/float dynamics are unaffected. Actual native result belongs to this whole frozen program; do not pool parent successes.')
