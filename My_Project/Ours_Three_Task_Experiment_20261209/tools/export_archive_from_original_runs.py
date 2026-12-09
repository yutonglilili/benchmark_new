"""Export the completed Dec 8 evening run. Reads original runs; writes a new archive.

This extraction script needs the original local paths. For portable, read-only
recomputation use the archive's tools/recompute_tables.py instead.
"""

import csv
import json
import re
import shutil
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

PROJECT = Path('/home/lyt/benchmark_new/My_Project')
RUN = Path('/data-training/lyt/outputs/ours_three_tasks_latest_o5_i3_w4_20261208_194623')
DIAG = Path('/data-training/lyt/outputs/ours_latest_comparison_diagnosis_20261209')
OLD = PROJECT / 'Ours_Three_Task_Experiment_20261208'
OUT = PROJECT / 'Ours_Three_Task_Experiment_20261209'
LATEST = 'ours_20261208_latest'
TASKS = ('task_11', 'task_12', 'task_15')
COUNTS = ('input_tokens', 'output_tokens', 'total_tokens', 'responses',
          'cache_hit_input_tokens', 'cache_miss_input_tokens',
          'reasoning_output_tokens', 'other_output_tokens')
RENAME = {'current': 'ours_20261208_early', 'previous': 'ours_20261207',
          'older': 'ours_20261202', 'ours_20261208': 'ours_20261208_early'}
sources = {}


def load(path):
    return json.loads(Path(path).read_text())


def csv_read(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def save(relative, value, origin):
    path = OUT / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    sources[relative] = {'derived_from': origin}


def csv_save(relative, rows, origin):
    path = OUT / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    headers = list(dict.fromkeys(k for row in rows for k in row))
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)
    sources[relative] = {'derived_from': origin, 'rows': len(rows)}


def copy(src, relative):
    src = Path(src)
    dest = OUT / relative
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)
    sources[relative] = {'copied_from': str(src)}


