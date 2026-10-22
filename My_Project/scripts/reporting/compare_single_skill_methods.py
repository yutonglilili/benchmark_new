#!/usr/bin/env python3
"""Read-only native-result and measured-token comparison of single-skill runs.

Writes derived CSV/JSON/XLSX tables only to --output; never modifies source runs.
Tokens are measured provider counters, never tokenizer estimates. Missing counters
stay unknown. Response mirrors in reports/stage journals/evidence are excluded.
"""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
import csv
import datetime
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[2]
OUTPUT_ROOT = Path("/data-training/lyt/outputs")

def read(p):
    return json.loads(Path(p).read_text())

def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def numeric(*values):
    return next((v for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)), None)

def tokens(call):
    wire, sdk = call.get('wire_usage') or {}, call.get('usage') or {}
    return (numeric(wire.get('prompt_tokens'), sdk.get('inputTokens')),
            numeric(wire.get('completion_tokens'), sdk.get('outputTokens')),
            numeric((wire.get('completion_tokens_details') or {}).get('reasoning_tokens'), sdk.get('reasoningTokens')),
            'provider_wire' if wire else 'provider_sdk')

def metrics(records, invocations):
    rows = list(records)
    d = {'requests': len(rows), 'input_tokens_known': sum(r['input_tokens'] or 0 for r in rows),
         'output_tokens_known': sum(r['output_tokens'] or 0 for r in rows),
         'reasoning_tokens_known_subset_of_output': sum(r['reasoning_tokens'] or 0 for r in rows),
         'input_usage_missing_requests': sum(r['input_tokens'] is None for r in rows),
         'output_usage_missing_requests': sum(r['output_tokens'] is None for r in rows),
         'reasoning_usage_missing_requests': sum(r['reasoning_tokens'] is None for r in rows),
         'compaction_requests': sum(r['purpose'] == 'compaction' for r in rows),
         'api_seconds_known': sum(r.get('seconds') or 0 for r in rows),
         'queue_seconds_known': sum(r.get('queue_seconds') or 0 for r in rows),
         'response_invocations': len(invocations),
         'agent_seconds_known': sum(i.get('duration_seconds') or 0 for i in invocations),
         'invocations_duration_unknown': sum(i.get('duration_seconds') is None for i in invocations),
         'interrupted_event_only_invocations': sum(i['event_only'] for i in invocations)}
    d['total_tokens_known'] = d['input_tokens_known'] + d['output_tokens_known']
    d['agent_hours_known'] = d['agent_seconds_known'] / 3600
    return d


def csv_write(path, rows):
    assert rows
    columns = list(dict.fromkeys(k for r in rows for k in r))
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader(); writer.writerows(rows)


