"""Archive final-evaluation public receipts separately from development runs."""
from pathlib import Path
from collections import Counter
import json
import time
from collect_records import ROOT, write_json


def collect():
    config = json.loads((ROOT / 'configuration/process.json').read_text())
    source = Path(config['execution']) / 'ours/tasks'
    summary = {'updated_at': time.time(), 'scope': 'Final evaluation receipts only; incomplete until final summary is verified.', 'tasks': {}}
    fields = ('execution_id', 'execution_key', 'attempt_sequence', 'task_id',
              'seed_id', 'phase', 'terminal_label', 'trusted_terminal',
              'execution_seconds', 'source_program_hash', 'failure_fingerprint',
              'trial_finish', 'process_tree_stopped', 'service_process_tree_stopped')
    for task in config['tasks']:
        base = source / task / 'final'
        rows = []
        for path in sorted(base.glob('*/executions_store/executions/*/attempts/*/record.json')):
            record = json.loads(path.read_text())
            row = {key: record.get(key) for key in fields}
            row['source_record'] = str(path)
            row['evaluation_split'] = path.relative_to(base).parts[0]
            write_json(ROOT / 'results' / task / 'final' / path.relative_to(base), row)
            rows.append(row)
        write_json(ROOT / 'results' / task / 'final_execution_index.json', rows)
        groups = {}
        for row in rows:
            key = (row['evaluation_split'], row['source_program_hash'])
            group = groups.setdefault(key, {
                'split': key[0], 'source_program_hash': key[1],
                'attempts': 0, 'labels': {}, 'seed_ids': [],
                'trusted_seed_ids': [],
            })
            group['attempts'] += 1
            label = row['terminal_label']
            group['labels'][label] = group['labels'].get(label, 0) + 1
            group['seed_ids'].append(row['seed_id'])
            if row['trusted_terminal'] and label in ('S', 'F'):
                group['trusted_seed_ids'].append(row['seed_id'])
        for group in groups.values():
            trusted_counts = Counter(group['trusted_seed_ids'])
            group['trusted_seed_ids'] = sorted(trusted_counts)
            group['trusted_completed_seed_count'] = len(trusted_counts)
            group['duplicate_trusted_seeds'] = {seed: count for seed, count in trusted_counts.items() if count > 1}
        report_path = base / 'report.json'
        report = json.loads(report_path.read_text()) if report_path.exists() else {}
        final_summary = None
        if report:
            evaluation = report.get('evaluation', {})
            selected = evaluation.get('selected_result', {})
            metric_fields = ('candidate', 'complete', 'execution_success_count',
                             'mean_progress_score', 'missing_seeds',
                             'requested_instance_ids', 'reward_sum', 'success_count',
                             'success_rate', 'trial_count')
            trial_fields = ('instance_id', 'status', 'task_completed', 'reward',
                            'execution_success', 'executed_code_sha256',
                            'source_manifest_sha256', 'execution_wall_seconds',
                            'worker_gpu_id', 'protocol')
            final_summary = {
                'source': str(report_path), 'status': report.get('status'),
                'initial': report.get('initial'), 'final': report.get('final'),
                'winner': evaluation.get('winner'),
                'selected_result': {key: selected.get(key) for key in metric_fields},
                'trials': [{key: trial.get(key) for key in trial_fields}
                           for trial in selected.get('trials', [])],
            }
            write_json(ROOT / 'results' / task / 'final/report_summary.json', final_summary)
        selection_path = base / 'selection.json'
        selection = {}
        if selection_path.exists():
            raw_selection = json.loads(selection_path.read_text())
            selection = {key: raw_selection.get(key) for key in (
                'selection_method', 'selection_scores', 'selection_score_fields',
                'winner', 'validation_winner',
            )}
            write_json(ROOT / 'results' / task / 'final/selection.json', selection)
        summary['tasks'][task] = {
            'completed_attempts': len(rows),
            'labels': dict(Counter(row['terminal_label'] for row in rows)),
            'splits': dict(Counter(row['evaluation_split'] for row in rows)),
            'by_program_and_split': list(groups.values()),
            'final_report_status': report.get('status'),
            'final_report_source': str(report_path) if report else None,
            'selection': selection,
            'selected_result': final_summary['selected_result'] if final_summary else None,
        }
    write_json(ROOT / 'results/final_evaluation_progress.json', summary)
    print(json.dumps(summary))


if __name__ == '__main__':
    collect()
