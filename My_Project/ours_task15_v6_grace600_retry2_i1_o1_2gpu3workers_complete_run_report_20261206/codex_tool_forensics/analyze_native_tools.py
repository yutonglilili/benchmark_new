"""Read native Codex tool records only; never execute a recorded command."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
import ast
import csv
import hashlib
import json
import os
import re
import shlex

HERE = Path(__file__).resolve().parent
BASE = Path('/data-training/lyt/outputs/ours_task15_v6_grace600_retry2_i1_o1_2gpu3workers_full_20261206_013150')
PRIOR = HERE.parent
RUN = BASE / 'execution'
SOURCES = {}
TABLES = {}


def digest(value):
    return hashlib.sha256(value).hexdigest()


def read(path):
    raw = Path(path).read_bytes()
    SOURCES[str(path)] = digest(raw)
    return json.loads(raw)


def csv_read(path):
    SOURCES[str(path)] = digest(Path(path).read_bytes())
    with Path(path).open(encoding='utf-8-sig') as stream:
        return list(csv.DictReader(stream))


def export(name, rows):
    TABLES[name] = len(rows)
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with (HERE / (name+'.csv')).open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v for k,v in row.items()})


def save(name, value):
    (HERE/name).write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')


def seconds(value):
    return datetime.fromisoformat(value.replace('Z','+00:00')).timestamp()


def role(stage):
    return 'A12' if stage.endswith('/analysis') else 'A5' if stage.endswith('/maintenance') else 'A4' if stage.endswith('/programs') else 'A3'


def norm_path(path, cwd, workspace):
    if not isinstance(path,str) or not path or '$' in path or '\n' in path:
        return None
    absolute = os.path.normpath(path if path.startswith('/') else str(cwd/path))
    if absolute == str(workspace):
        return '.'
    if absolute.startswith(str(workspace)+'/'):
        return absolute[len(str(workspace))+1:]
    return absolute


def existing_file(path):
    try:
        return path.is_file()
    except OSError:
        return False


def tokenize(command):
    lexer = shlex.shlex(command,posix=True,punctuation_chars=';&|<>\n')
    lexer.whitespace = ' \t\r'
    lexer.whitespace_split = True
    lexer.commenters = ''
    return list(lexer)


def static_io(command, workspace, out):
    """Literal references are attempts, not an OS read audit. Loops are not expanded."""
    refs, writes, python_sources, parse_notes = [], [], [], []
    cwd = workspace
    # Remove heredoc bodies from shell parsing; parse only Python bodies executed inline.
    pattern = re.compile(r'(?m)^([^\n]*?)<<\s*[\'\"]?(\w+)[\'\"]?[^\n]*\n(.*?)^\2[ \t]*(?:\n|$)', re.S)
    def heredoc(match):
        prefix, delimiter, body = match.groups()
        if re.search(r'\bpython(?:3(?:\.\d+)?)?\b',prefix):
            python_sources.append(body)
        target = re.search(r'>\s*([^\s<>]+)',prefix)
        if target:
            writes.append(target[1].strip('\'\"'))
        return prefix+' __HEREDOC__\n'
    shell = pattern.sub(heredoc,command)
    try:
        tokens = tokenize(shell)
    except ValueError as error:
        parse_notes.append('shell_tokenize:'+str(error))
        tokens = []
    segments, current = [], []
    for token in tokens:
        if token in ('&&','||',';','|','&') or not token.strip('\n'):
            if current:
                segments.append(current)
            current=[]
        else:
            current.append(token)
    if current:
        segments.append(current)
    for segment in segments:
        while segment and re.match(r'^[A-Za-z_][A-Za-z_0-9]*=',segment[0]):
            segment=segment[1:]
        if not segment:
            continue
        name=Path(segment[0]).name
        if name=='cd' and len(segment)>1:
            target=Path(os.path.normpath(str(cwd/segment[1]))) if not segment[1].startswith('/') else Path(segment[1])
            # The host can confirm immutable workspace directories, not private /tmp mounts.
            if target.is_relative_to(workspace) and target.is_dir():
                cwd=target
            elif target.is_relative_to(Path('/tmp')):
                cwd=target
            continue
        if name in ('python','python3','python3.11') and '-c' in segment:
            at=segment.index('-c')
            if at+1<len(segment):
                python_sources.append(segment[at+1])
        method=None
        if name in ('cat','head','tail','sed','grep','rg','wc','diff','cmp'):
            method=name
        if name=='sed' and any(token=='-i' or token.startswith('-i') for token in segment[1:]):
            target=norm_path(segment[-1],cwd,workspace)
            if target:
                writes.append(target)
            method=None
        if method:
            # Literal existing path operands only. No guessing a grep pattern as a path.
            for index,token in enumerate(segment[1:],1):
                if segment[index-1] in ('>','>>'):
                    continue
                if token.startswith('-') or token in ('>','>>','<','2','1','__HEREDOC__'):
                    continue
                path=norm_path(token,cwd,workspace)
                if not path:
                    continue
                file=workspace/path
                if '*' in token or '?' in token or '[' in token:
                    if '/' in token or re.search(r'\.(?:json|jsonl|py|txt|md)$',token):
                        refs.append(dict(path=path,method=method,scope='glob_pattern',full_requested=method=='cat',query_argv=segment))
                elif existing_file(file) or (path.startswith(('/tmp/','outputs/','inputs/')) and re.search(r'\.(?:json|jsonl|py|txt|md|log)$',token)):
                    argv=[norm_path(x,cwd,workspace) if x==token else x for x in segment]
                    refs.append(dict(path=path,method=method,scope='literal_path',full_requested=method=='cat',query_argv=argv))
        for index,token in enumerate(segment):
            if token in ('>','>>') and index+1<len(segment):
                target=norm_path(segment[index+1],cwd,workspace)
                if target:
                    writes.append(target)
        if name in ('cp','mv','install') and len(segment)>2:
            target=norm_path(segment[-1],cwd,workspace)
            if target:
                writes.append(target)
    dynamic=0
    for source in python_sources:
        try:
            tree=ast.parse(source)
        except SyntaxError:
            parse_notes.append('python_source_not_parseable')
            continue
        bindings={}
        def text(node):
            if isinstance(node,ast.Constant) and isinstance(node.value,str):
                return node.value
            if isinstance(node,ast.Name):
                return bindings.get(node.id)
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='Path' and node.args:
                return text(node.args[0])
            if isinstance(node,ast.BinOp) and isinstance(node.op,(ast.Add,ast.Div)):
                left,right=text(node.left),text(node.right)
                if left is not None and right is not None:
                    return left+right if isinstance(node.op,ast.Add) else str(Path(left)/right)
            return None
        for node in ast.walk(tree):
            if isinstance(node,ast.Assign):
                value=text(node.value)
                for target in node.targets:
                    if isinstance(target,ast.Name) and value is not None:
                        bindings[target.id]=value
        for node in ast.walk(tree):
            if not isinstance(node,ast.Call):
                continue
            function=node.func
            path=None; method=None; writing=False
            if isinstance(function,ast.Name) and function.id=='open' and node.args:
                path=text(node.args[0]);method='python_open'
                mode=text(node.args[1]) if len(node.args)>1 else next((text(k.value) for k in node.keywords if k.arg=='mode'),'r')
                writing=bool(mode and any(letter in mode for letter in 'wax+'))
            elif isinstance(function,ast.Attribute) and function.attr in ('read_text','read_bytes','write_text','write_bytes','open'):
                path=text(function.value);method='python_'+function.attr
                writing=function.attr.startswith('write')
                if function.attr=='open' and node.args:
                    mode=text(node.args[0]);writing=bool(mode and any(letter in mode for letter in 'wax+'))
            if method:
                if path is None:
                    dynamic+=1
                    if writing:
                        writes.append('<dynamic Python write>')
                else:
                    normalized=norm_path(path,cwd,workspace)
                    if normalized:
                        if writing:
                            writes.append(normalized)
                        else:
                            refs.append(dict(path=normalized,method=method,scope='literal_path',full_requested=True))
    output_text=out.get('content') if isinstance(out.get('content'),str) else out.get('stdout','')
    result=[];seen=set()
    for ref in refs:
        key=(ref['path'],ref['method'])
        if key in seen:
            continue
        seen.add(key)
        ref=dict(ref, full_content_verified_in_output=False,full_content_bytes=None,current_input_sha256=None)
        candidate=workspace/ref['path']
        # Only immutable input bytes can establish the historical full-file output.
        if ref['path'].startswith('inputs/') and candidate.is_file() and ref['scope']=='literal_path':
            try:
                raw=candidate.read_bytes();content=raw.decode('utf-8')
            except (UnicodeError,OSError):
                pass
            else:
                ref['current_input_sha256']=digest(raw)
                if content and content in output_text and not out.get('truncated'):
                    ref['full_content_verified_in_output']=True
                    ref['full_content_bytes']=len(raw)
        result.append(ref)
    return result,sorted(set(writes)),dynamic,parse_notes


prior_rows=csv_read(PRIOR/'model_responses.csv')
prior_summary=read(PRIOR/'summary.json')
files={row['native_file']:row['stage'] for row in prior_rows}
expected={row['response_id']:row for row in prior_rows}
tools=[];responses=[];compactions=[];accesses=[];output_rows=[];validation_calls=[]
parse_issues=[];events_count=Counter();stage_tool_ids={};tool_counts=Counter()
for filename,stage in sorted(files.items(),key=lambda item:item[1]):
    raw=Path(filename).read_bytes();SOURCES[filename]=digest(raw)
    events=[json.loads(line) for line in raw.splitlines()]
    workspace=Path(next(e['payload']['cwd'] for e in events if e['type']=='turn_context'))
    calls={};outputs={};timings={};pending=[];local_responses=[];window=0;batch_items=[]
    for event in events:
        typ=event['type'];p=event['payload'];events_count[typ+':'+str(p.get('type',''))]+=1
        if typ=='compacted':
            compactions.append(dict(stage=stage,role=role(stage),ordinal=event['ordinal'],timestamp=event['timestamp'],
                compaction_response_id=p['compaction_response_id'],window_before=window,window_after=window+1,
                summary_chars=len(p.get('message','')),summary_sha256=digest(p.get('message','').encode()),
                replacement_history_items=len(p.get('replacement_history',[])),native_file=filename))
            window+=1
        elif typ=='event_msg' and p.get('type')=='item_completed' and p['item']['type']=='DynamicToolCall':
            timings[p['item']['id']]={key:p.get(key) for key in ('started_at_ms','completed_at_ms')}
        elif typ=='response_item':
            meta=event.get('metadata',{})
            item_kind=p.get('type')
            if item_kind in ('function_call','reasoning') or (item_kind=='message' and p.get('role')=='assistant'):
                batch_items.append(dict(history_sequence=meta.get('history_sequence'),sampled_through_sequence=meta.get('sampled_through_sequence')))
            if item_kind=='function_call':
                call_id=p['call_id'];arguments=json.loads(p['arguments'])
                assert call_id not in calls
                calls[call_id]=dict(stage=stage,role=role(stage),window=window,call_id=call_id,tool=p['name'],
                    arguments=arguments,ordinal=event['ordinal'],timestamp=event['timestamp'],
                    history_sequence=meta.get('history_sequence'),sampled_through_sequence=meta.get('sampled_through_sequence'),native_file=filename,
                    arguments_utf8_bytes=len(p['arguments'].encode()))
                pending.append(call_id)
            elif item_kind=='function_call_output':
                assert p['call_id'] not in outputs
                outputs[p['call_id']]=dict(output=p['output'],ordinal=event['ordinal'],timestamp=event['timestamp'],
                    history_sequence=meta.get('history_sequence'),window=window,
                    fallback_token_limit_override=meta.get('fallback_token_limit_override'))
        elif typ=='token_usage_record':
            rid=p['response_id'];u=p['usage'];assert rid in expected
            assert all(int(expected[rid][key])==u[key] for key in ('input_tokens','cached_input_tokens','output_tokens','total_tokens'))
            row=dict(stage=stage,role=role(stage),response_sequence=len(local_responses)+1,response_id=rid,
                ordinal=event['ordinal'],timestamp=event['timestamp'],window=window,**u,
                tool_call_count=len(pending),call_ids=list(pending),
                sampled_through_sequence=max((m['sampled_through_sequence'] for m in batch_items if m['sampled_through_sequence'] is not None),default=None),
                native_file=filename)
            for call_id in pending:
                calls[call_id]['response_id']=rid;calls[call_id]['response_sequence']=row['response_sequence']
            local_responses.append(row);pending=[];batch_items=[]
    assert not pending and set(calls)==set(outputs)==set(timings),(stage,len(calls),len(outputs),len(timings))
    compaction_ids={row['compaction_response_id'] for row in compactions if row['stage']==stage}
    for row in local_responses:
        row['response_kind']='compaction' if row['response_id'] in compaction_ids else 'tool_use' if row['tool_call_count'] else 'no_tool'
        if row['response_kind']=='compaction':
            assert row['tool_call_count']==0
    for call_id,call in calls.items():
        output=outputs[call_id];text=output['output'];out=json.loads(text);assert isinstance(out,dict)
        args=call.pop('arguments');command=args.get('command','');name=call['tool']
        timing=timings[call_id]
        refs=[];writes=[];dynamic=0;notes=[]
        if name=='bash':
            refs,writes,dynamic,notes=static_io(command,workspace,out)
        elif name=='read_file':
            path=norm_path(args['path'],workspace,workspace)
            full=out.get('start_line')==1 and out.get('next_line') is None and out.get('end_line')==out.get('total_lines')
            refs=[dict(path=path,method='read_file',scope='literal_path',full_requested=args.get('start_line',1)==1 and args.get('end_line') is None,
                full_content_verified_in_output=full,full_content_bytes=len(out.get('content','').encode()) if full else None,
                current_input_sha256=None,start_line=out.get('start_line'),end_line=out.get('end_line'),total_lines=out.get('total_lines'),next_line=out.get('next_line'))]
        elif name in ('write_file','edit_file') and out.get('ok'):
            writes=[norm_path(args['path'],workspace,workspace)]
        normalized=command.replace(str(workspace),'<WORKSPACE>').strip()
        # Exact repeated command apart from workspace spelling and surrounding whitespace.
        command_hash=digest(normalized.encode()) if command else None
        first=timing['started_at_ms'];last=timing['completed_at_ms']
        stderr=out.get('stderr','')
        exception=re.findall(r'(?m)^([A-Za-z_][A-Za-z_0-9]*(?:Error|Exception)):',stderr)
        nonzero=out.get('returncode') not in (None,0)
        self_matches=list(re.finditer(r'\bpython(?:3(?:\.\d+)?)?\s+(?:[^\s;&|]+/)?self_test\.py\s+(A12|A3|A4|A5)\b([^\n;&|]*)',command))
        possible_delivery_write=any(path and (path.startswith('outputs/submission') or '/outputs/submission' in path) for path in writes)
        external_python=bool(re.search(r'\bpython(?:3(?:\.\d+)?)?\s+(?!(?:inputs/)?self_test\.py\b)(?!-)[^\s;&|]+\.py\b',command))
        # Unknown external Python scripts can write indirectly; never certify their tail as write-free.
        possible_delivery_mutation=possible_delivery_write or '<dynamic Python write>' in writes or (name=='bash' and external_python)
        compact_args={key:value for key,value in args.items() if key not in ('content','old_text','new_text')}
        for key in ('content','old_text','new_text'):
            if key in args:
                compact_args[key+'_chars']=len(args[key]);compact_args[key+'_sha256']=digest(args[key].encode())
        call.update(command=command,arguments_summary=compact_args,command_sha256=command_hash,
            output_ordinal=output['ordinal'],output_timestamp=output['timestamp'],
            output_history_sequence=output['history_sequence'],output_window=output['window'],
            output_chars=len(text),output_utf8_bytes=len(text.encode()),output_sha256=digest(text.encode()),
            body_stdout_bytes=len(out.get('stdout','').encode()),body_content_bytes=len(out.get('content','').encode()),
            output_truncated=bool(out.get('truncated')),fallback_token_limit_override=output['fallback_token_limit_override'],
            started_at_ms=first,completed_at_ms=last,tool_wall_seconds=(last-first)/1000 if first is not None and last is not None else None,
            returncode=out.get('returncode'),ok=out.get('ok'),nonzero_returncode=nonzero,
            diagnostic_exception_types=exception,stderr_excerpt=stderr[:1000],
            explicit_read_references=len(refs),unresolved_dynamic_python_io=dynamic,parser_notes=notes,
            self_test_invocations=len(self_matches)+int(name=='self_test'),host_self_test=name=='self_test',cli_self_test_invocations=len(self_matches),write_paths=writes,
            possible_delivery_mutation=possible_delivery_mutation,external_script_unknown_writes=external_python,
            case_related=bool(re.search(r'\bcases?[/_]|prepared|load_case|load_prepared_case|\[.cases.\]',command)),
            test_report_related=bool(re.search(r'outputs/self_test|summary\.json|index\.json',command)),
            compile_check=bool(re.search(r'\bpy_compile\b|\bcompileall\b',command)))
        # First subsequent model response that can consume this output, according to native history sequence.
        later=[r for r in local_responses if r['ordinal']>output['ordinal']]
        consumed=next((r for r in later if r['window']==output['window'] and r['sampled_through_sequence'] is not None and
                       output['history_sequence'] is not None and r['sampled_through_sequence']>=output['history_sequence']),None)
        following=later[0] if later else None
        source=next(r for r in local_responses if r['response_id']==call['response_id'])
        call.update(first_next_response_id=following['response_id'] if following else None,
            first_next_input_tokens=following['input_tokens'] if following else None,
            first_next_input_delta=following['input_tokens']-source['input_tokens'] if following else None,
            first_history_confirmed_response_id=consumed['response_id'] if consumed else None,
            exact_output_token_count=None,
            output_token_note='Native receipt has response-level usage only; bytes are exact, individual tool-output tokens unavailable.')
        for ref in refs:
            accesses.append(dict(stage=stage,role=role(stage),response_id=call['response_id'],response_sequence=call['response_sequence'],
                call_id=call_id,ordinal=call['ordinal'],window=call['window'],**ref))
        for match in self_matches:
            # Some shell pipelines mask the test exit; report shell rc and JSON state separately.
            summary_states=re.findall(r'"state"\s*:\s*"([^"]+)"',out.get('stdout',''))
            validation_calls.append(dict(stage=stage,role=role(stage),response_id=call['response_id'],response_sequence=call['response_sequence'],
                call_id=call_id,ordinal=call['ordinal'],self_test_role=match[1],arguments=match[2].strip(),
                shell_returncode=out.get('returncode'),pipeline_may_mask_exit='|' in command,
                observed_states=summary_states,tool_wall_seconds=call['tool_wall_seconds']))
        if name=='self_test':
            validation_calls.append(dict(stage=stage,role=role(stage),response_id=call['response_id'],response_sequence=call['response_sequence'],call_id=call_id,ordinal=call['ordinal'],self_test_role=role(stage),arguments=args,invocation_kind='Host_authoritative',shell_returncode=None,pipeline_may_mask_exit=False,observed_states=[out.get('state')] if 'state' in out else [],passed=out.get('passed'),source_version=out.get('source_version'),tool_wall_seconds=call['tool_wall_seconds']))
        output_rows.append(dict(stage=stage,response_id=call['response_id'],call_id=call_id,tool=name,
            native_file=filename,function_call_ordinal=call['ordinal'],output_ordinal=output['ordinal'],output=text))
        tools.append(call)
    responses.extend(local_responses)

assert len(responses)==len(expected)==len({row['response_id'] for row in responses})
assert len(tools)==sum(row['tool_call_count'] for row in responses)
assert sum(row['input_tokens']+row['output_tokens'] for row in responses)==prior_summary['token_totals']['total_tokens']
by_response={row['response_id']:row for row in responses}
for response in responses:
    generated=[row for row in tools if row['response_id']==response['response_id']]
    consumed=[row for row in tools if row['first_next_response_id']==response['response_id']]
    response.update(tool_names=dict(Counter(row['tool'] for row in generated)),
        tool_output_utf8_bytes_generated=sum(row['output_utf8_bytes'] for row in generated),
        preceding_tool_output_bytes_before_response=sum(row['output_utf8_bytes'] for row in consumed),
        bash_count=sum(row['tool']=='bash' for row in generated),
        direct_read_file_count=sum(row['tool']=='read_file' for row in generated),
        explicit_read_references=sum(row['explicit_read_references'] for row in generated),
        self_test_invocations=sum(row['self_test_invocations'] for row in generated),
        tool_wall_seconds_sum=sum(row['tool_wall_seconds'] or 0 for row in generated))

repeated_commands=[]
groups=defaultdict(list)
for row in tools:
    if row['tool']=='bash':
        groups[row['stage'],row['command_sha256']].append(row)
for (stage,key),group in groups.items():
    if len(group)>1:
        repeated_commands.append(dict(stage=stage,role=role(stage),command_sha256=key,calls=len(group),
            redundant_occurrences=len(group)-1,response_sequences=[row['response_sequence'] for row in group],
            ordinals=[row['ordinal'] for row in group],same_output=len({row['output_sha256'] for row in group})==1,
            nonzero_calls=sum(row['nonzero_returncode'] for row in group),
            output_utf8_bytes=sum(row['output_utf8_bytes'] for row in group),command=group[0]['command']))

file_groups=defaultdict(list)
for row in accesses:
    if row['scope']=='literal_path':
        file_groups[row['stage'],row['path']].append(row)
repeated_files=[]
repeated_full_read_events=[]
for (stage,path),group in file_groups.items():
    if len({row['call_id'] for row in group})>1:
        calls=sorted({row['call_id'] for row in group})
        verified=[row for row in group if row['full_content_verified_in_output']]
        verified_calls={row['call_id'] for row in verified}
        previous=None
        for row in sorted({r['call_id']:r for r in verified}.values(),key=lambda r:r['ordinal']):
            if previous is not None:
                repeated_full_read_events.append(dict(stage=stage,role=role(stage),path=path,
                    previous_call_id=previous['call_id'],call_id=row['call_id'],
                    previous_response_sequence=previous['response_sequence'],response_sequence=row['response_sequence'],
                    previous_window=previous['window'],window=row['window'],
                    crossed_compaction_window=row['window']>previous['window'],
                    ordinal=row['ordinal'],full_content_bytes=row['full_content_bytes']))
            previous=row
        repeated_files.append(dict(stage=stage,role=role(stage),path=path,
            distinct_tool_calls=len(calls),static_read_references=len(group),
            verified_full_output_calls=len(verified_calls),
            verified_full_output_excess=max(0,len(verified_calls)-1),
            verified_full_output_bytes=sum(row['full_content_bytes'] or 0 for row in verified),
            response_sequences=sorted({row['response_sequence'] for row in group}),
            ordinals=sorted({row['ordinal'] for row in group}),
            output_report_path=path.startswith('outputs/') and bool(re.search(r'self_test|summary|index|report',path)),
            unchanged_input=path.startswith('inputs/')))

query_groups=defaultdict(dict)
for row in accesses:
    if row.get('query_argv'):
        signature=json.dumps(row['query_argv'],ensure_ascii=False)
        query_groups[row['stage'],signature][row['call_id']]=row
repeated_subqueries=[]
for (stage,signature),group in query_groups.items():
    if len(group)>1:
        selected=sorted(group.values(),key=lambda r:r['ordinal'])
        repeated_subqueries.append(dict(stage=stage,role=role(stage),query_argv=json.loads(signature),
            distinct_tool_calls=len(selected),extra_occurrences=len(selected)-1,
            response_sequences=[row['response_sequence'] for row in selected],
            windows=[row['window'] for row in selected],ordinals=[row['ordinal'] for row in selected],
            caveat='Same read subcommand argv; surrounding Bash and downstream pipelines can differ.'))

stages=[];tails=[]
for stage in files.values():
    calls=sorted((row for row in tools if row['stage']==stage),key=lambda row:row['ordinal'])
    replies=[row for row in responses if row['stage']==stage]
    repeats=[row for row in repeated_files if row['stage']==stage]
    tests=[row for row in validation_calls if row['stage']==stage]
    mutations=[row for row in calls if row['possible_delivery_mutation']]
    last_mutation=max((row['ordinal'] for row in mutations),default=None)
    tail=[row for row in calls if last_mutation is not None and row['ordinal']>last_mutation]
    if last_mutation is not None:
        tail_response_ids={row['response_id'] for row in tail}
        tails.append(dict(stage=stage,role=role(stage),last_possible_mutation_ordinal=last_mutation,
            tail_tool_calls=len(tail),tail_responses_with_tools=len(tail_response_ids),
            tail_bash_calls=sum(row['tool']=='bash' for row in tail),
            tail_self_tests=sum(row['self_test_invocations'] for row in tail),
            tail_output_bytes=sum(row['output_utf8_bytes'] for row in tail),
            tail_response_input_tokens=sum(by_response[rid]['input_tokens'] for rid in tail_response_ids),
            tail_ordinals=[row['ordinal'] for row in tail],
            caveat='Conservative static mutation detector, not filesystem auditing or proof that these checks were unnecessary.'))
    stages.append(dict(stage=stage,role=role(stage),model_responses=len(replies),
        tool_responses=sum(row['response_kind']=='tool_use' for row in replies),
        compaction_responses=sum(row['response_kind']=='compaction' for row in replies),
        no_tool_responses=sum(row['response_kind']=='no_tool' for row in replies),
        internal_tool_calls=len(calls),direct_read_file_calls=sum(row['tool']=='read_file' for row in calls),
        explicit_file_read_references=sum(row['explicit_read_references'] for row in calls),
        bash_calls=sum(row['tool']=='bash' for row in calls),
        repeated_file_paths=len(repeats),verified_repeated_full_file_paths=sum(row['verified_full_output_calls']>1 for row in repeats),
        verified_full_file_extra_reads=sum(row['verified_full_output_excess'] for row in repeats),
        repeated_command_groups=sum(row['stage']==stage for row in repeated_commands),
        repeated_command_extra_calls=sum(row['redundant_occurrences'] for row in repeated_commands if row['stage']==stage),
        self_test_invocations=len(tests),max_context_input_tokens=max(row['input_tokens'] for row in replies),
        input_tokens=sum(row['input_tokens'] for row in replies),output_tokens=sum(row['output_tokens'] for row in replies),
        total_tokens=sum(row['total_tokens'] for row in replies),
        tool_output_utf8_bytes=sum(row['output_utf8_bytes'] for row in calls),
        max_single_tool_output_utf8_bytes=max(row['output_utf8_bytes'] for row in calls),
        tool_wall_seconds_sum=sum(row['tool_wall_seconds'] or 0 for row in calls),
        nonzero_shell_calls=sum(row['nonzero_returncode'] for row in calls),
        tool_outputs_truncated=sum(row['output_truncated'] for row in calls),
        dynamic_python_read_sites=sum(row['unresolved_dynamic_python_io'] for row in calls),
        case_related_bash_calls=sum(row['tool']=='bash' and row['case_related'] for row in calls),
        test_report_related_bash_calls=sum(row['tool']=='bash' and row['test_report_related'] for row in calls),
        possible_delivery_mutation_calls=len(mutations),
        command_python_parse_notes=sum(bool(row['parser_notes']) for row in calls)))
stages.sort(key=lambda row:row['stage'])
roles=[]
for name in ('A12','A3','A4','A5'):
    selected=[row for row in stages if row['role']==name]
    value=dict(role=name,logical_stages=len(selected))
    for key in (selected[0] if selected else stages[0]):
        if key in ('stage','role'):
            continue
        value[key]=max((row[key] for row in selected),default=0) if key.startswith('max_') else sum(row[key] for row in selected)
    roles.append(value)
export('role_summary',roles)
export('stage_summary',stages)
export('response_operations',responses)
export('tool_calls',tools)
export('file_read_references',accesses)
export('repeated_files',sorted(repeated_files,key=lambda row:(-row['verified_full_output_calls'],-row['distinct_tool_calls'])))
export('repeated_commands',sorted(repeated_commands,key=lambda row:-row['calls']))
export('repeated_read_subcommands',sorted(repeated_subqueries,key=lambda row:-row['distinct_tool_calls']))
export('repeated_full_read_events',repeated_full_read_events)
export('case_work_commands',[row for row in tools if row['case_related']])
export('explicit_48_case_loops',[row for row in tools if re.search(r'range\(\s*1\s*,\s*49\s*\)',row['command'])])
export('self_test_invocations',validation_calls)
export('compactions',compactions)
export('post_mutation_tails',tails)
export('shell_nonzero_calls',[row for row in tools if row['nonzero_returncode']])
export('largest_tool_outputs',sorted(tools,key=lambda row:-row['output_utf8_bytes'])[:50])
with (HERE/'tool_outputs.jsonl').open('w') as stream:
    for row in output_rows:
        stream.write(json.dumps(row,ensure_ascii=False)+'\n')
summary=dict(generated_at=datetime.now(timezone.utc).isoformat(),source_run=str(RUN),
    method_reference='/home/lyt/benchmark_new/My_Project/OURS_IMPLEMENTATION_PLAN_new.md#token-cost',
    model_responses=len(responses),tool_calls=len(tools),compactions=len(compactions),
    response_kinds=dict(Counter(row['response_kind'] for row in responses)),
    tool_names=dict(Counter(row['tool'] for row in tools)),roles=roles,stages=stages,
    self_test_invocations=len(validation_calls),
    max_context_input=max(row['input_tokens'] for row in responses),
    total_tool_output_utf8_bytes=sum(row['output_utf8_bytes'] for row in tools),
    total_tool_arguments_utf8_bytes=sum(row['arguments_utf8_bytes'] for row in tools),
    compaction_token_totals={key:sum(row[key] for row in responses if row['response_kind']=='compaction')
        for key in ('input_tokens','cached_input_tokens','output_tokens','reasoning_output_tokens','total_tokens')},
    nonzero_shell_calls=sum(row['nonzero_returncode'] for row in tools),
    repeated_command_groups=len(repeated_commands),repeated_command_extra_calls=sum(row['redundant_occurrences'] for row in repeated_commands),
    repeated_file_groups=len(repeated_files),
    verified_repeated_full_file_groups=sum(row['verified_full_output_calls']>1 for row in repeated_files),
    verified_full_file_extra_reads=sum(row['verified_full_output_excess'] for row in repeated_files),
    verified_repeated_full_reads_crossing_compaction=sum(row['crossed_compaction_window'] for row in repeated_full_read_events),
    repeated_read_subcommand_groups=len(repeated_subqueries),
    repeated_read_subcommand_extra_occurrences=sum(row['extra_occurrences'] for row in repeated_subqueries),
    tool_wall_seconds_sum=sum(row['tool_wall_seconds'] or 0 for row in tools),
    tables=TABLES,source_files=len(files),
    methodology={
        'counting':'response_item.function_call only; item_completed is timing metadata, never a duplicate tool count. response_id deduplicated and reconciled with prior model_responses.csv.',
        'mapping':'Function calls preceding each token_usage_record belong to that response; next history-confirmed response uses window + history_sequence/sample_through_sequence. Compaction payload text and reasoning text are not exported.',
        'file_reads':'Explicit static literal I/O references and attempts, deduplicated by path/reader method within one tool call; shell branches, glob loops, invoked scripts and Python variable paths are not an OS-level read audit. Direct read_file count is exact; other counts are static references, not actual read syscall counts.',
        'full_content':'Immutable inputs whose complete current bytes occur in the untruncated tool output, or read_file start=1/end=total/next_line=null. This certifies full content in returned text, not how many exact provider tokens survived retention.',
        'repetition':'Within a logical stage. Repeated file path means at least two distinct tool calls reference it. Exact command groups normalize the workspace spelling only. Full-file repeated reads require at least two verified full-content outputs.',
        'output_context':'UTF-8 byte/character counts are exact native output text, including JSON wrappers; stdout/content measured separately. Provider usage is response-level: exact per-tool output tokens cannot be recovered. Next input delta contains all batch outputs, reasoning/history changes and compaction, so is not a per-output token charge.',
        'time':'DynamicToolCall started_at_ms/completed_at_ms measures native tool wall. Sums can overlap in batched calls, and are not total task wall or exact model-compute time.',
        'self_test':'Host self_test tools and visible CLI invocations are separately tagged. Merely reading/importing self_test is not an invocation. Only immutable Host receipts authorize final acceptance.',
        'tail':'After the last explicit delivery write or unknown external Python script. Static evidence only; checks without edits can still be necessary. No counterfactual claim about sufficient information or zero usefulness.'})
save('summary.json',summary)
save('source_checksums.json',SOURCES)
print(json.dumps({key:summary[key] for key in ('model_responses','tool_calls','compactions','response_kinds','tool_names','self_test_invocations',
    'max_context_input','total_tool_output_utf8_bytes','compaction_token_totals','nonzero_shell_calls','repeated_command_groups',
    'repeated_command_extra_calls','repeated_file_groups','verified_repeated_full_file_groups','verified_full_file_extra_reads')},ensure_ascii=False,indent=2))
