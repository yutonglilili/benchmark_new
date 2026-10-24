"""Try a normally grasped axial roll before the original drawer placement.

This is a manual pose strategy, not a change to mass, collision or success.
The original high release and native stability checks still decide the result.
"""
import math
import itertools
import numpy as np
import trimesh
from scipy.spatial.transform import Rotation
from fast_planning_ik import FastPlanningKinematics
from coupled_held_body_world import CoupledHeldWorld
from precision_facet_roll import solve
from live_collision_triangles import live_triangles
import tools_common as tc


from apple_precise_rest_choice import choose


def orient(policy, obj):
    held = policy.held[obj]
    if held.get('precise_rest_attempted'):
        return not held.get('precise_rest_motion_failed', False)
    held['precise_rest_attempted'] = True
    if not policy.payload_contact(obj):
        return False
    arm = held['arm']
    kin = FastPlanningKinematics()
    sl = slice(4+6*arm, 10+6*arm)
    base, bq, _ = policy.backend.get_base_pose_world()
    base = np.asarray(base)
    rotation = Rotation.from_quat(tc.to_xyzw(bq))
    full = np.asarray(policy.tools['get_current_joint_positions'](), dtype=float)
    tcp, q = policy.tools['get_current_eef_pose'](arm=arm)
    tcp = np.asarray(tcp)
    hand = Rotation.from_quat(q)
    view = policy.world.get_body(obj).root_physx_view
    value = view.get_coms()[0]
    com = value.detach().cpu().numpy().copy() if hasattr(value, 'detach') else np.asarray(value).copy()

    def surfaces_now():
        surfaces = {}
        for alias in ('drawer', 'drawer_base', 'plate', obj):
            state = policy.geometry(alias)
            _, triangles = live_triangles((policy.task.MOVABLE | policy.task.TARGETS)[alias], state, collision_only=(alias==obj))
            triangles = np.asarray(triangles).reshape(-1, 3, 3)
            if not len(triangles):
                raise RuntimeError('Missing original surface '+alias)
            surfaces['payload' if alias == obj else alias] = trimesh.Trimesh(
                vertices=triangles.reshape(-1, 3), faces=np.arange(triangles.size//3).reshape(-1, 3), process=False)
        return surfaces

    result = choose(kin, full, arm, base, rotation, tcp, hand, policy.geometry(obj), surfaces_now(), com, policy.event)
    if result is None:
        return False
    held['precise_rest_motion_failed'] = True
    for index, row in enumerate(result['rows']):
        if not policy.payload_contact(obj):
            return False
        now = np.asarray(policy.tools['get_current_joint_positions'](), dtype=float)
        bp, bq, _ = policy.backend.get_base_pose_world()
        bp = np.asarray(bp)
        br = Rotation.from_quat(tc.to_xyzw(bq))
        mat = np.eye(4)
        mat[:3, 3] = br.inv().apply(row['point']-bp)
        mat[:3, :3] = (br.inv()*row['orientation']).as_matrix()
        try:
            solution, lift, model = solve(kin, arm, mat, now[sl], float(now[3]),
                                         guide=np.r_[row['command'][sl], row['command'][3]])
        except RuntimeError as error:
            policy.event('apple_precise_rest_actual_ik_rejected', step=index, error=str(error))
            return False
        command = now.copy()
        command[3] = lift
        command[sl] = solution
        surfaces = surfaces_now()
        live = policy.geometry(obj)
        enclosure = np.vstack((live['corners'], surfaces['payload'].vertices))
        world = CoupledHeldWorld(kin, arm, 1-arm, surfaces, now, bp, br, enclosure)
        count = max(1, math.ceil(float(abs(solution-now[sl]).max())/.025), math.ceil(abs(lift-float(now[3]))/.002))
        for fraction in np.linspace(0., 1., count+1):
            check = world.evaluate(now+(command-now)*fraction, bp, br)
            if not check['clear']:
                policy.event('apple_precise_rest_actual_guard_rejected', step=index, check=check)
                return False
        public = policy.tools['move_to_joint_positions'](command, max_steps=12, settle_steps=4)

        def measured():
            point, qq = policy.tools['get_current_eef_pose'](arm=arm)
            after = np.asarray(policy.tools['get_current_joint_positions'](), dtype=float)
            ab, aq, _ = policy.backend.get_base_pose_world()
            ar = Rotation.from_quat(tc.to_xyzw(aq))
            fresh = surfaces_now()
            state = policy.geometry(obj)
            guard = CoupledHeldWorld(kin, arm, 1-arm, fresh, after, np.asarray(ab), ar,
                                     np.vstack((state['corners'], fresh['payload'].vertices))).evaluate(after, np.asarray(ab), ar)
            return dict(position_error_m=float(np.linalg.norm(np.asarray(point)-row['point'])),
                        rotation_error_deg=math.degrees((row['orientation'].inv()*Rotation.from_quat(qq)).magnitude()),
                        lift_error_m=abs(float(after[3]-lift)), actual_joint_error_rad=float(abs(after[sl]-solution).max()),
                        body_drift_m=float(np.linalg.norm(np.asarray(ab)-base)),
                        body_rotation_error_deg=math.degrees((rotation.inv()*ar).magnitude()),
                        contact=bool(policy.payload_contact(obj)), full_geometry=guard)
        actual = measured()
        other_good = (actual['contact'] and actual['full_geometry']['clear'] and actual['lift_error_m'] <= .005
                      and actual['body_drift_m'] <= .012 and actual['body_rotation_error_deg'] <= 1.)
        tracking = actual['position_error_m'] <= .005 and actual['rotation_error_deg'] <= 5. and actual['actual_joint_error_rad'] <= .035
        if other_good and not tracking:
            policy.backend._settle_robot(12)
            actual = measured()
        policy.event('apple_precise_rest_actual_step', step=index, public_joint_reached=bool(public), original_ik=model, actual=actual)
        if not (actual['contact'] and actual['full_geometry']['clear'] and actual['position_error_m'] <= .005
                and actual['rotation_error_deg'] <= 5. and actual['actual_joint_error_rad'] <= .035
                and actual['lift_error_m'] <= .005 and actual['body_drift_m'] <= .012 and actual['body_rotation_error_deg'] <= 1.):
            return False
    live=policy.geometry(obj)
    body=Rotation.from_quat(tc.to_xyzw(live['quaternion_wxyz']))
    normal=result['facet_normal_body']
    tilt=math.degrees(math.acos(float(np.clip(body.apply(normal)@np.array([0.,0.,-1.]),-1.,1.))))
    policy.event('apple_precise_rest_final_facet',actual_facet_tilt_deg=tilt,selected_normal_body=normal)
    if tilt > 1.:
        from apple_facet_feedback import refine
        if not refine(policy, obj, kin, normal, result['rows'][-1]['orientation']):
            return False
        live = policy.geometry(obj)
        body = Rotation.from_quat(tc.to_xyzw(live['quaternion_wxyz']))
        tilt = math.degrees(math.acos(float(np.clip(body.apply(normal)@np.array([0., 0., -1.]), -1., 1.))))
        policy.event('apple_precise_rest_final_facet_after_feedback', actual_facet_tilt_deg=tilt, selected_normal_body=normal)
        if tilt > 1.:
            return False
    held['apple_rest_normal_body']=normal.copy()
    policy.remember_carrier_orientation(obj)
    held['precise_rest_motion_failed'] = False
    policy.event('apple_precise_rest_completed', object=obj, original_placement_and_native_stability_still_required=True,
                 actual_gripper=policy.backend.get_gripper_diagnostic_snapshot(arm))
    return True
