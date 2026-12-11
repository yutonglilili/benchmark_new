"""Read-only numeric usage and public action analysis; never export thought text."""
from collections import Counter
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import statistics
from scripts.ours.experiments.stagewise_replay import read,write


def ledger(files):
    receipts={};compactions={};calls={};returns={};milestones={};origins=[]
    for file in files:
        origins.append(str(file))
        for line in file.open():
            try:event=json.loads(line)
            except ValueError:continue  # A still-running writer may have a partial final line.
            kind=event.get('type');p=event.get('payload',{});ts=event.get('timestamp')
            if not isinstance(p,dict):continue
            if kind=='token_usage_record':
                rid=p.get('response_id')
                if not rid:continue
                usage=p['usage']
                if rid in receipts and receipts[rid]['usage']!=usage:raise ValueError('conflicting usage identity '+rid)
                receipts[rid]=dict(response_id=rid,timestamp=ts,usage=usage)
            elif kind=='compacted':
                rid=p.get('compaction_response_id') or str(file)+':'+str(ts)
                compactions[rid]=dict(response_id=rid,timestamp=ts,window_number=p.get('window_number'))
            elif kind=='response_item' and p.get('type')=='function_call':
                try:args=json.loads(p.get('arguments') or '{}')
                except ValueError:args={}
                name=p.get('name');cid=p['call_id']
                # Record identities and command categories, never generated code or private text.
                calls[cid]=dict(name=name,timestamp=ts,request_sha256=hashlib.sha256(json.dumps(args,sort_keys=True).encode()).hexdigest(),path=args.get('path'),local_validation=name=='bash' and any(x in args.get('command','') for x in ('self_test','evaluate(','check_effect(','compileall','verify_all')),interface_exploration=name in ('read_file','bash') and any(x in str(args) for x in ('validation.py','call_core.py','packet_reader.py','ours_delivery.py')))
                if name in ('self_test','prepare_cases'):milestones.setdefault(name,ts)
                if name in ('write_file','edit_file','write_files'):milestones.setdefault('implementation',ts)
            elif kind=='response_item' and p.get('type')=='function_call_output':
                raw=p.get('output','');text=raw if isinstance(raw,str) else json.dumps(raw,ensure_ascii=False)
                returned=dict(bytes=len(text.encode()),timestamp=ts,sha256=hashlib.sha256(text.encode()).hexdigest())
                try:
                    obj=json.loads(text)
                    if isinstance(obj,dict):returned.update({k:obj[k] for k in ('ok','passed','reason_code','error_domain','error_type','export_version','complete') if k in obj})
                except (ValueError,TypeError):pass
                returns[p['call_id']]=returned
    rows=sorted(receipts.values(),key=lambda r:r['timestamp']);inputs=[r['usage']['input_tokens'] for r in rows]
    def summed(key,selected=rows):
        return sum(r['usage'][key] for r in selected) if selected and all(r['usage'].get(key) is not None for r in selected) else None
    for row in rows:row['is_compaction']=row['response_id'] in compactions
    compact_rows=[r for r in rows if r['is_compaction']]
    phases={key:dict(responses=sum(r['timestamp']<ts for r in rows),input_tokens=summed('input_tokens',[r for r in rows if r['timestamp']<ts]),output_tokens=summed('output_tokens',[r for r in rows if r['timestamp']<ts])) for key,ts in milestones.items()}
    windows=[]
    for i,row in enumerate(rows):
        if row['is_compaction']:
            following=[]
            for later in rows[i+1:]:
                if later['is_compaction']:break
                following.append(later)
            windows.append(dict(response_id=row['response_id'],next_business_input=following[0]['usage']['input_tokens'] if following else None,business_responses_until_next_compaction=len(following)))
    hit=summed('cached_input_tokens');inp=summed('input_tokens');out=summed('output_tokens')
    rereads=Counter((c['request_sha256'],returns[cid].get('export_version'),returns[cid]['sha256']) for cid,c in calls.items() if cid in returns and c['name'] in ('packet_read','read_file'))
    metrics=dict(input_tokens=inp,output_tokens=out,total_tokens=inp+out if inp is not None and out is not None else None,cached_input_tokens=hit,miss_input_tokens=inp-hit if inp is not None and hit is not None else None,reasoning_output_tokens=summed('reasoning_output_tokens'),responses=len(rows),business_responses=len(rows)-len(compact_rows),compactions=len(compactions),compaction_input_tokens=summed('input_tokens',compact_rows),compaction_output_tokens=summed('output_tokens',compact_rows),compaction_seconds=None,compaction_metering_complete=set(compactions)<=set(receipts),mean_input=statistics.mean(inputs) if inputs else None,median_input=statistics.median(inputs) if inputs else None,p90_input=sorted(inputs)[round((len(inputs)-1)*.9)] if inputs else None,max_input=max(inputs) if inputs else None,tool_return_bytes=sum(r['bytes'] for r in returns.values()),tool_calls=dict(Counter(c['name'] for c in calls.values())),local_validation_actions=sum(c['local_validation'] for c in calls.values()),interface_exploration_actions=sum(c['interface_exploration'] for c in calls.values()),same_object_rereads=sum(n-1 for n in rereads.values()),quality='not_independently_checked')
    return dict(metrics=metrics,receipts=rows,public_actions=calls,public_result_metadata=returns,milestones=milestones,phases=phases,compaction_windows=windows,raw_usage_sources=origins)


