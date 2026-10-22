"""Export fixed-program combo rates, original milestones and failure evidence."""
from pathlib import Path
import argparse
import hashlib
import json

from scripts.reporting.summarize_manual_solvability import summarize
from scripts.reporting.export_manual_review import export


def review(campaign):
    campaign=Path(campaign).resolve()
    runs=[p for p in campaign.iterdir() if p.is_dir() and (p/'invocation.json').is_file()]
    summary=summarize(runs,campaign,task_family='combo')
    fixed=export(campaign/'solvability_summary.json')
    records=[]
    for candidate in summary['candidates']:
        cancellation=Path(candidate['run'])/'superseded_by_code_fix.json'
        interrupted=set()
        if cancellation.exists():
            for name in json.loads(cancellation.read_text()).get('interrupted_cases',[]):
                task,text=name.rsplit('_seed',1);interrupted.add((task,int(text)))
        for result in candidate['tasks']:
            for seed in range(1,17):
                if (result['task'],seed) in interrupted:continue
                case=Path(candidate['run'])/f'{result["task"]}_seed{seed:02d}'
                path=case/'report.json'
                if not path.is_file(): continue
                data=json.loads(path.read_text())
                if 'execution_seconds' not in data: continue
                progress_file=case/'subtask_progress.json'
                progress=json.loads(progress_file.read_text()) if progress_file.is_file() else None
                stages=[e for e in data.get('oracle_events',[]) if e['label'] in ('combo_stage_end','combo_policy_stopped','combo_lost_grasp','combo_asset_or_access_suspicion','combo_grasp_failure')]
                records.append(dict(task=result['task'],seed=seed,manual_version=candidate['manual_version'],
                    task_success=data['task_success'],error=data.get('error'),report=str(path),
                    videos=data.get('videos',{}),milestone_progress=progress,
                    stage_evidence=stages[-12:],physical_sim_seconds=data.get('execution_end_sim_seconds'),
                    original_episode_seconds=data.get('task_episode_length_s')))
    baseline=json.loads((campaign/'original_task_seed_asset_hashes.json').read_text())
    changed=[p for p,sha in baseline.items() if hashlib.sha256(Path(p).read_bytes()).hexdigest()!=sha]
    payload=dict(original_files_checked=len(baseline),changed_original_files=changed,
                 tasks_proven_at_90_percent=summary['tasks_proven_at_90_percent'],
                 aggregate_fixed_cohorts=fixed['aggregate_fixed_cohorts'],records=records)
    (campaign/'combo_execution_evidence.json').write_text(json.dumps(payload,indent=2,ensure_ascii=False)+'\n')
    return payload


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('campaign',type=Path)
    result=review(parser.parse_args().campaign)
    print(json.dumps({k:result[k] for k in ('original_files_checked','changed_original_files','tasks_proven_at_90_percent','aggregate_fixed_cohorts')}))
