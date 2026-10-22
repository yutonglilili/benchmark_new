"""Dock before the public single-skill opener, and finish a near-goal interruption."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


HELPER = '''
def combo29_finish_navigation(goal):
    held=[arm for arm in (0,1) if check_object_in_hand(arm=arm)]
    result=navigate_to_pose(goal)
    if (not isinstance(result,dict)
            or result.get('failure_code')!='NAVIGATION_EXECUTION_INTERRUPTED'
            or result.get('next_action_allowed') is not True):return result
    if any(not check_object_in_hand(arm=arm) for arm in held):return result
    position,_,yaw=get_robot_position()
    goal=np.asarray(goal,dtype=float)
    if goal.shape!=(3,) or not np.isfinite(goal).all():return result
    angle=abs(math.atan2(math.sin(yaw-goal[2]),math.cos(yaw-goal[2])))
    if np.linalg.norm(np.asarray(position)[:2]-goal[:2])>.05 or angle>math.radians(5.):return result
    # Request the same goal once. Never turn a measured near pose into an
    # invented success: the public navigator must confirm its own result.
    return navigate_to_pose(goal)

'''


def patch_program(code, *, front_view_lift=None):
    old="""        if opening and globals().get('COMBO_MICROWAVE_REFERENCE_OPEN',False):
            appliance=geometry_of('microwave')
            if appliance is not None:combo_microwave_centre_view(appliance)
"""
    new="""        if opening and globals().get('COMBO_MICROWAVE_REFERENCE_OPEN',False):
            # Obtain a close public view before the single-skill component
            # tries to resolve the small handle. It still owns contact/arc.
            if not combo_dock('microwave','kitchen','kitchen counter',allow_current_view=True):return False
            appliance=geometry_of('microwave')
            if appliance is not None:combo_microwave_centre_view(appliance)
"""
    assert code.count(old) == 1
    code = code.replace(old, new, 1)
    if front_view_lift is not None:
        if not .05 <= front_view_lift <= .46:
            raise ValueError('Front-view lift must be within public0.05..0.46m working range')
        old="        if not opening and move_lift(.24) is False:return False\n"
        assert code.count(old)==1
        code=code.replace(old,
            '        # High lift helps find the counter; lower the empty robot\n'
            '        # after docking so its head sees the door instead of the roof.\n'
            f'        if move_lift({front_view_lift!r} if opening else .24) is False:return False\n',1)
    patched = []
    for name in ('navigate_to', '_validated_microwave_navigate_to'):
        marker = '\ndef '+name+'('
        if marker not in code:
            continue
        start = code.index(marker)
        end = code.index('\ndef ', start+2)
        function = code[start:end]
        old = 'result = navigate_to_pose(goal)'
        assert function.count(old) == 1
        function = function.replace(old, 'result = combo29_finish_navigation(goal)', 1)
        code = code[:start]+function+code[end:]
        patched.append(name)
    assert 'navigate_to' in patched
    result = HELPER + code
    compile(result, 'task_29.py', 'exec')
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--baseline-dir', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--front-view-lift', type=float)
    args = parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest = json.loads((args.baseline_dir/'MANIFEST.json').read_text())
    entry = manifest['tasks']['combo_29']
    original = (args.baseline_dir/entry['file']).read_bytes()
    assert hashlib.sha256(original).hexdigest() == entry['sha256']
    changed = patch_program(original.decode(),front_view_lift=args.front_view_lift)
    freeze_manual_source(args.baseline_dir, args.output_dir)
    (args.output_dir/entry['file']).write_text(changed)
    entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(), status='unmeasured')
    (args.output_dir/'MANIFEST.json').write_text(json.dumps(manifest, indent=2)+'\n')
    paths = [args.output_dir/'MANIFEST.json']+[args.output_dir/e['file'] for e in manifest['tasks'].values()]
    (args.output_dir/'public_source_manifest.json').write_text(json.dumps({
        'files': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(set(paths))}}, indent=2)+'\n')
    (args.output_dir/'candidate_provenance.json').write_text(json.dumps({
        'task': 'combo_29', 'baseline_dir': str(args.baseline_dir),
        'baseline_code_sha256': hashlib.sha256(original).hexdigest(),
        'candidate_code_sha256': entry['sha256'],
        'change': 'Public dock before handle observation. One same-goal retry only after explicit recoverable navigation interruption within5cm/5deg and held contact retained; success remains navigator-confirmed.',
        'front_view_lift':args.front_view_lift,
        'public_api_only': True, 'shared_tool_changes': False,
        'other_tasks_byte_identical': True}, indent=2)+'\n')


if __name__ == '__main__':
    main()
