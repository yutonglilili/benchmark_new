"""Export one finished execution into a portable analysis report. No execution/model calls."""
from pathlib import Path
from collections import Counter,defaultdict
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
from statistics import mean,median
from html.parser import HTMLParser
import argparse,csv,json,hashlib,shutil,html,re,os,zipfile,sys
P=argparse.ArgumentParser();P.add_argument('--source-base',required=True);P.add_argument('--run',default='execution');P.add_argument('--report-dir',required=True);P.add_argument('--cpu-evidence',required=True);P.add_argument('--reference-report',required=True);P.add_argument('--replay-base');P.add_argument('--staging-dir',required=True);P.add_argument('--forensics-dir',required=True);P.add_argument('--format-reference',required=True);a=P.parse_args()
BASE=Path(a.source_base).resolve();RUN=BASE/a.run;TASK=RUN/'ours/tasks/task_15';DEST=Path(a.report_dir).resolve();HERE=Path(a.staging_dir).resolve();CPU=Path(a.cpu_evidence).resolve();REF=Path(a.reference_report).resolve();REPO=Path('/home/lyt/benchmark_new/My_Project')
assert DEST.parent==REPO and not DEST.exists(),'New descriptive workspace report required; never overwrite.'
assert HERE.is_relative_to(Path('/data-training/lyt/outputs')) and not HERE.exists(),'Stage derived report on data filesystem, never overwrite.'
FORENSICS=Path(a.forensics_dir).resolve();FORMAT=Path(a.format_reference).resolve()
SOURCES={};MANIFEST=[];COUNTS={};GAPS=[]
def sha(p):
 with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def read(p):
 p=Path(p);raw=p.read_bytes();SOURCES[str(p)]=hashlib.sha256(raw).hexdigest();return json.loads(raw)
def optional(p,why=None):
 if Path(p).is_file():return read(p)
 if why:GAPS.append(dict(path=str(p),reason=why))
 return None
def rawcsv(p):
 p=Path(p);SOURCES[str(p)]=sha(p)
 with p.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def save(name,value):
 p=HERE/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')
def table(name,rows,fields=None):
 COUNTS[name]=len(rows);keys=fields or list(dict.fromkeys(k for r in rows for k in r)) or ['status']
 p=HERE/(name+'.csv');p.parent.mkdir(parents=True,exist_ok=True)
 with p.open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=keys);w.writeheader();w.writerows({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(list,dict)) else v for k,v in r.items()} for r in rows)
def copy(p,name):
 p=Path(p)
 if not p.is_file():return
 dest=HERE/name;dest.parent.mkdir(parents=True,exist_ok=True);digest=sha(p);SOURCES[str(p)]=digest
 if dest.exists():assert sha(dest)==digest
 else:shutil.copy2(p,dest)
 assert sha(dest)==digest
 MANIFEST.append(dict(source=str(p),copy=str(dest.relative_to(HERE)),sha256=digest,bytes=p.stat().st_size))
run=read(RUN/'run.json');cfg=read(RUN/'resolved.json');assert run['status']!='running','Do not seal a report over active writers.'
owner=optional(BASE/'real_owner_proof.json');assert owner and not owner['live_matching_owners'],'Recorded process owners still active or uninspected.'
HERE.mkdir()
origin=dict(generated_local=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(),source_base=str(BASE),run=str(RUN),reference_report=str(REF),cpu_evidence=str(CPU),report=str(DEST),format_reference=str(FORMAT),scope='Offline export of this execution only; raw logs/videos/sessions/cache remain on data filesystem. Explicit user requested workspace report copy.',source_run_status=run['status'],report_semantics='This independent complete run only. Physical S/F outcomes, agent draft failures and unexercised fault branches are distinct. Original failed runs remain failed.',method_reference=str(REPO/'OURS_IMPLEMENTATION_PLAN_new.md')+'#token-cost')
save('report_origin.json',origin)
for n in ('run.json','resolved.json'):copy(RUN/n,'analysis_inputs/run/'+n)
for n in ('process.json','benchmark.yaml','preflight.json','frozen_runtime.sha256.json'):copy(RUN.parent/'launch'/n,'evidence/launch/'+n)
copy(BASE/'real_owner_proof.json','evidence/real_owner_proof.json');copy(BASE/'failure_analysis.json','failure_analysis.json');copy(BASE/'failure_timeline.csv','failure_timeline.csv');copy(BASE/'supervised_jobs.csv','supervised_jobs.csv')
for p in sorted(CPU.iterdir()):
 if p.is_file():copy(p,'evidence/cpu/'+p.name)
for n in ('completion_audit.json','acceptance_limits.json','report_verification.json','report_files.sha256.json','phase_spans.json','phase_spans.csv','native_phase_summary.json','native_phase_timings.csv','stage_timings.csv'):
 copy(BASE/n,n if n.startswith(('phase_spans','native_phase','stage_timings','acceptance_limits')) else 'evidence/'+n)
for n in ('starting_head.txt','ending_head.txt','starting_status.txt','ending_status.txt','starting_worktree.diff','gpu_selection.json','reproducer.py'):
 copy(BASE/'launch'/n,'evidence/launch/'+n)
for p in sorted((BASE/'monitoring').iterdir()):
 if p.is_file() and (p.name.endswith('_verified.json') or p.name.endswith('_owner_retirement.json') or p.name in ('native_delivery_audit.json','native_delivery_audit.csv','w0_seed_order.json','phase_retirement_checks.jsonl')):
  copy(p,'evidence/monitoring/'+p.name)
