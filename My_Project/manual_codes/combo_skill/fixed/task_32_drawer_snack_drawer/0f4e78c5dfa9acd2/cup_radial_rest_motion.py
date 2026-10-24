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
from cup_axial_roll_rest import plan, solve
from live_geometry import live_triangles
import tools_common as tc


def choose(kin, full, arm, base, rotation, tcp, hand, live, surfaces, com, event):
    body = Rotation.from_quat(tc.to_xyzw(live['quaternion_wxyz']))
    root = np.asarray(live['root'])
    vertices = np.asarray(surfaces['payload'].vertices)
    local = body.inv().apply(vertices-root)
    major = int(np.ptp(local, axis=0).argmax())
    centre = (local.min(0)+local.max(0))*.5
    radial = np.asarray(com[:3])-centre
    radial[major] = 0.
    bias = float(np.linalg.norm(radial))
    if not np.isfinite(bias) or bias < .0001:
        return None
    normal = radial/bias
    axis_body = np.eye(3)[major]
    axis = body.apply(axis_body)
    normal_world = body.apply(normal)
    down = np.array([0., 0., -1.])
    projected = down-axis*float(down@axis)
    if np.linalg.norm(projected) < .5:
        return None
    projected /= np.linalg.norm(projected)
    optimal = math.degrees(math.atan2(float(axis@np.cross(normal_world, projected)), float(normal_world@projected)))
    angles = list(dict.fromkeys(float(np.clip(optimal, -v, v)) for v in (85., 75., 60., 45.)))
    choices = []
    for angle in angles:
        result_normal = Rotation.from_rotvec(axis*math.radians(angle)).apply(normal_world)
        degrees = math.degrees(math.acos(float(np.clip(result_normal@down, -1., 1.))))
        if degrees <= 45.:
            choices.append((angle, degrees))
    direction = np.asarray(base)[:2]-root[:2]
    direction /= max(float(np.linalg.norm(direction)), 1e-8)
    shifts = [np.zeros(3), *[np.r_[direction*d, 0.] for d in (.03, .06, .09)]]
    enclosure = np.vstack((live['corners'], vertices))
    world = CoupledHeldWorld(kin, arm, 1-arm, surfaces, full, base, rotation, enclosure)
    failures = []
    for (angle, degrees), shift in itertools.product(choices, shifts):
        try:
            result = plan(kin, full, arm, base, rotation, tcp, hand, root, body, normal, shift, world,
                          endpoint_guidance=True, roll_axis_body=axis_body, roll_degrees=angle)
        except RuntimeError as error:
            failures.append(dict(roll_deg=angle, shift=shift, error=str(error)))
            continue
        event('cup_radial_rest_complete_preflight', original_local_com=com, radial_bias_m=bias,
              roll_deg=angle, normal_to_down_deg=degrees, shift=shift,
              waypoints=len(result['rows']), minimum_proxy_gaps_m=result['minimum_proxy_gaps_m'],
              initial_lift=result['initial_lift'], final_lift=result['final_lift'], prior_rejections=failures,
              scope='Original2mm3deg/.20rad/15mmlift and whole self/namedfixture/payload5mm. '
                    'Payload enclosure covers both authored mesh and original native corners. '
                    'Read-only original localCOM; rest stability remains a physical hypothesis.')
        return result
    event('cup_radial_rest_preflight_rejected', failures=failures, physical_motion_performed=False)
    return None


def orient(policy, obj):
    held = policy.held[obj]
    if held.get('radial_rest_attempted'):
        return not held.get('radial_rest_motion_failed', False)
    held['radial_rest_attempted'] = True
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
        for alias in ('source_drawer', 'source_base', 'target_drawer', 'target_base', obj):
            state = policy.geometry(alias)
            _, triangles = live_triangles((policy.task.MOVABLE | policy.task.TARGETS)[alias], state)
            triangles = np.asarray(triangles).reshape(-1, 3, 3)
            if not len(triangles):
                raise RuntimeError('Missing original surface '+alias)
            surfaces['payload' if alias == obj else alias] = trimesh.Trimesh(
                vertices=triangles.reshape(-1, 3), faces=np.arange(triangles.size//3).reshape(-1, 3), process=False)
        return surfaces

    result = choose(kin, full, arm, base, rotation, tcp, hand, policy.geometry(obj), surfaces_now(), com, policy.event)
    if result is None:
        # The untouched old placement remains available only if no roll moved.
        return True
    held['radial_rest_motion_failed'] = True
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
            policy.event('cup_radial_rest_actual_ik_rejected', step=index, error=str(error))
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
                policy.event('cup_radial_rest_actual_guard_rejected', step=index, check=check)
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
        policy.event('cup_radial_rest_actual_step', step=index, public_joint_reached=bool(public), original_ik=model, actual=actual)
        if not (actual['contact'] and actual['full_geometry']['clear'] and actual['position_error_m'] <= .005
                and actual['rotation_error_deg'] <= 5. and actual['actual_joint_error_rad'] <= .035
                and actual['lift_error_m'] <= .005 and actual['body_drift_m'] <= .012 and actual['body_rotation_error_deg'] <= 1.):
            return False
    policy.remember_carrier_orientation(obj)
    held['radial_rest_motion_failed'] = False
    policy.event('cup_radial_rest_completed', object=obj, original_placement_and_native_stability_still_required=True,
                 actual_gripper=policy.backend.get_gripper_diagnostic_snapshot(arm))
    return True