def xlsx_write(path, sheets):
    """Small dependency-free workbook: numeric cells, filters, frozen headers."""
    ns = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    rel = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    def tag(n): return '{' + ns + '}' + n
    def col(index):
        s = ''
        while index:
            index, r = divmod(index - 1, 26); s = chr(65 + r) + s
        return s
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        types = ['<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>', '<Default Extension="xml" ContentType="application/xml"/>', '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>']
        book = ET.Element(tag('workbook'), {'xmlns:r': rel}); children = ET.SubElement(book, tag('sheets')); links = []
        for i, (name, rows) in enumerate(sheets.items(), 1):
            columns = list(dict.fromkeys(k for r in rows for k in r))
            root = ET.Element(tag('worksheet')); views = ET.SubElement(root, tag('sheetViews')); view = ET.SubElement(views, tag('sheetView'), {'workbookViewId': '0'})
            ET.SubElement(view, tag('pane'), {'ySplit': '1', 'topLeftCell': 'A2', 'activePane': 'bottomLeft', 'state': 'frozen'})
            widths = ET.SubElement(root, tag('cols')); ET.SubElement(widths, tag('col'), {'min': '1', 'max': '1', 'width': '38', 'customWidth': '1'})
            if len(columns)>1: ET.SubElement(widths, tag('col'), {'min': '2', 'max': str(len(columns)), 'width': '22', 'customWidth': '1'})
            data = ET.SubElement(root, tag('sheetData'))
            for row_number, values in enumerate([columns] + [[r.get(k) for k in columns] for r in rows], 1):
                row = ET.SubElement(data, tag('row'), {'r': str(row_number)})
                for j, value in enumerate(values, 1):
                    if value is None: continue
                    cell = ET.SubElement(row, tag('c'), {'r': f'{col(j)}{row_number}'})
                    if isinstance(value, (int, float)) and not isinstance(value, bool):
                        ET.SubElement(cell, tag('v')).text = str(value)
                    else:
                        cell.set('t','inlineStr'); ET.SubElement(ET.SubElement(cell,tag('is')),tag('t')).text = str(value)
            ET.SubElement(root, tag('autoFilter'), {'ref': f'A1:{col(len(columns))}{len(rows)+1}'})
            z.writestr(f'xl/worksheets/sheet{i}.xml', ET.tostring(root, encoding='utf-8', xml_declaration=True))
            ET.SubElement(children,tag('sheet'),{'name': name, 'sheetId':str(i),'{'+rel+'}id':f'rId{i}'})
            links.append(f'<Relationship Id="rId{i}" Type="{rel}/worksheet" Target="worksheets/sheet{i}.xml"/>')
            types.append(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>')
        z.writestr('xl/workbook.xml',ET.tostring(book,encoding='utf-8',xml_declaration=True))
        z.writestr('xl/_rels/workbook.xml.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'+''.join(links)+'</Relationships>')
        z.writestr('_rels/.rels',f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'+''.join(types)+'</Types>')
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        for f in z.namelist(): ET.fromstring(z.read(f))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capx', type=Path, default=OUTPUT_ROOT/'capx_single_skill24_qwen8_20260924/run')
    parser.add_argument('--aspire', type=Path, default=OUTPUT_ROOT/'aspire24_single_skill_20261001_goal03')
    parser.add_argument('--ours', type=Path, default=OUTPUT_ROOT/'ours_single_skill24_privileged_20261014_0058/revisions/033_package_target_admission')
    parser.add_argument('--output', type=Path, required=True)
    a = parser.parse_args(); a.capx=a.capx.resolve(); a.aspire=a.aspire.resolve(); a.ours=a.ours.resolve(); a.output=a.output.resolve()
    assert all(not a.output.is_relative_to(p) for p in [a.capx,a.aspire,a.ours])
    a.output.mkdir(parents=True,exist_ok=True)
    aspire = read(a.aspire/'aspire/report.json'); ours_state = read(a.ours/'ours/state.json')['tasks']; cap_state=read(a.capx/'capx-state.json')
    task_ids=sorted(aspire['tasks']);assert len(task_ids)==24 and set(task_ids)==set(ours_state)
    assert all(v['status']=='complete' for v in ours_state.values()) and len(cap_state['tasks'])==192 and all(v['status']=='complete' for v in cap_state['tasks'].values())
    provenance = {}; trials=[]; rows=[]; requests=[]; invocations=[]; warnings=[]; verification_gaps=[]
    def source(p):
        p=Path(p).resolve();provenance.setdefault(str(p),sha(p));return str(p)
    def checked_trials(tid, method, values):
        assert sorted(t['instance_id'] for t in values)==list(range(9,17)),(tid,method)
        for t in values:
            if not t.get('native_result') and t.get('status')=='policy_timeout':
                path=Path(t['artifact_dir'])/'execution-result.json';record=read(path)
                assert record['status']=='policy_timeout' and not record['task_completed'] and not t['task_completed']
                verification_gaps.append({'task':tid,'method':method,'seed':t['instance_id'],'status':'controller_policy_timeout_without_final_native_result','controller_record':source(path),'runner_log':source(path.with_name('runner.log'))})
                trials.append({'task':tid,'method':method,'seed':t['instance_id'],'task_completed':False,'execution_success':False,'reward':t['reward'],'native_result':None,'controller_record':str(path),'verification':'controller_record_only'})
                continue
            path=Path(t['native_result']) if t.get('native_result') else Path(t['artifact_dir']).parent/'benchmark_results.json'
            d=read(path); native=next(n for n in d['tasks'][tid]['trials'] if n['instance_id']==t['instance_id'])
            for k in ['task_completed','execution_success','reward']:assert native[k]==t[k],(path,k)
            if 'executed_code_sha256' in t:assert native['executed_code_sha256']==t['executed_code_sha256']
            trials.append({'task':tid,'method':method,'seed':t['instance_id'],'task_completed':bool(t['task_completed']),'execution_success':bool(t['execution_success']),'reward':t['reward'],'native_result':source(path)})
        return sum(bool(t['task_completed']) for t in values)
    for tid in task_ids:
        r=aspire['tasks'][tid];source(a.aspire/'aspire/tasks'/tid/'report.json')
        fix=checked_trials(tid,'Fix_ASPIRE_original',r['heldout']['fix']['trials']);evo=checked_trials(tid,'ASPIRE_Evo_branch',r['heldout']['evo']['trials'])
        selected=r['selected_result'];asp_final=sum(bool(t['task_completed']) for t in selected['trials'])
        assert asp_final==r['heldout'][r['winner']]['success_count'] and selected['trials']==r['heldout'][r['winner']]['trials']
        ours_report_path=a.ours/'ours/tasks'/tid/'report.json';q=read(ours_report_path);source(ours_report_path);version=q['selected']['version'];chosen=next(c for c in q['heldout']['candidates'] if c['candidate']==version);fix_again=next(c for c in q['heldout']['candidates'] if c['candidate']=='initial_000')
        own=checked_trials(tid,'Ours_final',chosen['trials']);repeat=checked_trials(tid,'Fix_Ours_rerun',fix_again['trials'])
        cap_success=0
        for seed in range(9,17):
            p=a.capx/'capx'/tid/'Qwen3.8-27B-FP8'/f'seed_{seed}'/'benchmark_results.json';d=read(p);assert d['benchmark_seed']['seed_id']==seed and len(d['tasks'][tid]['trials'])==1
            t=d['tasks'][tid]['trials'][0];assert t['instance_id']==seed;cap_success+=bool(t['task_completed']);trials.append({'task':tid,'method':'Cap-X','seed':seed,'task_completed':bool(t['task_completed']),'execution_success':bool(t['execution_success']),'reward':t['reward'],'native_result':source(p)})
        row={'task':tid,'episodes_per_method':8,'capx_success':cap_success,'fix_original_success':fix,'aspire_evo_success':evo,'aspire_final_success':asp_final,'aspire_validation_choice':r['winner'],'ours_success':own,'ours_fix_rerun_success':repeat,'ours_selected_version':version}
        for key in ['capx','fix_original','aspire_evo','aspire_final','ours','ours_fix_rerun']:row[key+'_rate_pct']=row[key+'_success']/8*100
        rows.append(row)
    # Only canonical controller-owned response locations, never report copies.
    sources=[]
    def actor_sources(root, method, archived=False, tid=None, phase=None):
        for p in sorted(root.glob('*/response.json')):sources.append((p,method,tid,phase,archived))
        # Forced process termination may leave token-bearing event logs only.
        for p in sorted(root.glob('*/response.events.jsonl')):
            if not p.with_name('response.json').exists():sources.append((p,method,tid,phase,archived))
    for tid in task_ids:
        for seed_dir in sorted((a.capx/'capx'/tid).glob('seed_*')):actor_sources(seed_dir/'harness-requests','Cap-X',tid=tid,phase='online')
        for role in (a.aspire/'aspire/tasks'/tid/'actors').iterdir():
            if role.is_dir():
                assert role.name in {'fix','evo'},role
                actor_sources(role,'ASPIRE',tid=tid,phase=role.name)
        for role in (a.ours/'ours/tasks'/tid/'actors').iterdir():
            if role.is_dir():actor_sources(role,'Ours',tid=tid,phase='inner' if role.name.startswith('tool_') else 'outer')
    for p in sorted((a.aspire/'aspire/actors/coordinator').glob('turn_*/response.json')):
        prompt=p.with_name('prompt.md').read_text();stage=re.search(r'^Current stage:\s*(\S+)',prompt,re.M).group(1)
        target=next((t for t in sorted(task_ids,key=len,reverse=True) if stage in ['promotion_'+t,'promotion_'+t+'_evo']),None);assert target,stage
        sources.append((p,'ASPIRE',target,'evo' if stage.endswith('_evo') else 'fix',False))
    archived_manifests=[]
    for manifest in sorted((a.aspire/'archives').glob('*/archive-manifest.json')):
        archived_manifests.append(source(manifest))
        for binding in read(manifest)['paths']:
            original,moved=Path(binding['original_path']),Path(binding['archived_path']);assert moved.is_relative_to(manifest.parent)
            parts=original.relative_to(a.aspire/'aspire').parts
            if len(parts)==5 and parts[0]=='tasks' and parts[2]=='actors':raise AssertionError(parts)
            if len(parts)==4 and parts[0]=='tasks' and parts[2]=='actors':actor_sources(moved,'ASPIRE',archived=True,tid=parts[1],phase=parts[3])
    missing_cap_archives=[p for p in cap_state.get('resume_history',[]) if not Path(p).exists()]
    for history in cap_state.get('resume_history',[]):
        h=Path(history)
        if not h.exists():continue
        for tid in task_ids:
            for sd in (h/'capx'/tid).glob('seed_*'):actor_sources(sd/'harness-requests','Cap-X',archived=True,tid=tid,phase='online')
    seen_sources=set();seen_request_ids={};request_conflicts=[]
    for p,method,tid,phase,archived in sources:
        assert tid in task_ids
        p=p.resolve()
        if p in seen_sources:continue
        seen_sources.add(p);event_only=p.name.endswith('.jsonl')
        inv={'method':method,'task':tid,'phase':phase,'archived':archived,'source':str(p),'event_only':event_only,'duration_seconds':None}
        if event_only:
            recorded={}
            for line in p.open():
                try:d=json.loads(line)
                except ValueError:continue
                if d.get('type') in ['model_admitted','model_wire_usage']:
                    z=recorded.setdefault(d['request_id'],{'request_id':d['request_id']})
                    if d['type']=='model_admitted':z['admitted']=True
                    else:z['wire_usage']=d['usage']
                elif d.get('type')=='model_wait_start':recorded.setdefault(d['request_id'],{'request_id':d['request_id']})['purpose']=d.get('purpose','unknown')
            calls=[d for d in recorded.values() if d.get('admitted') or d.get('wire_usage')]
            inv['missing_response']=True
        else:
            d=read(p);inv['duration_seconds']=d.get('duration_ms',0)/1000;inv['terminal_reason']=d.get('terminal_reason');inv['is_error']=d.get('is_error')
            if 'model_requests' in d:
                calls=[r for r in d['model_requests'] if r.get('model_admitted_at') is not None]
            else:
                calls=list(d.get('api_calls',[]))
                for _ in range(max(0,d.get('admitted_requests',0)-len(calls))):calls.append({'purpose':'unknown','missing_admitted_measurement':True})
                # Older CaP-X adapters can seal timeout responses with zero
                # API rows although one or more requests reached the server.
                # Recover admissions, never reinterpret aggregate zeros as usage.
                if not calls and p.with_name('response.events.jsonl').exists():
                    admitted={}
                    for line in p.with_name('response.events.jsonl').open():
                        try:event=json.loads(line)
                        except ValueError:continue
                        if event.get('type')=='model_admitted':
                            admitted.setdefault(event['request_id'],{'request_id':event['request_id'],'purpose':'unknown'})
                        elif event.get('type')=='model_wire_usage' and event['request_id'] in admitted:
                            admitted[event['request_id']]['wire_usage']=event['usage']
                    calls=list(admitted.values())
            inv['api_call_count']=len(d.get('api_calls',[]));inv['compaction_count_from_calls']=sum(c.get('purpose')=='compaction' for c in d.get('api_calls',[]))
        inv['source_sha256']=sha(p);invocations.append(inv)
        for i,c in enumerate(calls):
            it,ot,rt,kind=tokens(c);rid=c.get('request_id')
            if rid:
                if rid in seen_request_ids:
                    before=seen_request_ids[rid]
                    if (it,ot)!=(before['input_tokens'],before['output_tokens']):request_conflicts.append({'id':rid,'sources':[before['source'],str(p)]})
                    continue
            seconds=c.get('seconds')
            if seconds is None and c.get('model_request_end_at') is not None and c.get('model_admitted_at') is not None:
                seconds=c['model_request_end_at']-c['model_admitted_at']
            queue=c.get('queue_seconds')
            if queue is None and c.get('model_wait_start_at') is not None and c.get('model_admitted_at') is not None:
                queue=c['model_admitted_at']-c['model_wait_start_at']
            row={'method':method,'task':tid,'phase':phase,'archived':archived,'request_id':rid,'source':str(p),'record_index':i,'input_tokens':it,'output_tokens':ot,'reasoning_tokens':rt,'measurement':kind,'purpose':c.get('purpose','unknown'),'status':c.get('terminal_status',c.get('status')),'seconds':seconds,'queue_seconds':queue,'event_only':event_only}
            requests.append(row)
            if rid:seen_request_ids[rid]=row
    assert not request_conflicts,request_conflicts
    usage=[]
    for tid in task_ids:
        for method,phase in [('Cap-X','online'),('ASPIRE','fix'),('ASPIRE','evo'),('Ours','all')]:
            for scope in ['retained','all_recorded']:
                filt=lambda r:r['task']==tid and r['method']==method and (phase=='all' or r['phase']==phase) and (scope=='all_recorded' or not r['archived'])
                usage.append({'task':tid,'method':method,'phase':phase,'scope':scope,**metrics([r for r in requests if filt(r)],[i for i in invocations if filt(i)])})
    index={(r['task'],r['method'],r['phase'],r['scope']):r for r in usage}
    for row in rows:
        tid=row['task'];f=index[tid,'ASPIRE','fix','all_recorded'];e=index[tid,'ASPIRE','evo','all_recorded'];o=index[tid,'Ours','all','all_recorded'];c=index[tid,'Cap-X','online','all_recorded']
        for label,d in [('capx',c),('fix_training',f),('aspire_extra',e),('ours_extra',o)]:
            for key in ['input_tokens_known','output_tokens_known','total_tokens_known','requests','input_usage_missing_requests','output_usage_missing_requests','agent_hours_known']:row[label+'_'+key]=d[key]
        row['aspire_including_fix_tokens_known']=f['total_tokens_known']+e['total_tokens_known'];row['ours_including_fix_tokens_known']=f['total_tokens_known']+o['total_tokens_known']
    totals=[]
    for label,method,phase in [('Cap-X_online','Cap-X','online'),('Fix_training_and_promotion','ASPIRE','fix'),('ASPIRE_extra_evolution','ASPIRE','evo'),('Ours_extra_evolution','Ours','all')]:
        filt=lambda r:r['method']==method and (phase=='all' or r['phase']==phase)
        totals.append({'cost_component':label,**metrics([r for r in requests if filt(r)],[i for i in invocations if filt(i)])})
    score_totals={key:sum(r[key+'_success'] for r in rows) for key in ['capx','fix_original','aspire_evo','aspire_final','ours','ours_fix_rerun']}
    assert score_totals=={'capx':67,'fix_original':76,'aspire_evo':89,'aspire_final':89,'ours':94,'ours_fix_rerun':67},score_totals
    warnings=[
        'All success columns use task_completed on evaluation seeds9–16. Fix original and Ours fresh Fix rerun differ despite common source code; report both.',
        'ASPIRE uses the complete20261001 batch from which Ours Fix was copied. The incomplete20261007 closeout run is a separate experiment, not spliced into this table.',
        'ASPIRE Evo-branch and validation-selected final results differ for two tasks. Neither is chosen by heldout maximum.',
        'Cap-X token costs are online inference for8evaluation episodes/task. Fix costs train one reusable policy; ASPIRE/Ours extra costs are evolution after that policy, including recorded failed/interrupted attempts and compactions.',
        'Measured token sums are lower bounds when telemetry is missing. Input means cumulative billed prompt tokens over requests, not peak single context. Output includes reasoning; reasoning is a subset and is never added again.',
        'ASPIRE task44 registered archived branch is included in all-recorded extra cost, retained cost is separate. Ours includes current033 history, not previously deleted abandoned Ours experiments or independent asset/interface probes.',
        f'Cap-X has{len(missing_cap_archives)} registered retry-history paths currently missing. Their unknown cost is not zero and cannot be reconstructed from retained success records.',
        'Ours agent durations omit event-only invocations with no final response; cumulative Agent time includes tools/wait/setup and overlaps across tasks, so it is not GPU-only inference time or whole-experiment elapsed time.',
        'All three runs use Qwen3.8-27B-FP8/medium, but experiment dates, implementation versions and stochastic perception differ. This is historical comparison, not a controlled fixed-version causal evaluation.',
        'Perception-model inference token costs/GPU work are not present as comparable LLM token counters; this report does not fabricate them.',
        'ASPIRE original Fix/coke seed12 has an official controller policy_timeout record but no finalized native benchmark result. It is retained as a failed episode in the original8-seed denominator, explicitly not claimed native-verified.',
    ]
    native_unique=len(provenance)
    fix_hashes=[]
    for tid in task_ids:
        formal=a.aspire/'aspire/tasks'/tid/'development/fix_code.py'
        imported=a.ours/'imported/tasks'/tid/'fix_code.py'
        assert sha(formal)==sha(imported)
        fix_hashes.append({'task':tid,'formal':str(formal),'ours_imported':str(imported),'sha256':sha(formal)})
    raw={'generated_at':datetime.datetime.now().astimezone().isoformat(),'sources':{'capx':str(a.capx),'aspire':str(a.aspire),'ours':str(a.ours)},'evaluation_seeds':list(range(9,17)),'task_count':24,'score_totals_success_out_of192':score_totals,'cost_totals':totals,'rows':rows,'usage_by_task_phase_scope':usage,'missing_capx_retry_history':missing_cap_archives,'aspire_registered_archive_manifests':archived_manifests,'native_verification_gaps':verification_gaps,'common_fix_source_code_hashes':fix_hashes,'request_conflicts':request_conflicts,'source_file_sha256':provenance,'response_sources':invocations,'warnings':warnings,'script_sha256':sha(Path(__file__))}
    (a.output/'comparison.json').write_text(json.dumps(raw,ensure_ascii=False,indent=2)+'\n')
    csv_write(a.output/'per_task_comparison.csv',rows);csv_write(a.output/'per_task_token_details.csv',usage);csv_write(a.output/'cost_totals.csv',totals);csv_write(a.output/'per_seed_results.csv',trials);csv_write(a.output/'measured_model_requests.csv',requests)
    notes=[{'item':str(i),'explanation':s} for i,s in enumerate(warnings,1)]
    score_sheet=[{'task':r['task'],'Cap-X %':r['capx_rate_pct'],
                  'Fix original %':r['fix_original_rate_pct'],
                  'ASPIRE Evo %':r['aspire_evo_rate_pct'],
                  'ASPIRE selected %':r['aspire_final_rate_pct'],
                  'Fix rerun %':r['ours_fix_rerun_rate_pct'],
                  'Ours %':r['ours_rate_pct'],'episodes':8} for r in rows]
    xlsx_write(a.output/'comparison.xlsx',{'Success rates %':score_sheet,'All task metrics':rows,'Token detail':usage,'Cost totals':totals,'Notes':notes})
    print(json.dumps({'output':str(a.output),'scores':score_totals,'cost_totals':totals,'response_files':len(invocations),'model_request_records':len(requests),'native_and_report_provenance_files':native_unique,'missing_capx_history':len(missing_cap_archives)},ensure_ascii=False))

if __name__=='__main__':main()
