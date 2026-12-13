from pathlib import Path
import json,collections,statistics
roots=[Path('/data-training/lyt/outputs/ours_three_tasks_a2_stability_o5_i3_w4_20261211_015335/execution/ours/tasks'),Path('/data-training/lyt/outputs/ours_three_tasks_scripted_o5_i3_w4_20261212_1853/execution/ours/tasks')]
def read(p):return json.loads(p.read_text())
forroot=roots[1]/'task_11'
def prog(d):return d/'programs'/read(d/'final/report.json')['final']
def code(d):return prog(d)/'workspace/outputs/package/policy.py'
third=next(roots[0].parents[3].glob('ours_three_tasks_inner_correctness*1210*/execution/ours/tasks'))
def trials(d):return read(d/'final/report.json')['evaluation']['selected_result']['trials']
def attempt(t):return next(p for p in Path(t['artifact_dir']).parents if (p/'public_trace.json').exists())

from math import comb
from fractions import Fraction
from collections import Counter
dest=Path(__file__).resolve().parent
def save(name,data):
 (dest/(name+'.json')).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
def pair(a,b):
 assert a.keys()==b.keys()
 wins=lambda x:{k for k,v in x.items() if v}
 l=wins(a)-wins(b);g=wins(b)-wins(a);n=len(l)+len(g)
 return dict(before=sum(a.values()),after=sum(b.values()),n=len(a),lost=sorted(l),gained=sorted(g),discordant=n,
             two_sided_exact_mcnemar=min(1,2*sum(comb(n,k) for k in range(min(len(l),len(g))+1))/2**n))
def split(d,kind):
 report=read(d/'final/report.json')
 if kind=='initial_dev':
  return {i['seed']:(i['task_outcome']=='success',i['execution_record']) for i in read(d/'wave_00.json')['rows']}
 ev=report['evaluation']
 if kind=='heldout':cohort=ev['selected_result']
 else:
  pid=report['initial' if kind=='initial_val' else 'final']
  cohort=next(x for x in ev['validation']['candidates'] if x['candidate']==pid)
 return {t['instance_id']:(t['task_completed'],read(attempt(t)/'record.json')) for t in cohort['trials']}
compare={}
for k in ['initial_dev','initial_val','final_val','heldout']:
 compare[k]={};pool=[{},{}]
 for task in ['task_11','task_12','task_15']:
  arms=[split(r/task,k) for r in roots]
  scores=[{i:s for i,(s,_) in a.items()} for a in arms]
  result=pair(*scores);diff=Counter()
  for i in arms[0]:
   left,right=[arm[i][1] for arm in arms]
   left,right=[x['original_execution_manifest'] for x in (left,right)]
   diff.update(key for key in left.keys()|right.keys() if left.get(key)!=right.get(key))
  result['manifest_differences']=diff
  compare[k][task]=result
  for a,b in zip(pool,scores):a.update({task+'_'+str(i):s for i,s in b.items()})
 compare[k]['overall']=pair(*pool)
 print(k,[(t,x['before'],x['after'],x['discordant'],round(x['two_sided_exact_mcnemar'],3),list(x.get('manifest_differences',{}))) for t,x in compare[k].items()])
save('paired_results',compare)
def analyze_rounds(d):
 records=[]
 for f in sorted(d.glob('outer_*/problems/*/inner_*/feedback.json')):
  n=int(f.parent.name[-2:])
  group=[x for x in read(f)['candidate_summaries'] if x['inner']==n]
  assert len(group)==3
  valid=[Fraction(x['score_exact']) for x in group if x['score_exact'] is not None]
  e=read(f.parent.parent/'search_exit.json')
  state=read(f.parent.parent/'problem_state.json')
  records.append(dict(stage=str(f.parent.relative_to(d)),inner=n,
      template='host_comparison' in state['critic']['parameters'],focus=state['target']['objective'][:250],quality_cases=group[0]['quality_count'],
      quality_seeds=sum(bool(v.get('quality')) for v in group[0]['seed_coverage'].values()),
      scores=[x['score_exact'] for x in group],eligible=[x['eligible'] for x in group],
      ready=e['stop_reason'],checker_types=[x['goal_kind'] for x in state['critic']['effect_checkers']],
      contract_failed=sum(x['hard_contract_pass_rate']!=1 for x in group),
      different=len(set(valid))>1,all_tied=len(valid)==3 and len(set(valid))==1,
      perfect_tie=valid==[1,1,1]))
 return records
analysis={}
for label,root in zip(['before','scripted'],roots):
 analysis[label]={}
 for task in ['task_11','task_12','task_15']:
  data=analyze_rounds(root/task);analysis[label][task]=data
 for name,data in list(analysis[label].items())+[('total',sum(analysis[label].values(),[]))]:
  unique=[x for x in data if x['inner']==1]
  print(label,name,len(data),[sum(x[k] for x in data) for k in ('different','all_tied','perfect_tie','contract_failed')],len(unique),statistics.median(x['quality_seeds'] for x in unique),sum(x['quality_seeds']<=4 for x in unique),Counter(k for x in unique for k in x['checker_types']))
save('candidate_audit',analysis)

def path_summary(p, tool_id):
 trace=read(p);a=trace['timeline']
 solves=[x for x in a if x['version']=='lift2.solve_ik@1']
 targets={c['invocation_id']:c for f in trace['fragments'] for c in f.get('calls',[]) if c['version']==tool_id}
 assert len(targets)==sum(c['version']==tool_id for c in a)
 return dict(ik_calls=len(solves),ik_returned=sum(c['status']=='returned' for c in solves),
             close=sum(c['version']=='lift2.close_gripper@1' for c in a),
             joint_motion=sum(c['version']=='lift2.move_to_joint_positions@1' for c in a),
             tools=Counter(c['version'][:10] for c in a if '@' not in c['version']),
             no_placement=sum(c['output']['verdict']=='no_placement_within_bounds' for c in targets.values()),
             three_height_rejections=sum([v['joint4_in_range'] for v in c['output']['placements']]==[False]*3 for c in targets.values()),
             placement_calls=len(targets),consumer_ops=sum(len(y['operations']) for c in targets.values() for y in c['consumers']))
