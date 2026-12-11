"""Audit metered context and explicit tool actions; never export private reasoning."""
from pathlib import Path
from collections import Counter
import csv,gzip,json,re,shutil,statistics
R=Path('/data-training/lyt/outputs/ours_stage_replay_9_20261211_140057')
D=Path('/home/lyt/benchmark_new/My_Project/Ours_Stagewise_Replay_Experiment_20261211')
A=D/'analysis/workload';A.mkdir(parents=True,exist_ok=True)
read=lambda p:json.loads(p.read_text())
def write(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,ensure_ascii=False,indent=2))
def quantile(nums,q):
 nums=sorted(nums);return nums[round((len(nums)-1)*q)]
def is_write(call):
 name,args=call['name'],call['arguments'];path=str(args.get('path',''))
 if name in ('write_file','edit_file'):return path.endswith('.py') and ('candidate' in path or path.startswith('/tmp/a3/'))
 return False
metrics={x['id']:x for x in read(D/'analysis/stage_metrics.json')['rows']}
homes=read(R/'native_homes.json');out=[];section_rows=[];return_rows=[];ledger=[];phase_rows=[]
for ident,h in sorted(homes.items()):
 stage=Path(h['workspace']).parent;workspace=stage/'workspace';cap=read(stage/'capability.json');role=cap['role']
 prompt=(stage/'prompt.txt').read_text();brief=(workspace/'inputs/brief.md').read_text();sections=[]
 for chunk in re.split(r'(?m)^## ',brief)[1:]:
  title,_,body=chunk.partition('\n');s=dict(stage_id=ident,section=title,bytes=len(body.encode()),characters=len(body));sections.append(s);section_rows.append(s)
 categories=Counter();grants=cap['files']
 for name,nbytes in grants.items():
  path=name.removeprefix('inputs/');category=path.split('/')[0] if '/' in path else '(root interfaces)'
  categories[category]+=nbytes
 # Export only public tool request/return records, not reasoning, summaries, or messages.
 dest=D/'evidence/tool_actions'/f'{ident}.jsonl.gz';dest.parent.mkdir(parents=True,exist_ok=True)
 calls={};returns=[];receipts=[];pending=[];compact_ids=set();compactions=[];seen=set();mark={};message_counter=Counter()
 with gzip.open(dest,'wt',encoding='utf8') as exported:
  for file in map(Path,h['files']):
   for line_no,line in enumerate(file.open(),1):
    e=json.loads(line);p=e.get('payload',{});kind=e.get('type');ts=e.get('timestamp')
    if kind=='response_item' and p.get('type')=='function_call':
     args=json.loads(p.get('arguments') or '{}');call=dict(timestamp=ts,name=p['name'],call_id=p['call_id'],arguments=args)
     calls[p['call_id']]=call;pending.append(p['call_id']);exported.write(json.dumps(dict(type='tool_call',source_line=line_no,**call),ensure_ascii=False)+'\n')
     if role=='A2' and p['name'] in ('prepare_cases','self_test'):mark.setdefault(p['name'],ts)
     if role=='A3' and is_write(call):mark.setdefault('implementation_write',ts)
     if role=='A1':
      text=str(args);cmd=args.get('command','')
      if ('problems.json' in text and (p['name'] in ('write_file','edit_file') or re.search(r'json\.dump\(|\.write_text\(|\bcp\s|\bcat\s*>',cmd))):mark.setdefault('declaration_draft',ts)
    elif kind=='response_item' and p.get('type')=='function_call_output':
     cid=p.get('call_id');result=p.get('output','');raw=result if isinstance(result,str) else json.dumps(result,ensure_ascii=False)
     exported.write(json.dumps(dict(type='tool_result',timestamp=ts,call_id=cid,output=result,source_line=line_no),ensure_ascii=False)+'\n')
     returns.append(dict(call_id=cid,timestamp=ts,output_bytes=len(raw.encode()),output_characters=len(raw)))
    elif kind=='token_usage_record':
     rid=p['response_id']
     if rid not in seen:
      seen.add(rid);receipts.append(dict(stage_id=ident,timestamp=ts,response_id=rid,usage=p['usage'],tool_call_ids=pending));pending=[]
    elif kind=='compacted':
     cid=p.get('compaction_response_id');compact_ids.add(cid)
     compactions.append(dict(timestamp=ts,response_id=cid,window_number=p.get('window_number')))
    elif kind=='event_msg' and isinstance(p,dict):message_counter[p.get('type')]+=1
 for x in receipts:x['is_compaction']=x['response_id'] in compact_ids
 # Partition chronological work; these are observed milestones, not inferred thought contents.
 if role=='A2':bounds=[('prepare_cases','定义功能、查看接口并编写输入提取'),('self_test','准备输入、编写critic和样例、人工调试')];tail='首次Host自测起的修正、复测和交付'
 elif role=='A1':bounds=[('declaration_draft','记录、程序、工具分析至首次问题草稿')];tail='草稿修订、证据及格式检查、提交'
 else:bounds=[('implementation_write','读目标、合同、记录及旧实现，形成实现方案')];tail='写候选实现、变体、说明并检查交付'
 boundaries=[(mark[k],name) for k,name in bounds if k in mark];phase_counts=[Counter() for _ in range(len(boundaries)+1)]
 names=[name for _,name in boundaries]+[tail]
 for x in receipts:
  index=sum(x['timestamp']>=ts for ts,_ in boundaries);u=x['usage'];pc=phase_counts[index]
  pc.update(input_tokens=u['input_tokens'],output_tokens=u['output_tokens'],total_tokens=u['total_tokens'],responses=1,cache_hit_input_tokens=u.get('cached_input_tokens',0),reasoning_output_tokens=u.get('reasoning_output_tokens',0),compaction_responses=int(x['is_compaction']))
  x['phase']=names[index];ledger.append(x)
 phases=[dict(stage_id=ident,phase=name,**dict(c)) for name,c in zip(names,phase_counts)];phase_rows.extend(phases)
 total=metrics[ident];assert sum(x['usage']['total_tokens'] for x in receipts)==total['total_tokens']
 inputs=[x['usage']['input_tokens'] for x in receipts];comp=Counter()
 for x in receipts:
  if x['is_compaction']:
   u=x['usage'];comp.update(total_tokens=u['total_tokens'],input_tokens=u['input_tokens'],output_tokens=u['output_tokens'],cache_miss_input_tokens=u['input_tokens']-u.get('cached_input_tokens',0))
 for ret in returns:
  call=calls[ret['call_id']];cmd=call['arguments'].get('command','');cmd=cmd.replace(str(workspace),'$WORKSPACE')
  return_rows.append(dict(stage_id=ident,**ret,name=call['name'],command_preview=cmd[:420],path=call['arguments'].get('path')))
 tools=Counter(c['name'] for c in calls.values());sizes=Counter();structures=[]
 for f in (stage/'sealed_submission').rglob('*'):
  if f.is_file() and f.suffix in ('.py','.json','.md'):
   key='candidate_code' if role=='A3' and f.name=='tool.py' else f.name;sizes[key]+=f.stat().st_size
   if f.suffix=='.py':structures.append(dict(path=str(f.relative_to(stage/'sealed_submission')),bytes=f.stat().st_size,lines=len(f.read_text().splitlines())))
 row=dict(stage_id=ident,role=role,**{k:total[k] for k in ('input_tokens','output_tokens','total_tokens','cache_hit_input_tokens','cache_miss_input_tokens','reasoning_output_tokens','other_output_tokens','responses')},initial_input_tokens=inputs[0],mean_input_tokens=statistics.mean(inputs),median_input_tokens=statistics.median(inputs),p90_input_tokens=quantile(inputs,.9),max_input_tokens=max(inputs),brief_bytes=len(brief.encode()),system_prompt_bytes=(stage/'system_prompt.txt').stat().st_size,granted_file_count=len(grants),granted_bytes=sum(grants.values()),grant_bytes_by_prefix=dict(categories),top_brief_sections=sorted(sections,key=lambda x:x['bytes'],reverse=True)[:6],tool_calls=dict(tools),tool_return_bytes=sum(x['output_bytes'] for x in returns),tool_return_characters=sum(x['output_characters'] for x in returns),compaction_count=len(compactions),compaction_usage=dict(comp),compaction_ids_all_metered=all(x['response_id'] in seen for x in compactions),milestones=mark,phases=phases,submission_bytes=dict(sizes),python_sources=structures)
 out.append(row)
 write(A/'stages'/f'{ident}.json',row)
