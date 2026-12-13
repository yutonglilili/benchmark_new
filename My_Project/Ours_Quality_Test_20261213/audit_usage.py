import json
from pathlib import Path
def read(p):return json.loads(Path(p).read_text())
seen=set();out=[]
for name in ['manifest','early']:
 root=Path(read(name+'.json')['output_root'])
 for r in read(name+'_usage.json')['rows']:
  d=read(root/r['details']);sums=[0,0]
  for ref in d['native_receipts']:
   if not Path(ref).parent.name.startswith('codex_call_'):continue
   assert ref not in seen
   seen.add(ref);v=read(ref);u=v.get('payload',v)['usage']
   sums[0]+=u['input_tokens'];sums[1]+=u['output_tokens']
  assert sums==[r['input_tokens'],r['output_tokens']],(r['stage'],sums)
  out.append(dict(sample=r['sample'],stage=r['stage'],native_calls=sum(Path(p).parent.name.startswith('codex_call_') for p in d['native_receipts']),tokens=sum(sums)))
print(len(out),len(seen),sum(x['tokens'] for x in out))
Path('native_usage.json').write_text(json.dumps(out,indent=2))
