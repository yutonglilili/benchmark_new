"""Read existing experiment usage; write comparison artifacts only."""
from pathlib import Path
from collections import Counter, defaultdict
import csv, json, re, zipfile
import xml.etree.ElementTree as ET

OUT = Path(__file__).resolve().parent
BASE = Path('/data-training/lyt/outputs')
PAST = BASE/'ours_three_tasks_latest_clean_restart02_o5_i3_6workers_20261207_044253/analysis'
COMPARISON = PAST/'comparison_20261207'
TASKS = ['task_15','task_12','task_11']
ROLES = ['A12','A3','A4','A5']
METRICS = ['input_tokens','output_tokens','total_tokens','responses','cache_hit_input_tokens','cache_miss_input_tokens','reasoning_output_tokens','other_output_tokens']

def load(p): return json.loads(Path(p).read_text())
def read_csv(p): return list(csv.DictReader(Path(p).open(encoding='utf-8-sig')))
def save(name, obj): (OUT/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n')
def csv_file(name, rows):
    fields=list(dict.fromkeys(k for row in rows for k in row))
    with (OUT/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fields);w.writeheader();w.writerows(rows)

ledgers={v:load(OUT/f'native_usage_{v}.json') for v in ('current','previous','older')}
indices={
 'previous':{(r['task'],r['stage']):r for r in read_csv(PAST/'agent_stages.csv')},
 'older':{(r['task'],r['stage']):r for r in read_csv(COMPARISON/'previous_ours_agent_stages.csv')},
}
stages=[];partial_jobs=[]
for version,ledger in ledgers.items():
    partial=set()
    for job in ledger['jobs']:
        if job['usage_status']!='reported':
            parts=Path(job['workspace']).parts
            key=job['task']+'/'+('/'.join(parts[parts.index('stages')+1:-1]))
            partial.add(key);partial_jobs.append(dict(version=version,stage=key,**job))
    for key,entry in ledger['stages'].items():
        task,stage=key.split('/',1)
        if task not in TASKS: raise ValueError(f'Unexpected task {key}')
        if version=='current':
            tail=stage.split('/')[-1]
            if tail=='analysis':role='A12'
            elif tail=='programs':role='A4'
            elif tail=='maintenance':role='A5'
            elif tail.startswith('inner_'):role='A3'
            else:raise ValueError(f'Unknown agent stage {key}')
        else:role=indices[version][(task,stage)]['role']
        if role not in ROLES:raise ValueError(role)
        outer=re.search(r'outer_(\d+)',stage);inner=re.search(r'inner_(\d+)',stage);problem=re.search(r'problems/(p\d+)',stage)
        stages.append(dict(version=version,task=task,outer=int(outer[1]) if outer else '',role=role,stage=stage,problem=problem[1] if problem else '',inner=int(inner[1]) if inner else '',usage_incomplete=key in partial,**{k:entry['counts'].get(k,0) for k in METRICS}))
    for metric in METRICS:
        assert sum(r[metric] for r in stages if r['version']==version)==ledger['totals'].get(metric,0),(version,metric)
    assert not ledger['quarantined_ids']
    assert not any(ledger['issues'].get(k,0) for k in ('invalid_receipts','unreadable_events','responses_without_workspace','wrapper_ids_without_receipt','ambiguous_job_ownership'))

stages.sort(key=lambda r:(list(ledgers).index(r['version']),TASKS.index(r['task']),r['outer'],ROLES.index(r['role']),r['stage']))
roles=[];tasks=[];rounds=[]
for version in ledgers:
    for task in TASKS:
        rr=[r for r in stages if r['version']==version and r['task']==task]
        for role in ROLES:
            ss=[r for r in rr if r['role']==role]
            roles.append(dict(version=version,task=task,role=role,stages=len(ss),usage_incomplete=any(r['usage_incomplete'] for r in ss),**{k:sum(r[k] for r in ss) for k in METRICS}))
        tasks.append(dict(version=version,task=task,stages=len(rr),usage_incomplete=any(r['usage_incomplete'] for r in rr),**{k:sum(r[k] for r in rr) for k in METRICS}))
        for outer in sorted({r['outer'] for r in rr}):
            ss=[r for r in rr if r['outer']==outer]
            rounds.append(dict(version=version,task=task,outer=outer,**{role:sum(r['total_tokens'] for r in ss if r['role']==role) for role in ROLES},total_tokens=sum(r['total_tokens'] for r in ss),usage_incomplete=any(r['usage_incomplete'] for r in ss)))

# Reconcile the historical ASPIRE stage attribution with original wrappers and
# its previously verified native receipt ledger; do not include other tasks.
aspire=read_csv(COMPARISON/'aspire_agent_stages.csv')
prior=load(BASE/'ours_token_comparison_20261202_184326/comparison.json')
turns={r['turn']:r for r in prior['aspire_selected_turns']}
wrappers={r['path']:r for r in prior['aspire_wrappers']}
seen=set()
for row in aspire:
    for k in METRICS:row[k]=int(row.get(k) or 0)
    p=load(row['source']);w=wrappers[row['source']]
    native_turns=[]
    for path in dict.fromkeys(p['native_responses']):
        native=load(path)
        assert not native['usage_unknown']
        native_turns.extend(a['turn'] for a in native['usage_accounting']['attempts'])
    assert set(native_turns)==set(w['native_turns'])
    ids=set(native_turns);assert not seen.intersection(ids);seen.update(ids)
    counts=Counter()
    for turn in ids:counts.update(turns[turn]['counts'])
    assert all(row[k]==counts.get(k,0) for k in METRICS)
    assert row['input_tokens']==p['usage']['input_tokens'] and row['output_tokens']==p['usage']['output_tokens'] and not p['usage_unknown']
assert seen==set(turns)
aspire_totals=[];aspire_roles=[]
for task in TASKS:
    rr=[r for r in aspire if r['task']==task];fix=[r for r in rr if r['phase']=='fix'];evo=[r for r in rr if r['phase']=='evo']
    for phase,role in sorted({(r['phase'],r['role']) for r in rr}):
        ss=[r for r in rr if r['phase']==phase and r['role']==role]
        aspire_roles.append(dict(task=task,phase=phase,role=role,stages=len(ss),**{k:sum(r[k] for r in ss) for k in METRICS}))
    aspire_totals.append(dict(task=task,fix_total=sum(r['total_tokens'] for r in fix),evo_actor=sum(r['total_tokens'] for r in evo if r['role']=='evo'),evo_coordinator=sum(r['total_tokens'] for r in evo if r['role']=='coordinator'),evo_total=sum(r['total_tokens'] for r in evo),full_total=sum(r['total_tokens'] for r in rr)))
assert sum(r['evo_total'] for r in aspire_totals)==111180716

role_comparison=[];task_comparison=[]
for task in TASKS:
    a=next(r for r in aspire_totals if r['task']==task)
    for role in ROLES:
        by={v:next(r for r in roles if r['version']==v and r['task']==task and r['role']==role) for v in ledgers}
        role_comparison.append(dict(task=task,role=role,**{v:by[v]['total_tokens'] for v in by},current_incomplete=by['current']['usage_incomplete'],known_change_vs_previous_pct=100*(by['current']['total_tokens']/by['previous']['total_tokens']-1),known_change_vs_older_pct=100*(by['current']['total_tokens']/by['older']['total_tokens']-1)))
    by={v:next(r for r in tasks if r['version']==v and r['task']==task) for v in ledgers}
    task_comparison.append(dict(task=task,**{v:by[v]['total_tokens'] for v in by},current_incomplete=by['current']['usage_incomplete'],aspire_evo=a['evo_total'],known_change_vs_previous_pct=100*(by['current']['total_tokens']/by['previous']['total_tokens']-1),known_change_vs_older_pct=100*(by['current']['total_tokens']/by['older']['total_tokens']-1),known_ratio_vs_aspire_evo=by['current']['total_tokens']/a['evo_total'],shared_fix=a['fix_total'],current_plus_shared_fix=by['current']['total_tokens']+a['fix_total'],aspire_fix_plus_evo=a['full_total']))
aggregate={v:{k:ledgers[v]['totals'].get(k,0) for k in METRICS} for v in ledgers};aggregate['aspire_evo_total']=sum(r['evo_total'] for r in aspire_totals);aggregate['shared_fix_total']=sum(r['fix_total'] for r in aspire_totals);aggregate['aspire_full_total']=sum(r['full_total'] for r in aspire_totals)
aggregate['known_change_vs_previous_pct']=100*(aggregate['current']['total_tokens']/aggregate['previous']['total_tokens']-1);aggregate['known_change_vs_older_pct']=100*(aggregate['current']['total_tokens']/aggregate['older']['total_tokens']-1);aggregate['known_ratio_vs_aspire_evo']=aggregate['current']['total_tokens']/aggregate['aspire_evo_total']

scope=[
 dict(item='versions',detail='current=2026-12-08 completed v9_api run; previous=2026-12-07 completed clean restart02; older=2026-12-02 completed 0724 run; interrupted launches excluded'),
 dict(item='token_measure',detail='Provider native token_usage_record, response_id deduplicated by existing scripts/reporting/codex_cost.py. total=input+output; input includes cache hit; reasoning is part of output.'),
 dict(item='known_lower_bounds',detail='Current has four usage_unknown stage wrappers: all three task outer_01/analysis and task11 outer_01/programs. Native shutdown says response_stream_disconnected; do not infer missing tokens or replace them with zero. Current totals and affected stages are known lower bounds.'),
 dict(item='ASPIRE_scope',detail='Main comparison is task-attributed Evo actor + Evo coordinator, including final_diagnosis and findings. Shared historical Fix generation is excluded from all main totals and listed separately; current_plus_shared_fix is an allocated view, not newly executed Ours Fix calls.'),
 dict(item='comparison_limits',detail='Different versions/search workloads. Current 81 stages; previous 76; older 128. Include consumed rejected stages. ASPIRE stages do not map one-to-one to Ours agents. These are descriptive usage comparisons, not controlled causal savings.'),
 dict(item='billing_limits',detail='Known native receipts only, not a provider invoice; no monetary pricing inferred. Cached input is included in total tokens, not treated as a free or full-price input category.'),
]
checks={'canonical_stage_task_totals_reconcile':True,'canonical_previous_matches_prior_report':aggregate['previous']['total_tokens']==259158061,'canonical_older_matches_prior_report':aggregate['older']['total_tokens']==587040845,'aspire_original_wrappers_native_turns_reconcile':True,'aspire_selected_stages':len(aspire),'current_stages':len([r for r in stages if r['version']=='current']),'partial_current_jobs':len(partial_jobs),'raw_experiments_modified':False,'new_model_or_gpu_runs':False}
result=dict(scope=scope,aggregate=aggregate,role_comparison=role_comparison,task_comparison=task_comparison,roles=roles,task_totals=tasks,aspire_totals=aspire_totals,aspire_roles=aspire_roles,partial_jobs=partial_jobs,checks=checks,sources={v:ledgers[v]['run'] for v in ledgers}|{'aspire':str(BASE/'aspire_single_skill24_deepseek_v4_1_flash_20261110_node1_4gpu_6workers_full')})
save('comparison.json',result)
for name,rows in [('ours_agent_stages.csv',stages),('ours_role_totals.csv',roles),('ours_task_totals.csv',tasks),('ours_outer_rounds.csv',rounds),('role_comparison.csv',role_comparison),('task_comparison.csv',task_comparison),('aspire_agent_stages.csv',aspire),('aspire_role_totals.csv',aspire_roles),('aspire_task_totals.csv',aspire_totals),('scope.csv',scope)]:csv_file(name,rows)

# A small standard OOXML workbook; no dependency installation is needed.
NS='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
ET.register_namespace('',NS)
def col(n):
    s=''
    while n:n,m=divmod(n-1,26);s=chr(65+m)+s
    return s
sheets=[('任务对比',task_comparison),('Agent对比',role_comparison),('逐Agent精确值',roles),('逐外轮',rounds),('全部阶段明细',stages),('ASPIRE任务',aspire_totals),('ASPIRE Agent',aspire_roles),('ASPIRE阶段',aspire),('口径与限制',scope)]
with zipfile.ZipFile(OUT/'三任务Token对比_20261208.xlsx','w',zipfile.ZIP_DEFLATED) as z:
    types=ET.Element('Types',xmlns='http://schemas.openxmlformats.org/package/2006/content-types');ET.SubElement(types,'Default',Extension='rels',ContentType='application/vnd.openxmlformats-package.relationships+xml');ET.SubElement(types,'Default',Extension='xml',ContentType='application/xml');ET.SubElement(types,'Override',PartName='/xl/workbook.xml',ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml')
    rel=ET.Element('Relationships',xmlns='http://schemas.openxmlformats.org/package/2006/relationships');ET.SubElement(rel,'Relationship',Id='rId1',Type='http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument',Target='xl/workbook.xml');z.writestr('_rels/.rels',ET.tostring(rel))
    book=ET.Element(f'{{{NS}}}workbook');ss=ET.SubElement(book,f'{{{NS}}}sheets');rels=ET.Element('Relationships',xmlns='http://schemas.openxmlformats.org/package/2006/relationships')
    for i,(name,rows) in enumerate(sheets,1):
        ET.SubElement(ss,f'{{{NS}}}sheet',name=name,sheetId=str(i),attrib={'{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id':f'rId{i}'});ET.SubElement(rels,'Relationship',Id=f'rId{i}',Type='http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet',Target=f'worksheets/sheet{i}.xml');ET.SubElement(types,'Override',PartName=f'/xl/worksheets/sheet{i}.xml',ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml')
        root=ET.Element(f'{{{NS}}}worksheet');views=ET.SubElement(root,f'{{{NS}}}sheetViews');view=ET.SubElement(views,f'{{{NS}}}sheetView',workbookViewId='0');ET.SubElement(view,f'{{{NS}}}pane',ySplit='1',topLeftCell='A2',activePane='bottomLeft',state='frozen');headers=list(dict.fromkeys(k for row in rows for k in row));columns=ET.SubElement(root,f'{{{NS}}}cols')
        for ci,h in enumerate(headers,1):
            width=min(70,max(14,len(h)+2,max((len(str(row.get(h,''))) for row in rows),default=0)+2))
            ET.SubElement(columns,f'{{{NS}}}col',min=str(ci),max=str(ci),width=str(width),customWidth='1')
        data=ET.SubElement(root,f'{{{NS}}}sheetData')
        for rn,values in enumerate([headers]+[[row.get(k,'') for k in headers] for row in rows],1):
            rr=ET.SubElement(data,f'{{{NS}}}row',r=str(rn))
            for cn,value in enumerate(values,1):
                cell=ET.SubElement(rr,f'{{{NS}}}c',r=f'{col(cn)}{rn}')
                if isinstance(value,bool):cell.set('t','b');ET.SubElement(cell,f'{{{NS}}}v').text=str(int(value))
                elif isinstance(value,(int,float)):ET.SubElement(cell,f'{{{NS}}}v').text=str(value)
                else:cell.set('t','inlineStr');ET.SubElement(ET.SubElement(cell,f'{{{NS}}}is'),f'{{{NS}}}t').text=str(value)
        ET.SubElement(root,f'{{{NS}}}autoFilter',ref=f'A1:{col(len(headers))}{len(rows)+1}');z.writestr(f'xl/worksheets/sheet{i}.xml',ET.tostring(root))
    z.writestr('xl/workbook.xml',ET.tostring(book));z.writestr('xl/_rels/workbook.xml.rels',ET.tostring(rels));z.writestr('[Content_Types].xml',ET.tostring(types))
with zipfile.ZipFile(OUT/'三任务Token对比_20261208.xlsx') as z:
    assert z.testzip() is None
    for name in z.namelist():ET.fromstring(z.read(name))
checks['xlsx_sheets']=len(sheets);checks['xlsx_zip_xml_readable']=True;save('validation.json',checks)
print('AGGREGATE',json.dumps(aggregate))
print('ROLES',json.dumps(role_comparison))
print('TASKS',json.dumps(task_comparison))
print('CHECKS',json.dumps(checks))
