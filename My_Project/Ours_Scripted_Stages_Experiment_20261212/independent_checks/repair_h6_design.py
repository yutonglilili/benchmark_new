"""Explicit new design copy: reasons, contact boundary and hinge identifiability.

No old accepted epoch, frozen worktree or historical score is changed.
"""
from pathlib import Path
import copy,json,hashlib,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from check_a2 import examine
from policies.ours.tool_pool.scripted_stage import compile_expected_critic
ROOT=Path(__file__).resolve().parent
base=Path('/data-training/lyt/outputs/ours_scripted_stages_20261212/H6/task12_o02_p01/repeat_2/chain')
old=json.loads(Path(json.loads((base/'result_A2.json').read_text())['details']['state_file']).read_text());new=copy.deepcopy(old)
code=old['critic_code'].split('# Host-generated deterministic comparison;')[0]
assert "all(s > CLOSED for s in start)" in code
code=code.replace("all(s > CLOSED for s in start)","all(CLOSED < s < OPEN for s in start)")
start=code.index('                chord = math.hypot(');end=code.index('    if start is None',start)
code=code[:start]+code[end:]
reasons={
 'aperture_change_rad':[None,'aperture_unavailable','contradictory_evidence'],
 'commanded_displacement_m':[None,'no_tcp_reference','no_motion_command','invalid_or_unordered_reference'],
 'achieved_displacement_m':[None,'no_tcp_reference','single_tcp_sample','invalid_or_unordered_tcp_pair'],
 'displacement_ratio':[None,'commanded_displacement_unavailable','achieved_displacement_unavailable','zero_commanded_displacement'],
 'joint_rotation_deg':[None,'single_part_observation','invalid_or_unordered_part_pair'],
 'hinge_radius_m':[None,'part_center_not_tracked_point'],
}
addition='''    reasons = {}
    reasons['aperture_change_rad'] = None if out['aperture_change_rad']['left'] is not None else out['not_decided_reason']
    reasons['commanded_displacement_m'] = None if commanded is not None else ('no_tcp_reference' if inputs.get('tcp_reference') is None else 'no_motion_command' if inputs.get('motion_command') is None else 'invalid_or_unordered_reference')
    reasons['achieved_displacement_m'] = None if achieved is not None else ('no_tcp_reference' if inputs.get('tcp_reference') is None else 'single_tcp_sample' if inputs.get('tcp_end') is None else 'invalid_or_unordered_tcp_pair')
    reasons['displacement_ratio'] = None if out['displacement_ratio'] is not None else ('commanded_displacement_unavailable' if commanded is None else 'achieved_displacement_unavailable' if achieved is None else 'zero_commanded_displacement')
    reasons['joint_rotation_deg'] = None if out['joint_rotation_deg'] is not None else ('single_part_observation' if inputs.get('part_start') is None or inputs.get('part_end') is None else 'invalid_or_unordered_part_pair')
    reasons['hinge_radius_m'] = 'part_center_not_tracked_point'
    out['unavailable_reason'] = reasons
'''
assert 'def expected_output' in code
before,after=code.rsplit('    return out\n',1)
code=before+addition+'    return out\n'+after
schema=new['target']['output_schema']['normal']
schema['properties']['unavailable_reason']=dict(type='object',required=list(reasons),additionalProperties=False,properties={k:dict(enum=v) for k,v in reasons.items()})
schema['required'].append('unavailable_reason')
d=new['target']['output_description']
d=d.replace('if both start pads > CLOSED_LIMIT_RAD','if both start pads satisfy CLOSED_LIMIT_RAD < start < OPEN_LIMIT_RAD')
a=d.index('hinge_radius_m is the effective');d=d[:a]+'''hinge_radius_m and hinge_radius_uncertainty_m are null: the visible OBB centre is not a tracked material point, so this input cannot identify the physical hinge radius. No chord or angle gate establishes rigid point correspondence. unavailable_reason is required and keyed by aperture_change_rad, commanded_displacement_m, achieved_displacement_m, displacement_ratio, joint_rotation_deg and hinge_radius_m. A measured quantity has null reason and the stated uncertainty; unavailable quantity and its uncertainty are null with the specific schema reason. Aperture invalidity uses aperture_unavailable or contradictory_evidence. Command reasons: no_tcp_reference, no_motion_command, invalid_or_unordered_reference, in that priority. Achieved reasons: no_tcp_reference, single_tcp_sample, invalid_or_unordered_tcp_pair. Ratio reasons: commanded_displacement_unavailable, achieved_displacement_unavailable, zero_commanded_displacement. Rotation reasons: single_part_observation or invalid_or_unordered_part_pair. Hinge reason is always part_center_not_tracked_point under this interface. These are separate from engagement.not_decided_reason.'''
new['target']['output_description']=d
new['target']['output_handling']['normal']+=' Hinge-radius fields stay unavailable under this observation model; do not treat an OBB-centre statistic as measured physical geometry. Read unavailable_reason for each quantity.'
new['critic']['scoring']['description']='Binary complete independent-output agreement with the original numeric tolerances. Required measured values, uncertainties and per-quantity reasons all matter. Initial open/closed-empty limits are unloaded. Physical hinge radius is not identified by visible OBB centres and stays null with part_center_not_tracked_point. Other public rules and units are retained.'
comparison=copy.deepcopy(old['critic']['parameters']['host_comparison'])
new['critic_code']=compile_expected_critic(dict(target=new['target'],critic=new['critic'],expected_code=code,comparison=comparison))
new['epoch_id']='manual-design-copy:'+hashlib.sha256(new['critic_code'].encode()).hexdigest()
rows=copy.deepcopy(json.loads((ROOT/'H6_r2_probes.json').read_text()))
for r in rows:
 o=r['output'];x=r['inputs'];name=r['name']
 why={k:None for k in reasons};why['hinge_radius_m']='part_center_not_tracked_point'
 if x['part_start'] is None or x['part_end'] is None:why['joint_rotation_deg']='single_part_observation'
 if x.get('tcp_end') is None:why.update(achieved_displacement_m='single_tcp_sample',displacement_ratio='achieved_displacement_unavailable')
 o['unavailable_reason']=why
 # Independent corrected design has no tracked-point evidence, even on a
 # numerically circular pair of OBB-centre detections.
 o['hinge_radius_m']=None;o['hinge_radius_uncertainty_m']=None
 if name.startswith('wrong_hinge_radius_uncertainty_m'):o['hinge_radius_uncertainty_m']=0.
 elif name.startswith('wrong_hinge_radius_m'):o['hinge_radius_m']=0.
 if 'arc' in name or 'quaternion' in name:r['basis']+=' Corrected design: yaw is observable, physical radius remains unidentified without point correspondence.'
