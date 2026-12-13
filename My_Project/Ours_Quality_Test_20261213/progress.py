from pathlib import Path
import json,collections
for d in Path('/data-training/lyt/outputs/ours_quality_1213/quality').iterdir():
 c=collections.defaultdict(collections.Counter)
 for p in d.glob('*/independent_A4/ours/tasks/*/executions/*/attempts/*/record.json'):
  r=json.load(p.open());c[r['source_program_hash'][:6]][r['terminal_label']]+=1
 print(d.name,dict(c))
for d in Path('/data-training/lyt/outputs/ours_quality_1213_early/quality').iterdir():
 for p in d.glob('*/chain/ours/tasks/*/stages/*/problems/*/target_critic'):
  print(d.name,len(list(p.glob('scripted/attempts/*'))),[x.name for x in (p/'workspace/outputs/submission').glob('*')])
