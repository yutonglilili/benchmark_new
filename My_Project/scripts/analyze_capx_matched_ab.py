"""Summarize existing matched CAP-X evidence without changing experiments."""
import argparse
import ast
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import re
import time


def stats(values):
    values = sorted(values)
    if not values:
        return {'n': 0}
    def quantile(q):
        i = (len(values)-1)*q
        lo = int(i)
        return values[lo] + (values[min(lo+1,len(values)-1)]-values[lo])*(i-lo)
    return dict(n=len(values), mean=sum(values)/len(values), p50=quantile(.5),
                p95=quantile(.95), maximum=max(values), total=sum(values))


def analyze(root):
    pool_events=[]
    for line in (root/'pool.events.jsonl').read_text().splitlines():
        try:pool_events.append(json.loads(line))
        except ValueError:pass
    admissions={e['lease_id']:e for e in pool_events if e['event']=='acquire'}
    releases={e['lease_id']:e for e in pool_events if e['event']=='release'}
    snapshots = []
    for line in (root/'monitor.jsonl').read_text().splitlines():
        try:
            snapshots.append(json.loads(line))
        except ValueError:
            pass
    report = {'time':time.time(), 'groups':{}, 'limitations':[
        'First round uses one held-out seed per task; eight paired tasks, not a final benchmark.',
        'No low-concurrency control: cannot attribute quality differences causally to pressure.',
        'API call time includes pool admission; subtract observed queue time for approximate service time.',
        'Latency distributions cover completed audit records; in-flight requests are censored.',
        'Shared node1 perception and Aspire simulator activity may affect elapsed time.',
        'Thinking token usage is not separately reported by the current provider.']}
    for budget in [8192,6144]:
        name=f'medium_{budget}'
        folder=root/name
        reasons=Counter(); finishes=Counter(); durations=[]; api=[]; queues=[]; service=[]
        inputs=[]; outputs=[]; errors=[]
        for f in (folder/'harness').glob('*/response.json'):
            try:
                d=json.loads(f.read_text())
            except ValueError:
                continue
            reasons[d.get('terminal_reason')]+=1
            durations.append(d.get('duration_ms',0)/1000)
            if d.get('is_error'):
                errors.append({'path':str(f), 'reason':d.get('terminal_reason'), 'detail':str(d.get('result'))[:500]})
            for c in d.get('api_calls',[]):
                api.append(c['seconds']);finishes[str(c.get('finish',{}).get('kind'))]+=1
            usage=d.get('usage',{})
            if usage.get('input_tokens') is not None: inputs.append(usage['input_tokens'])
            if usage.get('output_tokens') is not None: outputs.append(usage['output_tokens'])
            q=[]
            for line in f.with_suffix('.events.jsonl').read_text().splitlines():
                row=json.loads(line)
                if row.get('type')=='pool_route':q.append(row['queue_seconds'])
            queues.extend(q)
            if len(q)==len(d.get('api_calls',[])):
                service.extend(max(0,c['seconds']-wait) for c,wait in zip(d['api_calls'],q))
        pool_samples=[s.get('pool',{}).get('pools',{}).get(name) for s in snapshots]
        pool_samples=[s for s in pool_samples if s]
        logs=[]
        for f in sorted((folder/'results').glob('*/seed_9/pilot.log')):
            t=f.read_text(errors='replace')
            markers=Counter(re.findall(r'TimeoutError|SyntaxError|NameError|TypeError|CUDA out of memory|Harness timeout|Task Completed: True|Task Completed: False',t))
            logs.append(dict(task=f.parent.parent.name, markers=dict(markers), bytes=len(t),
                candidate_ok=t.count('ok=True'), candidate_failed=t.count('ok=False'),
                trial_retry_attempts=[int(v) for v in re.findall(r'Trial 1 timed out \(attempt (\d+)/3\)\. Retrying',t)],
                trial_watchdog_1500_seen='exceeded 1500 seconds' in t,
                terminal_trial_timeout='Trial 1 timed out after 1500 seconds' in t))
        jobs=[]
        for f in folder.glob('slot_*.json'):jobs.extend(json.loads(f.read_text()))
        results=[]; task_summary=[]
        for f in (folder/'results').rglob('benchmark_results.json'):
            try:
                d=json.loads(f.read_text())
            except ValueError:
                continue
            results.append({'path':str(f),'result':d})
            for task_id,task in d['tasks'].items():
                job=next((j for j in jobs if j['task']==task_id),{})
                trace=f.parent/'tool_trace.jsonl'
                operations=[json.loads(line) for line in trace.read_text().splitlines()] if trace.exists() else []
                intervals=[]
                by_tool=Counter();tool_failures=Counter()
                for op in operations:
                    duration=op.get('duration_s',0)
                    by_tool[op['tool_id']]+=duration
                    if op.get('failure_code'):tool_failures[op['failure_code']]+=1
                    if op.get('started_at'):
                        start=datetime.fromisoformat(op['started_at']).timestamp()
                        intervals.append((start,start+duration))
                merged=[]
                for start,end in sorted(intervals):
                    if merged and start<=merged[-1][1]:merged[-1][1]=max(end,merged[-1][1])
                    else:merged.append([start,end])
                tool_seconds=sum(end-start for start,end in merged)
                summaries='\n'.join(p.read_text(errors='replace') for p in f.parent.glob('trial_*/summary.txt'))
                code_files=list(f.parent.glob('trial_*/code.py'))
                syntax_errors=[]
                for code_file in code_files:
                    try:ast.parse(code_file.read_text())
                    except SyntaxError as exc:syntax_errors.append(dict(path=str(code_file),message=str(exc)))
                exception_lines=sorted(set(re.findall(r'^[\w.]+(?:Error|Exception):[^\n]*',summaries,re.MULTILINE)))
                task_summary.append(dict(task=task_id,success=task['success_count'],
                    reward=task['average_reward'],execution_success=task.get('execution_success_count'),
                    trial_seconds=d['elapsed_time_s'],process_seconds=job.get('seconds'),
                    startup_and_teardown_seconds=job.get('seconds',d['elapsed_time_s'])-d['elapsed_time_s'],
                    tool_wall_union_seconds=tool_seconds,tool_seconds_by_name=dict(by_tool),
                    tool_failures=dict(tool_failures),
                    final_code_files=len(code_files),final_code_syntax_errors=syntax_errors,
                    recorded_exception_lines=exception_lines,
                    termination_guard_seen='Robot motion is disabled after termination' in summaries,
                    trials=task['trials']))
        model_peaks=Counter()
        for s in snapshots:
            for endpoint in json.loads((root/'plan.json').read_text())['groups'][0 if budget==8192 else 1]['endpoints']:
                metrics=s.get('model_metrics',{}).get(endpoint,[])
                if not isinstance(metrics,list):continue
                for line in metrics:
                    key=line.split('{',1)[0]
                    if key in ['vllm:num_requests_waiting','vllm:kv_cache_usage_perc','vllm:num_preemptions_total']:
                        model_peaks[key]=max(model_peaks[key],float(line.rsplit(' ',1)[1]))
        interrupted=[]
        for lease_id,release in releases.items():
            admission=admissions.get(lease_id)
            if admission and admission['pool']==name and release['status']!='completed':
                interrupted.append(dict(lease_id=lease_id,status=release['status'],
                    acquired_at=admission['time'],released_at=release['time'],
                    held_seconds=release['time']-admission['time'],queue_seconds=admission['queue_seconds']))
        report['groups'][name]=dict(terminal_reasons=dict(reasons),finish_kinds=dict(finishes),
            noncompleted_pool_releases=interrupted,
            sessions_without_response=len([f for f in (folder/'harness').glob('capx-*') if not (f/'response.json').exists()]),
            invocation_seconds=stats(durations),api_including_queue_seconds=stats(api),
            admitted_queue_seconds=stats(queues), approximate_service_seconds=stats(service),
            input_tokens=stats(inputs),output_tokens=stats(outputs),errors=errors,
            peak_sampled_pending=max([s['pending'] for s in pool_samples],default=0),
            peak_sampled_active=max([sum(b['active'] for b in s['backends']) for s in pool_samples],default=0),
            model_sampled_peaks=dict(model_peaks),
            task_logs=logs,finished_jobs=jobs,benchmark_results=results,task_summary=task_summary)
    left={t['task']:t for t in report['groups']['medium_8192']['task_summary']}
    right={t['task']:t for t in report['groups']['medium_6144']['task_summary']}
    report['paired_tasks']=[dict(task=t,medium8192=left[t],medium6144=right[t]) for t in sorted(left.keys() & right.keys())]
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('root',type=Path);a=p.parse_args()
    report=analyze(a.root.resolve())
    (a.root/'analysis.json').write_text(json.dumps(report,indent=2))
    for name,g in report['groups'].items():
        print(name,json.dumps({k:v for k,v in g.items() if k not in ['task_logs','benchmark_results','errors','task_summary']}))
