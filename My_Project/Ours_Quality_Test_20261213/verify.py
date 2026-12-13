from pathlib import Path
import json,collections
def read(p):return json.loads(p.read_text())
def decode(a):
 if isinstance(a,dict) and a.get('__ours_type__') in ('dict','list','tuple'):return decode(a['items'])
 if isinstance(a,dict):return {k:decode(v) for k,v in a.items()}
 if isinstance(a,list):return list(map(decode,a))
 return a
out={}
for base in Path('/data-training/lyt/outputs/ours_quality_1213_early/quality').glob('*/repeat_1/chain/ours'):
 root=next(base.glob('tasks/*/outer*/problems/*'))
 data=collections.Counter()
 for f in root.glob('measurements/*/*.json'):
  row=read(f)
  if row.get('evaluation_status')!='scored':continue
  def field(k):return decode(read(base/'library/objects'/row[k+'_ref']['sha256']))
  y=field('output');data['scored']+=1
  if 'placements' in y:
   data['missing_attempt']+=field('inputs').get('recorded_seat_attempt') is None
   data['unavailable_only']+=field('measurements')['unavailable_defects']==field('measurements')['defect_total']>0
   data['no_verified']+=y['verified_placement_count']==0
  if 'candidates' in y:
   data.update('closing_'+str(v.get('closing')) for v in y['candidates'])
 out[base.parts[-4]]=dict(data,exit=read(root/'search_exit.json'))
print(out)
Path('quality_audit.json').write_text(json.dumps(out,indent=2))
