"""Independent values from the published H0/r1 contract and elementary geometry."""
from copy import deepcopy
import json,math
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sigma=math.sqrt(2)*.0005
inputs=dict(arm=0,aperture_start_rad=[.044,.044],aperture_end_rad=[.02,.02],aperture_start_gap=2,
 tcp_reference=dict(position_world=[0,0,0],quaternion_xyzw=[0,0,0,1],gap_public_calls=3),
 motion_command=dict(target_position_world=[.1,0,0],target_quaternion_wxyz=[1,0,0,0],gap_public_calls=2),part_start=None,part_end=None)
out=dict(engagement='engaged_on_part',not_decided_reason=None,aperture_change_left_rad=-.024,aperture_change_right_rad=-.024,
 commanded_displacement_m=.1,commanded_displacement_uncertainty_m=sigma,achieved_displacement_m=None,achieved_displacement_uncertainty_m=None,
 displacement_ratio=None,displacement_ratio_uncertainty=None,hinge_rotation_deg=None,hinge_rotation_uncertainty_deg=None,hinge_radius_m=None,hinge_radius_uncertainty_m=None,
 unavailable=dict(achieved_displacement_m='single_tcp_sample',displacement_ratio='achieved_unavailable',hinge_rotation_deg='part_not_observable',hinge_radius_m='rotation_unavailable'))
rows=[]
def add(name,i=inputs,o=out,useful=True,basis='Published H0/r1 exact aperture/window and null-versus-zero contract; arithmetic independently specified.'):
 rows.append(dict(name=name,inputs=deepcopy(i),output=deepcopy(o),useful=useful,basis=basis,effects={'grade':'pass' if useful else 'fail'}))
add('normal_equal_command_window_boundary')
for name,field,value in [('wrong_grade','engagement','empty_closed'),('wrong_aperture','aperture_change_left_rad',0),('wrong_distance_units','commanded_displacement_m',100),('fabricated_achieved_zero','achieved_displacement_m',0),('fabricated_ratio_zero','displacement_ratio',0),('fabricated_uncertainty','achieved_displacement_uncertainty_m',0)]:
 bad=deepcopy(out);bad[field]=value;add(name,o=bad,useful=False)
bad=deepcopy(out);bad['unavailable']['hinge_rotation_deg']='single_part_observation';add('wrong_closed_reason_enum',o=bad,useful=False)
for name,end,grade,reason in [('empty',[0,0],'empty_closed',None),('one_pad_closed',[.02,0],'one_pad_only',None),('one_pad_open',[.02,.044],'one_pad_only',None),('open_both',[.044,.044],'insufficient_evidence','no_pad_closure')]:
 i=deepcopy(inputs);i['aperture_end_rad']=end;o=deepcopy(out);o.update(engagement=grade,not_decided_reason=reason,aperture_change_left_rad=end[0]-.044,aperture_change_right_rad=end[1]-.044);add(name,i,o)
i=deepcopy(inputs);i['aperture_start_rad']=[.02,.02];i['aperture_end_rad']=[.044,.02];o=deepcopy(out);o.update(engagement='slipping',aperture_change_left_rad=.024,aperture_change_right_rad=0);add('slipping',i,o)
i=deepcopy(inputs);i['aperture_start_gap']=0;o=deepcopy(out);o.update(engagement='insufficient_evidence',not_decided_reason='contradictory_evidence');add('zero_length_window',i,o)
i=deepcopy(inputs);i['motion_command']=None;o=deepcopy(out);o.update(engagement='insufficient_evidence',not_decided_reason='no_motion_commanded',commanded_displacement_m=None,commanded_displacement_uncertainty_m=None);o['unavailable']['commanded_displacement_m']='command_unavailable';add('missing_command',i,o)
i=deepcopy(inputs);i['tcp_reference']=None;o=deepcopy(out);o.update(commanded_displacement_m=None,commanded_displacement_uncertainty_m=None);o['unavailable']['commanded_displacement_m']='tcp_unavailable';add('missing_tcp',i,o)
for angle in (90,-90):
 i=deepcopy(inputs);i['part_start']=dict(center_world=[1,0,0],quaternion_wxyz=[1,0,0,0],gap_public_calls=2)
 i['part_end']=dict(center_world=[0,1 if angle>0 else -1,0],quaternion_wxyz=[math.sqrt(.5),0,0,math.copysign(math.sqrt(.5),angle)],gap_public_calls=1)
 o=deepcopy(out);o.update(hinge_rotation_deg=angle,hinge_rotation_uncertainty_deg=math.sqrt(2)*1.5,hinge_radius_m=1.,hinge_radius_uncertainty_m=.005/math.sqrt(2)+(math.sqrt(2)*1.5)/90)
 del o['unavailable']['hinge_rotation_deg'];del o['unavailable']['hinge_radius_m'];add('unit_radius_'+str(angle),i,o,basis='Same point on unit circle rotates +/-90 degrees about world +Z; chord sqrt(2) implies radius 1 m.')
 for name,field,value in [('wrong_rotation_sign','hinge_rotation_deg',-angle),('radius_cm_as_m','hinge_radius_m',100),('wrong_radius_uncertainty','hinge_radius_uncertainty_m',1e-9)]:
  bad=deepcopy(o);bad[field]=value;add(name+'_'+str(angle),i,bad,False)
 bad=deepcopy(o);bad['hinge_radius_m']=None;bad['hinge_radius_uncertainty_m']=None;bad['unavailable']['hinge_radius_m']='rotation_unavailable';add('withheld_measurable_radius_'+str(angle),i,bad,False)
(ROOT/'H0_r1_probes.json').write_text(json.dumps(rows,indent=2)+'\n')
print('independently specified probes:',len(rows))
