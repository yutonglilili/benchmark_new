"""H7 r2 public-contract analytic probes; independent of generated expected_code."""
from pathlib import Path
import copy,json,math,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from check_a2 import examine
ROOT=Path(__file__).resolve().parent
BASE=Path('/data-training/lyt/outputs/ours_scripted_stages_20261212/H7/task12_o02_p01/repeat_2/chain')
rows=[]
def add(name,i,o,good,basis):rows.append(dict(name=name,inputs=copy.deepcopy(i),output=copy.deepcopy(o),useful=good,basis=basis))
ref=dict(gap_public_calls=12,position_world=[0,0,0],quaternion_xyzw=[0,0,0,1]);end=dict(gap_public_calls=1,position_world=[0,0,0],quaternion_xyzw=[0,0,0,1])
i=dict(arm=0,aperture_start_rad=[.044,.044],aperture_end_rad=[.02,.02],aperture_start_gap=15,tcp_samples=[ref,end],motion_command=dict(gap_public_calls=10,target_position_world=[.05,0,0],target_quaternion_wxyz=[1,0,0,0]),part_samples=[])
sig=math.sqrt(2)*.005;apsig=math.sqrt(2)*.001
o=dict(engagement='engaged_on_part',not_decided_reason=None,aperture_change_rad={'left':-.024,'right':-.024},aperture_change_uncertainty_rad={'left':apsig,'right':apsig},commanded_displacement_m=.05,commanded_displacement_uncertainty_m=sig,achieved_displacement_m=0.,achieved_displacement_uncertainty_m=sig,displacement_ratio=0.,displacement_ratio_uncertainty=sig/.05,joint_rotation_deg=None,joint_rotation_uncertainty_deg=None,hinge_radius_m=None,hinge_radius_uncertainty_m=None,unavailable_reason=dict(aperture_change_left=None,aperture_change_right=None,commanded_displacement=None,achieved_displacement=None,displacement_ratio=None,joint_rotation='no_part_sample',hinge_radius='no_part_sample'))
add('measured_zero',i,o,True,'Ordered coincident TCP positions measure zero, with the published positive sigma.')
for k,v in [('commanded_displacement_m',.1),('commanded_displacement_uncertainty_m',0.),('achieved_displacement_m',.02),('achieved_displacement_uncertainty_m',0.),('displacement_ratio',.5),('displacement_ratio_uncertainty',0.)]:
 y=copy.deepcopy(o);y[k]=v;add('wrong_'+k,i,y,False,'Euclidean distance and published nonzero uncertainty independently determine the expected number.')
y=copy.deepcopy(o);y['aperture_change_uncertainty_rad']['right']=0.;add('wrong_pad_sigma',i,y,False,'Independent end-minus-start aperture sigma is sqrt(2)*.001 per pad.')
y=copy.deepcopy(o);y['unavailable_reason']['commanded_displacement']='no_motion_command';add('measured_with_missing_reason',i,y,False,'The measured command cannot simultaneously claim no command.')
x=copy.deepcopy(i);x['motion_command']['gap_public_calls']=15;y=copy.deepcopy(o);y.update(commanded_displacement_m=None,commanded_displacement_uncertainty_m=None,displacement_ratio=None,displacement_ratio_uncertainty=None);y['unavailable_reason'].update(commanded_displacement='tcp_sample_not_before_command',displacement_ratio='commanded_displacement_unavailable')
add('command_at_start',x,y,True,'Engagement includes a command at the window start; strict-before-command numerical reference is separately unavailable in this public contract.')
x=copy.deepcopy(i);x['tcp_samples']=[ref];y=copy.deepcopy(o);y.update(achieved_displacement_m=None,achieved_displacement_uncertainty_m=None,displacement_ratio=None,displacement_ratio_uncertainty=None);y['unavailable_reason'].update(achieved_displacement='single_tcp_sample',displacement_ratio='achieved_displacement_unavailable')
add('single_tcp',x,y,True,'One TCP observation cannot measure achieved travel.')
z=copy.deepcopy(y);z['achieved_displacement_m']=0.;add('fabricated_zero_with_reason',x,z,False,'The correct unavailable reason cannot excuse a fabricated numeric zero.')
for start,finish,grade,reason,name in [([0,0],[0,0],'empty_closed',None,'empty_closed'),([.044,.044],[.044,.044],'insufficient_evidence','no_closure_under_command','stays_open'),([.044,.044],[0,.02],'one_pad_only',None,'open_to_one_pad'),([.02,.02],[.044,.044],'slipping',None,'loaded_then_released')]:
 x=copy.deepcopy(i);x.update(aperture_start_rad=start,aperture_end_rad=finish);y=copy.deepcopy(o);y.update(engagement=grade,not_decided_reason=reason,aperture_change_rad=dict(zip(['left','right'],[b-a for a,b in zip(start,finish)])));add(name,x,y,True,'Open and closed-empty limits are unloaded; an open-to-one-pad transition is not loss of prior held contact.')
 if name=='open_to_one_pad':
  z=copy.deepcopy(y);z['engagement']='slipping';add('false_open_start_slip',x,z,False,'No previously loaded start pad is present.')
