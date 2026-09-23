"""Attribute immutable Harness sessions by exact task instruction and union time intervals."""
import argparse
import ast
from collections import Counter
from datetime import datetime
import json
from pathlib import Path


def union_seconds(intervals):
    merged=[]
    for start,end in sorted(intervals):
        if end<start:
            raise ValueError('Negative timing interval')
        if merged and start<=merged[-1][1]:
            merged[-1][1]=max(merged[-1][1],end)
        else:
            merged.append([start,end])
    return sum(end-start for start,end in merged)


def analyze(root):
    plan=json.loads((root/'plan.json').read_text())
    releases={}
    for line in (root/'pool.events.jsonl').read_text().splitlines():
        try:entry=json.loads(line)
        except ValueError:continue
        if entry['event']=='release':releases[entry['lease_id']]=entry
    goals={}
    for task in plan['tasks']:
        tree=ast.parse(Path(task['task_file']).read_text())
        for node in ast.walk(tree):
            if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='instruction' for t in node.targets):
                goals[task['task_id']]=ast.literal_eval(node.value)['default'].lower().rstrip('.')
    assert len(goals)==8 and len(set(goals.values()))==8
    groups={}
    for group in plan['groups']:
        folder=root/group['name'];by_task={task:dict(intervals=[],session_count=0,calls=0,input_tokens=0,output_tokens=0) for task in goals}
        unmatched=[];unfinished=[];methods=Counter()
        for path in (folder/'harness').glob('*/response.events.jsonl'):
            events=[]
            for line in path.read_text().splitlines():
                try:events.append(json.loads(line))
                except ValueError:pass
            user=[e['event'] for e in events if e.get('type')=='event' and e['event']['type']=='user/message']
            if not user:
                unfinished.append(str(path));continue
            message=' '.join(b.get('text','') for e in user for b in e['data']['content']).lower()
            hits=[task for task,goal in goals.items() if goal in message]
            if len(hits)!=1:
                unmatched.append(dict(path=str(path),hits=hits));continue
            task=hits[0];row=by_task[task];row['session_count']+=1
            end=[e['event']['time']/1000 for e in events if e.get('type')=='event' and e['event']['type']=='turn/end']
            if not end:
                routes=[e for e in events if e.get('type')=='pool_route']
                released=[releases[e['lease_id']] for e in routes if e['lease_id'] in releases]
                if released and any(e['status']!='completed' for e in released):
                    end=[max(e['time'] for e in released)]
                    methods['interrupted_end_bounded_by_pool_release']+=1
                else:
                    unfinished.append(str(path));continue
            row['intervals'].append((user[0]['time']/1000,max(end)))
            response=path.with_name('response.json')
            if response.exists():
                d=json.loads(response.read_text());row['calls']+=len(d.get('api_calls',[]))
                row['input_tokens']+=d.get('usage',{}).get('input_tokens') or 0
                row['output_tokens']+=d.get('usage',{}).get('output_tokens') or 0
            methods['exact_instruction_match']+=1
        results={}
        for task,row in by_task.items():
            tools=[]
            for path in (folder/'results'/task).glob('*/seed_9/tool_trace.jsonl'):
                for line in path.read_text().splitlines():
                    try:d=json.loads(line)
                    except ValueError:continue
                    if d.get('started_at') and d.get('duration_s') is not None:
                        start=datetime.fromisoformat(d['started_at']).timestamp();tools.append((start,start+d['duration_s']))
            intervals=row.pop('intervals')
            results[task]={**row,'harness_turn_wall_union_seconds':union_seconds(intervals),
                'tool_wall_union_seconds':union_seconds(tools),
                'harness_and_tool_wall_union_seconds':union_seconds(intervals+tools),
                'harness_tool_overlap_seconds':union_seconds(intervals)+union_seconds(tools)-union_seconds(intervals+tools)}
        groups[group['name']]=dict(tasks=results,unmatched=unmatched,unfinished_or_interrupted=unfinished,methods=dict(methods))
    return dict(groups=groups,notes=[
        'Task attribution uses exact unique instruction text, not filename guesses.',
        'Harness wall time is the union of user/message to turn/end intervals; includes queue, inference, SDK work, and excludes process startup before user/message.',
        'All retries are included. Tool wall time includes perception, planning and simulator execution.',
        'Interrupted sessions use an observed noncompleted pool release as an end bound; other unfinished sessions are excluded.',
        'Concurrent candidate durations are unioned, never summed as task wall time.'])


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('root',type=Path);a=p.parse_args()
    d=analyze(a.root);(a.root/'task_timing.json').write_text(json.dumps(d,indent=2))
    for name,g in d['groups'].items():
        print(name,'unmatched',len(g['unmatched']),'unfinished',len(g['unfinished_or_interrupted']))
        for task,row in g['tasks'].items():print(task,row)
