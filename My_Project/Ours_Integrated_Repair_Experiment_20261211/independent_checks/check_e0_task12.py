"""Independent public geometry probes against the frozen E0 contract."""
from pathlib import Path
from copy import deepcopy
import sys, math, json
PROJECT=Path('/data-training/lyt/ours_integrated_worktrees/E0/My_Project');sys.path.insert(0,str(PROJECT))
from policies.ours.tool_pool.validation import validate_input, validate_output
from policies.ours.tool_pool.ours_critic_api import public_case
from policies.ours.tool_pool.sandbox import IsolatedCalls
from scripts.ours.experiments.stagewise_replay import read,write
BASE=Path('/data-training/lyt/outputs/ours_integrated_repair_20261211/E0/task12_o02_p01/repeat_1/chain')
state=read(read(BASE/'result_A2.json')['details']['state_file']);sub=Path(state['source_submission'])
OUT=BASE.parents[3]/'independent_checks/E0_task12';calls=IsolatedCalls(OUT/'calls',python=sys.executable)
case=dict(arm=0,aperture_start_rad=[.044,.044],aperture_end_rad=[.02,.044],aperture_start_gap=6,tcp_reference=dict(position_world=[0.,0.,0.],quaternion_xyzw=[0.,0.,0.,1.],gap_public_calls=4),tcp_end=None,motion_command=dict(target_position_world=[.1,0.,0.],target_quaternion_wxyz=[1.,0.,0.,0.],gap_public_calls=2),part_start=None,part_end=None)
# The authored example supplies only field shape and unavailable-field names.
# Geometry and expected ordering below are independently specified.
good=deepcopy(read(sub/'self_test_cases.json')[0]['output'])
good.update(engagement='one_pad_only',aperture_change_rad=dict(left=-.024,right=0.),commanded_displacement_m=.1)
rows=[]
def probe(name,inputs,output,expectation,reached=True):
 validate_input(inputs,state['target']['input_schema']);validate_output(output,state['target']['output_schema'])
 response=calls.execute('critic',state['critic_code'],dict(inputs=public_case(dict(inputs=inputs,context={})),output=output,references={},parameters=state['critic']['parameters']))
 effect=calls.execute('effect',state['critic_code'],dict(inputs=dict(checker_id=state['critic']['effect_checkers'][0]['checker_id'],goal_kind='output_quality',public_context={},subjects=[dict(inputs=inputs,output=output,subject_role='output')],checkpoint=dict(reached=reached,event='subject_output_available',operations=[])),references={},parameters=state['critic']['parameters']))
 rows.append(dict(name=name,independent_expectation=expectation,inputs=inputs,output=output,response=response,effect_response=effect))
probe('earlier_reference_correct',case,good,'gap4 precedes gap2; norm([.1,0,0]-[0,0,0])=.1m.')
bad=deepcopy(good);bad['commanded_displacement_m']=2.
probe('wrong_commanded_distance',case,bad,'1.9m error must reduce quality below the declared useful threshold.')
bad=deepcopy(good);bad.update(commanded_displacement_m=None,commanded_displacement_uncertainty_m=None,commanded_displacement_unavailable_reason='unordered_samples')
probe('false_unavailable',case,bad,'Earlier reference is available; false unavailability must rank below correct measurement.')
rot=deepcopy(case);rot['part_start']=dict(center_world=[0.,0.,0.],quaternion_wxyz=[1.,0.,0.,0.],gap_public_calls=5);rot['part_end']=dict(center_world=[0.,0.,0.],quaternion_wxyz=[math.sqrt(.5),0.,0.,math.sqrt(.5)],gap_public_calls=1)
for angle in (90.,0.):
 out=deepcopy(good);out.update(joint_rotation_deg=angle,joint_rotation_uncertainty_deg=1.,joint_rotation_unavailable_reason=None)
 probe('rotation_'+str(angle),rot,out,'Two distinct measured orientations differ by +90 degrees about world z; zero is wrong. Synthetic coverage beyond sampled single-observation windows.')
measured=deepcopy(case);measured['tcp_end']=dict(position_world=[.05,0.,0.],quaternion_xyzw=[0.,0.,0.,1.],gap_public_calls=1)
out=deepcopy(good);out.update(achieved_displacement_m=.05,achieved_displacement_uncertainty_m=.002,achieved_displacement_unavailable_reason=None,displacement_ratio=.5,displacement_ratio_uncertainty=.02,displacement_ratio_unavailable_reason=None)
probe('measured_achieved',measured,out,'Measured later TCP has moved .05m, which is .5 of the .1m command.')
bad=deepcopy(good);bad.update(achieved_displacement_m=.05,achieved_displacement_uncertainty_m=.002,achieved_displacement_unavailable_reason=None,displacement_ratio=.5,displacement_ratio_uncertainty=.02,displacement_ratio_unavailable_reason=None)
probe('fabricated_achieved',case,bad,'Without a later TCP capture achieved displacement and ratio are unknown; a confident fabricated measurement must not pass its validity check.')
probe('checkpoint_missing',case,good,'Checkpoint not reached must yield unknown.',False)
result=dict(epoch=state['epoch_id'],source_submission=str(sub),source_files=state['source_files'],threshold=state['critic']['scoring']['ready_threshold'],rows=rows,limitations=['Only independent public mathematics, not robot success.','Rotation and achieved probes exercise schema-authorized two-observation paths beyond sampled preparer coverage.','Only output_quality declared; no execution_effect claimed.'])
write(OUT/'result.json',result)
for row in rows:print(row['name'],json.dumps(dict(score=row['response'].get('assessment'),effect=row['effect_response'])))
