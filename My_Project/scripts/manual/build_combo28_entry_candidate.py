"""Use public arm reach before advancing the chassis at a cabinet mouth."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


HELPER = '''
def combo28_approach_entry(target,quaternion,arm):
    target=np.asarray(target,dtype=float)
    before,before_q=get_current_eef_pose(arm=arm)
    before=np.asarray(before,dtype=float)
    before_q=np.asarray(before_q,dtype=float)
    desired=Rotation.from_quat(to_xyzw(quaternion))
    if (target.shape!=(3,)or before.shape!=(3,)or before_q.shape!=(4,)
            or not np.isfinite(np.r_[target,before,before_q]).all()
            or np.linalg.norm(target-before)>.20
            or abs(float(target[2]-before[2]))>.015
            or(Rotation.from_quat(before_q).inv()*desired).magnitude()>math.radians(7.)
            or not check_object_in_hand(arm=arm)):
        return False
    reached=move_hand((target,to_xyzw(quaternion)),arm=arm,allow_lift=False)
    after,after_q=get_current_eef_pose(arm=arm)
    after=np.asarray(after,dtype=float);after_q=np.asarray(after_q,dtype=float)
    if (after.shape!=(3,)or after_q.shape!=(4,)
            or not np.isfinite(np.r_[after,after_q]).all()
            or not check_object_in_hand(arm=arm)):
        return False
    if reached:
        return bool(np.linalg.norm(after-target)<=.015
            and(Rotation.from_quat(after_q).inv()*desired).magnitude()<=math.radians(7.))
    # Retain the old checked chassis fallback only from the unchanged pose.
    # move_hand does not promise external scene collision avoidance; this
    # is a public policy choice, not a new collision-free tool guarantee.
    if (np.linalg.norm(after-before)>.005
            or(Rotation.from_quat(after_q).inv()*Rotation.from_quat(before_q)).magnitude()>math.radians(3.)):
        return False
    return bool(move_tcp_with_checked_base(target,quaternion,arm,
        step_m=.02,maximum_distance=.20))

'''


def patch_program(code):
    old='        if not move_tcp_with_checked_base(near,quaternion,arm,step_m=.02,maximum_distance=.20):return False'
    assert code.count(old) == 1
    new='        if not combo28_approach_entry(near,quaternion,arm):return False'
    code = HELPER + code.replace(old, new, 1)
    code = code.replace(
        '        # Approach in2cm base steps with the arm fixed, leaving5cm of mouth\n'
        '        # clearance before the final fully collision-planned arm insertion.',
        '        # Try the short measured arm reach first, leaving5cm of mouth\n'
        '        # clearance before insertion. Unmoved failures retain checked base fallback.')
    compile(code, 'task_28.py', 'exec')
    return code


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--baseline-dir', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest = json.loads((args.baseline_dir/'MANIFEST.json').read_text())
    entry = manifest['tasks']['combo_28']
    original = (args.baseline_dir/entry['file']).read_bytes()
    assert hashlib.sha256(original).hexdigest() == entry['sha256']
    code = patch_program(original.decode())
    freeze_manual_source(args.baseline_dir, args.output_dir)
    (args.output_dir/entry['file']).write_text(code)
    entry.update(sha256=hashlib.sha256(code.encode()).hexdigest(), status='unmeasured')
    (args.output_dir/'MANIFEST.json').write_text(json.dumps(manifest, indent=2)+'\n')
    paths = [args.output_dir/'MANIFEST.json']+[args.output_dir/e['file'] for e in manifest['tasks'].values()]
    (args.output_dir/'public_source_manifest.json').write_text(json.dumps({
        'files': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(set(paths))}}, indent=2)+'\n')
    (args.output_dir/'candidate_provenance.json').write_text(json.dumps({
        'task': 'combo_28', 'baseline_dir': str(args.baseline_dir),
        'baseline_code_sha256': hashlib.sha256(original).hexdigest(),
        'candidate_code_sha256': entry['sha256'],
        'change': 'At the existing final15cm cabinet approach, try fixed-lift public move_hand first; verify measured pose/contact. Original checked base fallback only after unchanged failed arm motion.',
        'public_api_only': True, 'shared_tool_changes': False,
        'external_collision_free_guarantee': False,
        'other_tasks_byte_identical': True}, indent=2)+'\n')


if __name__ == '__main__':
    main()
