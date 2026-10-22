"""Compact the raised banana before checked chassis alignment and reobservation."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


HELPER='''
def combo27_compact_for_transport(held):
    arm=held['arm']
    if not check_object_in_hand(arm=arm)or check_object_in_hand(arm=1-arm):return False
    tcp,q=get_current_eef_pose(arm=arm);tcp=np.asarray(tcp,dtype=float)
    base,_,yaw=get_robot_position();base=np.asarray(base,dtype=float)
    if tcp.shape!=(3,)or base.shape!=(3,)or not np.isfinite(np.r_[tcp,base,yaw]).all():return False
    forward=np.array([math.cos(yaw),math.sin(yaw),0.])
    side=np.array([-math.sin(yaw),math.cos(yaw),0.])
    compact=base+.25*forward+(.15 if arm==0 else -.15)*side
    compact[2]=tcp[2]
    distance=float(np.linalg.norm(compact-tcp))
    if distance>.50:return False
    if distance>.015:
        # The same public bounded IK/joint primitive as banana placement.
        # It verifies pose/contact, but promises no collision-free path.
        if not combo27_direct_placement((compact,q),arm=arm,allow_lift=True):return False
    return bool(check_object_in_hand(arm=arm))

'''


def patch_program(code):
    old="    if target=='pink storage box' and not combo27_prepare_companion_arm(held['arm']):return False\n"
    new=old+"""    if source=='banana' and target=='pink storage box':
        # A retained near-body wrist lets the original checked base alignment
        # move toward the receiver without relying on a cross-body arm reach.
        # The subsequent live release query still requires a full observation.
        if not combo27_compact_for_transport(held):return False
"""
    assert code.count(old)==1
    result=HELPER+code.replace(old,new,1)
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
        'change':'After public verified extraction and empty companion-arm preparation, compact held banana at the same measured height through existing bounded public IK/joint code. Original checked base alignment and receiving full-shape observation remain. No object truth or shared tool changes.',
        'public_api_only':True,'shared_tool_changes':False,
        'external_collision_free_guarantee':False,
        'other_tasks_byte_identical':True},indent=2)+'\n')


if __name__=='__main__':
    main()
