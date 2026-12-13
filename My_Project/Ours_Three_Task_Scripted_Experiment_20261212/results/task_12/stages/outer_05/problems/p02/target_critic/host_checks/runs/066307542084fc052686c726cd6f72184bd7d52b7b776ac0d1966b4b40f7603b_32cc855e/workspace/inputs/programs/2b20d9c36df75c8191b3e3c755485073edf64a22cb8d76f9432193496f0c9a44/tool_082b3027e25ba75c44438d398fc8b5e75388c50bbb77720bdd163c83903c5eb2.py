import math


def _num(value):
    if value is None or isinstance(value, (bool, str, bytes)):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _vec(value, size):
    if value is None or isinstance(value, (str, bytes)):
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != size:
        return None
    values = []
    for item in items:
        number = _num(item)
        if number is None:
            return None
        values.append(number)
    return values


def _band(angle, closed, opened, ctol, otol):
    if angle is None:
        return 'unknown'
    if angle <= closed + ctol:
        return 'closed_limit'
    if angle >= opened - otol:
        return 'open_limit'
    return 'obstructed'


def _tag(observation):
    if isinstance(observation, dict):
        label = observation.get('track_id')
        if isinstance(label, str) and label:
            return label
    return None


def _snapshot(raw):
    if not isinstance(raw, dict):
        return None
    position = _vec(raw.get('tcp_position_m'), 3)
    quaternion = _vec(raw.get('tcp_quaternion_xyzw'), 4)
    if position is None or quaternion is None:
        position = None
        quaternion = None
    elif not any(abs(c) > 0.0 for c in quaternion):
        position = None
        quaternion = None
    bar = raw.get('bar_observation')
    bar = bar if isinstance(bar, dict) else None
    contact_a = raw.get('pad_a_contact')
    contact_b = raw.get('pad_b_contact')
    return {
        'angle_a': _num(raw.get('pad_a_angle_rad')),
        'angle_b': _num(raw.get('pad_b_angle_rad')),
        'contact_a': contact_a if isinstance(contact_a, bool) else None,
        'contact_b': contact_b if isinstance(contact_b, bool) else None,
        'position': position,
        'quaternion': quaternion,
        'sigma': _num(raw.get('tcp_position_sigma_m')),
        'timestamp': _num(raw.get('timestamp_s')),
        'bar_time': _num(raw.get('bar_observation_time_s')),
        'center': _vec(bar.get('center_m'), 3) if bar else None,
        'axis': _vec(bar.get('axis_unit'), 3) if bar else None,
        'radius': _num(bar.get('radius_m')) if bar else None,
        'center_sigma': _num(bar.get('center_sigma_m')) if bar else None,
        'radius_sigma': _num(bar.get('radius_sigma_m')) if bar else None,
        'track': _tag(bar),
    }


_REASON_KEYS = (
    'pad_a_aperture_rad', 'pad_b_aperture_rad', 'pad_a_gap_m', 'pad_b_gap_m',
    'aperture_margin_rad', 'aperture_margin_m', 'pad_a_aperture_change_rad',
    'pad_b_aperture_change_rad', 'tcp_motion_m', 'obstructed_pad_count',
    'bar_offset_along_axis_m', 'bar_offset_along_axis_sigma_m',
    'bar_offset_perp_axis_m', 'bar_offset_perp_axis_sigma_m',
    'escape_margin_m', 'escape_margin_sigma_m', 'escape_ratio', 'escape_ratio_sigma',
    'commanded_pad_a_rad', 'commanded_pad_b_rad', 'bar_age_s', 'sample_time_s',
)


