"""Bound actual held-pose drift; leave final release speed to original task."""
import math
import numpy as np
from scipy.spatial.transform import Rotation
import tools_common as tc


def settle(policy,obj):
    held=policy.held[obj];arm=held['arm'];sl=slice(4+6*arm,10+6*arm)
    first=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float)
    base,bq,_=policy.backend.get_base_pose_world();base=np.asarray(base);br=Rotation.from_quat(tc.to_xyzw(bq))
    initial=policy.geometry(obj);root=np.asarray(initial['root']);body=Rotation.from_quat(tc.to_xyzw(initial['quaternion_wxyz']));samples=[]
    # The current original motor targets stay untouched. Native completion
    # tests released velocity; a closed-contact speed is not that predicate.
    policy.backend._settle_robot(18)
    for step in range(3):
        live=policy.geometry(obj);now=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float)
        bp,bq,_=policy.backend.get_base_pose_world();bp=np.asarray(bp);rotation=Rotation.from_quat(tc.to_xyzw(bq))
        raw=policy.world.get_velocity(obj)
        if hasattr(raw,'detach'):raw=raw.detach().cpu().numpy()
        velocity=np.asarray(raw,dtype=float).reshape(-1,6)[0];current=Rotation.from_quat(tc.to_xyzw(live['quaternion_wxyz']))
        row=dict(step=step,sim_step=int(policy.backend._sim_step_count),original_native_velocity_world=velocity.tolist(),linear_speed_m_s=float(np.linalg.norm(velocity[:3])),angular_speed_rad_s=float(np.linalg.norm(velocity[3:])),
                 contact=bool(policy.payload_contact(obj)),lift_drift_m=abs(float(now[3]-first[3])),arm_joint_drift_rad=float(abs(now[sl]-first[sl]).max()),body_drift_m=float(np.linalg.norm(bp-base)),body_angle_deg=math.degrees((br.inv()*rotation).magnitude()),actor_displacement_m=float(np.linalg.norm(np.asarray(live['root'])-root)),actor_rotation_deg=math.degrees((body.inv()*current).magnitude()))
        finite=bool(np.all(np.isfinite(velocity)))
        tracking=row['lift_drift_m']<=.005 and row['arm_joint_drift_rad']<=.035 and row['body_drift_m']<=.012 and row['body_angle_deg']<=1. and row['actor_displacement_m']<=.010 and row['actor_rotation_deg']<=5.
        row['original_pose_tracking_passed']=bool(tracking);row['finite_velocity']=finite;row['held_stationary_diagnostic_only']=bool(finite and row['linear_speed_m_s']<=.020 and row['angular_speed_rad_s']<=.20);samples.append(row)
        if not finite or not tracking or not row['contact']:
            policy.event('apple_pre_release_pose_hold',ready_to_release=False,samples=samples,initial_normal_hold_steps=18,additional_normal_hold_steps=step,
                         scope='Originalcontact/pose/joint/lift/body drift or finitevelocity failed. No forcedrelease/nativeTrue. Held20mm/s stationary test is diagnostic only, never changes native final released-speed<=.10.')
            return False
        if step<2:policy.backend._settle_robot(1)
    policy.event('apple_pre_release_pose_hold',ready_to_release=True,samples=samples,initial_normal_hold_steps=18,additional_normal_hold_steps=2,
                 scope='3fresh originalcontact/boundedpose/joint/lift/body/finite samples after18ordinaryholds, originalservo targets unchanged. Heldrawspeed logged not a taskcondition; original final released<=.10/nativegeometry/finger-release and ordinaryrelease/retry unchanged. No claimobjectalreadyreleased or stableafteropening.')
    return True
