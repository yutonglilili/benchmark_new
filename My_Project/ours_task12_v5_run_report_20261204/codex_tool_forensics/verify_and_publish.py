"""Independently reconcile native events and exported tables, then copy the report."""
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
import ast
import csv
import hashlib
import json
import shutil
import zipfile

HERE=Path(__file__).resolve().parent
BASE=HERE.parent
REPO=Path('/home/lyt/benchmark_new/My_Project')
DEST=REPO/'ours_task12_v5_run_report_20261204/codex_tool_forensics'
checks={}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(name):
    return json.loads((HERE/name).read_bytes())


def rows(name):
    with (HERE/(name+'.csv')).open(encoding='utf-8-sig') as stream:
        return list(csv.DictReader(stream))


def check(name,value):
    checks[name]=bool(value)
    assert value,name


summary=load('summary.json');supp=load('supplemental_summary.json')
tools=rows('tool_calls');responses=rows('response_operations')
native_calls={};native_outputs={};native_usage={};native_compactions=set()
sources=load('source_checksums.json')
for filename in {r['native_file'] for r in responses}:
    for line in Path(filename).open():
        event=json.loads(line);payload=event['payload']
        if event['type']=='response_item' and payload.get('type')=='function_call':
            key=(filename,payload['call_id']);check('unique_call_'+str(event['ordinal'])+'_'+Path(filename).stem,key not in native_calls)
            native_calls[key]=payload
        elif event['type']=='response_item' and payload.get('type')=='function_call_output':
            native_outputs[filename,payload['call_id']]=payload['output']
        elif event['type']=='token_usage_record':
            native_usage[payload['response_id']]=payload['usage']
        elif event['type']=='compacted':
            native_compactions.add(payload['compaction_response_id'])
check('nine_native_files',len({r['native_file'] for r in responses})==9)
check('native_834_calls_and_outputs',len(native_calls)==len(native_outputs)==len(tools)==834)
check('native_744_unique_responses',len(native_usage)==len(responses)==744)
check('native_12_compactions',len(native_compactions)==12)
check('native_call_ids_match_export',set(native_calls)=={(r['native_file'],r['call_id']) for r in tools})
check('usage_matches_every_response',all(all(int(r[k])==native_usage[r['response_id']][k]
    for k in ('input_tokens','cached_input_tokens','output_tokens','total_tokens')) for r in responses))
check('response_kinds_723_12_9',Counter(r['response_kind'] for r in responses)=={'tool_use':723,'compaction':12,'no_tool':9})
check('compaction_ids_match_export',{r['response_id'] for r in responses if r['response_kind']=='compaction'}==native_compactions)
check('tool_names_match_native',Counter(p['name'] for p in native_calls.values())==summary['tool_names'])
check('all_tool_outputs_match_bytes_and_sha',all(
    len(native_outputs[r['native_file'],r['call_id']].encode())==int(r['output_utf8_bytes']) and
    hashlib.sha256(native_outputs[r['native_file'],r['call_id']].encode()).hexdigest()==r['output_sha256'] for r in tools))
check('all_outputs_join_to_origin_response',all(r['response_id'] in native_usage for r in tools))
check('all_tool_response_memberships',all(sum(r['response_id']==reply['response_id'] for r in tools)==int(reply['tool_call_count']) for reply in responses))
check('no_tool_responses_are_stage_finals',all(r['response_kind']!='no_tool' or int(r['response_sequence'])==max(int(x['response_sequence']) for x in responses if x['stage']==r['stage']) for r in responses))
check('preserved_original_total_tokens',sum(int(r['total_tokens']) for r in responses)==39825585)
check('output_bytes_3293874',sum(int(r['output_utf8_bytes']) for r in tools)==3293874)
check('argument_bytes_746614',sum(int(r['arguments_utf8_bytes']) for r in tools)==746614)
check('exact_output_token_counts_not_invented',all(not r['exact_output_token_count'] for r in tools))
check('27_nonzero_shell_returns',sum(json.loads(native_outputs[r['native_file'],r['call_id']]).get('returncode') not in (None,0) for r in tools)==27)
check('24_self_test_cli_invocations',len(rows('self_test_invocations'))==24 and Counter(r['self_test_role'] for r in rows('self_test_invocations'))=={'A12':8,'A3':6,'A4':7,'A5':3})
check('old_14_snapshot_records_matched',supp['self_test_snapshot_rows']==supp['matched_snapshots']==14)
check('3_identical_snapshot_groups_5_extra_runs',len(supp['identical_self_test_groups'])==3 and sum(r['extra_runs'] for r in supp['identical_self_test_groups'])==5)
check('A3_changed_first_test_excluded',next(r for r in supp['identical_self_test_groups'] if r['stage']=='outer_02/problems/p01/inner_01')['response_sequences']==[59,64,72])
check('38_full_rereads_cross_compaction',len(rows('repeated_full_read_events'))==38 and all(r['crossed_compaction_window']=='True' for r in rows('repeated_full_read_events')))
check('27_verified_full_reread_groups',sum(int(r['verified_full_output_calls'])>1 for r in rows('repeated_files'))==27)
check('30_read_subcommand_groups_33_extra',len(rows('repeated_read_subcommands'))==30 and sum(int(r['extra_occurrences']) for r in rows('repeated_read_subcommands'))==33)
check('no_exact_full_bash_repetitions',len(rows('repeated_commands'))==0)
check('10_explicit_case_loops',len(rows('explicit_48_case_loops'))==10)
check('role_read_references',[(r['role'],r['explicit_file_read_references']) for r in summary['roles']]==[('A12',270),('A3',165),('A4',178),('A5',74)])
check('role_response_counts',[r['model_responses'] for r in summary['roles']]==[293,200,165,86])
check('822_history_confirmed_outputs',sum(bool(r['first_history_confirmed_response_id']) for r in tools)==822)