class _Estimator:

    def __init__(self, inputs):
        inputs = inputs if isinstance(inputs, dict) else {}
        limits = inputs.get('pad_limits_rad')
        limits = limits if isinstance(limits, dict) else {}
        closed = _num(limits.get('closed_rad'))
        opened = _num(limits.get('open_rad'))
        resolution = _num(limits.get('aperture_resolution_rad'))
        self.closed = 0.0 if closed is None else closed
        self.opened = 0.0 if opened is None else opened
        resolution = 0.0 if resolution is None else resolution
        self.ctol = max(0.001, resolution)
        self.otol = max(0.0005, resolution)
        self.now = _snapshot(inputs.get('sampled')) or {}
        self.before = _snapshot(inputs.get('previous'))
        gains = inputs.get('pad_gap_calibration_m_per_rad')
        gains = gains if isinstance(gains, dict) else {}
        self.gain_a = _num(gains.get('pad_a'))
        self.gain_b = _num(gains.get('pad_b'))
        commanded = inputs.get('commanded_pad_aperture_rad')
        commanded = commanded if isinstance(commanded, dict) else {}
        self.cmd_a = _num(commanded.get('pad_a'))
        self.cmd_b = _num(commanded.get('pad_b'))
        self._quantities()
        self._geometry()
        self._decision()

    def _quantities(self):
        now = self.now
        before = self.before or {}
        self.band_a = _band(now.get('angle_a'), self.closed, self.opened, self.ctol, self.otol)
        self.band_b = _band(now.get('angle_b'), self.closed, self.opened, self.ctol, self.otol)
        self.ap_a = None if now.get('angle_a') is None else now['angle_a'] - self.closed
        self.ap_b = None if now.get('angle_b') is None else now['angle_b'] - self.closed
        self.prev_band_a = _band(before.get('angle_a'), self.closed, self.opened, self.ctol, self.otol)
        self.prev_band_b = _band(before.get('angle_b'), self.closed, self.opened, self.ctol, self.otol)
        self.held_any = self.prev_band_a == 'obstructed' or self.prev_band_b == 'obstructed'
        self.held_both = self.prev_band_a == 'obstructed' and self.prev_band_b == 'obstructed'
        self.count = None
        if self.ap_a is not None and self.ap_b is not None:
            self.count = int(self.band_a == 'obstructed') + int(self.band_b == 'obstructed')
        self.gap_a = None
        if self.ap_a is not None and self.gain_a is not None:
            self.gap_a = self.ap_a * self.gain_a
        self.gap_b = None
        if self.ap_b is not None and self.gain_b is not None:
            self.gap_b = self.ap_b * self.gain_b
        self.margin_rad = None
        if self.ap_a is not None and self.ap_b is not None:
            self.margin_rad = min(self.ap_a, self.ap_b)
        self.margin_m = None
        if (self.ap_a is not None and self.ap_b is not None
                and self.gain_a is not None and self.gain_b is not None):
            self.margin_m = min(self.ap_a * self.gain_a, self.ap_b * self.gain_b)
        self.change_a = None
        if self.ap_a is not None and before.get('angle_a') is not None:
            self.change_a = self.ap_a - (before['angle_a'] - self.closed)
        self.change_b = None
        if self.ap_b is not None and before.get('angle_b') is not None:
            self.change_b = self.ap_b - (before['angle_b'] - self.closed)
        self.motion = None
        if (now.get('position') is not None and now.get('quaternion') is not None
                and before.get('position') is not None and before.get('quaternion') is not None):
            self.motion = math.sqrt(sum((now['position'][i] - before['position'][i]) ** 2
                                        for i in range(3)))

    def _geometry(self):
        now = self.now
        before = self.before or {}
        self.pose_ok = now.get('position') is not None and now.get('quaternion') is not None
        self.prev_pose_ok = before.get('position') is not None and before.get('quaternion') is not None
        center = now.get('center')
        axis = now.get('axis')
        radius = now.get('radius')
        norm = math.sqrt(sum(c * c for c in axis)) if axis is not None else 0.0
        self.radius = radius
        self.bar_valid = (center is not None and axis is not None and norm > 0.0
                          and radius is not None and 0.001 <= radius <= 0.06)
        self.center_sigma = now.get('center_sigma')
        self.radius_sigma = now.get('radius_sigma')
        self.tcp_sigma = now.get('sigma')
        self.offset_sigma = None
        if self.center_sigma is not None and self.tcp_sigma is not None:
            self.offset_sigma = math.hypot(self.center_sigma, self.tcp_sigma)
        self.track = now.get('track')
        self.prev_track = before.get('track')
        if self.track is not None and self.prev_track is not None:
            self.track_consistent = self.track == self.prev_track
        else:
            self.track_consistent = None
        self.attributable = self.bar_valid and not (self.prev_track is not None
                                                    and self.prev_track != self.track)
        self.along = None
        self.perp = None
        self.axis_y = None
        if self.bar_valid and self.pose_ok:
            x, y, z, w = now['quaternion']
            quat_norm = math.sqrt(x * x + y * y + z * z + w * w)
            x, y, z, w = x / quat_norm, y / quat_norm, z / quat_norm, w / quat_norm
            opening = (2.0 * (x * y - z * w),
                       1.0 - 2.0 * (x * x + z * z),
                       2.0 * (y * z + x * w))
            unit = [c / norm for c in axis]
            delta = [center[i] - now['position'][i] for i in range(3)]
            self.along = sum(delta[i] * unit[i] for i in range(3))
            self.axis_y = sum(unit[i] * opening[i] for i in range(3))
            self.perp = sum(delta[i] * opening[i] for i in range(3)) - self.along * self.axis_y
        self.geometry_missing = not self.bar_valid
        self.correspondence_missing = (self.prev_track is not None
                                       and self.prev_track != self.track)
        self.pose_missing = not self.pose_ok
        self.parallel_bad = self.axis_y is not None and abs(self.axis_y) > 0.985

    def _base(self):
        if self.geometry_missing:
            return 'bar_geometry_missing'
        if self.correspondence_missing:
            return 'bar_correspondence_unavailable'
        if self.pose_missing:
            return 'tcp_pose_missing'
        return None

    def _decision(self):
        base = self._base()
        self.reason_along = base
        self.reason_perp = base
        if self.reason_perp is None and self.parallel_bad:
            self.reason_perp = 'bar_axis_parallel_to_gap'
        self.reason_along_sigma = base
        if self.reason_along_sigma is None:
            if self.center_sigma is None:
                self.reason_along_sigma = 'bar_geometry_uncertainty_missing'
            elif self.tcp_sigma is None:
                self.reason_along_sigma = 'tcp_position_uncertainty_missing'
        self.reason_perp_sigma = self.reason_perp
        if self.reason_perp_sigma is None:
            if self.center_sigma is None:
                self.reason_perp_sigma = 'bar_geometry_uncertainty_missing'
            elif self.tcp_sigma is None:
                self.reason_perp_sigma = 'tcp_position_uncertainty_missing'
        self.along_value = self.along if self.reason_along is None else None
        self.along_sigma = self.offset_sigma if self.reason_along_sigma is None else None
        self.perp_value = self.perp if self.reason_perp is None else None
        self.perp_sigma = self.offset_sigma if self.reason_perp_sigma is None else None
        self.escape_margin = None
        self.escape_ratio = None
        if self.reason_perp is None:
            self.escape_margin = 2.0 * self.radius - abs(self.perp)
            self.escape_ratio = abs(self.perp) / self.radius
        self.reason_sigma = self.reason_perp_sigma
        self.margin_sigma = None
        self.ratio_sigma = None
        if self.reason_sigma is None:
            if self.radius_sigma is None:
                self.reason_sigma = 'bar_radius_uncertainty_missing'
            else:
                self.margin_sigma = math.hypot(self.offset_sigma, 2.0 * self.radius_sigma)
                self.ratio_sigma = math.sqrt(
                    (self.offset_sigma / self.radius) ** 2
                    + (abs(self.perp) * self.radius_sigma / (self.radius * self.radius)) ** 2)
        self.sample_time = self.now.get('timestamp')
        bar_time = self.now.get('bar_time')
        self.bar_age = None
        if self.sample_time is None:
            self.reason_age = 'timestamp_missing'
        elif bar_time is None:
            self.reason_age = 'bar_time_missing'
        else:
            self.bar_age = self.sample_time - bar_time
            self.reason_age = None

    def _state(self):
        facts = {
            'angle_missing': self.now.get('angle_a') is None or self.now.get('angle_b') is None,
            'count': self.count,
            'held_any': self.held_any,
            'held_both': self.held_both,
            'geometry_escape': (self.attributable and self.axis_y is not None
                                and abs(self.axis_y) <= 0.985
                                and self.escape_ratio is not None
                                and self.escape_ratio >= 2.0),
            'rate_escape': (self.held_both and self.motion is not None and self.motion >= 0.005
                            and ((self.change_a is not None and self.change_a <= -0.0005)
                                 or (self.change_b is not None and self.change_b <= -0.0005))),
        }
        rules = (
            (lambda: facts['angle_missing'], 'unknown', 'finger_telemetry_missing'),
            (lambda: facts['count'] == 0 and facts['held_any'],
             'escaped', 'no_pad_obstructed_after_prior_obstruction'),
            (lambda: facts['count'] == 0,
             'unloaded', 'no_pad_obstructed_without_prior_obstruction'),
            (lambda: facts['count'] == 1 and facts['held_both'],
             'sliding', 'one_pad_stroke_end_after_both_obstructed'),
            (lambda: facts['count'] in (1, 2) and facts['geometry_escape'],
             'sliding', 'bar_axis_beyond_pad_face'),
            (lambda: facts['count'] == 1,
             'unknown', 'one_pad_obstructed_without_prior_engagement'),
            (lambda: facts['rate_escape'], 'sliding', 'aperture_narrowed_with_tcp_advance'),
            (lambda: True, 'engaged', 'both_pads_obstructed'),
        )
        for condition, state, reason in rules:
            if condition():
                return state, reason
        return 'unknown', 'finger_telemetry_missing'

    def _basis(self):
        contact_a = self.now.get('contact_a')
        contact_b = self.now.get('contact_b')
        if self.now.get('angle_a') is None or self.now.get('angle_b') is None:
            return None
        if (contact_a is not None and contact_b is not None
                and contact_a == (self.band_a == 'obstructed')
                and contact_b == (self.band_b == 'obstructed')):
            return 'measured_contact'
        return 'inferred_geometry'

    def result(self):
        state, state_reason = self._state()
        reasons = dict((key, None) for key in _REASON_KEYS)
        reasons['pad_a_aperture_rad'] = None if self.ap_a is not None else 'finger_telemetry_missing'
        reasons['pad_b_aperture_rad'] = None if self.ap_b is not None else 'finger_telemetry_missing'
        if self.ap_a is None:
            reasons['pad_a_gap_m'] = 'finger_telemetry_missing'
        elif self.gain_a is None:
            reasons['pad_a_gap_m'] = 'pad_gap_calibration_missing'
        if self.ap_b is None:
            reasons['pad_b_gap_m'] = 'finger_telemetry_missing'
        elif self.gain_b is None:
            reasons['pad_b_gap_m'] = 'pad_gap_calibration_missing'
        reasons['aperture_margin_rad'] = (None if self.margin_rad is not None
                                          else 'finger_telemetry_missing')
        if self.ap_a is None or self.ap_b is None:
            reasons['aperture_margin_m'] = 'finger_telemetry_missing'
        elif self.gain_a is None or self.gain_b is None:
            reasons['aperture_margin_m'] = 'pad_gap_calibration_missing'
        if self.ap_a is None:
            reasons['pad_a_aperture_change_rad'] = 'finger_telemetry_missing'
        elif self.change_a is None:
            reasons['pad_a_aperture_change_rad'] = 'previous_finger_telemetry_missing'
        if self.ap_b is None:
            reasons['pad_b_aperture_change_rad'] = 'finger_telemetry_missing'
        elif self.change_b is None:
            reasons['pad_b_aperture_change_rad'] = 'previous_finger_telemetry_missing'
        if not self.pose_ok:
            reasons['tcp_motion_m'] = 'tcp_pose_missing'
        elif not self.prev_pose_ok:
            reasons['tcp_motion_m'] = 'previous_tcp_pose_missing'
        reasons['obstructed_pad_count'] = (None if self.count is not None
                                           else 'finger_telemetry_missing')
        reasons['bar_offset_along_axis_m'] = self.reason_along
        reasons['bar_offset_along_axis_sigma_m'] = self.reason_along_sigma
        reasons['bar_offset_perp_axis_m'] = self.reason_perp
        reasons['bar_offset_perp_axis_sigma_m'] = self.reason_perp_sigma
        reasons['escape_margin_m'] = self.reason_perp
        reasons['escape_margin_sigma_m'] = self.reason_sigma
        reasons['escape_ratio'] = self.reason_perp
        reasons['escape_ratio_sigma'] = self.reason_sigma
        reasons['commanded_pad_a_rad'] = (None if self.cmd_a is not None
                                          else 'commanded_aperture_missing')
        reasons['commanded_pad_b_rad'] = (None if self.cmd_b is not None
                                          else 'commanded_aperture_missing')
        reasons['bar_age_s'] = self.reason_age
        reasons['sample_time_s'] = (None if self.sample_time is not None
                                    else 'timestamp_missing')
        return {
            'state': state,
            'state_reason': state_reason,
            'basis': self._basis(),
            'track_id': self.track,
            'track_consistent': self.track_consistent,
            'pad_a_aperture_rad': self.ap_a,
            'pad_b_aperture_rad': self.ap_b,
            'pad_a_state': self.band_a,
            'pad_b_state': self.band_b,
            'obstructed_pad_count': self.count,
            'contact_pad_a': self.now.get('contact_a'),
            'contact_pad_b': self.now.get('contact_b'),
            'commanded_pad_a_rad': self.cmd_a,
            'commanded_pad_b_rad': self.cmd_b,
            'pad_a_aperture_change_rad': self.change_a,
            'pad_b_aperture_change_rad': self.change_b,
            'tcp_motion_m': self.motion,
            'aperture_margin_rad': self.margin_rad,
            'pad_a_gap_m': self.gap_a,
            'pad_b_gap_m': self.gap_b,
            'aperture_margin_m': self.margin_m,
            'bar_offset_along_axis_m': self.along_value,
            'bar_offset_along_axis_sigma_m': self.along_sigma,
            'bar_offset_perp_axis_m': self.perp_value,
            'bar_offset_perp_axis_sigma_m': self.perp_sigma,
            'escape_margin_m': self.escape_margin,
            'escape_margin_sigma_m': self.margin_sigma,
            'escape_ratio': self.escape_ratio,
            'escape_ratio_sigma': self.ratio_sigma,
            'bar_age_s': self.bar_age,
            'sample_time_s': self.sample_time,
            'unavailable_reason': reasons,
        }


def run(inputs):
    return _Estimator(inputs).result()
