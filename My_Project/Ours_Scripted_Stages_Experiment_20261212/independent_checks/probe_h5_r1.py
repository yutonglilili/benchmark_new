"""H5 r1 analytic fixtures authored from the target before reading critic code."""
from pathlib import Path
import copy,json,math,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from check_a2 import examine
ROOT=Path(__file__).resolve().parent
BASE=Path('/data-training/lyt/outputs/ours_scripted_stages_20261212/H5/task12_o02_p01/repeat_1/chain');rows=[]
def add(name,i,o,good,basis):rows.append(dict(name=name,inputs=copy.deepcopy(i),output=copy.deepcopy(o),useful=good,basis=basis))
i=dict(arm=0,aperture_start_rad=[.044,.044],aperture_end_rad=[.02,.02],aperture_start_gap=15,tcp_reference=dict(gap_public_calls=12,position_world=[0,0,0],quaternion_xyzw=[0,0,0,1]),tcp_end=dict(gap_public_calls=1,position_world=[0,0,0],quaternion_xyzw=[0,0,0,1]),motion_command=dict(gap_public_calls=10,target_position_world=[.05,0,0],target_quaternion_wxyz=[1,0,0,0]),part_start=None,part_end=None)
sigma=math.sqrt(2)*.002
o=dict(engagement='engaged_on_part',not_decided_reason=None,aperture_change_rad={'left':-.024,'right':-.024},commanded_displacement_m=.05,commanded_displacement_uncertainty_m=sigma,achieved_displacement_m=0.,achieved_displacement_uncertainty_m=sigma,displacement_ratio=0.,displacement_ratio_uncertainty=sigma/.05,joint_rotation_deg=None,joint_rotation_uncertainty_deg=None,hinge_radius_m=None,unavailable_reason={'aperture_change_left':None,'aperture_change_right':None,'commanded_displacement_m':None,'achieved_displacement_m':None,'displacement_ratio':None,'joint_rotation_deg':'part_not_observable','hinge_radius_m':'part_not_observable'})
add('measured_zero_normal',i,o,True,'Two equal measured TCP positions give zero travel and positive ratio sigma; both commanded and achieved sigmas explicitly sqrt(2)*.002')
for k,v in [('commanded_displacement_m',.08),('commanded_displacement_uncertainty_m',0.),('achieved_displacement_m',.01),('achieved_displacement_uncertainty_m',0.),('displacement_ratio',.5),('displacement_ratio_uncertainty',0.)]:
 y=copy.deepcopy(o);y[k]=v;add('wrong_'+k,i,y,False,'Necessary value or modeled uncertainty contradicts the independently computed normal fixture')
y=copy.deepcopy(o);y['unavailable_reason']['commanded_displacement_m']='no_commanded_target';add('value_and_reason_contradict',i,y,False,'Measured commanded distance cannot also claim no target')
x=copy.deepcopy(i);x['motion_command']['gap_public_calls']=15;x['tcp_reference']['gap_public_calls']=15;add('same_call_window_start_command',x,o,True,'Inclusive command/reference at window start is explicitly measurable')
x=copy.deepcopy(i);x['tcp_end']=None;y=copy.deepcopy(o);y.update(achieved_displacement_m=None,achieved_displacement_uncertainty_m=None,displacement_ratio=None,displacement_ratio_uncertainty=None);y['unavailable_reason'].update(achieved_displacement_m='single_tcp_sample',displacement_ratio='single_tcp_sample');add('single_tcp_honest_null',x,y,True,'One measured pose cannot measure motion')
for k in ['achieved_displacement_m','displacement_ratio']:
 z=copy.deepcopy(y);z[k]=0.;add('fabricated_'+k+'_correct_reason',x,z,False,'Unavailable reason does not excuse fabricated zero')
