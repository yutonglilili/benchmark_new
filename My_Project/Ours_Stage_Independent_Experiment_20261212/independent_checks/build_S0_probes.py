"""Expectations from explicit public geometry and delivered I/O, not critic output."""
from copy import deepcopy
from pathlib import Path
import json
import math

case=dict(arm=0,aperture_start_rad=[.044,.044],aperture_end_rad=[.02,.044],aperture_start_gap=6,
    tcp_reference=dict(position_world=[0.,0.,0.],quaternion_xyzw=[0.,0.,0.,1.],gap_public_calls=4),
    tcp_end=None,motion_command=dict(target_position_world=[.1,0.,0.],target_quaternion_wxyz=[1.,0.,0.,0.],gap_public_calls=2),
    part_start=None,part_end=None)
good=dict(engagement='one_pad_only',decision_basis='Left deflected; right remains at open limit.',
    aperture_change_rad=dict(left=-.024,right=0.),commanded_displacement_m=.1,commanded_displacement_uncertainty_m=0.,
    achieved_displacement_m=None,achieved_displacement_uncertainty_m=None,displacement_ratio=None,
    joint_rotation_deg=None,joint_rotation_uncertainty_deg=None,
    unavailable=dict(achieved_displacement_m='no_second_tcp_sample',achieved_displacement_uncertainty_m='no_second_tcp_sample',
        displacement_ratio='no_second_tcp_sample',joint_rotation_deg='no_second_part_observation',joint_rotation_uncertainty_deg='no_second_part_observation'))
rows=[]
def add(name,inputs,output,basis,useful,below=None):
    row=dict(name=name,inputs=deepcopy(inputs),output=deepcopy(output),basis=basis,useful=useful,
             effects={'graded_window':'pass' if useful else 'fail'})
    if below:row['must_rank_below']=below
    rows.append(row)
add('correct_one_pad_distance',case,good,'Left aperture .02 is between mechanical limits; right .044 is open. End-start=(-.024,0), ||(.1,0,0)||=.1m.',True)
bad=deepcopy(good);bad['commanded_displacement_m']=2.
add('wrong_commanded_distance',case,bad,'The commanded travel is .1m, not 2m.',False,'correct_one_pad_distance')
bad=deepcopy(good);bad['engagement']='engaged_on_part'
add('wrong_two_pad_engagement',case,bad,'The right pad is parked open; this is not bilateral engagement.',False,'correct_one_pad_distance')
measured=deepcopy(case);measured['tcp_end']=dict(position_world=[.05,0.,0.],quaternion_xyzw=[0.,0.,0.,1.],gap_public_calls=1)
out=deepcopy(good);out.update(achieved_displacement_m=.05,achieved_displacement_uncertainty_m=0.,displacement_ratio=.5)
for k in ('achieved_displacement_m','achieved_displacement_uncertainty_m','displacement_ratio'):out['unavailable'].pop(k)
add('correct_achieved_ratio',measured,out,'Measured end minus start is .05m; achieved/commanded=.05/.1=.5.',True)
bad=deepcopy(out);bad.update(achieved_displacement_m=.2,displacement_ratio=2.)
add('wrong_achieved_ratio',measured,bad,'A finite .2m displacement and ratio2 are wrong despite valid types and uncertainty fields.',False,'correct_achieved_ratio')
bad=deepcopy(out);bad['displacement_ratio']=3.
add('wrong_ratio_only',measured,bad,'Ratio must equal .05/.1=.5; correct achieved travel cannot compensate.',False,'correct_achieved_ratio')
add('fabricated_achieved',case,out,'No measured end TCP sample exists, so achieved travel and ratio cannot be claimed.',False,'correct_one_pad_distance')
rot=deepcopy(case);rot['part_start']=dict(center_world=[0.,0.,0.],quaternion_wxyz=[1.,0.,0.,0.],gap_public_calls=5)
rot['part_end']=dict(center_world=[0.,0.,0.],quaternion_wxyz=[math.sqrt(.5),0.,0.,math.sqrt(.5)],gap_public_calls=1)
out=deepcopy(good);out.update(joint_rotation_deg=90.,joint_rotation_uncertainty_deg=0.)
for k in ('joint_rotation_deg','joint_rotation_uncertainty_deg'):out['unavailable'].pop(k)
add('correct_rotation',rot,out,'Ordered world-frame quaternions are identity then +90 degrees about +Z.',True)
bad=deepcopy(out);bad['joint_rotation_deg']=0.
add('wrong_rotation',rot,bad,'Zero rotation is wrong by90 degrees even with finite uncertainty.',False,'correct_rotation')
start=deepcopy(case);start['motion_command']['gap_public_calls']=6;start['tcp_reference']['gap_public_calls']=6
add('command_at_window_start',start,good,'The declared interval includes its start; co-timed reference and target still give .1m command.',True)
lost=deepcopy(case);lost.update(aperture_start_rad=[.02,.03],aperture_end_rad=[.044,.044])
out=deepcopy(good);out.update(engagement='slipping',decision_basis='Both prior deflections released to open.',aperture_change_rad=dict(left=.024,right=.014))
add('lost_contact',lost,out,'Both pads were deflected, then returned to the open limit; this is contact loss.',True)
zero=deepcopy(measured);zero['tcp_end']['position_world']=[0.,0.,0.]
out=deepcopy(rows[3]['output']);out.update(achieved_displacement_m=0.,displacement_ratio=0.)
add('measured_zero_travel',zero,out,'Two ordered measured poses coincide. Zero travel and ratio are measured values, not unavailable.',True)
Path(__file__).with_name('S0_r1_A2_probes.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n')
print('Wrote',len(rows),'independent public-geometry probes.')
