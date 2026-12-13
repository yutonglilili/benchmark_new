"""Read trusted execution receipts and integrity-bound public policy errors."""
import hashlib,json,re,sys,time
from collections import Counter
from pathlib import Path
HERE=Path(__file__).resolve().parent;sys.path.insert(0,str(HERE.parent))
from policies.ours.tool_pool.execution import load_trace,earliest_trusted
ROOT=Path('/data-training/lyt/outputs/ours_a45_paired_20261213')
rows=[]
for task in ROOT.glob('*/*/repeat_1/independent_A4/ours/tasks/*'):
 relative=task.relative_to(ROOT).parts;arm,sample=relative[:2]
 programs={};unknown=[];errors=[]
 for folder in (task/'executions').glob('*'):
  attempts=[json.loads(p.read_text()) for p in folder.glob('attempts/*/record.json')]
  unknown.extend(dict(execution_id=a['execution_id'],key=a['execution_key'],attempt=a['attempt_sequence']) for a in attempts if not a.get('trusted_terminal'))
  record=earliest_trusted(attempts)
  if record is None:continue
  pid=record['source_program_hash'];p=programs.setdefault(pid,dict(seeds=[],success=0,failure=0))
  p['seeds'].append(record['seed_id']);p['success' if record['terminal_label']=='S' else 'failure']+=1
  trace=load_trace(record,verify_files=False)
  if trace.get('policy_terminal_ref'):
   terminal=json.loads(trace.read(trace['policy_terminal_ref']))
   if terminal.get('execution_success') is False or terminal.get('exception'):
    logs=[]
    for log in (folder/'attempts'/str(record['attempt_sequence'])).glob('native/**/runner.log'):
     text=log.read_text(errors='replace')
     matched=re.findall(r'Trial \d+ timed out after [0-9.]+ seconds\.',text)
     if matched:logs.append(dict(file=str(log),sha256=hashlib.sha256(log.read_bytes()).hexdigest(),timeout_markers=matched))
    errors.append(dict(program_id=pid,seed=record['seed_id'],execution_id=record['execution_id'],terminal=terminal,
                      classification='benchmark_policy_deadline' if logs and not terminal.get('exception') else 'policy_failure',public_log_evidence=logs))
 for p in programs.values():p['seeds'].sort()
 rows.append(dict(arm=arm,sample=sample,programs=programs,unknown_attempts=unknown,policy_errors=errors,
  requested_attempts=len(list((task/'executions').glob('*/attempts/*/request.json')))))
result=dict(at=time.time(),scope='Partial live execution; do not compare incomplete cohorts',rows=rows)
(HERE/'results/behavior_progress.json').write_text(json.dumps(result,indent=2))
for r in rows:
 print(r['arm'],r['sample'],'trusted',sum(p['success']+p['failure'] for p in r['programs'].values()),'success',sum(p['success'] for p in r['programs'].values()),'unknown',len(r['unknown_attempts']),'policy_errors',len(r['policy_errors']))
