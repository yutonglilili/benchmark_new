import json,time
from pathlib import Path
for f in ('manifest','early'):
 print(time.ctime(),(Path(f+'.log').read_text().splitlines() or ['preparing'])[-1])
 if not Path(f+'.json').exists():continue
 root=Path(json.load(open(f+'.json'))['output_root'])
 for base in sorted(root.glob('quality/*/*/*')):
  for result in base.glob('result*.json'):
   x=json.load(open(result));print(base.parts[-3],base.name,x.get('status'),str(x.get('error',''))[:160],len(list(base.glob('ours/tasks/*/stages/**/acceptance.json'))),len(list(base.glob('ours/tasks/*/executions/*/attempts/*/record.json'))))
