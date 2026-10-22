#!/usr/bin/env python3
"""Index actual agent query results and controller outcomes for manual causal review."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re


def bash_results(events):
    """Bind completed bash output to its command; ignore source/read_file echoes."""
    calls, results = {}, {}
    for line_number, line in enumerate(events.read_text().splitlines(), 1):
        try: envelope = json.loads(line)
        except ValueError: continue
        event = envelope.get('event', envelope)
        data = event.get('data', {})
        if event.get('type') == 'tool/call':
            calls[data['callId']] = data
        if event.get('type') != 'tool/result': continue
        message = data.get('message', {})
        call = message.get('source', {}).get('callId')
        if calls.get(call, {}).get('name') != 'bash': continue
        for block in message.get('content', []):
            for content in block.get('content', []):
                if content.get('type') != 'text': continue
                payload = content['text'].removeprefix('Error: ')
                try: output = json.loads(payload)
                except (ValueError, TypeError): continue
                if not isinstance(output, dict): continue
                # Harness streams can append and later replace the same result
                # with longer stdout. Count the latest parsable result once,
                # rather than counting the common prefix again.
                results[call] = {'events_file':str(events), 'line':line_number, 'agent_tool_call':call,
                    'arguments':calls[call].get('arguments'), 'output':output}
    yield from sorted(results.values(), key=lambda row:row['line'])


def query_results(events):
    """Count only actual markers. Missing markers do not prove an API was unused."""
    for result in bash_results(events):
        for line in result['output'].get('stdout', '').splitlines():
            if not line.startswith('OURS_PRIVILEGED_QUERY='): continue
            try: reading = json.loads(line.split('=', 1)[1])
            except ValueError: continue
            yield {k:result[k] for k in ('events_file','line','agent_tool_call')} | reading


def query_audit_gaps(events):
    """Report observed stdout filtering/truncation without inventing query counts."""
    for result in bash_results(events):
        args = result['arguments']
        if isinstance(args, str):
            try: args = json.loads(args)
            except ValueError: args = {}
        command = args.get('command', '') if isinstance(args, dict) else ''
        reasons = []
        if 'OURS_PRIVILEGED_QUERY' in command and re.search(r'\bgrep\b[^\n|]*\s-v\b', command):
            reasons.append('command filters query audit markers from its output')
        if 'SnapshotScene' in command and re.search(r'\baudit\s*=\s*False\b', command):
            reasons.append('command explicitly disables SnapshotScene query auditing')
        if result['output'].get('stdout_file'):
            reasons.append('inline stdout is truncated; query counters require the full stdout artifact')
        if reasons:
            yield {k:result[k] for k in ('events_file','line','agent_tool_call')} | {
                'reasons':reasons,'command':command,'returncode':result['output'].get('returncode'),
                'stdout_file':result['output'].get('stdout_file'),
                'scope':'Review the command and returned native facts. This flag is not a query count or proof of successful API execution.'}


def audit(root):
    method = root/'ours'
    imports = json.loads((root/'import_manifest.json').read_text())
    state_path = method/'state.json'
    state = json.loads(state_path.read_text())['tasks'] if state_path.exists() else {}
    tasks = {}
    for tid in imports['task_ids']:
        task = method/'tasks'/tid
        events = sorted(task.glob('actors/*/turn_*/response.events.jsonl'))
        queries = [q for p in events for q in query_results(p)]
        gaps = [g for p in events for g in query_audit_gaps(p)]
        public_counts, public_traces = {}, []
        for trace in sorted(task.glob('executions/*/*/seed_*/attempts/*/oracle/run/trial_*/trace.json')):
            relative = trace.relative_to(task/'executions')
            try: rows = json.loads(trace.read_text())
            except ValueError: continue  # An in-progress trace is not yet evidence.
            if not isinstance(rows, list): continue
            counts = Counter(r['function'] for r in rows if isinstance(r,dict) and isinstance(r.get('function'),str))
            public_counts.setdefault(relative.parts[0], Counter()).update(counts)
            public_traces.append({'path':str(trace), 'stage':relative.parts[0],
                                 'seed':int(relative.parts[2].removeprefix('seed_')), 'calls':dict(counts)})
        sessions = []
        for path in sorted(task.glob('sessions/*/*_result.json')):
            s = json.loads(path.read_text())
            sessions.append({'artifact':str(path), 'tool_id':s['tool_id'], 'protocol':s.get('protocol'),
                'optimization':s.get('target',{}).get('optimization'),
                'closure_status':s.get('closure_status'), 'selection_status':s.get('selection_status'),
                'boundary_status':s.get('boundary_status'), 'submissions':len(s.get('submissions', [])),
                'candidate_bundle':s.get('complete_candidate_bundle_id'),
                'unresolved_issues':s.get('unresolved_issues', [])})
        stages = [json.loads(p.read_text()) for p in task.glob('model_stages/*.json')]
        learning = task/'skill_library_update.json'
        comparison = task/'fix_comparison.json'
        tasks[tid] = {'status':state.get(tid, {}).get('status','not_started'),
            'error':state.get(tid, {}).get('error'), 'privileged_queries':queries,
            'privileged_query_audit_gaps':gaps,
            'privileged_marker_counts_complete':not gaps,
            'query_counts_scope':'Observed stdout markers only. No observed audit gaps does not prove all getter calls were visible.',
            'public_api_counts_by_stage':{k:dict(v) for k,v in public_counts.items()},
            'public_api_traces':public_traces,
            'query_counts':dict(Counter(q['method'] for q in queries)),
            'unavailable_queries':sum(q.get('status') != 'ok' for q in queries),
            'critic_model_stages':sum(s.get('kind') == 'critic' for s in stages),
            'tool_sessions':sessions, 'skill_library_updated':learning.is_file(),
            'fix_comparison':json.loads(comparison.read_text()) if comparison.exists() else None}
    completed = [t for t in tasks.values() if t['status'] == 'complete']
    return {'status':'complete' if len(completed)==len(tasks) else 'partial',
        'task_count':len(tasks),'completed_count':len(completed), 'tasks':tasks,
        'missing_completed_library_updates':[tid for tid,t in tasks.items() if t['status']=='complete' and not t['skill_library_updated']],
        'missing_finished_library_updates':[tid for tid,t in tasks.items() if t['status'] in {'complete','failed'} and not t['skill_library_updated']],
        'scope':'Controller-private evidence index. Query counts alone do not prove useful reasoning or improvement. Review commands, proposals, code diffs, replay and paired live outcomes. Do not publish this audit to agent workspaces.'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    value = audit(args.output.resolve())
    destination = args.output/'audit/mechanism_index.json'
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(value, indent=2)+'\n')
    print(json.dumps({k:value[k] for k in ('status','task_count','completed_count','missing_completed_library_updates')}))
