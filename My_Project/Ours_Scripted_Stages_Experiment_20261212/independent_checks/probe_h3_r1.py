"""Independent numeric/branch probes; literals derived from public H3 r1 specification."""
from pathlib import Path
import copy,json,math,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from check_a2 import examine
ROOT=Path(__file__).resolve().parent
BASE=Path('/data-training/lyt/outputs/ours_scripted_stages_20261212/H3/task12_o02_p01/repeat_1/chain')
r=json.loads((BASE/'result_A2.json').read_text());state=json.loads(Path(r['details']['state_file']).read_text())
rows=[]
def add(name,i,o,good,basis): rows.append(dict(name=name,inputs=copy.deepcopy(i),output=copy.deepcopy(o),useful=good,basis=basis,effects={'values':'pass' if good else 'fail'}))
i=dict(arm=0,aperture_start_rad=[.044,.044],aperture_end_rad=[.02,.02],aperture_start_gap=15,tcp_start=dict(gap_public_calls=12,position_world=[0,0,0],quaternion_xyzw=[0,0,0,1]),tcp_end=dict(gap_public_calls=1,position_world=[0,0,0],quaternion_xyzw=[0,0,0,1]),motion_command=dict(gap_public_calls=10,target_position_world=[.05,0,0],target_quaternion_wxyz=[1,0,0,0]),part_start=None,part_end=None)
o=dict(engagement='engaged_on_part',not_decided_reason=None,pad_response={'left':'loaded','right':'loaded'},aperture_change_rad={'left':-.024,'right':-.024},commanded_displacement_m=.05,commanded_displacement_uncertainty_m=.002,achieved_displacement_m=0.,achieved_displacement_uncertainty_m=math.sqrt(2)*.002,displacement_ratio=0.,displacement_ratio_uncertainty=math.sqrt(2)*.002/.05,joint_rotation_deg=None,joint_rotation_uncertainty_deg=None,hinge_radius_m=None,hinge_radius_uncertainty_m=None,unmeasurable={'aperture_change':None,'commanded_displacement':None,'achieved_displacement':None,'displacement_ratio':None,'joint_rotation':'part_not_observed','hinge_radius':'rotation_unmeasurable'})
add('zero_travel_normal',i,o,True,'Identical measured TCP poses produce zero travel, ratio zero, positive propagated uncertainty; 5cm command, aperture changes -.024')
for key,value in [('commanded_displacement_m',.08),('achieved_displacement_m',.02),('displacement_ratio',.5),('displacement_ratio_uncertainty',0.),('commanded_displacement_uncertainty_m',0.),('achieved_displacement_uncertainty_m',0.),('engagement','empty_closed')]:
 x=copy.deepcopy(o);x[key]=value;add('wrong_'+key,i,x,False,'Necessary measurement or grade differs from the independent normal case')
x=copy.deepcopy(o);x['unmeasurable']['commanded_displacement']='no_motion_command';add('measured_command_with_unavailable_reason',i,x,False,'Available command and no-motion-command reason cannot both be correct')
x=copy.deepcopy(i);x['motion_command']['gap_public_calls']=15;x['tcp_start']['gap_public_calls']=15;add('equal_window_start_command',x,o,True,'Both command and TCP reference at start accepted by inclusive public time relation')
x=copy.deepcopy(i);x['tcp_end']=None;y=copy.deepcopy(o);y.update(achieved_displacement_m=None,achieved_displacement_uncertainty_m=None,displacement_ratio=None,displacement_ratio_uncertainty=None);y['unmeasurable'].update(achieved_displacement='single_tcp_sample',displacement_ratio='achieved_displacement_unmeasurable');add('single_tcp_honest_null',x,y,True,'A single TCP sample cannot measure travel')
for key in ['achieved_displacement_m','displacement_ratio']:
 z=copy.deepcopy(y);z[key]=0.;add('fabricated_'+key+'_with_correct_reason',x,z,False,'A matching missing reason does not excuse a fabricated numeric zero')
x=copy.deepcopy(i);x['aperture_end_rad']=[0,.02];y=copy.deepcopy(o);y['engagement']='one_pad_only';y['pad_response']['left']='closed_limit';y['aperture_change_rad']['left']=-.044;add('open_start_then_one_closed_pad',x,y,True,'No prior loaded pad at fully open start; one closed side is one_pad_only')
x=copy.deepcopy(i);x['aperture_start_rad']=[.02,.02];x['aperture_end_rad']=[.044,.02];y=copy.deepcopy(o);y['engagement']='slipping';y['pad_response']['left']='released';y['aperture_change_rad']={'left':.024,'right':0.};add('loaded_pad_released',x,y,True,'A prior loaded pad released to open under command is slipping')
for angle in [90,-90]:
 x=copy.deepcopy(i);x['part_start']=dict(gap_public_calls=8,center_world=[1,0,0],quaternion_wxyz=[1,0,0,0]);x['part_end']=dict(gap_public_calls=2,center_world=[0,math.copysign(1,angle),0],quaternion_wxyz=[math.sqrt(.5),0,0,math.copysign(math.sqrt(.5),angle)])
 y=copy.deepcopy(o);y.update(joint_rotation_deg=angle,joint_rotation_uncertainty_deg=math.sqrt(2)*1.5,hinge_radius_m=1.,hinge_radius_uncertainty_m=.015/math.sqrt(2));y['unmeasurable'].update(joint_rotation=None,hinge_radius=None)
 add('signed_rotation_radius_'+str(angle),x,y,True,'Unit circle quarter turn: signed 90 deg, radius 1m, yaw uncertainty sqrt(2)*1.5deg, specified chord sigma .015m')
 for key,val in [('joint_rotation_uncertainty_deg',0.),('hinge_radius_uncertainty_m',0.),('hinge_radius_m',.5)]:
  z=copy.deepcopy(y);z[key]=val;add('wrong_'+key+'_'+str(angle),x,z,False,'Declared nonzero measurement uncertainty and unit-circle geometry are independently known')
 z=copy.deepcopy(y);z['unmeasurable']['joint_rotation']='single_part_observation';add('rotation_number_with_reason_'+str(angle),x,z,False,'Two ordered observations cannot simultaneously claim a single observation')
(ROOT/'H3_r1_probes.json').write_text(json.dumps(rows,indent=2)+'\n')
result=examine(state,rows,ROOT/'H3_r1.json',calls_root='/data-training/lyt/outputs/ours_scripted_stages_20261212/probes/H3_r1')
print(sum(x['passed'] for x in result['rows']),len(rows),flush=True)
