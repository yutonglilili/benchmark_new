"""Independent public geometry against an accepted E3 contract; no model calls."""
from pathlib import Path
from copy import deepcopy
import sys,math,json
PROJECT=Path('/data-training/lyt/ours_integrated_worktrees/E3/My_Project');sys.path.insert(0,str(PROJECT))
from policies.ours.tool_pool.validation import validate_input,validate_output
from policies.ours.tool_pool.ours_critic_api import public_case
from policies.ours.tool_pool.sandbox import IsolatedCalls
from scripts.ours.experiments.stagewise_replay import read,write
BASE=Path('/data-training/lyt/outputs/ours_integrated_repair_20261211/E3/task12_o02_p01/repeat_1/chain')
record=read(BASE/'result_A2.json');assert record['status']=='complete','only accepted frozen submissions may be checked'
state=read(record['details']['state_file']);sub=Path(state['source_submission']);OUT=BASE.parents[3]/'independent_checks/E3_task12';calls=IsolatedCalls(OUT/'calls',python=sys.executable)
case=dict(arm=0,aperture_start_rad=[.044,.044],aperture_end_rad=[.02,.044],aperture_start_gap=6,tcp_reference=dict(position_world=[0.,0.,0.],quaternion_xyzw=[0.,0.,0.,1.],gap_public_calls=4),tcp_end=None,motion_command=dict(target_position_world=[.1,0.,0.],target_quaternion_wxyz=[1.,0.,0.,0.],gap_public_calls=2),part_start=None,part_end=None)
good=dict(engagement='one_pad_only',aperture_interpretation='unilateral_contact',aperture_change_rad=dict(left=-.024,right=0.),aperture_change_uncertainty_rad=dict(left=.0005,right=.0005),commanded_displacement_m=.1,commanded_displacement_uncertainty_m=.002,achieved_displacement_m=None,achieved_displacement_uncertainty_m=None,displacement_ratio=None,displacement_ratio_uncertainty=None,joint_rotation_deg=None,joint_rotation_uncertainty_deg=None,hinge_radius_m=None,unavailable={'achieved_displacement_m':'No later measured TCP observation.','displacement_ratio':'Achieved distance is unmeasured.','joint_rotation_deg':'No pair of measured part orientations.','hinge_radius_m':'No sufficient measured arc.'})
rows=[]
def probe(name,inputs,output,expectation,reached=True):
 validate_input(inputs,state['target']['input_schema']);validate_output(output,state['target']['output_schema'])
 response=calls.execute('critic',state['critic_code'],dict(inputs=public_case(dict(inputs=inputs,context={})),output=output,references={},parameters=state['critic']['parameters']))
 effect=calls.execute('effect',state['critic_code'],dict(inputs=dict(checker_id=state['critic']['effect_checkers'][0]['checker_id'],goal_kind='output_quality',public_context={},subjects=[dict(inputs=inputs,output=output,subject_role='output')],checkpoint=dict(reached=reached,event='subject_output_available',operations=[])),references={},parameters=state['critic']['parameters']))
 rows.append(dict(name=name,independent_expectation=expectation,inputs=inputs,output=output,response=response,effect_response=effect))
probe('earlier_reference_correct',case,good,'Measured reference precedes command; Euclidean displacement is .1m.')
bad=deepcopy(good);bad['commanded_displacement_m']=2.
probe('wrong_commanded_distance',case,bad,'1.9m error with .002m uncertainty should fail necessary commanded-displacement quality.')
rot=deepcopy(case);rot['part_start']=dict(center_world=[0.,0.,0.],quaternion_wxyz=[1.,0.,0.,0.],gap_public_calls=5);rot['part_end']=dict(center_world=[0.,0.,0.],quaternion_wxyz=[math.sqrt(.5),0.,0.,math.sqrt(.5)],gap_public_calls=1)
for angle in (90.,0.):
 out=deepcopy(good);out.update(joint_rotation_deg=angle,joint_rotation_uncertainty_deg=1.);out['unavailable'].pop('joint_rotation_deg')
 probe('rotation_'+str(angle),rot,out,'Two distinct part orientations inside the window differ by +90deg about world z; zero must rank lower. Synthetic schema-valid coverage.')
measured=deepcopy(case);measured['tcp_end']=dict(position_world=[.05,0.,0.],quaternion_xyzw=[0.,0.,0.,1.],gap_public_calls=1)
out=deepcopy(good);out.update(achieved_displacement_m=.05,achieved_displacement_uncertainty_m=.002,displacement_ratio=.5,displacement_ratio_uncertainty=.02);out['unavailable'].pop('achieved_displacement_m');out['unavailable'].pop('displacement_ratio')
probe('measured_achieved',measured,out,'Later measured TCP moved .05m, giving ratio .5.')
bad=deepcopy(out);bad.update(achieved_displacement_m=2.,displacement_ratio=20.)
probe('wrong_achieved_and_ratio',measured,bad,'Two metres and ratio twenty are grossly wrong while all fields remain legal.')
probe('fabricated_achieved',case,out,'Without any later TCP capture achieved displacement and ratio are unknown.')
probe('checkpoint_missing',case,good,'Missing checkpoint yields unknown.',False)
result=dict(epoch=state['epoch_id'],source_submission=str(sub),source_files=state['source_files'],threshold=state['critic']['scoring']['ready_threshold'],rows=rows,limitations=['Public geometry only; no robot success conclusion.','Two-observation synthetic probes exercise legal contract paths; formal coverage is reported separately.','No execution_effect is declared.'])
write(OUT/'result.json',result)
print(json.dumps([dict(name=r['name'],response=r['response'],effect=r['effect_response']) for r in rows]))
