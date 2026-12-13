from pathlib import Path
from copy import deepcopy
import json,math
root=Path(__file__).resolve().parent
base=json.loads((root/'H0_r1_probes.json').read_text())[0]
i=base['inputs'];s=math.sqrt(2)*.001
o=dict(engagement='engaged_on_part',not_decided_reason=None,aperture_change_rad=dict(left=-.024,right=-.024),pad_state_end=dict(left='deflected',right='deflected'),commanded_displacement_m=.1,commanded_displacement_uncertainty_m=s,achieved_displacement_m=None,achieved_displacement_uncertainty_m=None,displacement_ratio=None,displacement_ratio_uncertainty=None,joint_rotation_deg=None,joint_rotation_uncertainty_deg=None,hinge_side=None,hinge_radius_m=None,hinge_radius_uncertainty_m=None,unavailability=dict(commanded_displacement_m=None,achieved_displacement_m='insufficient_tcp_samples',displacement_ratio='achieved_displacement_unavailable',joint_rotation_deg='part_not_observable',hinge_radius_m='joint_rotation_unavailable'))
rows=[]
def add(name,inp=i,out=o,useful=True,basis='Independent H1/r1 published contract values: per-pad end-start, 0.1 m command, explicit null and reason pairs.'):
 rows.append(dict(name=name,inputs=deepcopy(inp),output=deepcopy(out),useful=useful,basis=basis,effects={'engagement':'pass' if useful else 'fail'}))
add('normal')
for field in ('achieved_displacement_m','displacement_ratio','joint_rotation_deg','hinge_radius_m'):
 b=deepcopy(o);b[field]=0;add('fabricated_'+field,out=b,useful=False)
b=deepcopy(o);b['commanded_displacement_m']=None;b['commanded_displacement_uncertainty_m']=None;b['unavailability']['commanded_displacement_m']='no_tcp_reference';add('withheld_measurable_command',out=b,useful=False)
for travel in (.1,0):
 a=deepcopy(i);a['tcp_end']=dict(position_world=[travel,0,0],quaternion_xyzw=[0,0,0,1],gap_public_calls=0)
 b=deepcopy(o);b.update(achieved_displacement_m=travel,achieved_displacement_uncertainty_m=s,displacement_ratio=travel/.1,displacement_ratio_uncertainty=math.sqrt((s/.1)**2+(travel*s/.01)**2));b['unavailability'].update(achieved_displacement_m=None,displacement_ratio=None)
 add('measured_travel_'+str(travel),a,b,basis='Two ordered measured TCP positions; achieved/commanded exists at achieved=0. Quotient uncertainty uses the continuous derivative form, avoiding division by achieved.')
 if travel==0:
  bad=deepcopy(b);bad.update(displacement_ratio=None,displacement_ratio_uncertainty=None);bad['unavailability']['displacement_ratio']='achieved_displacement_unavailable';add('zero_travel_is_not_unavailable',a,bad,False)
for deg in (90,-90):
 a=deepcopy(i);a['part_start']=dict(center_world=[1,0,0],quaternion_wxyz=[1,0,0,0],gap_public_calls=2);a['part_end']=dict(center_world=[0,1 if deg>0 else -1,0],quaternion_wxyz=[math.sqrt(.5),0,0,math.copysign(math.sqrt(.5),deg)],gap_public_calls=1)
 b=deepcopy(o);su=math.sqrt(2)*1.5;b.update(joint_rotation_deg=deg,joint_rotation_uncertainty_deg=su,hinge_side='positive_about_world_z' if deg>0 else 'negative_about_world_z',hinge_radius_m=1,hinge_radius_uncertainty_m=math.sqrt((.003/math.sqrt(2))**2+(.5*math.radians(su))**2));b['unavailability'].update(joint_rotation_deg=None,hinge_radius_m=None);add('unit_circle_'+str(deg),a,b)
 bad=deepcopy(b);bad['joint_rotation_deg']=-deg;add('wrong_sign_'+str(deg),a,bad,False)
(root/'H1_r1_probes.json').write_text(json.dumps(rows,indent=2)+'\n')
