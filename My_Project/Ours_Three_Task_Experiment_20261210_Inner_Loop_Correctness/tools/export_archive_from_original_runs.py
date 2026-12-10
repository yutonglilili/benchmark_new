"""Export the completed Dec 10 inner-loop correctness campaign; requires the original local run.
For portable recomputation use tools/recompute_tables.py inside the archive.
"""
import csv
import json
import shutil
from collections import Counter, defaultdict
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile

PROJECT = Path('/home/lyt/benchmark_new/My_Project')
RUN = Path('/data-training/lyt/outputs/ours_three_tasks_inner_correctness_o5_i3_w4_r2_20261210_042830')
OLD = PROJECT / 'Ours_Three_Task_Experiment_20261210'
OUT = PROJECT / 'Ours_Three_Task_Experiment_20261210_Inner_Loop_Correctness'
LATEST = 'ours_20261210_inner_correctness'
TASKS = ('task_11', 'task_12', 'task_15')
COUNTS = ('input_tokens', 'output_tokens', 'total_tokens', 'responses', 'cache_hit_input_tokens',
          'cache_miss_input_tokens', 'reasoning_output_tokens', 'other_output_tokens')
sources = {}

def load(p):
    return json.loads(Path(p).read_text())

def csv_read(p):
    with Path(p).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))

def save(rel, data, origin):
    p = OUT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    sources[rel] = {'derived_from': origin}

def csv_save(rel, rows, origin):
    p = OUT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        w.writeheader()
        w.writerows(rows)
    sources[rel] = {'derived_from': origin, 'rows': len(rows)}

def copy(src, rel):
    src = Path(src)
    if src.stat().st_size >= 100_000_000:
        raise ValueError(f'File exceeds archive size limit: {src}')
    p = OUT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, p)
    sources[rel] = {'copied_from': str(src)}

def tree(src, rel, suffixes):
    for f in sorted(Path(src).rglob('*')):
        if f.is_file() and f.suffix in suffixes and '__pycache__' not in f.parts:
            copy(f, str(Path(rel) / f.relative_to(src)))

