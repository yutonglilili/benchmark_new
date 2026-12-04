"""Match historical task_15 ASPIRE turns to native per-response receipts; read only."""
from report_common import *
ASPIRE=Path('/data-training/lyt/outputs/aspire_single_skill24_deepseek_v4_1_flash_20261110_node1_4gpu_6workers_full')
HISTORY=Path('/data-training/lyt/outputs/ours_one_inner_grasp_door_drawer_deepseek_20261127_150527/monitoring/aspire_comparison')
binding=read(HISTORY/'aspire_turn_binding.json');labels=[r for r in binding['logical_turns'] if r['task']=='task_15' and r['phase']=='evo'];by_turn={};sessions=set();wrappers={}
for label in labels:
 root=Path(label['path']);wrapper=read(root/'response.json');wrappers[label['stage']]=wrapper;assert not wrapper['usage_unknown'] and not wrapper['is_error']
 for path in wrapper['native_responses']:
  native=read(path);sessions.add(native['session_id'])
  for attempt in native['usage_accounting']['attempts']:
   turn=attempt['turn'];assert attempt['usage_reported'] and turn not in by_turn;assert binding['mapping'][turn]['logical_turn']==str(root);by_turn[turn]=label['stage']
seen={};responses=[];contexts={};counts=defaultdict(Counter)
for path in (ASPIRE/'runtime-storage/codex').glob('*/sessions/*/*/*/*.jsonl'):
 if not any(path.name.endswith(session+'.jsonl') for session in sessions):continue
 SOURCES[str(path)]=sha(path)
 for raw in path.read_bytes().splitlines():
  if b'"turn_context"' not in raw and b'"token_usage_record"' not in raw:continue
  event=json.loads(raw);p=event['payload'];turn=p.get('turn_id')
  if turn not in by_turn:continue
  if event['type']=='turn_context':contexts[turn]=p['cwd'];continue
  if event['type']!='token_usage_record':continue
  u=p['usage'];rid=p['response_id']
  if rid in seen:assert seen[rid]==(turn,u);continue
  seen[rid]=(turn,u);row=dict(stage=by_turn[turn],timestamp=event['timestamp'],turn_id=turn,response_id=rid,**u,native_file=str(path));responses.append(row)
  counts[by_turn[turn]].update({k:u.get(k,0) or 0 for k in ['input_tokens','cached_input_tokens','output_tokens','reasoning_output_tokens','total_tokens']});counts[by_turn[turn]]['responses']+=1
assert set(contexts)==set(by_turn)
for stage,wrapper in wrappers.items():assert all(counts[stage][k]==wrapper['usage_known'][k] for k in ['input_tokens','output_tokens'])
main=read(HERE/'summary.json');rows=[]
for outer in range(1,6):
 stage=f'iter_{outer-1:02d}';aspire=counts[stage];ours=main['token_totals'] if outer==1 else None
 rows.append(dict(outer=outer,ours_total=ours['total_tokens'] if ours else None,aspire_total=aspire['total_tokens'],ours_over_aspire=ours['total_tokens']/aspire['total_tokens'] if ours else None,ours_responses=ours['responses'] if ours else None,aspire_responses=aspire['responses'],status='descriptive_only_different_Codex_source_workload',source_task='task_15',ours_round_available=ours is not None))
csv_out('aspire_outer_token_comparison',rows);csv_out('aspire_model_responses',responses);extras={k:dict(v) for k,v in counts.items() if not k.startswith('iter_')}
comparison=dict(task='task_15',ours_run=str(RUN),aspire_run=str(ASPIRE),outer_rounds=rows,aspire_stage_counts={k:dict(v) for k,v in counts.items()},aspire_independent_closeout=extras,source_response_count=len(responses),source_turn_count=len(by_turn),method_reference=str(REPO/'OURS_IMPLEMENTATION_PLAN_new.md')+'#token-cost',limits='Same task label and deepseek-flash alias, but different Codex/runtime/prompts/method, one versus five rounds and workloads. Descriptive consumption only; exclude shared Fix; ASPIRE independent closeout is not amortized into rounds; no monetary/speed/causal savings claim.')
aspire_config=read(ASPIRE/'resolved.json');comparison['ours_model']=main['configuration']['model'];comparison['aspire_model']={k:aspire_config['model'].get(k) for k in ['name','provider','profile','codex_version','context_window','reasoning_effort']};save('aspire_comparison.json',comparison);save('aspire_source_checksums.json',SOURCES);main['aspire_token_comparison']=comparison;save('summary.json',main)
counts_table=read(HERE/'table_row_counts.json');counts_table.update(TABLES);save('table_row_counts.json',counts_table)
print(json.dumps(dict(aspire_responses=len(responses),outer_tokens=[r['aspire_total'] for r in rows],ours_outer1=rows[0]['ours_total'])))
