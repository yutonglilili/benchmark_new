"""Offline Host/CLI snapshot, compaction-window and interval reconciliation."""
from collections import Counter,defaultdict
from pathlib import Path
import csv,json,hashlib
HERE=Path(__file__).resolve().parent;PRIOR=HERE.parent;SOURCES={};TABLES={}
def read(path):
 raw=Path(path).read_bytes();SOURCES[str(path)]=hashlib.sha256(raw).hexdigest();return json.loads(raw)
def rows(name,root=HERE):
 p=root/(name+'.csv');SOURCES[str(p)]=hashlib.sha256(p.read_bytes()).hexdigest()
 with p.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def export(name,values):
 TABLES[name]=len(values);keys=list(dict.fromkeys(k for v in values for k in v))
 with (HERE/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=keys);w.writeheader();w.writerows({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v for k,v in r.items()} for r in values)
def identity(value):return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
responses=rows('response_operations');tools=rows('tool_calls');tests=rows('self_test_invocations');outputs={r['call_id']:json.loads(r['output']) for r in map(json.loads,(HERE/'tool_outputs.jsonl').read_text().splitlines())}
snapshots=[]
for original in rows('self_tests',PRIOR):
 receipt=read(original['receipt_path']);summary=read(original['path']);root=Path(original['path']).parent;codes=Counter()
 for request in (root/'calls').glob('*/input/request.json'):
  req=read(request);source=request.with_name('submitted.py');raw=source.read_bytes();SOURCES[str(source)]=hashlib.sha256(raw).hexdigest();codes[(req['mode'],hashlib.sha256(raw).hexdigest())]+=1
 matches=[t for t in tests if t.get('invocation_kind')=='Host_authoritative' and t.get('source_version')==original['source_version']]
 snapshots.append(dict(stage=original['stage'],role=original['role'],path=str(root),source_version=original['source_version'],binding_sha256=identity(receipt['binding']),matched_tool_ordinal=int(matches[0]['ordinal']) if len(matches)==1 else None,matched_response_sequence=int(matches[0]['response_sequence']) if len(matches)==1 else None,state=original['state'],passed=original['passed']=='True',worker_sources=[dict(mode=k[0],sha256=k[1],count=n) for k,n in codes.items()],worker_call_count=sum(codes.values()),counts=summary.get('counts',{})))
export('self_test_snapshot_comparison',snapshots)
groups=defaultdict(list)
for r in snapshots:groups[r['stage'],r['source_version']].append(r)
export('identical_self_test_groups',[dict(stage=k[0],binding_version=k[1],identical_runs=len(v),extra_runs=len(v)-1,response_sequences=[r['matched_response_sequence'] for r in v],caveat='Matches full Host binding including fixtures, all relevant source, inputs, validator and execution semantics.') for k,v in groups.items() if len(v)>1])
windows=[]
for stage,window in sorted({(r['stage'],int(r['window'])) for r in responses}):
 rr=[r for r in responses if r['stage']==stage and int(r['window'])==window];cc=[r for r in tools if r['stage']==stage and int(r['window'])==window];ordinary=[r for r in rr if r['response_kind']!='compaction']
 windows.append(dict(stage=stage,window=window,responses=len(rr),ordinary_responses=len(ordinary),first_response=int(rr[0]['response_sequence']),last_response=int(rr[-1]['response_sequence']),first_ordinary_input_tokens=int(ordinary[0]['input_tokens']) if ordinary else None,last_ordinary_input_tokens=int(ordinary[-1]['input_tokens']) if ordinary else None,max_input_tokens=max(int(r['input_tokens']) for r in rr),tool_calls=len(cc),tool_output_utf8_bytes=sum(int(r['output_utf8_bytes']) for r in cc)))
export('context_windows',windows);transitions=[]
for c in rows('compactions'):
 rr=[r for r in responses if r['stage']==c['stage']];i=next(i for i,r in enumerate(rr) if r['response_id']==c['compaction_response_id']);before=rr[i-1] if i else None;after=rr[i+1] if i+1<len(rr) else None;r=rr[i]
 transitions.append(dict(stage=c['stage'],response_sequence=int(r['response_sequence']),ordinal=c['ordinal'],compaction_response_id=r['response_id'],previous_response_input_tokens=int(before['input_tokens']) if before else None,compaction_input_tokens=int(r['input_tokens']),compaction_cached_input_tokens=int(r['cached_input_tokens']),compaction_output_tokens=int(r['output_tokens']),next_response_input_tokens=int(after['input_tokens']) if after else None,next_response_sequence=int(after['response_sequence']) if after else None))
export('compaction_transitions',transitions)
time_rows=[]
for stage in read(PRIOR/'summary.json')['stages']:
 spans=sorted((float(r['started_at_ms'])/1000,float(r['completed_at_ms'])/1000) for r in tools if r['stage']==stage['stage']);merged=[]
 for a,b in spans:
  if merged and a<=merged[-1][1]:merged[-1][1]=max(b,merged[-1][1])
  else:merged.append([a,b])
 total=sum(b-a for a,b in merged);time_rows.append(dict(stage=stage['stage'],role=stage['role'],stage_budget_used_seconds=stage['budget_used_seconds'],tool_interval_union_seconds=total,tool_interval_sum_seconds=sum(b-a for a,b in spans),outside_tool_intervals_seconds=stage['budget_used_seconds']-total,outside_tool_intervals_note='Includes generation/network/orchestration; not pure model compute.'))
export('stage_tool_time_partition',time_rows);export('stderr_diagnostics',[r for r in tools if json.loads(r['diagnostic_exception_types'])])
cli=[]
for t in tests:
 if t.get('invocation_kind')=='Host_authoritative':continue
 out=outputs[t['call_id']];text=out.get('stdout','');stderr=out.get('stderr','');exit_lines=__import__('re').findall(r'(?m)^exit=(\d+)\s*$',text);state_fragments=__import__('re').findall(r'\{[^\n]*"state"\s*:\s*"[^\n]+',text)
 cli.append(dict(**t,confirmed_execution=bool(t['observed_states']!='[]' or 'self_test.py' in stderr or 'outputs/self_test/' in stderr),printed_exit_codes=exit_lines,stderr=stderr,output_state_fragments=state_fragments,authoritative=False,note='Shell rc may be masked by echo/tail. Default-output FileExistsError is a failed CLI attempt; no new successful check is inferred.'))
export('cli_self_test_attempts',cli)
summary=dict(host_snapshot_rows=len(snapshots),matched_host_snapshots=sum(r['matched_tool_ordinal'] is not None for r in snapshots),identical_host_binding_groups=sum(len(v)>1 for v in groups.values()),context_windows=len(windows),host_tool_invocations=sum(t.get('invocation_kind')=='Host_authoritative' for t in tests),cli_attempts=len(cli),confirmed_cli_attempts=sum(r['confirmed_execution'] for r in cli),stderr_exception_calls=sum(bool(json.loads(r['diagnostic_exception_types'])) for r in tools),stderr_exception_with_zero_shell_rc=sum(bool(json.loads(r['diagnostic_exception_types'])) and r['returncode']=='0' for r in tools),tables=TABLES,limits='Read paths are static attempts, not OS opens. Only immutable input content/direct pagination can confirm full returns. Host pass keys include fixtures and dependencies; changes are not called unchanged reruns. No arbitrary-code proof or per-tool token attribution.')
(HERE/'supplemental_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2));(HERE/'supplemental_source_checksums.json').write_text(json.dumps(SOURCES,indent=2));print(json.dumps(summary))
