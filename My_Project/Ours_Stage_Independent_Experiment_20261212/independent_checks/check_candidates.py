"""Check accepted A3 tools on independent positive/boundary geometry fixtures.

Uses the same isolated tool execution, original dependency closure and public-only
inputs. Formal scoring is read separately; expectations never come from a critic.
"""
from pathlib import Path
import argparse, hashlib, json, math, sys
PROJECT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(PROJECT))
from policies.ours.tool_pool.sandbox import IsolatedCalls,FROZEN_READS
from policies.ours.tool_pool.dependency_core import dependency_closure,offline_bindings
from policies.ours.tool_pool.validation import validate_input,validate_output
from policies.ours.tool_pool.storage import identity
from policies.ours.runtime import restore_public

def read(path):return json.loads(Path(path).read_text())
def compare(actual,expected,path=''):
    errors=[]
    if isinstance(expected,dict):
        if not isinstance(actual,dict):return [path+': expected object']
        if path in ('unavailable','unavailable_reasons'):
            needed={k for k,v in expected.items() if v is not None}
            got={k for k,v in actual.items() if v is not None}
            if not needed<=got:errors.append(path+': required unavailability reasons missing')
            for k in needed&got:
                if not isinstance(actual[k],str) or not actual[k].strip():errors.append(path+'.'+k+': named reason missing')
            return errors
        for k,v in expected.items():
            if k in ('detail',):continue
            if k not in actual:errors.append(path+'.'+k+': missing');continue
            if 'uncertainty' in k:
                # Real calibration was not specified; only check null/finite type.
                a=actual[k]
                if v is None and a is not None:errors.append(path+'.'+k+': uncertainty for unmeasured quantity')
                if v is not None and (not isinstance(a,(int,float)) or not math.isfinite(a) or a<0):errors.append(path+'.'+k+': nonnegative finite uncertainty missing')
                continue
            errors.extend(compare(actual[k],v,(path+'.' if path else '')+k))
    elif isinstance(expected,(int,float)) and not isinstance(expected,bool):
        if not isinstance(actual,(int,float)) or isinstance(actual,bool) or not math.isclose(actual,expected,abs_tol=1e-6,rel_tol=1e-6):errors.append(path+': independent numeric value differs')
    elif actual!=expected:errors.append(path+': independent value differs')
    return errors

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run');p.add_argument('--manifest')
    p.add_argument('--calls-root')
    p.add_argument('--probes');p.add_argument('--output',required=True);p.add_argument('--self-check',action='store_true')
    a=p.parse_args();out=Path(a.output)
    if a.self_check:
        calls=IsolatedCalls(out.parent/(out.stem+'_calls'),python=sys.executable)
        code="def run(inputs):\n    return dict(first=inputs['x'],second=inputs['y'])\n"
        raw=calls.execute('tool',code,dict(inputs=dict(x=1,y=2)))
        good=restore_public(raw['output']);assert raw['status']=='ok' and not compare(good,dict(first=1,second=2))
        bad=calls.execute('tool',code.replace("inputs['y']","0"),dict(inputs=dict(x=1,y=2)))
        assert bad['status']=='ok' and compare(restore_public(bad['output']),dict(first=1,second=2))
        out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(dict(correct_tool_decoded_and_passed=True,wrong_second_detected=True,raw_correct_response=raw),indent=2)+'\n')
        print('PASS: decoded correct tool accepted; wrong second value detected');return
    if not all((a.run,a.manifest,a.probes)):p.error('--run, --manifest and --probes required')
    base=Path(a.run);m=read(a.manifest)
    accepted=read(base/'result_A2.json');state=read(accepted['details']['state_file'])
    task=int(base.parents[1].name.split('_')[0].removeprefix('task'))
    public=read(Path(m['source_execution']['path'])/'ours/tasks'/('task_'+str(task))/'task_manifest.json')['public_api']
    api={r['tool_id']:r['name'] for r in public};pool=base/'ours/library/artifacts'
    def implementation(v):
        impl=read(pool/(v+'.json'))['implementation']
        if identity(impl)!=v:raise ValueError('candidate/dependency identity changed: '+v)
        return impl
    bindings=[]
    for file in (base/'ours/tasks'/('task_'+str(task))).glob('outer_*/problems/*/inner_*/candidate_bindings.json'):
        saved=read(file)
        bindings.extend((v,b) for v,b in saved['versions'].items())
    if not bindings:raise ValueError('no accepted A3 candidate bindings')
    probes=[r for r in read(a.probes) if r.get('useful') is True or r.get('expected_status')=='expected_rejection']
    calls=IsolatedCalls(Path(a.calls_root) if a.calls_root else out.parent/(out.stem+'_calls'),python=sys.executable)
    rows=[]
    for v,binding in sorted(bindings,key=lambda r:r[1]):
        impl=implementation(v);deps=impl['public_dependencies']
        closure=dependency_closure(deps,set(api),implementation)
        helpers={'tool_'+k+'.py':n['code'] for k,n in closure.items()}
        for probe in probes:
            inputs=probe['inputs'];context=probe.get('context',{})
            validate_input(inputs,impl['contract']['input_schema'])
            packet=offline_bindings(deps,context,api,lambda k:implementation(k)['public_dependencies'],FROZEN_READS)
            result=calls.execute('tool',impl['code'],dict(inputs=inputs,**packet),helpers)
            errors=[]
            if result['status']!='ok':errors.append('isolated candidate execution: '+result['status'])
            else:
                try:validate_output(result['output'],impl['contract']['output_schema'])
                except ValueError as exc:errors.append('schema: '+str(exc))
                value=restore_public(result['output'])
                if isinstance(value,dict):
                    for key in (value.get('unavailable') or {}):
                        if value.get(key) is not None:errors.append(key+': measured value also claims unavailability')
                if isinstance(value,dict) and 'unavailable_reasons' in probe['output']:
                    # E2 explicitly allows either a map or per-quantity reasons.
                    aliases=dict(commanded_displacement_m='commanded_displacement_reason',achieved_displacement_m='achieved_displacement_reason',displacement_ratio='displacement_ratio_reason',joint_rotation_deg='joint_rotation_reason',joint_rotation_uncertainty_deg='joint_rotation_reason',hinge_radius_m='hinge_radius_reason')
                    reasons=dict(value.get('unavailable_reasons',{}))
                    for key,field in aliases.items():
                        reason=value.get(field) or value.get(key+'_reason')
                        if isinstance(reason,str) and reason.strip():reasons.setdefault(key,reason)
                    for key in reasons:
                        if reasons[key] is not None and value.get(key) is not None:errors.append(key+': measured value also claims unavailability')
                    value=dict(value,unavailable_reasons=reasons)
                errors.extend(compare(value,probe['output']))
                # Some contracts publish closed reason enums with explicit meanings.
                # Those fixtures specify allowed semantic alternatives independently.
                for key,options in probe.get('expected_reason_options',{}).items():
                    actual=(value.get('unavailable_reasons') or {}).get(key) if isinstance(value,dict) else None
                    if actual not in options:errors.append('unavailable_reasons.'+key+': wrong named reason')
            rows.append(dict(version=v,inner=binding[0],order=binding[1],name=probe['name'],basis=probe['basis'],response=result,errors=errors,passed=not errors))
    report=dict(run=str(base),a2_epoch=state['epoch_id'],probes_sha256=hashlib.sha256(Path(a.probes).read_bytes()).hexdigest(),candidate_count=len(bindings),rows=rows,passed=all(r['passed'] for r in rows),limitations=['Synthetic public geometry and boundaries only; no physical task claim.','Uncertainty values are not calibrated by these probes.','Each candidate uses its own frozen contract; scores across contracts are not compared.'])
    out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(dict(candidates=len(bindings),checks=len(rows),passed=sum(r['passed'] for r in rows))))
if __name__=='__main__':main()
