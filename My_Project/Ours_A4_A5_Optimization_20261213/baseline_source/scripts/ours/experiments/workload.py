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
    def milestone(name,ts):
        if ts is not None:milestones[name]=min(ts,milestones.get(name,ts))
    for file in files:
        origins.append(str(file))
        with file.open() as stream:
            for line in stream:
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
                    calls[cid]=dict(name=name,timestamp=ts,request_sha256=hashlib.sha256(json.dumps(args,sort_keys=True).encode()).hexdigest(),path=args.get('path'),local_validation=name=='bash' and any(x in args.get('command','') for x in ('self_test','evaluate(','check_effect(','compileall','verify_all','py_compile')),interface_exploration=name in ('read_file','bash') and any(x in str(args) for x in ('validation.py','call_core.py','packet_reader.py','ours_delivery.py')))
                    if name in ('self_test','prepare_cases'):milestone(name,ts)
                    if name=='stage_deliver':
                        calls[cid]['phase']=args.get('phase')
                        milestone('implementation',ts)
                        milestone('deliver_'+str(args.get('phase')),ts)
                    if name in ('write_file','edit_file','write_files') and any(x in str(args) for x in ('target.json','prepare_inputs.py','critic.json','critic.py','self_test_cases.json')):milestone('implementation',ts)
                elif kind=='response_item' and p.get('type')=='function_call_output':
                    raw=p.get('output','');text=raw if isinstance(raw,str) else json.dumps(raw,ensure_ascii=False)
                    returned=dict(bytes=len(text.encode()),timestamp=ts,sha256=hashlib.sha256(text.encode()).hexdigest())
                    obj={}
                    try:
                        obj=json.loads(text)
                        if isinstance(obj,dict):returned.update({k:obj[k] for k in ('ok','passed','reason_code','error_domain','error_type','export_version','complete') if k in obj})
                    except (ValueError,TypeError):pass
                    returns[p['call_id']]=returned
                    call=calls.get(p['call_id'],{})
                    if call.get('name')=='prepare_cases' and returned.get('ok') and obj.get('case_count',0)>0:milestone('prepare_success',ts)
                    if call.get('name')=='self_test' and returned.get('passed'):milestone('self_test_success',ts)
                    if call.get('name')=='stage_deliver' and isinstance(obj,dict):
                        if obj.get('preparation',{}).get('case_count',0)>0:milestone('prepare_success',ts)
                        if obj.get('check',{}).get('passed') is True:milestone('self_test_success',ts)
    rows=sorted(receipts.values(),key=lambda r:r['timestamp']);inputs=[r['usage']['input_tokens'] for r in rows if r['usage'].get('input_tokens') is not None]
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
    rereads=Counter((c['request_sha256'],returns[cid].get('export_version'),returns[cid]['sha256']) for cid,c in calls.items() if cid in returns and c['name'] in ('packet_read','read_file','stage_read'))
    metrics=dict(input_tokens=inp,output_tokens=out,total_tokens=inp+out if inp is not None and out is not None else None,cached_input_tokens=hit,miss_input_tokens=inp-hit if inp is not None and hit is not None else None,reasoning_output_tokens=summed('reasoning_output_tokens'),responses=len(rows),business_responses=len(rows)-len(compact_rows),compactions=len(compactions),compaction_input_tokens=summed('input_tokens',compact_rows),compaction_output_tokens=summed('output_tokens',compact_rows),compaction_seconds=None,compaction_metering_complete=set(compactions)<=set(receipts),mean_input=statistics.mean(inputs) if inputs else None,median_input=statistics.median(inputs) if inputs else None,p90_input=sorted(inputs)[round((len(inputs)-1)*.9)] if inputs else None,max_input=max(inputs) if inputs else None,tool_return_bytes=sum(r['bytes'] for r in returns.values()),tool_calls=dict(Counter(c['name'] for c in calls.values())),local_validation_actions=sum(c['local_validation'] for c in calls.values()),interface_exploration_actions=sum(c['interface_exploration'] for c in calls.values()),same_object_rereads=sum(n-1 for n in rereads.values()),prepare_calls=sum(c['name']=='prepare_cases' for c in calls.values()),self_test_calls=sum(c['name']=='self_test' for c in calls.values()),local_validation_classification='heuristic command text; separate from actual native self_test events',quality='not_independently_checked')
    return dict(metrics=metrics,receipts=rows,public_actions=calls,public_result_metadata=returns,milestones=milestones,phases=phases,compaction_windows=windows,raw_usage_sources=origins)


