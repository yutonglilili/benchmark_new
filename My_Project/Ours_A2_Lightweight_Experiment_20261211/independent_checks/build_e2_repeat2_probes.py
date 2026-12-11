"""Independent geometry for the final E2 repeat2 contract.

Uncertainty controls use the publicly frozen resolution/noise assumptions, not
critic-returned values; this does not verify real sensor calibration.
"""
from pathlib import Path
from copy import deepcopy
import json,math
ROOT=Path(__file__).resolve().parent
c=json.loads((ROOT.parent/'accepted/E2_task12_o02_p01_repeat_2_target_critic/critic.json').read_text())
sigma=math.sqrt(2)*c['parameters']['pose_resolution_m']
case=dict(arm=0,aperture_start_rad=[.044,.044],aperture_end_rad=[.02,.044],aperture_start_gap=6,aperture_end_gap=0,
    tcp_start=dict(position_world=[0.,0.,0.],quaternion_xyzw=[0.,0.,0.,1.],gap_public_calls=4),tcp_end=None,
    motion_command=dict(target_position_world=[.1,0.,0.],target_quaternion_wxyz=[1.,0.,0.,0.],gap_public_calls=2),part_start=None,part_end=None)
good=dict(engagement='one_pad_only',not_decided_reason=None,pad_state=dict(left='deflected_part',right='open_limit'),
    aperture_change_rad=dict(left=-.024,right=0.),aperture_change_reason=None,
    commanded_displacement_m=.1,commanded_displacement_uncertainty_m=sigma,commanded_displacement_reason=None,
    achieved_displacement_m=None,achieved_displacement_uncertainty_m=None,achieved_displacement_reason='single_tcp_sample',
    displacement_ratio=None,displacement_ratio_reason='achieved_unavailable',
    joint_rotation_deg=None,joint_rotation_uncertainty_deg=None,joint_rotation_reason='part_not_observable',
    hinge_radius_m=None,hinge_radius_reason='unidentifiable_from_single_window')
rows=[]
def add(name,inputs,output,basis,useful,below=None):
    row=dict(name=name,inputs=deepcopy(inputs),output=deepcopy(output),basis=basis,useful=useful,effects={'grade_window':'pass' if useful else 'fail'})
    if below:row['must_rank_below']=below
    rows.append(row)
add('correct_one_pad_distance',case,good,'Left pad is deflected and right open; change -.024 rad and target distance .1m. Positive uncertainty is a declared resolution control, not calibrated evidence.',True)
bad=deepcopy(good);bad['commanded_displacement_m']=2.
add('wrong_commanded_distance',case,bad,'The target is .1m from the measured start, not 2m.',False,'correct_one_pad_distance')
bad=deepcopy(good);bad.update(commanded_displacement_m=None,commanded_displacement_uncertainty_m=None,commanded_displacement_reason='no_tcp_sample')
add('omitted_measurable_command',case,bad,'A valid strictly earlier TCP and commanded target are present; a named null must not erase that measurable quantity.',False,'correct_one_pad_distance')
bad=deepcopy(good);bad['engagement']='engaged_on_part'
add('wrong_two_pad_engagement',case,bad,'An open right pad precludes both pads engaged.',False,'correct_one_pad_distance')
measured=deepcopy(case);measured['tcp_end']=dict(position_world=[.05,0.,0.],quaternion_xyzw=[0.,0.,0.,1.],gap_public_calls=1)
out=deepcopy(good);out.update(achieved_displacement_m=.05,achieved_displacement_uncertainty_m=sigma,achieved_displacement_reason=None,displacement_ratio=.5,displacement_ratio_reason=None)
add('correct_measured_distances',measured,out,'The ordered TCP positions are 0 and .05m; target .1m gives achieved .05m and ratio .5.',True)
bad=deepcopy(out);bad['achieved_displacement_m']=.2
add('wrong_achieved_distance',measured,bad,'A .05m measured movement cannot be reported as .2m.',False,'correct_measured_distances')
bad=deepcopy(out);bad['displacement_ratio']=2.
add('wrong_displacement_ratio',measured,bad,'The ratio is .05/.1=.5, not 2.',False,'correct_measured_distances')
add('fabricated_achieved',case,out,'No second TCP is provided; achieved .05m and ratio .5 would be fabricated.',False,'correct_one_pad_distance')
rot=deepcopy(case);rot['part_start']=dict(center_world=[0.,0.,0.],quaternion_wxyz=[1.,0.,0.,0.],gap_public_calls=5);rot['part_end']=dict(center_world=[0.,0.,0.],quaternion_wxyz=[math.sqrt(.5),0.,0.,math.sqrt(.5)],gap_public_calls=1)
out=deepcopy(good);out.update(joint_rotation_deg=90.,joint_rotation_uncertainty_deg=c['parameters']['rotation_uncertainty_deg'],joint_rotation_reason=None)
add('correct_rotation',rot,out,'Identity followed by +90 degrees about world +Z is an independently known signed 90-degree yaw.',True)
bad=deepcopy(out);bad['joint_rotation_deg']=0.
add('wrong_rotation',rot,bad,'The measured yaw is +90 degrees, not zero.',False,'correct_rotation')
add('fabricated_rotation',case,out,'Without part observations this rotation cannot be supplied.',False,'correct_one_pad_distance')
start=deepcopy(case);start['motion_command']['gap_public_calls']=6;start['tcp_start']=None
out=deepcopy(good);out.update(commanded_displacement_m=None,commanded_displacement_uncertainty_m=None,commanded_displacement_reason='no_tcp_sample',achieved_displacement_reason='no_tcp_sample')
add('command_at_window_start',start,out,'Window-start command is explicitly attributable, so one-pad decision remains; missing TCP makes distances honestly unavailable.',True)
(ROOT/'E2_task12_repeat2_probes.json').write_text(json.dumps(rows,indent=2))
print('Wrote',len(rows),'contract-specific probes.')