def workbook(relative, sheets):
    ns = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    relns = 'http://schemas.openxmlformats.org/package/2006/relationships'
    officens = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    ET.register_namespace('', ns)

    def column(n):
        s = ''
        while n:
            n, m = divmod(n - 1, 26)
            s = chr(65 + m) + s
        return s

    with zipfile.ZipFile(OUT / relative, 'w', zipfile.ZIP_DEFLATED) as z:
        types = ET.Element('Types', xmlns='http://schemas.openxmlformats.org/package/2006/content-types')
        ET.SubElement(types, 'Default', Extension='rels', ContentType='application/vnd.openxmlformats-package.relationships+xml')
        ET.SubElement(types, 'Default', Extension='xml', ContentType='application/xml')
        ET.SubElement(types, 'Override', PartName='/xl/workbook.xml', ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml')
        rootrels = ET.Element('Relationships', xmlns=relns)
        ET.SubElement(rootrels, 'Relationship', Id='rId1', Type=officens + '/officeDocument', Target='xl/workbook.xml')
        z.writestr('_rels/.rels', ET.tostring(rootrels))
        book = ET.Element(f'{{{ns}}}workbook')
        sheetlist = ET.SubElement(book, f'{{{ns}}}sheets')
        relationships = ET.Element('Relationships', xmlns=relns)
        for i, (name, rows) in enumerate(sheets, 1):
            ET.SubElement(sheetlist, f'{{{ns}}}sheet', name=name, sheetId=str(i), attrib={f'{{{officens}}}id': f'rId{i}'})
            ET.SubElement(relationships, 'Relationship', Id=f'rId{i}', Type=officens + '/worksheet', Target=f'worksheets/sheet{i}.xml')
            ET.SubElement(types, 'Override', PartName=f'/xl/worksheets/sheet{i}.xml', ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml')
            root = ET.Element(f'{{{ns}}}worksheet')
            views = ET.SubElement(root, f'{{{ns}}}sheetViews')
            view = ET.SubElement(views, f'{{{ns}}}sheetView', workbookViewId='0')
            ET.SubElement(view, f'{{{ns}}}pane', ySplit='1', topLeftCell='A2', activePane='bottomLeft', state='frozen')
            headers = list(dict.fromkeys(k for row in rows for k in row))
            cols = ET.SubElement(root, f'{{{ns}}}cols')
            for ci, h in enumerate(headers, 1):
                ET.SubElement(cols, f'{{{ns}}}col', min=str(ci), max=str(ci), width=str(min(65, max(14, len(h) + 2))), customWidth='1')
            data = ET.SubElement(root, f'{{{ns}}}sheetData')
            for rn, values in enumerate([headers] + [[row.get(h, '') for h in headers] for row in rows], 1):
                rr = ET.SubElement(data, f'{{{ns}}}row', r=str(rn))
                for cn, value in enumerate(values, 1):
                    cell = ET.SubElement(rr, f'{{{ns}}}c', r=f'{column(cn)}{rn}')
                    if isinstance(value, bool):
                        cell.set('t', 'b')
                        ET.SubElement(cell, f'{{{ns}}}v').text = str(int(value))
                    elif isinstance(value, (int, float)):
                        ET.SubElement(cell, f'{{{ns}}}v').text = str(value)
                    else:
                        cell.set('t', 'inlineStr')
                        ET.SubElement(ET.SubElement(cell, f'{{{ns}}}is'), f'{{{ns}}}t').text = str(value)
            ET.SubElement(root, f'{{{ns}}}autoFilter', ref=f'A1:{column(len(headers))}{len(rows) + 1}')
            z.writestr(f'xl/worksheets/sheet{i}.xml', ET.tostring(root))
        z.writestr('xl/workbook.xml', ET.tostring(book))
        z.writestr('xl/_rels/workbook.xml.rels', ET.tostring(relationships))
        z.writestr('[Content_Types].xml', ET.tostring(types))
    sources[relative] = {'derived_from': 'Included CSVs; values are stored without formulas', 'sheets': [name for name, _ in sheets]}


PREDECESSOR = Path('/data-training/lyt/outputs/ours_three_tasks_inner_correctness_o5_i3_w4_20261210_031931')


def stage_rows(usage, version):
    rows=[]
    for key, entry in sorted(usage['stages'].items()):
        tid, stage=key.split('/',1);parts=stage.split('/')
        role={'analysis':'A12','programs':'A4','maintenance':'A5'}.get(parts[-1],'A3')
        jobs=[j for j in usage['jobs'] if j['task']==tid and j['workspace'].endswith('/stages/'+stage+'/workspace')]
        rows.append(dict(version=version,task=tid,outer=int(parts[0][-2:]),role=role,stage=stage,
            problem=parts[2] if role=='A3' else '',inner=int(parts[-1][-2:]) if role=='A3' else '',
            usage_incomplete=any(j['usage_status']!='reported' for j in jobs),
            **{k:entry['counts'][k] for k in COUNTS}))
    return rows


def token_groups(stages, keys):
    groups=defaultdict(list)
    for row in stages:groups[tuple(row[k] for k in keys)].append(row)
    return [{**dict(zip(keys,key)),**{k:sum(x[k] for x in group) for k in COUNTS},'stages':len(group),
        'incomplete_stages':sum(x['usage_incomplete'] for x in group),
        'usage_is_lower_bound':any(x['usage_incomplete'] for x in group)} for key,group in groups.items()]


def main():
    summary=load(RUN/'monitoring/final_experiment_summary.json');usage=load(RUN/'monitoring/codex_usage_final.json')
    save('results/summary.json',summary,str(RUN/'monitoring/final_experiment_summary.json'))
    copy(RUN/'execution/ours/benchmark_summary.json','results/benchmark_summary.json')
    tree(RUN/'launch','configuration/launch',{'.json','.yaml','.log','.txt','.patch','.md','.py','.csv'})
    for name in ('run.json','resolved.json','invocations.jsonl','ours/protocol.json','ours/state.json',
                 'ours/library/batches/batch_01/start.json','ours/library/batches/batch_01/merge.json',
                 'ours/library/batches/batch_01/conflicts.json'):
        copy(RUN/'execution'/name,'configuration/execution/'+name)
    for f in sorted((RUN/'monitoring').iterdir()):
        if f.suffix in {'.json','.jsonl'} and f.name not in {'codex_usage_final.json','token_by_agent_stage.json'}:
            copy(f,'evidence/'+('gpu_samples.jsonl' if f.name=='samples.jsonl' else f.name))
    copy(RUN/'monitoring/codex_usage_final.json','tokens/native_usage_latest.json')
    copy(RUN/'monitoring/token_by_agent_stage.json','tokens/latest_token_by_agent_stage.json')
    for name in ('resume_cancellation_diagnosis.json','final_interrupted_summary.json','contact_graspnet_timeout_observation.json'):
        copy(PREDECESSOR/'monitoring'/name,'evidence/interrupted_attempt/'+name)
    copy(PREDECESSOR/'launch/benchmark.yaml','configuration/interrupted_attempt/benchmark.yaml')
    copy(PREDECESSOR/'monitoring/codex_usage_interrupted.json','tokens/interrupted_attempt/native_usage.json')
    interrupted=stage_rows(load(PREDECESSOR/'monitoring/codex_usage_interrupted.json'),'interrupted_predecessor_not_final')
    csv_save('tokens/interrupted_attempt/agent_stages.csv',interrupted,str(PREDECESSOR/'monitoring/codex_usage_interrupted.json'))

    trials=[];rounds=[];scores=[];validation=[];inventory=[];latest_seeds=[];tool_rows=[];adoption=[];context_examples=[]
    for tid in TASKS:
        t=RUN/'execution/ours/tasks'/tid;freeze=load(t/'freeze.json');selection=load(t/'final/selection.json');selected=selection['winner']
        for name in ('freeze.json','pool_start.json','pool_end.json','task_manifest.json','current_task_manifest.json',
                     'final/report.json','final/selection.json','final/validation/summary.json','final/heldout/summary.json'):
            copy(t/name,f'results/tasks/{tid}/{name}')
        versions=set(summary['tasks'][tid]['accepted_A3_versions']);sample_groups=set();physical=Counter()
        for phase,store in [('development',t),('validation',t/'final/validation/executions_store'),('heldout',t/'final/heldout/executions_store')]:
            for f in sorted(store.glob('executions/*/attempts/*/native-response.json')):
                native=load(f);v=native['trial'];rec=load(f.parent/'record.json');pid=rec['source_program_hash']
                row=dict(task=tid,phase=phase,seed=v['instance_id'],program=pid,execution_id=rec['execution_id'],
                    execution_key=rec['execution_key'],attempt_sequence=rec['attempt_sequence'],terminal_label=rec['terminal_label'],
                    trusted_terminal=rec['trusted_terminal'],success=v['task_completed'],execution_success=v['execution_success'],
                    progress=rec['progress'],execution_wall_seconds=v['execution_wall_seconds'],worker_gpu_id=v['worker_gpu_id'],
                    started_at=v['started_at'],finished_at=v['finished_at'],source_manifest_sha256=v['source_manifest_sha256'],
                    source_native_response=str(f),source_summary=v['summary_path'])
                trials.append(row)
                if phase=='development':physical[pid]+=1
                if phase=='heldout':latest_seeds.append(dict(method=LATEST,task=tid,seed=row['seed'],success=row['success'],program=pid))
                broken=not row['execution_success'];group=(phase,pid,row['seed']) if broken else (phase,row['success'])
                if (broken or phase=='heldout') and group not in sample_groups:
                    sample_groups.add(group);prefix=f'evidence/execution_samples/{tid}/{phase}_{pid[:12]}_seed_{row["seed"]}'
                    for name in ('native-response.json','record.json'):copy(f.parent/name,prefix+'/'+name)
                    for log in f.parent.glob('native/*/seed_*/attempts/*/runner.log'):copy(log,prefix+'/runner.log')
                if pid==selected:
                    calls=load(f.parent/'monitor.json')['calls'];generated=[c for c in calls if c['version'] in versions]
                    adoption.append(dict(task=tid,phase=phase,program=pid,seed=row['seed'],success=row['success'],
                        new_tool_calls=len(generated),returned_new_tool_calls=sum(c['status']=='returned' for c in generated)))
                    if generated and not any(x['task']==tid and x['phase']==phase for x in context_examples):
                        c=generated[0];ctx=c['context'];context_examples.append(dict(task=tid,phase=phase,seed=row['seed'],
                            version=c['version'],status=c['status'],context_keys=sorted(ctx),
                            public_binding_context_keys={k:sorted(b['context']) if b['context'] is not None else None for k,b in ctx.get('public_bindings',{}).items()},
                            host_transport_fields_present=sorted(set(ctx)&{'input_frame','capture_stamp','_reference_entity'}),
                            private_fact_index=load(f.parent/'trace.json').get('private_fact_index'),source_monitor=str(f.parent/'monitor.json')))
        for c in load(t/'final/validation/summary.json')['candidates']:
            validation.append(dict(task=tid,candidate_kind='Fix' if c['candidate']==freeze['initial'] else 'evolution',
                program=c['candidate'],trial_count=c['trial_count'],success_count=c['success_count'],success_rate=c['success_rate'],
                selected=c['candidate']==selected,selection_method=selection['selection_method']))
        copy(t/'imported_fix/fix_code.py',f'programs/common_fix/{tid}.py')
        for kind,pid in [('latest_best_evolution',freeze['final']),('initial_fix_packages',freeze['initial'])]:
            program=t/'programs'/pid;tree(program/'workspace/outputs/package',f'programs/{kind}/{tid}/package',{'.py','.json'})
            for name in ('registry.json','bundle.json'):copy(program/name,f'programs/{kind}/{tid}/'+name)
            entry='code.py' if kind=='initial_fix_packages' else 'policy.py'
            inventory.append(dict(version=LATEST,task=tid,kind=kind,program=pid,selected_for_heldout=pid==selected,
                policy=f'programs/{kind}/{tid}/package/{entry}'))
        seen={freeze['initial']}
        for outer in sorted(t.glob('outer_[0-9][0-9]')):
            number=int(outer.name[-2:]);wave=load(outer/'wave.json');manifest=load(outer/'deployment_manifest.json')
            order=manifest['program_order'];submitted={x['program_id'] for x in order};new_ids=submitted-seen;seen.update(submitted)
            grouped=defaultdict(list)
            for row in wave['rows']:grouped[row['program_id']].append(row)
            for pid,rs in grouped.items():
                scores.append(dict(task=tid,outer=number,program=pid,submitted_by_A4=pid in submitted,
                    first_introduced_this_outer=pid in new_ids,trials_in_wave=len(rs),success_count=sum(x['task_outcome']=='success' for x in rs),
                    mean_progress=sum(x['progress'] for x in rs)/len(rs),best_after=pid==wave['best_after'],
                    fresh_rows_in_wave=sum(x['program_id']==pid for x in wave['fresh'])))
            detail=next(x for x in summary['tasks'][tid]['outer_rounds'] if x['outer']==number)
            maintenance=load(outer/'maintenance_receipt.json');delta=maintenance['delta']
            rounds.append(dict(task=tid,outer=number,A4_submitted_programs=len(order),new_program_count=len(new_ids),
                wave_rows_including_cached=len(wave['rows']),wave_fresh_rows=len(wave['fresh']),fresh_physical_trials=sum(physical[v] for v in new_ids),
                best_program=wave['best_after'],best_success_count=detail['development_best_success'],problem_count=detail['question_count'],
                inner_rounds=sum(x['inner_used'] for x in detail['problems']),generated_tool_versions=sum(x['accepted_candidate_versions'] for x in detail['problems']),
                A4_candidate_tools=len(load(outer/'C_t.json')),A5_added_versions=len(delta['add']),A5_removed_versions=len(delta['remove']),
                A5_replacements=len(delta['replace']),recorded_total_tokens=sum(v['counts']['total_tokens'] for k,v in usage['stages'].items() if k.startswith(tid+'/'+outer.name+'/'))))
            for name in ('deployment_manifest.json','analysis_summary.json','outer_receipt.json','maintenance_receipt.json','C_t.json'):
                copy(outer/name,f'results/rounds/{tid}/{outer.name}/{name}')
            stage=t/'stages'/outer.name
            for role in ('analysis','maintenance'):tree(stage/role/'sealed_submission',f'contracts/{tid}/{outer.name}/{role}',{'.py','.json','.jsonl','.md'})
            for problem in sorted((outer/'problems').glob('p*')):
                for name in ('problem_state.json','handoff.json','search_exit.json'):copy(problem/name,f'contracts/{tid}/{outer.name}/{problem.name}/{name}')
                for f in sorted(problem.glob('inner_*/receipt.json')):
                    data=load(f);prefix=f'contracts/{tid}/{outer.name}/{problem.name}/{f.parent.name}'
                    copy(f,prefix+'/receipt.json');tree(stage/'problems'/problem.name/f.parent.name/'sealed_submission',prefix+'/sealed_submission',{'.py','.json','.jsonl','.md'})
                    for version in data['new_versions']:tool_rows.append(dict(task=tid,outer=number,problem=problem.name,inner=int(f.parent.name[-2:]),
                        tool_version=version,ready_after_inner=data['ready'],source_receipt=str(f)))
            for f in sorted(stage.glob('**/budget.json')):copy(f,f'contracts/{tid}/{outer.name}/stage_budgets/'+str(f.relative_to(stage)))
            for item in order:
                package=t/'programs'/item['program_id']/'workspace/outputs/package';prefix=f'programs/latest_candidates/{tid}/{outer.name}/{item["name"]}'
                for f in sorted(package.rglob('*.py')):
                    if f.name not in {'runtime.py','validation.py','public_codec.py','ours_public_api.py','code.py'} and '__pycache__' not in f.parts:copy(f,str(Path(prefix)/f.relative_to(package)))
                save(prefix+'/identity.json',dict(task=tid,outer=number,**item,first_introduced_this_outer=item['program_id'] in new_ids,selected_for_heldout=item['program_id']==selected),str(outer/'deployment_manifest.json'))
        for role in ('analysis','programs'):
            inputs=t/'stages/outer_05'/role/'workspace/inputs'
            for name in ('brief.md','task_packet.json','stage_context.json','reference_core.py'):
                if (inputs/name).is_file():copy(inputs/name,f'analysis/actual_agent_inputs/{tid}/outer_05/{role}/{name}')
    origin=str(RUN/'execution/ours/tasks')
    for name,rs in [('current_trials',trials),('current_rounds',rounds),('current_program_scores',scores),('current_validation_selection',validation),('generated_tool_versions',tool_rows)]:csv_save('results/'+name+'.csv',rs,origin)
    csv_save('analysis/selected_program_tool_usage.csv',adoption,origin)
    save('analysis/public_context_examples.json',context_examples,origin)
    copy(RUN/'monitoring/model_behavior_review.json','analysis/findings.json')
    copy(RUN/'monitoring/model_behavior_review.json','analysis/generated_tool_execution_usage.json')
    copy(OLD/'programs/inventory.json','programs/history/previous_inventory.json')
    tree(OLD/'programs/history','programs/history/older',{'.py','.json'})
    tree(OLD/'programs/latest_best_evolution','programs/history/ours_20261209_optimized',{'.py','.json'})
    tree(OLD/'programs/common_fix','programs/history/previous_common_fix',{'.py'})
    old_inventory=load(OLD/'programs/inventory.json');history=[]
    for x in old_inventory['latest']:
        y=dict(x);y['policy']=y['policy'].replace('programs/latest_best_evolution/','programs/history/ours_20261209_optimized/').replace('programs/common_fix/','programs/history/previous_common_fix/');history.append(y)
    for x in old_inventory['history']:
        y=dict(x)
        for key in ('policy','path'):
            if key in y:y[key]=y[key].replace('programs/history/','programs/history/older/').replace('programs/common_fix/','programs/history/previous_common_fix/')
        history.append(y)
    save('programs/inventory.json',dict(latest=inventory,history=history,candidate_identities='latest_candidates/*/outer_*/program_*/identity.json'),[origin,str(OLD/'programs/inventory.json')])
    all_seeds=csv_read(OLD/'results/heldout_per_seed_all_methods.csv')+latest_seeds
    csv_save('results/heldout_per_seed_all_methods.csv',all_seeds,[str(OLD/'results/heldout_per_seed_all_methods.csv'),origin])
    groups=defaultdict(list)
    for row in all_seeds:groups[row['method'],row['task']].append(row)
    rates=[dict(method=method,task=tid,success_count=sum(str(x['success'])=='True' for x in rs),trial_count=len(rs),success_rate=sum(str(x['success'])=='True' for x in rs)/len(rs)) for (method,tid),rs in groups.items()]
    csv_save('results/success_rate_comparison.csv',rates,'results/heldout_per_seed_all_methods.csv')
    stages=csv_read(OLD/'tokens/ours_agent_stages.csv')
    for row in stages:
        for k in COUNTS:row[k]=int(row[k])
        row['usage_incomplete']=row['usage_incomplete']=='True'
    stages+=stage_rows(usage,LATEST);csv_save('tokens/ours_agent_stages.csv',stages,[str(OLD/'tokens/ours_agent_stages.csv'),str(RUN/'monitoring/codex_usage_final.json')])
    tt,rt,ot,vt=[token_groups(stages,k) for k in [('version','task'),('version','task','role'),('version','task','outer'),('version',)]]
    for name,rs in [('ours_task_totals',tt),('ours_role_totals',rt),('ours_outer_rounds',ot),('ours_version_totals',vt)]:csv_save('tokens/'+name+'.csv',rs,'tokens/ours_agent_stages.csv')
    for name in ('aspire_agent_stages.csv','aspire_task_totals.csv'):copy(OLD/'tokens'/name,'tokens/'+name)
    aspire=csv_read(OUT/'tokens/aspire_task_totals.csv');comparison=[]
    for tid in TASKS:
        a=next(x for x in aspire if x['task']==tid);comparison.append(dict(task=tid,**{x['version']:x['total_tokens'] for x in tt if x['task']==tid},aspire_evo=int(a['evo_total']),shared_historical_fix=int(a['fix_total']),latest_usage_is_lower_bound=False))
    csv_save('tokens/task_comparison.csv',comparison,['tokens/ours_task_totals.csv','tokens/aspire_task_totals.csv'])
    tree(OLD/'tokens/history','tokens/history',{'.json'});copy(OLD/'tokens/native_usage_latest.json','tokens/history/native_usage_20261209_optimized.json')
    scope=[dict(item='latest',detail=LATEST+': R2 only, 47 completed stages, all native usage reported.'),dict(item='interrupted',detail='Predecessor known usage 39,716,163 is separate, has one nonterminal wrapper, and is not a completed evaluation method.'),
        dict(item='accounting',detail='Total=input+output; cache hit is within input, reasoning within output. No perception service usage or model price estimate.'),dict(item='comparison',detail='Ours excludes imported historical Fix generation; ASPIRE Evo includes actor and attributed coordinator. Historical trials are not rerun or rejudged.'),
        dict(item='limitations',detail='Different actual question/inner counts, policies, criteria and one run per version; descriptive comparison, not causal ablation.')]
    csv_save('tokens/scope.csv',scope,'Native receipts and experiment lineage')
    workbook('tokens/三任务Token对比_20261210_Inner_Loop_Correctness.xlsx',[('任务对比',comparison),('版本汇总',vt),('逐Agent',rt),('逐外轮',ot),('全部阶段',stages),('问题与工具',rounds),('ASPIRE任务',aspire),('成功率',rates),('验证选择',validation),('中断尝试',interrupted),('口径',scope)])
    tree(PROJECT/'policies/ours/tool_pool/prompts','contracts/prompts',{'.md'});tree(PROJECT/'policies/ours/tool_pool','method/source/policies/ours/tool_pool',{'.py','.md'})
    for rel in ('policies/ours/campaign.py','robolab/core/capabilities/lift2.py','robolab/tasks/single_skill_tasks/joint_opening.py','robolab/tasks/single_skill_tasks/common.py','robolab/tasks/single_skill_tasks/task_11_open_drawerB1.py','robolab/tasks/single_skill_tasks/task_12_open_doorB1.py','robolab/tasks/single_skill_tasks/task_15_cup_opened_cabinet.py'):copy(PROJECT/rel,'contracts/runtime_and_scoring/'+rel)
    for name in ('Ours_Inner_Loop_Correctness_Codex_Spec_20261210.md','OURS_IMPLEMENTATION_PLAN_new.md','Ours_20261209_Codex_Optimization_Spec.md'):copy(PROJECT/name,'method/'+name)
    tree(PROJECT/'docs/validation/inner_loop_correctness_20261210','method/implementation_checks/inner_loop_correctness_20261210',{'.md','.json','.log','.csv'})
    tree(PROJECT/'scripts/ours/tests','method/source/scripts/ours/tests',{'.py'})
    copy(PROJECT/'scripts/reporting/codex_cost.py','method/source/scripts/reporting/codex_cost.py')
    sources['tools/export_archive_from_original_runs.py']={'derived_from':str(OLD/'tools/export_archive_from_original_runs.py'),'purpose':'Original-source export; portable reader is recompute_tables.py'}
    save('SOURCES.json',dict(latest_run=str(RUN),historical_archive=str(OLD),interrupted_predecessor=str(PREDECESSOR),archive_date='2026-12-10',source_base_head='6671de28a8e957e51392ab20769076b54d7c4d57',working_tree='configuration/launch/working_tree.patch',source_note='Base HEAD plus launch patch and new regression source; runtime source snapshot copied after confirmed unchanged production tree.',files=sources),'Original run and previous archived records')
    print(json.dumps(dict(archive=str(OUT),trials=len(trials),outer_rounds=len(rounds),submitted_programs=sum(x['A4_submitted_programs'] for x in rounds),new_programs=sum(x['new_program_count'] for x in rounds),tools=len(tool_rows),stage_rows=len(stages),heldout_all_versions=len(all_seeds)),ensure_ascii=False))


if __name__=='__main__':main()