def report(a):
 return dict(n=len(a),success=sum(i['success'] for i in a),with_close=sum(i['close']>0 for i in a),with_ik=sum(i['ik_returned']>0 for i in a),
             **{k:sum(i[k] for i in a) for k in ('placement_calls','no_placement','three_height_rejections','consumer_ops')})
tool_id=read(forroot/'outer_01/problems/p02/search_exit.json')['top1']
routes={}
for label,root in zip(['before','scripted'],roots):
 d=root/'task_11';pid=read(d/'final/report.json')['final']
 rows={t['instance_id']:dict(success=t['task_completed'],**path_summary(attempt(t)/'public_trace.json',tool_id)) for t in trials(d)}
 dev=[]
 for f in sorted(d.glob('outer_*/wave.json')):
  wave=read(f);rs=[i for i in wave['rows'] if i['program_id']==wave['best_after']]
  calls=[dict(success=i['task_outcome']=='success',**path_summary(Path(i['trace_ref']).with_name('public_trace.json'),tool_id)) for i in rs]
  statuses=Counter(e['status'] for i in rs for e in i['effects'] if e['goal_kind']=='output_quality' and {c['invocation_id'] for c in i['calls'] if c['version']==tool_id}.intersection(e['subjects']))
  dev.append(dict(outer=f.parent.name,pid=wave['best_after'],output_checks=statuses,**report(calls)))
 routes[label]=dict(pid=pid,rows=rows,dev=dev,heldout=report(list(rows.values())),lost=report([rows[i] for i in compare['heldout']['task_11']['lost']]))
 print(label,routes[label]['heldout'],routes[label]['lost'],[v['success'] for v in dev])
save('task11_paths',routes)
rep={}
for d in sorted(roots[1].glob('task_*')):
 pid=read(d/'outer_01/wave.json')['best_after']
 a,b=[{x['seed']:x for x in read(d/outer/'wave.json')['rows'] if x['program_id']==pid} for outer in ('outer_01','outer_02')]
 assert len(a)==len(b)==12
 diff=Counter()
 for i in a:
  x,y=[v[i]['execution_record']['original_execution_manifest'] for v in (a,b)]
  diff.update(k for k in x.keys()|y.keys() if x.get(k)!=y.get(k))
  assert a[i]['execution_id']!=b[i]['execution_id']
 rep[d.name]=dict(program=pid,manifest_changes=diff,**pair(*[{i:r['task_outcome']=='success' for i,r in arm.items()} for arm in (a,b)]))
save('repeat_controls',rep)
for t in [True,False]:
 items=[x for group in analysis['scripted'].values() for x in group if x['template']==t]
 print('host',t,len(items),sum(x['inner']==1 for x in items),sum(x['all_tied'] for x in items),sum(x['perfect_tie'] for x in items))

details={}
for num in (1,2,3,4,5):
 d=forroot/f'outer_{num:02}'
 w=read(d/'wave.json');byprogram={}
 for pid in dict.fromkeys(r['program_id'] for r in w['rows']):
  rs=[i for i in w['rows'] if i['program_id']==pid]
  byprogram[pid]=dict(success=sum(r['task_outcome']=='success' for r in rs),seeds=len(rs),
      closure=sum(any('close_gripper' in c['version'] for c in r['calls']) for r in rs),
      calls=Counter(c['version'] for r in rs for c in r['calls'] if '@' not in c['version']))
 evidence={}
 for f in sorted(d.glob('problems/*/problem_state.json')):
  x=read(f)
  evidence[f.parent.name]=dict(a1=x['problem']['problem'],objective=x['target']['objective'],scoring=x['critic']['scoring']['description'],winner=read(f.parent/'search_exit.json')['top1'])
 pool=read(forroot/'stages'/d.name/'maintenance/sealed_submission/pool_update.json')
 details[d.name]=dict(programs=byprogram,problems=evidence,winner=w['best_after'],placement_note=pool['notes'].get(tool_id,pool['notes'].get('trial_w01_p02')))
save('task11_stage_evidence',details)
samples={}
for arm in ['baseline','a4_reuse']:
 path=Path('/data-training/lyt/outputs/ours_a45_paired_20261213')/arm/'task11_o04/repeat_1/independent_A4/behavior/wave.json'
 rs=read(path)['rows']
 samples[arm]=[dict(program=pid,success=sum(r['task_outcome']=='success' for r in rs if r['program_id']==pid),
  placement_calls=sum(c['version']==tool_id for r in rs if r['program_id']==pid for c in r['calls'])) for pid in sorted({i['program_id'] for i in rs})]
save('independent_a4',samples)

exec_stats={}
for label,root in zip(['before','scripted'],roots):
 exec_stats[label]={}
 for d in sorted(root.glob('task_*')):
  rows={i['execution_id']:i for p in d.glob('outer_*/wave.json') for i in read(p)['rows']}
  stats=Counter()
  for r in rows.values():
   rec=read(Path(r['trace_ref']).parent/'record.json')
   assert rec['execution_id']==r['execution_id']
   stats['total']+=1
   stats['execution_ok']+=int(rec['native_trial']['execution_success'])
   stats['task_completed']+=int(rec['native_trial']['task_completed'])
  exec_stats[label][d.name]=stats
  print(label,d.name,stats)
save('development_execution',exec_stats)

