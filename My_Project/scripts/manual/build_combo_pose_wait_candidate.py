"""Stop a manual pose wrapper at its existing measured TCP gate sooner."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


PROBE='''    # Use the same public TCP acceptance gate before spending the full
    # joint budget. Offset targets retain the original execution behavior.
    if offset is None and have('get_current_eef_pose') and max_steps>16:
        move_to_joint_positions(joints,max_steps=16,settle_steps=min(3,settle_steps))
        actual,actual_q=get_current_eef_pose(arm=arm)
        position_error=float(np.linalg.norm(np.asarray(actual)-np.asarray(position)))
        angle_error=float((Rotation.from_quat(actual_q).inv()*Rotation.from_quat(to_xyzw(quaternion_wxyz))).magnitude())
        if position_error<=.015 and angle_error<=math.radians(7.):
            _log('Public TCP target reached after bounded joint probe')
            return True
        max_steps-=16
'''


def patch_program(code):
    start=code.index('\ndef move_to(')
    end=code.index('\ndef ',start+2)
    function=code[start:end]
    anchor='    reached = bool(move_to_joint_positions(joints, max_steps=max_steps, settle_steps=settle_steps))\n'
    assert function.count(anchor)==1
    result=code[:start]+function.replace(anchor,PROBE+anchor,1)+code[end:]
    compile(result,'manual_combo_policy.py','exec')
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline-dir',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    parser.add_argument('--task',choices=[f'combo_{n}'for n in range(25,35)],required=True)
    args=parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest=json.loads((args.baseline_dir/'MANIFEST.json').read_text())
    entry=manifest['tasks'][args.task];original=(args.baseline_dir/entry['file']).read_bytes()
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
        'task':args.task,'baseline_dir':str(args.baseline_dir),
        'baseline_code_sha256':hashlib.sha256(original).hexdigest(),
        'candidate_code_sha256':entry['sha256'],
        'change':'For non-offset pose commands with public TCP feedback, execute16 joint steps then check existing15mm/7degree acceptance. If not reached, execute remaining original joint budget and original final acceptance. Offset/no-feedback/short commands unchanged. This changes only manual code timing, not tool tolerance or stopping rules.',
        'public_api_only':True,'shared_tool_changes':False,
        'other_tasks_byte_identical':True},indent=2)+'\n')


if __name__=='__main__':
    main()
