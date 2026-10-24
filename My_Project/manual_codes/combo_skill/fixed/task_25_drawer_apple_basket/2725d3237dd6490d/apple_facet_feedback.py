"""Bounded normal-joint feedback for a held apple's selected support facet.

Read-only fruit poses guide ordinary arm/lift targets. The one degree measured
facet gate and original model/actual clearance and tracking gates are retained.
"""
import math
import numpy as np
import trimesh
from scipy.spatial.transform import Rotation
from coupled_held_body_world import CoupledHeldWorld
from precision_facet_roll import plan, solve
from live_collision_triangles import live_triangles
import tools_common as tc


def facet_tilt(body, normal):
    return math.degrees(math.acos(float(np.clip(body.apply(normal)[2]*-1., -1., 1.))))


def choose(kin, full, arm, base, rotation, tcp, hand, root, body,
           normal, nominal_hand, bias, world):
    """Accumulate at most three degrees relative to the original nominal hand."""
    tilt = facet_tilt(body, normal)
    if not 1. < tilt <= 3.5:
        raise RuntimeError('Feedback only accepts a small residual facet error')
    correction = Rotation.align_vectors([[0., 0., -1.]], [body.apply(normal)])[0]
    next_bias = correction*bias
    if math.degrees(next_bias.magnitude()) > 3.:
        raise RuntimeError('Cumulative angular command bias exceeds three degrees')
    desired_hand = next_bias*nominal_hand
    delta = desired_hand*hand.inv()
    angle = math.degrees(delta.magnitude())
    if not 1.e-8 < angle <= 8.:
        raise RuntimeError('Feedback command increment outside bounded range')
    axis = body.inv().apply(delta.as_rotvec()/delta.magnitude())
    result = plan(kin, full, arm, base, rotation, tcp, hand, root, body,
                  normal, np.zeros(3), world, roll_axis_body=axis,
                  roll_degrees=angle, endpoint_guidance=True)
    result['command_bias_deg'] = math.degrees(next_bias.magnitude())
    result['initial_actual_facet_tilt_deg'] = tilt
    return result, next_bias