for p in sorted((BASE/'diagnostics').iterdir()):
 if p.is_file():copy(p,'evidence/diagnostics/'+p.name)
completion=read(BASE/'completion_audit.json');pipeline=read(BASE/'monitoring/final_pipeline_verified.json');limits=read(BASE/'acceptance_limits.json')
assert run['status']=='complete' and run.get('returncode')==0 and completion['passed'] and owner['final_clean']
cpu=read(CPU/'regression_result.json');cpu_log=(CPU/'regression.log').read_text();SOURCES[str(CPU/'regression.log')]=sha(CPU/'regression.log')
match=re.search(r'Ran (\d+) tests in ([0-9.]+)s\s+OK\s*$',cpu_log);assert match and cpu['returncode']==0
cpu.update(tests=int(match[1]),unittest_seconds=float(match[2]),skipped=0,log=str(CPU/'regression.log'),scope='Already executed original full CPU suite; offline exporter does not run tests.')
phase_spans=read(BASE/'phase_spans.json');native_summary=read(BASE/'native_phase_summary.json')
performance=dict(controller_wall_seconds=run['invocation_wall_seconds'],phase_spans=phase_spans['rows'],native_phase_summary=native_summary,scope=limits['performance_scope'],comparison_scope='Historical workloads/problems/case counts differ; no causal speedup or token savings claim.')
save('performance_comparison.json',performance)

me=BASE/'model_evidence';accounting=read(me/'summary.json');responses=rawcsv(me/'model_responses.csv')
for r in responses:
 for k in ('ordinal','window','tool_call_count','input_tokens','cached_input_tokens','output_tokens','reasoning_output_tokens','total_tokens'):
  r[k]=int(r[k])
 r['cache_hit_input_tokens']=r['cached_input_tokens'];r['cache_miss_input_tokens']=r['input_tokens']-r['cached_input_tokens']
assert len(responses)==len({r['response_id'] for r in responses})
table('model_responses',responses);table('agent_roles',accounting['roles']);save('model_usage.json',accounting)
for p in FORENSICS.iterdir():
 if p.is_file():copy(p,'codex_tool_forensics/'+p.name)
forensic=read(FORENSICS/'summary.json')
stages=[];checks=[];case_rows=[];scores=[];problems=[];candidates=[];definitions=[];top=set()
for cap in sorted(TASK.glob('stages/**/capability.json')):
 d=read(cap);stage=str(cap.parent.relative_to(TASK/'stages'));role=d['role'];budget=read(cap.parent/'budget.json');rr=[r for r in responses if r['stage']==stage]
 row=dict(outer=int(stage.split('/')[0].split('_')[1]),stage=stage,role=role,budget_used_seconds=budget['used_seconds'],budget_limit_seconds=budget['limit_seconds'],budget_jobs=len(budget['jobs']),reconnects=sum(j.get('reconnects',0) for j in budget['jobs'].values()),responses=len(rr),compactions=sum(r['response_kind']=='compaction' for r in rr),accepted=(cap.parent/'acceptance.json').is_file(),rejected=(cap.parent/'rejection.json').is_file(),**{k:sum(r[k] for r in rr) for k in ('input_tokens','cached_input_tokens','cache_miss_input_tokens','output_tokens','reasoning_output_tokens','total_tokens')})
 jobs=list(budget['jobs'].values());row.update(started_at=min((j.get('started_at',float('inf')) for j in jobs),default=None),stopped_at=max((j.get('stopped_at',0) or 0 for j in jobs),default=None))
 stages.append(row)
 for n in ('capability.json','prompt.txt','system_prompt.txt','terminal.json','acceptance.json','rejection.json','budget.json'):copy(cap.parent/n,Path('analysis_inputs/stages')/stage/n)
 for n in ('brief.md','task_packet.json','stage_context.json'):copy(cap.parent/'workspace/inputs'/n,Path('analysis_inputs/stages')/stage/n)
 sealed=cap.parent/'sealed_submission'
 for p in sealed.rglob('*'):
  if p.is_file() and '__pycache__' not in p.parts:copy(p,Path('analysis_inputs/stages')/stage/'sealed_submission'/p.relative_to(sealed))
 for p in (cap.parent/'host_checks/runs').glob('*/receipt.json'):
  x=read(p);summary=x['summary'];modes=Counter()
  for request in (p.parent/'workspace/outputs/self_test/check/calls').glob('*/input/request.json'):modes[read(request)['mode']]+=1
  checks.append(dict(stage=stage,role=role,invocation=p.parent.name,passed=x['passed'],returncode=x['returncode'],state=x['state'],counts=summary.get('counts'),failures=x.get('public',{}).get('failures',[]),worker_modes=dict(modes),executed_worker_calls=sum(modes.values()),candidate_smoke=x.get('public',{}).get('candidates'),not_tested=summary.get('not_tested',[]),receipt_path=str(p)))
  copy(p,Path('analysis_inputs/host_checks')/stage/p.parent.name/'receipt.json')
  sub=p.parent/'workspace/outputs/submission'
  for f in sub.rglob('*'):
   if f.is_file() and '__pycache__' not in f.parts:copy(f,Path('analysis_inputs/host_checks')/stage/p.parent.name/'submission'/f.relative_to(sub))
