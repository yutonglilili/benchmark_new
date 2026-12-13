"""Repair a generated uncertainty derivative in a labelled copy, preserving tolerances."""
from pathlib import Path
import copy,json,hashlib,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from check_a2 import examine
ROOT=Path(__file__).resolve().parent
base=Path('/data-training/lyt/outputs/ours_scripted_stages_20261212/H5/task12_o02_p01/repeat_2/chain');r=json.loads((base/'result_A2.json').read_text());old=json.loads(Path(r['details']['state_file']).read_text());new=copy.deepcopy(old)
text="""        hinge = achieved / chord
        hinge_sigma = math.hypot(achieved_sigma / chord,
                                 abs(achieved) * abs(math.cos(half))
                                 / (2.0 * math.sin(half) ** 2) * math.radians(rotation_sigma))"""
assert text in new['critic_code'];new['critic_code']=new['critic_code'].replace(text,"""        from critic_math import chord_radius
        hinge, hinge_sigma = chord_radius(achieved, math.radians(rotation),
                                          achieved_sigma, math.radians(rotation_sigma))""")
new['target']['output_description']+=' Public numerical constants: CLOSED_LIMIT_RAD=0.0015, OPEN_LIMIT_RAD=0.0435, aperture range [-1e-6,0.05] rad, POSE_SIGMA_M=0.0015, single-view ROTATION_SIGMA_DEG=1.5, minimum absolute rotation 2 deg, opening tolerance 0.005 rad. Rigid hand-arc uncertainty uses dr/dtheta = -chord*cos(theta/2)/(4*sin(theta/2)^2), theta in radians; this is conditional on a rigid circular hand-arc hypothesis, not proof of the actual joint hinge.'
new['epoch_id']='manual-design-copy:'+hashlib.sha256(new['critic_code'].encode()).hexdigest();out=ROOT/'repairs/H5_r2';out.mkdir(parents=True,exist_ok=True)
(out/'critic.py').write_text(new['critic_code']);(out/'target.json').write_text(json.dumps(new['target'],indent=2)+'\n');(out/'critic.json').write_text(json.dumps(new['critic'],indent=2)+'\n')
result=examine(new,json.loads((ROOT/'H5_r2_probes.json').read_text()),out/'independent_check.json',calls_root='/data-training/lyt/outputs/ours_scripted_stages_20261212/probes/H5_r2_corrected')
(out/'provenance.json').write_text(json.dumps(dict(original_epoch=old['epoch_id'],original_modified=False,kind='manual mathematical correction and public constant clarification; not an accepted epoch or new model result',comparison_unchanged=new['critic']['parameters']==old['critic']['parameters'],critic_sha256=hashlib.sha256(new['critic_code'].encode()).hexdigest(),shared_helper='policies/ours/tool_pool/critic_math.py:chord_radius'),indent=2)+'\n')
print(sum(x['passed'] for x in result['rows']),len(result['rows']),flush=True)
