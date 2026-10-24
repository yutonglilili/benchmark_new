"""Normal gravity settling and a real repick; original failures stay recorded."""
import numpy as np

def recover(policy,obj):
    if policy.task.TASK_KEY!='Task_31_biscuit_table'or obj!='biscuit'or getattr(policy,'_box_transport_repick_attempts',0)>=1:return False
    if len(policy.held)!=1 or obj not in policy.held or policy.held[obj].get('release_attempted')or getattr(policy,'receiver_door_hold',None):return False
    stage=next(name for name,spec in policy.task.STAGES.items()if spec['kind']=='grasp'and spec['object']==obj)
    if not policy.done(stage)or any(policy.contact_on(arm,obj)for arm in(0,1)):return False
    policy._box_transport_repick_attempts=getattr(policy,'_box_transport_repick_attempts',0)+1
    original=policy.held[obj].copy();policy.event('box_transport_loss_repick_begin',object=obj,old_grasp=original,current_geometry=policy.geometry(obj),original_grasp_milestone_preserved=True)
    policy.tools['open_gripper'](arm=original['arm'])
    policy.backend._settle_robot(45)
    live=policy.geometry(obj);velocity=policy.world.get_velocity(obj)
    if hasattr(velocity,'detach'):velocity=velocity.detach().cpu().numpy()
    speed=float(np.linalg.norm(np.asarray(velocity).reshape(-1,6)[0,:3]))
    low=float(live['corners'][:,2].min());high=float(live['corners'][:,2].max())
    policy.event('box_transport_loss_settled_observation',object=obj,geometry=live,original_linear_speed_m_s=speed,recovery_low_table_height_region_m=[.30,.60])
    if any(policy.contact_on(arm,obj)for arm in(0,1))or low<.30 or high>.60 or speed>.10:return False
    policy.held.pop(obj)
    before=live['position'].copy()
    if not policy.grasp_stage(stage,policy.task.STAGES[stage])or obj not in policy.held:return False
    arm=policy.held[obj]['arm'];diagnostic=policy.backend.get_gripper_diagnostic_snapshot(arm)
    actual_lift=float(policy.geometry(obj)['position'][2]-before[2])
    good=bool(actual_lift>=.03 and diagnostic['gripper_closed_command']and obj in diagnostic['bilateral_contact_objects'])
    samples=[]
    for _ in range(15 if good else 0):
        policy.backend._step_once();diagnostic=policy.backend.get_gripper_diagnostic_snapshot(arm)
        retained=bool(diagnostic['gripper_closed_command']and obj in diagnostic['bilateral_contact_objects'])
        samples.append(dict(sim_step=int(policy.backend._sim_step_count),bilateral_closed_contact=retained))
        if not retained:good=False;break
    policy.event('box_transport_loss_real_repick_result',object=obj,actual_object_lift_m=actual_lift,original_new_gripper=diagnostic,normal_contact_dwell_samples=samples,repick_verified=good,no_reset_or_teleport=True)
    if good:
        policy.remember_carrier_orientation(obj)
        policy.held[obj]['source_cleared']=False
    return good
