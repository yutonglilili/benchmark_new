"""Export only public receipts and numeric accounting; exclude model transcripts."""
from collections import Counter
import hashlib,json,shutil,sys,time
from pathlib import Path
HERE=Path(__file__).resolve().parent;sys.path.insert(0,str(HERE.parent))
from scripts.ours.experiments.workload import report
m=json.loads((HERE/next(name for name in ('manifest_a4_reuse.json','manifest_a5_effect_scope.json','manifest_a5_provenance.json','manifest_a5_alias.json','manifest_a5_scope_repeat.json','manifest_a5_scope.json','manifest_v2.json','manifest.json') if (HERE/name).exists())).read_text());out=Path(m['output_root'])
DEST=HERE/'results';DEST.mkdir(exist_ok=True)
def read(p):return json.loads(Path(p).read_text())
def write(p,v):
 p.parent.mkdir(parents=True,exist_ok=True);data=json.dumps(v,ensure_ascii=False,indent=2).encode()
 if len(data)>=100_000_000:raise ValueError('archive file too large')
 tmp=p.with_suffix(p.suffix+'.tmp');tmp.write_bytes(data);tmp.replace(p)
def known(payload):
 usage=payload.get('usage') or {};fallback=payload.get('usage_known') or {}
 return {k:usage.get(k) if usage.get(k) is not None else fallback.get(k) for k in ('input_tokens','output_tokens')}
report(m)
summary=read(out/'analysis/summary.json')
for row in summary['rows']:
 detail=read(out/row['details']);write(DEST/row['details'],detail)
 # Preserve reporter values and independently strengthen the completeness gate.
 row['audited_usage_complete']=row['usage_complete'] and row['compaction_metering_complete']
 run_result=out/row['arm']/row['sample']/row['repeat']/row['scope']/('result_'+row['role']+'.json')
 row['stage_result_status']=read(run_result)['status'] if run_result.exists() else 'unknown'
 row['accepted']=row['delivery']=='accepted'
write(DEST/'usage_summary.json',summary)
audit=[];tops=[];children=[]
ledger_rows={(r['arm'],r['sample'],r['repeat'],r['scope']):r for r in summary['rows']}
for stage in out.glob('*/*/repeat_*/*/ours/tasks/*/stages/*/*'):
 if not (stage/'capability.json').exists():continue
 receipts=[]
 for terminal in stage.rglob('terminal.json'):
  t=read(terminal);ref=t.get('response_ref')
  if not ref:continue
  tops.append(ref);r=read(ref);payload=r.get('payload',r)
  natives=[]
  for ref2 in (payload.get('usage_accounting') or {}).get('native_responses',[]):
   c=read(ref2);c=c.get('payload',c);children.append(ref2)
   natives.append(dict(ref=ref2,sha256=hashlib.sha256(Path(ref2).read_bytes()).hexdigest(),known=known(c),usage_unknown=c.get('usage_unknown')))
  totals={k:sum(v['known'][k] for v in natives) if natives and all(isinstance(v['known'][k],(int,float)) for v in natives) else None for k in ('input_tokens','output_tokens')}
  receipts.append(dict(terminal=str(terminal),response_ref=ref,known=known(payload),usage_unknown=payload.get('usage_unknown'),native=natives,native_sum=totals,matches_native_sum=bool(natives) and totals==known(payload)))
 key=tuple(stage.relative_to(out).parts[:4])
 ledger=ledger_rows.get(key,{})
 aggregate_sum={k:sum(t['known'][k] for t in receipts) if receipts and all(isinstance(t['known'][k],(int,float)) for t in receipts) else None for k in ('input_tokens','output_tokens')}
 ledger_sum={k:ledger.get(k) for k in ('input_tokens','output_tokens')}
 comparable=bool(receipts) and ledger.get('audited_usage_complete') is True
 audit.append(dict(stage=str(stage),terminals=receipts,terminal_aggregate_sum=aggregate_sum,
                   provider_ledger_sum=ledger_sum,ledger_matches_terminal_aggregates=aggregate_sum==ledger_sum if comparable else None))
 # Acceptance records and public submitted source; never copy response payloads.
 relative=stage.relative_to(out)
 for name in ('acceptance.json','rejection.json'):
  if (stage/name).exists():write(DEST/'stages'/relative/name,read(stage/name))
 submission=stage/'workspace/outputs/submission'
 for p in submission.rglob('*'):
  if not p.is_file() or p.suffix not in ('.py','.json'):continue
  if p.stat().st_size>=100_000_000:raise ValueError('oversize public submission')
  target=DEST/'deliveries'/relative/p.relative_to(submission);target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,target)
for p in out.glob('*/*/repeat_*/*/result_*.json'):write(DEST/'runs'/p.relative_to(out),read(p))
for p in out.glob('*/*/repeat_*/independent_A4/behavior/report.json'):write(DEST/'runs'/p.relative_to(out),read(p))
write(DEST/'usage_reference_audit.json',dict(at=time.time(),rows=audit,
 duplicate_terminal_refs={k:v for k,v in Counter(tops).items() if v>1},duplicate_native_refs={k:v for k,v in Counter(children).items() if v>1},
 scope='terminal aggregate vs native sums; live calls remain incomplete, unknown never zero'))
# Split behavioral evidence by execution so long waves never become giant files.
for task in out.glob('*/*/repeat_*/independent_A4/ours/tasks/*'):
 arm,sample,repeat=task.relative_to(out).parts[:3]
 destination=DEST/'behavior'/arm/sample/repeat
 for record in (task/'executions').glob('*/attempts/*/record.json'):
  value=read(record)
  write(destination/'executions'/(value['execution_id']+'.json'),value)
  terminal=record.parent/'policy_terminal.json'
  if terminal.exists():write(destination/'policy_terminals'/(value['execution_id']+'.json'),read(terminal))
 wave=task.parents[2]/'behavior/wave.json'
 if wave.exists():
  value=read(wave)
  write(destination/'wave_summary.json',{k:v for k,v in value.items() if k not in ('rows','fresh')})
  for row in value['rows']:write(destination/'classified_executions'/(row['execution_id']+'.json'),row)
files=[p for p in HERE.rglob('*') if p.is_file()]
write(DEST/'archive_size_audit.json',dict(files=len(files),largest=max((p.stat().st_size for p in files),default=0),oversize=[str(p) for p in files if p.stat().st_size>=100_000_000]))
print(json.dumps(dict(stages=len(summary['rows']),terminal_aggregates=len(tops),archive=str(DEST))))
