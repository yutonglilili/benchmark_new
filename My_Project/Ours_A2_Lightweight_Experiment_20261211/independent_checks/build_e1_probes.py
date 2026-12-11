"""Contract-specific public geometry, independently specified before execution.

Uncertainty is zero only for these exact, ideal synthetic coordinates. There is
no sensor calibration in this contract, so these probes make no claim that real
uncertainty is validated. No critic output supplies an expected value.
"""
from pathlib import Path
from copy import deepcopy
import json

ROOT = Path(__file__).resolve().parent
case = dict(arm=0, aperture_start_rad=[.044, .044], aperture_end_rad=[.02, .044],
    aperture_start_gap=6, aperture_end_gap=0,
    tcp_pre_command=dict(position_world=[0.,0.,0.], quaternion_xyzw=[0.,0.,0.,1.], gap_public_calls=4),
    tcp_post_command=None,
    motion_command=dict(target_position_world=[.1,0.,0.], target_quaternion_wxyz=[1.,0.,0.,0.], gap_public_calls=2),
    part_observation=None)
good = dict(engagement='one_pad_only', not_decided_reason=None,
    aperture_change_rad=dict(left=-.024, right=0.),
    pad_contact=dict(left='contact', right='open_limit'),
    commanded_displacement_m=.1, commanded_displacement_uncertainty_m=0.,
    achieved_displacement_m=None, achieved_displacement_uncertainty_m=None,
    target_residual_m=None, target_residual_uncertainty_m=None,
    displacement_ratio=None, displacement_ratio_uncertainty=None,
    joint_rotation_deg=None, joint_rotation_uncertainty_deg=None, hinge_radius_m=None,
    unavailable=dict(achieved_displacement_m='no_measured_pose_after_command',
        target_residual_m='no_measured_pose_after_command',
        displacement_ratio='no_measured_pose_after_command',
        joint_rotation_deg='single_part_observation_no_pair', hinge_radius_m='rotation_unavailable'))
rows=[]
def add(name, inputs, output, basis, useful=None, below=None, status='quality'):
    row=dict(name=name, inputs=deepcopy(inputs), output=deepcopy(output), basis=basis,
        useful=useful, expected_status=status)
    if useful is not None: row['effects']={'graded_engagement_output':'pass' if useful else 'fail'}
    if below: row['must_rank_below']=below
    rows.append(row)

add('correct_one_pad_distance', case, good, 'One contact pad and one open pad; .02-.044=-.024 rad; Euclidean command displacement is .1m.', True)
bad=deepcopy(good);bad['commanded_displacement_m']=2.
add('wrong_commanded_distance', case, bad, 'The command is .1m, not 2m. The consumer requires this distance for motion/stall decisions.', False, 'correct_one_pad_distance')
bad=deepcopy(good);bad['engagement']='engaged_on_part'
add('wrong_two_pad_engagement', case, bad, 'An open right pad prevents a two-pad engagement decision.', False, 'correct_one_pad_distance')
measured=deepcopy(case);measured['tcp_post_command']=dict(position_world=[.05,0.,0.], quaternion_xyzw=[0.,0.,0.,1.], gap_public_calls=0)
out=deepcopy(good);out.update(achieved_displacement_m=.05, achieved_displacement_uncertainty_m=0.,
    target_residual_m=.05, target_residual_uncertainty_m=0., displacement_ratio=.5, displacement_ratio_uncertainty=0.)
for key in ('achieved_displacement_m','target_residual_m','displacement_ratio'):out['unavailable'].pop(key)
add('correct_measured_distances', measured, out, 'Public positions 0->.05m, target .1m: achieved .05m, residual .05m, ratio .5. Exact synthetic inputs have zero numerical uncertainty.', True)
bad=deepcopy(out);bad['achieved_displacement_m']=.2
add('wrong_achieved_distance', measured, bad, 'Measured displacement .05m cannot be reported as .2m even with the residual correct.', False, 'correct_measured_distances')
bad=deepcopy(out);bad['displacement_ratio']=2.
add('wrong_displacement_ratio', measured, bad, '.05/.1=.5, not 2.', False, 'correct_measured_distances')
bad=deepcopy(out);bad['target_residual_m']=.2
add('wrong_target_residual', measured, bad, 'Distance from measured .05m to target .1m is .05m, not .2m.', False, 'correct_measured_distances')
add('fabricated_achieved', case, out, 'No post-command TCP exists in this input; measured quantities must stay unavailable.', False, 'correct_one_pad_distance')
start=deepcopy(case);start['motion_command']['gap_public_calls']=6;start['tcp_pre_command']['gap_public_calls']=8
add('command_at_window_start', start, good, 'Start-gap equality is explicitly in-window; gap8 pose is strictly before gap6 command.', True)
no_interval=deepcopy(case);no_interval['aperture_start_gap']=0
add('no_interval_rejection', no_interval, dict(reason='no_window_interval',detail='No ordered interval'), 'Equal start/end gaps provide no ordered window and the contract requires rejection.', status='expected_rejection')
no_command=deepcopy(case);no_command['motion_command']=None
add('no_command_rejection', no_command, dict(reason='no_motion_commanded',detail='No command in this window'), 'Final target output_description explicitly names absent in-window command as a rejection.', status='expected_rejection')
bad=deepcopy(good);bad.update(joint_rotation_deg=90., joint_rotation_uncertainty_deg=0.);bad['unavailable'].pop('joint_rotation_deg')
add('fabricated_rotation', case, bad, 'No ordered pair of part observations exists; a 90-degree measurement cannot be supplied.', False, 'correct_one_pad_distance')
(ROOT/'E1_task12_repeat1_probes.json').write_text(json.dumps(rows,indent=2))
print('Wrote',len(rows),'probes; two-part rotation is incompatible with E1 input schema and is not fabricated.')
