"""Dock near a distant receiving plate before attempting arm placement."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source
from scripts.manual.build_combo28_retreat_candidate import patch_program as fold_first

HELPER = '''
def combo25_receiving_dock(held, target, destination):
    """Return fresh receiving geometry after a checked, retained arrival.

    A source-side grasp can leave a plate outside useful arm reach. Fold
    before moving the base and try a bounded set of target-relative goals.
    All goals use the unchanged full-map public navigator. A moved but
    uncompleted navigation attempt stops this recovery rather than stacking
    another goal on an uncertain arrival.
    """
    arm=held['arm']
    if not check_object_in_hand(arm=arm) or check_object_in_hand(arm=1-arm):return None
    base,_,_=get_robot_position()
    centre=np.asarray(destination['position'],dtype=float)
    if centre.shape!=(3,) or not np.isfinite(centre).all():return None
    delta=np.asarray(base,dtype=float)[:2]-centre[:2]
    distance=float(np.linalg.norm(delta))
    if distance<=.60:return destination
    if not combo_compact_carry(held):return None
    if not check_object_in_hand(arm=arm):return None
    destination=combo_query(target)
    if destination is None:return None
    centre=np.asarray(destination['position'],dtype=float)
    if centre.shape!=(3,) or not np.isfinite(centre).all():return None
    base,_,_=get_robot_position()
    delta=np.asarray(base,dtype=float)[:2]-centre[:2]
    norm=float(np.linalg.norm(delta))
    if norm<1e-6:return None
    outward=delta/norm
    for angle in (0.,math.pi/4,-math.pi/4,math.pi/2,-math.pi/2,math.pi):
        c,s=math.cos(angle),math.sin(angle)
        direction=np.array([c*outward[0]-s*outward[1],s*outward[0]+c*outward[1]])
        xy=centre[:2]+.55*direction
        goal=[float(xy[0]),float(xy[1]),math.atan2(centre[1]-xy[1],centre[0]-xy[0])]
        before,_,before_yaw=get_robot_position()
        result=navigate_to_pose(goal)
        if not check_object_in_hand(arm=arm) or check_object_in_hand(arm=1-arm):return None
        actual,_,actual_yaw=get_robot_position()
        if result.get('requested_goal_reached'):
            refreshed=combo_query(target)
            if refreshed is None:return None
            observed=np.asarray(refreshed['position'],dtype=float)
            if observed.shape!=(3,) or not np.isfinite(observed).all():return None
            if np.linalg.norm(observed[:2]-np.asarray(actual)[:2])>.60:return None
            facing=math.atan2(observed[1]-actual[1],observed[0]-actual[0])
            if abs(math.atan2(math.sin(actual_yaw-facing),math.cos(actual_yaw-facing)))>.15:return None
            return refreshed
        # Another target angle is eligible only after no measured movement.
        if np.linalg.norm(np.asarray(actual)-np.asarray(before))>.005:return None
        if abs(math.atan2(math.sin(actual_yaw-before_yaw),math.cos(actual_yaw-before_yaw)))>math.radians(.5):return None
    return None

'''


def patch_program(code):
    # Reuse the same measured fold-first policy as tasks30/34 rather than
    # retaining task25's old mandatory18cm source retreat.
    code = fold_first(code, fold_first=True, skip_source_retreat=True, carry_forward_m=.25)
    start = code.index('\ndef combo_tabletop_place(')
    end = code.index('\ndef ', start+2)
    function = code[start:end]
    needle = "    if source=='apple':\n        transport['strict_orientation']=False\n"
    assert function.count(needle) == 1
    function = function.replace(needle, """    destination=combo25_receiving_dock(held,target,destination)
    if destination is None:return False
"""+needle, 1)
    result = HELPER+code[:start]+function+code[end:]
    compile(result, 'task_25.py', 'exec')
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--baseline-dir', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest = json.loads((args.baseline_dir/'MANIFEST.json').read_text())
    entry = manifest['tasks']['combo_25']
    original = (args.baseline_dir/entry['file']).read_bytes()
    assert hashlib.sha256(original).hexdigest() == entry['sha256']
    changed = patch_program(original.decode())
    freeze_manual_source(args.baseline_dir, args.output_dir)
    (args.output_dir/entry['file']).write_text(changed)
    entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(), status='unmeasured')
    (args.output_dir/'MANIFEST.json').write_text(json.dumps(manifest, indent=2)+'\n')
    paths = [args.output_dir/'MANIFEST.json']+[args.output_dir/e['file'] for e in manifest['tasks'].values()]
    (args.output_dir/'public_source_manifest.json').write_text(json.dumps({'files':{
        p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(set(paths))}}, indent=2)+'\n')
    (args.output_dir/'candidate_provenance.json').write_text(json.dumps(dict(
        task='combo_25', baseline_dir=str(args.baseline_dir),
        baseline_code_sha256=hashlib.sha256(original).hexdigest(), candidate_code_sha256=entry['sha256'],
        change='For receiving plate farther than60cm, reuse fold-first25cm carry and try at most six public target-relative55cm navigation goals. Require requested arrival, live retention, fresh receiving geometry, actual60cm proximity and facing. No measured partial navigation can trigger another goal.',
        public_api_only=True, shared_tool_changes=False, assets_changed=False,
        other_tasks_byte_identical=True), indent=2)+'\n')


if __name__ == '__main__':
    main()
