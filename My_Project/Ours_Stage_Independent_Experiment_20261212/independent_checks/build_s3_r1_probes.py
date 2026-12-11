"""Independent normal/error/boundary fixtures adapted to S3 repeat 1's frozen I/O."""
from copy import deepcopy
from pathlib import Path
import json
ROOT=Path(__file__).resolve().parent

def main():
    base=Path('/data-training/lyt/outputs/ours_stage_independent_20261212/S3/task12_o02_p01/repeat_1/chain')
    result=json.loads((base/'result_A2.json').read_text());assert result['status']=='complete'
    state=json.loads(Path(result['details']['state_file']).read_text());fields=state['target']['output_schema']['normal']['properties']
    rows=[]
    def add(row):
        row['effects']={c['name']:('pass' if row['useful'] else 'fail') for c in state['critic']['effect_checkers'] if c['goal_kind']=='output_quality'};rows.append(row)
    for src in json.loads((ROOT/'S0_r1_A2_probes.json').read_text()):
        row=deepcopy(src);row['output']={k:v for k,v in row['output'].items() if k in fields};row['output']['not_decided_reason']=None;row['output']['hinge_radius_m']=None
        row['output']['unavailable']={k:v for k,v in row['output']['unavailable'].items() if 'uncertainty' not in k};row['output']['unavailable']['hinge_radius_m']='hinge_not_identifiable'
        add(row)
    normal=next(r for r in rows if r['name']=='correct_one_pad_distance');rotation=next(r for r in rows if r['name']=='correct_rotation')
    bad=deepcopy(rotation);bad.update(name='wrong_rotation_sign',useful=False,basis='Ordered identity -> +90 degrees about world +Z cannot be reported as -90.');bad['output']['joint_rotation_deg']=-90;add(bad)
    bad=deepcopy(normal);bad.update(name='missing_hinge_reason',useful=False,basis='Frozen A1 explicitly requires a named unavailability for unmeasured hinge radius.');bad['output']['unavailable'].pop('hinge_radius_m');add(bad)
    bad=deepcopy(normal);bad.update(name='missing_achieved_reason',useful=False,basis='Unknown achieved travel must be distinguished from measured zero by its named reason.');bad['output']['unavailable'].pop('achieved_displacement_m');add(bad)
    no=deepcopy(normal);no.update(name='no_command',useful=True,basis='No command is a named refusal under S3 normal-output schema.');no['inputs']['motion_command']=None;no['output'].update(engagement='insufficient_evidence',not_decided_reason='no_motion_commanded',commanded_displacement_m=None,commanded_displacement_uncertainty_m=None);no['output']['unavailable']['commanded_displacement_m']='no_command';add(no)
    no=deepcopy(normal);no.update(name='out_of_range_aperture',useful=True,basis='Schema-legal aperture 0.2 rad outside the mechanical domain must yield contradictory_evidence without crashing.');no['inputs']['aperture_end_rad']=[.2,.044];no['output'].update(engagement='insufficient_evidence',not_decided_reason='contradictory_evidence',aperture_change_rad={'left':.156,'right':0.});add(no)
    p=ROOT/'S3_r1_A2_probes.json';p.write_text(json.dumps(rows,indent=2)+'\n');print(len(rows))
if __name__=='__main__':main()
