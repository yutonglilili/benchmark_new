"""Refresh the public banana/TCP offset at the receiving approach."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


HELPER = '''
def combo27_live_release(source,container_points,arm,release,support_height):
    original=np.asarray(release,dtype=float).copy()
    if not check_object_in_hand(arm=arm):return None
    fresh=geometry_of('banana')
    if fresh is None or not combo27_shape_complete(source,fresh):
        _log('Receiving banana view incomplete; retain prior public grasp model')
        return original
    cloud=np.asarray(fresh['points'],dtype=float)
    points=np.asarray(container_points,dtype=float)
    tcp,_=get_current_eef_pose(arm=arm);tcp=np.asarray(tcp,dtype=float)
    if (points.ndim!=2 or points.shape[1]!=3 or len(points)<12
            or tcp.shape!=(3,)or not np.isfinite(np.r_[points.ravel(),tcp]).all()
            or not check_object_in_hand(arm=arm)):
        return None
    if np.linalg.norm(np.median(cloud,axis=0)-tcp)>.25:return None
    origin=np.median(points[:,:2],axis=0)
    _,axes=np.linalg.eigh(np.cov(points[:,:2].T))
    lower,upper=np.percentile((points[:,:2]-origin)@axes,[2,98],axis=0)
    lo,hi=np.percentile((cloud[:,:2]-origin)@axes,[2,98],axis=0)
    if np.any(hi-lo>upper-lower-.03):return None
    delta=((lower+upper-lo-hi)/2.)@axes.T
    updated=original.copy();updated[:2]=tcp[:2]+delta
    if support_height is not None:
        updated[2]=tcp[2]+float(support_height)+.025-float(np.percentile(cloud[:,2],5))
    if (not np.isfinite(updated).all()
            or np.linalg.norm(updated[:2]-original[:2])>.12
            or abs(float(updated[2]-original[2]))>.08):return None
    _log('Refresh observed banana offset before release: correction='+str(np.round(updated-original,3).tolist()))
    return updated

'''


def patch_program(code):
    start=code.index('\ndef place_held(')
    end=code.index('\ndef ',start+2)
    function=code[start:end]
    old='    quaternion, approach, release = selected\n    lowered = False\n'
    new='''    quaternion, approach, release = selected
    if source.get('name')=='banana' and top_down:
        release=combo27_live_release(source,points,arm,release,support_height)
        if release is None:return False
    lowered = False
'''
    assert function.count(old)==1
    result=HELPER+code[:start]+function.replace(old,new,1)+code[end:]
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
    code=patch_program(original.decode())
    freeze_manual_source(args.baseline_dir,args.output_dir)
    (args.output_dir/entry['file']).write_text(code)
    entry.update(sha256=hashlib.sha256(code.encode()).hexdigest(),status='unmeasured')
    (args.output_dir/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    paths=[args.output_dir/'MANIFEST.json']+[args.output_dir/e['file']for e in manifest['tasks'].values()]
    (args.output_dir/'public_source_manifest.json').write_text(json.dumps({
        'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(paths))}},indent=2)+'\n')
    (args.output_dir/'candidate_provenance.json').write_text(json.dumps({
        'task':'combo_27','baseline_dir':str(args.baseline_dir),
        'baseline_code_sha256':hashlib.sha256(original).hexdigest(),
        'candidate_code_sha256':entry['sha256'],
        'change':'At receiving approach, reobserve banana through public geometry_of. Only a complete shape refreshes TCP/shape offset and existing floor clearance; bounded correction and same footprint margin. Partial view retains prior model; lost contact or impossible fit stops. No truth or predicate access.',
        'public_api_only':True,'shared_tool_changes':False,
        'other_tasks_byte_identical':True},indent=2)+'\n')


if __name__=='__main__':
    main()