def refine(policy, obj, kin, normal, nominal_hand):
    arm = policy.held[obj]['arm']
    sl = slice(4+6*arm, 10+6*arm)
    base, bq, _ = policy.backend.get_base_pose_world()
    base = np.asarray(base)
    base_rotation = Rotation.from_quat(tc.to_xyzw(bq))
    bias = Rotation.identity()

    def capture():
        full = np.asarray(policy.tools['get_current_joint_positions'](), dtype=float)
        bp, bq, _ = policy.backend.get_base_pose_world()
        bp = np.asarray(bp)
        br = Rotation.from_quat(tc.to_xyzw(bq))
        point, qq = policy.tools['get_current_eef_pose'](arm=arm)
        surfaces = {}
        live = None
        for alias in ('drawer', 'drawer_base', 'plate', obj):
            state = policy.geometry(alias)
            _, triangles = live_triangles((policy.task.MOVABLE | policy.task.TARGETS)[alias],
                                         state, collision_only=(alias == obj))
            triangles = np.asarray(triangles).reshape(-1, 3, 3)
            if not len(triangles):
                raise RuntimeError('Missing original surface '+alias)
            surfaces['payload' if alias == obj else alias] = trimesh.Trimesh(
                vertices=triangles.reshape(-1, 3),
                faces=np.arange(triangles.size//3).reshape(-1, 3), process=False)
            if alias == obj:
                live = state
        root = np.asarray(live['root'])
        body = Rotation.from_quat(tc.to_xyzw(live['quaternion_wxyz']))
        world = CoupledHeldWorld(kin, arm, 1-arm, surfaces, full, bp, br,
                                 np.vstack((live['corners'], surfaces['payload'].vertices)))
        return dict(full=full, base=bp, rotation=br, tcp=np.asarray(point),
                    hand=Rotation.from_quat(qq), root=root, body=body, world=world)

    for cycle in range(3):
        if not policy.payload_contact(obj):
            return False
        now = capture()
        tilt = facet_tilt(now['body'], normal)
        if tilt <= 1.:
            return True
        try:
            result, bias = choose(kin, now['full'], arm, now['base'], now['rotation'],
                                  now['tcp'], now['hand'], now['root'], now['body'],
                                  normal, nominal_hand, bias, now['world'])
        except RuntimeError as error:
            policy.event('apple_facet_feedback_preflight_rejected', cycle=cycle,
                         actual_facet_tilt_deg=tilt, error=str(error))
            return False
        policy.event('apple_facet_feedback_preflight', cycle=cycle,
                     actual_facet_tilt_deg=tilt, command_bias_deg=result['command_bias_deg'],
                     command_rotation_deg=result['rotation_degrees'],
                     waypoints=len(result['rows']), minimum_proxy_gaps_m=result['minimum_proxy_gaps_m'],
                     original_measured_facet_gate_deg=1., actor_root_is_rotation_pivot=True)
        for index, row in enumerate(result['rows']):
            if not policy.payload_contact(obj):
                return False
            now = capture()
            goal = np.eye(4)
            goal[:3, 3] = now['rotation'].inv().apply(row['point']-now['base'])
            goal[:3, :3] = (now['rotation'].inv()*row['orientation']).as_matrix()
            try:
                solution, lift, model = solve(kin, arm, goal, now['full'][sl],
                                             float(now['full'][3]),
                                             guide=np.r_[row['command'][sl], row['command'][3]])
            except RuntimeError as error:
                policy.event('apple_facet_feedback_actual_ik_rejected', cycle=cycle,
                             step=index, error=str(error))
                return False
            command = now['full'].copy()
            command[3], command[sl] = lift, solution
            count = max(1, math.ceil(float(abs(solution-now['full'][sl]).max())/.025),
                        math.ceil(abs(lift-float(now['full'][3]))/.002))
            for fraction in np.linspace(0., 1., count+1):
                check = now['world'].evaluate(now['full']+(command-now['full'])*fraction,
                                              now['base'], now['rotation'])
                if not check['clear']:
                    policy.event('apple_facet_feedback_actual_guard_rejected',
                                 cycle=cycle, step=index, check=check)
                    return False
            public = policy.tools['move_to_joint_positions'](command, max_steps=12, settle_steps=4)

            def measured():
                fresh = capture()
                return dict(position_error_m=float(np.linalg.norm(fresh['tcp']-row['point'])),
                            rotation_error_deg=math.degrees((row['orientation'].inv()*fresh['hand']).magnitude()),
                            actual_joint_error_rad=float(abs(fresh['full'][sl]-solution).max()),
                            lift_error_m=abs(float(fresh['full'][3]-lift)),
                            body_drift_m=float(np.linalg.norm(fresh['base']-base)),
                            body_rotation_error_deg=math.degrees((base_rotation.inv()*fresh['rotation']).magnitude()),
                            fruit_root_error_m=float(np.linalg.norm(fresh['root']-row['root'])),
                            fruit_rotation_error_deg=math.degrees((row['body_orientation'].inv()*fresh['body']).magnitude()),
                            contact=bool(policy.payload_contact(obj)),
                            full_geometry=fresh['world'].evaluate(fresh['full'], fresh['base'], fresh['rotation']))

            def retained(a):
                return (a['contact'] and a['full_geometry']['clear']
                        and a['lift_error_m'] <= .005 and a['body_drift_m'] <= .012
                        and a['body_rotation_error_deg'] <= 1.
                        and a['fruit_root_error_m'] <= .005 and a['fruit_rotation_error_deg'] <= 5.)

            def tracking(a):
                return a['position_error_m'] <= .005 and a['rotation_error_deg'] <= 5. and a['actual_joint_error_rad'] <= .035

            actual = measured()
            if retained(actual) and not tracking(actual):
                policy.backend._settle_robot(12)
                actual = measured()
            policy.event('apple_facet_feedback_actual_step', cycle=cycle, step=index,
                         public_joint_reached=bool(public), original_ik=model, actual=actual)
            if not (retained(actual) and tracking(actual)):
                return False
        fresh = capture()
        final_tilt = facet_tilt(fresh['body'], normal)
        policy.event('apple_facet_feedback_measured_facet', cycle=cycle,
                     actual_facet_tilt_deg=final_tilt, original_measured_facet_gate_deg=1.)
        if final_tilt <= 1.:
            return True
    return False
