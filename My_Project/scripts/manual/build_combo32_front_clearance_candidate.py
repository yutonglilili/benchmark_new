"""Reject drawer entries that intersect the observed front panel."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source

HELPER = '''
def combo32_front_clear_entry(grasp,approach,fixture_points,source_points):
    """Use the front corridor, rather than the entire fixture's roof height."""
    grasp=np.asarray(grasp,dtype=float);approach=np.asarray(approach,dtype=float)
    points=np.asarray(fixture_points,dtype=float);source=np.asarray(source_points,dtype=float)
    if grasp.shape!=(3,) or approach.shape!=(3,) or not np.isfinite(np.r_[grasp,approach]).all():return None
    if any(p.ndim!=2 or p.shape[1]!=3 or len(p)<4 or not np.isfinite(p).all()for p in(points,source)):return None
    horizontal=float(np.linalg.norm(approach[:2]));length=float(np.linalg.norm(approach))
    if horizontal<.25 or abs(length-1.)>.01:return None
    forward=approach[:2]/horizontal;side=np.array([-forward[1],forward[0]])
    radius=max(.03,float(np.max(np.linalg.norm(source[:,:2]-np.mean(source[:,:2],axis=0),axis=1))))
    delta=points[:,:2]-grasp[:2];depth=delta@forward
    corridor=(depth<-.04)&(abs(delta@side)<=max(.06,radius+.02))
    if np.count_nonzero(corridor)<12:return None
    front_depth=float(np.percentile(depth[corridor],5))
    front=corridor&(depth<=front_depth+.05)
    if np.count_nonzero(front)<12:return None
    # Evaluate the proposed TCP line against the visible front surface.
    # Sparse top outliers are bounded with the same percentile convention
    # as the existing public geometry estimates. This is no collision oracle.
    line_height=grasp[2]+depth[front]*approach[2]/horizontal
    if float(np.percentile(line_height-points[front,2],5))<.015:return None
    distance=max(.08,-front_depth+radius+.05)
    if distance>.40:return None
    return grasp-(distance/horizontal)*approach

'''


def patch_program(code):
    start=code.index('\ndef combo_drawer_snack_grasp(');end=code.index('\ndef ',start+2)
    function=code[start:end]
    old="""            if name!='apple' and abs(working_angle)<1e-6:
                pregrasp=combo32_level_entry_pregrasp(grasp,forward,fixture['points'],source['points'])
                if pregrasp is None:continue
"""
    new="""            if name!='apple':
                pregrasp=combo32_front_clear_entry(grasp,_approach_vector(q),fixture['points'],source['points'])
                if pregrasp is None:continue
"""
    assert function.count(old)==1
    result=HELPER+code[:start]+function.replace(old,new,1)+code[end:]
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
        task='combo_32',baseline_dir=str(args.baseline_dir),baseline_code_sha256=hashlib.sha256(original).hexdigest(),
        candidate_code_sha256=entry['sha256'],
        change='Check each non-apple approach against the public observed front corridor; reject lines below its upper surface and stage outside that front along the chosen approach. Preserve existing angles, grasp target, feedback, recovery and reverse entry.',
        public_api_only=True,shared_tool_changes=False,assets_changed=False,other_tasks_byte_identical=True),indent=2)+'\n')


if __name__=='__main__':main()
