"""Observe already-enabled original contact reporters without adding physics."""
from contextlib import contextmanager
import numpy as np


def array(value):
    if hasattr(value,'detach'):value=value.detach().cpu().numpy()
    return np.asarray(value)


@contextmanager
def observe(policy):
    from isaacsim.core.simulation_manager import SimulationManager
    backend=policy.backend;original=backend._step_once;view=None;rows=[];error=None
    names=list(policy.task.MOVABLE)+list(policy.task.TARGETS)
    paths=[('/World/envs/env_0/scene'+(policy.task.MOVABLE|policy.task.TARGETS)[n].removeprefix('/root'))for n in names]
    try:
        sim_view=SimulationManager.get_physics_sim_view()
        view=sim_view.create_rigid_contact_view('/World/envs/env_0/robot/Geometry/*',filter_patterns=paths)
        sensor_paths=list(view.sensor_paths);filter_paths=list(view.filter_paths)
        dt=float(backend.env.cfg.sim.dt)
        robot=backend.env.scene['robot']
        actuator_properties={}
        for name in ('joint_stiffness','joint_damping','joint_effort_limits'):
            actuator_properties[name]=array(getattr(robot.data,name)[0]).tolist()
        policy.event('original_actuator_observation_properties',joint_names=list(robot.joint_names),
            actuator_properties=actuator_properties,
            scope='Original properties read only. ImplicitActuator computed/applied efforts below are model estimates, not measured PhysX drive forces or proof of actual motor saturation.')
        policy.event('original_arm_contact_view',sensor_paths=sensor_paths,filter_paths=filter_paths,
            requested_filter_objects=names,physics_dt_s=dt,
            observed_control_dt_s=float(backend.env.step_dt),
            scope='Existing original contact reporters only; no API application, scene edit, extra step, force or motion command. Robot self-collision is disabled in original env config; held-object contact with robot is distinct.')
    except Exception as exc:
        error=repr(exc)
        policy.event('original_arm_contact_observer_unavailable',error=error)
        yield
        return
    def step(*args,**kwargs):
        nonlocal error
        result=original(*args,**kwargs)
        if error is not None:return result
        try:
            net=array(view.get_net_contact_forces(dt)).copy()
            pairs=array(view.get_contact_force_matrix(dt)).copy()
            active=[]
            for index,path in enumerate(sensor_paths):
                link=path.rsplit('/',1)[-1]
                if not link.startswith(('left_','right_')):continue
                force=float(np.linalg.norm(net[index]));matrix=pairs[index]
                if max(force,float(np.max(np.linalg.norm(matrix,axis=-1))))<=.1:continue
                active.append(dict(link=link,net_force_world_N=net[index].tolist(),
                    named_pair_forces_world_N=matrix.tolist()))
            joint_state={}
            for name in ('joint_pos','joint_vel','joint_pos_target','joint_vel_target','computed_torque','applied_torque'):
                joint_state[name]=array(getattr(robot.data,name)[0]).tolist()
            rows.append(dict(sim_step=int(backend._sim_step_count),contacts=active,
                original_joint_observations=joint_state,
                effort_semantics='Implicit actuator computed/applied torque arrays are approximate pre/post clip model estimates, not measured drive forces.'))
        except Exception as exc:
            error=repr(exc)
        return result
    backend._step_once=step
    try:
        yield
    finally:
        backend._step_once=original
        policy.event('original_arm_contact_trace',sensor_paths=sensor_paths,filter_paths=filter_paths,
            requested_filter_objects=names,physics_dt_s=dt,observed_control_dt_s=float(backend.env.step_dt),
            samples=rows,error=error,added_physics_steps=0,
            scope='Last physics-substep contact forces sampled after each original control step during the unchanged insertion routine. Named matrix covers original task bodies only; net forces can include other world bodies. No all-substep coverage or isolated collider claim.')
