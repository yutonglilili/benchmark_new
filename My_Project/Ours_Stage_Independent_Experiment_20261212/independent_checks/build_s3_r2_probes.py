"""Adapt public geometry to S3 repeat 2; report capabilities absent from its final I/O."""
from copy import deepcopy
from pathlib import Path
import json
ROOT=Path(__file__).resolve().parent

def main():
    base=Path('/data-training/lyt/outputs/ours_stage_independent_20261212/S3/task12_o02_p01/repeat_2/chain');r=json.loads((base/'result_A2.json').read_text());assert r['status']=='complete';s=json.loads(Path(r['details']['state_file']).read_text());t=s['target'];fields=t['output_schema']['normal']['properties'];allowed_reasons=fields['unavailable']['properties']
    rows=[];skipped=[]
    def add(row):
        row['effects']={c['name']:('pass' if row['useful'] else 'fail') for c in s['critic']['effect_checkers'] if c['goal_kind']=='output_quality'};rows.append(row)
    for source in json.loads((ROOT/'S0_r1_A2_probes.json').read_text()):
        if source['name'] in ['correct_achieved_ratio','wrong_achieved_ratio','wrong_ratio_only','measured_zero_travel']:
            skipped.append(source['name']);continue
        row=deepcopy(source);row['inputs'].pop('tcp_end');row['output']={k:v for k,v in row['output'].items() if k in fields};row['output']['not_decided_reason']=None;row['output']['unavailable']={k:v for k,v in row['output']['unavailable'].items() if k in allowed_reasons};add(row)
    normal=next(r for r in rows if r['name']=='correct_one_pad_distance');rotation=next(r for r in rows if r['name']=='correct_rotation')
    bad=deepcopy(rotation);bad.update(name='wrong_rotation_sign',useful=False,basis='Ordered identity -> +90 degrees world-Z is positive under the final contract.');bad['output']['joint_rotation_deg']=-90.;add(bad)
    bad=deepcopy(normal);bad.update(name='missing_achieved_reason',useful=False,basis='Unknown achieved travel requires its own named reason.');bad['output']['unavailable'].pop('achieved_displacement_m');add(bad)
    no=deepcopy(normal);no.update(name='no_command',useful=True,basis='Both pads remain open with no recorded command: no commanded closure can be attributed.');no['inputs']['motion_command']=None;no['inputs']['aperture_end_rad']=[.044,.044];no['output'].update(engagement='insufficient_evidence',not_decided_reason='no_command_in_window',commanded_displacement_m=None,aperture_change_rad=dict(left=0.,right=0.));no['output']['unavailable']['commanded_displacement_m']='command_missing';add(no)
    no=deepcopy(normal);no.update(name='out_of_range_aperture',basis='Finite 0.2 rad aperture is outside the physical range. Check exception-free execution only; the contract does not settle meaningful numeric measurements after contradictory sensor data.');no.pop('useful',None);no['inputs']['aperture_end_rad']=[.2,.044];no['output'].update(engagement='insufficient_evidence',not_decided_reason='contradictory_aperture',aperture_change_rad=dict(left=.156,right=0.));no['effects']={};rows.append(no)
    (ROOT/'S3_r2_A2_probes.json').write_text(json.dumps(rows,indent=2)+'\n')
    (ROOT/'S3_r2_probe_scope.json').write_text(json.dumps(dict(skipped=skipped,reason='Final input has no post-command TCP sample; measured travel and ratio cannot be tested.',requirement_gap='Final output and additionalProperties=false unavailable map omit the explicitly requested hinge-radius reason.',epoch=s['epoch_id']),indent=2)+'\n');print(len(rows))
if __name__=='__main__':main()
