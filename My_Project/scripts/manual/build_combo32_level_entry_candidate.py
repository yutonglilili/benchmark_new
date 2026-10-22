"""Restore a true level drawer entry instead of treating its roof as a lip."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source
from scripts.manual.build_combo_contact_stall_candidate import patch_program as bound_stall

HELPER='''
def combo32_level_entry_pregrasp(grasp,forward,fixture_points,source_points):
    """Stage outside the observed front extent without inferring a lip height."""
    grasp=np.asarray(grasp,dtype=float)
    outward=-np.asarray(forward,dtype=float)[:2]
    points=np.asarray(fixture_points,dtype=float);carried=np.asarray(source_points,dtype=float)
    if grasp.shape!=(3,) or outward.shape!=(2,) or not np.isfinite(np.r_[grasp,outward]).all():return None
    if any(a.ndim!=2 or a.shape[1]!=3 or len(a)<4 or not np.isfinite(a).all()for a in(points,carried)):return None
    norm=float(np.linalg.norm(outward))
    if norm<1e-6:return None
    outward=outward/norm
    # A radius based on world-X/Y extents changes when the room rotates.
    # Use a rotation-invariant public XY envelope around the observed centre.
    centre=np.mean(carried[:,:2],axis=0)
    radius=max(.03,float(np.max(np.linalg.norm(carried[:,:2]-centre,axis=1))))
    front=float(np.percentile(points[:,:2]@outward,95))
    distance=max(.08,front+radius+.05-float(grasp[:2]@outward))
    if distance>.40:return None
    pregrasp=grasp.copy();pregrasp[:2]+=distance*outward
    return pregrasp

'''


def patch_program(code):
    code=bound_stall(code)
    start=code.index('\ndef combo_drawer_snack_grasp(');end=code.index('\ndef ',start+2)
    function=code[start:end]
    old="""            # Even a can can sit below the front lip. Select insertion from
            # this frame's visible geometry rather than its object category.
            lip_obstructs=float(np.percentile(fixture['points'][:,2],95))>float(grasp[2])+.01
            working_angle=({0.:55.,20.:35.,35.:20.}[angle]
                if name!='apple' and lip_obstructs else angle)
"""
    new="""            # The whole fixture cloud can include its roof. That is an
            # upper obstruction, not a measured front-lip height. Preserve
            # the level non-apple entry rather than remapping it downward.
            roof_or_upper_surface=float(np.percentile(fixture['points'][:,2],95))>float(grasp[2])+.01
            working_angle=angle
"""
    assert function.count(old)==1
    function=function.replace(old,new,1).replace('lip_obstructs','roof_or_upper_surface')
    needle="            if open_gripper(arm=candidate_arm) is False:return None\n"
    assert function.count(needle)==1
    function=function.replace(needle,"""            if name!='apple' and abs(working_angle)<1e-6:
                pregrasp=combo32_level_entry_pregrasp(grasp,forward,fixture['points'],source['points'])
                if pregrasp is None:continue
"""+needle,1)
    result=HELPER+code[:start]+function+code[end:]
    compile(result,'task_32.py','exec')
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline-dir',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest=json.loads((args.baseline_dir/'MANIFEST.json').read_text());entry=manifest['tasks']['combo_32']
    original=(args.baseline_dir/entry['file']).read_bytes()
    assert hashlib.sha256(original).hexdigest()==entry['sha256']
    changed=patch_program(original.decode());freeze_manual_source(args.baseline_dir,args.output_dir)
    (args.output_dir/entry['file']).write_text(changed)
    entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured')
    (args.output_dir/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    paths=[args.output_dir/'MANIFEST.json']+[args.output_dir/e['file']for e in manifest['tasks'].values()]
    (args.output_dir/'public_source_manifest.json').write_text(json.dumps({'files':{
        p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(paths))}},indent=2)+'\n')
    (args.output_dir/'candidate_provenance.json').write_text(json.dumps(dict(
        task='combo_32',baseline_dir=str(args.baseline_dir),baseline_code_sha256=hashlib.sha256(original).hexdigest(),candidate_code_sha256=entry['sha256'],
        change='Keep true0degree non-apple entry first, stage outside public projected front extent at unchanged grasp height, and retain measured-view/reverse-entry logic. Whole fixture upper surface no longer forces downward angle. Merge prepared position+orientation stall termination without relaxing15mm/7deg gate.',
        public_api_only=True,shared_tool_changes=False,assets_changed=False,other_tasks_byte_identical=True),indent=2)+'\n')


if __name__=='__main__':main()