def copy_tree(src, relative, suffixes):
    for path in sorted(Path(src).rglob('*')):
        if path.is_file() and path.suffix in suffixes and '__pycache__' not in path.parts:
            copy(path, str(Path(relative) / path.relative_to(src)))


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
    copy(RUN / 'results_summary.json', 'results/summary.json')
    copy_tree(RUN / 'launch', 'configuration/launch', {'.json', '.yaml', '.log'})
    for rel in ('run.json', 'resolved.json', 'source-repair-resumes.jsonl', 'ours/protocol.json', 'ours/state.json'):
        copy(RUN / 'execution' / rel, 'configuration/execution/' + rel)

    monitoring_names = (
        'final_audit.json', 'development_protocol_audit.json', 'completed_outer_waves.json',
        'completed_analysis_stages.json', 'interrupted_retry_audit.json',
        'first_outer_all_tasks_native_parallelism.json', 'launch_parallelism.json',
        'two_gpu_worker_allocation.json', 'gpu_migration.json', 'resource_events.jsonl',
        'problem_parallelism_cpu.json', 'baseline_summary.json', 'task11_completion_audit.json',
        'task11_failure_summaries.json', 'task12_completion_audit.json',
        'task12_validation_audit.json', 'task12_validation_failure_samples.json',
        'task15_validation_audit.json', 'task15_long_finalization.json', 'latest.json')
    for name in monitoring_names:
        copy(RUN / 'monitoring' / name, 'evidence/' + name)
    copy(RUN / 'monitoring/samples.jsonl', 'evidence/gpu_samples.jsonl')
    for path in sorted(DIAG.iterdir()):
        if path.suffix in {'.csv', '.json'}:
            copy(path, 'analysis/' + path.name)
    copy(DIAG / 'analyze.py', 'tools/extract_diagnosis_from_original_runs.py')
    copy(Path(__file__).resolve(), 'tools/export_archive_from_original_runs.py')

    trials, rounds, scores, validation, inventory, seed_rows = [], [], [], [], [], []
    for task in TASKS:
        t = RUN / 'execution/ours/tasks' / task
        freeze = load(t / 'freeze.json')
        selected = load(t / 'final/selection.json')['winner']
        for rel in ('freeze.json', 'task_manifest.json', 'current_task_manifest.json',
                    'final/report.json', 'final/selection.json', 'final/validation/summary.json',
                    'final/heldout/summary.json'):
            copy(t / rel, f'results/tasks/{task}/{rel}')

        stores = {'development': t / 'executions',
                  'validation': t / 'final/validation/executions_store/executions',
                  'heldout': t / 'final/heldout/executions_store/executions'}
        for phase, store in stores.items():
            for path in sorted(store.glob('*/attempts/*/native-response.json')):
                trial = load(path)['trial']
                record = load(path.parent / 'record.json')
                row = {'task': task, 'phase': phase, 'seed': int(trial['instance_id']),
                       'program': record['source_program_hash'], 'execution_id': record['execution_id'],
                       'execution_key': record['execution_key'], 'attempt_sequence': record['attempt_sequence'],
                       'terminal_label': record['terminal_label'], 'trusted_terminal': record['trusted_terminal'],
                       'success': trial['task_completed'], 'execution_success': trial['execution_success'],
                       'progress': record['progress'], 'execution_wall_seconds': trial['execution_wall_seconds'],
                       'worker_gpu_id': trial.get('worker_gpu_id', ''),
                       'started_at': trial['started_at'], 'finished_at': trial['finished_at'],
                       'source_manifest_sha256': trial['source_manifest_sha256'],
                       'source_native_response': str(path), 'source_summary': trial['summary_path']}
                trials.append(row)
                if phase == 'heldout':
                    seed_rows.append({'method': LATEST, 'task': task, 'seed': row['seed'],
                                      'success': row['success'], 'program': row['program']})

        for candidate in load(t / 'final/validation/summary.json')['candidates']:
            pid = candidate['candidate']
            validation.append({'task': task, 'candidate_kind': 'Fix' if pid == freeze['initial'] else 'evolution',
                               'program': pid, 'trial_count': candidate['trial_count'],
                               'success_count': candidate['success_count'], 'success_rate': candidate['success_rate'],
                               'selected': pid == selected,
                               'selection_method': load(t / 'final/selection.json')['selection_method']})

        copy(t / 'imported_fix/fix_code.py', f'programs/common_fix/{task}.py')
        selected_package = t / 'programs' / freeze['final'] / 'workspace/outputs/package'
        copy_tree(selected_package, f'programs/latest_best_evolution/{task}/package', {'.py', '.json'})
        copy(t / 'programs' / freeze['final'] / 'registry.json', f'programs/latest_best_evolution/{task}/registry.json')
        inventory.append({'version': LATEST, 'task': task, 'kind': 'best_evolution',
                          'program': freeze['final'], 'selected_for_heldout': selected == freeze['final'],
                          'policy': f'programs/latest_best_evolution/{task}/package/policy.py'})
        inventory.append({'version': LATEST, 'task': task, 'kind': 'Fix',
                          'program': freeze['initial'], 'selected_for_heldout': selected == freeze['initial'],
                          'policy': f'programs/common_fix/{task}.py'})

        for outer_dir in sorted(t.glob('outer_[0-9][0-9]')):
            outer = int(outer_dir.name.split('_')[1])
            wave = load(outer_dir / 'wave.json')
            manifest = load(outer_dir / 'deployment_manifest.json')
            order = manifest['program_order']
            new_ids = {row['program_id'] for row in order}
            grouped = defaultdict(list)
            for row in wave['rows']:
                grouped[row['program_id']].append(row)
            for pid, rows in grouped.items():
                scores.append({'task': task, 'outer': outer, 'program': pid,
                               'new_candidate': pid in new_ids, 'trials_in_wave': len(rows),
                               'success_count': sum(row['task_outcome'] == 'success' for row in rows),
                               'mean_progress': sum(row['progress'] for row in rows) / len(rows),
                               'best_after': pid == wave['best_after'],
                               'fresh_trials_in_wave': sum(row['program_id'] == pid for row in wave['fresh'])})
            problems = load(t / f'stages/{outer_dir.name}/analysis/sealed_submission/problems.json')
            rounds.append({'task': task, 'outer': outer, 'new_program_count': len(order),
                           'wave_rows_including_cached': len(wave['rows']),
                           'fresh_physical_trials': len(wave['fresh']), 'best_program': wave['best_after'],
                           'best_success_count': sum(row['task_outcome'] == 'success' for row in grouped[wave['best_after']]),
                           'development_seeds_per_program': 12,
                           'problem_count': len(problems['problems']) if isinstance(problems, dict) else len(problems)})
            for name in ('deployment_manifest.json', 'analysis_summary.json', 'outer_receipt.json',
                         'maintenance_receipt.json', 'C_t.json'):
                copy(outer_dir / name, f'results/rounds/{task}/{outer_dir.name}/{name}')
            copy(t / f'stages/{outer_dir.name}/analysis/sealed_submission/problems.json',
                 f'contracts/{task}/{outer_dir.name}/problems.json')
            for item in order:
                pid = item['program_id']
                package = t / 'programs' / pid / 'workspace/outputs/package'
                prefix = f'programs/latest_candidates/{task}/{outer_dir.name}/{item["name"]}'
                for path in sorted(package.rglob('*.py')):
                    if path.name not in {'runtime.py', 'validation.py', 'public_codec.py', 'ours_public_api.py', 'code.py'} and '__pycache__' not in path.parts:
                        copy(path, str(Path(prefix) / path.relative_to(package)))
                save(prefix + '/identity.json', {'task': task, 'outer': outer, **item,
                                                'selected_for_heldout': pid == selected,
                                                'best_evolution': pid == freeze['final']},
                     str(outer_dir / 'deployment_manifest.json'))

        if task in ('task_12', 'task_15'):
            copy_tree(t / 'stages/outer_01/analysis/sealed_submission/problems/p01',
                      f'contracts/{task}/outer_01/p01', {'.json', '.jsonl', '.py'})
            for name in ('problem_state.json', 'handoff.json', 'search_exit.json'):
                copy(t / 'outer_01/problems/p01' / name, f'contracts/{task}/outer_01/p01/{name}')
            for inner in sorted((t / 'stages/outer_01/problems/p01').glob('inner_[0-9][0-9]')):
                copy_tree(inner / 'sealed_submission',
                          f'contracts/{task}/outer_01/p01/{inner.name}/sealed_submission', {'.py', '.json', '.jsonl', '.md'})
            for role in ('analysis', 'programs'):
                inp = t / f'stages/outer_05/{role}/workspace/inputs'
                for name in ('brief.md', 'task_packet.json', 'stage_context.json'):
                    copy(inp / name, f'analysis/actual_agent_inputs/{task}/outer_05/{role}/{name}')

    trials.sort(key=lambda r: (r['task'], r['phase'], r['program'], r['seed']))
    origin = str(RUN / 'execution/ours/tasks')
    csv_save('results/current_trials.csv', trials, origin + '/*/{executions,final/*/executions_store/executions}')
    csv_save('results/current_rounds.csv', rounds, origin + '/*/outer_*/{wave,deployment_manifest}.json')
    csv_save('results/current_program_scores.csv', scores, origin + '/*/outer_*/wave.json')
    csv_save('results/current_validation_selection.csv', validation, origin + '/*/final/{validation/summary,selection}.json')
    historical_seed_rows = csv_read(OLD / 'results/heldout_per_seed_all_methods.csv')
    for row in historical_seed_rows:
        row['method'] = RENAME.get(row['method'], row['method'])
    all_seeds = historical_seed_rows + seed_rows
    csv_save('results/heldout_per_seed_all_methods.csv', all_seeds,
             [str(OLD / 'results/heldout_per_seed_all_methods.csv'), origin + '/*/final/heldout'])
    heldout_groups = defaultdict(list)
    for row in all_seeds:
        heldout_groups[row['method'], row['task']].append(row)
    success = [{'method': method, 'task': task, 'success_count': sum(str(r['success']) == 'True' for r in rows),
                'trial_count': len(rows), 'success_rate': sum(str(r['success']) == 'True' for r in rows) / len(rows)}
               for (method, task), rows in heldout_groups.items()]
    csv_save('results/success_rate_comparison.csv', success, 'results/heldout_per_seed_all_methods.csv')
    history = load(OLD / 'programs/inventory.json')
    for row in history:
        old_version = row['version']
        row['version'] = RENAME.get(old_version, old_version)
        if not row['path'].startswith('programs/common_fix/'):
            row['path'] = row['path'].replace('programs/' + old_version + '/',
                                              'programs/history/' + row['version'] + '/', 1)
    save('programs/inventory.json', {'latest': inventory, 'history': history,
                                    'historical_inventory': 'historical_inventory_20261208.json',
                                    'candidate_identities': 'latest_candidates/*/outer_*/program_*/identity.json'}, origin)
    copy(OLD / 'programs/inventory.json', 'programs/historical_inventory_20261208.json')
    for version in ('ours_20261202', 'ours_20261207', 'ours_20261208', 'aspire'):
        label = RENAME.get(version, version)
        copy_tree(OLD / 'programs' / version, f'programs/history/{label}', {'.py', '.json'})

    stages = csv_read(OLD / 'tokens/ours_agent_stages.csv')
    for row in stages:
        row['version'] = RENAME[row['version']]
        for k in COUNTS:
            row[k] = int(row[k])
        row['usage_incomplete'] = row['usage_incomplete'] == 'True'
    ledger = load(RUN / 'monitoring/token_snapshot.json')
    for key, entry in sorted(ledger['stages'].items()):
        task, stage = key.split('/', 1)
        parts = stage.split('/')
        role = 'A12' if parts[-1] == 'analysis' else 'A4' if parts[-1] == 'programs' else 'A5' if parts[-1] == 'maintenance' else 'A3'
        stages.append({'version': LATEST, 'task': task, 'outer': int(parts[0].split('_')[1]),
                       'role': role, 'stage': stage,
                       'problem': parts[2] if 'problems' in parts else '',
                       'inner': int(parts[-1].split('_')[1]) if role == 'A3' else '',
                       'usage_incomplete': False, **{k: entry['counts'][k] for k in COUNTS}})
    csv_save('tokens/ours_agent_stages.csv', stages,
             [str(OLD / 'tokens/ours_agent_stages.csv'), str(RUN / 'monitoring/token_snapshot.json')])

    def grouped_tokens(keys):
        group = defaultdict(list)
        for row in stages:
            group[tuple(row[k] for k in keys)].append(row)
        return [{**dict(zip(keys, key)), **{k: sum(r[k] for r in rows) for k in COUNTS},
                 'stages': len(rows), 'incomplete_stages': sum(r['usage_incomplete'] for r in rows),
                 'usage_is_lower_bound': any(r['usage_incomplete'] for r in rows)}
                for key, rows in group.items()]

    task_tokens = grouped_tokens(('version', 'task'))
    role_tokens = grouped_tokens(('version', 'task', 'role'))
    round_tokens = grouped_tokens(('version', 'task', 'outer'))
    totals = grouped_tokens(('version',))
    for filename, rows in (('ours_task_totals', task_tokens), ('ours_role_totals', role_tokens),
                           ('ours_outer_rounds', round_tokens), ('ours_version_totals', totals)):
        csv_save('tokens/' + filename + '.csv', rows, 'tokens/ours_agent_stages.csv')
    aspire = csv_read(OLD / 'tokens/aspire_agent_stages.csv')
    for row in aspire:
        for k in COUNTS:
            row[k] = int(row[k])
    copy(OLD / 'tokens/aspire_agent_stages.csv', 'tokens/aspire_agent_stages.csv')
    comparison = load(DIAG / 'token_comparison.json')
    aspire_tasks = comparison['aspire']
    csv_save('tokens/aspire_task_totals.csv', aspire_tasks, str(DIAG / 'token_comparison.json'))
    task_compare = []
    for task in TASKS:
        ar = next(row for row in aspire_tasks if row['task'] == task)
        tt = {row['version']: row for row in task_tokens if row['task'] == task}
        task_compare.append({'task': task, **{version: row['total_tokens'] for version, row in tt.items()},
                             'ours_20261208_early_is_lower_bound': True,
                             'aspire_evo': ar['evo_total'], 'shared_historical_fix': ar['fix_total'],
                             'latest_plus_shared_fix': tt[LATEST]['total_tokens'] + ar['fix_total'],
                             'aspire_fix_plus_evo': ar['full_total']})
    csv_save('tokens/task_comparison.csv', task_compare, ['tokens/ours_task_totals.csv', 'tokens/aspire_task_totals.csv'])
    copy(RUN / 'monitoring/token_snapshot.json', 'tokens/native_usage_latest.json')
    copy(RUN / 'monitoring/token_by_agent_stage.json', 'tokens/latest_token_by_agent_stage.json')
    for old_label, new_label in (('older', '20261202'), ('previous', '20261207'), ('current', '20261208_early')):
        copy(OLD / f'tokens/native_usage_{old_label}.json', f'tokens/history/native_usage_{new_label}.json')
    copy(DIAG / 'token_comparison.json', 'tokens/comparison.json')
    scope = [
        {'item': 'latest', 'detail': 'ours_20261208_latest: Dec 8 19:46 to Dec 9 02:24 CST; archive dated by completion day.'},
        {'item': 'early', 'detail': 'ours_20261208_early: separate morning run from the Dec 8 archive; 4 incomplete usage stages, totals are lower bounds.'},
        {'item': 'tokens', 'detail': 'Native responses deduplicated; total=input+output, cached input included. Reasoning is part of output, never add twice.'},
        {'item': 'main_comparison', 'detail': 'All Ours exclude imported historical Fix generation. ASPIRE Evo includes actor+attributed coordinator.'},
        {'item': 'shared_fix', 'detail': '130161143 tokens historical shared Fix: add only for full-pipeline accounting, not fresh Ours calls.'},
        {'item': 'usage_complete', 'detail': 'Latest 37 reported jobs, 1795 responses, no unknown usage stages or quarantined response IDs.'},
        {'item': 'price', 'detail': 'No complete tariff mapping; unpriced responses do not mean missing token usage. No monetary cost asserted.'},
        {'item': 'roles', 'detail': 'A12 analysis; A3 tool search inner loop; A4 full-program generation; A5 pool maintenance. ASPIRE roles differ.'},
        {'item': 'scope_limit', 'detail': 'Single search/version, differing actual rounds/candidates and scoring revisions; descriptive, not causal ablation.'}]
    csv_save('tokens/scope.csv', scope, 'Experiment receipts and accounting scope')
    workbook('tokens/三任务Token对比_20261209.xlsx', [
        ('任务对比', task_compare), ('版本汇总', totals), ('逐Agent精确值', role_tokens),
        ('逐外轮', round_tokens), ('全部阶段明细', stages), ('ASPIRE任务', aspire_tasks),
        ('ASPIRE阶段', aspire), ('成功率', success), ('验证策略选择', validation), ('口径与限制', scope)])

    prompt_root = PROJECT / 'policies/ours/tool_pool/prompts'
    copy_tree(prompt_root, 'contracts/prompts', {'.md'})
    for relative in ('policies/ours/tool_pool/services.py', 'robolab/core/capabilities/lift2.py',
                     'robolab/tasks/single_skill_tasks/joint_opening.py',
                     'robolab/tasks/single_skill_tasks/common.py',
                     'robolab/tasks/single_skill_tasks/task_11_open_drawerB1.py',
                     'robolab/tasks/single_skill_tasks/task_12_open_doorB1.py',
                     'robolab/tasks/single_skill_tasks/task_15_cup_opened_cabinet.py'):
        copy(PROJECT / relative, 'contracts/runtime_and_scoring/' + relative)
    for path in sorted(PROJECT.glob('Ours_*2026120[78].md')):
        copy(path, 'method/' + path.name)
    for folder in ('four_fixes_de4e92cd_20261208', 'repair_13f27a17_20261208', 'a12_progressive_20261208'):
        for path in sorted((PROJECT / 'docs/validation' / folder).glob('*.json')):
            copy(path, f'method/implementation_checks/{folder}/{path.name}')
    save('SOURCES.json', {'latest_run': str(RUN), 'historical_archive': str(OLD),
                          'diagnostic_source': str(DIAG), 'git_head': load(RUN / 'results_summary.json')['git_head'],
                          'archive_date': '2026-12-09', 'files': sources}, 'Original completed runs and repository snapshots')
    print(json.dumps({'archive': str(OUT), 'trials': len(trials), 'rounds': len(rounds),
                      'new_programs': sum(row['new_program_count'] for row in rounds),
                      'stages': len(stages), 'heldout_all_versions': len(all_seeds),
                      'version_tokens': [{k: r[k] for k in ('version', 'total_tokens', 'stages', 'incomplete_stages')} for r in totals]}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
