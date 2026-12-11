"""Read-only experiment supplement: numeric timing, terminal receipts and quality labels.

Native private reasoning bodies are never inspected or exported. Frozen production
versions are not changed by this post-processing script.
"""
from pathlib import Path
import csv,json,sys,collections,re
ROOT=Path(__file__).resolve().parent
PROJECT=ROOT.parent;sys.path.insert(0,str(PROJECT))
from scripts.ours.experiments.stagewise_replay import read,write
from scripts.ours.experiments.workload import report
manifest=read(ROOT/'manifest.json');report(manifest);output=Path(manifest['output_root'])
summary=read(output/'analysis/summary.json');review=read(ROOT/'quality_review.json') if (ROOT/'quality_review.json').exists() else {}
for row in summary['rows']:
 data=read(output/row['details']);stage=Path(data['stage']);base=output/row['arm']/row['sample']/row['repeat']/row['scope']
 requests=[]
 for file in sorted(base.glob('ours/tasks/*/model/calls/*/request.json')):
  req=read(file)
  if Path(req.get('workspace','')).parent==stage:
   response=read(file.with_name('response.json')) if file.with_name('response.json').exists() else {}
   payload=response.get('payload',{})
   requests.append(dict(path=str(file),repair_index=req.get('repair_index',0),terminal_reason=payload.get('terminal_reason'),usage_unknown=payload.get('usage_unknown'),session_id=payload.get('session_id')))
 compactions={};first_impl=None;final=None;public_categories=collections.Counter()
 for file in data['raw_usage_sources']:
  with open(file) as stream:
   for line in stream:
    try:event=json.loads(line)
    except ValueError:continue
    p=event.get('payload',{});kind=event.get('type')
    if not isinstance(p,dict):continue
    if kind=='event_msg' and p.get('type')=='item_completed':
     item=p.get('item',{})
     if item.get('type')=='ContextCompaction':
      a,b=p.get('started_at_ms'),p.get('completed_at_ms')
      compactions[item['id']]=(b-a)/1000 if a is not None and b is not None else None
    elif kind=='response_item' and p.get('type')=='function_call':
     try:args=json.loads(p.get('arguments') or '{}')
     except ValueError:args={}
     name=p.get('name');command=args.get('command','')
     implementation=name in ('write_file','write_files','edit_file') or (name=='bash' and any(x in command for x in ('write_text(', 'write_bytes(', 'cat >', 'cat <<', '.write(', 'apply_patch')))
     if implementation:
      first_impl=min(first_impl,event['timestamp']) if first_impl else event['timestamp'];public_categories['implementation_actions']+=1
     if name=='bash' and any(x in command for x in ('evaluate(', 'check_effect(', 'classify_case(', 'verify_all', 'compileall', 'py_compile', 'unittest')):public_categories['local_validation_actions']+=1
     if name=='bash' and any(x in command for x in ('validation.py','call_core.py','packet_reader.py','ours_delivery.py','tool_pool/','inspect.getsource')):public_categories['interface_source_actions']+=1
    elif kind=='response_item' and p.get('type')=='message' and p.get('role')=='assistant' and p.get('phase')=='final_answer':final=event['timestamp']
 row['compaction_seconds']=sum(compactions.values()) if compactions and all(v is not None for v in compactions.values()) else (0 if row['compactions']==0 else None)
 row['compaction_duration_count']=len(compactions)
 row['host_request_count']=len(requests);row['repair_index']=max((r['repair_index'] for r in requests),default=0)
 if requests:
  row['session_id']=requests[-1]['session_id'];row['usage_complete']=all(r['usage_unknown'] is False for r in requests)
 row['critic_quality']=review.get(row['arm']+'_'+row['sample']+'_'+row['repeat'],{}).get('status','not_independently_checked')
 row['quality']=row['critic_quality'] if row['role']=='A2' else 'stage_function_not_independently_checked'
 if row['role']=='A3' and (ROOT/'independent_checks/E0_chain_candidates_result.json').exists():
  checked=read(ROOT/'independent_checks/E0_chain_candidates_result.json');matches=[r for r in checked['rows'] if r['stage']==stage.name]
  if row['arm']=='E0' and matches:row['quality']='limited_geometry_'+str(sum(r['passed'] for r in matches))+'_of_'+str(len(matches))
 result=base/('result_chain.json' if row['role']=='A3' and row['scope']=='chain' else 'result_'+row['role']+'.json')
 if result.exists():
  outcome=read(result);row.update(run_outcome=outcome['status'],error_type=outcome.get('error_type'))
  row['chain_wall_seconds' if row['role']=='A3' and row['scope']=='chain' else 'runner_wall_seconds']=outcome.get('wall_seconds')
 phases={}
 for name,ts in [('first_implementation',first_impl),('first_self_test',data['milestones'].get('self_test')),('final_delivery',final)]:
  if ts:
   before=[r for r in data['receipts'] if r['timestamp']<ts];after=[r for r in data['receipts'] if r['timestamp']>=ts]
   phases[name]={k:dict(responses=len(v),input_tokens=sum(r['usage']['input_tokens'] for r in v),output_tokens=sum(r['usage']['output_tokens'] for r in v)) for k,v in [('before',before),('after',after)]}
 destination=ROOT/row['details'];write(destination,dict(data,numeric_compaction_durations=compactions,host_requests=requests,public_action_categories=dict(public_categories),supplemental_phases=phases))
summary['timing_scope']='wall_seconds is stage budget consumption; runner_wall_seconds is one independent runner; chain_wall_seconds is the entire shared chain and must not be summed across inner-round rows'
write(ROOT/'summary.json',summary)
columns=list(dict.fromkeys(k for row in summary['rows'] for k in row))
with (ROOT/'runs.csv').open('w') as stream:
 writer=csv.DictWriter(stream,fieldnames=columns,lineterminator='\n');writer.writeheader()
 for row in summary['rows']:writer.writerow({k:'unknown' if v is None else json.dumps(v) if isinstance(v,(list,dict)) else v for k,v in row.items()})
print(json.dumps([dict(arm=r['arm'],role=r['role'],tokens=r['total_tokens'],delivery=r['delivery'],quality=r['quality']) for r in summary['rows']]))
