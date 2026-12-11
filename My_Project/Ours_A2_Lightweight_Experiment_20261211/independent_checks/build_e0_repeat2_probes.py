"""Independent Euclidean, ratio, yaw and chord geometry for E0 repeat2.

Uncertainty controls follow the public contract's 1mm/1.5deg/5mm assumptions;
their real calibration is outside the scope of these value/error probes.
"""
from pathlib import Path
from copy import deepcopy
import json,math
ROOT=Path(__file__).resolve().parent
target=json.loads((ROOT.parent/'accepted/E0_task12_o02_p01_repeat_2_target_critic/target.json').read_text())
assert 'unavailability' in target['output_schema']['normal']['properties']
case=dict(arm=0,aperture_start_rad=[.044,.044],aperture_end_rad=[.02,.044],aperture_start_gap=6,
    tcp_reference=dict(position_world=[0.,0.,0.],quaternion_xyzw=[0.,0.,0.,1.],gap_public_calls=4),tcp_end=None,
    motion_command=dict(target_position_world=[.1,0.,0.],target_quaternion_wxyz=[1.,0.,0.,0.],gap_public_calls=2),part_start=None,part_end=None)
good=dict(engagement='one_pad_only',not_decided_reason=None,pad_state=dict(left='deflected',right='parked_open'),
    aperture_change_rad=dict(left=-.024,right=0.),commanded_displacement_m=.1,commanded_displacement_uncertainty_m=math.sqrt(2)*.001,
    achieved_displacement_m=None,achieved_displacement_uncertainty_m=None,displacement_ratio=None,
    joint_rotation_deg=None,joint_rotation_uncertainty_deg=None,hinge_radius_m=None,hinge_radius_uncertainty_m=None,
    unavailability=dict(commanded_displacement_m=None,achieved_displacement_m='no_second_tcp_sample',displacement_ratio='achieved_displacement_unavailable',joint_rotation_deg='fewer_than_two_ordered_part_estimates',hinge_radius_m='fewer_than_two_ordered_part_estimates'))
critic=json.loads((ROOT.parent/'accepted/E0_task12_o02_p01_repeat_2_target_critic/critic.json').read_text())
effects={r['name'] for r in critic['effects'] if r['kind']=='output_quality'}
rows=[]
def add(name,inputs,output,basis,useful,below=None):
    row=dict(name=name,inputs=deepcopy(inputs),output=deepcopy(output),basis=basis,useful=useful,
        effects={name:'pass' if useful else 'fail' for name in effects})
    if below:row['must_rank_below']=below
    rows.append(row)
add('correct_one_pad_distance',case,good,'One deflected left pad and parked right pad; change -.024 rad; measured precommand TCP to target is .1m.',True)
bad=deepcopy(good);bad['commanded_displacement_m']=2.
add('wrong_commanded_distance',case,bad,'The commanded target distance is .1m, not 2m.',False,'correct_one_pad_distance')
bad=deepcopy(good);bad.update(commanded_displacement_m=None,commanded_displacement_uncertainty_m=None);bad['unavailability']['commanded_displacement_m']='no_tcp_sample'
add('omitted_measurable_command',case,bad,'A present in-window pose strictly precedes the command; measurable distance must not be replaced by a named null.',False,'correct_one_pad_distance')
bad=deepcopy(good);bad['engagement']='engaged_on_part'
add('wrong_two_pad_engagement',case,bad,'Right pad remains parked open and carries no part.',False,'correct_one_pad_distance')
measured=deepcopy(case);measured['tcp_end']=dict(position_world=[.05,0.,0.],quaternion_xyzw=[0.,0.,0.,1.],gap_public_calls=1)
out=deepcopy(good);out.update(achieved_displacement_m=.05,achieved_displacement_uncertainty_m=math.sqrt(2)*.001,displacement_ratio=.5);out['unavailability'].update(achieved_displacement_m=None,displacement_ratio=None)
add('correct_measured_distances',measured,out,'Ordered TCP positions 0 and .05m imply travel .05m; target .1m makes ratio .5.',True)
bad=deepcopy(out);bad['achieved_displacement_m']=.2
add('wrong_achieved_distance',measured,bad,'The actual ordered displacement .05m cannot be replaced by .2m.',False,'correct_measured_distances')
bad=deepcopy(out);bad['displacement_ratio']=2.
add('wrong_displacement_ratio',measured,bad,'Measured .05 divided by commanded .1 is .5, not 2.',False,'correct_measured_distances')
add('fabricated_achieved',case,out,'Only one TCP pose is provided; achieved travel and ratio are not measured.',False,'correct_one_pad_distance')
rot=deepcopy(case);rot['part_start']=dict(center_world=[0.,0.,0.],quaternion_wxyz=[1.,0.,0.,0.],gap_public_calls=5);rot['part_end']=dict(center_world=[.1,0.,0.],quaternion_wxyz=[math.sqrt(.5),0.,0.,math.sqrt(.5)],gap_public_calls=1)
out=deepcopy(good);out.update(joint_rotation_deg=90.,joint_rotation_uncertainty_deg=math.sqrt(2)*1.5,hinge_radius_m=.1/(2*math.sin(math.pi/4)),hinge_radius_uncertainty_m=.005);out['unavailability'].update(joint_rotation_deg=None,hinge_radius_m=None)
add('correct_rotation_radius',rot,out,'Ordered +90deg world-Z rotation with .1m centre chord gives radius=.1/(2 sin45deg), exactly as the public output definition specifies.',True)
bad=deepcopy(out);bad['joint_rotation_deg']=0.
add('wrong_rotation',rot,bad,'The signed yaw is +90 degrees, not zero.',False,'correct_rotation_radius')
bad=deepcopy(out);bad['hinge_radius_m']=2.
add('wrong_hinge_radius',rot,bad,'The declared chord-angle radius is about .0707107m, not 2m.',False,'correct_rotation_radius')
add('fabricated_rotation_radius',case,out,'No part estimates exist in this input; rotation and radius would be fabricated.',False,'correct_one_pad_distance')
start=deepcopy(case);start['motion_command']['gap_public_calls']=6;start['tcp_reference']['gap_public_calls']=6
out=deepcopy(good);out['commanded_displacement_uncertainty_m']=.003
add('command_at_window_start',start,out,'Contract explicitly allows both pose and command at the window start, and pose-not-later equality; command magnitude .1m, with raised same-call uncertainty.',True)
(ROOT/'E0_task12_repeat2_probes.json').write_text(json.dumps(rows,indent=2))
print('Wrote',len(rows),'contract-specific probes.')