def host_activity(stage):
    """Count actual Host checks separately from model-visible tool invocations.

    A failed attempt may have no result yet; it is never inferred to have passed.
    Cached checks do not create a new host_checks/runs receipt.
    """
    stage=Path(stage);deliveries=[];checks=[]
    for file in sorted((stage/'scripted/attempts').glob('*/model_payload.json')):
        payload=read(file);result=file.with_name('result.json')
        response=read(result).get('response',{}) if result.exists() else {}
        deliveries.append(dict(attempt=file.parent.name,phase=payload.get('phase'),
            result_recorded=result.exists(),ok=response.get('ok'),
            prepared_cases=response.get('preparation',{}).get('case_count'),
            check_passed=response.get('check',{}).get('passed'),
            check_cached=response.get('check',{}).get('cached')))
    for file in sorted((stage/'host_checks/runs').glob('*/receipt.json')):
        receipt=read(file)
        checks.append(dict(attempt=file.parent.name,passed=receipt.get('passed'),
            state=receipt.get('state'),returncode=receipt.get('returncode')))
    return dict(metrics=dict(scripted_delivery_attempts=len(deliveries),
        scripted_design_submissions=sum(r['phase']=='design' for r in deliveries),
        scripted_critic_submissions=sum(r['phase']=='critic' for r in deliveries),
        host_self_test_executions=len(checks),host_self_test_passed=sum(r['passed'] is True for r in checks),
        host_self_test_failed=sum(r['passed'] is False for r in checks),
        host_self_test_cached=sum(r['check_cached'] is True for r in deliveries)),
        deliveries=deliveries,self_test_receipts=checks,
        note='prepare_calls/self_test_calls count explicit model tools only; Host executions are counted independently from immutable receipts.')


def _payloads(req):
    """Retain all saved business/recovery/repair receipts, even without credentials."""
    paths=set(req.parent.glob('turn_*/response.json'))
    if req.with_name('response.json').exists():paths.add(req.with_name('response.json'))
    payloads=[]
    for p in sorted(paths):
        value=read(p);payload=value.get('payload',value)
        payloads.append((str(p),payload))
        for native in payload.get('native_responses',[]):
            if Path(native).exists():payloads.append((native,read(native)))
    return payloads


def _stage_jobs(jobs):
    ids={r['job_id'] for _,r in jobs}
    parents={r.get('parent_job') for _,r in jobs if r.get('parent_job') in ids}
    leaves=[(p,r) for p,r in jobs if r['job_id'] not in parents]
    if len(leaves)!=1:
        raise ValueError('expected one terminal parent/repair leaf, got '+str([r['job_id'] for _,r in leaves]))
    return leaves[0]


