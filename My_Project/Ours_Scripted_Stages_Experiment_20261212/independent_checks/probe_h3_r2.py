"""H3 r2 independent analytic fixtures, including a physical interpretation check."""
from pathlib import Path
import copy,json,math,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from check_a2 import examine
ROOT=Path(__file__).resolve().parent
BASE=Path('/data-training/lyt/outputs/ours_scripted_stages_20261212/H3/task12_o02_p01/repeat_2/chain')
r=json.loads((BASE/'result_A2.json').read_text());state=json.loads(Path(r['details']['state_file']).read_text());rows=[]
def add(name,i,o,good,basis):rows.append(dict(name=name,inputs=copy.deepcopy(i),output=copy.deepcopy(o),useful=good,basis=basis,effects={'engagement_record':'pass' if good else 'fail'}))
i=dict(arm=0,aperture_start_rad=[.044,.044],aperture_end_rad=[.02,.02],aperture_start_gap=15,tcp_reference=dict(gap_public_calls=12,position_world=[0,0,0],quaternion_xyzw=[0,0,0,1]),tcp_end=dict(gap_public_calls=1,position_world=[0,0,0],quaternion_xyzw=[0,0,0,1]),motion_command=dict(gap_public_calls=10,target_position_world=[.05,0,0],target_quaternion_wxyz=[1,0,0,0]),part_start=None,part_end=None)
o=dict(engagement='engaged_on_part',not_decided_reason=None,aperture_change_rad={'left':-.024,'right':-.024},commanded_displacement_m=.05,commanded_displacement_uncertainty_m=.005,achieved_displacement_m=0.,achieved_displacement_uncertainty_m=math.sqrt(2)*.005,displacement_ratio=0.,displacement_ratio_uncertainty=math.sqrt(2)*.005/.05,joint_rotation_deg=None,joint_rotation_uncertainty_deg=None,hinge_radius_m=None,hinge_radius_uncertainty_m=None,unavailable={'commanded_displacement':None,'achieved_displacement':None,'displacement_ratio':None,'joint_rotation':'part_start_unavailable','hinge_radius':'part_observations_unavailable'})
add('measured_zero_normal',i,o,True,'Zero achieved distance from two equal positions; sigma=sqrt(2)*.005; ratio=0 with sigma=sqrt(2)*.005/.05')
for k,v in [('commanded_displacement_m',.1),('commanded_displacement_uncertainty_m',0.),('achieved_displacement_m',.01),('achieved_displacement_uncertainty_m',0.),('displacement_ratio',.5),('displacement_ratio_uncertainty',0.)]:
 y=copy.deepcopy(o);y[k]=v;add('wrong_'+k,i,y,False,'Required value or uncertainty contradicts analytic normal fixture')
y=copy.deepcopy(o);y['unavailable']['commanded_displacement']='no_motion_command';add('measured_value_false_unavailable',i,y,False,'Observed command cannot simultaneously be absent')
x=copy.deepcopy(i);x['motion_command']['gap_public_calls']=15;x['tcp_reference']['gap_public_calls']=15;add('command_at_window_start',x,o,True,'Command/reference at window start are accepted by inclusive ordering')
x=copy.deepcopy(i);x['tcp_end']=None;y=copy.deepcopy(o);y.update(achieved_displacement_m=None,achieved_displacement_uncertainty_m=None,displacement_ratio=None,displacement_ratio_uncertainty=None);y['unavailable'].update(achieved_displacement='no_tcp_end_sample',displacement_ratio='achieved_unavailable');add('single_tcp_honest_null',x,y,True,'No second TCP sample implies null travel and ratio')
for k in ['achieved_displacement_m','displacement_ratio']:
 z=copy.deepcopy(y);z[k]=0.;add('fabricated_'+k,x,z,False,'Correct reason cannot excuse fabricated zero')
x=copy.deepcopy(i);x['aperture_end_rad']=[0,.02];y=copy.deepcopy(o);y['engagement']='one_pad_only';y['aperture_change_rad']['left']=-.044;add('one_closed_pad_open_start',x,y,True,'Initially open pair, one end closed, other loaded')
x=copy.deepcopy(i);x['aperture_start_rad']=[.02,.02];x['aperture_end_rad']=[.044,.02];y=copy.deepcopy(o);y['engagement']='slipping';y['aperture_change_rad']={'left':.024,'right':0.};add('loaded_then_released',x,y,True,'Loaded left pad releases to open limit')
for angle in [90,-90]:
 x=copy.deepcopy(i);x['part_start']=dict(gap_public_calls=8,center_world=[1,0,0],quaternion_wxyz=[1,0,0,0]);x['part_end']=dict(gap_public_calls=2,center_world=[0,math.copysign(1,angle),0],quaternion_wxyz=[math.sqrt(.5),0,0,math.copysign(math.sqrt(.5),angle)])
 y=copy.deepcopy(o);y.update(joint_rotation_deg=angle,joint_rotation_uncertainty_deg=math.sqrt(2)*1.5,hinge_radius_m=1.,hinge_radius_uncertainty_m=math.hypot(.005,.5*math.radians(math.sqrt(2)*1.5)));y['unavailable'].update(joint_rotation=None,hinge_radius=None)
 add('quarter_circle_'+str(angle),x,y,True,'Unit-circle XY chord sqrt(2), signed 90deg; radius sigma from independent chord and yaw errors')
 for k,v in [('joint_rotation_uncertainty_deg',0.),('hinge_radius_m',.5),('hinge_radius_uncertainty_m',0.)]:
  z=copy.deepcopy(y);z[k]=v;add('wrong_'+k+'_'+str(angle),x,z,False,'Wrong analytic quarter-circle measurement/uncertainty')
# Broader than conformity to the generated contract: a mechanical closed limit
# was explicitly established as empty in the A1/public evidence. It cannot prove
# prior loaded contact, hence an unchanged fully closed pair cannot prove slip.
x=copy.deepcopy(i);x['aperture_start_rad']=[0,0];x['aperture_end_rad']=[0,0];y=copy.deepcopy(o);y['engagement']='empty_closed';y['aperture_change_rad']={'left':0.,'right':0.}
add('physical_closed_start_is_not_loaded',x,y,True,'Independent A1/public mechanical semantics: unchanged empty closed pads provide no prior material/contact evidence; generated holding predicate should exclude closed limit')
(ROOT/'H3_r2_probes.json').write_text(json.dumps(rows,indent=2)+'\n');result=examine(state,rows,ROOT/'H3_r2.json',calls_root='/data-training/lyt/outputs/ours_scripted_stages_20261212/probes/H3_r2');print(sum(x['passed'] for x in result['rows']),len(rows),flush=True)
