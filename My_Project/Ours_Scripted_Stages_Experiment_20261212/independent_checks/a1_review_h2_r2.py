"""Review factual claims against exactly the fragments requested by H2 A1 repeat 2."""
from pathlib import Path
import sys,json,hashlib,copy,math
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from policies.ours.tool_pool.packet_reader import Reader
base=Path('/data-training/lyt/outputs/ours_scripted_stages_20261212/H2/task12_o02_p01/repeat_2/independent_A1/ours/tasks/task_12/stages/outer_02/analysis')
r=Reader(base/'workspace/inputs');b,m,p=r.record_manifest();refs=set()
for f in (base/'scripted/reads').glob('*.json'):
 for row in json.loads(f.read_text())['resources'].values():
  refs.update(x for x in row['query'].get('records',[]) if ':F' in x)
calls={}
for ref in sorted(refs):
 for call in r.record_value(ref,b,m,p)['fragment']['calls']:
  if isinstance(call.get('output'),dict) and 'engagement' in call['output']:calls[ref]=call
assert len(calls)==14
same=[ref for ref,c in calls.items() if c['inputs'].get('motion_command') and c['inputs']['motion_command']['gap_public_calls']==c['inputs']['aperture_start_gap']]
decided=[ref for ref,c in calls.items() if c['output']['engagement']!='insufficient_evidence']
checks=[dict(name='all_14_lack_measured_travel_rotation',passed=all(all(c['output'][k] is None for k in ['achieved_displacement_m','displacement_ratio','joint_rotation_deg']) for c in calls.values())),
 dict(name='nine_equal_gap_commands_undecided',passed=len(same)==9 and all(calls[ref]['output']['engagement']=='insufficient_evidence' for ref in same),actual=same),
 dict(name='three_decided_strictly_inside_window',passed=len(decided)==3 and all(calls[ref]['inputs']['motion_command']['gap_public_calls']<calls[ref]['inputs']['aperture_start_gap'] for ref in decided),actual=decided),
 dict(name='all_part_pairs_absent',passed=all(c['inputs'].get('part_start') is None and c['inputs'].get('part_end') is None for c in calls.values())),
 dict(name='three_empty_end_pad_pairs',passed=all(max(calls[ref]['inputs']['aperture_end_rad'])<.0015 for ref in ['global:T04:F02','global:T04:F03','global:T04:F06'])),
 dict(name='aperture_unit_in_problem_prose',passed=False,actual='Problem text says 6–7 mm; the corresponding reported pad readings are 0.00633/0.00623 rad. No length conversion is provided.')]
sub=base/'workspace/outputs/submission/problems.json';v=json.loads(sub.read_text());fixed=copy.deepcopy(v)
fixed['problems'][0]['problem']=fixed['problems'][0]['problem'].replace('(~6-7 mm)','(pad readings about 0.006–0.007 rad)')
root=Path(__file__).resolve().parent/'A1';(root/'H2_r2_corrected_copy.json').write_text(json.dumps(fixed,indent=2)+'\n')
(root/'H2_r2_review.json').write_text(json.dumps(dict(checks=checks,original_sha256=hashlib.sha256(sub.read_bytes()).hexdigest(),original_modified=False,corrected_copy='H2_r2_corrected_copy.json',review_scope='Six targeted factual checks; downstream benefit remains a hypothesis.',selected_fragments=sorted(refs)),indent=2)+'\n')
print(sum(x['passed'] for x in checks),'/',len(checks))
