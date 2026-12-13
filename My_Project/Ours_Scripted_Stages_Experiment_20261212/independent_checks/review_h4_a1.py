"""Factual spot checks of final A1; hypotheses are not treated as proven causes."""
from pathlib import Path
import json,sys,hashlib,math
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from policies.ours.tool_pool.packet_reader import Reader
ROOT=Path(__file__).resolve().parent/'A1'
for n in [1,2]:
 b=Path(f'/data-training/lyt/outputs/ours_scripted_stages_20261212/H4/task12_o02_p01/repeat_{n}/independent_A1/ours/tasks/task_12/stages/outer_02/analysis');r=Reader(b/'workspace/inputs');bind,manifest,prefix=r.record_manifest()
 facts={}
 for p in (b/'scripted/observed_calls').glob('*.json'):facts.update(json.loads(p.read_text()))
 traces={};calls={}
 for key,f in facts.items():
  if 'engagement' not in f['observed_output_fields']:continue
  trace,inv=key.split('/')
  if trace not in traces:traces[trace]=r.record_value(trace,bind,manifest,prefix)
  for fragment in traces[trace]['fragments']:
   for c in fragment['calls']:
    if c['invocation_id']==inv:calls[key]=c
 def fragment(ref):return r.record_value(ref,bind,manifest,prefix)['fragment']['calls']
 def pin(ref):return next(c for c in fragment(ref) if isinstance(c.get('output'),dict) and 'engagement' in c['output'])
 same=[c for c in calls.values() if c['inputs'].get('motion_command') and c['inputs']['motion_command']['gap_public_calls']==c['inputs']['aperture_start_gap']]
 count=14 if n==1 else 8;ties=8 if n==1 else 4
 checks=[dict(name='reported_sample_count',passed=len(calls)==count,actual=len(calls)),
  dict(name='reported_equal_gap_and_refusal_count' if n==1 else 'reported_equal_gap_count',passed=(sum(c['output'].get('not_decided_reason')=='no_motion_commanded' for c in same) if n==1 else len(same))==ties,actual_equal=len(same),actual_equal_and_no_motion=sum(c['output'].get('not_decided_reason')=='no_motion_commanded' for c in same)),
  dict(name='null_travel_and_rotation',passed=all(c['output']['achieved_displacement_m'] is None and c['output']['displacement_ratio'] is None and c['output']['joint_rotation_deg'] is None for c in calls.values())),
  dict(name='part_inputs_absent',passed=all(c['inputs'].get('part_start') is None and c['inputs'].get('part_end') is None for c in calls.values())),
  dict(name='two_engaged_command_magnitudes',passed=all(abs(pin(ref)['output']['commanded_displacement_m']-expected)<.0001 for ref,expected in [('global:T01:F03',.0864),('global:T01:F04',.1599)]))]
 if n==1:
  c=pin('global:T13:F02');checks.append(dict(name='pad_relaxation_rad',passed=any(abs(v-.0152)<.0001 for v in c['output']['aperture_change_rad'].values())))
 else:
  checks.append(dict(name='three_all_null_door_queries',passed=all(fragment(ref)[0]['output']==[None]*5 for ref in ['global:T01:F24','global:T01:F25','global:T01:F26'])))
 sub=b/'workspace/outputs/submission/problems.json'
 result=dict(checks=checks,original_sha256=hashlib.sha256(sub.read_bytes()).hexdigest(),assessment='Targeted recorded facts only. Consumer-benefit/physical-cause hypotheses and all proposed tool designs are not thereby proven.',host_sample_stats_used=True)
 (ROOT/f'H4_r{n}_review.json').write_text(json.dumps(result,indent=2)+'\n');print(n,sum(x['passed'] for x in checks),len(checks))
