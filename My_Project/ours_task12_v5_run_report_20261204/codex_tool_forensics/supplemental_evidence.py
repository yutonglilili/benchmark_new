"""Compare retained self-test snapshots and native context windows, without running code."""
from collections import Counter, defaultdict
from pathlib import Path
import csv
import hashlib
import json

HERE=Path(__file__).resolve().parent
BASE=Path('/data-training/lyt/outputs/ours_task12_v5_2gpu3workers_i1_o2_contractfix_20261204_021603')
PRIOR=BASE/'analysis_report_20261204_144812'
sources={}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path):
    raw=Path(path).read_bytes();sources[str(path)]=sha(raw)
    return json.loads(raw)


def rows(path):
    with Path(path).open(encoding='utf-8-sig') as stream:
        return list(csv.DictReader(stream))


def export(name,values):
    fields=list(dict.fromkeys(key for value in values for key in value))
    with (HERE/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fields);writer.writeheader()
        for value in values:
            writer.writerow({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v for k,v in value.items()})


def identity(value):
    return sha(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode())


def decode(value):
    if isinstance(value,dict):
        kind=value.get('__ours_type__')
        if kind in ('dict','list','tuple'):
            return decode(value['items'])
        return {k:decode(v) for k,v in value.items()}
    if isinstance(value,list):
        return [decode(v) for v in value]
    return value


tools=rows(HERE/'tool_calls.csv')
responses=rows(HERE/'response_operations.csv')
tests=rows(HERE/'self_test_invocations.csv')
snapshots=[]
for original in rows(PRIOR/'self_tests.csv'):
    path=Path(original['path']);root=path.parent
    summary=read(path);index=read(root/'index.json')
    code_hashes=Counter()
    for request_path in sorted(root.glob('calls/*/input/request.json')):
        request=read(request_path)
        code=request_path.with_name('submitted.py')
        raw=code.read_bytes();sources[str(code)]=sha(raw)
        code_hashes[(request.get('mode','unspecified'),sha(raw))]+=1
    semantic_records=[{k:v for k,v in record.items() if k not in ('detail_file','message')}
                      for record in index['records']]
    worker_codes=[dict(mode=key[0],sha256=key[1],count=value) for key,value in sorted(code_hashes.items())]
    mtime=path.stat().st_mtime
    possible=[call for call in tools if call['stage']==original['stage'] and int(call['self_test_invocations']) and
              float(call['started_at_ms'])/1000-1 <=mtime<=float(call['completed_at_ms'])/1000+1]
    candidate_file=root/'candidates.json'
    candidate_scores=decode(read(candidate_file)) if candidate_file.exists() else None
    snapshots.append(dict(stage=original['stage'],directory=root.name,path=str(root),
        matched_tool_ordinal=int(possible[0]['ordinal']) if len(possible)==1 else None,
        matched_response_sequence=int(possible[0]['response_sequence']) if len(possible)==1 else None,
        matching_basis='summary mtime inside native tool interval' if len(possible)==1 else 'unmatched',
        state=summary['state'],counts=summary['counts'],ready_true=summary.get('ready_true'),
        normalized_index_sha256=identity(semantic_records),
        worker_source_multiset_sha256=identity(worker_codes),worker_sources=worker_codes,
        worker_call_count=sum(code_hashes.values()),candidate_scores=candidate_scores))
export('self_test_snapshot_comparison',snapshots)
repeats=[];groups=defaultdict(list)
for row in snapshots:
    groups[row['stage'],row['normalized_index_sha256'],row['worker_source_multiset_sha256']].append(row)
for (stage,index_key,code_key),group in groups.items():
    if len(group)>1:
        group.sort(key=lambda r:r['matched_response_sequence'])
        repeats.append(dict(stage=stage,identical_runs=len(group),extra_runs=len(group)-1,
            response_sequences=[r['matched_response_sequence'] for r in group],
            tool_ordinals=[r['matched_tool_ordinal'] for r in group],
            directories=[r['directory'] for r in group],normalized_index_sha256=index_key,
            worker_source_multiset_sha256=code_key,
            caveat='Same submitted.py snapshot multiset and normalized per-check results. This does not certify all external dependencies or counterfactual uselessness.'))