for quantity,wrong in [('commanded_displacement_m','no_motion_command'),('joint_rotation_deg',None),('hinge_radius_m',None)]:
 r=copy.deepcopy(rows[0]);r['name']='wrong_reason_'+quantity;r['output']['unavailable_reason'][quantity]=wrong;r['useful']=False
 r['effects']={k:'fail' for k in r['effects']};r['basis']='Specific reason must agree with independently observable presence/absence.';rows.append(r)
r=copy.deepcopy(rows[0]);r['name']='zero_commanded_denominator';r['inputs']['motion_command']['target_position_world']=[0,0,0]
r['output'].update(commanded_displacement_m=0.,displacement_ratio=None,displacement_ratio_uncertainty=None)
r['output']['unavailable_reason']['displacement_ratio']='zero_commanded_displacement'
r['basis']='A measured zero command has positive pose uncertainty; division by zero is unavailable with a specific reason.';rows.append(r)
out=ROOT/'repairs/H6_r2';out.mkdir(parents=True,exist_ok=True)
for name,value in [('target.json',new['target']),('critic.json',new['critic']),('probes.json',rows)]:
 (out/name).write_text(json.dumps(value,indent=2)+'\n')
(out/'critic.py').write_text(new['critic_code'])
result=examine(new,rows,out/'independent_check.json',calls_root='/data-training/lyt/outputs/ours_scripted_stages_20261212/probes/H6_r2_corrected')
(out/'provenance.json').write_text(json.dumps(dict(original_epoch=old['epoch_id'],original_modified=False,
 kind='manual design correction, NOT an accepted epoch or autonomous model success',
 comparison_unchanged=new['critic']['parameters']['host_comparison']==comparison,
 corrected=['per-quantity reasons in schema and expected output','initially open state is not prior loaded contact','physical hinge identifiability'],
 original_180_degree_defect='Original declared effective statistic excludes pi in code but includes it in prose; physical-radius claim removed instead of preserving an unjustified surrogate.',
 independent_checks=dict(passed=sum(r['passed'] for r in result['rows']),count=len(result['rows']))),indent=2)+'\n')
print(sum(r['passed'] for r in result['rows']),len(result['rows']),flush=True)
