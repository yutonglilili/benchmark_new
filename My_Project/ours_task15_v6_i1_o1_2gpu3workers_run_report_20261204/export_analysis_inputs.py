"""Copy small frozen analysis inputs; index large media/payloads, no run mutation."""
from report_common import *
import shutil
inputs=HERE/'analysis_inputs';inputs.mkdir(exist_ok=True)
manifest=[];seen_targets=set()
def copy(source,target):
 source=Path(source);target=inputs/target;target.parent.mkdir(parents=True,exist_ok=True);h=sha(source)
 if target.exists():assert sha(target)==h
 else:shutil.copy2(source,target)
 assert sha(target)==h;SOURCES[str(source)]=h;
 if str(target) not in seen_targets:manifest.append(dict(source=str(source),copy=str(target.relative_to(HERE)),sha256=h,bytes=source.stat().st_size));seen_targets.add(str(target))
for name in ['run.json','resolved.json']:copy(RUN/name,'run/'+name)
for name in ['freeze.json','final/report.json','final/selection.json','final/validation/summary.json','final/heldout/summary.json','outer_01/outer_receipt.json','outer_01/maintenance_receipt.json','outer_01/deployment_manifest.json','outer_01/catalog_receipt.json','outer_01/C_t.json','outer_01/problems/p01/problem_state.json','outer_01/problems/p01/search_exit.json','outer_01/problems/p01/handoff.json','outer_01/problems/p01/target_critic/prepared.json','outer_01/problems/p01/target_critic/frozen_cases.json']:
 copy(TASK/name,'task/'+name)
for root in TASK.glob('stages/**/capability.json'):
 stage=str(root.parent.relative_to(TASK/'stages'));copy(root,Path('stages')/stage/'capability.json');copy(root.parent/'prompt.txt',Path('stages')/stage/'prompt.txt');copy(root.parent/'workspace/inputs/task_packet.json',Path('stages')/stage/'task_packet.json')
 for p in (root.parent/'sealed_submission').rglob('*'):
  if p.is_file() and '__pycache__' not in p.parts:copy(p,Path('stages')/stage/'sealed_submission'/p.relative_to(root.parent/'sealed_submission'))
 for receipt in (root.parent/'host_checks/runs').glob('*/receipt.json'):
  key=receipt.parent.name;copy(receipt,Path('host_checks')/stage/key/'receipt.json')
  sub=receipt.parent/'workspace/outputs/submission'
  for p in sub.rglob('*'):
   if p.is_file() and '__pycache__' not in p.parts:copy(p,Path('host_checks')/stage/key/'submission'/p.relative_to(sub))
for p in TASK.glob('programs/*/bundle.json'):
 bundle=read(p);copy(p,Path('programs')/p.parent.name/'bundle.json')
 for name,path in bundle['files'].items():copy(path,Path('programs')/p.parent.name/'files'/name)
for p in (BASE/'real-task15-acceptance/launch/frozen_runtime/policies/ours/tool_pool/prompts').glob('*.md'):copy(p,Path('runtime_prompts')/p.name)
state=read(TASK/'outer_01/problems/p01/problem_state.json');frozen=read(TASK/'outer_01/problems/p01/target_critic/frozen_cases.json');packet=read(TASK/'stages/outer_01/analysis/workspace/inputs/stage_context.json');index=read(TASK/'outer_01/context-index/index.json');global_ids=set(packet['history']['traces']);case_ids={c['execution_id'] for c in frozen['cases']}
proof=dict(full_source_execution_count=len(index['source_identities']),full_context_count=len(index['entries']),filtered_context_count=read(TASK/'outer_01/problems/p01/target_critic/prepared.json')['summary']['diagnostics']['filtered_context_count'],global_trace_count=len(global_ids),sampled_cases=len(frozen['cases']),case_source_executions=len(case_ids),cases_from_executions_outside_global_view=sorted(case_ids-global_ids),note='This real W0 index has 12 executions, and global view also contains all 12. It validates full sampling here, not the beyond-global-view branch; CPU regression covers that boundary.')
save('full_context_case_proof.json',proof)
fact=read(TASK/'stages/outer_01/maintenance/workspace/inputs/task_packet.json')['facts']['maintenance_evidence'];save('maintenance_evidence.json',fact);csv_out('maintenance_evidence',fact['value'])
payloads=[]
for case in frozen['cases']:
 for name in ['inputs_ref','context_ref']:
  ref=case[name];path=TASK.parents[1]/'library/objects'/ref['sha256'];assert path.is_file() and sha(path)==ref['sha256'];SOURCES[str(path)]=ref['sha256'];copy(path,Path('payloads')/(ref['sha256']+'.json'));payloads.append(dict(case_id=case['case_id'],kind=name,sha256=ref['sha256'],bytes=path.stat().st_size,path=str(path),report_file='analysis_inputs/payloads/'+ref['sha256']+'.json'))
csv_out('case_payload_index',payloads)
candidate_payloads=[]
for file in TASK.glob('outer_01/problems/p01/measurements/*/*.json'):
 row=read(file);copy(file,Path('formal_measurements')/file.parent.name/file.name)
 for kind in ['inputs_ref','output_ref','measurements_ref']:
  if kind not in row:continue
  ref=row[kind];path=TASK.parents[1]/'library/objects'/ref['sha256'];assert sha(path)==ref['sha256'];copy(path,Path('payloads')/(ref['sha256']+'.json'));candidate_payloads.append(dict(case_id=row['case_id'],version=row['version'],result_id=row['result_id'],kind=kind,sha256=ref['sha256'],bytes=path.stat().st_size,path=str(path),report_file='analysis_inputs/payloads/'+ref['sha256']+'.json'))
csv_out('candidate_payload_index',candidate_payloads)
media=[]
for p in RUN.rglob('*'):
 if p.is_file() and p.suffix.lower() in ('.mp4','.webm'):
  media.append(dict(path=str(p),bytes=p.stat().st_size,suffix=p.suffix,note='Original media remains in experiment; not copied into report bundle.'))
csv_out('media_index',media,fields=['path','bytes','suffix','note'])
save('analysis_inputs_manifest.json',manifest);save('analysis_inputs_source_checksums.json',SOURCES)
counts=read(HERE/'table_row_counts.json');counts.update(TABLES);save('table_row_counts.json',counts)
print(json.dumps(dict(copied_small_inputs=len(manifest),media=len(media),case_payload_refs=len(payloads),context_proof=proof)))
