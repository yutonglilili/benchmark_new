"""Audit completed real matrices against their frozen deployment and seed cohort."""
import hashlib,json,sys
from fractions import Fraction
from pathlib import Path
HERE=Path(__file__).resolve().parent;sys.path.insert(0,str(HERE.parent))
from policies.ours.tool_pool.execution import verify_trace
from policies.ours.tool_pool.records import development_scores
ROOT=Path('/data-training/lyt/outputs/ours_a45_paired_20261213')
rows=[]
for arm in ('baseline','scripted_v2','a4_reuse'):
 for sample in ('task11_o04','task12_o03','task15_o05'):
  base=ROOT/arm/sample/'repeat_1/independent_A4';report=base/'behavior/report.json'
  if not report.exists():rows.append(dict(arm=arm,sample=sample,status='pending'));continue
  info=json.loads(report.read_text());matrix=json.loads((base/'behavior/matrix.json').read_text());wave=json.loads((base/'behavior/wave.json').read_text())
  task=next((base/'ours/tasks').iterdir());stage=json.loads((base/'result_A4.json').read_text())
  pids=set(stage['details']['program_ids']);records=matrix['records'];seeds=info['seeds']
  coverage={pid:sorted(r['seed_id'] for r in records if r.get('view_program_hash',r['source_program_hash'])==pid) for pid in pids}
  exact=development_scores(wave['rows'],seeds)
  checks=dict(program_set=set(exact)==pids,exact_cohort=all(v==sorted(seeds) for v in coverage.values()),
   expected_rows=len(records)==len(pids)*len(seeds),unique_executions=len({r['execution_id'] for r in records})==len(records),
   trusted=all(r.get('trusted_terminal') is True and r['terminal_label'] in ('S','F') for r in records),
   trace_integrity=all(verify_trace(r) for r in records),
   wave_matches_matrix={r['execution_id'] for r in records}=={r['execution_id'] for r in wave['rows']},
   report_scores=all(Fraction(info['scores'][pid]['success_rate_exact'])==value[0] and Fraction(info['scores'][pid]['mean_progress_exact'])==value[1] for pid,value in exact.items()))
  order=json.loads((task/f"outer_{int(sample[-2:]):02d}/deployment_manifest.json").read_text())['program_order']
  indices={r['program_id']:r['index'] for r in order};best=max(exact,key=lambda pid:(*exact[pid],-indices[pid]))
  rows.append(dict(arm=arm,sample=sample,status='verified' if all(checks.values()) else 'failed',checks=checks,
   coverage=coverage,program_count=len(pids),trial_count=len(records),best_program=best,best_score=info['scores'][best],
   successes=sum(r['terminal_label']=='S' for r in records),report_sha256=hashlib.sha256(report.read_bytes()).hexdigest()))
result=dict(rows=rows,all_complete=all(r['status']=='verified' for r in rows),quality_scope='Fixed dev seeds, all accepted programs; development selection only, not independent heldout performance.')
(HERE/'results/behavior_completion_audit.json').write_text(json.dumps(result,indent=2))
print(json.dumps([dict(arm=r['arm'],sample=r['sample'],status=r['status']) for r in rows]))
