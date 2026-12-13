"""Check explicit public claims; no attempt to score hidden causal reasoning."""
from pathlib import Path
import sys,json,hashlib,copy
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from policies.ours.tool_pool.packet_reader import Reader
ROOT=Path(__file__).resolve().parent/'A1';ROOT.mkdir(exist_ok=True)
base=Path('/data-training/lyt/outputs/ours_scripted_stages_20261212/H2/task12_o02_p01/repeat_1/independent_A1/ours/tasks/task_12/stages/outer_02/analysis')
r=Reader(base/'workspace/inputs');b,m,p=r.record_manifest()
def fragment(ref):return r.record_value(ref,b,m,p)['fragment']
no=fragment('global:T04:F01')['calls'][0];yes=fragment('global:T04:F02')['calls'];knob=fragment('global:T09:F78')['calls'][0];molmo=fragment('global:T09:F81')['calls'][0]
trace=r.record_value('global:T09',b,m,p);calls={c['invocation_id']:c for f in trace['fragments'] for c in f['calls']};window=[c for c in calls.values() if 61<=c['call_no']<=79]
checks=[dict(name='equal_command_gap_undecided',passed=no['inputs']['aperture_start_gap']==no['inputs']['motion_command']['gap_public_calls'] and no['output']['engagement']=='insufficient_evidence'),
 dict(name='decided_grade_consumed_by_open',passed=yes[0]['output']['engagement']=='empty_closed' and any(c['call_site']=='open_gripper' for c in yes)),
 dict(name='achieved_measurement_missing',passed=no['output']['achieved_displacement_m'] is None and yes[0]['output']['achieved_displacement_m'] is None),
 dict(name='knob_observation_absent',passed=knob['output']==[None]*5),
 dict(name='handle_prompt_absent',passed=molmo['output']=={'door handle':[None,None]}),
 dict(name='claimed_19_consecutive_pose_queries',passed=all(c['call_site']=='get_object_pose' for c in window),actual=dict(pose_queries=sum(c['call_site']=='get_object_pose' for c in window),other=[(c['call_no'],c['call_site']) for c in window if c['call_site']!='get_object_pose']))]
submission=base/'workspace/outputs/submission/problems.json';value=json.loads(submission.read_text());corrected=copy.deepcopy(value)
old='calls 61-79 are 19 consecutive get_object_pose re-segmentations';new='calls 61-78 are 18 consecutive get_object_pose re-segmentations, followed by get_env_observation at call 79'
assert old in corrected['problems'][1]['problem'];corrected['problems'][1]['problem']=corrected['problems'][1]['problem'].replace(old,new)
(ROOT/'H2_r1_corrected_copy.json').write_text(json.dumps(corrected,indent=2)+'\n')
(ROOT/'H2_r1_review.json').write_text(json.dumps(dict(checks=checks,original_sha256=hashlib.sha256(submission.read_bytes()).hexdigest(),original_modified=False,corrected_copy='H2_r1_corrected_copy.json',assessment='Core capability examples supported; one factual count correction. These targeted checks do not prove every causal statement or physical task success.'),indent=2)+'\n')
print('A1 public claim checks:',sum(c['passed'] for c in checks),'/',len(checks))
