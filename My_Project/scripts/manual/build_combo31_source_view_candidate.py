"""Inspect nearby headings before translating along an unseen biscuit counter."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


HELPER = '''
def combo31_scan_source_headings():
    if check_object_in_hand(arm=0)or check_object_in_hand(arm=1):return None
    position,_,yaw=get_robot_position()
    origin=np.asarray(position,dtype=float)
    if origin.shape!=(3,)or not np.isfinite(origin).all()or not math.isfinite(yaw):return None
    for angle in (30.,60.,-30.,-60.):
        result=navigate_to_pose([float(origin[0]),float(origin[1]),float(yaw+math.radians(angle))])
        if check_object_in_hand(arm=0)or check_object_in_hand(arm=1):return None
        if not result.get('requested_goal_reached'):continue
        save_current_observation('combo31_source_heading_'+str(int(angle)))
        observed=combo_query('biscuit box')
        if observed is not None:return observed
    # Restore the original public viewpoint before the established support
    # exploration. Every turn uses the existing checked navigation tool.
    navigate_to_pose([float(origin[0]),float(origin[1]),float(yaw)])
    return None

'''


def patch_program(code):
    old="""        if visible is None and name=='biscuit box' and support=='kitchen counter':
            # At the room entry the fixed downward camera sees only the
"""
    new="""        if visible is None and name=='biscuit box' and support=='kitchen counter':
            visible=combo31_scan_source_headings()
        if visible is None and name=='biscuit box' and support=='kitchen counter':
            # At the room entry the fixed downward camera sees only the
"""
    assert code.count(old) == 1
    result = HELPER + code.replace(old, new, 1)
    compile(result, 'task_31.py', 'exec')
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline-dir',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest=json.loads((args.baseline_dir/'MANIFEST.json').read_text())
    entry=manifest['tasks']['combo_31']
    original=(args.baseline_dir/entry['file']).read_bytes()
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
        'task':'combo_31','baseline_dir':str(args.baseline_dir),
        'baseline_code_sha256':hashlib.sha256(original).hexdigest(),
        'candidate_code_sha256':entry['sha256'],
        'change':'At room arrival with unseen biscuit, try four checked public headings before counter translations. Retain existing colour/semantic/shape gates; restore original heading if none qualified. No object coordinates or task state read.',
        'public_api_only':True,'shared_tool_changes':False,
        'other_tasks_byte_identical':True},indent=2)+'\n')


if __name__=='__main__':
    main()
