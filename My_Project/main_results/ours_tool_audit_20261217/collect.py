from pathlib import Path
import json,collections as C,csv,re
root=Path('/data-training/lyt/outputs/ours24_scripted_o5_i3_b4_w4_20261213/ours')
def read(p):return json.loads((root/p).read_bytes())
def snap(h):return read('library/snapshots/'+h+'.json')
s=snap(read('library/batches/batch_06/merge.json')['after'])
init=snap(read('library/batches/batch_01/start.json')['pool'])
new=set(s['tools'])-set(init['tools'])
stat=read('library/statistics/'+s['execution_stats_ref']+'.json')
meta={}
for v in new:
 a=s['tools'][v];impl=read('library/artifacts/'+v+'.json')['implementation'];ct=impl['contract']
 e=read('library/evaluations/'+a['evaluation']+'.json'); st=stat[v];q=st['output_quality']
 meta[v]=dict(origin=sorted(s['contributions'][v])[0],kind=ct['primary_Q'],goal=','.join(ct['primary_goal_ids']),objective=ct['objective'],ready=e['coverage']['ready'],dev_pass=q['outcomes'].get('pass',0),dev_fail=q['outcomes'].get('fail',0),dev_unknown=q['outcomes'].get('unknown',0),dev_rate=q['observed_pass_rate'],quality_coverage=q['known_coverage'])
events=[]; counts=C.Counter();scores={}
def collect(t,phase,pid,seed,ok,calls):
 counts[phase]+=1
 for c in calls:
  v=c['version']
  if len(v)!=64:continue
  events.append((v,t,phase,pid,seed,int(ok),c['status'],c['parent_invocation']))
for d in sorted((root/'tasks').glob('task_*')):
 t=d.name; f=read(d/'freeze.json')
 for p in sorted(d.glob('outer_*/wave.json')):
  for a in read(p)['fresh']:
   collect(t,'dev',a['program_id'],a['seed'],a['task_outcome']=='success',a['calls'])
 for ph,p in [('val',d/'final/validation'),('held',d/'final/heldout'),('retest',root.parent.parent/'ours_evo10_retest_20261216'/t/'heldout')]:
  if not p.exists():continue
  for b in read(p/'summary.json')['candidates']:
   pid=b['candidate'];typ='evo' if pid==f['final'] else 'fix'
   scores[t,ph,typ]=b['success_count']
   assert sorted(x['instance_id'] for x in b['trials'])==list(range(13,25) if ph=='val' else range(25,49))
   for trial in b['trials']:
    seed=trial['instance_id']
    e=next(z for z in Path(trial['artifact_dir']).parents if z.parent.name=='attempts' and z.parent.parent.parent.name=='executions')
    a=read(e/'record.json')
    assert a['source_program_hash']==pid and a['seed_id']==seed and a['native_trial']['task_completed']==trial['task_completed']
    collect(t,ph,pid,seed,trial['task_completed'],a['tool_call_index'])
print(counts,len(events))

json.dump([meta,events,[[*k,v] for k,v in scores.items()]],open('data.json','w'))
