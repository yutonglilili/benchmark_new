"""Independent H6 r2 checks; no golden output is obtained from its critic."""
from pathlib import Path
import copy,json,math,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from check_a2 import examine
ROOT=Path(__file__).resolve().parent
BASE=Path('/data-training/lyt/outputs/ours_scripted_stages_20261212/H6/task12_o02_p01/repeat_2/chain')
state=json.loads(Path(json.loads((BASE/'result_A2.json').read_text())['details']['state_file']).read_text())
rows=[]
def add(name,i,o,good,basis):
 rows.append(dict(name=name,inputs=copy.deepcopy(i),output=copy.deepcopy(o),useful=good,basis=basis,
  effects={c['name']:'pass' if good else 'fail' for c in state['critic']['effect_checkers'] if c['goal_kind']=='output_quality'}))
i=dict(arm=0,aperture_start_rad=[.044,.044],aperture_end_rad=[.02,.02],aperture_start_gap=15,
 tcp_reference=dict(gap_public_calls=12,position_world=[0,0,0],quaternion_xyzw=[0,0,0,1]),
 tcp_end=dict(gap_public_calls=1,position_world=[0,0,0],quaternion_xyzw=[0,0,0,1]),
 motion_command=dict(gap_public_calls=10,target_position_world=[.05,0,0],target_quaternion_wxyz=[1,0,0,0]),part_start=None,part_end=None)
sig=.002;asig=math.sqrt(2)*sig
o=dict(engagement='engaged_on_part',not_decided_reason=None,aperture_change_rad={'left':-.024,'right':-.024},
 commanded_displacement_m=.05,commanded_displacement_uncertainty_m=sig,
 achieved_displacement_m=0.,achieved_displacement_uncertainty_m=asig,displacement_ratio=0.,displacement_ratio_uncertainty=asig/.05,
 joint_rotation_deg=None,joint_rotation_uncertainty_deg=None,hinge_radius_m=None,hinge_radius_uncertainty_m=None)
add('measured_zero',i,o,True,'Two ordered identical positions give zero travel, nonzero sigma and a zero ratio.')
for k,v in [('commanded_displacement_m',.1),('commanded_displacement_uncertainty_m',0.),('achieved_displacement_m',.02),('achieved_displacement_uncertainty_m',0.),('displacement_ratio',.5),('displacement_ratio_uncertainty',0.)]:
 y=copy.deepcopy(o);y[k]=v;add('wrong_'+k,i,y,False,'Independent distance geometry and the published positive uncertainty.')
x=copy.deepcopy(i);x['tcp_reference']['gap_public_calls']=15;x['motion_command']['gap_public_calls']=15
add('command_at_start',x,o,True,'The public H6 r2 contract includes equal reference and command gaps.')
x=copy.deepcopy(i);x['tcp_end']=None;y=copy.deepcopy(o)
y.update(achieved_displacement_m=None,achieved_displacement_uncertainty_m=None,displacement_ratio=None,displacement_ratio_uncertainty=None)
add('single_tcp',x,y,True,'One TCP sample cannot measure travel or the achieved/commanded ratio.')
for k in ['achieved_displacement_m','displacement_ratio']:
 z=copy.deepcopy(y);z[k]=0.;add('fabricated_'+k,x,z,False,'Unknown differs from a measured zero.')
for start,end,grade,reason,name in [([0,0],[0,0],'empty_closed',None,'closed_empty_stays_empty'),
 ([.044,.044],[.044,.044],'insufficient_evidence','contradictory_evidence','open_stays_open'),
 ([.044,.044],[0,.02],'one_pad_only',None,'open_to_one_pad'),
 ([.02,.02],[.044,.044],'slipping',None,'loaded_then_released'),
 ([.02,.02],[0,.02],'slipping',None,'loaded_then_one_lost')]:
 x=copy.deepcopy(i);x['aperture_start_rad']=start;x['aperture_end_rad']=end;y=copy.deepcopy(o)
 y.update(engagement=grade,not_decided_reason=reason,aperture_change_rad=dict(zip(['left','right'],[b-a for a,b in zip(start,end)])))
 add(name,x,y,True,'Mechanical open/closed limits are not prior loaded contact; one remaining pad after an open start is one-pad contact.')
 if name=='open_to_one_pad':
  z=copy.deepcopy(y);z['engagement']='slipping';add('false_open_start_slip',x,z,False,'An open start supplies no prior held material to lose.')
for angle in [90,-90,180]:
 x=copy.deepcopy(i);x['part_start']=dict(gap_public_calls=8,center_world=[1,0,0],quaternion_wxyz=[1,0,0,0])
 a=math.radians(angle);x['part_end']=dict(gap_public_calls=2,center_world=[math.cos(a),math.sin(a),0],quaternion_wxyz=[math.cos(a/2),0,0,math.sin(a/2)])
 y=copy.deepcopy(o);theta=abs(a);chord=2*math.sin(theta/2);sc=math.sqrt(2)*.005;st=math.radians(math.sqrt(2)*1.5)
 # This is only the declared effective OBB-centre statistic. It is NOT evidence
 # that the observed centre tracks a rigid material point or a physical hinge.
 rsig=math.hypot(sc/(2*math.sin(theta/2)),chord*math.cos(theta/2)/(4*math.sin(theta/2)**2)*st)
 y.update(joint_rotation_deg=angle,joint_rotation_uncertainty_deg=math.sqrt(2)*1.5,hinge_radius_m=1.,hinge_radius_uncertainty_m=rsig)
 add('declared_effective_arc_'+str(angle),x,y,True,'Published conditional OBB-centre statistic: unit circle, signed yaw and analytic first-order sigma; the published gates include 180 degrees.')
 if angle!=180:
  for k in ['joint_rotation_uncertainty_deg','hinge_radius_m','hinge_radius_uncertainty_m']:
   z=copy.deepcopy(y);z[k]=0.;add('wrong_'+k+'_'+str(angle),x,z,False,'A zero value contradicts the unit-circle calculation.')
  z=copy.deepcopy(x);z['part_end']['quaternion_wxyz']=[2*v for v in z['part_end']['quaternion_wxyz']]
  add('scaled_quaternion_'+str(angle),z,y,True,'Scaling a nonzero quaternion does not change its orientation.')
(ROOT/'H6_r2_probes.json').write_text(json.dumps(rows,indent=2)+'\n')
result=examine(state,rows,ROOT/'H6_r2.json',calls_root='/data-training/lyt/outputs/ours_scripted_stages_20261212/probes/H6_r2')
print(sum(x['passed'] for x in result['rows']),len(rows),flush=True)
review=dict(original_epoch=state['epoch_id'],checks=[
 dict(name='per_quantity_named_unavailability',passed=False,basis='A1 and target.objective require named unavailability for the required quantities; output_schema only supplies engagement.not_decided_reason, and prohibits extra keys.'),
 dict(name='hinge_identifiability',passed=False,basis='The input contains visible OBB centres without tracked-material-point or rigid correspondence evidence. Rotation/chord/dz gates cannot establish that assumption; an effective-centre statistic does not identify the requested physical hinge radius.'),
 dict(name='closed_open_boundaries',passed=all(r['passed'] for r in result['rows'] if r['name'] in ['closed_empty_stays_empty','open_stays_open','open_to_one_pad','false_open_start_slip']),basis='Independent state transition probes above.')],
 qualification='not_qualified',chain_decision='Do not launch A3 against the known-defective original A2 design; a correction is a separately labelled design revision, not a frozen-runtime repair.')
(ROOT/'H6_r2_design_review.json').write_text(json.dumps(review,indent=2)+'\n')
