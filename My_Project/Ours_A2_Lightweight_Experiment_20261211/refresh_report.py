"""Archive public artifacts and numeric usage, preserving failed run costs."""
from pathlib import Path
from collections import Counter
import csv,gzip,hashlib,json,re,shutil,sys,tomllib
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT.parent))
from scripts.ours.experiments.stagewise_replay import read,write
from scripts.ours.experiments.workload import report
from policies.ours.tool_pool.storage import identity
from policies.ours.runtime import restore_public
m=read(ROOT/'manifest.json');output=Path(m['output_root']);report(m)
summary=read(output/'analysis/summary.json');review=read(ROOT/'quality_review.json') if (ROOT/'quality_review.json').exists() else {}
for row in summary['rows']:
 data=read(output/row['details']);stage=Path(data['stage']);base=output/row['arm']/row['sample']/row['repeat']/row['scope']
 system=stage/'system_prompt.txt';row['system_prompt_bytes']=system.stat().st_size if system.exists() else None
 checked=output/'checks'/(row['arm']+'.json')
 if checked.exists():
  assembly=next((r for r in read(checked)['assembly'] if r['sample']==row['sample'] and r['role']==row['role']),{})
  row['native_tool_schema_bytes']=assembly.get('tool_schema_bytes')
 result=base/('result_chain.json' if row['role']=='A3' and row['scope']=='chain' else 'result_'+row['role']+'.json')
 if result.exists():
  outcome=read(result);row.update(run_outcome=outcome['status'],error_type=outcome.get('error_type'))
  row['chain_wall_seconds' if row['role']=='A3' and row['scope']=='chain' else 'runner_wall_seconds']=outcome.get('wall_seconds')
 key='_'.join((row['arm'],row['sample'],row['repeat']))
 if row['role']=='A2':
  row['quality']=review.get(key,{}).get('status','not_independently_checked')
 else:
  candidate_check=ROOT/'independent_checks'/(row['arm']+'_chain_repeat1_candidates.json')
  candidate_result=read(candidate_check) if candidate_check.exists() else None
  row['quality']='candidate_independent_check_pending' if candidate_result is None else 'candidate_probes_passed' if candidate_result['passed'] else 'candidate_probe_failures'
 durations={};first=data['milestones'].get('implementation');checks={};errors=[];categories=Counter()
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
      checks[cid]=dict(tool=call['name'],timestamp=ts,**{k:value[k] for k in ('ok','passed','cached','case_count','attempted','exclusion_counts','source_version','checked_sources','preparation_version','reason_code','error_domain','error_type') if k in value})
      failures=value.get('failures',[])
      if value.get('ok') is False:failures=[value,*failures]
      for failure in failures:
       errors.append({k:failure.get(k) for k in ('reason_code','error_domain','error_type','file')})
    if kind=='response_item' and payload.get('type')=='function_call' and payload.get('name')=='bash':
     try:args=json.loads(payload.get('arguments') or '{}')
     except ValueError:continue
     command=args.get('command','')
     if re.search(r'\b(ls|find)\b',command):categories['directory_listing']+=1
     if any(n in command for n in ('inputs/rebuffer/','inputs/dependencies/','inputs/programs/')) and any(n in command for n in ('cat ','sed ','open(','.read','json.load')):categories['frozen_source_inspection']+=1
     if any(n in command for n in ('target.json','prepare_inputs.py','critic.json','critic.py','self_test_cases.json')) and any(n in command for n in ('write_text(', 'write_bytes(', 'cat >', 'cat <<', '.write(', 'apply_patch')):
      first=min(first,ts) if first else ts
 phases={}
 for name,ts in [('first_scientific_write',first),('first_prepare_success',data['milestones'].get('prepare_success')),('first_self_test',data['milestones'].get('self_test')),('first_self_test_success',data['milestones'].get('self_test_success'))]:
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
 row['zero_case_preparations']=sum(c['tool']=='prepare_cases' and c.get('case_count')==0 for c in checks.values())
 row['successful_nonempty_preparations']=sum(c['tool']=='prepare_cases' and c.get('ok') is True and c.get('case_count',0)>0 for c in checks.values())
 passed_at=data['milestones'].get('self_test_success')
 row['tool_calls_after_first_self_test_success']=dict(Counter(c['name'] for c in data['public_actions'].values() if passed_at and c['timestamp']>passed_at))
 row['heuristic_directory_actions']=categories['directory_listing']
 row['heuristic_source_inspection_actions']=categories['frozen_source_inspection']
 data.update(public_action_categories=dict(categories),category_scope='Heuristic public command patterns only; no private thought data or scientific inference.',supplemental_phases=phases,numeric_compaction_durations=durations,actual_stage_tool_checks=list(checks.values()),tool_error_categories=errors)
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
   presence=Counter();non_null=Counter();same_capture_roles=Counter();ordered_pairs=Counter()
   input_pairs=[('part_start','part_end'),('tcp_reference','tcp_end'),('tcp_pre_command','tcp_post_command'),('tcp_start','tcp_end')]
   def fields(value,prefix=''):
    if isinstance(value,dict):
     for key,item in value.items():
      name=prefix+key;presence[name]+=1
      if item is not None:non_null[name]+=1
      if isinstance(item,dict) and '__ours_type__' not in item and '__ours_array__' not in item:fields(item,name+'.')
   for case in full['cases']:
    inputs=restore_public(case['inputs']);fields(inputs)
    groups={}
    for role,binding in (case.get('binding_manifest') or {}).get('bindings',{}).items():
     entry=binding.get('entry') or {}
     if binding.get('status')=='available' and entry.get('execution_id') and entry.get('capture_id'):
      groups.setdefault((entry['execution_id'],entry['capture_id']),[]).append(role)
    for roles in groups.values():
     if len(roles)>1:same_capture_roles['+'.join(sorted(roles))]+=1
    for earlier,later in input_pairs:
     a,b=inputs.get(earlier),inputs.get(later)
     if isinstance(a,dict) and isinstance(b,dict):
      x,y=a.get('gap_public_calls'),b.get('gap_public_calls')
      if isinstance(x,(int,float)) and isinstance(y,(int,float)) and x>y:ordered_pairs[earlier+'>'+later]+=1
   row['input_field_presence']=dict(presence);row['non_null_input_fields']=dict(non_null)
   row['available_roles_sharing_capture']=dict(same_capture_roles)
   row['strictly_ordered_input_pose_pairs']={a+'>'+b:ordered_pairs[a+'>'+b] if a in state['target']['input_schema']['properties'] and b in state['target']['input_schema']['properties'] else None for a,b in input_pairs}
   row['coverage_scope']='Actual accepted inputs only; field presence does not establish independent evaluability.'
   coverage.append(row)
   prep=ROOT/'preparations'/('_'.join(rel.parts[:3]));prep.mkdir(parents=True,exist_ok=True)
   write(prep/'prepared.json',frozen)
   packed=prep/'complete.json.gz'
   if not packed.exists():
    with Path(frozen['result']).open('rb') as source,gzip.open(packed,'wb') as target:shutil.copyfileobj(source,target)
   assert packed.stat().st_size<=100_000_000,'Preparation archive needs splitting before publication: '+str(packed)
   history=[]
   for prior in sorted((Path(state['preparation_capability']['root'])/'versions').glob('*/prepared.json')):
    version=read(prior)
    # Preserve every published preparation, including successful superseded ones.
    if not version.get('result') or not Path(version['result']).is_file():continue
    complete=read(version['result']);assert identity(complete)==version['result_identity']
    path=prep/'versions'/prior.parent.name
    write(path/'prepared.json',version);archive=path/'complete.json.gz'
    if not archive.exists():
     with Path(version['result']).open('rb') as source,gzip.open(archive,'wb') as target:shutil.copyfileobj(source,target)
    assert archive.stat().st_size<=100_000_000
    history.append(dict(version=prior.parent.name,case_count=len(complete['cases']),attempted=complete['attempted'],excluded=len(complete['exclusions']),archive=str(archive.relative_to(ROOT)),sha256=hashlib.sha256(archive.read_bytes()).hexdigest()))
   write(prep/'history.json',history)
   index.append(dict(run=str(rel),state_file=str(sf),state_sha256=hashlib.sha256(sf.read_bytes()).hexdigest(),prepared_result=frozen['result'],prepared_result_identity=frozen['result_identity'],archived_preparation=str(packed.relative_to(ROOT)),archive_sha256=hashlib.sha256(packed.read_bytes()).hexdigest(),preparation_history=history))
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
