"""Same-accounting paired totals; separate all exploratory cost and incomplete quality."""
import json
from pathlib import Path
HERE=Path(__file__).resolve().parent
usage=json.loads((HERE/'results/usage_summary.json').read_text())['rows']
behavior=json.loads((HERE/'results/behavior_completion_audit.json').read_text())
rows=[]
for sample in ('task11_o04','task12_o03','task15_o05'):
 for role,arm in [('A4','scripted_v2'),('A4','a4_reuse'),('A5','a5_effect_scope')]:
  baseline=next(r for r in usage if r['arm']=='baseline' and r['sample']==sample and r['role']==role)
  variants=[r for r in usage if r['arm']==arm and r['sample']==sample and r['role']==role]
  for row in variants:
   complete=baseline['audited_usage_complete'] and row['audited_usage_complete']
   rows.append(dict(sample=sample,role=role,arm=arm,repeat=row['repeat'],baseline_tokens=baseline['total_tokens'],
    optimized_tokens=row['total_tokens'],reduction=1-row['total_tokens']/baseline['total_tokens'] if complete else None,
    usage_complete=complete,baseline_accepted=baseline['accepted'],optimized_accepted=row['accepted'],
    baseline_wall_seconds=baseline['wall_seconds'],optimized_wall_seconds=row['wall_seconds'],
    baseline_input_tokens=baseline['input_tokens'],baseline_output_tokens=baseline['output_tokens'],
    optimized_input_tokens=row['input_tokens'],optimized_output_tokens=row['output_tokens']))
exploration=dict(known_tokens=sum(r['total_tokens'] for r in usage if r['total_tokens'] is not None),stage_count=len(usage),
 complete=all(r['audited_usage_complete'] for r in usage),failed_stages=[dict(arm=r['arm'],sample=r['sample'],role=r['role'],tokens=r['total_tokens']) for r in usage if r['stage_result_status']=='failed'],
 scope='All baseline, rejected prototypes, retries/recovery, intermediate and final arms; never amortized away from exploration cost.')
from statistics import mean
D=HERE/'results'
def read(name):
 return json.loads((D/(name+'.json')).read_text())
def save(name,data):
 (D/(name+'.json')).write_text(json.dumps(data,indent=2))
refs=read('usage_reference_audit')
terms=[t for r in refs['rows'] for t in r['terminals']]
assert len(terms)==42 and len(refs['rows'])==len(usage)==41
assert not refs['duplicate_terminal_refs'] and not refs['duplicate_native_refs']
assert all(r['ledger_matches_terminal_aggregates'] for r in refs['rows'])
assert all(t['matches_native_sum'] and not t['usage_unknown'] for t in terms)
assert exploration['complete'] and all(r['total_tokens']==r['input_tokens']+r['output_tokens'] for r in usage)
assert behavior['all_complete'] and len(behavior['rows'])==9
programs=read('candidate_analysis')
for b in behavior['rows']:
 cohort=[r for r in programs if r['arm']==b['arm'] and r['sample']==b['sample']]
 assert {r['program_id'] for r in cohort}==set(b['coverage'])
 assert all(v==list(range(1,13)) for v in b['coverage'].values())
 assert sum(len(r['winning_seeds']) for r in cohort)==b['successes']
assert len(rows)==12 and all(r['baseline_accepted'] and r['optimized_accepted'] for r in rows)
stats={}
for arm in ['scripted_v2','a4_reuse','a5_effect_scope']:
 group=[r for r in rows if r['arm']==arm]
 assert len(group)==(6 if arm=='a5_effect_scope' else 3)
 keys=['tokens','input_tokens','output_tokens','wall_seconds']
 stats[arm]={k:mean(r[k] for r in group) for k in [side+'_'+key for side in ['baseline','optimized'] for key in keys]}
 a=stats[arm]
 a['reduction']=1-a['optimized_tokens']/a['baseline_tokens']
budget=read('stage_budget_context')
budget.update(final_a4_paired_mean=stats['a4_reuse']['optimized_tokens'],intermediate_a4_mean=stats['scripted_v2']['optimized_tokens'],final_a5_repeated_mean=stats['a5_effect_scope']['optimized_tokens'])
save('stage_budget_context',budget)
save('paired_comparison',dict(pairs=rows,means=stats,all_exploration=exploration,behavior=behavior,
 note='A5 repeats share one baseline per snapshot. A4 program counts vary. Full-stage costs, all programs on dev seeds 1–12.'))
lines=['# 固定快照阶段对比','','A4 最终版 a4_reuse，中间版 scripted_v2。A5 两次独立生成共用同一基线，基线费用只入账一次。','','|样本|版本|重复|基线 tokens|对比 tokens|降幅|基线秒|对比秒|','|---|---|---|---:|---:|---:|---:|---:|']
for r in rows:
 lines.append(f"|{r['sample']}|{r['arm']}|{r['repeat']}|{r['baseline_tokens']:,}|{r['optimized_tokens']:,}|{r['reduction']:.1%}|{r['baseline_wall_seconds']:.1f}|{r['optimized_wall_seconds']:.1f}|")
lines.extend(['',f"全部 {len(usage)} 次阶段探索合计 {exploration['known_tokens']:,} tokens，包含失败及中间版本。其他结论见 FINAL_REPORT.md。"])
(HERE/'COMPARISON_PROGRESS.md').write_text(chr(10).join(lines)+chr(10))
print(stats,exploration)