def report(m):
    from dotenv import load_dotenv
    if m['execution'].get('environment_file'):load_dotenv(m['execution']['environment_file'],override=False)
    output=Path(m['output_root']);rows=[];seen=set();homes={}
    for req in sorted(output.glob('E*/*/repeat_*/*/ours/tasks/*/model/calls/*/request.json')):
        request=read(req);model=request['model'];key=os.environ.get(model['api_key_env'])
        if not key:continue
        root=Path(os.environ.get('ROBOLAB_CODEX_RUNTIME_DIR','/data-training/lyt/outputs/.runtime/codex'))
        home=root/hashlib.sha256((request['conversation_root']+json.dumps(model,sort_keys=True)+key).encode()).hexdigest()[:24]
        workspace=Path(request['workspace']);stage=workspace.parent
        if str(stage) in homes:continue
        homes[str(stage)]=str(home)
        files=sorted(home.glob('sessions/*/*/*/*.jsonl'))
        data=ledger(files)
        for receipt in data['receipts']:
            if receipt['response_id'] in seen:raise ValueError('cross-stage usage double count')
            seen.add(receipt['response_id'])
        relative=req.relative_to(output).parts;arm,sample,repeat,scope=relative[:4]
        cap=read(stage/'capability.json');brief=workspace/'inputs/brief.md'
        sections=[]
        if brief.exists():
            for chunk in re.split(r'(?m)^## ',brief.read_text())[1:]:
                title,_,body=chunk.partition('\n');sections.append(dict(section=title,bytes=len(body.encode())))
        budget=read(stage/'budget.json') if (stage/'budget.json').exists() else {}
        terminal=read(req.with_name('response.json')).get('payload',{}) if req.with_name('response.json').exists() else {}
        row=dict(arm=arm,sample=sample,repeat=repeat,scope=scope,role=cap['role'],stage=cap['stage'],**data['metrics'],brief_bytes=brief.stat().st_size if brief.exists() else None,wall_seconds=budget.get('used_seconds'),usage_complete=terminal.get('usage_unknown') is False,delivery='accepted' if (stage/'acceptance.json').exists() else terminal.get('terminal_reason','running'),repair_index=request.get('repair_index',0),session_id=terminal.get('session_id'),auto_compact_token_limit=model.get('auto_compact_token_limit') or int(model['context_window']*.8))
        slug=hashlib.sha256(str(stage).encode()).hexdigest()[:16]
        row['details']='analysis/'+slug+'.json'
        write(output/row['details'],dict(data,stage=str(stage),initial_sections=sections,conversation_root=request['conversation_root'],native_home=str(home),config_toml=str(home/'config.toml')))
        rows.append(row)
    columns=list(dict.fromkeys(k for r in rows for k in r)) or ['arm','sample','repeat','role','input_tokens','output_tokens','total_tokens','delivery']
    with (output/'runs.csv').open('w') as stream:
        writer=csv.DictWriter(stream,fieldnames=columns);writer.writeheader()
        for row in rows:writer.writerow({k:'unknown' if v is None else json.dumps(v) if isinstance(v,(list,dict)) else v for k,v in row.items()})
    summary=dict(rows=rows,stage_count=len(rows),provider_response_count=len(seen),scope='all metered responses including compaction/failures/repairs; reasoning is an output subset',cost='unknown: no verified applicable price schedule',quality='independent contract-specific review required; custom scores across A2 contracts are not comparable')
    write(output/'analysis/summary.json',summary)
    return dict(stage_count=len(rows),provider_response_count=len(seen),runs_csv=str(output/'runs.csv'))
