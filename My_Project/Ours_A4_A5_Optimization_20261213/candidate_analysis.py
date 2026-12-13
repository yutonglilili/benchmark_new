from pathlib import Path
from collections import Counter
import json
D=Path(__file__).resolve().parent/'results'
root=Path('/data-training/lyt/outputs')
old=root/'ours_three_tasks_scripted_o5_i3_w4_20261212_1853/execution/ours/tasks'
out=[]
for arm in ('baseline','scripted_v2','a4_reuse'):
 for sample in ('task11_o04','task12_o03','task15_o05'):
  base=root/'ours_a45_paired_20261213'/arm/sample/'repeat_1/independent_A4/behavior'
  versions=json.loads((old/('task_'+sample[4:6])/('outer_'+sample[-2:])/'C_t.json').read_text())
  rows=json.loads((base/'wave.json').read_text())['rows']
  for pid in sorted(set(r['program_id'] for r in rows)):
   trials=[r for r in rows if r['program_id']==pid]
   assert sorted(r['seed'] for r in trials)==list(range(1,13))
   candidates={}
   for v,meta in versions.items():
    calls=Counter()
    checks=Counter()
    seeds=[]
    for r in trials:
     cs=[c for c in r['calls'] if c['version']==v]
     if cs:seeds.append(r['seed'])
     calls.update(c['status'] for c in cs)
     ids={c['invocation_id'] for c in cs}
     checks.update(e['goal_kind']+'/'+e['status'] for e in r['effects'] if ids.intersection(e['subjects']))
    candidates[meta['selection_name']]=dict(calls=calls,checks=checks,seeds=sorted(seeds))
   wins=sorted(r['seed'] for r in trials if r['task_outcome']=='success')
   out.append(dict(arm=arm,sample=sample,program_id=pid,winning_seeds=wins,candidates=candidates))
   print(arm,sample,wins,[(k,sum(c['calls'].values()),dict(c['checks'])) for k,c in candidates.items()])
(D/'candidate_analysis.json').write_text(json.dumps(out,indent=2))
