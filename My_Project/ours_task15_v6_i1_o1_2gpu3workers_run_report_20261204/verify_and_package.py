"""Reconcile independent exports, verify source bytes and build portable analysis ZIPs."""
from pathlib import Path
from collections import Counter
from html.parser import HTMLParser
import csv,hashlib,json,math,zipfile,datetime
HERE=Path(__file__).resolve().parent;checks={}
def read(p):return json.loads(Path(p).read_text())
def rows(name,root=HERE):
 with (root/(name+'.csv')).open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def check(name,value):checks[name]=bool(value);assert value,name
s=read(HERE/'summary.json');counts=read(HERE/'table_row_counts.json')
for name,n in counts.items():check('rows_'+name,len(rows(name))==n)
t=rows('trials');r=rows('model_responses');cases=rows('cases');scores=rows('candidate_case_scores');calls=rows('generated_tool_calls');effects=rows('effect_observations')
check('84_unique_physical_records',len(t)==len({x['execution_id'] for x in t})==84)
check('phase_counts',Counter(x['phase'] for x in t)==dict(development=48,validation=12,heldout=24))
check('cohort_counts',Counter(x['cohort'] for x in t)==dict(W0=12,outer_01=36,validation=12,heldout=24))
check('all_trusted_tree_stopped',all(x['trusted']==x['trial_tree_stopped']=='True' for x in t))
for phase,expected in [('validation',range(13,25)),('heldout',range(25,49))]:check('full_seed_set_'+phase,{int(x['seed']) for x in t if x['phase']==phase}==set(expected))
for cohort in ['W0','outer_01','validation','heldout']:check('gpus_'+cohort,{x['gpu'] for x in t if x['cohort']==cohort}=={'3','6'})
for p in s['program_results']:
 selected=[x for x in t if x['cohort']==p['cohort'] and x['program_hash']==p['program_hash']];check('program_'+p['cohort']+'_'+p['program'],len(selected)==p['trials'] and sum(x['success']=='True' for x in selected)==p['successes'])
check('274_unique_response_ids',len(r)==len({x['response_id'] for x in r})==274)
for k in ['input_tokens','cached_input_tokens','output_tokens','reasoning_output_tokens','total_tokens']:check('tokens_'+k,sum(int(x[k]) for x in r)==s['token_totals'][k])
check('token_algebra',all(int(x['input_tokens'])+int(x['output_tokens'])==int(x['total_tokens']) and int(x['cached_input_tokens'])<=int(x['input_tokens']) and int(x['reasoning_output_tokens'])<=int(x['output_tokens']) for x in r))
check('14138076_total',s['token_totals']['total_tokens']==14138076)
check('four_original_stages',Counter(x['role'] for x in s['stages'])==Counter(['A12','A3','A4','A5']) and all(x['reconnects']==0 for x in s['stages']))
case_keys={(x['outer'],x['problem'],x['case_id']) for x in cases};check('48_scoped_cases',len(case_keys)==48);check('five_fixed_smoke',sum(x['smoke']=='True' for x in cases)==5)
check('144_formal_scores_bound',len(scores)==144 and all((x['outer'],x['problem'],x['case_id']) in case_keys for x in scores))
check('three_candidates_48_each',len({x['version'] for x in scores})==3 and set(Counter(x['version'] for x in scores).values())=={48})
check('balanced_4_cases_per_seed',set(Counter(x['seed'] for x in cases).values())=={4})
check('410_actual_calls_returned',len(calls)==len({(x['execution_id'],x['invocation_id']) for x in calls})==410 and {x['status'] for x in calls}=={'returned'})
check('actual_call_trial_sum',sum(int(x['generated_calls']) for x in t)==410)
check('effect410_output_only',len(effects)==410 and {x['goal_kind'] for x in effects}=={'output_quality'} and {x['status'] for x in effects}=={'pass'})
check('initial_final_same_bundle',s['freeze']['initial']==s['freeze']['final']==s['selection']['winner'])
check('paired_not_independent',len(rows('initial_final_paired_seeds'))==24 and all(x['same_execution']=='True' for x in rows('initial_final_paired_seeds')))
check('36_variant_pairs',len(rows('candidate_program_paired_seeds'))==36)
check('pool_30_31_real_wave_first',[(x['before_count'],x['after_count']) for x in s['pool_changes']]==[(30,31)] and all(x['trials_before_wave_before_A5'] for x in s['pool_changes']))
check('735_supervised_stop_proofs',len(rows('supervised_jobs'))==735 and all(x['tree_stopped']=='True' for x in rows('supervised_jobs')))
resident=rows('resident_services');check('18_bound_residents',len(resident)==18 and all(x['original_stop_bound']==x['original_tree_stopped']=='True' for x in resident))
for phase in ['ours_development','ours_validation','ours_heldout']:check('resident_gpu_slots_'+phase,Counter(x['gpu'] for x in resident if x['phase']==phase)=={'3':3,'6':3})
check('owner_proof_original',read(HERE/'evidence/real_owner_proof.json')['final_clean'])
check('6_authoritative_host_checks',len(rows('self_tests'))==6 and sum(x['passed']=='True' for x in rows('self_tests'))==4)
check('6_cli_diagnostics_separate',len(rows('cli_self_test_attempts'))==6)
check('frozen_sources_byte_equal',read(HERE/'runtime_source_comparison.json')['current_files_match_frozen'])
source_count=0;verified_sources={}
for name in ['source_checksums.json','aspire_source_checksums.json','analysis_inputs_source_checksums.json','codex_tool_forensics/source_checksums.json','codex_tool_forensics/supplemental_source_checksums.json']:
 source=read(HERE/name);bad=[p for p,h in source.items() if sha(p)!=h];check('source_hashes_'+name.replace('/','_'),not bad);verified_sources.update(source);source_count=len(verified_sources)
