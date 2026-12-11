"""Unit conversion and missing-command reason repair in a new artifact; never changes frozen A3 candidates.

Validates against independent fixtures and the original 48-case critic. This is a
CPU-only supplemental repair, not an A3 model rerun or an amended formal READY.
"""
from copy import deepcopy
from collections import defaultdict
from fractions import Fraction
import difflib,hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT.parents[1]))
from check_candidates import compare
from policies.ours.tool_pool.sandbox import IsolatedCalls
from policies.ours.tool_pool.case_data import load_prepared_case
from policies.ours.tool_pool.ours_critic_api import public_case
from policies.ours.tool_pool.validation import validate_input,validate_output
from policies.ours.tool_pool.storage import identity
from policies.ours.runtime import restore_public, encode

def read(p):return json.loads(Path(p).read_text())
def main():
    base=Path('/data-training/lyt/outputs/ours_stage_independent_20261212/S5/task12_o02_p01/repeat_1/chain');state=read(read(base/'result_A2.json')['details']['state_file']);bindings=read(base/'ours/tasks/task_12/outer_02/problems/p01/inner_01/candidate_bindings.json')['versions'];old=next(v for v,b in bindings.items() if b[1]==1);original=read(base/'ours/library/artifacts'/f'{old}.json')['implementation'];assert identity(original)==old and not original['public_dependencies'];impl=deepcopy(original)
    line='delta = _signed_degrees(_yaw_radians(end_quat) - _yaw_radians(start_quat))'
    replacement='delta = _signed_degrees(math.degrees(_yaw_radians(end_quat) - _yaw_radians(start_quat)))'
    assert impl['code'].count(line)==1;impl['code']=impl['code'].replace(line,replacement)
    anchor='def measure_commanded(tcp_reference, command):\n    \"\"\"(value m, uncertainty m, reason).\"\"\"\n'
    assert impl['code'].count(anchor)==1
    impl['code']=impl['code'].replace(anchor,anchor+'    if not isinstance(command, dict):\n        return None, None, \"no_motion_command\"\n')
    new=identity(impl)
    out=ROOT.parent/'code_repairs/S5_r1_candidate_02_units_and_reason';out.mkdir(parents=True,exist_ok=True)
    (out/'implementation.json').write_text(json.dumps(impl,indent=2)+'\n');(out/'tool.py').write_text(impl['code']);(out/'repair.patch').write_text(''.join(difflib.unified_diff(original['code'].splitlines(True),impl['code'].splitlines(True),fromfile=old,tofile=new)))
    calls=IsolatedCalls(Path('/data-training/lyt/outputs/ours_stage_independent_20261212/independent_checks_calls/S5_r1_candidate02_units_and_reason_repair'),python=sys.executable)
    rows=[]
    probes=read(ROOT/'S5_r1_A3_probes.json')
    missing=deepcopy(next(p for p in probes if p['name']=='no_command'))
    missing['name']='no_command_or_tcp_reference';missing['inputs']['tcp_reference']=None
    missing['output']['unavailable_reasons']['achieved_displacement']='no_second_tcp_sample'
    missing['expected_reason_options']['achieved_displacement']=['no_tcp_reference','no_second_tcp_sample']
    probes.append(missing)
    (out/'independent_probes.json').write_text(json.dumps(probes,indent=2)+'\n')
    for p in probes:
        if p.get('useful') is not True:continue
        raw=calls.execute('tool',impl['code'],dict(inputs=p['inputs']));errors=[]
        if raw['status']!='ok':errors.append(raw.get('error','tool error'))
        else:
            validate_output(raw['output'],impl['contract']['output_schema']);value=restore_public(raw['output']);errors=compare(value,p['output'])
            for key,options in p.get('expected_reason_options',{}).items():
                if value['unavailable_reasons'].get(key) not in options:errors.append('wrong reason: '+key)
        rows.append(dict(name=p['name'],passed=not errors,errors=errors,response=raw))
    inputs_root=Path(state['source_submission']).parent/'workspace/inputs';bundle=read(inputs_root/'prepared/p01/bundle.json');formal=[];scores=defaultdict(list)
    for entry in bundle['preview']:
        loaded=load_prepared_case('p01',entry['case_ref'],inputs_root=inputs_root,include_reference_diagnostics=False,make_critic_api=False);case=vars(loaded.case);validate_input(case['inputs'],impl['contract']['input_schema']);raw=calls.execute('tool',impl['code'],dict(inputs=case['inputs']));assert raw['status']=='ok',raw;validate_output(raw['output'],impl['contract']['output_schema']);result=calls.execute('critic',state['critic_code'],dict(inputs=encode(public_case(case)),output=raw['output'],references={},parameters=state['critic']['parameters']));score=result.get('assessment',{}).get('score');ok=result['status']=='ok' and isinstance(score,(int,float)) and score>=state['critic']['scoring']['ready_threshold'];formal.append(dict(case_ref=entry['case_ref'],case_id=entry['case_id'],seed=entry['seed'],score=score,passed=ok,response=result));
        if score is not None:scores[str(entry['seed'])].append(Fraction(str(score)))
    assert {r['case_id'] for r in formal}==set(state['case_ids'])
    average=sum(sum(x)/len(x) for x in scores.values())/len(scores)
    report=dict(original_version=old,repaired_version=new,a2_epoch=state['epoch_id'],original_code_sha256=hashlib.sha256(original['code'].encode()).hexdigest(),repaired_code_sha256=hashlib.sha256(impl['code'].encode()).hexdigest(),frozen_artifacts_modified=False,model_calls=0,robot_trials=0,independent=rows,recorded_case_recheck=formal,seed_balanced_score_exact=str(average),passed=all(r['passed'] for r in rows+formal),limits='Supplemental deterministic repair only. Does not amend the original A3 delivery, ranking or usage, establish repeated agent reliability, or prove robot success.')
    (out/'validation.json').write_text(json.dumps(report,indent=2)+'\n');print(dict(new_version=new,independent_passed=sum(r['passed'] for r in rows),independent_count=len(rows),recorded_cases=len(formal),passed=report['passed']))
if __name__=='__main__':main()
