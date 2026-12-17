from pathlib import Path
import json,collections as C,csv,re
root=Path('/data-training/lyt/outputs/ours24_scripted_o5_i3_b4_w4_20261213/ours')
def read(p):return json.loads((root/p).read_bytes())
def snap(h):return read('library/snapshots/'+h+'.json')
s=snap(read('library/batches/batch_06/merge.json')['after'])
init=snap(read('library/batches/batch_01/start.json')['pool'])
new=set(s['tools'])-set(init['tools'])
stat=read('library/statistics/'+s['execution_stats_ref']+'.json')
for i in [3,5,16,18,22]:
 d=root/'tasks'/f'task_{i:02}'
 for p in (d/'final/heldout',root.parent.parent/'ours_evo10_retest_20261216'/d.name/'heldout'):
  if not p.exists():continue
  ts=read(p/'summary.json')['candidates'][0]['trials']
  texts=[(Path(t['artifact_dir'])/'summary.txt').read_text(errors='replace') for t in ts]
  for pat in {3:['screen order:','removed from the attempt set','carry verdict=lost','carry verdict=retained'],5:['seat ledger status=None action=None','grasp_seated|grasp_no_bar','grip_open_and_reinsert|grip_realign_and_reclose','pad_outside_bar_band'],16:['p02 screen: infeasible','hold tool authorises the carry','no lift and no carry'],18:['undeclared generated tool version: 0859a440'],22:['forecast_stance_adopted','leaf-advance: accepted','leaf-advance: rejected',"recovery: .*'outcome': True","recovery: .*'outcome': False"]}[i]:
   print(i,p.parent.name,pat,sum(len(re.findall(pat,x)) for x in texts),sum(bool(re.search(pat,x)) for x in texts),sum(bool(re.search(pat,x)) and t['task_completed'] for x,t in zip(texts,ts)))
