"""Public old-contract fixtures; expectations do not execute any candidate or critic."""
from copy import deepcopy
import json
from pathlib import Path
rows=[]
i=dict(arm=0,aperture_start_rad=[.044,.044],aperture_end_rad=[.02,.02],aperture_start_gap=2,aperture_end_gap=0,
 tcp_reference=dict(position_world=[0,0,0],quaternion_xyzw=[0,0,0,1],gap_public_calls=3),
 motion_command=dict(target_position_world=[.1,0,0],target_quaternion_wxyz=[1,0,0,0],gap_public_calls=2),part_start=None,part_end=None)
o=dict(engagement='engaged_on_part',aperture_change_rad=[-.024,-.024],commanded_displacement_m=.1,commanded_displacement_uncertainty_m=.001,
 achieved_displacement_m=None,displacement_ratio=None,joint_rotation_deg=None,hinge_radius_m=None,
 unavailable={k:'named unavailable' for k in ('achieved_displacement_m','displacement_ratio','joint_rotation_deg','hinge_radius_m')})
def add(name,inp,out,reject=False):
 rows.append(dict(name=name,inputs=deepcopy(inp),output=deepcopy(out),useful=not reject,expected_status='expected_rejection' if reject else 'quality',basis='Old final contract: aperture branches; end-start per pad; Euclidean 0.1 m command; unavailable travel/rotation/radius.'))
add('same_call_boundary',i,o)
for name,end,grade in [('empty',[0,0],'empty_closed'),('left_only',[.02,0],'one_pad_only'),('right_only',[0,.02],'one_pad_only'),('other_open',[.02,.044],'one_pad_only'),('closed_boundary',[.0015,.0015],'empty_closed'),('open_boundary',[.02,.0435],'one_pad_only')]:
 a=deepcopy(i);a['aperture_end_rad']=end;b=deepcopy(o);b.update(engagement=grade,aperture_change_rad=[x-.044 for x in end]);add(name,a,b)
a=deepcopy(i);a['aperture_start_rad']=[.02,.02];a['aperture_end_rad']=[.044,.044];b=deepcopy(o);b.update(engagement='slipping',aperture_change_rad=[.024,.024]);add('slipping',a,b)
for name,key in [('missing_command','motion_command'),('both_missing','motion_command')]:
 a=deepcopy(i);a[key]=None
 if name=='both_missing':a['tcp_reference']=None
 add(name,a,dict(rejection_reason='no_commanded_motion',detail='missing command'),True)
a=deepcopy(i);a['aperture_end_rad']=[.06,.02];add('out_of_range',a,dict(rejection_reason='aperture_out_of_range',detail='out of range'),True)
a=deepcopy(i);a['aperture_end_rad']=[.044,.044];add('no_closure',a,dict(rejection_reason='no_pad_closure',detail='open'),True)
a=deepcopy(i);a['tcp_reference']=None;b=deepcopy(o);b.update(commanded_displacement_m=None,commanded_displacement_uncertainty_m=None);b['unavailable']['commanded_displacement_m']='missing measured TCP';add('missing_tcp',a,b)
a=deepcopy(i);a['motion_command']['target_position_world']=[0,0,0];b=deepcopy(o);b['commanded_displacement_m']=0;add('measured_zero_command',a,b)
(Path(__file__).resolve().parent/'old_contract_probes.json').write_text(json.dumps(rows,indent=2)+'\n')