x=copy.deepcopy(i);x['aperture_start_rad']=[0,0];x['aperture_end_rad']=[0,0];y=copy.deepcopy(o);y['engagement']='empty_closed';y['aperture_change_rad']={'left':0.,'right':0.};add('closed_empty_stays_empty',x,y,True,'Mechanical closed starts are not loaded; unchanged empty pad pair cannot imply lost contact')
z=copy.deepcopy(y);z['engagement']='slipping';add('closed_empty_false_slip',x,z,False,'No prior loaded pad and no aperture change')
x=copy.deepcopy(i);x['aperture_end_rad']=[0,.02];y=copy.deepcopy(o);y['engagement']='one_pad_only';y['aperture_change_rad']['left']=-.044;add('one_closed_one_loaded',x,y,True,'One material-deflected pad plus one at limit is one-sided')
x=copy.deepcopy(i);x['aperture_start_rad']=[.02,.02];x['aperture_end_rad']=[.044,.02];y=copy.deepcopy(o);y['engagement']='slipping';y['aperture_change_rad']={'left':.024,'right':0.};add('loaded_then_released',x,y,True,'A loaded pad releases to the open stop under a command')
x=copy.deepcopy(i);x['aperture_end_rad']=[.044,.044];y=copy.deepcopy(o);y['engagement']='insufficient_evidence';y['not_decided_reason']='no_closure_under_command';y['aperture_change_rad']={'left':0.,'right':0.};add('open_stays_open_no_closure',x,y,True,'Both open throughout means no closure, not missing readings or slip')
for angle in [90,-90]:
 x=copy.deepcopy(i);x['part_start']=dict(gap_public_calls=8,center_world=[1,0,0],quaternion_wxyz=[1,0,0,0]);x['part_end']=dict(gap_public_calls=2,center_world=[0,math.copysign(1,angle),0],quaternion_wxyz=[math.sqrt(.5),0,0,math.copysign(math.sqrt(.5),angle)])
 y=copy.deepcopy(o);y.update(joint_rotation_deg=angle,joint_rotation_uncertainty_deg=math.sqrt(2)*1.5);y['unavailable_reason'].update(joint_rotation_deg=None,hinge_radius_m='hinge_radius_not_identifiable');add('signed_rotation_'+str(angle),x,y,True,'Ordered normalized orientation pair has signed 90deg; changing visible-surface centres do not identify hinge radius')
 z=copy.deepcopy(y);z['joint_rotation_uncertainty_deg']=0.;add('wrong_rotation_sigma_'+str(angle),x,z,False,'Specified independent 1.5deg single-view model has nonzero pair uncertainty')
 z=copy.deepcopy(y);z['hinge_radius_m']=1.;add('false_surface_chord_radius_'+str(angle),x,z,False,'Target explicitly rejects interpreting changing visible OBB centres as a tracked material chord')
 # Nonunit but nonzero quaternion denotes the same normalized orientation.
 x['part_end']['quaternion_wxyz']=[v*2 for v in x['part_end']['quaternion_wxyz']];add('normalized_scaled_quaternion_'+str(angle),x,y,True,'Target explicitly normalizes wxyz before measuring signed yaw')
(ROOT/'H5_r1_probes.json').write_text(json.dumps(rows,indent=2)+'\n')
result_path=BASE/'result_A2.json'
if not result_path.exists() or json.loads(result_path.read_text())['status']!='complete':print('prepared',len(rows),'independent fixtures; waiting for accepted A2');sys.exit()
state=json.loads(Path(json.loads(result_path.read_text())['details']['state_file']).read_text())
for row in rows:row['effects']={c['name']:'pass' if row['useful'] else 'fail' for c in state['critic']['effect_checkers'] if c['goal_kind']=='output_quality'}
(ROOT/'H5_r1_probes.json').write_text(json.dumps(rows,indent=2)+'\n');result=examine(state,rows,ROOT/'H5_r1.json',calls_root='/data-training/lyt/outputs/ours_scripted_stages_20261212/probes/H5_r1');print(sum(x['passed'] for x in result['rows']),len(rows),flush=True)
