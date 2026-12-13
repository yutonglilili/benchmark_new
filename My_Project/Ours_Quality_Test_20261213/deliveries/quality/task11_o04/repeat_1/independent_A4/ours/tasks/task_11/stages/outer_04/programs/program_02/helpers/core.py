'''Measured-residual seat closure for the white-bedside-table drawer programs.

The pool tool trial_w04_p01 is a planning-only closed-form seat-closure
planner: from ONE measured post-docking seat shortfall it returns at most one
bounded base step, an optional absolute joint4 target, the model predicted
residual, an inside/outside prediction and a named binding constraint. It
commands no motion and certifies no seat, contact, retention or grip.

This module is the consumer side. residual_step delivers the public
measurements, reads the answer by its schema fields only and then decides:

  * already_inside  no motion; the measured pose is inside the gates;
  * corrective_step at most ONE navigate_relative call with exactly the returned
    base step and, when a joint4 target comes back, one move_lift to that
    absolute target; the TCP pose is then RE-MEASURED;
  * infeasible      no motion; the binding constraint is logged and the measured
    path keeps in charge;
  * undetermined    no motion; a null measurement is unknown, never zero.

A predicted 0.0 m is a plan value, never a seat certificate: the caller decides
the close from the re-measured residual and its own measured gates. Every
declared per-call cap and the documented move_lift travel are re-checked here
before a command is issued, so an answer outside them commands nothing.
'''

import math

_J4_LO = 0.0
_J4_HI = 0.46
_STEP_KEYS = ('forward_m', 'lateral_m', 'delta_yaw_rad')


def _num(value):
    '''One finite float, or None: a null stays a missing measurement.'''
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _vec(value, size):
    if value is None:
        return None
    try:
        items = [float(item) for item in list(value)]
    except (TypeError, ValueError):
        return None
    if len(items) < size:
        return None
    items = items[:size]
    return items if all(math.isfinite(item) for item in items) else None


def _text(value):
    return 'n/a' if value is None else '%.4f' % float(value)


def wxyz(quat_xyzw):
    '''XYZW (get_current_eef_pose order) -> WXYZ (the declared input order).'''
    items = _vec(quat_xyzw, 4)
    if items is None:
        return None
    return [items[3], items[0], items[1], items[2]]


def _side(arm):
    try:
        return None if arm is None else int(arm)
    except (TypeError, ValueError):
        return None


def closure_inputs(target_pos, target_quat_wxyz, arm, measured_pos,
                   measured_quat_wxyz, base_pos, base_yaw, joint4_m, limits,
                   caps):
    '''Build the declared input object from public observations only.'''
    frame = None
    point = _vec(base_pos, 3)
    yaw = _num(base_yaw)
    if point is not None and yaw is not None:
        frame = {'x_m': point[0], 'y_m': point[1], 'z_m': point[2],
                 'yaw_rad': yaw}
    side = _side(arm)
    return {'requested_seat_pose': {
                'position_m': _vec(target_pos, 3),
                'quaternion_wxyz': _vec(target_quat_wxyz, 4),
                'arm': side},
            'measured_tcp_pose': {
                'position_m': _vec(measured_pos, 3),
                'quaternion_wxyz': _vec(measured_quat_wxyz, 4),
                'arm': side},
            'base': frame,
            'joint4_m': _num(joint4_m),
            'limits': dict(limits),
            'caps': dict(caps),
            'surface_clearance_m': None,
            'min_standoff_m': None}


def _binding_text(binding):
    '''Named binding constraint as text; a rejected plan is not a seat.'''
    if not isinstance(binding, dict):
        return 'none'
    unit = binding.get('unit') or ''
    required = _num(binding.get('required'))
    allowed = _num(binding.get('allowed'))
    return '%s/%s required %s allowed %s' % (
        binding.get('kind'), binding.get('axis'),
        'n/a' if required is None else '%.4f %s' % (required, unit),
        'n/a' if allowed is None else '%.4f %s' % (allowed, unit))


