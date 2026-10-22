#!/usr/bin/env python3
"""Export failed physical manual trials without claiming they are impossible."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path


def export(summary_path: Path) -> dict:
    summary = json.loads(summary_path.read_text())
    records = []
    for candidate in summary['candidates']:
        for task in candidate['tasks']:
            for seed in task['failed_seeds']:
                path = Path(candidate['run']) / f"{task['task']}_seed{seed:02d}" / 'report.json'
                report = json.loads(path.read_text())
                version = candidate['manual_version']
                if not candidate.get('source_frozen_at_run_start', True):
                    hashes = {p.name:hashlib.sha256(p.read_bytes()).hexdigest()
                              for p in sorted((path.parent/'manual_source').glob('*.py'))}
                    version = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()[:16]
                events = report.get('oracle_events', [])
                progress = [e['value'] for e in events if e['label'] == 'oracle_joint_progress']
                measured_progress = []
                for event in events:
                    value = event['value']
                    if event['label'] == 'oracle_joint_progress' and 'travelled' in value:
                        measured_progress.append(dict(label=event['label'], travelled=value['travelled'],
                                                      travelled_unit=value.get('travelled_unit')))
                    elif event['label'] == 'oracle_fixed_wrist_hinge_translation':
                        measured_progress.append(dict(label=event['label'],
                            travelled=value['travelled_after_deg'], travelled_unit='degrees'))
                    elif event['label'] == 'oracle_joint_resume' and 'travelled_deg' in value:
                        measured_progress.append(dict(label=event['label'],
                            travelled=value['travelled_deg'], travelled_unit='degrees'))
                calls = report.get('tool_calls', [])
                failed_calls = [c for c in calls if c.get('result') is False or c.get('error') or
                    (isinstance(c.get('result'), dict) and c['result'].get('success') is False)]
                failed_tools = [c['tool'] for c in failed_calls]
                evidence = dict(
                    task=task['task'], seed=seed, manual_version=version,
                    run=candidate['run'], execution_seconds=report['execution_seconds'],
                    error=report.get('error'), manual_completed=report.get('manual_completed'),
                    task_success=report.get('task_success'),
                    progress=progress,
                    measured_joint_progress=measured_progress,
                    joint_progress_scope='Measured program events relative to the physical starting pose; '
                                         'the last observation may precede final settling and is not '
                                         'the task predicate or an absolute joint angle.',
                    failed_public_tools=failed_tools,
                    failed_public_tool_details=[dict(tool=c['tool'],
                        start_seconds=c.get('start_seconds'), error=c.get('error'),
                        result=c.get('result')) for c in failed_calls],
                    final_manual_events=events[-12:],
                    initial_objects=report.get('initial_objects'),
                    final_objects=report.get('final_objects'),
                    report=str(path), video=str(path.parent/'videos/video_combined.mp4'),
                    tool_trace=str(path.parent/'tool_trace'),
                    interpretation='Failed candidate execution; asset/seed impossibility is not established.',
                )
                records.append(evidence)
    out = summary_path.parent
    (out/'failure_evidence.json').write_text(json.dumps(records, indent=2, ensure_ascii=False)+'\n')
    with (out/'failure_records.csv').open('w', newline='') as stream:
        fields = ['task', 'seed', 'manual_version', 'run', 'execution_seconds', 'error',
                  'failed_public_tools', 'final_manual_event', 'joint_progress_unit',
                  'greatest_absolute_joint_travel', 'last_observed_joint_travel',
                  'joint_progress_scope', 'report', 'video',
                  'tool_trace', 'interpretation']
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for r in records:
            progress = r['measured_joint_progress']
            writer.writerow(dict(
                **{k:r[k] for k in fields if k in r},
                final_manual_event=r['final_manual_events'][-1]['label'] if r['final_manual_events'] else '',
                joint_progress_unit=progress[-1].get('travelled_unit') if progress else '',
                greatest_absolute_joint_travel=max(abs(p['travelled']) for p in progress) if progress else '',
                last_observed_joint_travel=progress[-1].get('travelled') if progress else '',
            ))
    unresolved = [t for t in summary['tasks'] if t['seeds_without_success_witness']]
    (out/'seeds_without_success_witness.json').write_text(json.dumps(unresolved, indent=2, ensure_ascii=False)+'\n')
    return dict(failed_executions=len(records), tasks_with_unwitnessed_seeds=len(unresolved))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('summary', type=Path)
    print(json.dumps(export(parser.parse_args().summary)))
