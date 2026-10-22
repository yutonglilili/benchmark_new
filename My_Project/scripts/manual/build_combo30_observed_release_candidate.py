"""Use a fresh public object/surface view before forcing a stalled descent."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


HELPER='''
def combo30_observed_release(source,points,arm,release,quaternion):
    from scipy.spatial import ConvexHull,QhullError
    if not check_object_in_hand(arm=arm)or check_object_in_hand(arm=1-arm):return False
    actual,q=get_current_eef_pose(arm=arm);actual=np.asarray(actual,dtype=float)
    release=np.asarray(release,dtype=float);points=np.asarray(points,dtype=float)
    if (actual.shape!=(3,)or release.shape!=(3,)or not np.isfinite(np.r_[actual,release]).all()
            or np.linalg.norm(actual[:2]-release[:2])>.015
            or not 0.<float(actual[2]-release[2])<=.04
            or(Rotation.from_quat(q).inv()*Rotation.from_quat(to_xyzw(quaternion))).magnitude()>math.radians(7.)):
        return False
    fresh=combo_query('Fanta bottle')
    if fresh is None:return False
    lengths=[]
    for observed in (source,fresh):
        cloud=np.asarray(observed['points'],dtype=float)
        if cloud.ndim!=2 or cloud.shape[1]!=3 or len(cloud)<12 or not np.isfinite(cloud).all():return False
        centered=cloud-np.median(cloud,axis=0)
        _,axes=np.linalg.eigh(np.cov(centered.T));along=centered@axes[:,-1]
        lengths.append(float(np.percentile(along,97)-np.percentile(along,3)))
    if lengths[0]<=.04 or not .75*lengths[0]<=lengths[1]<=1.35*lengths[0]:return False
    if points.ndim!=2 or points.shape[1]!=3 or len(points)<12 or not np.isfinite(points).all():return False
    surface=float(np.percentile(points[:,2],90))
    bottom=float(np.percentile(cloud[:,2],2))
    # This is a policy release decision from RGB-D, not a claim of contact,
    # exact TCP arrival or native success. Keep the fall short and observed.
    if not -.005<=bottom-surface<=.035:return False
    try:hull=ConvexHull(points[:,:2])
    except QhullError:return False
    planes=hull.equations
    if np.any(cloud[:,:2]@planes[:,:2].T+planes[:,2]>-.005):return False
    if not check_object_in_hand(arm=arm):return False
    _log('Fresh public object/surface bounds permit release; original TCP target not marked reached')
    return True

'''


def patch_program(code):
    start=code.index('\ndef place_held(');end=code.index('\ndef ',start+2)
    function=code[start:end]
    old="""    if not lowered and not try_move_to(release, quaternion, arm=arm, max_steps=160,
                                      include_lift=not fixed_transport):
"""
    new="""    release_ready=lowered
    if (not release_ready and top_down and source.get('name')=='Fanta bottle'
            and globals().get('COMBO_REMEMBER_DESK',False)):
        release_ready=combo30_observed_release(source,points,arm,release,quaternion)
    if not release_ready and not try_move_to(release, quaternion, arm=arm, max_steps=160,
                                      include_lift=not fixed_transport):
"""
    assert function.count(old)==1
    result=HELPER+code[:start]+function.replace(old,new,1)+code[end:]
    compile(result,'task_30.py','exec')
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline-dir',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest=json.loads((args.baseline_dir/'MANIFEST.json').read_text())
    entry=manifest['tasks']['combo_30'];original=(args.baseline_dir/entry['file']).read_bytes()
    assert hashlib.sha256(original).hexdigest()==entry['sha256']
    code=patch_program(original.decode())
    freeze_manual_source(args.baseline_dir,args.output_dir)
    (args.output_dir/entry['file']).write_text(code)
    entry.update(sha256=hashlib.sha256(code.encode()).hexdigest(),status='unmeasured')
    (args.output_dir/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    paths=[args.output_dir/'MANIFEST.json']+[args.output_dir/e['file']for e in manifest['tasks'].values()]
    (args.output_dir/'public_source_manifest.json').write_text(json.dumps({
        'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(paths))}},indent=2)+'\n')
    (args.output_dir/'candidate_provenance.json').write_text(json.dumps({
        'task':'combo_30','baseline_dir':str(args.baseline_dir),
        'baseline_code_sha256':hashlib.sha256(original).hexdigest(),
        'candidate_code_sha256':entry['sha256'],
        'change':'Before another desk descent when measured TCP remains <=4cm high with original XY/orientation gates met, observe Fanta through public query. Require comparable complete shape, observed bottom within5mm below/35mm above public surface and all observed XY points5mm inside visible support hull. Then permit ordinary release without claiming TCP target reached. Otherwise retain old movement path. No predicate or tool changes.',
        'public_api_only':True,'shared_tool_changes':False,
        'other_tasks_byte_identical':True},indent=2)+'\n')


if __name__=='__main__':
    main()
