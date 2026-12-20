from pathlib import Path
import json,collections as C,csv,re
root=Path('/data-training/lyt/outputs/ours24_scripted_o5_i3_b4_w4_20261213/ours')
def read(p):return json.loads((root/p).read_bytes())
def snap(h):return read('library/snapshots/'+h+'.json')
s=snap(read('library/batches/batch_06/merge.json')['after'])
init=snap(read('library/batches/batch_01/start.json')['pool'])
new=set(s['tools'])-set(init['tools'])
stat=read('library/statistics/'+s['execution_stats_ref']+'.json')
import itertools,ast,difflib
def norm(p):
 t=ast.parse(Path(p).read_text())
 for x in ast.walk(t):
  if isinstance(x,(ast.Module,ast.FunctionDef,ast.ClassDef)) and ast.get_docstring(x) is not None:x.body=x.body[1:]
 return ast.unparse(t).splitlines()
def compare():
 for d in sorted((root/'tasks').glob('task_*')):
  for p in sorted(d.glob('outer_*/wave.json')):
   a=read(p);r=C.defaultdict(list)
   for x in a['fresh']:r[x['program_id']].append(x)
   z={}
   for pid,g in r.items():
    b=read(d/'programs'/pid/'bundle.json')
    if 'policy.py' not in b['files']:continue
    z[pid]=(b,{c['version'] for x in g for c in x['calls'] if len(c['version'])==64}, {x['seed'] for x in g if x['task_outcome']=='success'})
   for u,w in itertools.combinations(z,2):
    if len(z[u][1])<len(z[w][1]):u,w=w,u
    b,k,y=z[u];c,l,h=z[w]
    if len(k-l)!=1 or l-k or not (k-l)&new:continue
    if any(b['hashes'].get(j)!=c['hashes'].get(j) for j in b['hashes'].keys()|c['hashes'].keys() if j!='policy.py'):continue
    x1,x2=[norm(o['files']['policy.py']) for o in (c,b)]
    delta=[i for i in difflib.unified_diff(x1,x2,n=0) if i[:1] in ['-','+']][2:]
    yield d.name,p.parent.name,u,w,next(iter(k-l)),l-k,y,h,delta
def switch(delta):
 a=[x[1:] for x in delta if x.startswith('-')];b=[x[1:] for x in delta if x.startswith('+')]
 if len(a)!=1 or len(b)!=1:return None
 for mt in re.finditer(r'\bFalse\b',a[0]):
  if a[0][:mt.start()]+'True'+a[0][mt.end():]==b[0]:return a[0][:mt.start()].split(',')[-1].strip()[-42:]
pairs=[]
for t,p,u,w,v,l,y,h,delta in compare():
 if not switch(delta):continue
 group=read('tasks/'+t+'/'+p+'/wave.json')['fresh']
 for pid in [u,w]:
  assert sorted(a['seed'] for a in group if a['program_id']==pid)==list(range(1,13))
 trials=[a for a in group if a['program_id']==u and any(c['version']==v and c['status']=='returned' for c in a['calls'])]
 both=set(a['seed'] for a in trials)
 pairs.append([t,p,v,switch(delta),len(y),len(h),len(y-h),len(h-y),len(both),len((y-h)&both),u,w])
with open('pairs.csv','w') as out:
 csv.writer(out).writerows([['task','round','version','switch','on','off','win','loss','returned_seeds','returned_wins','on_program','off_program']]+pairs)
print(len(pairs),len({x[2] for x in pairs}))
for t,p,v,a,y,h,b,c,x,z,*_ in pairs:print(t,v[:8],y,h,b,c,x,z)

