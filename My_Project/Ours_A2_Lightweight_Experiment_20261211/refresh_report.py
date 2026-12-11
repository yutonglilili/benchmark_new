"""Archive public artifacts and numeric usage, preserving failed run costs."""
from pathlib import Path
from collections import Counter
import csv,gzip,hashlib,json,shutil,sys,tomllib
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT.parent))
from scripts.ours.experiments.stagewise_replay import read,write
from scripts.ours.experiments.workload import report
from policies.ours.tool_pool.storage import identity
from policies.ours.runtime import restore_public
m=read(ROOT/'manifest.json');output=Path(m['output_root']);report(m)
summary=read(output/'analysis/summary.json');review=read(ROOT/'quality_review.json') if (ROOT/'quality_review.json').exists() else {}
for row in summary['rows']:
 data=read(output/row['details']);stage=Path(data['stage']);base=output/row['arm']/row['sample']/row['repeat']/row['scope']
 result=base/('result_chain.json' if row['role']=='A3' and row['scope']=='chain' else 'result_'+row['role']+'.json')
 if result.exists():
  outcome=read(result);row.update(run_outcome=outcome['status'],error_type=outcome.get('error_type'))
  row['chain_wall_seconds' if row['role']=='A3' and row['scope']=='chain' else 'runner_wall_seconds']=outcome.get('wall_seconds')
 key='_'.join((row['arm'],row['sample'],row['repeat']))
 row['quality']=review.get(key,{}).get('status','not_independently_checked') if row['role']=='A2' else 'candidate_independent_check_pending'
 durations={};first=data['milestones'].get('implementation');checks={};errors=[]
 for file in data['raw_usage_sources']:
  with open(file) as stream:
   for line in stream:
    try:event=json.loads(line)
    except ValueError:continue
    payload=event.get('payload',{});kind=event.get('type');ts=event.get('timestamp')
    if not isinstance(payload,dict):continue
    if kind=='event_msg' and payload.get('type')=='item_completed' and payload.get('item',{}).get('type')=='ContextCompaction':
     a,b=payload.get('started_at_ms'),payload.get('completed_at_ms')
     durations[payload['item']['id']]=(b-a)/1000 if a is not None and b is not None else None
    if kind=='response_item' and payload.get('type')=='function_call_output':
     cid=payload.get('call_id');call=data['public_actions'].get(cid,{})
     raw=payload.get('output','')
     try:value=json.loads(raw) if isinstance(raw,str) else raw
     except (ValueError,TypeError):value={}
     if isinstance(value,dict) and call.get('name') in ('prepare_cases','self_test'):
      checks[cid]=dict(tool=call['name'],timestamp=ts,**{k:value[k] for k in ('ok','passed','cached','source_version','checked_sources','preparation_version','reason_code','error_domain','error_type') if k in value})
      failures=value.get('failures',[])
      if value.get('ok') is False:failures=[value,*failures]
      for failure in failures:
       errors.append({k:failure.get(k) for k in ('reason_code','error_domain','error_type','file')})
    if kind=='response_item' and payload.get('type')=='function_call' and payload.get('name')=='bash':
     try:args=json.loads(payload.get('arguments') or '{}')
     except ValueError:continue
     command=args.get('command','')
     if any(n in command for n in ('target.json','prepare_inputs.py','critic.json','critic.py','self_test_cases.json')) and any(n in command for n in ('write_text(', 'write_bytes(', 'cat >', 'cat <<', '.write(', 'apply_patch')):
      first=min(first,ts) if first else ts
 phases={}
 for name,ts in [('first_scientific_write',first),('first_prepare_success',data['milestones'].get('prepare_success')),('first_self_test',data['milestones'].get('self_test'))]:
  if ts:
   sides={}
   for side,selected in [('before',[r for r in data['receipts'] if r['timestamp']<ts]),('after',[r for r in data['receipts'] if r['timestamp']>=ts])]:
    sides[side]=dict(responses=len(selected),**{key:sum(r['usage'][key] for r in selected) if all(r['usage'].get(key) is not None for r in selected) else None for key in ('input_tokens','output_tokens')})
   phases[name]=sides
 row['compaction_seconds']=sum(durations.values()) if durations and all(v is not None for v in durations.values()) else 0 if row['compactions']==0 else None
 self_checks=sorted((c for c in checks.values() if c['tool']=='self_test'),key=lambda c:c['timestamp'])
 row['first_self_test_passed']=self_checks[0].get('passed') if self_checks else None
 row['cached_self_tests']=sum(c.get('cached') is True for c in self_checks)
 row['scientific_changes_between_self_tests']=[dict(before=a['source_version'],after=b['source_version'],files=[k for k in set(a.get('checked_sources',{}))|set(b.get('checked_sources',{})) if a.get('checked_sources',{}).get(k)!=b.get('checked_sources',{}).get(k)]) for a,b in zip(self_checks,self_checks[1:]) if 'source_version' in a and 'source_version' in b]
 row['tool_error_categories']=errors
 data.update(supplemental_phases=phases,numeric_compaction_durations=durations,actual_stage_tool_checks=list(checks.values()),tool_error_categories=errors)
 write(ROOT/row['details'],data)
 for home in data['native_homes']:
  path=Path(home)/'config.toml'
  if path.exists():
   config=tomllib.loads(path.read_text());settings={k:config.get(k) for k in ['model','model_provider','model_context_window','model_auto_compact_token_limit','model_reasoning_effort']}
   write(ROOT/'config_summaries'/(Path(row['details']).stem+'.json'),dict(stage=data['stage'],settings=settings,native_value='unknown: CLI has no verified readback interface'))