table('agent_stages',stages);table('self_tests',checks)
lib=TASK.parents[1]/'library';objects=lib/'objects';payload_rows=[]
def payload(ref,meta):
 p=objects/ref['sha256'];assert p.is_file() and sha(p)==ref['sha256'];name='analysis_inputs/payloads/'+ref['sha256']+'.json';copy(p,name);payload_rows.append(dict(**meta,sha256=ref['sha256'],bytes=p.stat().st_size,path=str(p),report_file=name))
for sp in sorted(TASK.glob('outer_*/problems/*/problem_state.json')):
 st=read(sp);root=sp.parent;pid=root.name;outer=root.parents[1].name;prep=read(root/'target_critic/prepared.json');fc=read(root/'target_critic/frozen_cases.json');exit_state=optional(root/'search_exit.json');handoff=optional(root/'handoff.json');receipt=optional(root/'inner_01/receipt.json');plan={r['case_id']:r for r in st['case_plan']}
 if exit_state and exit_state.get('top1'):top.add(exit_state['top1'])
 problems.append(dict(outer=outer,problem=pid,Q=st['problem']['Q'],epoch=st['epoch_id'],case_count=len(fc['cases']),case_plan_counts=dict(Counter(r['evaluation_status'] for r in st['case_plan'])),source_executions=len({c['execution_id'] for c in fc['cases']}),preparation_summary=prep['summary'],stop_reason=exit_state.get('stop_reason') if exit_state else None,top1=exit_state.get('top1') if exit_state else None))
 definitions.append(dict(outer=outer,problem=pid,problem_definition=st['problem'],target=st['target'],critic=st['critic'],epoch=st['epoch_id'],case_plan=st['case_plan'],smoke=st['smoke'],preparation_summary=prep['summary'],search_exit=exit_state))
 for n in ('problem_state.json','search_exit.json','handoff.json','target_critic/prepared.json','target_critic/frozen_cases.json','inner_01/receipt.json'):copy(root/n,Path('analysis_inputs/task')/outer/'problems'/pid/n)
 for case in fc['cases']:
  case_rows.append(dict(outer=outer,problem=pid,**case,applicability=plan[case['case_id']]['evaluation_status'],smoke=case['case_id'] in st['smoke']['smoke_case_ids']))
  for k in ('inputs_ref','context_ref'):payload(case[k],dict(outer=outer,problem=pid,case_id=case['case_id'],kind=k))
 measurements=[]
 for p in (root/'measurements').glob('*/*.json'):
  m=read(p);measurements.append(m);scores.append(dict(outer=outer,problem=pid,**m));copy(p,Path('analysis_inputs/formal_measurements')/outer/pid/p.parent.name/p.name)
  for k in ('inputs_ref','output_ref','measurements_ref'):
   if k in m:payload(m[k],dict(outer=outer,problem=pid,case_id=m['case_id'],version=m['version'],result_id=m['result_id'],kind=k))
 from fractions import Fraction
 for version in sorted({r['version'] for r in measurements}):
  rows=[r for r in measurements if r['version']==version];seeds=defaultdict(list)
  for r in rows:
   if r['evaluation_status']=='scored':seeds[r['seed']].append(Fraction(str(r['score'])))
  score=sum(sum(v)/len(v) for v in seeds.values())/len(seeds) if seeds else None
  candidates.append(dict(outer=outer,problem=pid,version=version,case_count=len(rows),scored=sum(r['evaluation_status']=='scored' for r in rows),ready_true=sum(r.get('ready') is True for r in rows),hard_contract_pass=sum(r.get('hard_contract_ok') is True for r in rows),score_q=int(score*1000000+Fraction(1,2)) if score is not None and all(not r.get('error_domain') for r in rows) else None,mean_score=mean(r['score'] for r in rows if r.get('score') is not None) if seeds else None,top1=bool(exit_state and exit_state['top1']==version)))
for c in candidates:
 copy(lib/'artifacts'/str(c['version']+'.json'),'analysis_inputs/candidate_artifacts/'+c['version']+'.json')
table('problems',problems);table('cases',case_rows);table('candidate_case_scores',scores);table('candidates',candidates);save('problem_definitions.json',definitions);table('case_payload_index',[r for r in payload_rows if 'version' not in r]);table('candidate_payload_index',[r for r in payload_rows if 'version' in r])
programs={};initial=read(TASK/'wave_00.json')['rows'][0]['program_id'] if (TASK/'wave_00.json').is_file() else None
for p in TASK.glob('programs/*/bundle.json'):
 d=read(p)
 if initial is None and 'policy.py' not in d['files']:initial=d['program_id']
 programs[d['program_id']]=dict(program_hash=d['program_hash'],name='imported_Fix_W0' if d['program_id']==initial else None,aliases=d['registry']['aliases'],required_tool_sites=d['registry']['required_tool_sites'],bundle=str(p))
 copy(p,Path('analysis_inputs/programs')/p.parent.name/'bundle.json')
 for n,loc in d['files'].items():
  assert sha(loc)==d['hashes'][n];copy(loc,Path('analysis_inputs/programs')/p.parent.name/'files'/n)
  if n=='policy.py' and not programs[d['program_id']]['name']:
   matches=[q.parent.name for q in TASK.glob('stages/**/sealed_submission/*/policy.py') if sha(q)==sha(loc)];programs[d['program_id']]['name']=matches[0] if len(matches)==1 else 'generated_'+d['program_id'][:10]
