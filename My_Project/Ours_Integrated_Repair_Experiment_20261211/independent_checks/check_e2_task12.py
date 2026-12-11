"""Independent public mathematics; expectations are not copied from the critic."""
from pathlib import Path
import sys,json,math
from copy import deepcopy
PROJECT=Path('/data-training/lyt/ours_integrated_worktrees/E2/My_Project');sys.path.insert(0,str(PROJECT))
from policies.ours.tool_pool.validation import validate_input,validate_output
from policies.ours.tool_pool.ours_critic_api import public_case
from policies.ours.tool_pool.sandbox import IsolatedCalls
from policies.ours.tool_pool.storage import identity
from scripts.ours.experiments.stagewise_replay import read,write
BASE=Path('/data-training/lyt/outputs/ours_integrated_repair_20261211/E2/task12_o02_p01/repeat_1/chain')
record=read(BASE/'result_A2.json');state=read(record['details']['state_file']);sub=Path(state['source_submission'])
OUT=BASE.parents[3]/'independent_checks/E2_task12';calls=IsolatedCalls(OUT/'calls',python=sys.executable)
inputs=dict(arm=0,aperture_start_rad=[.044,.044],aperture_end_rad=[.02,.044],aperture_start_gap=6,
 tcp_reference=dict(position_world=[0.,0.,0.],quaternion_xyzw=[0.,0.,0.,1.],gap_public_calls=4),
 motion_command=dict(target_position_world=[.1,0.,0.],target_quaternion_wxyz=[1.,0.,0.,0.],gap_public_calls=2),part_start=None,part_end=None)
good=deepcopy(read(sub/'self_test_cases.json')[0]['output'])
good.update(engagement='one_pad_only',aperture_change_rad=dict(left=-.024,right=0.),pads=dict(left=dict(end_state='deflected'),right=dict(end_state='open_limit')))
good['commanded_displacement_m']=dict(value=.1,uncertainty_m=.002,reason=None)
rows=[]
def evaluate(name,case,output,expectation):
 validate_input(case,state['target']['input_schema']);validate_output(output,state['target']['output_schema'])
 request=dict(inputs=public_case(dict(inputs=case,context={})),output=output,references={},parameters=state['critic']['parameters'])
 response=calls.execute('critic',state['critic_code'],request)
 effect=calls.execute('effect',state['critic_code'],dict(inputs=dict(checker_id=state['critic']['effect_checkers'][0]['checker_id'],goal_kind='output_quality',public_context={},subjects=[dict(inputs=case,output=output,subject_role='output')],checkpoint=dict(reached=True,event='subject_output_available',operations=[])),references={},parameters=state['critic']['parameters']))
 rows.append(dict(name=name,independent_expectation=expectation,inputs=case,output=output,response=response,effect_response=effect))
 return response.get('assessment',{}).get('score')
expected='Reference gap 4 is earlier than command gap 2 (window end gap 0). Euclidean displacement from [0,0,0] to [0.1,0,0] is 0.1 m; measured output should outrank claiming it is unavailable.'
a=evaluate('earlier_reference_correct',inputs,good,expected)
bad=deepcopy(good);bad['commanded_displacement_m']=dict(value=None,uncertainty_m=None,reason='reference_after_command')
b=evaluate('earlier_reference_false_unavailable',inputs,bad,expected)
equal=deepcopy(inputs);equal['tcp_reference']['gap_public_calls']=2
c=evaluate('equal_reference_correct',equal,good,'Same-time reference is allowed; distance is 0.1 m.')
bad=deepcopy(good);bad['commanded_displacement_m']['value']=2.
d=evaluate('equal_reference_wrong_distance',equal,bad,'2 m is a 1.9 m error with 0.002 m stated uncertainty; necessary distance must affect useful-quality judgment.')
rot=deepcopy(equal);rot['part_start']=dict(center_world=[0.,0.,0.],quaternion_wxyz=[1.,0.,0.,0.],gap_public_calls=5);rot['part_end']=dict(center_world=[0.,0.,0.],quaternion_wxyz=[math.sqrt(.5),0.,0.,math.sqrt(.5)],gap_public_calls=1)
outputs=[]
for angle in (90.,0.):
 candidate=deepcopy(good);candidate['joint_rotation_deg']=dict(value=angle,uncertainty_deg=1.,sign_convention='positive_ccw_about_world_z',reason=None)
 outputs.append(evaluate('rotation_'+str(angle),rot,candidate,'Identity to +90 degrees about world z at distinct correctly ordered gaps; this is schema-legal but exceeds the preparer’s one-observation coverage. Record that scope limitation.'))
result=dict(epoch=state['epoch_id'],source_submission=str(sub),source_files=state['source_files'],rows=rows,checks=dict(earlier_reference_rank_correct=a is not None and b is not None and a>b,wrong_distance_below_threshold=d is not None and d<state['critic']['scoring']['ready_threshold'],rotation_ordering_correct=outputs[0] is not None and outputs[1] is not None and outputs[0]>outputs[1]),limitations=['Independent mathematics only; no robot success conclusion.','Rotation synthetic uses schema-legal two-observation input outside current preparer coverage; contract prose is inconsistent about that scope.','No execution_effect checker declared; no physical effect test claimed.'])
write(OUT/'result.json',result)
print(json.dumps(dict(scores=[a,b,c,d,*outputs],checks=result['checks'],result=str(OUT/'result.json'))))
