"""Adapt independently defined geometry to each accepted context-arm I/O."""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parent


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--arm',choices=['C48','L64'],required=True)
    args=parser.parse_args();arm=args.arm
    base=Path('/data-training/lyt/outputs/ours_stage_independent_20261212')/arm/'task12_o02_p01/repeat_1/chain'
    result=json.loads((base/'result_A2.json').read_text())
    if result['status']!='complete':raise ValueError('accepted frozen A2 required')
    state=json.loads(Path(result['details']['state_file']).read_text())
    target=state['target'];fields=target['output_schema']['normal']['properties']
    original=json.loads((ROOT/'S0_r1_A2_probes.json').read_text())
    skipped=[];rows=[]
    for source in original:
        row=deepcopy(source)
        if arm=='C48' and row['name'] in ('correct_achieved_ratio','wrong_achieved_ratio','wrong_ratio_only','measured_zero_travel'):
            skipped.append(dict(name=row['name'],reason='C48 input contract has no tcp_end. Measured-travel capability cannot be tested through this I/O.'))
            continue
        if arm=='C48':row['inputs'].pop('tcp_end',None)
        value={k:v for k,v in row['output'].items() if k in fields}
        value['not_decided_reason']=None
        if arm=='C48':value['displacement_ratio_uncertainty']=0. if value['displacement_ratio'] is not None else None
        if arm=='L64':value['aperture_uncertainty_rad']=0.
        row['output']=value
        row['effects']={c['name']:('pass' if row['useful'] else 'fail') for c in state['critic']['effect_checkers'] if c['goal_kind']=='output_quality'}
        rows.append(row)
    name=arm+'_r1_A2_probes.json'
    (ROOT/name).write_text(json.dumps(rows,indent=2)+'\n')
    report=dict(arm=arm,epoch=state['epoch_id'],probes=name,sha256=hashlib.sha256((ROOT/name).read_bytes()).hexdigest(),
        skipped=skipped,signed_rotation='Not asserted: C48 explicitly permits both sign conventions; L64 refers to a reported hinge side absent from the I/O. Numeric magnitude checks remain independent.',
        expected_source='Euclidean public pose distances, per-pad differences, known 90-degree geometry and public mechanical limits. Expected scores are not copied from the critic.',
        limits='Changing A2 contracts restrict comparable capability coverage; probe pass alone is not equality of contracts.')
    (ROOT/(arm+'_r1_probe_scope.json')).write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(dict(arm=arm,probes=len(rows),skipped=len(skipped))))


if __name__=='__main__':main()
