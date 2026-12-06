from pathlib import Path
from statistics import median
import json
W=Path(__file__).parent.parent;before=json.loads((W/'performance/before/metrics.json').read_text());after=json.loads((W/'performance/final_after/metrics.json').read_text())
def scientific(record):
 samples=[]
 for c,score in zip(record['cases'],record['scores']):samples.append(dict(seed=c['seed'],source=c['source'],inputs=c['inputs'],score=score))
 return dict(attempted=record['attempted'],valid=record['valid'],exclusions=record['exclusions'],score_q=record['score_q'],cases=sorted(samples,key=lambda c:json.dumps(c,sort_keys=True)))
assert len(before['preparations'])==len(after['preparations'])==3
for b,a in zip(before['preparations'],after['preparations']):
 assert b['problem_count']==a['problem_count'] and [scientific(r) for r in b['problems']]==[scientific(r) for r in a['problems']]
metrics={}
for name in ('a12_seconds','a12_bytes_read','initial_input_bytes','brief_chars','read_seconds','a4_brief_chars'):
 metrics[name]={}
 for key,data in [('before',before),('after',after)]:
  vals=[r[name] for r in data['lightweight_flows']];metrics[name][key]=dict(median=median(vals),minimum=min(vals),maximum=max(vals),samples=len(vals))
for row in after['lightweight_flows']:assert row['native_reader_supported'] and row['complete_a4_business_source'] and row['public_error_evidence'] and row['raw_context_reads_before_selection']==0 and row['diagnostic_prepare_worker_calls']==0
out=dict(passed=True,metrics=metrics,same_formal_sources_inputs_scores=True,scope='Same original immutable CPU fixture and baseline metrics; final current source measured independently, five construction samples. OS cold state uncontrolled. Generic interface metadata and raw-source brief projection correction. initial_input_bytes counts constructor material entries, excluding the subsequently rendered brief and task_packet; brief characters are separate. No model/GPU causal savings claim.')
(W/'performance/final_comparison.json').write_text(json.dumps(out,indent=2)+'\n');print(json.dumps(out))
