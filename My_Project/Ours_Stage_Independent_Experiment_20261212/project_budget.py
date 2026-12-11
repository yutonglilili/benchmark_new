"""Same-arm budget projections, keeping missing roles and repeats unknown."""
from copy import deepcopy
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent))
from scripts.ours.experiments.token_budget import audit_baseline,make_report,identity


def read(p):
    return json.loads(Path(p).read_text())


def main():
    prior=ROOT.parent/'Ours_Stage_Stability_Budget_20261211'
    original=read(prior/'budget_config.json')
    baseline=audit_baseline(*[prior/original['baseline_files'][k] for k in ('task_totals','role_totals','agent_stages')],prior/original['baseline_files']['native_turn_ledger'])
    manifest=read(ROOT/'manifest.json');usage=read(ROOT/'usage_summary.json')
    destination=ROOT/'budget';destination.mkdir(exist_ok=True)
    index=[]
    for arm,config in manifest['arms'].items():
        selected=[r for r in usage['rows'] if r['arm']==arm]
        if not selected:
            continue
        version=dict(code_revision=config['commit'],configuration_id=json.dumps(config['model_overrides'],sort_keys=True),input_cohort_id=manifest['source_inputs']['files_sha256'])
        c=deepcopy(original);c['current_version']=version
        c['scenarios']=[s for s in c['scenarios'] if s['task']=='task_12']
        for k,v in c['baseline_files'].items():c['baseline_files'][k]=str((prior/v).resolve())
        records=[]
        for r in selected:
            record={k:r.get(k) for k in ('role','input_tokens','output_tokens','total_tokens','cached_input_tokens','reasoning_output_tokens','usage_complete','compaction_metering_complete','delivery','job_count')}
            record.update(id=r['details'],task='task_12',all_attempts_included=True,
                run_id=arm+'/'+r['sample']+'/'+r['repeat'],repeat_id=r['repeat'],
                independent_quality_passed=None,
                quality_note='See scoped independent_checks; formal acceptance alone is not sufficient. No whole-role quality certification inferred.')
            known_failure = (arm, r['role']) in {
                ('S0','A1'), ('S0','A2'), ('S1','A1'),
                ('C48','A2'), ('L64','A2'),
                ('S2','A1'), ('S2','A2'), ('S2','A5'),
                ('S4','A5'),
            }
            known_failure |= arm=='S3' and r['role']=='A2'
            known_failure |= arm=='S5' and r['role']=='A2' and r['repeat']=='repeat_2'
            if known_failure:
                record['independent_quality_passed']=False
            records.append(record)
        observations=dict(records=records,compatible_with_evaluated_code=True,observed_version=version)
        result=make_report(c,observations,baseline)
        result['input_files']=[identity(ROOT/'manifest.json'),identity(ROOT/'usage_summary.json')]
        result['latest_user_priority']='2–3x is an optimization target; retain reasoning quality and report the best reliable reduction if unreachable. Role shares and worst-case calls are planning assumptions, not scientific correctness gates.'
        (destination/(arm+'_observations.json')).write_text(json.dumps(observations,indent=2)+'\n')
        (destination/(arm+'_report.json')).write_text(json.dumps(result,indent=2)+'\n')
        for s in result['scenarios']:
            index.append(dict(arm=arm,scenario=s['scenario'],scope=s['scope'],mean=s['mean_projection'],peak=s['observed_max_projection'],qualified=s['qualified_for_full_test']))
    (destination/'index.json').write_text(json.dumps(index,indent=2)+'\n')
    print(json.dumps([dict(arm=r['arm'],scenario=r['scenario'],ratio=r['mean']['ratio_to_aspire'],qualified=r['qualified']) for r in index if r['scope']=='shared_fix_full']))


if __name__=='__main__':
    main()
