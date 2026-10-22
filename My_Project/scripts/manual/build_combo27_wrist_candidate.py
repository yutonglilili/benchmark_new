"""Allow bounded public placement wrists after checking each observed footprint."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


FOOTPRINT_HELPER='''
def combo27_release_shape_fits(points,local_points,quaternion_wxyz,release_xy,margin=.015):
    from scipy.spatial import ConvexHull, QhullError
    points=np.asarray(points,dtype=float)
    local=np.asarray(local_points,dtype=float)
    xy=np.asarray(release_xy,dtype=float)
    if (points.ndim!=2 or local.ndim!=2 or points.shape[1]!=3 or local.shape[1]!=3
            or min(len(points),len(local))<4 or xy.shape!=(2,)
            or not np.isfinite(np.r_[points.ravel(),local.ravel(),xy]).all()):return False
    try:
        hull=ConvexHull(points[:,:2])
        offsets=Rotation.from_quat(to_xyzw(quaternion_wxyz)).apply(local)
    except (ValueError,QhullError):return False
    normal=hull.equations[:,:2];bias=hull.equations[:,2]
    length=np.linalg.norm(normal,axis=1)
    if np.any(length<=1e-9):return False
    placed=offsets[:,:2]+xy
    distances=(placed@normal.T+bias)/length
    return bool(np.all(distances<=-float(margin)))

'''


def patch_program(code):
    old=('    # Preserve the original grasp quaternion: its local-to-world rotations\n'
         "    # cancel, so these are the same offsets used by place_held's first pose.\n")
    assert code.count(old)==1
    code=code.replace(old,
        '    # The acquired wrist defines this initial landing point. Alternate\n'
        '    # placement wrists are checked against the observed container hull.\n',1)
    start=code.index('\ndef combo27_try_nearer_bin(')
    end=code.index('\ndef ',start+2)
    function=code[start:end]
    assert function.count('strict_orientation=True')==1
    function=function.replace('strict_orientation=True','strict_orientation=False',1)
    code=code[:start]+function+code[end:]
    start=code.index('\ndef combo27_place(')
    end=code.index('\ndef run_combo27(',start)
    function=code[start:end]
    old='support_height=floor+.025,strict_orientation=True'
    assert function.count(old)==1
    function=function.replace(old,'support_height=floor+.025,strict_orientation=False',1)
    code=code[:start]+function+code[end:]
    start=code.index('\ndef place_held(')
    end=code.index('\ndef ',start+2)
    function=code[start:end]
    old='''        for q in candidates:
            approach, release = targets(q)
'''
    assert function.count(old)==1
    function=function.replace(old,old+'''            if (source.get('name')=='banana' and target_center is not None
                    and not combo27_release_shape_fits(points,local_points,q,release[:2])):
                continue
''',1)
    old='''            if reached:
                return q, approach, release
'''
    assert function.count(old)==1
    function=function.replace(old,'''            if have('check_object_in_hand') and not check_object_in_hand(arm=arm):
                return None
'''+old,1)
    result=code[:start]+'\n'+FOOTPRINT_HELPER+function+code[end:]
    compile(result,'task_27.py','exec')
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline-dir',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest=json.loads((args.baseline_dir/'MANIFEST.json').read_text())
    entry=manifest['tasks']['combo_27'];original=(args.baseline_dir/entry['file']).read_bytes()
    assert hashlib.sha256(original).hexdigest()==entry['sha256']
    result=patch_program(original.decode())
    freeze_manual_source(args.baseline_dir, args.output_dir)
    (args.output_dir/entry['file']).write_text(result)
    entry.update(sha256=hashlib.sha256(result.encode()).hexdigest(),status='unmeasured')
    (args.output_dir/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    paths=[args.output_dir/'MANIFEST.json']+[args.output_dir/e['file']for e in manifest['tasks'].values()]
    (args.output_dir/'public_source_manifest.json').write_text(json.dumps({
        'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(paths))}},indent=2)+'\n')
    (args.output_dir/'candidate_provenance.json').write_text(json.dumps({
        'task':'combo_27','baseline_dir':str(args.baseline_dir),
        'baseline_code_sha256':hashlib.sha256(original).hexdigest(),
        'candidate_code_sha256':entry['sha256'],
        'change':'Keep acquired wrist first; permit existing two alternate placement wrists only when rotated observed banana cloud fits observed container hull with15mm margin. Check contact after each arm attempt.',
        'extraction_and_working_height':'Unchanged from baseline v413',
        'other_task_programs':'byte-identical; no score inherited','public_api_only':True},indent=2)+'\n')


if __name__=='__main__':
    main()
