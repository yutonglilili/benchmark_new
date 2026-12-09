"""Export the completed Dec 9 optimized campaign; requires the original local run.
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
RUN = Path('/data-training/lyt/outputs/ours_three_tasks_optimized_o5_i3_w4_20261209_171954')
OLD = PROJECT / 'Ours_Three_Task_Experiment_20261209'
OUT = PROJECT / 'Ours_Three_Task_Experiment_20261210'
LATEST = 'ours_20261209_optimized'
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


def main():
    OUT.mkdir(exist_ok=True)
    summary = load(RUN / 'monitoring/final_experiment_summary.json')
    usage = load(RUN / 'monitoring/codex_usage_final.json')
    round_counts = load(RUN / 'monitoring/round_tool_counts.json')
    save('results/summary.json', summary, str(RUN / 'monitoring/final_experiment_summary.json'))
    copy(RUN / 'execution/ours/benchmark_summary.json', 'results/benchmark_summary.json')
    tree(RUN / 'launch', 'configuration/launch', {'.json', '.yaml', '.log'})
    for rel in ('run.json', 'resolved.json', 'invocations.jsonl', 'ours/protocol.json', 'ours/state.json',
                'ours/library/batches/batch_01/merge.json'):
        copy(RUN / 'execution' / rel, 'configuration/execution/' + rel)
    for f in sorted((RUN / 'monitoring').iterdir()):
        if f.suffix in {'.json', '.jsonl'} and f.name not in {'baseline_progress.json', 'codex_usage_final.json', 'token_by_agent_stage.json', 'round_tool_counts.json'}:
            copy(f, 'evidence/' + ('gpu_samples.jsonl' if f.name == 'samples.jsonl' else f.name))
    copy(RUN / 'monitoring/round_tool_counts.json', 'results/round_tool_counts.json')
    for src, dst in (('codex_usage_final.json', 'native_usage_latest.json'), ('token_by_agent_stage.json', 'latest_token_by_agent_stage.json')):
        copy(RUN / 'monitoring' / src, 'tokens/' + dst)

    trials, rounds, scores, validation, inventory, latest_seeds, tool_rows = [], [], [], [], [], [], []
    for tid in TASKS:
        t = RUN / 'execution/ours/tasks' / tid
        freeze = load(t / 'freeze.json'); selection = load(t / 'final/selection.json'); selected = selection['winner']
        for rel in ('freeze.json', 'pool_start.json', 'pool_end.json', 'task_manifest.json', 'current_task_manifest.json',
                    'final/report.json', 'final/selection.json', 'final/validation/summary.json', 'final/heldout/summary.json'):
            copy(t / rel, f'results/tasks/{tid}/{rel}')
        sample_groups = set()
        stores = {'development': t / 'executions', 'validation': t / 'final/validation/executions_store/executions',
                  'heldout': t / 'final/heldout/executions_store/executions'}
        for phase, store in stores.items():
            for f in sorted(store.glob('*/attempts/*/native-response.json')):
                trial = load(f)['trial']; rec = load(f.parent / 'record.json')
                row = {'task': tid, 'phase': phase, 'seed': int(trial['instance_id']), 'program': rec['source_program_hash'],
                       'execution_id': rec['execution_id'], 'execution_key': rec['execution_key'],
                       'attempt_sequence': rec['attempt_sequence'], 'terminal_label': rec['terminal_label'],
                       'trusted_terminal': rec['trusted_terminal'], 'success': trial['task_completed'],
                       'execution_success': trial['execution_success'], 'progress': rec['progress'],
                       'execution_wall_seconds': trial['execution_wall_seconds'], 'worker_gpu_id': trial.get('worker_gpu_id'),
                       'started_at': trial['started_at'], 'finished_at': trial['finished_at'],
                       'source_manifest_sha256': trial['source_manifest_sha256'], 'source_native_response': str(f),
                       'source_summary': trial['summary_path']}
                trials.append(row)
                if phase == 'heldout':
                    latest_seeds.append({'method': LATEST, 'task': tid, 'seed': row['seed'], 'success': row['success'], 'program': row['program']})
                # One heldout success/failure per task, plus each known broken candidate.
                broken = (tid == 'task_11' and row['program'].startswith(('3fe1f74897fe', 'c3fa0fd73afa'))) or not row['execution_success']
                group = (phase, row['program']) if broken else (phase, row['success'])
                if (broken or phase == 'heldout') and group not in sample_groups:
                    sample_groups.add(group)
                    prefix = f'evidence/execution_samples/{tid}/{phase}_{row["program"][:12]}_seed_{row["seed"]}'
                    copy(f, prefix + '/native-response.json'); copy(f.parent / 'record.json', prefix + '/record.json')
                    for log in f.parent.glob('native/*/seed_*/attempts/*/runner.log'):
                        copy(log, prefix + '/runner.log')
        for c in load(t / 'final/validation/summary.json')['candidates']:
            validation.append({'task': tid, 'candidate_kind': 'Fix' if c['candidate'] == freeze['initial'] else 'evolution',
                               'program': c['candidate'], 'trial_count': c['trial_count'], 'success_count': c['success_count'],
                               'success_rate': c['success_rate'], 'selected': c['candidate'] == selected,
                               'selection_method': selection['selection_method']})
        copy(t / 'imported_fix/fix_code.py', f'programs/common_fix/{tid}.py')
        best = t / 'programs' / freeze['final']
        tree(best / 'workspace/outputs/package', f'programs/latest_best_evolution/{tid}/package', {'.py', '.json'})
        copy(best / 'registry.json', f'programs/latest_best_evolution/{tid}/registry.json')
        inventory.extend([{'version': LATEST, 'task': tid, 'kind': 'best_evolution', 'program': freeze['final'],
                           'selected_for_heldout': selected == freeze['final'], 'policy': f'programs/latest_best_evolution/{tid}/package/policy.py'},
                          {'version': LATEST, 'task': tid, 'kind': 'Fix', 'program': freeze['initial'],
                           'selected_for_heldout': selected == freeze['initial'], 'policy': f'programs/common_fix/{tid}.py'}])
        for outer in sorted(t.glob('outer_[0-9][0-9]')):
            number = int(outer.name[-2:]); w = load(outer / 'wave.json'); manifest = load(outer / 'deployment_manifest.json')
            order = manifest['program_order']; new_ids = {x['program_id'] for x in order}; grouped = defaultdict(list)
            for row in w['rows']: grouped[row['program_id']].append(row)
            for pid, rows in grouped.items():
                scores.append({'task': tid, 'outer': number, 'program': pid, 'new_candidate': pid in new_ids,
                               'trials_in_wave': len(rows), 'success_count': sum(x['task_outcome'] == 'success' for x in rows),
                               'mean_progress': sum(x['progress'] for x in rows)/len(rows), 'best_after': pid == w['best_after'],
                               'fresh_trials_in_wave': sum(x['program_id'] == pid for x in w['fresh'])})
            rc = next(x for x in round_counts[tid] if x['outer'] == outer.name)
            rounds.append({'task': tid, 'outer': number, 'new_program_count': len(order), 'wave_rows_including_cached': len(w['rows']),
                           'fresh_physical_trials': len(w['fresh']), 'best_program': w['best_after'],
                           'best_success_count': sum(x['task_outcome'] == 'success' for x in grouped[w['best_after']]),
                           'problem_count': len(rc['problems']), 'inner_rounds': sum(len(x['inner_rounds']) for x in rc['problems']),
                           'generated_tool_versions': rc['generated_versions'], 'A4_candidate_tools': rc['A4_candidate_tools'],
                           'A5_added_versions': rc['A5_added_versions'], 'A5_removed_versions': rc['A5_removed_versions'],
                           'A5_replacements': rc['A5_replacements'], 'recorded_total_tokens': rc['recorded_total_tokens']})
            for name in ('deployment_manifest.json', 'analysis_summary.json', 'outer_receipt.json', 'maintenance_receipt.json', 'C_t.json'):
                copy(outer / name, f'results/rounds/{tid}/{outer.name}/{name}')
            stage = t / 'stages' / outer.name
            tree(stage / 'analysis/sealed_submission', f'contracts/{tid}/{outer.name}/analysis', {'.py', '.json', '.jsonl', '.md'})
            tree(stage / 'maintenance/sealed_submission', f'contracts/{tid}/{outer.name}/maintenance', {'.py', '.json', '.md'})
            for problem in sorted((outer / 'problems').glob('p*')):
                for name in ('problem_state.json', 'handoff.json', 'search_exit.json'):
                    copy(problem / name, f'contracts/{tid}/{outer.name}/{problem.name}/{name}')
                for receipt in sorted(problem.glob('inner_*/receipt.json')):
                    data = load(receipt)
                    copy(receipt, f'contracts/{tid}/{outer.name}/{problem.name}/{receipt.parent.name}/receipt.json')
                    tree(stage / 'problems' / problem.name / receipt.parent.name / 'sealed_submission',
                         f'contracts/{tid}/{outer.name}/{problem.name}/{receipt.parent.name}/sealed_submission', {'.py', '.json', '.jsonl', '.md'})
                    for version in data['new_versions']:
                        tool_rows.append({'task': tid, 'outer': number, 'problem': problem.name, 'inner': int(receipt.parent.name[-2:]),
                                          'tool_version': version, 'ready_after_inner': data['ready'], 'source_receipt': str(receipt)})
            budgets = [stage / role / 'budget.json' for role in ('analysis', 'programs', 'maintenance')]
            budgets += list((stage / 'problems').glob('*/inner_*/budget.json'))
            for f in budgets:
                copy(f, f'contracts/{tid}/{outer.name}/stage_budgets/' + str(f.relative_to(stage)))
            for item in order:
                package = t / 'programs' / item['program_id'] / 'workspace/outputs/package'
                prefix = f'programs/latest_candidates/{tid}/{outer.name}/{item["name"]}'
                for f in sorted(package.rglob('*.py')):
                    if f.name not in {'runtime.py','validation.py','public_codec.py','ours_public_api.py','code.py'} and '__pycache__' not in f.parts:
                        copy(f, str(Path(prefix) / f.relative_to(package)))
                save(prefix + '/identity.json', {'task': tid, 'outer': number, **item,
                     'selected_for_heldout': item['program_id'] == selected}, str(outer / 'deployment_manifest.json'))
        for role in ('analysis','programs'):
            inputs = t / 'stages/outer_05' / role / 'workspace/inputs'
            for name in ('brief.md','task_packet.json','stage_context.json','reference_core.py'):
                if (inputs / name).is_file(): copy(inputs / name, f'analysis/actual_agent_inputs/{tid}/outer_05/{role}/{name}')
    origin = str(RUN / 'execution/ours/tasks')
    for name, rows in (('current_trials',trials),('current_rounds',rounds),('current_program_scores',scores),
                       ('current_validation_selection',validation),('generated_tool_versions',tool_rows)):
        csv_save('results/' + name + '.csv', rows, origin)
    save('programs/inventory.json', {'latest': inventory, 'candidate_identities':'latest_candidates/*/outer_*/program_*/identity.json',
                                   'historical_inventory':'history/previous_inventory.json'}, origin)
    copy(OLD / 'programs/inventory.json', 'programs/history/previous_inventory.json')
    old_inventory = load(OLD / 'programs/inventory.json')
    current_inventory = load(OUT / 'programs/inventory.json')
    history = []
    for row in old_inventory['latest']:
        row = dict(row)
        row['policy'] = row['policy'].replace('programs/latest_best_evolution/', 'programs/history/ours_20261208_latest/')
        history.append(row)
    for row in old_inventory['history']:
        row = dict(row)
        row['path'] = row['path'].replace('programs/history/', 'programs/history/older/')
        history.append(row)
    current_inventory['history'] = history
    save('programs/inventory.json', current_inventory, str(OLD / 'programs/inventory.json'))
    tree(OLD / 'programs/history', 'programs/history/older', {'.py','.json'})
    tree(OLD / 'programs/latest_best_evolution', 'programs/history/ours_20261208_latest', {'.py','.json'})
    historical_seeds = csv_read(OLD / 'results/heldout_per_seed_all_methods.csv')
    all_seeds = historical_seeds + latest_seeds
    csv_save('results/heldout_per_seed_all_methods.csv', all_seeds, [str(OLD / 'results/heldout_per_seed_all_methods.csv'), origin])
    groups = defaultdict(list)
    for row in all_seeds: groups[row['method'],row['task']].append(row)
    rates = [{'method':method,'task':tid,'success_count':sum(str(x['success'])=='True' for x in rows),
              'trial_count':len(rows),'success_rate':sum(str(x['success'])=='True' for x in rows)/len(rows)}
             for (method,tid),rows in groups.items()]
    csv_save('results/success_rate_comparison.csv', rates, 'results/heldout_per_seed_all_methods.csv')
    stages = csv_read(OLD / 'tokens/ours_agent_stages.csv')
    for row in stages:
        for k in COUNTS: row[k] = int(row[k])
        row['usage_incomplete'] = row['usage_incomplete']=='True'
    for key, entry in sorted(usage['stages'].items()):
        tid, stage = key.split('/',1);parts=stage.split('/');role={'analysis':'A12','programs':'A4','maintenance':'A5'}.get(parts[-1],'A3')
        incomplete=any(j['task']==tid and j['usage_status']=='partial' and j['workspace'].endswith('/stages/'+stage+'/workspace') for j in usage['jobs'])
        stages.append({'version':LATEST,'task':tid,'outer':int(parts[0][-2:]),'role':role,'stage':stage,
                       'problem':parts[2] if role=='A3' else '', 'inner':int(parts[-1][-2:]) if role=='A3' else '',
                       'usage_incomplete':incomplete,**{k:entry['counts'][k] for k in COUNTS}})
    csv_save('tokens/ours_agent_stages.csv', stages, [str(OLD / 'tokens/ours_agent_stages.csv'),str(RUN / 'monitoring/codex_usage_final.json')])
    def token_groups(keys):
        groups=defaultdict(list)
        for row in stages: groups[tuple(row[k] for k in keys)].append(row)
        return [{**dict(zip(keys,key)),**{k:sum(x[k] for x in rows) for k in COUNTS},'stages':len(rows),
                 'incomplete_stages':sum(x['usage_incomplete'] for x in rows),'usage_is_lower_bound':any(x['usage_incomplete'] for x in rows)}
                for key,rows in groups.items()]
    tt,rt,ot,vt=(token_groups(keys) for keys in (('version','task'),('version','task','role'),('version','task','outer'),('version',)))
    for name,rows in (('ours_task_totals',tt),('ours_role_totals',rt),('ours_outer_rounds',ot),('ours_version_totals',vt)):
        csv_save('tokens/'+name+'.csv',rows,'tokens/ours_agent_stages.csv')
    for name in ('aspire_agent_stages.csv','aspire_task_totals.csv'):
        copy(OLD/'tokens'/name,'tokens/'+name)
    aspire_tasks=csv_read(OUT/'tokens/aspire_task_totals.csv');task_compare=[]
    for tid in TASKS:
        ar=next(x for x in aspire_tasks if x['task']==tid)
        task_compare.append({'task':tid,**{x['version']:x['total_tokens'] for x in tt if x['task']==tid},
                             'aspire_evo':int(ar['evo_total']),'shared_historical_fix':int(ar['fix_total']),
                             'latest_usage_is_lower_bound':tid=='task_11'})
    csv_save('tokens/task_comparison.csv',task_compare,['tokens/ours_task_totals.csv','tokens/aspire_task_totals.csv'])
    tree(OLD/'tokens/history','tokens/history',{'.json'})
    copy(OLD/'tokens/native_usage_latest.json','tokens/history/native_usage_20261208_latest.json')
    scope=[{'item':'latest','detail':LATEST+': Dec 9 17:19 to Dec 10 01:30 CST; source 8434fd0a; 60 finished agent jobs.'},
           {'item':'partial','detail':'task_11 outer_03/problems/p01/inner_01 has partial usage; totals are lower bounds.'},
           {'item':'accounting','detail':'Unique native provider responses; total=input+output. Cached input is included; reasoning is part of output.'},
           {'item':'comparison','detail':'Ours excludes imported historical Fix generation. ASPIRE Evo includes actor and attributed coordinator. Historical values retained without rerun.'},
           {'item':'limitations','detail':'Different actual rounds, program counts, source/scoring revisions and one run per version; descriptive comparisons, not causal ablations.'}]
    csv_save('tokens/scope.csv',scope,'Original run receipts and historical archive')
    workbook('tokens/三任务Token对比_20261210.xlsx',[('任务对比',task_compare),('版本汇总',vt),('逐Agent',rt),('逐外轮',ot),
             ('全部阶段',stages),('问题与工具',rounds),('ASPIRE任务',aspire_tasks),('成功率',rates),('验证选择',validation),('口径',scope)])
    tree(PROJECT/'policies/ours/tool_pool/prompts','contracts/prompts',{'.md'})
    tree(PROJECT/'policies/ours/tool_pool','method/source/policies/ours/tool_pool',{'.py','.md'})
    for rel in ('policies/ours/campaign.py','robolab/core/capabilities/lift2.py','robolab/tasks/single_skill_tasks/joint_opening.py',
                'robolab/tasks/single_skill_tasks/common.py','robolab/tasks/single_skill_tasks/task_11_open_drawerB1.py',
                'robolab/tasks/single_skill_tasks/task_12_open_doorB1.py','robolab/tasks/single_skill_tasks/task_15_cup_opened_cabinet.py'):
        copy(PROJECT/rel,'contracts/runtime_and_scoring/'+rel)
    for f in sorted(PROJECT.glob('Ours_*2026120[789].md')): copy(f,'method/'+f.name)
    copy(PROJECT/'Ours_20261209_Codex_Optimization_Spec.md','method/Ours_20261209_Codex_Optimization_Spec.md')
    copy(PROJECT/'OURS_IMPLEMENTATION_PLAN_new.md','method/OURS_IMPLEMENTATION_PLAN_new.md')
    tree(PROJECT/'docs/validation/codex_optimization_20261209','method/implementation_checks/codex_optimization_20261209',{'.md','.json','.log'})
    copy(Path(__file__).resolve(),'tools/export_archive_from_original_runs.py')
    save('SOURCES.json',{'latest_run':str(RUN),'historical_archive':str(OLD),'archive_date':'2026-12-10',
                        'source_commit':'8434fd0a','files':sources},'Original run and archived historical records')
    print(json.dumps({'archive':str(OUT),'trials':len(trials),'rounds':len(rounds),'new_programs':sum(x['new_program_count'] for x in rounds),
                      'tools':len(tool_rows),'stage_rows':len(stages),'heldout_all_versions':len(all_seeds)},ensure_ascii=False))

if __name__ == '__main__':
    main()