trials=[];generated=[];effects=[];apis=Counter();record_roots=[TASK/'executions',*TASK.glob('final/*/executions_store/executions')]
for eroot in record_roots:
 for p in sorted(eroot.glob('*/attempts/*/request.json')):
  req=read(p);rsp=optional(p.with_name('native-response.json'));record=optional(p.with_name('record.json'));native=(rsp or {}).get('trial',{});finish=(rsp or {}).get('trial_finish') or {};pid=req['bundle']['program_hash'];trace=optional(p.with_name('trace.json'));phase=req['phase'];cohort='W0' if pid==initial and eroot==TASK/'executions' else 'outer_01' if eroot==TASK/'executions' else 'validation' if '/validation/' in str(eroot) else 'heldout'
  valid=all(finish.get(k) is True for k in ('process_tree_stopped','execution_complete','evidence_complete','reusable')) and native.get('status')=='complete' and bool(record and record.get('trusted_terminal') and record.get('terminal_label') in ('S','F'))
  outcome='success' if valid and native.get('task_completed') is True else 'failure' if valid and native.get('task_completed') is False else 'unknown'
  row=dict(terminal_label=(record or {}).get('terminal_label'),attempt_sequence=(record or {}).get('attempt_sequence'),execution_success=native.get('execution_success'),sandbox_rc=native.get('sandbox_rc'),result_grace_seconds=cpu['result_grace_seconds'],finalization_retries_limit=cpu['finalization_retries'],cohort=cohort,phase=phase,program=programs.get(pid,{}).get('name'),program_hash=pid,seed=req['seed'],execution_id=req['execution_id'],status=native.get('status','not_returned'),outcome=outcome,success=native.get('task_completed') if valid else None,trusted_trial_receipt=valid,host_execution_record_trusted=bool(record and record.get('trusted_terminal')),trial_tree_stopped=finish.get('process_tree_stopped'),gpu=req['gpu'],started_at=native.get('started_at'),finished_at=native.get('finished_at'),native_wall_seconds=native.get('execution_wall_seconds'),execution_seconds=(record or {}).get('execution_seconds'),resident_request_seconds=(rsp or {}).get('resident_metrics',{}).get('request_seconds'),generated_calls=0,public_calls=0,request_path=str(p),record_path=str(p.with_name('record.json')) if record else None,trace_path=str(p.with_name('trace.json')) if trace else None,error=native.get('error'))
  if trace:
   mp=Path(trace['monitor_ref']);assert sha(mp)==trace['files'][str(mp)];monitor=read(mp)
   for c in trace['tool_call_index']:
    apis[cohort,c['version'],c['status']]+=1
    if c['version'].startswith('lift2.'):row['public_calls']+=1
    else:row['generated_calls']+=1
   for c in monitor.get('calls',[]):
    if c['version'].startswith('lift2.'):continue
    generated.append(dict(cohort=cohort,program_hash=pid,execution_id=req['execution_id'],seed=req['seed'],version=c['version'],invocation_id=c['invocation_id'],status=c['status'],consumer_count=len(c.get('consumers',[])),consumer_operation_count=sum(len(x['operations']) for x in c.get('consumers',[])),context_operation=c.get('context',{}).get('operation')))
   # Effects are Host interpretation in complete wave rows, not native record fields.
  for name in ('request.json','native-response.json','record.json'):
   copy(p.with_name(name),Path('analysis_inputs/executions')/cohort/req['execution_id']/name)
  trials.append(row)
assert len(trials)==len({r['execution_id'] for r in trials})
table('trials',trials);table('generated_tool_calls',generated);table('effect_observations',effects);table('api_call_counts',[dict(cohort=k[0],version=k[1],status=k[2],calls=v) for k,v in sorted(apis.items())]);save('program_definitions.json',programs)
pr=[]
for key in sorted({(r['cohort'],r['program_hash']) for r in trials}):
 rows=[r for r in trials if (r['cohort'],r['program_hash'])==key];valid=[r for r in rows if r['trusted_trial_receipt']];times=[r['native_wall_seconds'] for r in valid if r['native_wall_seconds'] is not None]
 pr.append(dict(cohort=key[0],program=programs[key[1]]['name'],program_hash=key[1],requested_trials=len(rows),trusted_finished_trials=len(valid),successes=sum(r['success'] is True for r in valid),failures=sum(r['success'] is False for r in valid),unknown=len(rows)-len(valid),conditional_success_rate=sum(r['success'] is True for r in valid)/len(valid) if valid else None,planned_seed_count=len(cfg['seeds']['development' if key[0] in ('W0','outer_01') else 'validation' if key[0]=='validation' else 'evaluation']),mean_native_seconds=mean(times) if times else None,median_native_seconds=median(times) if times else None,generated_calls=sum(r['generated_calls'] for r in rows)))
table('program_results',pr)
phases=[]
for name in ('W0','outer_01','validation','heldout'):
 rr=[r for r in trials if r['cohort']==name];valid=[r for r in rr if r['trusted_trial_receipt']];starts=[r['started_at'] for r in rr if r['started_at']];ends=[r['finished_at'] for r in rr if r['finished_at']]
 phases.append(dict(cohort=name,status='not_run' if not rr else 'completed' if len(valid)==len(rr) and (name!='outer_01' or any(TASK.glob('outer_*/wave.json'))) else 'partial',requested_trials=len(rr),trusted_finished_trials=len(valid),successes=sum(r['success'] is True for r in valid),unknown=len(rr)-len(valid),first_start=min(starts) if starts else None,last_finish=max(ends) if ends else None,observed_wall_span_seconds=max(ends)-min(starts) if starts and ends else None))
