"""Read-only env-step samples around a free arm move while holding potato."""
import numpy as np


def plain(value):
    if hasattr(value,'detach'):return value.detach().cpu().numpy().tolist()
    if isinstance(value,np.ndarray):return value.tolist()
    return value


def snapshot(policy):
    backend=policy.backend;env=backend.env
    body=policy.world.get_body('potato');data=body.data
    robot=env.scene['robot']
    return dict(backend_sim_step_before_step_return=int(backend._sim_step_count),
        asset_timestamp_s=float(data._sim_timestamp),
        actor_pose_world=plain(data.root_pose_w[0]),
        com_pose_world=plain(data.root_com_pose_w[0]),
        native_com_velocity=plain(policy.world.get_velocity('potato',env_id=0)),
        raw_physx_velocity=plain(body.root_physx_view.get_velocities()[0]),
        joint_control=backend.get_joint_control_snapshot(),
        robot_body_names=list(robot.body_names),
        robot_body_positions_world=plain(robot.data.body_pos_w[0]),
        tcp_world=[dict(position=plain(backend.get_tcp_pose_world(a)[0]),
                       quaternion_wxyz=plain(backend.get_tcp_pose_world(a)[1]))for a in(0,1)],
        grippers=[backend.get_gripper_diagnostic_snapshot(a)for a in(0,1)])


def observed_call(env,function,sample,limit=1200,records=None,errors=None):
    """Forward precisely one original step and return the original tool value."""
    original=env.step;had_override='step'in vars(env);old_override=vars(env).get('step')
    records=[]if records is None else records
    errors=[]if errors is None else errors
    count=0
    def capture(phase):
        try:records.append(dict(phase=phase,env_step_in_call=count,state=sample()))
        except Exception as error:
            if len(errors)<10:errors.append(dict(phase=phase,error=str(error)))
    def step(*args,**kwargs):
        nonlocal count
        result=original(*args,**kwargs);count+=1
        if count<=limit:capture('after_original_env_step')
        return result
    capture('before_tool');env.step=step
    try:
        return function(),records,errors
    finally:
        if had_override:env.step=old_override
        else:delattr(env,'step')
        capture('after_tool')


def install(policy):
    original=policy.tools['move_hand']
    def call(*args,**kwargs):
        arm=kwargs.get('arm',0)
        held=policy.held.get('potato')
        if not held or held['arm']==arm:return original(*args,**kwargs)
        # Read-only observer, not a movement or recovery policy. A failed
        # original tool still fails and its exception still propagates.
        records=[];errors=[];result=None;failure=None
        def sample():return snapshot(policy)
        try:
            result,records,errors=observed_call(policy.backend.env,
                lambda:original(*args,**kwargs),sample,records=records,errors=errors)
            return result
        except Exception as error:
            failure=repr(error);raise
        finally:
            policy.event('free_arm_payload_substep_observer',object='potato',
                moving_arm=arm,holding_arm=held['arm'],original_tool_result=result,
                original_tool_exception=failure,maximum_step_samples=1200,
                samples=records,read_errors=errors,
                scope='Read-only state samples after unchanged original env.step. Backend counter is sampled before its caller updates it; asset timestamps identify physical time. No action/pose/velocity/physics/predicate writes. This diagnostic is not a new independent seed-rate observation.')
    policy.tools['move_hand']=call