def report(m):
    from dotenv import load_dotenv
    if m['execution'].get('environment_file'):load_dotenv(m['execution']['environment_file'],override=False)
    output=Path(m['output_root']);output.mkdir(parents=True,exist_ok=True)
    rows=[];seen=set();groups={}
    runtime=Path(os.environ.get('ROBOLAB_CODEX_RUNTIME_DIR','/data-training/lyt/outputs/.runtime/codex'))
    for arm in m['arms']:
        for req in sorted((output/arm).glob('*/repeat_*/*/ours/tasks/*/model/calls/*/request.json')):
            request=read(req);stage=Path(request['workspace']).parent
            groups.setdefault(stage,[]).append((req,request))
    for stage,jobs in sorted(groups.items()):
        req,request=_stage_jobs(jobs);model=request['model'];workspace=Path(request['workspace'])
        payloads=[item for p,_ in jobs for item in _payloads(p)]
        sessions={v['session_id'] for _,v in payloads if v.get('session_id')}
        registered=Path(request['conversation_root'])/'native_thread.json'
        if registered.exists():sessions.add(read(registered)['session_id'])
        files=set();homes=set()
        # Session identities survive auth cleanup; no API key is needed to find them.
        for sid in sessions:
            files.update(runtime.glob('*/sessions/*/*/*/*'+sid+'.jsonl'))
        key=os.environ.get(model['api_key_env'])
        if key:
            for _,job in jobs:
                tool_scope=(':tool_output_limit='+str(job['model']['context_window'])) if (job.get('host_tools') or {}).get('stage_workflow')=='scripted_v1' else ''
                home=runtime/hashlib.sha256((job['conversation_root']+json.dumps(job['model'],sort_keys=True)+key+tool_scope).encode()).hexdigest()[:24]
                if home.exists():homes.add(str(home));files.update(home.glob('sessions/*/*/*/*.jsonl'))
        for f in files:homes.add(str(f.parents[4]))
        data=ledger(sorted(files))
        activity=host_activity(stage)
        data['host_activity']=activity
        data['metrics'].update(activity['metrics'])
        expected={rid for _,v in payloads for rid in v.get('provider_response_ids',[])}
        actual={r['response_id'] for r in data['receipts']}
        complete=bool(payloads) and bool(actual) and expected<=actual and all(p.with_name('response.json').exists() for p,_ in jobs) and all(v.get('usage_unknown') is False for _,v in payloads)
        for rid in actual:
            if rid in seen:raise ValueError('cross-stage usage double count: '+rid)
            seen.add(rid)
        relative=req.relative_to(output).parts;arm,sample,repeat,scope=relative[:4]
        cap=read(stage/'capability.json');brief=workspace/'inputs/brief.md';sections=[]
        if brief.exists():
            for chunk in re.split(r'(?m)^## ',brief.read_text())[1:]:
                title,_,body=chunk.partition('\n');sections.append(dict(section=title,bytes=len(body.encode())))
        budget=read(stage/'budget.json') if (stage/'budget.json').exists() else {}
        terminal=read(req.with_name('response.json')).get('payload',{}) if req.with_name('response.json').exists() else {}
        row=dict(arm=arm,sample=sample,repeat=repeat,scope=scope,role=cap['role'],stage=cap['stage'],**data['metrics'],
            brief_bytes=brief.stat().st_size if brief.exists() else None,wall_seconds=budget.get('used_seconds'),
            usage_complete=complete,missing_response_receipts=len(expected-actual),job_count=len(jobs),
            delivery='accepted' if (stage/'acceptance.json').exists() else terminal.get('terminal_reason','unknown'),
            repair_index=request.get('repair_index',0),session_id=terminal.get('session_id'),
            auto_compact_token_limit=model.get('auto_compact_token_limit') or int(model['context_window']*.8))
        slug=hashlib.sha256(str(stage).encode()).hexdigest()[:16];row['details']='analysis/'+slug+'.json'
        write(output/row['details'],dict(data,stage=str(stage),initial_sections=sections,
            jobs=[dict(request=str(p),job_id=r['job_id'],parent_job=r.get('parent_job'),repair_index=r.get('repair_index',0),purpose=r.get('purpose'),turn=r.get('turn')) for p,r in jobs],
            terminal_leaf=request['job_id'],native_receipts=sorted(set(p for p,_ in payloads)),missing_response_ids=sorted(expected-actual),
            conversation_root=request['conversation_root'],native_homes=sorted(homes)))
        rows.append(row)
    columns=list(dict.fromkeys(k for r in rows for k in r)) or ['arm','sample','repeat','role','input_tokens','output_tokens','total_tokens','delivery']
    with (output/'runs.csv').open('w') as stream:
        writer=csv.DictWriter(stream,fieldnames=columns);writer.writeheader()
        for row in rows:writer.writerow({k:'unknown' if v is None else json.dumps(v) if isinstance(v,(list,dict)) else v for k,v in row.items()})
    summary=dict(rows=rows,stage_count=len(rows),provider_response_count=len(seen),
        scope='all metered responses including compaction/failures/repairs; reasoning is an output subset; missing usage remains unknown',
        cost='unknown: no verified applicable price schedule',quality='independent contract-specific review required; custom scores across A2 contracts are not comparable')
    write(output/'analysis/summary.json',summary)
    return dict(stage_count=len(rows),provider_response_count=len(seen),runs_csv=str(output/'runs.csv'))