table('execution_phases',phases)
waves=[]
for p in [TASK/'wave_00.json',*sorted(TASK.glob('outer_*/wave.json'))]:
 if p.is_file():
  d=read(p);waves.append(dict(file=str(p),wave_id=d.get('wave_id'),rows=len(d['rows']),fresh=len(d['fresh']),outcomes=dict(Counter(r['task_outcome'] for r in d['rows']))));copy(p,Path('analysis_inputs/task')/p.relative_to(TASK))
table('waves',waves)
wave_effects=[]
for p in [TASK/'wave_00.json',*sorted(TASK.glob('outer_*/wave.json'))]:
 if not p.is_file():continue
 d=read(p);fresh={r['execution_id'] for r in d['fresh']}
 for row in d['rows']:
  for e in row.get('effects',[]):wave_effects.append(dict(outer=d.get('outer'),fresh=row['execution_id'] in fresh,execution_id=row['execution_id'],program_hash=row['program_id'],seed=row['seed'],task_outcome=row['task_outcome'],**e))
table('effect_observations',wave_effects)

for name in ('interruption.json','freeze.json','final/report.json','final/selection.json','final/validation/summary.json','final/heldout/summary.json'):
 if (TASK/name).is_file():copy(TASK/name,'analysis_inputs/task/'+name)
 elif name!='interruption.json':GAPS.append(dict(path=str(TASK/name),reason='not produced in this execution'))
for p in TASK.glob('outer_*/maintenance_receipt.json'):copy(p,Path('analysis_inputs/task')/p.relative_to(TASK))
pool=[]
for p in TASK.glob('stages/outer_*/maintenance/sealed_submission/pool_update.json'):pool.append(dict(file=str(p),decision=read(p)))
save('pool_decisions.json',pool)
publication=pipeline['pool_publication'];quality=pipeline['real_output_quality']
table('pool_changes',[dict(action='add',version=publication['only_added'],before=publication['before'],after=publication['after'],before_count=publication['before_count'],after_count=publication['after_count'],wave=publication['wave'],statistics=publication['statistics'],real_calls=quality['actual_calls'],observations=quality['observations'],quality_pass_count=quality['pass_count'],known_coverage=quality['known_coverage'],decision_source=pool[0]['file'])])

media=[dict(path=str(p),bytes=p.stat().st_size,copied=False) for p in RUN.rglob('*') if p.is_file() and p.suffix.lower() in ('.mp4','.webm')];table('media_index',media)
resident=[]
for p in TASK.glob('resident-workers/*/slot_*/generation_*/service.json'):
 d=read(p);clear=optional(p.parent/'retirement_clearance.json');stop=optional(p.parent/'service_stopped.json');resident.append(dict(phase=d['phase'],gpu=d['gpu'],slot=p.parents[1].name,job_id=d['job_id'],original_scope_confirmed=clear is not None,service_stopped_record=stop is not None,service=str(p)))
 for n in ('service.json','retirement_clearance.json','service_stopped.json','lifecycle.jsonl'):copy(p.parent/n,Path('analysis_inputs/resident_services')/p.parent.relative_to(TASK/'resident-workers')/n)
table('resident_services',resident)
# Private traces/media stay in data storage; source inventories retain exact original location.
for p in TASK.glob('executions/*/attempts/*/native/*/seed_*/attempts/*/runner.log'):copy(p,Path('evidence/runner_logs')/p.relative_to(TASK/'executions'))
for n in ('controller.log',):copy(RUN.parent/'launch'/n,'evidence/launch/'+n)
for p in (RUN/'mps').glob('gpu-*/p-*/*'):
 if p.is_file() and (p.suffix in ('.json','.jsonl','.log')):copy(p,Path('evidence/mps')/p.relative_to(RUN/'mps'))
if a.replay_base:
 rb=Path(a.replay_base);save('independent_a3_replay/origin.json',dict(source=str(rb),scope='Independent same-frozen-problem A3 only; never merged into main token totals or task success.'))
 for n in ('replay.json',):copy(rb/'execution'/n,'independent_a3_replay/'+n)
 for n in ('owner_proof.json','source_manifest.json'):copy(rb/n,'independent_a3_replay/'+n)
 for p in (rb/'model_evidence').rglob('*'):
  if p.is_file():copy(p,Path('independent_a3_replay/model_evidence')/p.relative_to(rb/'model_evidence'))
 for p in (rb/'execution/ours/tasks/task_15/stages').glob('**/capability.json'):
  stage=p.parent.relative_to(rb/'execution/ours/tasks/task_15/stages')
  for n in ('capability.json','budget.json','terminal.json','acceptance.json','prompt.txt','system_prompt.txt'):copy(p.parent/n,Path('independent_a3_replay/analysis_inputs')/stage/n)
  for f in (p.parent/'sealed_submission').rglob('*'):
   if f.is_file() and '__pycache__' not in f.parts:copy(f,Path('independent_a3_replay/analysis_inputs')/stage/'sealed_submission'/f.relative_to(p.parent/'sealed_submission'))
 for n in ('agent_stages.json','host_checks.json','acceptance_report.json'):
  if (BASE/n).is_file():copy(BASE/n,'evidence/original_analysis/'+n)
