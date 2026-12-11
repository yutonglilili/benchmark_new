"""Independent mathematical checks of every accepted E0 chain candidate."""
from pathlib import Path
from copy import deepcopy
import sys,json,math
PROJECT=Path('/data-training/lyt/ours_integrated_worktrees/E0/My_Project');sys.path.insert(0,str(PROJECT))
from scripts.ours.experiments.stagewise_replay import read,write
from policies.ours.tool_pool.sandbox import IsolatedCalls
from policies.ours.tool_pool.validation import validate_input,validate_output
from policies.ours.runtime import restore_public
BASE=Path('/data-training/lyt/outputs/ours_integrated_repair_20261211/E0/task12_o02_p01/repeat_1/chain')
assert read(BASE/'result_chain.json')['status']!='running','check accepted stages after chain terminates'
state=read(read(BASE/'result_A2.json')['details']['state_file']);OUT=BASE.parents[3]/'independent_checks/E0_chain';calls=IsolatedCalls(OUT/'calls',python=sys.executable)
reference=read(BASE.parents[3]/'independent_checks/E0_task12/result.json')
selected=[r for r in reference['rows'] if r['name'] in ['earlier_reference_correct','rotation_90.0','measured_achieved']]
rows=[]
for stage in sorted((BASE/'ours/tasks/task_12/stages/outer_02/problems/p01').glob('inner_*')):
 sub=stage/'sealed_submission'
 if not (stage/'acceptance.json').exists():continue
 for tool in sorted(sub.glob('*/tool.py')):
  for probe in selected:
   inputs=probe['inputs'];validate_input(inputs,state['target']['input_schema'])
   response=calls.execute('tool',tool.read_text(),dict(inputs=inputs))
   output=restore_public(response.get('output'));checks={};error=None
   try:
    validate_output(output,state['target']['output_schema'])
    expected={'engagement':'one_pad_only','commanded_displacement_m':.1,'achieved_displacement_m':.05 if probe['name']=='measured_achieved' else None,'displacement_ratio':.5 if probe['name']=='measured_achieved' else None,'joint_rotation_deg':90. if probe['name']=='rotation_90.0' else None}
    for key,value in expected.items():
     actual=output[key];checks[key]=abs(actual-value)<1e-8 if isinstance(value,float) and isinstance(actual,(float,int)) else actual==value
    checks['aperture_change']=abs(output['aperture_change_rad']['left']+.024)<1e-8 and abs(output['aperture_change_rad']['right'])<1e-8
   except Exception as exc:error=str(exc)
   rows.append(dict(stage=stage.name,candidate=tool.parent.name,source=str(tool),probe=probe['name'],independent_expectation=probe['independent_expectation'],response=response,checks=checks,error=error,passed=bool(checks) and all(checks.values()) and error is None))
write(OUT/'result.json',dict(epoch=state['epoch_id'],rows=rows,passed=sum(r['passed'] for r in rows),total=len(rows),limitations=['Three independent geometry inputs per accepted candidate; not exhaustive functional validation.','Two-observation probes exceed original formal prepared coverage.','No robot execution or success conclusion.']))
print(json.dumps(dict(passed=sum(r['passed'] for r in rows),total=len(rows),failures=[{k:r[k] for k in ['stage','candidate','probe','checks','error']} for r in rows if not r['passed']])))
