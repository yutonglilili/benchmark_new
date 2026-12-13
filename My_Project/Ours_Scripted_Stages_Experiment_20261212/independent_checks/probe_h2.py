"""Hand-computed H2 probes. No generated critic is used to construct expected values."""
from pathlib import Path
import copy,json,math,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from check_a2 import examine
ROOT=Path(__file__).resolve().parent
BASE=Path('/data-training/lyt/outputs/ours_scripted_stages_20261212/H2/task12_o02_p01')
def state(i):
 r=json.loads((BASE/f'repeat_{i}/chain/result_A2.json').read_text());return json.loads(Path(r['details']['state_file']).read_text())
def add(rows,name,inp,out,useful,basis):
 rows.append(dict(name=name,inputs=copy.deepcopy(inp),output=copy.deepcopy(out),useful=useful,basis=basis,effects={'graded_window':'pass' if useful else 'fail'}))
def inputs(two=False):
 x=dict(arm=0,aperture_start_rad=[.044,.044],aperture_end_rad=[.02,.02],aperture_start_gap=15,
  tcp_reference=dict(gap_public_calls=12,position_world=[0,0,0],quaternion_xyzw=[0,0,0,1]),
  motion_command=dict(gap_public_calls=10,target_position_world=[.05,0,0],target_quaternion_wxyz=[1,0,0,0]),part_start=None,part_end=None)
 if two:x['tcp_end']=dict(gap_public_calls=1,position_world=[0,0,0],quaternion_xyzw=[0,0,0,1])
 return x
rows=[];i=inputs();o=dict(engagement='engaged_on_part',not_decided_reason=None,aperture_change_rad={'left':-.024,'right':-.024},commanded_displacement_m=.05,achieved_displacement_m=None,displacement_ratio=None,joint_rotation_deg=None,joint_rotation_uncertainty_deg=None,hinge_radius_m=None,unavailable=dict(achieved_displacement_m='single_tcp_sample',displacement_ratio='single_tcp_sample',joint_rotation_deg='no_ordered_part_pair',joint_rotation_uncertainty_deg='no_ordered_part_pair',hinge_radius_m='not_identifiable_from_one_arc'))
add(rows,'normal_5cm_command',i,o,True,'norm([.05,0,0])=.05; end-start=-.024 per pad; single TCP cannot measure travel')
for field,value in [('achieved_displacement_m',0.),('displacement_ratio',0.),('commanded_displacement_m',.08),('hinge_radius_m',.2)]:
 out=copy.deepcopy(o);out[field]=value;add(rows,'wrong_'+field,i,out,False,'Independently measured command .05; unobservable travel/ratio/radius must be null')
out=copy.deepcopy(o);out['unavailable']['commanded_displacement_m']='no_command';add(rows,'number_with_no_command_reason',i,out,False,'A measured command cannot simultaneously claim no command')
i2=copy.deepcopy(i);i2['aperture_end_rad']=[0,.02];out=copy.deepcopy(o);out['engagement']='one_pad_only';out['aperture_change_rad']['left']=-.044
add(rows,'open_start_is_not_prior_loaded_contact',i2,out,True,'Target says slipping only if that pad started deflected; .044 starts at open limit')
for angle in [90,-90]:
 x=copy.deepcopy(i);x['part_start']=dict(gap_public_calls=8,center_world=[0,0,0],quaternion_wxyz=[1,0,0,0]);x['part_end']=dict(gap_public_calls=2,center_world=[0,0,0],quaternion_wxyz=[math.sqrt(.5),0,0,math.copysign(math.sqrt(.5),angle)])
 out=copy.deepcopy(o);out.update(joint_rotation_deg=angle,joint_rotation_uncertainty_deg=2.)
 for key in ['joint_rotation_deg','joint_rotation_uncertainty_deg']:out['unavailable'].pop(key)
 add(rows,'signed_rotation_'+str(angle),x,out,True,'Known world-Z quaternion pair is signed 90 degrees; uncertainty 2 within declared range')
 out['unavailable']['joint_rotation_deg']='no_ordered_part_pair';add(rows,'measured_rotation_with_unavailable_'+str(angle),x,out,False,'Ordered nonidentical gaps and valid orientations contradict no ordered pair')