reference=read(REF/'summary.json');save('historical_v6_reference.json',dict(source=str(REF),summary=reference,comparison_scope='Different A12 objective, fixed case count and actual workload; historical and current totals are descriptive only, not a controlled performance or token savings estimate.'))
old_stages=rawcsv(REF/'agent_stages.csv');compare=[]
for role in ('A12','A3','A4','A5'):
 old=[r for r in old_stages if r['role']==role];new=[r for r in stages if r['role']==role]
 compare.append(dict(role=role,historical_responses=sum(int(r['responses']) for r in old),current_responses=sum(r['responses'] for r in new),historical_total_tokens=sum(int(r['total_tokens']) for r in old),current_total_tokens=sum(r['total_tokens'] for r in new),current_stage_status='not_run' if not new else 'accepted' if all(r['accepted'] for r in new) else 'not_accepted',causal_savings_claim=False))
table('historical_stage_comparison',compare)
summary=dict(title='Ours task15 v6 grace600 retry2 完整运行记录',origin=origin,run_status=run['status'],returncode=run.get('returncode'),wall_seconds=run.get('invocation_wall_seconds'),configuration=dict(runtime=cfg['runtime'],ours=cfg['ours'],model={k:cfg['model'].get(k) for k in ('provider','name','profile','codex_version','context_window','reasoning_effort')},seeds=cfg['seeds']),token_totals=accounting['token_totals'],stages=stages,program_results=pr,phases=phases,problems=problems,candidates=candidates,owner_proof_summary={k:owner[k] for k in ('final_clean','owner_identity_count','supervisor_result_count','unconfirmed_supervisor_results','mps_cleanup')},cpu=cpu,performance=performance,acceptance=completion,acceptance_limits=limits,pool_publication=publication,real_output_quality=quality,final_selection=pipeline['validation_selection'],heldout=pipeline['heldout'],evidence_counts=dict(physical_requests=len(trials),trusted_physical_trials=sum(r['trusted_trial_receipt'] for r in trials),model_responses=len(responses),model_tools=forensic['tool_calls'],fixed_cases=len(case_rows),formal_measurements=len(scores),generated_tool_calls=len(generated),host_self_tests=len(checks)),missing_outputs=GAPS,limits=[
 '本独立完整运行 120 条真实 trial 全部可信，UNKNOWN=0、基建重试=0、deadline=0。任务失败 F 与执行基础设施错误分开；先前失败运行不并入本轮。',
 '任务成功、程序硬合同、离线 score、output quality 与 execution effect 分别报告。正式 held-out 为赢家 4/24；开发和 validation 不能替代 held-out。A4 曾有一份语法不合法草稿，被 Host 拒绝并在本阶段修正。',
 'Token accounting follows Ours section 1.4: deduplicate response_id; cached input is included in input; reasoning included in output. No tariff/account bill, so no monetary estimate. Exact per-tool context token attribution is unavailable.',
 '历史运行的目标、case 数、程序数与宿主负载不同；总耗时和 token 只作描述性对照，不作因果节省比例。',
 '600 秒收尾失败后的两次重试在本轮实际 GPU 未触发，仅 CPU 覆盖；本轮验证了 313/381 秒后可信完成。原 worker 存活且停止期限到达的 MPS 故障分支仅有 CPU fake MPS 验证，实际 GPU 正常退出和清理通过。',
 'NumPy 几何／数组分配长尾的精确触发尚未确认。栈和内存压力相关证据保留，不能据此断言泄漏或 THP 根因；最大 collection 379.876 秒，实际 post-policy 381.024 秒。',
 '468 份生产文件与 26 份测试文件按原验收无漂移；本次离线导出不重新运行机器人、模型、critic 或 CPU 测试。运行快照与当前源码身份分别记录。',
 'Original false cleanup receipts stay false even if sampled owners disappeared. A completed controller alone is insufficient whole-tree proof.',
 'Original model sessions, raw logs, simulation caches and videos stay under data filesystem. Report contains derived tables and selected immutable analysis inputs only.'
 ])
save('summary.json',summary);save('analysis_inputs_manifest.json',MANIFEST);save('source_checksums.json',SOURCES);save('table_row_counts.json',COUNTS)
def ht(rows,fields):
 return '<table><tr>'+''.join('<th>'+html.escape(k)+'</th>' for k in fields)+'</tr>'+''.join('<tr>'+''.join('<td>'+html.escape(str(r.get(k,'')))+'</td>' for k in fields)+'</tr>' for r in rows)+'</table>'
