"""Supplement strict per-arm reports with a verified role-equivalent release cost estimate.

Never select the cheapest outcome. Include every observation with identical production
Python, role instructions, assembled source brief, model config, and frozen source cohort.
Global runtime IDs may differ because they hash unused role prompts too. Keep quality,
missing usage and independent-repeat requirements separate from this cost estimate.
"""
from copy import deepcopy
import hashlib,json,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent))
from scripts.ours.experiments.token_budget import audit_baseline,make_report,identity
PROMPTS=dict(A1='problem_discovery',A2='evaluation_prepare',A3='inner_propose',A4='program_compose',A5='pool_maintain')
TARGET='S6'

def read(p):return json.loads(Path(p).read_text())
def sha(b):return hashlib.sha256(b).hexdigest()
def fingerprint(config,check):
    project=Path(config['project_root']);names=subprocess.check_output(['git','ls-files','-z','policies/ours','robolab','scripts/ours/experiments/stagewise_replay.py'],cwd=project).decode().split('\0');py={name:sha((project/name).read_bytes()) for name in names if name.endswith('.py')}
    runtime=sha(json.dumps(py,sort_keys=True).encode());prompt_dir=project/'policies/ours/tool_pool/prompts';roles={}
    for role,basename in PROMPTS.items():
        material={name:sha((prompt_dir/name).read_bytes()) for name in ['common.md',basename+'.md']}
        if role=='A2':material.update({str(p.relative_to(prompt_dir)):sha(p.read_bytes()) for p in (prompt_dir/'a2_guides').glob('*.md')})
        assembly=next(x for x in check['assembly'] if x['role']==role)
        roles[role]=dict(runtime_python_sha256=runtime,role_prompt_sha256=sha(json.dumps(material,sort_keys=True).encode()),source_brief_sha256=assembly['brief_sha256'],model_sha256=sha(json.dumps(check['model'],sort_keys=True).encode()))
    return dict(python_file_count=len(py),python_files=py,roles=roles)

def main():
    m=read(ROOT/'manifest.json');usage=read(ROOT/'usage_summary.json');checks=Path(m['output_root'])/'checks';final=fingerprint(m['arms'][TARGET],read(checks/(TARGET+'.json')));signatures={};matches={}
    for arm,c in m['arms'].items():
        if not (checks/(arm+'.json')).exists():continue
        f=fingerprint(c,read(checks/(arm+'.json')));signatures[arm]={k:v for k,v in f.items() if k!='python_files'};matches[arm]=[role for role in PROMPTS if f['roles'][role]==final['roles'][role]]
    selected=[r for r in usage['rows'] if r['role'] in matches.get(r['arm'],[])]
    prior=ROOT.parent/'Ours_Stage_Stability_Budget_20261211';c=read(prior/'budget_config.json');baseline=audit_baseline(*[prior/c['baseline_files'][k] for k in ('task_totals','role_totals','agent_stages')],prior/c['baseline_files']['native_turn_ledger'])
    version=dict(code_revision=m['arms'][TARGET]['commit'],configuration_id=json.dumps(m['arms'][TARGET]['model_overrides'],sort_keys=True),input_cohort_id=m['source_inputs']['files_sha256']);c['current_version']=version;c['scenarios']=[s for s in c['scenarios'] if s['task']=='task_12']
    for k,v in c['baseline_files'].items():c['baseline_files'][k]=str((prior/v).resolve())
    records=[]
    for r in selected:
        d=read(ROOT/r['details']);project=Path(m['arms'][TARGET]['project_root']);expected=(project/'policies/ours/tool_pool/prompts/common.md').read_text()+'\n'+(project/f'policies/ours/tool_pool/prompts/{PROMPTS[r["role"]]}.md').read_text();actual=Path(d['stage'])/'system_prompt.txt'
        if not actual.exists() or actual.read_text()!=expected:raise ValueError('issued system prompt is not release-equivalent: '+r['details'])
        record={k:r.get(k) for k in ('role','input_tokens','output_tokens','total_tokens','cached_input_tokens','reasoning_output_tokens','usage_complete','compaction_metering_complete','delivery','job_count')}
        record.update(id=r['details'],task='task_12',all_attempts_included=True,run_id=r['arm']+'/'+r['sample']+'/'+r['repeat'],repeat_id=r['arm']+'/'+r['repeat'],independent_quality_passed=None,source_arm=r['arm'],quality_note='Only scoped independent checks exist; this equivalence witness is a cost reuse proof, not a quality waiver.')
        if r['arm']=='S5' and r['role']=='A2' and r['repeat']=='repeat_2':
            record['independent_quality_passed']=False
            record['quality_note']='Frozen critic passed null for a measurable required hinge radius; the separate CPU repair does not amend this model delivery.'
        records.append(record)
    obs=dict(records=records,compatible_with_evaluated_code=True,observed_version=version);result=make_report(c,obs,baseline)
    result['evaluated_release_scope']='Archived S6 only. Subsequent A2/A3 prompt corrections have no model replay and cannot inherit this cost or quality estimate.'
    witness=dict(target_arm=TARGET,target_commit=version['code_revision'],source_cohort=m['source_inputs'],matching_roles=matches,arm_signatures=signatures,release_python_sources=final['python_files'],selection='All observed matching stages, never the minimum-cost run. Includes every failed/repair/compaction token in each selected stage.',scope='Runtime Python is byte-identical; role/common prompts and A2 guides, assembled frozen-input briefs and model configuration match. Actual issued system prompt bytes are also checked. Other-role prompt hashes can change global runtime IDs without changing these role inputs.',limits='Same Task12 historical cohort only; A3 consumes each same-repeat newly accepted A2 contract. Exact scientific outputs vary by run and are independently judged. Missing usage, limited quality checks and insufficient repetitions still prevent release qualification.')
    out=ROOT/'budget';out.mkdir(exist_ok=True)
    for name,value in [('release_equivalence',witness),('release_equivalent_observations',obs),('release_equivalent_report',result)]:
        (out/(name+'.json')).write_text(json.dumps(value,indent=2)+'\n')
    print('matching roles',matches)
    for s in result['scenarios']:
        if s['scope']=='shared_fix_full':print(s['scenario'],s['mean_projection']['ratio_to_aspire'],s['qualified_for_full_test'])
if __name__=='__main__':main()