(ROOT/'H2_r1_probes.json').write_text(json.dumps(rows,indent=2)+'\n');r=examine(state(1),rows,ROOT/'H2_r1.json',calls_root='/data-training/lyt/outputs/ours_scripted_stages_20261212/probes/H2_r1');print('H2 r1',sum(x['passed'] for x in r['rows']),len(rows),flush=True)
rows=[];i=inputs(True);o=dict(engagement='engaged_on_part',not_decided_reason=None,aperture_change_rad={'left':-.024,'right':-.024},aperture_change_uncertainty_rad={'left':math.sqrt(2)*1e-4,'right':math.sqrt(2)*1e-4},aperture_change_reason=None,commanded_displacement_m=.05,commanded_displacement_uncertainty_m=.0015,commanded_displacement_reason=None,command_residual_m=None,command_residual_uncertainty_m=None,command_residual_reason='tcp_pose_precedes_command',achieved_displacement_m=0.,achieved_displacement_uncertainty_m=math.sqrt(2)*.0015,achieved_displacement_reason=None,displacement_ratio=0.,displacement_ratio_uncertainty=math.sqrt(2)*.0015/.05,displacement_ratio_reason=None,joint_rotation_deg=None,joint_rotation_uncertainty_deg=None,joint_rotation_reason='no_part_observation',hinge_radius_m=None,hinge_radius_reason='hinge_axis_not_observed')
add(rows,'measured_zero_is_zero',i,o,True,'Two ordered identical TCP positions mean achieved=0; ratio=0/.05=0; first-order uncertainty sqrt(2)*.0015/.05')
for field,value in [('achieved_displacement_m',.02),('displacement_ratio',.5),('displacement_ratio_uncertainty',0.),('achieved_displacement_uncertainty_m',.04),('commanded_displacement_uncertainty_m',0.),('aperture_change_uncertainty_rad',{'left':0.,'right':0.})]:
 out=copy.deepcopy(o);out[field]=value;add(rows,'wrong_'+field,i,out,False,'Output measurement/uncertainty must match independently stated POSE_SIGMA and READ_SIGMA, not just be within a loose range')
out=copy.deepcopy(o);out['achieved_displacement_m']=None;out['achieved_displacement_uncertainty_m']=None;out['achieved_displacement_reason']='single_tcp_sample';add(rows,'false_unavailable_on_measured_zero',i,out,False,'Two ordered measured poses are available, even when equal')
x=copy.deepcopy(i);x['part_start']=dict(gap_public_calls=8,center_world=[0,0,0],quaternion_wxyz=[1,0,0,0]);x['part_end']=dict(gap_public_calls=2,center_world=[0,0,0],quaternion_wxyz=[math.sqrt(.5),0,0,math.sqrt(.5)])
out=copy.deepcopy(o);out.update(joint_rotation_deg=90.,joint_rotation_uncertainty_deg=math.sqrt(2)*1.5,joint_rotation_reason=None);add(rows,'positive_90_with_uncertainty',x,out,True,'Pure positive Z rotation has non-yaw component zero, uncertainty sqrt(2)*1.5')
out['joint_rotation_uncertainty_deg']=0.;add(rows,'wrong_rotation_uncertainty',x,out,False,'Two noisy orientations cannot yield zero uncertainty under stated PART_SIGMA')
(ROOT/'H2_r2_probes.json').write_text(json.dumps(rows,indent=2)+'\n');r=examine(state(2),rows,ROOT/'H2_r2.json',calls_root='/data-training/lyt/outputs/ours_scripted_stages_20261212/probes/H2_r2');print('H2 r2',sum(x['passed'] for x in r['rows']),len(rows),flush=True)
