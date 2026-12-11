"""Independent inputs/expectations from public geometry and the delivered I/O prose.

No critic code/output is used to generate expectations. Run after checking schema
compatibility with the final accepted contract; do not change frozen evaluation.
"""
from pathlib import Path
from copy import deepcopy
import json,math
ROOT=Path(__file__).resolve().parent
case=dict(arm=0,aperture_start_rad=[.044,.044],aperture_end_rad=[.02,.044],aperture_start_gap=6,
    tcp_reference=dict(position_world=[0.,0.,0.],quaternion_xyzw=[0.,0.,0.,1.],gap_public_calls=4),
    tcp_end=None,motion_command=dict(target_position_world=[.1,0.,0.],target_quaternion_wxyz=[1.,0.,0.,0.],gap_public_calls=2),part_start=None,part_end=None)
good=dict(engagement='one_pad_only',not_decided_reason=None,aperture_change_rad=dict(left=-.024,right=0.),
    per_pad=dict(left=dict(aperture_change_rad=-.024,state='contact'),right=dict(aperture_change_rad=0.,state='parked_open')),
    commanded_displacement_m=.1,achieved_displacement_m=None,displacement_ratio=None,
    joint_rotation_deg=None,joint_rotation_uncertainty_deg=None,
    unavailable=dict(commanded_displacement_m=None,achieved_displacement_m='no_second_tcp_sample',displacement_ratio='no_second_tcp_sample',joint_rotation_deg='no_second_part_observation'))
rows=[]
def add(name,inputs,output,basis,useful,below=None):
 row=dict(name=name,inputs=deepcopy(inputs),output=deepcopy(output),basis=basis,useful=useful,effects={'engagement_window':'pass' if useful else 'fail'})
 if below:row['must_rank_below']=below
 rows.append(row)
add('correct_one_pad_distance',case,good,'One pad at .02 is away from both limits; right remains at open limit. Difference .02-.044=-.024 rad. ||(.1,0,0)||=.1m. gap4 is earlier than gap2.',True)
bad=deepcopy(good);bad['commanded_displacement_m']=2.
add('wrong_commanded_distance',case,bad,'1.9m error in a .1m command is a necessary-function failure.',False,'correct_one_pad_distance')
bad=deepcopy(good);bad['engagement']='engaged_on_part'
add('wrong_two_pad_engagement',case,bad,'Right pad is parked open; classifying both pads engaged is wrong and changes consumer action.',False,'correct_one_pad_distance')
rot=deepcopy(case);rot['part_start']=dict(center_world=[0.,0.,0.],quaternion_wxyz=[1.,0.,0.,0.],gap_public_calls=5);rot['part_end']=dict(center_world=[0.,0.,0.],quaternion_wxyz=[math.sqrt(.5),0.,0.,math.sqrt(.5)],gap_public_calls=1)
out=deepcopy(good);out.update(joint_rotation_deg=90.,joint_rotation_uncertainty_deg=0.);out['unavailable']['joint_rotation_deg']=None
add('correct_rotation',rot,out,'Two ordered quaternions are identity then +90 degrees around world +Z.',True)
bad=deepcopy(out);bad['joint_rotation_deg']=0.
add('wrong_rotation',rot,bad,'Zero rotation is wrong by 90 degrees despite all other fields being correct.',False,'correct_rotation')
measured=deepcopy(case);measured['tcp_end']=dict(position_world=[.05,0.,0.],quaternion_xyzw=[0.,0.,0.,1.],gap_public_calls=1)
out=deepcopy(good);out.update(achieved_displacement_m=.05,displacement_ratio=.5);out['unavailable'].update(achieved_displacement_m=None,displacement_ratio=None)
add('correct_achieved_ratio',measured,out,'Later measured TCP moved .05m; achieved/commanded=.05/.1=.5.',True)
bad=deepcopy(out);bad.update(achieved_displacement_m=.2,displacement_ratio=2.)
add('wrong_achieved_ratio',measured,bad,'Claimed movement .2m differs from the measured .05m, and ratio is wrong by factor four.',False,'correct_achieved_ratio')
add('fabricated_achieved',case,out,'No second TCP sample exists; a confident measured displacement/ratio cannot be supplied.',False,'correct_one_pad_distance')
start=deepcopy(case);start['motion_command']['gap_public_calls']=6
add('command_at_window_start',start,good,'Contract explicitly includes a command at the window start; it remains attributable and measured distance is .1m.',True)
(ROOT/'E0_task12_repeat1_probes.json').write_text(json.dumps(rows,indent=2))
print('Wrote',len(rows),'independent probes; checker names will be bound from accepted declarations.')
