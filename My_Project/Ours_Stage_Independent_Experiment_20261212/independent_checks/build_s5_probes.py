"""Independent fixed geometry and required-reason counterexamples for S5's accepted contract."""
from copy import deepcopy
import json,math
from pathlib import Path
ROOT=Path(__file__).resolve().parent

def output(inputs,grade='one_pad_only',reason=None):
    # Fixture arithmetic uses known 90-degree poses, explicit distances and public ordering.
    cmd,ref,end=inputs['motion_command'],inputs['tcp_reference'],inputs['tcp_end']
    commanded=math.dist(cmd['target_position_world'],ref['position_world']) if cmd and ref and ref['gap_public_calls']>=cmd['gap_public_calls'] else None
    achieved=math.dist(end['position_world'],ref['position_world']) if ref and end and end['gap_public_calls']<ref['gap_public_calls'] else None
    ratio=achieved/commanded if achieved is not None and commanded is not None and commanded>0 else None
    first,last=inputs['part_start'],inputs['part_end'];rotation=90. if first and last and last['gap_public_calls']<first['gap_public_calls'] else None
    radius=math.dist(first['center_world'],last['center_world'])/math.sqrt(2) if rotation is not None else None
    why=dict(commanded_displacement=None if commanded is not None else 'no_motion_command' if cmd is None else 'no_tcp_reference' if ref is None else 'reference_after_command',achieved_displacement=None if achieved is not None else 'no_tcp_reference' if ref is None else 'no_second_tcp_sample' if end is None else 'unordered_tcp_samples',displacement_ratio=None if ratio is not None else 'commanded_unavailable' if commanded is None else 'achieved_unavailable' if achieved is None else 'commanded_zero',joint_rotation=None if rotation is not None else 'part_not_observable' if first is None or last is None else 'part_not_ordered',hinge_radius=None if radius is not None else 'rotation_not_measured')
    return dict(engagement=grade,not_decided_reason=reason,aperture_change_rad=dict(zip(['left','right'],[b-a for a,b in zip(inputs['aperture_start_rad'],inputs['aperture_end_rad'])])),commanded_displacement_m=commanded,commanded_displacement_uncertainty_m=.001 if commanded is not None else None,achieved_displacement_m=achieved,achieved_displacement_uncertainty_m=.001 if achieved is not None else None,displacement_ratio=ratio,displacement_ratio_uncertainty=.01 if ratio is not None else None,joint_rotation_deg=rotation,joint_rotation_uncertainty_deg=1. if rotation is not None else None,hinge_radius_m=radius,hinge_radius_uncertainty_m=.01 if radius is not None else None,unavailable_reasons=why)

def main():
    base=Path('/data-training/lyt/outputs/ours_stage_independent_20261212/S5/task12_o02_p01/repeat_1/chain');r=json.loads((base/'result_A2.json').read_text());assert r['status']=='complete';s=json.loads(Path(r['details']['state_file']).read_text());rows=[]
    def add(name,i,o,useful,basis):
        reason_options={key:[value] for key,value in o['unavailable_reasons'].items()}
        if o['commanded_displacement_m'] is None and o['achieved_displacement_m'] is None:
            reason_options['displacement_ratio']=['commanded_unavailable','achieved_unavailable']
        rows.append(dict(name=name,inputs=deepcopy(i),output=deepcopy(o),useful=useful,basis=basis,expected_reason_options=reason_options,effects={c['name']:'pass' if useful else 'fail' for c in s['critic']['effect_checkers'] if c['goal_kind']=='output_quality'}))
    for source in json.loads((ROOT/'S0_r1_A2_probes.json').read_text()):
        i=source['inputs'];o=output(i,source['output']['engagement']);
        # Retain independently defined deliberate wrong answers from the original geometry set.
        for key in ['aperture_change_rad','commanded_displacement_m','achieved_displacement_m','displacement_ratio','joint_rotation_deg']:o[key]=source['output'][key]
        for qty,sigma,key in [('commanded_displacement_m','commanded_displacement_uncertainty_m','commanded_displacement'),('achieved_displacement_m','achieved_displacement_uncertainty_m','achieved_displacement'),('displacement_ratio','displacement_ratio_uncertainty','displacement_ratio')]:
            if o[qty] is not None:o[sigma]=.001;o['unavailable_reasons'][key]=None
        add(source['name'],i,o,source['useful'],source['basis'])
    normal=rows[0];rot=next(r for r in rows if r['name']=='correct_rotation')
    o=deepcopy(rot['output']);o['joint_rotation_deg']=-90.;add('wrong_rotation_sign',rot['inputs'],o,False,'The fixed public geometry is +90 degrees about world +Z.')
    for field in ['hinge_radius','achieved_displacement']:
        o=deepcopy(normal['output']);o['unavailable_reasons'][field]=None;add('missing_'+field+'_reason',normal['inputs'],o,False,'A null required quantity must have its own named reason; other correct quantities cannot compensate.')
    i=deepcopy(normal['inputs']);i['motion_command']=None;add('no_command',i,output(i,'insufficient_evidence','no_motion_commanded'),True,'No recorded command cannot be attributed to this window.')
    i=deepcopy(normal['inputs']);i['aperture_end_rad']=[.2,.044];add('out_of_range',i,output(i,'insufficient_evidence','aperture_out_of_range'),True,'A finite 0.2 rad aperture is outside the declared sane range; evaluate and output_quality must execute the refusal branch.')
    i=deepcopy(normal['inputs']);i['aperture_start_gap']=0;i['motion_command']['gap_public_calls']=0;add('zero_interval',i,output(i,'insufficient_evidence','contradictory_evidence'),True,'Start and end are the same public call, so no measurement interval exists.')
    i=deepcopy(normal['inputs']);i['aperture_end_rad']=[.044,.044];add('no_closure_under_command',i,output(i,'insufficient_evidence','no_closure_commanded'),True,'Both pads remain at the open limit under a recorded command.')
    i=deepcopy(normal['inputs']);i['aperture_start_rad']=[.02,.02];i['aperture_end_rad']=[.044,.02];add('one_pad_lost_contact',i,output(i,'slipping'),True,'A previously deflected pad returns to the open limit during the interval.')
    i=deepcopy(rot['inputs']);i['part_start']['center_world']=[1,0,0];i['part_end']['center_world']=[0,1,0];o=output(i,rot['output']['engagement']);add('unit_hinge_radius',i,o,True,'Quarter circle: centre chord sqrt(2) m and +90 degree orientation change imply radius 1 m.')
    bad=deepcopy(o);bad['hinge_radius_m']=10.;add('wrong_hinge_radius',i,bad,False,'Same unit-radius quarter circle cannot have radius 10 m.')
    i=deepcopy(rot['inputs']);i['part_start']['gap_public_calls']=1;i['part_end']['gap_public_calls']=4;add('unordered_parts',i,output(i,rot['output']['engagement']),True,'Reversed public ordering cannot measure a start-to-end rotation; report a named reason.')
    a2_rows=[{k:v for k,v in row.items() if k!='expected_reason_options'} for row in rows]
    (ROOT/'S5_r1_A2_probes.json').write_text(json.dumps(a2_rows,indent=2)+'\n')
    (ROOT/'S5_r1_A3_probes.json').write_text(json.dumps(rows,indent=2)+'\n');print(len(rows))
if __name__=='__main__':main()
