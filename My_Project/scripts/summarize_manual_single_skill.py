#!/usr/bin/env python3
"""Build a reviewable status table/video index from real manual Isaac trials."""
import argparse
import json
from pathlib import Path


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    args=parser.parse_args()
    root=args.root.resolve()
    rows=[]
    for path in sorted(root.glob('*/report.json')):
        d=json.loads(path.read_text())
        completed='execution_seconds' in d or d.get('failure_phase')=='startup_or_fixture'
        calls=d.get('tool_calls',[])
        errors=[c for c in calls if c.get('error')]
        failed=[c for c in calls if c.get('result') is False or isinstance(c.get('result'),dict) and c['result'].get('success') is False]
        reason=d.get('error') or (errors[-1]['error'] if errors else None)
        if not reason and failed:
            c=failed[-1]; value=c.get('result')
            reason=c['tool']+': '+(str(value.get('failure_code') or value.get('failure_reason') or 'returned false') if isinstance(value,dict) else 'returned false')
        if not reason and completed and not d.get('task_success'):
            reason='Actions ended; actual task predicate is false'
        navigation_failures=[event['value'] for event in d.get('oracle_events',[])
                             if event.get('label')=='oracle_navigation_failure']
        if navigation_failures and not d.get('task_success'):
            reason='Navigation: '+navigation_failures[-1]['reason']
        if d.get('task_success') and reason and not d.get('error'):
            reason='Task passed; intermediate call warning: '+reason
        if d.get('relocation_fixture'):
            reason='LOCAL ONLY: room relocation fixture; cross-room navigation NOT validated. '+(reason or '')
        mp4=path.parent/'videos/video_combined_external_ego.mp4'
        if not mp4.exists():
            mp4=path.parent/'videos/video_combined.mp4'
        rows.append({'task':d['task'],'seed':d['seed'],'oracle':d.get('oracle',False),'completed':completed,
            'success':d.get('task_success',False),'seconds':d.get('execution_seconds'),
            'error':reason,'report':str(path.relative_to(root)),
            'video':str(mp4.relative_to(root)) if mp4.exists() else None,
            'grasp_success':any(c['tool']=='grasp_object' and isinstance(c.get('result'),dict) and c['result'].get('success') for c in calls),
            'failure_codes':sorted({c['result']['failure_code'] for c in calls
                if isinstance(c.get('result'),dict) and c['result'].get('failure_code')}),
            'perception_calls':sum(c['tool'] in ('sample_grasp_pose','get_object_pose','point_prompt_molmo','find_object_base_rotate') for c in calls)})
    complete=sum(r['completed'] for r in rows); success=sum(r['success'] for r in rows)
    lines=['# Manual Isaac tool validation','',f'Completed: {complete}/{len(rows)}. Actual task successes: {success}.',
           '','Oracle runs use privileged simulator geometry; they are tool diagnostics, not agent benchmark scores.',
           'Success thresholds and contact physics are unchanged. Explicit room-relocation fixtures are labelled LOCAL ONLY below.',
           '','| Task / seed | Actual success | Code seconds | Grasp succeeded | Last failure / note | Evidence |',
           '|---|---|---:|---|---|---|']
    for r in rows:
        state=('yes' if r['success'] else 'no') if r['completed'] else 'running'
        note=(r['error'] or '').replace('|','/').replace('\n',' ')
        evidence=f"[report]({r['report']})"+(f" · [video]({r['video']})" if r['video'] else '')
        lines.append(f"| {r['task']} / {r['seed']} | {state} | {r['seconds']:.1f} | {r['grasp_success']} | {note} | {evidence} |" if r['seconds'] is not None else f"| {r['task']} / {r['seed']} | {state} | — | — | {note} | {evidence} |")
    (root/'INDEX.md').write_text('\n'.join(lines)+'\n')
    (root/'results_index.json').write_text(json.dumps(rows,indent=2)+'\n')
    print(json.dumps({'completed':complete,'successes':success,'trials':len(rows),'index':str(root/'INDEX.md')}))


if __name__=='__main__':
    main()
