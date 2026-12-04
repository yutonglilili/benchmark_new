from report_common import *
import shutil
main=read(HERE/'summary.json');trials=csv_read(HERE/'trials.csv');baseline={r['seed']:r for r in trials if r['cohort']=='W0'};paired=[]
for program in main['program_results']:
 if program['cohort']!='outer_01':continue
 for row in trials:
  if row['cohort']!='outer_01' or row['program_hash']!=program['program_hash']:continue
  before=baseline[row['seed']];a=before['success']=='True';b=row['success']=='True';paired.append(dict(program=program['program'],program_hash=program['program_hash'],seed=int(row['seed']),baseline_success=a,candidate_success=b,transition=('S' if a else 'F')+'->'+('S' if b else 'F'),baseline_progress=float(before['progress']),candidate_progress=float(row['progress']),baseline_execution_id=before['execution_id'],candidate_execution_id=row['execution_id'],interpretation='Observed paired seed outcomes; program/control changes and vision/GPU variability prevent isolated tool-causal attribution.'))
csv_out('candidate_program_paired_seeds',paired)
ref=read(REPO/'ours_task12_v5_run_report_20261204/summary.json');cross=[]
for name,data in [('task15_v6_this_run',main),('task12_v5_reference',ref)]:cross.append(dict(run_label=name,task=data['task'],protocol=data['configuration']['ours']['protocol_id'],max_inner=data['configuration']['ours'].get('max_inner_rounds'),max_outer=data['configuration']['ours']['max_outer_rounds'],logical_stages=len(data['stages']),problems=len(data['problems']),physical_trials=data['evidence_counts']['trials'],responses=data['token_totals']['responses'],tokens=data['token_totals']['total_tokens'],controller_wall_seconds=data['controller']['wall_seconds'],comparison='Different task, protocol, round/problem/program/trial counts; descriptive only, not controlled savings.'))
csv_out('cross_run_context',cross)
shutil.copy2(HERE/'evidence/implementation.diff',HERE/'runtime_acceptance.diff');shutil.copy2(HERE/'evidence/deleted_files.json',HERE/'deleted_files.json');shutil.copy2(BASE/'validation_report.html',HERE/'evidence/implementation_validation_report.html');shutil.copy2(BASE/'artifact_manifest.json',HERE/'original_report_checksums.json')
shutil.copy2(HERE/'codex_tool_forensics/cli_self_test_attempts.csv',HERE/'cli_self_test_attempts.csv');TABLES['cli_self_test_attempts']=len(csv_read(HERE/'cli_self_test_attempts.csv'))
counts=read(HERE/'table_row_counts.json');counts.update(TABLES);save('table_row_counts.json',counts)
main['self_tests']['cli_attempts']=6;main['self_tests']['total_host_and_cli_attempts']=12;main['full_context_case_proof']=read(HERE/'full_context_case_proof.json');main['data_dictionary']['case_payload_index']='96 input/context object references, all original bytes copied to report_file; raw path retained. These are payloads for 48 cases, not 96 independent cases.';main['data_dictionary']['candidate_program_paired_seeds']='All 3 new programs versus W0 on original 12 seeds; transitions are observed association, not randomized isolated tool causality.';save('summary.json',main)
source=read(HERE/'source_checksums.json');source.update(SOURCES);save('source_checksums.json',{k:v for k,v in source.items() if not Path(k).resolve().is_relative_to(HERE)})
save('local_copy.json',dict(report_path=str(HERE),project_copy_created=False,reason='Current AGENTS.md requires new experiment outputs under /data-training/lyt/outputs; this turn requests matching report contents, without explicitly overriding storage policy.',raw_data=str(RUN),reference_folder=str(REPO/'ours_task12_v5_run_report_20261204')))
print(json.dumps(dict(paired_rows=len(paired),tables=len(counts))))