summary=dict(stage_count=len(out),totals={k:sum(x[k] for x in out) for k in ('input_tokens','output_tokens','total_tokens','cache_hit_input_tokens','cache_miss_input_tokens','reasoning_output_tokens','other_output_tokens','responses','tool_return_bytes','compaction_count')},compaction_usage=dict(sum((Counter(x['compaction_usage']) for x in out),Counter())),stages=out)
write(A/'summary.json',summary);write(A/'response_ledger.json',ledger);write(A/'initial_prompt_sections.json',section_rows)
for name,items,columns in [
 ('stage_context.csv',out,['stage_id','role','responses','initial_input_tokens','mean_input_tokens','median_input_tokens','p90_input_tokens','max_input_tokens','input_tokens','output_tokens','reasoning_output_tokens','cache_hit_input_tokens','cache_miss_input_tokens','total_tokens','compaction_count','tool_return_bytes','brief_bytes','granted_file_count','granted_bytes']),
 ('phases.csv',phase_rows,['stage_id','phase','responses','input_tokens','output_tokens','total_tokens','cache_hit_input_tokens','reasoning_output_tokens','compaction_responses']),
 ('largest_tool_returns.csv',sorted(return_rows,key=lambda x:x['output_bytes'],reverse=True)[:100],['stage_id','name','call_id','timestamp','output_bytes','output_characters','command_preview','path']),
 ('initial_prompt_sections.csv',section_rows,['stage_id','section','bytes','characters'])]:
 with (A/name).open('w') as f:
  w=csv.DictWriter(f,fieldnames=columns,extrasaction='ignore');w.writeheader();w.writerows(items)
shutil.copyfile(Path(__file__),D/'replay/analyze_stage_workload.py')
print('totals',summary['totals'],'compaction',summary['compaction_usage'])
for x in out:print(x['stage_id'],'first',x['initial_input_tokens'],'mean',round(x['mean_input_tokens']),'tool_MB',round(x['tool_return_bytes']/1e6,2),'compact',x['compaction_count'],'phases',[(p['responses'],round(p['total_tokens']/1e6,3)) for p in x['phases']])