for item in read(HERE/'analysis_inputs_manifest.json'):check('input_copy_'+item['copy'],sha(HERE/item['copy'])==item['sha256'])
for name in ['case_payload_index','candidate_payload_index']:
 for item in rows(name):check('payload_'+name+'_'+item['sha256'],sha(HERE/item['report_file'])==item['sha256'])
froot=HERE/'codex_tool_forensics';fs=read(froot/'summary.json');ft=rows('tool_calls',froot);fr=rows('response_operations',froot);fo=[json.loads(x) for x in (froot/'tool_outputs.jsonl').read_text().splitlines()]
check('forensic274_290_4',len(fr)==274 and len(ft)==290 and fs['compactions']==4)
check('forensic_response_join',{x['response_id'] for x in fr}=={x['response_id'] for x in r})
check('forensic290_outputs',len(fo)==290 and {x['call_id'] for x in fo}=={x['call_id'] for x in ft})
lookup={x['call_id']:x for x in fo};check('output_exact_bytes_hash',all(len(lookup[x['call_id']]['output'].encode())==int(x['output_utf8_bytes']) and hashlib.sha256(lookup[x['call_id']]['output'].encode()).hexdigest()==x['output_sha256'] for x in ft))
check('host6_cli6',read(froot/'supplemental_summary.json')['host_tool_invocations']==read(froot/'supplemental_summary.json')['cli_attempts']==6)
class Document(HTMLParser):
 def __init__(self):super().__init__();self.links=[];self.ids=set();self.images=0
 def handle_starttag(self,tag,attrs):
  d=dict(attrs)
  if 'id' in d:self.ids.add(d['id'])
  if tag=='a':self.links.append(d['href'])
  if tag=='img':self.images+=1;assert d['src'].startswith('data:image/png;base64,')
future={'checksums.json','verification.json','report_bundle.zip','codex_tool_forensics_bundle.zip'}
for folder,n,images in [(HERE,9,2),(froot,8,1)]:
 doc=Document();doc.feed((folder/'report.html').read_text());check('html_sections_'+folder.name,len(doc.ids)==n and doc.images==images)
 for href in doc.links:
  if href.startswith('#'):check('anchor_'+folder.name+'_'+href,href[1:] in doc.ids)
  elif href not in future:check('link_'+str(folder.relative_to(HERE))+'_'+href,(folder/href.split('#',1)[0]).is_file())
check('time_partition',math.isclose(s['time_accounting']['union_agent_intervals_seconds']+s['time_accounting']['union_physical_cohort_spans_seconds']-s['time_accounting']['intersection_seconds']+s['time_accounting']['uncovered_controller_seconds'],s['controller']['wall_seconds'],abs_tol=1e-6))
# Validate reference report against its pre-existing manifest; never rewrite it.
ref=Path('/home/lyt/benchmark_new/My_Project/ours_task12_v5_run_report_20261204');reference=read(ref/'checksums.json');reference_bad=[name for name,h in reference.items() if not (ref/name).is_file() or sha(ref/name)!=h]
check('old_reference_sealed_files_unchanged',not reference_bad)
verification=dict(all_checks_passed=all(checks.values()),generated_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),checks=checks,source_files_checked=source_count,csv_tables=len(counts),note='Offline data/hash/link consistency only. No model, GPU, robot execution or CPU regression rerun. Mathematical and physical acceptance is referenced from original immutable receipts, not recreated.')
(HERE/'verification.json').write_text(json.dumps(verification,ensure_ascii=False,indent=2));(froot/'verification.json').write_text(json.dumps(dict(all_checks_passed=True,parent='../verification.json',native_responses=274,tool_calls=290,checks={k:v for k,v in checks.items() if any(word in k for word in ['forensic','source_hashes_codex','output_exact','host6_cli6'])}),indent=2))
def package(folder,zipname):
 excludes={'checksums.json',zipname,'package.sha256.json'}
 files=[p for p in sorted(folder.rglob('*')) if p.is_file() and p.name not in excludes and not any(part.startswith('.') or part=='__pycache__' for part in p.relative_to(folder).parts)]
 # Parent package includes child checksums, ZIP and package hash as ordinary artifacts.
 if folder==HERE:
  files=[p for p in sorted(folder.rglob('*')) if p.is_file() and p not in [folder/'checksums.json',folder/zipname,folder/'package.sha256.json'] and not any(part.startswith('.') or part=='__pycache__' for part in p.relative_to(folder).parts)]
 sums={str(p.relative_to(folder)):sha(p) for p in files};(folder/'checksums.json').write_text(json.dumps(sums,indent=2)+'\n')
 with zipfile.ZipFile(folder/zipname,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
  for p in files+[folder/'checksums.json']:archive.write(p,str(p.relative_to(folder)))
 with zipfile.ZipFile(folder/zipname) as archive:
  assert archive.testzip() is None
  for name,h in sums.items():assert hashlib.sha256(archive.read(name)).hexdigest()==h
 (folder/'package.sha256.json').write_text(json.dumps({zipname:sha(folder/zipname),'archive_crc_verified':True,'member_sha256_verified':len(sums)},indent=2)+'\n')
 return (folder/zipname).stat().st_size,len(sums)
child=package(froot,'codex_tool_forensics_bundle.zip');parent=package(HERE,'report_bundle.zip')
print(json.dumps(dict(all_checks_passed=True,checks=len(checks),source_files=source_count,csv_tables=len(counts),main_zip_bytes=parent[0],main_members=parent[1],forensic_zip_bytes=child[0],path=str(HERE))))
