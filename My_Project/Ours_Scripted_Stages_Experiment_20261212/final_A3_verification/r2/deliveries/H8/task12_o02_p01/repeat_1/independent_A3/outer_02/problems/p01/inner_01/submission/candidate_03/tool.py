# Graded pinch / articulated-motion estimator: per-pad transition signatures.
#
# Each pad is described by the (start-state -> end-state) transition it shows and
# that signature is mapped to a category (parked / shut / loaded).  The grade is
# read from the pair of end categories with an explicit release (retraction) veto,
# which keeps the decision independent of where the recorded command fell.  All
# measured quantities are produced by independent attempt methods returning a
# value, an uncertainty and a named reason.  Standard library only, deterministic.

import math

_OPEN_LIMIT = 0.0435
_CLOSED_LIMIT = 0.0015
_SANE_LOW = -1e-6
_SANE_HIGH = 0.05
_SIGMA_APERTURE = 0.0010
_SIGMA_TCP = 0.0050
_SIGMA_PART = 1.5
_SIGMA_TRACKED = 0.0020
_MIN_ROTATION = 0.5
_MIN_CHORD = 0.0050

_UNC_APERTURE = math.sqrt(2.0) * _SIGMA_APERTURE
_UNC_TCP = math.sqrt(2.0) * _SIGMA_TCP
_UNC_PART_PAIR = math.sqrt(2.0) * _SIGMA_PART
_UNC_CHORD = math.sqrt(2.0) * _SIGMA_TRACKED

_OPEN = 'open'
_SHUT = 'shut'
_LOADED = 'loaded'

_SIGNATURE = {
    ('loaded', 'open'): 'released',
    ('open', 'open'): 'parked',
    ('open', 'loaded'): 'loaded_one_side',
    ('open', 'shut'): 'shut_from_park',
    ('shut', 'shut'): 'shut_empty',
    ('shut', 'loaded'): 'seated_loaded',
    ('loaded', 'loaded'): 'carried',
    ('loaded', 'shut'): 'carried_to_stop',
    ('shut', 'open'): 'released_from_stop',
}

_CATEGORY = {
    'released': 'parked',
    'parked': 'parked',
    'loaded_one_side': 'parked',
    'shut_from_park': 'shut',
    'shut_empty': 'shut',
    'released_from_stop': 'shut',
    'seated_loaded': 'loaded',
    'carried': 'loaded',
    'carried_to_stop': 'loaded',
}

_GRADE = {
    ('parked', 'parked'): ('insufficient_evidence', 'no_closure_under_command'),
    ('parked', 'shut'): ('insufficient_evidence', 'contradictory_evidence'),
    ('shut', 'parked'): ('insufficient_evidence', 'contradictory_evidence'),
    ('shut', 'shut'): ('empty_closed', None),
    ('loaded', 'loaded'): ('engaged_on_part', None),
}


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except (OverflowError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _gap(value):
    number = _number(value)
    if number is None or number < 0.0:
        return None
    return number


def _fixed_vector(value, length):
    if not isinstance(value, (list, tuple)) or len(value) != length:
        return None
    numbers = []
    for item in value:
        number = _number(item)
        if number is None:
            return None
        numbers.append(number)
    return numbers


def _quaternion_wxyz(value):
    numbers = _fixed_vector(value, 4)
    if numbers is None:
        return None
    norm = math.sqrt(numbers[0] * numbers[0] + numbers[1] * numbers[1]
                     + numbers[2] * numbers[2] + numbers[3] * numbers[3])
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    return [numbers[0] / norm, numbers[1] / norm, numbers[2] / norm, numbers[3] / norm]


def _yaw(quat):
    w, x, y, z = quat
    return math.degrees(math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))


def _wrap(angle):
    wrapped = math.fmod(angle + 180.0, 360.0)
    if wrapped < 0.0:
        wrapped += 360.0
    wrapped -= 180.0
    if wrapped <= -180.0:
        wrapped += 360.0
    return wrapped


def _quat_angle(quat_a, quat_b):
    dot = abs(quat_a[0] * quat_b[0] + quat_a[1] * quat_b[1]
              + quat_a[2] * quat_b[2] + quat_a[3] * quat_b[3])
    if dot > 1.0:
        dot = 1.0
    return math.degrees(2.0 * math.acos(dot))


def _dist(point_a, point_b):
    dx = point_a[0] - point_b[0]
    dy = point_a[1] - point_b[1]
    dz = point_a[2] - point_b[2]
    return math.sqrt(dx * dx + dy * dy + dz * dz)


def _end_state(reading):
    if reading >= _OPEN_LIMIT:
        return 'open'
    if reading <= _CLOSED_LIMIT:
        return 'shut'
    return 'loaded'