# Recoverable draft failures are explicitly separate from physical infrastructure failures.
failure_rows=[dict(stage=r['stage'],role=r['role'],kind='draft_contract_rejection',infra_failure=False,resolved_within_stage=True,invocation=r['invocation'],failures=r['failures'],receipt_path=r['receipt_path']) for r in checks if not r['passed']]
table('failure_timeline',failure_rows)
save('failure_analysis.json',dict(run_status=run['status'],returncode=run.get('returncode'),infrastructure_errors=0,unknown=0,deadline_events=completion['deadline_events'],finalization_retries_triggered=False,draft_contract_rejections=failure_rows,long_tail=limits['unresolved'],cpu_only_paths=limits['cpu_only_paths'],earlier_failure_preserved=limits['old_failure_retained'],scope='Current independent complete run only; draft contract failures are preserved rather than represented as runtime infrastructure failures.'))
# A file inventory gives exact original paths without duplicating 12.55 GB of simulator evidence.
table('trial_evidence_index',[dict(execution_id=r['execution_id'],cohort=r['cohort'],trace_path=r['trace_path'],trace_sha256=sha(r['trace_path']),trace_bytes=Path(r['trace_path']).stat().st_size,raw_trace_copied=False,record_report_file='analysis_inputs/executions/'+r['cohort']+'/'+r['execution_id']+'/record.json') for r in trials])
save('table_row_counts.json',COUNTS)
body='<h1>'+summary['title']+'</h1><p>状态：<strong>'+html.escape(run['status'])+'</strong>。总墙钟 2小时7分10秒；120 条真实执行全部可信，held-out 4/24（16.67%），CPU 346 项通过。本报告为原始收据离线导出。</p><p>原始运行：'+html.escape(str(RUN))+'</p>'
body+='<h2 id="stage">Agent 阶段与 token</h2>'+ht(stages,['stage','role','accepted','budget_used_seconds','responses','input_tokens','cached_input_tokens','cache_miss_input_tokens','output_tokens','total_tokens'])
body+='<h2 id="execution">真实执行结果</h2>'+ht(phases,['cohort','status','requested_trials','trusted_finished_trials','successes','unknown','observed_wall_span_seconds'])+ht(pr,['cohort','program','requested_trials','planned_seed_count','trusted_finished_trials','successes','failures','unknown','generated_calls'])
body+='<h2 id="timing">各阶段与执行收尾耗时</h2>'+ht(phase_spans['rows'],['phase','kind','wall_seconds','trials','successes'])+'<p>并行 worker 的 trial 秒数不能相加当作墙钟；Host 解释、选优和服务退役间隙保留在总墙钟中。逐 seed 的活动、collection、capture、resident 请求耗时见 native_phase_timings.csv。</p>'
body+='<h2 id="delivery">交付、Pool 与冻结选择</h2><p>A12 一次选择 1 个问题；268 个相关 context 全遍历，260 次隔离 prepare，256 条 input_unavailable 排除后固定 12 个 quality case、5 条 smoke。A3 三新候选、第一内轮 READY、每问题仅 Top1。A4 交付五份完整程序，按真实任务成功优先选开发赢家。A5 在实际 89 次调用的质量观察后仅新增 Top1，Pool 30→31；不追加脚本 quality eligibility。冻结后由 validation 选赢家，再做 24 个 held-out。</p><pre>'+html.escape(json.dumps(dict(pool_publication=publication,real_output_quality=quality,selection=pipeline['validation_selection']),ensure_ascii=False,indent=2))+'</pre>'
body+='<h2 id="failures">异常、修正与未验收分支</h2><p>本轮没有 UNKNOWN、基建重试或 deadline 事件。A4 首份草稿有一处语法错误，被 Host 拒绝后同阶段修正；该失败收据及修正后的交付均保留。底层几何/内存长尾精确根因仍未知，新收尾失败重试和异常 MPS 分支未在本次 GPU 触发。</p>'+ht(failure_rows,['stage','kind','infra_failure','resolved_within_stage','failures'])
body+='<h2 id="cases">冻结问题与正式比较</h2>'+ht(problems,['problem','Q','case_count','case_plan_counts','preparation_summary','stop_reason','top1'])+ht(candidates,['problem','version','case_count','ready_true','hard_contract_pass','score_q','top1'])
body+='<h2 id="checks">Host 自检</h2>'+ht(checks,['stage','role','passed','returncode','worker_modes','failures'])
body+='<h2 id="forensics">模型内部工具取证</h2>'+ht(forensic['roles'],['role','model_responses','explicit_file_read_references','bash_calls','repeated_file_paths','verified_full_file_extra_reads','tool_outputs_truncated','self_test_invocations','max_context_input_tokens'])
body+='<p>详细命令、重复读取、压缩窗口和工具输出字节见 codex_tool_forensics；静态引用不是 OS 读取次数，也不证明无效探索。</p>'
body+='<h2 id="comparison">历史参考与 CPU 性能</h2>'+ht(compare,['role','historical_responses','current_responses','historical_total_tokens','current_total_tokens','current_stage_status'])+'<pre>'+html.escape(json.dumps(dict(cpu=summary['cpu'],performance=summary['performance']),ensure_ascii=False,indent=2))+'</pre>'
body+='<h2 id="cleanup">原始 owner 与清理证明</h2><pre>'+html.escape(json.dumps(summary['owner_proof_summary'],ensure_ascii=False,indent=2))+'</pre>'
body+='<h2 id="limits">未解决项与统计边界</h2><ul>'+''.join('<li>'+html.escape(x)+'</li>' for x in summary['limits'])+'</ul><pre>'+html.escape(json.dumps(GAPS,ensure_ascii=False,indent=2))+'</pre>'
links=['summary.json','failure_analysis.json','failure_timeline.csv','acceptance_limits.json','phase_spans.csv','native_phase_timings.csv','stage_timings.csv','performance_comparison.json','pool_changes.csv','trial_evidence_index.csv','evidence/cpu/changes.patch','evidence/cpu/changed_files.json','evidence/cpu/deleted_files.json','agent_stages.csv','model_responses.csv','program_results.csv','trials.csv','cases.csv','candidates.csv','candidate_case_scores.csv','self_tests.csv','resident_services.csv','case_payload_index.csv','candidate_payload_index.csv','media_index.csv','analysis_inputs_manifest.json','source_checksums.json','codex_tool_forensics/tool_calls.csv','codex_tool_forensics/response_operations.csv','codex_tool_forensics/repeated_files.csv','evidence/real_owner_proof.json','verification.json','checksums.json','report_bundle.zip']
if a.replay_base:links+=['independent_a3_replay/execution_summary.json','independent_a3_replay/model_evidence/summary.json']
if a.replay_base:
 replay_state=read(Path(a.replay_base)/'execution/replay.json');save('independent_a3_replay/execution_summary.json',replay_state)
 body+='<h2 id="replay">独立 A3 回放</h2><p>同一冻结问题、32 个 case、原五条 smoke、三候选及相同模型/预算。只验证 A3，不计入主运行成功率或 token；不重开旧阶段。</p><pre>'+html.escape(json.dumps(read(Path(a.replay_base)/'model_evidence/summary.json')['roles'],ensure_ascii=False,indent=2))+'</pre>'
