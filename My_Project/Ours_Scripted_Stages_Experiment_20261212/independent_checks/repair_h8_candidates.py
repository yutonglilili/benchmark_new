"""Labelled H8 candidate corrections; originals and scores are immutable."""
from pathlib import Path
import copy,hashlib,itertools,json,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from check_candidates import compare
from policies.ours.tool_pool.sandbox import IsolatedCalls
from policies.ours.tool_pool.validation import validate_input,validate_output
from policies.ours.runtime import restore_public
R=Path(__file__).resolve().parent
read=lambda p:json.loads(Path(p).read_text())
write=lambda p,v:Path(p).write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n')
for n in [1,2]:
 base=Path(f'/data-training/lyt/outputs/ours_final_A3_verification_20261212/r{n}/H8/task12_o02_p01/repeat_1/independent_A3')
 source=base/'ours/tasks/task_12/stages/outer_02/problems/p01/inner_01/sealed_submission/candidate_03/tool.py'
 state=read(f'/data-training/lyt/outputs/ours_scripted_stages_20261212/H7/task12_o02_p01/repeat_{n}/chain/ours/tasks/task_12/outer_02/problems/p01/problem_state.json')
 before=source.read_text();out=R/f'repairs/H8_r{n}_candidate_03';out.mkdir(parents=True,exist_ok=True)
 probes=read(R/f'repairs/H7_r{n}_candidates/probes.json')
 if n==1:
  old="""    if reference_gap < command_gap:
        return None, 'tcp_pose_after_command'
    for gap in (command_gap, reference_gap):
        if gap < 0.0 or gap > start_gap:
            return None, 'sample_outside_window'
"""
  new="""    for gap in (command_gap, reference_gap):
        if gap < 0.0 or gap > start_gap:
            return None, 'sample_outside_window'
    if reference_gap < command_gap:
        return None, 'tcp_pose_after_command'
"""
  assert before.count(old)==1;after=before.replace(old,new)
  clarification='For commanded_displacement_m, use the first applicable unavailable reason in this order: no_motion_command, no_measured_tcp_pose, pose_order_unavailable, sample_outside_window, tcp_pose_after_command. An out-of-window command takes precedence over a reference pose later than that command.'
  target=copy.deepcopy(state['target']);target['output_description']+=' '+clarification
  write(out/'clarified_target.json',target)
  r=copy.deepcopy(next(p for p in probes if p['name']=='measured_zero'))
  r['name']='outside_window_and_pose_after_command';r['inputs']['motion_command']['gap_public_calls']=r['inputs']['aperture_start_gap']+1
  r['output'].update(engagement='insufficient_evidence',not_decided_reason='no_motion_commanded',commanded_displacement_m=None,commanded_displacement_uncertainty_m=None,achieved_displacement_m=None,achieved_displacement_uncertainty_m=None,displacement_ratio=None,displacement_ratio_uncertainty=None)
  r['output']['unavailable_reason'].update(commanded_displacement_m='sample_outside_window',achieved_displacement_m='command_outside_tcp_interval',displacement_ratio='commanded_displacement_unavailable')
  r['basis']='New explicit contract clarification: window membership precedes pose ordering; both conditions hold. Original public contract did not unambiguously order them.'
  probes.append(r)
  kind='contract clarification and matching candidate copy; original candidate reason was defensible under the ambiguous public prose'
  # Retain exact public evidence of the ambiguity; no hidden critic is disclosed to A3.
  write(out/'contract_evidence.json',dict(original_target=state['target'],original_critic_parameters=state['critic']['parameters'],original_scoring=state['critic']['scoring'],clarification=clarification,original_modified=False))
 else:
  old=before[before.index('_CATEGORY = {'):before.index('\n\n_GRADE =')]
  after=before.replace(old,"_CATEGORY = {signature: ('parked' if end == 'open' else end)\n             for (_, end), signature in _SIGNATURE.items()}")
  kind='incorrect destination-state lookup corrected by deriving categories from the existing transition signatures'
  # Independent public-rule oracle; no expected values are taken from any critic.
  baseline=next(p for p in probes if p['name']=='measured_zero')
  def grade(start,end):
   if any(a==.02 and b==.044 for a,b in zip(start,end)):return 'slipping',None
   if all(a==.044 for a in end):return 'insufficient_evidence','no_closure_under_command'
   if all(a==0 for a in end):return 'empty_closed',None
   if all(a==.02 for a in end):return 'engaged_on_part',None
   if .02 in end:return 'one_pad_only',None
   return 'insufficient_evidence','contradictory_evidence'
  for values in itertools.product((0,.02,.044),repeat=4):
   start,end=values[:2],values[2:];r=copy.deepcopy(baseline)
   r['name']='pad_states_'+('_'.join(str(v) for v in values));r['inputs']['aperture_start_rad']=list(start);r['inputs']['aperture_end_rad']=list(end)
   r['output']['engagement'],r['output']['not_decided_reason']=grade(start,end)
   r['output']['aperture_change_rad']=dict(left=end[0]-start[0],right=end[1]-start[1])
   r['basis']='Exhaustive 3^4 start/end pad-state partition from public H7 r2 rules, independently implemented.';probes.append(r)
 (out/'tool.py').write_text(after);write(out/'probes.json',probes)
 calls=IsolatedCalls(Path(f'/data-training/lyt/outputs/ours_final_A3_verification_20261212/repair_probes/r{n}'),python=sys.executable)
 rows=[]
 for probe in probes:
  validate_input(probe['inputs'],state['target']['input_schema']);raw=calls.execute('tool',after,dict(inputs=probe['inputs']));errors=[]
  if raw['status']!='ok':errors.append('execution '+raw['status'])
  else:
   validate_output(raw['output'],state['target']['output_schema']);errors.extend(compare(restore_public(raw['output']),probe['output'],strict=True))
  rows.append(dict(name=probe['name'],basis=probe['basis'],response=raw,errors=errors,passed=not errors))
 write(out/'independent_check.json',dict(rows=rows,passed=all(r['passed'] for r in rows),kind=kind,autonomous_model_result=False))
 write(out/'provenance.json',dict(kind=kind,source=str(source),original_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),corrected_sha256=hashlib.sha256(after.encode()).hexdigest(),original_modified=False,official_scores_modified=False,accepted_artifact_created=False,checks=len(rows),passed=sum(r['passed'] for r in rows)))
 print(n,sum(r['passed'] for r in rows),len(rows),flush=True)
