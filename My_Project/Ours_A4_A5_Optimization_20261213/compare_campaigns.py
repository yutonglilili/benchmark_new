import json,csv
from collections import Counter
from pathlib import Path
dest=Path(__file__).resolve().parent
old=dest.parent/'Ours_Three_Task_Experiment_20261211'
new=dest.parent/'Ours_Three_Task_Scripted_Experiment_20261212/results'
def read(p):return json.loads(Path(p).read_text())
def rows(p):return list(csv.DictReader(p.open(encoding='utf-8-sig')))
u=read(new/'rounds_and_usage.json')['tasks']
a=read(new/'usage_reference_audit.json')['tasks']
def role(s):
 k=s.split('/')[-1]
 return 'A3' if k.startswith('inner_') else dict(analysis='A1',target_critic='A2',programs='A4',maintenance='A5')[k]
out={}
for i in [11,12,15]:
 t=f'task_{i}'
 first=read(Path('/data-training/lyt/outputs/ours_three_tasks_a2_stability_o5_i3_w4_20261211_015335/execution/ours/tasks')/t/'final/report.json')
 second=read(read(new/t/'final/report_summary.json')['source'])
 assert first['initial']==second['initial']
 wins=[]
 scores=[]
 for x in [first,second]:
  ev=x['evaluation']
  tr=ev['selected_result']['trials']
  assert sorted(v['instance_id'] for v in tr)==list(range(25,49))
  wins.append({v['instance_id'] for v in tr if v['task_completed']})
  scores.append(dict(validation=[round(ev['selection_scores'][x[k]][0]*12) for k in ('initial','final')],heldout=ev['selected_result']['success_count'],execution_ok=ev['selected_result']['execution_success_count']))
  print(t,'validation',*[round(ev['selection_scores'][x[k]][0]*12) for k in ('initial','final')],ev['winner']==x['final'])
 before,after=wins
 out[t]=dict(scores=scores,initial=first['initial'],both=sorted(before&after),lost=sorted(before-after),gained=sorted(after-before))
 print(t, str(out[t])[80:])
p=rows(old/'analysis/problem_reviews.csv')
q=[read(f) for f in new.glob('task_*/outer_*/problems/*/search_exit.json')]
out['search_exit']=[Counter(r['stop_reason'] for r in group) for group in (p,q)]
print(Counter(r['stop_reason'] for r in p),Counter(r['stop_reason'] for r in q),sum(r['inner_used'] for r in q))
out['stages']={}
for k in ('A1','A2','A3','A4','A5'):
 b=[r for r in rows(old/'tokens/current_agent_stages.csv') if r['role']==k]
 f=[r for t in u.values() for s,r in t['recorded_stage_usage'].items() if role(s)==k]
 ids=[]
 for t in a.values():
  for r in t['rows']:
   if role(r['stage'].split('/attempts/')[0])!=k:continue
   for c in r['native']:
    x=read(c['ref']);ids.extend(x.get('payload',x).get('provider_response_ids',[]))
 def info(rr,n):return dict(stages=len(rr),responses=n,**{key:sum(int(r[key]) for r in rr) for key in ['input_tokens','output_tokens','total_tokens']})
 out['stages'][k]=[info(b,sum(int(r['responses']) for r in b)),info(f,len(set(ids)))]
 print(k,out['stages'][k])
out['note']='Dec 11 to Dec 12, same initial program and seeds. Dec 12 totals known only, five incomplete usage records. Final A4/A5 absent from both full campaigns.'
(dest/'results/campaign_comparison.json').write_text(json.dumps(out,indent=2))