def read_closure(value, caps):
    '''Read one planner answer by its schema fields; return a decision dict.

    status is rejected / inside / step / infeasible / undetermined. A returned
    step outside this program own caps, a joint4 target outside the move_lift
    travel, an actuator that cannot execute the verdict and any answer that
    claims motion are all rejected instead of executed.
    '''
    out = {'status': 'rejected', 'verdict': None, 'forward': 0.0,
           'lateral': 0.0, 'yaw': 0.0, 'lift_target': None,
           'predicted_inside': None, 'measured_norm': None,
           'measured_forward': None, 'measured_yaw': None,
           'predicted_norm': None, 'binding': 'none', 'note': ''}
    if not isinstance(value, dict):
        out['note'] = 'answer is %s, not a mapping' % type(value).__name__
        return out
    verdict = value.get('verdict')
    if not isinstance(verdict, str):
        out['note'] = 'no verdict field'
        return out
    out['verdict'] = verdict
    measured = value.get('measured_residual')
    if isinstance(measured, dict):
        out['measured_norm'] = _num(measured.get('position_norm_m'))
        frame = measured.get('base_frame_m')
        if isinstance(frame, dict):
            out['measured_forward'] = _num(frame.get('forward_m'))
        orientation = measured.get('orientation_rad')
        if isinstance(orientation, dict):
            out['measured_yaw'] = _num(orientation.get('yaw_rad'))
    predicted = value.get('predicted_residual')
    if isinstance(predicted, dict):
        out['predicted_norm'] = _num(predicted.get('position_norm_m'))
    out['predicted_inside'] = value.get('predicted_inside')
    out['binding'] = _binding_text(value.get('binding_constraint'))
    if value.get('motion_commanded') is not False:
        out['note'] = ('motion_commanded is %r, not False'
                       % (value.get('motion_commanded'),))
        return out
    if verdict == 'already_inside':
        out['status'] = 'inside'
        return out
    if verdict == 'infeasible':
        out['status'] = 'infeasible'
        return out
    if verdict == 'undetermined':
        out['status'] = 'undetermined'
        out['note'] = ('a measured quantity is unavailable: %r'
                       % (value.get('unavailable_reason'),))
        return out
    if verdict != 'corrective_step':
        out['note'] = 'unknown verdict %r' % (verdict,)
        return out
    if out['predicted_inside'] is not True:
        out['note'] = 'corrective_step without predicted_inside true'
        return out
    if value.get('actuator') not in ('base_step', 'joint4',
                                     'base_and_joint4'):
        out['note'] = ('actuator %r cannot execute a corrective_step'
                       % (value.get('actuator'),))
        return out
    step = value.get('base_step')
    if not isinstance(step, dict):
        out['note'] = 'no base_step object'
        return out
    numbers = {}
    for key in _STEP_KEYS:
        number = _num(step.get(key))
        cap = _num(caps.get(key))
        if number is None:
            out['note'] = 'base_step %s is missing' % key
            return out
        if cap is None or cap <= 0.0:
            out['note'] = 'no usable declared cap for %s' % key
            return out
        if abs(number) > cap + 1e-6:
            out['note'] = ('base_step %s %.4f is outside the declared cap '
                           '%.4f' % (key, number, cap))
            return out
        numbers[key] = number
    lift_target = None
    raw_lift = value.get('joint4_target_m')
    if raw_lift is not None:
        lift_target = _num(raw_lift)
        if (lift_target is None or lift_target < _J4_LO - 1e-6
                or lift_target > _J4_HI + 1e-6):
            out['note'] = ('joint4_target_m %r is outside the move_lift '
                           'travel' % (raw_lift,))
            return out
        lift_target = min(max(lift_target, _J4_LO), _J4_HI)
    out['forward'] = numbers['forward_m']
    out['lateral'] = numbers['lateral_m']
    out['yaw'] = numbers['delta_yaw_rad']
    out['lift_target'] = lift_target
    out['status'] = 'step'
    return out


