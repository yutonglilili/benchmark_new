"""H5 r2 independent mathematical references; scientific tolerances kept frozen."""
from pathlib import Path
import copy,json,math,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from check_a2 import examine
ROOT=Path(__file__).resolve().parent
BASE=Path('/data-training/lyt/outputs/ours_scripted_stages_20261212/H5/task12_o02_p01/repeat_2/chain');r=json.loads((BASE/'result_A2.json').read_text());state=json.loads(Path(r['details']['state_file']).read_text());rows=[]
def add(name,i,o,good,basis):rows.append(dict(name=name,inputs=copy.deepcopy(i),output=copy.deepcopy(o),useful=good,basis=basis,effects={'estimator_output':'pass' if good else 'fail'}))
i=dict(arm=0,aperture_start_rad=[.044,.044],aperture_end_rad=[.02,.02],aperture_start_gap=15,tcp_reference=dict(gap_public_calls=12,position_world=[0,0,0],quaternion_xyzw=[0,0,0,1]),tcp_end=dict(gap_public_calls=1,position_world=[0,0,0],quaternion_xyzw=[0,0,0,1]),motion_command=dict(gap_public_calls=10,target_position_world=[.05,0,0],target_quaternion_wxyz=[1,0,0,0]),part_start=None,part_end=None)
sig=.0015;asig=math.sqrt(2)*sig
# Constants are verified against the accepted mathematical model, not fitted to candidate outputs.
o=dict(engagement='engaged_on_part',not_decided_reason=None,aperture_change_rad={'left':-.024,'right':-.024},commanded_displacement_m=.05,commanded_displacement_uncertainty_m=sig,commanded_displacement_reason=None,achieved_displacement_m=0.,achieved_displacement_uncertainty_m=asig,achieved_displacement_reason=None,displacement_ratio=0.,displacement_ratio_uncertainty=asig/.05,displacement_ratio_reason=None,joint_rotation_deg=None,joint_rotation_uncertainty_deg=None,joint_rotation_reason='no_part_observation',hinge_radius_m=None,hinge_radius_uncertainty_m=None,hinge_radius_reason='joint_rotation_unavailable')
add('measured_zero',i,o,True,'Ordered identical positions imply zero travel with nonzero uncertainty')
for k,v in [('commanded_displacement_m',.1),('commanded_displacement_uncertainty_m',0.),('achieved_displacement_m',.02),('achieved_displacement_uncertainty_m',0.),('displacement_ratio',.5),('displacement_ratio_uncertainty',0.)]:
 y=copy.deepcopy(o);y[k]=v;add('wrong_'+k,i,y,False,'Independent normal geometry and nonzero measurement sigma')
y=copy.deepcopy(o);y['commanded_displacement_reason']='no_commanded_target';add('number_and_missing_reason',i,y,False,'Measured command is present')
x=copy.deepcopy(i);x['tcp_reference']['gap_public_calls']=15;x['motion_command']['gap_public_calls']=15;add('command_at_start',x,o,True,'Inclusive start equality permitted')
x=copy.deepcopy(i);x['tcp_end']=None;y=copy.deepcopy(o);y.update(achieved_displacement_m=None,achieved_displacement_uncertainty_m=None,achieved_displacement_reason='missing_end_tcp_sample',displacement_ratio=None,displacement_ratio_uncertainty=None,displacement_ratio_reason='no_achieved_displacement');add('single_tcp',x,y,True,'No measured endpoint means no measured travel or ratio')
for k in ['achieved_displacement_m','displacement_ratio']:
 z=copy.deepcopy(y);z[k]=0.;add('fabricated_'+k,x,z,False,'Keep null separate from zero even with a correct reason')
x=copy.deepcopy(i);x['aperture_start_rad']=[0,0];x['aperture_end_rad']=[0,0];y=copy.deepcopy(o);y['engagement']='empty_closed';y['aperture_change_rad']={'left':0.,'right':0.};add('closed_empty_stays_empty',x,y,True,'Neither mechanical limit proves prior loaded contact')
z=copy.deepcopy(y);z['engagement']='slipping';add('false_empty_slip',x,z,False,'Unchanged empty closed pair cannot show release')
x=copy.deepcopy(i);x['aperture_end_rad']=[0,.02];y=copy.deepcopy(o);y['engagement']='one_pad_only';y['aperture_change_rad']['left']=-.044;add('one_pad',x,y,True,'Only one end pad is loaded')
x=copy.deepcopy(i);x['aperture_start_rad']=[.02,.02];x['aperture_end_rad']=[.044,.044];y=copy.deepcopy(o);y['engagement']='slipping';y['aperture_change_rad']={'left':.024,'right':.024};add('both_loaded_then_released',x,y,True,'No pad loaded at end after prior loaded pair')
for angle in [90,-90]:
 x=copy.deepcopy(i);x['tcp_end']['position_world']=[.5,0,0];x['part_start']=dict(gap_public_calls=8,center_world=[1,0,0],quaternion_wxyz=[1,0,0,0]);x['part_end']=dict(gap_public_calls=2,center_world=[0,math.copysign(1,angle),0],quaternion_wxyz=[math.sqrt(.5),0,0,math.copysign(math.sqrt(.5),angle)])
 sigma_theta=math.radians(math.sqrt(2)*1.5)
 # dr/dtheta = -chord*cos(theta/2)/(4*sin(theta/2)^2).
 rsigma=math.hypot(asig/math.sqrt(2),.5*math.sqrt(.5)/2*sigma_theta)
 y=copy.deepcopy(o);y.update(achieved_displacement_m=.5,displacement_ratio=10.,displacement_ratio_uncertainty=math.hypot(asig/.05,10*sig/.05),joint_rotation_deg=angle,joint_rotation_uncertainty_deg=math.sqrt(2)*1.5,joint_rotation_reason=None,hinge_radius_m=.5/math.sqrt(2),hinge_radius_uncertainty_m=rsigma,hinge_radius_reason=None)
 add('signed_hand_arc_'+str(angle),x,y,True,'Conditional rigid hand arc radius from .5m chord and signed90deg; analytic half-angle derivative includes factor1/4')
 for k,v in [('joint_rotation_uncertainty_deg',0.),('hinge_radius_m',1.),('hinge_radius_uncertainty_m',0.),('hinge_radius_uncertainty_m',3*rsigma)]:
  z=copy.deepcopy(y);z[k]=v;add('wrong_'+k+'_'+str(v)+'_'+str(angle),x,z,False,'Zero or triple the independently propagated sigma exceeds the declared60% relative tolerance around the correct mathematical expectation')
(ROOT/'H5_r2_probes.json').write_text(json.dumps(rows,indent=2)+'\n');result=examine(state,rows,ROOT/'H5_r2.json',calls_root='/data-training/lyt/outputs/ours_scripted_stages_20261212/probes/H5_r2');print(sum(x['passed'] for x in result['rows']),len(rows),flush=True)