def _quotient(commanded, commanded_unc, achieved, achieved_unc):
    if commanded is None:
        return None, None, 'commanded_displacement_unavailable'
    if achieved is None:
        return None, None, 'achieved_displacement_unavailable'
    if commanded <= 0.0:
        return None, None, 'zero_commanded_displacement'
    term_a = achieved_unc / commanded
    term_b = achieved * commanded_unc / (commanded * commanded)
    value = achieved / commanded
    unc = math.sqrt(term_a * term_a + term_b * term_b)
    if not math.isfinite(value) or not math.isfinite(unc):
        return None, None, 'zero_commanded_displacement'
    return value, unc, None


class _Window(object):

    def __init__(self, inputs):
        data = inputs if isinstance(inputs, dict) else {}
        command_value = data.get('motion_command')
        self.command_present = command_value is not None
        self.command_gap = None
        self.command_target = None
        if isinstance(command_value, dict):
            self.command_gap = _gap(command_value.get('gap_public_calls'))
            self.command_target = _fixed_vector(command_value.get('target_position_world'), 3)
        self.start_gap = _gap(data.get('aperture_start_gap'))
        self.start = self._readings(data.get('aperture_start_rad'))
        self.end = self._readings(data.get('aperture_end_rad'))
        self.tcp_raw = data.get('tcp_samples')
        self.part_raw = data.get('part_samples')
        self.tcp = self._tcp_points(self.tcp_raw)
        self.parts = self._part_points(self.part_raw)

    @staticmethod
    def _readings(raw):
        if not isinstance(raw, (list, tuple)) or len(raw) != 2:
            return [None, None]
        return [_number(raw[0]), _number(raw[1])]

    @staticmethod
    def _tcp_points(raw):
        points = []
        if isinstance(raw, (list, tuple)):
            for item in raw:
                if not isinstance(item, dict):
                    continue
                position = _fixed_vector(item.get('position_world'), 3)
                gap = _gap(item.get('gap_public_calls'))
                if position is not None and gap is not None:
                    points.append({'gap': gap, 'position': position})
        return points

    @staticmethod
    def _part_points(raw):
        points = []
        if isinstance(raw, (list, tuple)):
            for item in raw:
                if not isinstance(item, dict):
                    continue
                feature = item.get('tracked_feature_id')
                points.append({
                    'gap': _gap(item.get('gap_public_calls')),
                    'quat': _quaternion_wxyz(item.get('quaternion_wxyz')),
                    'point': _fixed_vector(item.get('tracked_point_world'), 3),
                    'feature': feature if isinstance(feature, str) else None,
                })
        return points

    @staticmethod
    def _count(raw):
        return len(raw) if isinstance(raw, (list, tuple)) else 0

    def grade(self):
        readings = [self.start[0], self.start[1], self.end[0], self.end[1]]
        if any(reading is None for reading in readings):
            return 'insufficient_evidence', 'aperture_unavailable'
        for reading in readings:
            if reading < _SANE_LOW or reading > _SANE_HIGH:
                return 'insufficient_evidence', 'contradictory_evidence'
        if self.start_gap is None or self.start_gap < 1:
            return 'insufficient_evidence', 'contradictory_evidence'
        if not self.command_present:
            return 'insufficient_evidence', 'no_motion_commanded'
        signatures = []
        for pad in (0, 1):
            signatures.append(_SIGNATURE[(_end_state(self.start[pad]), _end_state(self.end[pad]))])
        if 'released' in signatures:
            return 'slipping', None
        categories = (_CATEGORY[signatures[0]], _CATEGORY[signatures[1]])
        decided = _GRADE.get(categories)
        if decided is not None:
            return decided
        if 'loaded' in categories:
            return 'one_pad_only', None
        return 'insufficient_evidence', 'contradictory_evidence'

    def aperture_changes(self):
        measured = []
        for pad in (0, 1):
            before = self.start[pad]
            after = self.end[pad]
            if before is None or after is None:
                measured.append((None, None, 'aperture_reading_missing'))
            elif (before < _SANE_LOW or before > _SANE_HIGH
                    or after < _SANE_LOW or after > _SANE_HIGH):
                measured.append((None, None, 'aperture_reading_out_of_range'))
            else:
                measured.append((after - before, _UNC_APERTURE, None))
        return measured[0], measured[1]

    def command_displacement(self):
        if not self.command_present:
            return None, None, 'no_motion_command'
        if self.command_gap is None:
            return None, None, 'command_gap_unknown'
        if self.command_target is None:
            return None, None, 'no_motion_command'
        if self._count(self.tcp_raw) == 0 or not self.tcp:
            return None, None, 'no_tcp_sample'
        if self.start_gap is None:
            return None, None, 'tcp_sample_outside_window'
        window = [point for point in self.tcp if point['gap'] <= self.start_gap]
        window.sort(key=lambda point: point['gap'])
        if not window:
            return None, None, 'tcp_sample_outside_window'
        for point in window:
            if point['gap'] > self.command_gap:
                return _dist(self.command_target, point['position']), _UNC_TCP, None
        return None, None, 'tcp_sample_not_before_command'

    def achieved_displacement(self):
        count = self._count(self.tcp_raw)
        if count == 0:
            return None, None, 'no_tcp_sample'
        if count == 1:
            return None, None, 'single_tcp_sample'
        window = [point for point in self.tcp
                  if self.start_gap is None or point['gap'] <= self.start_gap]
        window.sort(key=lambda point: point['gap'])
        if len(window) < 2:
            return None, None, 'tcp_samples_not_ordered'
        if window[0]['gap'] == window[-1]['gap']:
            return None, None, 'tcp_samples_not_ordered'
        return _dist(window[0]['position'], window[-1]['position']), _UNC_TCP, None

    def rotation(self):
        count = self._count(self.part_raw)
        if count == 0:
            return None, None, 'no_part_sample', None, None
        if count == 1:
            return None, None, 'single_part_sample', None, None
        orderable = [point for point in self.parts if point['gap'] is not None]
        orderable.sort(key=lambda point: point['gap'])
        if len(orderable) < 2:
            return None, None, 'part_samples_not_ordered', None, None
        latest = orderable[0]
        earliest = orderable[-1]
        if latest['gap'] == earliest['gap']:
            return None, None, 'part_samples_not_ordered', None, None
        if earliest['quat'] is None or latest['quat'] is None:
            return None, None, 'part_orientation_unavailable', None, None
        delta = _wrap(_yaw(latest['quat']) - _yaw(earliest['quat']))
        tilt = _quat_angle(earliest['quat'], latest['quat']) - abs(delta)
        if tilt < 0.0:
            tilt = 0.0
        unc = math.sqrt(_UNC_PART_PAIR * _UNC_PART_PAIR + (0.25 * tilt) * (0.25 * tilt))
        return delta, unc, None, earliest, latest

    def hinge(self, rotation, rotation_unc, earliest, latest):
        if self._count(self.part_raw) == 0:
            return None, None, 'no_part_sample'
        if rotation is None or earliest is None or latest is None:
            return None, None, 'rotation_unavailable'
        if (earliest['point'] is None or latest['point'] is None
                or earliest['feature'] is None or latest['feature'] is None):
            return None, None, 'no_tracked_material_point'
        if earliest['feature'] != latest['feature']:
            return None, None, 'tracked_feature_mismatch'
        if abs(rotation) < _MIN_ROTATION:
            return None, None, 'rotation_below_resolution'
        chord = _dist(earliest['point'], latest['point'])
        if chord < _MIN_CHORD:
            return None, None, 'chord_below_resolution'
        theta = math.radians(abs(rotation))
        half = 0.5 * theta
        sine = math.sin(half)
        if sine <= 0.0:
            return None, None, 'rotation_below_resolution'
        sigma_theta = math.radians(rotation_unc) if rotation_unc is not None else 0.0
        radius = chord / (2.0 * sine)
        term_a = _UNC_CHORD / (2.0 * sine)
        term_b = chord * math.cos(half) * sigma_theta / (4.0 * sine * sine)
        unc = math.sqrt(term_a * term_a + term_b * term_b)
        if not math.isfinite(radius) or not math.isfinite(unc):
            return None, None, 'chord_below_resolution'
        return radius, unc, None

    def result(self):
        engagement, reason = self.grade()
        left, right = self.aperture_changes()
        commanded, commanded_unc, commanded_reason = self.command_displacement()
        achieved, achieved_unc, achieved_reason = self.achieved_displacement()
        ratio, ratio_unc, ratio_reason = _quotient(commanded, commanded_unc, achieved, achieved_unc)
        rotation, rotation_unc, rotation_reason, earliest, latest = self.rotation()
        radius, radius_unc, radius_reason = self.hinge(rotation, rotation_unc, earliest, latest)
        output = {}
        output['engagement'] = engagement
        output['not_decided_reason'] = reason if engagement == 'insufficient_evidence' else None
        output['aperture_change_rad'] = {'left': left[0], 'right': right[0]}
        output['aperture_change_uncertainty_rad'] = {'left': left[1], 'right': right[1]}
        output['commanded_displacement_m'] = commanded
        output['commanded_displacement_uncertainty_m'] = commanded_unc
        output['achieved_displacement_m'] = achieved
        output['achieved_displacement_uncertainty_m'] = achieved_unc
        output['displacement_ratio'] = ratio
        output['displacement_ratio_uncertainty'] = ratio_unc
        output['joint_rotation_deg'] = rotation
        output['joint_rotation_uncertainty_deg'] = rotation_unc
        output['hinge_radius_m'] = radius
        output['hinge_radius_uncertainty_m'] = radius_unc
        output['unavailable_reason'] = {
            'aperture_change_left': left[2],
            'aperture_change_right': right[2],
            'commanded_displacement': commanded_reason,
            'achieved_displacement': achieved_reason,
            'displacement_ratio': ratio_reason,
            'joint_rotation': rotation_reason,
            'hinge_radius': radius_reason,
        }
        return output


def run(inputs):
    return _Window(inputs).result()
