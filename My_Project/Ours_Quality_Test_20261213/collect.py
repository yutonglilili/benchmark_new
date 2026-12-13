from pathlib import Path
import json,shutil,collections
D=Path(__file__).parent.resolve()
def read(p):return json.loads(p.read_text())
def dump(p,v):
 p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,ensure_ascii=False,indent=2))
rows=[];receipts=set();stats={}
for name in ['manifest','early']:
 root=Path(read(D/(name+'.json'))['output_root'])
 for row in read(D/(name+'_usage.json'))['rows']:
  d=read(root/row['details']);dump(D/'records'/row['details'],d)
  for r in d['receipts']:
   assert r['response_id'] not in receipts
   receipts.add(r['response_id'])
  assert row['usage_complete'] and row['compaction_metering_complete'] and row['input_tokens']+row['output_tokens']==row['total_tokens']
  rows.append(row)
 for p in root.glob('quality/*/*/*/ours/tasks/*/stages/**/acceptance.json'):
  stage=p.parent;dest=D/'deliveries'/stage.relative_to(root)
  dump(dest/'acceptance.json',read(p))
  for f in (stage/'sealed_submission').rglob('*'):
   if f.is_file() and f.suffix in ('.py','.json'):
    t=dest/f.relative_to(stage/'sealed_submission');t.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(f,t)
 for p in root.glob('quality/*/*/*/ours/tasks/*/outer_*/problems/*/*/*.json'):
  if p.name in ('feedback.json','receipt.json'):dump(D/'records'/p.relative_to(root),read(p))
 for p in root.glob('quality/*/*/*/result*.json'):dump(D/'results'/p.relative_to(root),read(p))
 for p in root.glob('quality/*/*/*/behavior/report.json'):
  w=read(p.parent/'wave.json')['rows'];m=read(p.parent/'matrix.json')['records'];a=read(p)
  assert len(w)==len(m)==a['program_count']*12 and all(i['trusted_terminal'] for i in m)
  assert {i['execution_id'] for i in m}=={i['execution_id'] for i in w}
  for pid,s in a['scores'].items():
   sub=[i for i in w if i['program_id']==pid]
   assert sorted(i['seed'] for i in sub)==list(range(1,13))
   assert sum(i['task_outcome']=='success' for i in sub)==round(s['success_rate']*12)
  stats[p.parts[-5]]=dict(scores=[round(v['success_rate']*12) for v in a['scores'].values()],errors=sum(not i['native_trial']['execution_success'] for i in m))
  dump(D/'results'/p.relative_to(root),a)
  for r in w:dump(D/'behavior'/p.parts[-5]/(r['execution_id']+'.json'),r)
totals={k:sum(r['total_tokens'] for r in rows if r['role']==k) for k in ['A1','A2','A3','A4']}
print(stats,totals,len(rows),len(receipts))
dump(D/'audit.json',dict(stats=stats,totals=totals,stages=len(rows),responses=len(receipts)))
assert max(p.stat().st_size for p in D.rglob('*') if p.is_file())<100000000
