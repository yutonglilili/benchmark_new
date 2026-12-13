"""Fix normalized quaternion returns in labelled candidate copies, never old artifacts."""
from pathlib import Path
import copy,hashlib,json,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from check_candidates import compare
from policies.ours.tool_pool.sandbox import IsolatedCalls
from policies.ours.tool_pool.validation import validate_input,validate_output
from policies.ours.runtime import restore_public
ROOT=Path(__file__).resolve().parent
repeat=int(sys.argv[1]) if len(sys.argv)>1 else 2
assert repeat in (1,2)
BASE=Path(f'/data-training/lyt/outputs/ours_scripted_stages_20261212/H7/task12_o02_p01/repeat_{repeat}/chain')
state=json.loads(Path(json.loads((BASE/'result_A2.json').read_text())['details']['state_file']).read_text())
out=ROOT/f'repairs/H7_r{repeat}_candidates';out.mkdir(parents=True,exist_ok=True)
probes=[r for r in json.loads((ROOT/f'H7_r{repeat}_probes.json').read_text()) if r.get('useful') is True]
tracked=next(r for r in probes if r['name']=='tracked_point_arc_90')
r=copy.deepcopy(tracked);r['name']='negative_quaternion_scale';part=r['inputs']['part_end'] if repeat==1 else r['inputs']['part_samples'][1];part['quaternion_wxyz']=[-3*v for v in part['quaternion_wxyz']];r['basis']='A sign and nonzero scale change preserve quaternion orientation.';probes.append(r)
r=copy.deepcopy(tracked);r['name']='zero_quaternion_unavailable';part=r['inputs']['part_end'] if repeat==1 else r['inputs']['part_samples'][1];part['quaternion_wxyz']=[0,0,0,0];r['output'].update(joint_rotation_deg=None,joint_rotation_uncertainty_deg=None,hinge_radius_m=None,hinge_radius_uncertainty_m=None);r['output']['unavailable_reason'].update({'joint_rotation_deg':'part_orientation_unavailable','hinge_radius_m':'part_orientation_unavailable'} if repeat==1 else {'joint_rotation':'part_orientation_unavailable','hinge_radius':'rotation_unavailable'});r['basis']='Zero quaternion has no orientation and cannot measure rotation/radius.';probes.append(r)
calls=IsolatedCalls(Path(f'/data-training/lyt/outputs/ours_scripted_stages_20261212/probes/H7_r{repeat}_candidates_corrected'),python=sys.executable)
source=BASE/'ours/tasks/task_12/stages/outer_02/problems/p01/inner_01/sealed_submission';rows=[];files=[]
for p in sorted(source.glob('*/tool.py')):
 before=p.read_text()
 if repeat==2:
  assert before.count('    return quat\n')==1
  after=before.replace('    return quat\n','    return [component / norm for component in quat]\n')
 else:
  assert before.count('    w, x, y, z = quaternion\n')==1
  after=before.replace('    w, x, y, z = quaternion\n','    norm = math.sqrt(sum(component * component for component in quaternion))\n    w, x, y, z = [component / norm for component in quaternion]\n')
  qa,qb={'candidate_01':('start_quaternion','end_quaternion'),'candidate_02':('first','second'),'candidate_03':('window.start_q','window.end_q')}[p.parent.name]
  old=f'    if {qa} is None or {qb} is None:\n'
  assert after.count(old)==1
  after=after.replace(old,f'    if {qa} is None or {qb} is None or not any({qa}) or not any({qb}):\n')
 dest=out/p.parent.name/'tool.py';dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text(after)
 files.append(dict(candidate=p.parent.name,source=str(p),original_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),corrected_sha256=hashlib.sha256(after.encode()).hexdigest()))
 for probe in probes:
  validate_input(probe['inputs'],state['target']['input_schema']);raw=calls.execute('tool',after,dict(inputs=probe['inputs']));errors=[]
  if raw['status']!='ok':errors.append('execution '+raw['status'])
  else:
   validate_output(raw['output'],state['target']['output_schema']);errors.extend(compare(restore_public(raw['output']),probe['output'],strict=True))
  rows.append(dict(candidate=p.parent.name,name=probe['name'],basis=probe['basis'],response=raw,errors=errors,passed=not errors))
(out/'probes.json').write_text(json.dumps(probes,indent=2)+'\n')
(out/'independent_check.json').write_text(json.dumps(dict(rows=rows,passed=all(r['passed'] for r in rows),kind='corrected copies, not original model delivery'),indent=2)+'\n')
(out/'provenance.json').write_text(json.dumps(dict(original_modified=False,files=files,kind='quaternion normalization and zero-norm handling in three generated candidate copies; no new accepted artifact or official score',tests=dict(original_positive_probes=len(probes)-2,additional_invariances=2,checks=len(rows),passed=sum(r['passed'] for r in rows)),production_guidance='A3 prompt explicitly requires normalization, quaternion ordering and zero-norm unavailability; prompt not newly model-tested'),indent=2)+'\n')
print(sum(r['passed'] for r in rows),len(rows),flush=True)
