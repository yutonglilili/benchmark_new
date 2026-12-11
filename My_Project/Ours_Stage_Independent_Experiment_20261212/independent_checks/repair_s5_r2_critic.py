"""Supplemental CPU repair; preserves the accepted epoch and its formal results."""
from copy import deepcopy
import difflib,hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parents[1]))
from check_a2 import examine
from policies.ours.tool_pool.case_data import load_prepared_case
from policies.ours.tool_pool.sandbox import IsolatedCalls
from policies.ours.runtime import encode

def read(p):return json.loads(Path(p).read_text())
def sha(s):return hashlib.sha256(s.encode()).hexdigest()
def main():
    base=Path('/data-training/lyt/outputs/ours_stage_independent_20261212/S5/task12_o02_p01/repeat_2/chain')
    state=read(read(base/'result_A2.json')['details']['state_file']);original=state['critic_code'];fixed=deepcopy(state)
    old='return 1.0 if reason == "hinge_radius_not_identifiable" else 0.0'
    new='return 1.0 if entry is None and reason == "hinge_radius_not_identifiable" else 0.0'
    assert original.count(old)==1
    fixed['critic_code']=original.replace(old,new)
    out=ROOT.parent/'code_repairs/S5_r2_critic_measurable_null';out.mkdir(parents=True,exist_ok=True)
    (out/'critic.py').write_text(fixed['critic_code']);(out/'repair.patch').write_text(''.join(difflib.unified_diff(original.splitlines(True),fixed['critic_code'].splitlines(True),fromfile=sha(original),tofile=sha(fixed['critic_code']))))
    fixed['epoch_id']='supplemental-code-'+sha(fixed['critic_code'])
    report=examine(fixed,read(ROOT/'S5_r2_A2_probes.json'),out/'independent_results.json',calls_root='/data-training/lyt/outputs/ours_stage_independent_20261212/independent_checks_calls/S5_r2_critic_null_repair')
    # Recheck original examples, using the unchanged expectations. These are
    # implementation examples, not a new official model delivery or formal READY.
    examples=read(Path(state['source_submission'])/'self_test_cases.json')
    (out/'original_self_test_cases.json').write_text(json.dumps(examples,indent=2)+'\n')
    calls=IsolatedCalls(Path('/data-training/lyt/outputs/ours_stage_independent_20261212/independent_checks_calls/S5_r2_critic_examples'),python=sys.executable)
    examples_checked=[]
    for n,example in enumerate(examples,1):
        case=example['case'];request=dict(inputs=case,output=example['output'],references={},parameters=state['critic']['parameters'])
        response=calls.execute('critic',fixed['critic_code'],request);score=response.get('assessment',{}).get('score');expected=example['expected']
        ok=response['status']=='ok' and isinstance(score,(int,float)) and expected.get('score_min',float('-inf'))-1e-6<=score<=expected.get('score_max',float('inf'))+1e-6
        effects=[]
        for checker in state['critic']['effect_checkers']:
            spec=example.get('effects',{}).get(checker['name'])
            if spec is None:continue
            event=dict(checker_id=checker['checker_id'],goal_kind=checker['goal_kind'],public_context=case.get('context',{}),subjects=[dict(inputs=case['inputs'],output=example['output'],subject_role=checker.get('subject_role','output'))],checkpoint=dict(reached=True,event=checker['checkpoint'],operations=[]))
            effect=calls.execute('effect',fixed['critic_code'],dict(inputs=event,references={},parameters=state['critic']['parameters']))
            ok=ok and effect.get('assessment',{}).get('status')==spec['expected']['status'];effects.append(effect)
        examples_checked.append(dict(number=n,passed=bool(ok),response=response,effects=effects,expected=expected))
    input_root=Path(state['source_submission']).parent/'workspace/inputs';bundle=read(input_root/'prepared/p01/bundle.json');plans={r['case_id']:r for r in state['case_plan']};classification=[]
    for entry in bundle['preview']:
        loaded=load_prepared_case('p01',entry['case_ref'],inputs_root=input_root,include_reference_diagnostics=False,make_critic_api=False)
        response=calls.execute('classify',fixed['critic_code'],dict(inputs=encode(vars(loaded.case)),references={},parameters=state['critic']['parameters']))
        expected=plans[entry['case_id']]['evaluation_status'];classification.append(dict(case_id=entry['case_id'],passed=response.get('assessment',{}).get('evaluation_status')==expected,response=response,expected=expected))
    (out/'original_examples_recheck.json').write_text(json.dumps(examples_checked,indent=2)+'\n')
    (out/'classification_recheck.json').write_text(json.dumps(classification,indent=2)+'\n')
    result=dict(original_epoch=state['epoch_id'],original_code_sha256=sha(original),repaired_code_sha256=sha(fixed['critic_code']),independent_passed=sum(r['passed'] for r in report['rows']),independent_count=len(report['rows']),passed=report['passed'] and all(r['passed'] for r in examples_checked+classification),original_examples_passed=sum(r['passed'] for r in examples_checked),original_examples_count=len(examples_checked),classifications_unchanged=sum(r['passed'] for r in classification),classification_count=len(classification),frozen_artifacts_modified=False,model_calls=0,robot_trials=0,limits='Fixes availability enforcement for the existing contract; retains its approximate TCP-displacement/radian radius definition and tolerances. Does not certify exact hinge geometry or repeated A2 reliability. Not a new accepted epoch.')
    (out/'validation.json').write_text(json.dumps(result,indent=2)+'\n');print(result)
if __name__=='__main__':main()
