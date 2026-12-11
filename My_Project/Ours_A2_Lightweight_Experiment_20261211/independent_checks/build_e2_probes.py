"""Independent E2 geometry; unavailable achieved/ratio inputs are not invented."""
from pathlib import Path
from copy import deepcopy
import json,math
ROOT=Path(__file__).resolve().parent
case=dict(arm=0,aperture_start_rad=[.044,.044],aperture_end_rad=[.02,.044],aperture_start_gap=6,
    tcp_reference=dict(position_world=[0.,0.,0.],quaternion_xyzw=[0.,0.,0.,1.],gap_public_calls=4),
    motion_command=dict(target_position_world=[.1,0.,0.],target_quaternion_wxyz=[1.,0.,0.,0.],gap_public_calls=2),
    part_start=None,part_end=None)
good=dict(engagement='one_pad_only',not_decided_reason=None,aperture_change_rad=dict(left=-.024,right=0.),
    commanded_displacement_m=.1,achieved_displacement_m=None,displacement_ratio=None,
    joint_rotation_deg=None,joint_rotation_uncertainty_deg=None,
    unavailable_reasons=dict(achieved_displacement_m='no_second_tcp_sample',displacement_ratio='no_second_tcp_sample',joint_rotation_deg='no_ordered_part_pair',joint_rotation_uncertainty_deg='no_ordered_part_pair'))
rows=[]
def add(name,inputs,output,basis,useful,below=None):
    row=dict(name=name,inputs=deepcopy(inputs),output=deepcopy(output),basis=basis,useful=useful,
        effects={'engagement_window':'pass' if useful else 'fail'})
    if below:row['must_rank_below']=below
    rows.append(row)
add('correct_one_pad_distance',case,good,'Left pad .02 is loaded; right .044 stays open. Difference -.024 rad; target norm .1m; gap4 precedes command gap2.',True)
bad=deepcopy(good);bad['commanded_displacement_m']=2.
add('wrong_commanded_distance',case,bad,'A .1m command cannot be reported as 2m.',False,'correct_one_pad_distance')
bad=deepcopy(good);bad['commanded_displacement_m']=None;bad['unavailable_reasons']['commanded_displacement_m']='not_measured'
add('omitted_measurable_command',case,bad,'Contract requires reporting this independently measurable command magnitude; a named null must not evade the necessary function.',False,'correct_one_pad_distance')
bad=deepcopy(good);bad['engagement']='engaged_on_part'
add('wrong_two_pad_engagement',case,bad,'An open right pad precludes two loaded pads.',False,'correct_one_pad_distance')
rot=deepcopy(case);rot['part_start']=dict(center_world=[0.,0.,0.],quaternion_wxyz=[1.,0.,0.,0.],gap_public_calls=5);rot['part_end']=dict(center_world=[0.,0.,0.],quaternion_wxyz=[math.sqrt(.5),0.,0.,math.sqrt(.5)],gap_public_calls=1)
out=deepcopy(good);out.update(joint_rotation_deg=90.,joint_rotation_uncertainty_deg=0.)
for key in ('joint_rotation_deg','joint_rotation_uncertainty_deg'):out['unavailable_reasons'].pop(key)
add('correct_rotation',rot,out,'Two ordered estimates are identity then +90 degrees about world +Z; exact synthetic geometry has no numerical uncertainty.',True)
bad=deepcopy(out);bad['joint_rotation_deg']=0.
add('wrong_rotation',rot,bad,'The independently known yaw change is +90 degrees rather than zero.',False,'correct_rotation')
bad=deepcopy(good)
add('omitted_measurable_rotation',rot,bad,'The ordered pair supports a 90-degree rotation; refusing it loses a necessary measurable output.',False,'correct_rotation')
bad=deepcopy(good);bad.update(achieved_displacement_m=.05,displacement_ratio=.5)
for key in ('achieved_displacement_m','displacement_ratio'):bad['unavailable_reasons'].pop(key)
add('fabricated_achieved_ratio',case,bad,'One TCP sample cannot establish achieved displacement or displacement ratio.',False,'correct_one_pad_distance')
bad=deepcopy(out)
add('fabricated_rotation',case,bad,'No part observations exist in this input; a 90-degree measurement is fabricated.',False,'correct_one_pad_distance')
start=deepcopy(case);start['motion_command']['gap_public_calls']=6;start['tcp_reference']=None
out=deepcopy(good);out['commanded_displacement_m']=None;out['unavailable_reasons']['commanded_displacement_m']='no_precommand_tcp_sample'
add('command_at_window_start',start,out,'Command gap equals window start: the one-pad grade must still be decided. No earlier TCP sample is supplied, so command distance is honestly unavailable.',True)
same=deepcopy(case);same['part_start']=dict(center_world=[0.,0.,0.],quaternion_wxyz=[1.,0.,0.,0.],gap_public_calls=3);same['part_end']=deepcopy(same['part_start'])
add('same_capture_part_unavailable',same,good,'Identical observation and gap do not provide an ordered rotation pair.',True)
(ROOT/'E2_task12_repeat1_probes.json').write_text(json.dumps(rows,indent=2))
print('Wrote',len(rows),'probes; achieved-distance measurement is incompatible with this input schema (no second TCP field).')
