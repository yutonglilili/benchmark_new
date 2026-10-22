"""Prepare the empty companion arm before a coupled-carriage placement plan."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


COMPANION_HELPER='''
def combo27_prepare_companion_arm(arm):
    other=1-arm
    if not check_object_in_hand(arm=arm) or check_object_in_hand(arm=other):return False
    joints=np.asarray(get_current_joint_positions(),dtype=float)
    if joints.shape!=(20,) or not np.isfinite(joints).all():return False
    # Public joint-vector order: lift at3, left arm4:10, right arm10:16.
    # Give the empty arm a small bend instead of leaving its shoulder at
    # the straight rest boundary while planning shared-carriage motion.
    index=5+6*other
    if joints[index]>=.04:return True
    before,before_q=get_current_eef_pose(arm=arm)
    target=joints.copy();target[index]=.08
    move_to_joint_positions(target,max_steps=60,settle_steps=3)
    if not check_object_in_hand(arm=arm):return False
    actual=np.asarray(get_current_joint_positions(),dtype=float)
    position,quaternion=get_current_eef_pose(arm=arm)
    angle=(Rotation.from_quat(quaternion).inv()*Rotation.from_quat(before_q)).magnitude()
    return bool(abs(actual[index]-.08)<=.015
        and np.linalg.norm(np.asarray(position)-np.asarray(before))<=.015
        and angle<=math.radians(5.))

'''


def patch_program(code):
    start=code.index('\ndef combo27_place(')
    end=code.index('\ndef run_combo27(',start)
    function=code[start:end]
    old="    placement={}\n    if target=='pink storage box':\n"
    assert function.count(old)==1
    function=function.replace(old,
        "    if target=='pink storage box' and not combo27_prepare_companion_arm(held['arm']):return False\n"+old,1)
    result=code[:start]+'\n'+COMPANION_HELPER+function+code[end:]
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
        'change':'Use public joint/EEF/contact observations to bend only the empty companion shoulder by0.08rad from rest; require held arm pose/contact stability before original placement planner',
        'other_task_programs':'byte-identical; no score inherited','public_api_only':True},indent=2)+'\n')


if __name__=='__main__':
    main()
