"""Verify completed final reports against original public execution receipts."""
from collections import Counter
from pathlib import Path
import json
import time
from collect_records import ROOT, write_json


def audit():
    config = json.loads((ROOT / 'configuration/process.json').read_text())
    source = Path(config['execution']) / 'ours/tasks'
    result = {'at': time.time(), 'scope': 'Final report, validation selection, seed coverage and receipt consistency.', 'tasks': {}}
    for task in config['tasks']:
        base = source / task
        report_path = base / 'final/report.json'
        if not report_path.exists():
            result['tasks'][task] = {'complete': False, 'reason': 'final_report_pending'}
            continue
        service = next((base / 'resident-workers/ours_development').glob('slot_*/generation_*/service.json'))
        runtime_config = json.loads(service.read_text())['config']
        report = json.loads(report_path.read_text())
        evaluation = report['evaluation']
        selected = evaluation['selected_result']
        expected = runtime_config['seeds']['evaluation']
        validation_seeds = runtime_config['seeds']['validation']
        trials = selected['trials']
        receipts = []
        for path in (base / 'final').glob('*/executions_store/executions/*/attempts/*/record.json'):
            row = json.loads(path.read_text())
            row['split'] = path.relative_to(base / 'final').parts[0]
            receipts.append(row)
        trusted = [r for r in receipts if r.get('trusted_terminal') is True and r['terminal_label'] in ('S', 'F')]
        heldout = [r for r in trusted if r['split'] == 'heldout']
        validation = evaluation['validation']['candidates']
        scores = {v['candidate']: v['success_rate'] for v in validation}
        initial, final = report['initial'], report.get('final') or report['initial']
        expected_winner = final if scores[final] >= scores[initial] else initial
        checks = {
            'report_complete': report.get('status') == 'complete',
            'selected_complete': selected.get('complete') is True and not selected.get('missing_seeds'),
            'requested_seeds': selected['requested_instance_ids'] == expected,
            'trial_seed_coverage': sorted(t['instance_id'] for t in trials) == sorted(expected),
            'receipt_seed_coverage': sorted(r['seed_id'] for r in heldout) == sorted(expected),
            'trial_status_complete': all(t['status'] == 'complete' for t in trials),
            'winner_matches_receipts': all(r['source_program_hash'] == evaluation['winner'] for r in heldout),
            'selected_matches_winner': selected['candidate'] == evaluation['winner'],
            'validation_selection': evaluation['winner'] == expected_winner and evaluation['validation_winner'] == expected_winner,
            'reported_trial_count': selected['trial_count'] == len(expected) == len(trials),
            'success_count_matches': sum(r['terminal_label'] == 'S' for r in heldout) == selected['success_count'] == sum(bool(t['task_completed']) for t in trials),
            'success_rate_matches': bool(expected) and selected['success_rate'] == selected['success_count'] / len(expected),
            'one_executed_code_hash': bool(trials) and all(t['executed_code_sha256'] for t in trials) and len({t['executed_code_sha256'] for t in trials}) == 1,
            'gpu_assignment': all(str(t['worker_gpu_id']) in {str(g) for g in config['task_gpus'][task]} for t in trials),
            'validation_complete': bool(validation) and all(v.get('complete') is True and not v.get('missing_seeds') and v['requested_instance_ids'] == validation_seeds for v in validation),
        }
        for candidate in validation:
            rows = [r for r in trusted if r['split'] == 'validation' and r['source_program_hash'] == candidate['candidate']]
            checks['validation_receipts_' + candidate['candidate']] = (
                sorted(r['seed_id'] for r in rows) == sorted(validation_seeds)
                and sum(r['terminal_label'] == 'S' for r in rows) == candidate['success_count'])
        summary = {'complete': all(checks.values()), 'source_report': str(report_path),
                   'checks': checks, 'success_count': selected['success_count'],
                   'trial_count': len(trials), 'all_attempt_labels': dict(Counter(r['terminal_label'] for r in receipts)),
                   'unknown_attempts_preserved': sum(r['terminal_label'] == 'UNKNOWN' for r in receipts)}
        result['tasks'][task] = summary
        write_json(ROOT / 'results' / task / 'final/completion_audit.json', summary)
    result['all_final_evaluations_complete'] = all(v['complete'] for v in result['tasks'].values())
    write_json(ROOT / 'results/final_completion_audit.json', result)
    print(json.dumps({t: {'complete': v['complete'], 'failed_checks': [k for k, ok in v.get('checks', {}).items() if not ok], 'reason': v.get('reason')}
                      for t, v in result['tasks'].items()}))


if __name__ == '__main__':
    audit()