# Check parser boundaries without executing any shell or submitted Python code.
module=ast.parse((HERE/'analyze_native_tools.py').read_text())
safe=ast.Module(body=[node for node in module.body if isinstance(node,(ast.Import,ast.ImportFrom,ast.FunctionDef))],type_ignores=[])
namespace={};exec(compile(safe,'analysis_parser_definitions','exec'),namespace)
fixture=HERE/'.parser_fixtures';(fixture/'inputs').mkdir(parents=True,exist_ok=True)
(fixture/'outputs').mkdir(exist_ok=True)
(fixture/'inputs/a.txt').write_text('abcdef\n')
refs,writes,_,_=namespace['static_io']("cat > outputs/new.py <<'EOF'\nprint(1)\nEOF\ncat inputs/a.txt",fixture,{'stdout':'abcdef\n'})
check('parser_redirect_destination_is_not_a_read',len(refs)==1 and refs[0]['path']=='inputs/a.txt' and 'outputs/new.py' in writes)
refs,_,_,_=namespace['static_io']('cat inputs/a.txt | head -c 2',fixture,{'stdout':'ab'})
check('parser_partial_output_not_called_full',len(refs)==1 and not refs[0]['full_content_verified_in_output'])
refs,writes,_,_=namespace['static_io']("sed -i 's/a/b/' outputs/a.py",fixture,{'stdout':''})
check('parser_sed_inplace_is_mutation',not refs and 'outputs/a.py' in writes)
refs,writes,_,_=namespace['static_io']("python - <<'EOF'\nfrom pathlib import Path\np=Path('inputs/a.txt')\ns=p.read_text()\nPath('outputs/b.txt').write_text(s)\nEOF",fixture,{'stdout':''})
check('parser_python_literal_reads_and_writes',len(refs)==1 and refs[0]['path']=='inputs/a.txt' and 'outputs/b.txt' in writes)

check('all_native_and_prior_source_hashes_unchanged',all(sha(path)==digest for path,digest in sources.items()))
supp_sources=load('supplemental_source_checksums.json')
check('all_self_test_source_snapshot_hashes_unchanged',all(sha(path)==digest for path,digest in supp_sources.items()))
original_manifest=json.loads((REPO/'ours_task12_v5_run_report_20261204/checksums.json').read_bytes())
check('original_workspace_report_files_unchanged',all(sha(REPO/'ours_task12_v5_run_report_20261204'/name)==value for name,value in original_manifest.items()))
check('project_outputs_stays_empty',not (REPO/'outputs').exists())

class Report(HTMLParser):
    def __init__(self):
        super().__init__();self.links=[];self.ids=set();self.images=0
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if 'id' in attrs:self.ids.add(attrs['id'])
        if tag=='a':self.links.append(attrs['href'])
        if tag=='img':
            assert attrs['src'].startswith('data:image/png;base64,');self.images+=1

html=Report();html.feed((HERE/'report.html').read_text())
check('standalone_image_present',html.images==1)
for target in html.links:
    if target.startswith('#'):
        check('html_anchor_'+target,target[1:] in html.ids)
    elif target not in ('verification.json','checksums.json','codex_tool_forensics_bundle.zip'):
        check('html_file_'+target,(HERE/target).is_file())
verification=dict(all_checks_passed=all(checks.values()),checks=checks,
    native_files=9,native_responses=744,tool_calls=834,source_files_verified=len(sources)+len(supp_sources),
    caveat='Only read-only native/CSV/snapshot reconciliation and parser boundary checks; no new model/GPU experiment or runtime regression.',
    canonical_path=str(REPO/'OURS_IMPLEMENTATION_PLAN_new.md'),canonical_sha256=sha(REPO/'OURS_IMPLEMENTATION_PLAN_new.md'))
(HERE/'verification.json').write_text(json.dumps(verification,ensure_ascii=False,indent=2)+'\n')
files=[p for p in sorted(HERE.iterdir()) if p.is_file() and p.name not in ('checksums.json','codex_tool_forensics_bundle.zip','package.sha256.json')]
(HERE/'checksums.json').write_text(json.dumps({p.name:sha(p) for p in files},ensure_ascii=False,indent=2)+'\n')
with zipfile.ZipFile(HERE/'codex_tool_forensics_bundle.zip','w',zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
    for path in files+[HERE/'checksums.json']:
        archive.write(path,arcname=path.name)
with zipfile.ZipFile(HERE/'codex_tool_forensics_bundle.zip') as archive:
    assert archive.testzip() is None
    for name,digest in load('checksums.json').items():
        assert hashlib.sha256(archive.read(name)).hexdigest()==digest
(HERE/'package.sha256.json').write_text(json.dumps({'codex_tool_forensics_bundle.zip':sha(HERE/'codex_tool_forensics_bundle.zip')},indent=2)+'\n')
assert not DEST.exists(),DEST
DEST.mkdir()
for path in sorted(HERE.iterdir()):
    if path.is_file():
        shutil.copy2(path,DEST/path.name)
        assert sha(path)==sha(DEST/path.name)
receipt=dict(destination=str(DEST),original=str(HERE),files_copied=len([p for p in DEST.iterdir() if p.is_file()]),
    report_sha256=sha(DEST/'report.html'),zip_sha256=sha(DEST/'codex_tool_forensics_bundle.zip'),all_checks_passed=True)
(BASE/'codex_tool_forensics_doc_archive_20261204/publish_receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(dict(**receipt,verification_checks=len(checks),csv_tables=len(list(DEST.glob('*.csv'))),
    zip_bytes=(DEST/'codex_tool_forensics_bundle.zip').stat().st_size),ensure_ascii=False,indent=2))