def residual_step(*, plan, point, tag, tools, alias, do_call, log, tcp, base,
                  joint4, nav, lift_fn, solved, motion_ok, elapsed, halted,
                  result, caps, limits, deadline, max_steps, budget):
    '''One measured-residual base/lift step toward point, then re-measure.

    Returns None when no step was attempted, else a decision dict with status
    in {inside, stepped, stalled, infeasible, undetermined, rejected} and
    error = the RE-MEASURED TCP residual in metres (None when that
    re-measurement is unavailable). error is an observation; the model
    prediction is never reported as one.
    '''
    if tools is None:
        return None
    if halted() or not motion_ok():
        return None
    if elapsed() >= float(deadline):
        log('%s: no residual step after the %.0f s window'
            % (tag, float(deadline)))
        return None
    steps = int(budget.get('steps', 0) or 0)
    if steps >= int(max_steps):
        log('%s: residual-step budget spent (%d); keeping the measured path'
            % (tag, steps))
        return None
    arm = int(plan['arm'])
    target = _vec(point, 3)
    quat = _vec(plan.get('q_wxyz'), 4)
    if target is None or quat is None:
        log('%s: no requested seat pose; the closure planner cannot decide'
            % tag)
        return None
    frame = base()
    if not isinstance(frame, dict) or frame.get('yaw') is None:
        log('%s: no measured base yaw; the closure planner has no frame' % tag)
        return None
    here = tcp(arm)
    if not isinstance(here, dict) or here.get('pos') is None:
        log('%s: no measured TCP pose; the closure planner cannot decide' % tag)
        return None
    try:
        inputs = closure_inputs(target, quat, arm, here.get('pos'),
                                wxyz(here.get('quat')), frame.get('pos'),
                                frame.get('yaw'), joint4(), limits, caps)
    except Exception as exc:  # noqa: BLE001 - a bad public read is evidence
        log('%s: could not build the closure input (%r)' % (tag, exc))
        return None
    decided = None
    lifted = False
    try:
        context = tools.latest_observation()
        with tools.effect(context) as scope:
            value = scope.call(alias, inputs=inputs)
            decided = read_closure(value, caps)
            budget['verdict'] = decided['verdict']
            log('%s: seat-closure verdict %s, measured %s m (%s m forward), '
                'yaw %s rad, predicted %s m, inside=%s, binding %s%s'
                % (tag, decided['verdict'], _text(decided['measured_norm']),
                   _text(decided['measured_forward']),
                   _text(decided['measured_yaw']),
                   _text(decided['predicted_norm']),
                   decided['predicted_inside'], decided['binding'],
                   '' if not decided['note'] else ' [' + decided['note'] + ']'))
            if decided['status'] == 'inside':
                log('%s: the measured TCP pose is already inside the '
                    'published seat gates; no command' % tag)
                return {'status': 'inside', 'nav': False, 'lift': False,
                        'error': None}
            if decided['status'] != 'step':
                log('%s: no command for a %s answer'
                    % (tag, decided['status']))
                return {'status': decided['status'], 'nav': False,
                        'lift': False, 'error': None}
            budget['steps'] = steps + 1
            result['residual_steps'] = steps + 1
            notes = result.get('notes')
            if isinstance(notes, list):
                notes.append('residual_step')
            command = {'forward': decided['forward'],
                       'lateral': decided['lateral'], 'yaw': decided['yaw']}
            after, moved, turned, ok = nav(frame, command, tag + '-step')
            moved = 0.0 if moved is None else float(moved)
            turned = 0.0 if turned is None else float(turned)
            if decided['lift_target'] is not None:
                lifted = bool(do_call(tag + '-lift', lift_fn,
                                      decided['lift_target'], 120))
                try:
                    solved.clear()
                except Exception:
                    pass
                log('%s: move_lift(%.3f m) -> %s'
                    % (tag, decided['lift_target'], lifted))
            if (not ok) and moved < 0.002 and turned < 0.02:
                log('%s: the base did not advance on the bounded step; not '
                    'retrying at this standoff' % tag)
                return {'status': 'stalled', 'nav': False, 'lift': lifted,
                        'error': None}
            if after is None and not lifted:
                return {'status': 'stalled', 'nav': False, 'lift': False,
                        'error': None}
    except Exception as exc:  # noqa: BLE001 - a tool error is evidence
        log('%s: seat-closure call failed (%r); keeping the measured path'
            % (tag, exc))
        return None
    now = tcp(arm)
    prediction = None if decided is None else decided['predicted_norm']
    if not isinstance(now, dict) or now.get('pos') is None:
        log('%s: no TCP reading after the residual step; the shortfall is '
            'unknown' % tag)
        return {'status': 'stepped', 'nav': True, 'lift': lifted,
                'error': None}
    error = None
    try:
        delta = [float(p) - float(q)
                 for p, q in zip(list(now['pos'])[:3], target)]
        error = math.sqrt(sum(item * item for item in delta))
    except Exception:
        error = None
    log('%s: residual re-measured after the step: %s m (the prediction was '
        '%s m)' % (tag, _text(error), _text(prediction)))
    return {'status': 'stepped', 'nav': True, 'lift': lifted, 'error': error}