export('identical_self_test_groups',repeats)

windows=[]
for (stage,window) in sorted({(r['stage'],int(r['window'])) for r in responses}):
    group=[r for r in responses if r['stage']==stage and int(r['window'])==window]
    ordinary=[r for r in group if r['response_kind']!='compaction']
    calls=[r for r in tools if r['stage']==stage and int(r['window'])==window]
    windows.append(dict(stage=stage,window=window,responses=len(group),ordinary_responses=len(ordinary),
        first_response=int(group[0]['response_sequence']),last_response=int(group[-1]['response_sequence']),
        first_ordinary_input_tokens=int(ordinary[0]['input_tokens']) if ordinary else None,
        last_ordinary_input_tokens=int(ordinary[-1]['input_tokens']) if ordinary else None,
        max_input_tokens=max(int(r['input_tokens']) for r in group),
        tool_calls=len(calls),tool_output_utf8_bytes=sum(int(r['output_utf8_bytes']) for r in calls)))
export('context_windows',windows)
transitions=[]
for c in rows(HERE/'compactions.csv'):
    group=[r for r in responses if r['stage']==c['stage']]
    position=next(i for i,r in enumerate(group) if r['response_id']==c['compaction_response_id'])
    before=group[position-1] if position else None
    after=group[position+1] if position+1<len(group) else None
    current=group[position]
    transitions.append(dict(stage=c['stage'],response_sequence=int(current['response_sequence']),ordinal=c['ordinal'],
        compaction_response_id=current['response_id'],
        previous_response_input_tokens=int(before['input_tokens']) if before else None,
        compaction_input_tokens=int(current['input_tokens']),compaction_cached_input_tokens=int(current['cached_input_tokens']),
        compaction_output_tokens=int(current['output_tokens']),
        next_response_input_tokens=int(after['input_tokens']) if after else None,
        next_response_sequence=int(after['response_sequence']) if after else None))
export('compaction_transitions',transitions)

time_rows=[]
prior=read(PRIOR/'summary.json')
for stage in prior['stages']:
    selected=sorted((float(r['started_at_ms'])/1000,float(r['completed_at_ms'])/1000)
                    for r in tools if r['stage']==stage['stage'])
    union=[]
    for start,end in selected:
        if union and start<=union[-1][1]:
            union[-1][1]=max(end,union[-1][1])
        else:
            union.append([start,end])
    tool_seconds=sum(end-start for start,end in union)
    time_rows.append(dict(stage=stage['stage'],role=stage['role'],stage_budget_used_seconds=stage['budget_used_seconds'],
        tool_interval_union_seconds=tool_seconds,tool_interval_sum_seconds=sum(end-start for start,end in selected),
        outside_tool_intervals_seconds=stage['budget_used_seconds']-tool_seconds,
        outside_tool_intervals_note='Includes model generation/network/coordination; not pure model compute time.'))
export('stage_tool_time_partition',time_rows)
export('stderr_diagnostics',[r for r in tools if json.loads(r['diagnostic_exception_types'])])

summary=dict(self_test_snapshot_rows=len(snapshots),matched_snapshots=sum(r['matched_tool_ordinal'] is not None for r in snapshots),
    identical_self_test_groups=repeats,context_windows=len(windows),
    stderr_exception_calls=sum(bool(json.loads(r['diagnostic_exception_types'])) for r in tools),
    stderr_exception_with_zero_shell_rc=sum(bool(json.loads(r['diagnostic_exception_types'])) and r['returncode']=='0' for r in tools))
(HERE/'supplemental_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
(HERE/'supplemental_source_checksums.json').write_text(json.dumps(sources,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(summary,ensure_ascii=False,indent=2))
