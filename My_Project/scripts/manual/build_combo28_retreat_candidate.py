"""Freeze one public combo-policy candidate after source-retreat rejection."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


RETREAT_HELPER = '''
def combo_source_retreat(arm):
    start,_,yaw=get_robot_position()
    start=np.asarray(start,dtype=float)
    result=None
    # A short goal can still overlap the source furniture. Try a farther
    # goal only after explicit planning rejection with no observed movement.
    # Every attempt uses the unchanged public collision-planned navigator.
    for distance in (.18,.36,.54):
        result=navigate_relative(forward_m=-distance)
        if result.get('success'):return result
        planner=result.get('planner') or {}
        if (result.get('failure_code')!='GOAL_IN_COLLISION'
                or planner.get('executed') is not False):return result
        current,_,current_yaw=get_robot_position()
        delta=math.atan2(math.sin(current_yaw-yaw),math.cos(current_yaw-yaw))
        if (np.linalg.norm(np.asarray(current,dtype=float)-start)>.005
                or abs(delta)>math.radians(.5)
                or not check_object_in_hand(arm=arm)):return result
    return result

'''


def patch_program(code, *, fold_first=False, skip_source_retreat=False, carry_forward_m=None):
    if skip_source_retreat and not fold_first:
        raise ValueError('Skipping the source retreat requires a verified arm fold first')
    start = code.index('\ndef combo_compact_carry(')
    end = code.index('\ndef ', start + 2)
    function = code[start:end]
    if carry_forward_m is not None:
        if not .15 <= carry_forward_m <= .40:
            raise ValueError('Carry forward offset must be between0.15 and0.40m')
        anchor='np.asarray(base,dtype=float)+.35*forward+'
        assert function.count(anchor)==1
        function=function.replace(anchor,
            f'np.asarray(base,dtype=float)+{carry_forward_m!r}*forward+',1)
    old = '    retreat=navigate_relative(forward_m=-.18)\n'
    assert function.count(old) == 1
    if fold_first:
        function = function.replace('def combo_compact_carry(held):',
                                    'def combo_compact_carry_arm_only(held):', 1)
        block = ("    # Clear the source furniture before folding the loaded wrist inward.\n" + old +
                 "    if not retreat.get('success') or not check_object_in_hand(arm=arm):return False\n")
        assert function.count(block) == 1
        function = function.replace(block,
            '    # Attempt the existing public arm fold before base retreat.\n'
            '    # Its planner checks self-collision and joint limits, not external\n'
            '    # furniture; retain the measured pose/contact gates below.\n', 1)
        function += '''

def combo_compact_carry(held):
    if not combo_compact_carry_arm_only(held):return False
    if not check_object_in_hand(arm=held['arm']):return False
    retreat=combo_source_retreat(held['arm'])
    return bool(retreat.get('success') and check_object_in_hand(arm=held['arm']))

'''
        if skip_source_retreat:
            old_wrapper=("    retreat=combo_source_retreat(held['arm'])\n"
                "    return bool(retreat.get('success') and check_object_in_hand(arm=held['arm']))\n")
            assert function.count(old_wrapper)==1
            function=function.replace(old_wrapper,
                "    # Continue to the normal public receiving navigation after\n"
                "    # the measured compact fold; avoid an extra source base step.\n"
                "    return not any(held.get(key,False) for key in\n"
                "        ('carry_posture_retained','carry_posture_partial'))\n",1)
    else:
        function = function.replace(old, '    retreat=combo_source_retreat(arm)\n')
    result = code[:start] + '\n' + RETREAT_HELPER + function + code[end:]
    compile(result, 'manual_combo_policy.py', 'exec')
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--baseline-dir', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--task', default='combo_28',
                        choices=('combo_26','combo_28','combo_30','combo_31','combo_34'))
    parser.add_argument('--carry-forward-m', type=float)
    parser.add_argument('--fold-before-retreat', action='store_true')
    parser.add_argument('--skip-source-retreat', action='store_true')
    args = parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest = json.loads((args.baseline_dir / 'MANIFEST.json').read_text())
    entry = manifest['tasks'][args.task]
    source = args.baseline_dir / entry['file']
    original = source.read_bytes()
    assert hashlib.sha256(original).hexdigest() == entry['sha256']
    changed = patch_program(original.decode(), fold_first=args.fold_before_retreat,
                            skip_source_retreat=args.skip_source_retreat,
                            carry_forward_m=args.carry_forward_m)
    freeze_manual_source(args.baseline_dir, args.output_dir)
    (args.output_dir / entry['file']).write_text(changed)
    entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(), status='unmeasured')
    (args.output_dir / 'MANIFEST.json').write_text(json.dumps(manifest, indent=2) + '\n')
    paths = [args.output_dir / 'MANIFEST.json'] + [
        args.output_dir / item['file'] for item in manifest['tasks'].values()]
    (args.output_dir / 'public_source_manifest.json').write_text(json.dumps({
        'files': {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                  for path in sorted(set(paths))}}, indent=2) + '\n')
    (args.output_dir / 'candidate_provenance.json').write_text(json.dumps({
        'task': args.task, 'baseline_dir': str(args.baseline_dir),
        'baseline_code_sha256': hashlib.sha256(original).hexdigest(),
        'candidate_code_sha256': entry['sha256'],
        'change': ('Verified compact arm fold before normal receiving navigation, without extra source base retreat'
                   if args.skip_source_retreat else
                   'Arm fold then bounded source retreat, only extending goals after unchanged-base GOAL_IN_COLLISION'
                   if args.fold_before_retreat else
                   'Bounded farther source-retreat goals only on nonexecuted GOAL_IN_COLLISION and unchanged measured base pose/contact'),
        'fold_before_retreat': args.fold_before_retreat,
        'skip_source_retreat_after_verified_fold': args.skip_source_retreat,
        'carry_forward_m': args.carry_forward_m,
        'other_task_programs': 'byte-identical to baseline; no score inherited',
        'public_api_only': True,
    }, indent=2) + '\n')


if __name__ == '__main__':
    main()