x=copy.deepcopy(i);x['aperture_end_rad'][0]=None;y=copy.deepcopy(o);y.update(engagement='insufficient_evidence',not_decided_reason='aperture_unavailable');y['aperture_change_rad']['left']=None;y['aperture_change_uncertainty_rad']['left']=None;y['unavailable_reason']['aperture_change_left']='aperture_reading_missing';add('missing_one_pad',x,y,True,'A missing reading is not zero; the other pad remains independently measurable.')
x=copy.deepcopy(i);x['motion_command']['target_position_world']=[0,0,0];y=copy.deepcopy(o);y.update(commanded_displacement_m=0.,displacement_ratio=None,displacement_ratio_uncertainty=None);y['unavailable_reason']['displacement_ratio']='zero_commanded_displacement';add('zero_command',x,y,True,'A zero denominator makes only the ratio unavailable.')
for angle in [90,-90,180]:
 a=math.radians(angle);s=dict(gap_public_calls=8,center_world=[1,0,0],quaternion_wxyz=[1,0,0,0],tracked_point_world=None,tracked_feature_id=None);e=dict(gap_public_calls=2,center_world=[math.cos(a),math.sin(a),0],quaternion_wxyz=[math.cos(a/2),0,0,math.sin(a/2)],tracked_point_world=None,tracked_feature_id=None)
 x=copy.deepcopy(i);x['part_samples']=[s,e];y=copy.deepcopy(o);y.update(joint_rotation_deg=angle,joint_rotation_uncertainty_deg=math.sqrt(2)*1.5);y['unavailable_reason'].update(joint_rotation=None,hinge_radius='no_tracked_material_point')
 add('obb_only_'+str(angle),x,y,True,'Signed yaw is observable; OBB-centre motion alone does not identify physical hinge radius.')
 x=copy.deepcopy(x)
 for p in x['part_samples']:p['tracked_point_world']=p['center_world'].copy();p['tracked_feature_id']='rigid_panel_point_1'
 theta=abs(a);chord=2*math.sin(theta/2);rsig=math.hypot(math.sqrt(2)*.002/(2*math.sin(theta/2)),chord*math.cos(theta/2)/(4*math.sin(theta/2)**2)*math.radians(math.sqrt(2)*1.5))
 y=copy.deepcopy(y);y.update(hinge_radius_m=1.,hinge_radius_uncertainty_m=rsig);y['unavailable_reason']['hinge_radius']=None
 add('tracked_point_arc_'+str(angle),x,y,True,'Explicit same material point on a unit-radius planar circle; independently differentiated chord formula, including pi.')
 for k in ['hinge_radius_m','hinge_radius_uncertainty_m','joint_rotation_uncertainty_deg']:
  z=copy.deepcopy(y);z[k]=0.;add('wrong_'+k+'_'+str(angle),x,z,False,'A numeric zero contradicts unit-radius geometry and the positive published uncertainty.')
 if angle==90:
  z=copy.deepcopy(x);z['part_samples'][1]['quaternion_wxyz']=[2*v for v in z['part_samples'][1]['quaternion_wxyz']];add('scaled_quaternion',z,y,True,'A nonzero scale leaves quaternion orientation unchanged.')
  z=copy.deepcopy(x);z['part_samples'][1]['tracked_feature_id']='different_material_point';v=copy.deepcopy(y);v.update(hinge_radius_m=None,hinge_radius_uncertainty_m=None);v['unavailable_reason']['hinge_radius']='tracked_feature_mismatch';add('different_tracked_points',z,v,True,'Different material point IDs do not define a rigid circular chord.')
(ROOT/'H7_r2_probes.json').write_text(json.dumps(rows,indent=2)+'\n')
p=BASE/'result_A2.json'
if not p.exists() or json.loads(p.read_text())['status']!='complete':print('prepared',len(rows));sys.exit()
state=json.loads(Path(json.loads(p.read_text())['details']['state_file']).read_text())
for row in rows:row['effects']={c['name']:'pass' if row['useful'] else 'fail' for c in state['critic']['effect_checkers'] if c['goal_kind']=='output_quality'}
(ROOT/'H7_r2_probes.json').write_text(json.dumps(rows,indent=2)+'\n')
r=examine(state,rows,ROOT/'H7_r2.json',calls_root='/data-training/lyt/outputs/ours_scripted_stages_20261212/probes/H7_r2');print(sum(x['passed'] for x in r['rows']),len(rows),flush=True)