body+='<h2 id="files">数据与分析文件</h2><ul>'+''.join('<li><a href="'+x+'">'+x+'</a></li>' for x in links)+'</ul>'
(HERE/'report.html').write_text('<!doctype html><html lang="zh"><meta charset="utf-8"><title>'+summary['title']+'</title><style>body{font:15px sans-serif;line-height:1.6;margin:28px}table{border-collapse:collapse;font-size:12px;display:block;overflow:auto}td,th{border:1px solid #bbb;padding:6px;max-width:400px;overflow-wrap:anywhere}th{background:#eee}pre{white-space:pre-wrap;overflow-wrap:anywhere}li{margin:8px}</style>'+body+'</html>')
# Keep the exporter and invocation for reproducibility; it does not replay recorded commands.
copy(Path(__file__),'build_report.py');save('export_arguments.json',vars(a))
checks={}
for name,n in COUNTS.items():checks['rows_'+name]=len(rawcsv(HERE/(name+'.csv')))==n
checks['unique_response_ids']=len(responses)==len({r['response_id'] for r in responses})
for k,v in accounting['token_totals'].items():checks['tokens_'+k]=sum(int(r[k]) for r in responses)==v
checks['full_physical_matrix']=len(trials)==120 and all(r['trusted_trial_receipt'] and r['execution_success'] and r['sandbox_rc']==0 and r['attempt_sequence']==0 for r in trials)
checks['case_candidate_matrix']=len(case_rows)==12 and len(candidates)==3 and len(scores)==36 and sum(c['top1'] for c in candidates)==1
checks['all_agent_stages_accepted']=len(stages)==4 and all(s['accepted'] and s['budget_jobs']==1 and not s['rejected'] for s in stages)
checks['original_cleanup_passed']=owner['final_clean'] and not owner['unconfirmed_supervisor_results'] and not owner['read_errors']
checks['actual_cpu_346_passed']=cpu['tests']==346 and cpu['returncode']==0
checks['full_run_not_merged_with_previous_failure']=completion['requirements']['original_failure_preserved'] and not a.replay_base
checks['unique_execution_ids']=len(trials)==len({r['execution_id'] for r in trials})
checks['formal_case_bindings']=all((r['outer'],r['problem'],r['case_id']) in {(c['outer'],c['problem'],c['case_id']) for c in case_rows} for r in scores)
checks['all_copied_source_hashes_match']=all(sha(HERE/m['copy'])==m['sha256'] for m in MANIFEST)
checks['no_active_recorded_owner']=not owner['live_matching_owners']
checks['no_main_replay_token_merge']=len(responses)==accounting['response_count']
checks['incomplete_scope_preserved']=(run['status']=='complete') or not any(p['cohort'] in ('validation','heldout') and p['status']=='completed' for p in phases)
future={'verification.json','checksums.json','report_bundle.zip'}
checks['local_html_links']=all((HERE/x).is_file() or x in future for x in links)
assert all(checks.values()),checks
save('verification.json',dict(all_checks_passed=True,checks=checks,scope='Report export, byte hashes, algebra and links only; not GPU/model acceptance.',source_run_status=run['status']))
# Rebuild source inventory after all reads, before hashing the sealed package.
save('source_checksums.json',{p:h for p,h in SOURCES.items() if not Path(p).is_relative_to(HERE)})
files=[p for p in HERE.rglob('*') if p.is_file() and p.name not in ('checksums.json','report_bundle.zip','package.sha256.json')]
sums={str(p.relative_to(HERE)):sha(p) for p in files};save('checksums.json',sums)
with zipfile.ZipFile(HERE/'report_bundle.zip','w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
 for p in files+[HERE/'checksums.json']:z.write(p,str(p.relative_to(HERE)))
with zipfile.ZipFile(HERE/'report_bundle.zip') as z:
 assert z.testzip() is None
 assert all(hashlib.sha256(z.read(n)).hexdigest()==h for n,h in sums.items())
save('package.sha256.json',dict(report_bundle_sha256=sha(HERE/'report_bundle.zip'),members=len(files)+1,archive_crc_verified=True,member_sha256_verified=True))
# Publish only the verified immutable package; original data and template remain untouched.
assert not DEST.exists()
shutil.copytree(HERE,DEST)
assert not any(p.is_symlink() for p in DEST.rglob('*'))
assert all(sha(DEST/n)==h for n,h in sums.items())
assert sha(DEST/'report_bundle.zip')==sha(HERE/'report_bundle.zip')
print(json.dumps(dict(report=str(DEST),files=len(files),tables=len(COUNTS),copied_inputs=len(MANIFEST),checks_passed=True,source_status=run['status'])))
