"""Public-joint TCP feedback; immutable nominal object reference and full guards."""
import math
import numpy as np
from scipy.spatial.transform import Rotation
from carrier_surface_clearance import CarrierSurfacesClearance


def correct(policy, obj, target, arm, holder, kin, scene, row, command,
            lift, retained, measured, okay, safe_to_correct, make_world):
    """Return last actual measurement; at most two normally simulated commands.

    Corrections counter measured TCP error, never rewrite nominal row/root or
    infer that a slipping object is attached. Caller still requires all gates.
    """
    actual = measured()
    nominal_point = np.asarray(row['point'], dtype=float)
    nominal_rotation = Rotation.from_quat(row['quaternion'])
    goal_point = nominal_point.copy()
    goal_rotation = nominal_rotation
    sl = slice(4 + 6 * arm, 10 + 6 * arm)
    attempts = []
    for number in range(2):
        if okay(actual) or not safe_to_correct(actual):
            break
        point, quaternion = policy.tools['get_current_eef_pose'](arm=arm)
        residual = nominal_point - np.asarray(point)
        angular_residual = nominal_rotation * Rotation.from_quat(quaternion).inv()
        if np.linalg.norm(residual) < .00025 and angular_residual.magnitude() < math.radians(.1):
            break
        proposed_point = goal_point + residual
        proposed_rotation = angular_residual * goal_rotation
        displacement = float(np.linalg.norm(proposed_point - nominal_point))
        angle = math.degrees((nominal_rotation.inv() * proposed_rotation).magnitude())
        detail = dict(attempt=number, nominal_position_error_m=actual['position_error_m'],
                      nominal_actor_root_error_m=actual['actor_root_error_m'],
                      proposed_offset_m=displacement, proposed_offset_deg=angle)
        if displacement > .015 or angle > 5.:
            attempts.append(dict(detail, status='bounded_correction_rejected'))
            break
        now, base, rotation, surfaces, payload, _ = scene.capture(policy, obj, target)
        if not retained():
            break
        matrix = np.eye(4)
        matrix[:3, 3] = rotation.inv().apply(proposed_point - base)
        matrix[:3, :3] = (rotation.inv() * proposed_rotation).as_matrix()
        try:
            joints = kin.solve(arm, matrix, now[sl], lift,
                               position_tolerance=.0005, orientation_tolerance_degrees=.5)
            candidate = command.copy()
            candidate[sl] = joints
            jump = float(np.max(abs(candidate[4:16] - now[4:16])))
            if jump > .20:
                raise RuntimeError('Original .20rad public-command bound exceeded')
            count = max(1, math.ceil(jump / .025), math.ceil(abs(float(now[3] - lift)) / .002))
            model = make_world(kin, arm, holder, surfaces, now, base, rotation, payload['corners'], .005)
            rows = []
            for fraction in np.linspace(0., 1., count + 1):
                intermediate = now + fraction * (candidate - now)
                check = model.evaluate(intermediate, base, rotation)
                if not check['clear']:
                    raise RuntimeError('Original 5mm full-world/self/payload chord rejected: ' + str(check))
                rows.append(dict(joints=intermediate[sl]))
            environment = {name: surface for name, surface in surfaces.items() if name != 'payload'}
            exact = CarrierSurfacesClearance(kin, now, arm, base, rotation, environment).verify_full(rows)
            if not exact['clear']:
                raise RuntimeError('Original unbounded carrier15mm chord rejected: ' + str(exact))
        except (RuntimeError, ValueError) as error:
            attempts.append(dict(detail, status='original_guard_rejected', error=str(error)))
            break
        public = policy.tools['move_to_joint_positions'](candidate, max_steps=12, settle_steps=4)
        # measured() compares joints to the current command but keeps immutable
        # nominal row, initial real hand and actor root/rotation references.
        command[:] = candidate
        goal_point = proposed_point
        goal_rotation = proposed_rotation
        actual = measured()
        attempts.append(dict(detail, status='normally_executed', public_joint_reached=bool(public),
                             unbounded_carrier15mm=exact, actual=actual))
    policy.event('guarded_cup_bounded_actual_tcp_feedback', object=obj,
                 original_path_row=row['original_path_row'], attempts=attempts,
                 immutable_nominal_reference=True, actual=actual)
    return actual