index=[];coverage=[]
for arm in m['arms']:
 for base in sorted((output/arm).glob('*/repeat_*/*')):
  if not (base/'identity.json').exists():continue
  rel=base.relative_to(output);dest=ROOT/'receipts'/rel
  for name in ('identity.json','resolved.json','result_A1.json','result_A2.json','result_A3.json','result_chain.json'):
   if (base/name).exists():write(dest/name,read(base/name))
  for stage in base.glob('ours/tasks/*/stages/outer_*/problems/*/*'):
   if not stage.is_dir():continue
   for name in ('acceptance.json','budget.json','rejection.json','terminal.json'):
    if (stage/name).exists():write(dest/'stages'/stage.name/name,read(stage/name))
   from policies.ours.tool_pool.agent import final_stage_delivery
   final=final_stage_delivery(stage)
   # The passing final attempt may live under attempts/; use the trusted final chain.
   if final and final['status']=='accepted' and final.get('submission'):
    accepted=final['submission']
    if accepted.exists():
     out=ROOT/'accepted'/('_'.join((*rel.parts[:3],stage.name)))
     for file in accepted.rglob('*'):
      if file.is_file():
       assert file.stat().st_size<=100_000_000
       target=out/file.relative_to(accepted);target.parent.mkdir(parents=True,exist_ok=True)
       if not target.exists() or target.read_bytes()!=file.read_bytes():
        if target.exists():target.unlink()
        target.write_bytes(file.read_bytes())
  a2=base/'result_A2.json'
  if a2.exists() and read(a2)['status']=='complete':
   sf=Path(read(a2)['details']['state_file']);state=read(sf)
   frozen=read(Path(state['preparation_capability']['root'])/'versions'/state['preparation_version']/'prepared.json')
   full=read(frozen['result']);assert identity(full)==frozen['result_identity']
   write(dest/'a2_state_summary.json',{k:state[k] for k in ('epoch_id','source_submission','source_files','preparation_version','case_plan')})
   row=dict(arm=arm,sample=rel.parts[1],repeat=rel.parts[2],total=len(full['cases']),attempted=full['attempted'],excluded=len(full['exclusions']),classification=dict(Counter(c['evaluation_status'] for c in state['case_plan'])),epoch=state['epoch_id'])
   presence=Counter();non_null=Counter()
   def fields(value,prefix=''):
    if isinstance(value,dict):
     for key,item in value.items():
      name=prefix+key;presence[name]+=1
      if item is not None:non_null[name]+=1
      if isinstance(item,dict) and '__ours_type__' not in item and '__ours_array__' not in item:fields(item,name+'.')
   for case in full['cases']:fields(restore_public(case['inputs']))
   row['input_field_presence']=dict(presence);row['non_null_input_fields']=dict(non_null)
   row['coverage_scope']='Actual accepted inputs only; field presence does not establish independent evaluability.'
   coverage.append(row)
   prep=ROOT/'preparations'/('_'.join(rel.parts[:3]));prep.mkdir(parents=True,exist_ok=True)
   write(prep/'prepared.json',frozen)
   packed=prep/'complete.json.gz'
   if not packed.exists():
    with Path(frozen['result']).open('rb') as source,gzip.open(packed,'wb') as target:shutil.copyfileobj(source,target)
   assert packed.stat().st_size<=100_000_000,'Preparation archive needs splitting before publication: '+str(packed)
   index.append(dict(run=str(rel),state_file=str(sf),state_sha256=hashlib.sha256(sf.read_bytes()).hexdigest(),prepared_result=frozen['result'],prepared_result_identity=frozen['result_identity'],archived_preparation=str(packed.relative_to(ROOT)),archive_sha256=hashlib.sha256(packed.read_bytes()).hexdigest()))
for file in (output/'checks').glob('*.json'):write(ROOT/'checks'/file.name,read(file))
for file in (output/'manifests').glob('*.json'):write(ROOT/'manifests'/file.name,read(file))
write(ROOT/'receipt_index.json',index);write(ROOT/'independent_checks/formal_coverage.json',coverage)
write(ROOT/'summary.json',summary)
columns=list(dict.fromkeys(k for r in summary['rows'] for k in r)) or ['arm','sample','repeat','delivery','total_tokens']
with (ROOT/'runs.csv').open('w') as stream:
 writer=csv.DictWriter(stream,fieldnames=columns,lineterminator='\n');writer.writeheader()
 for row in summary['rows']:writer.writerow({k:'unknown' if v is None else json.dumps(v) if isinstance(v,(list,dict)) else v for k,v in row.items()})
large=[str(p) for p in ROOT.rglob('*') if p.is_file() and p.stat().st_size>100_000_000]
assert not large,large
print(json.dumps(dict(stages=len(summary['rows']),responses=summary['provider_response_count'],accepted_a2=len(index)),ensure_ascii=False))
