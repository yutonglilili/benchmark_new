"""Use the original final pose gate for confirmed green-opening wrist moves."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


def patch_program(code):
    start=code.index('\ndef _validated_green_move_held_wrist_with_feedback(')
    end=code.index('\ndef ',start+2)
    function=code[start:end]
    old='early_angle_degrees=1.0):'
    assert function.count(old)==1
    function=function.replace(old,'early_angle_degrees=1.0, early_position_m=0.006):',1)
    old="""    Only a tight pose verified across another short command can stop before
    the original forty-step budget. Keep one IK target throughout and keep
    the original final TCP gate when the short checks do not converge.
"""
    new="""    Verify the configured early pose across another short command before
    stopping. The default remains6mm; green opening may explicitly use the
    original15mm final gate. Keep one IK target and the forty-step budget.
"""
    assert function.count(old)==1
    function=function.replace(old,new,1)
    old='        position = np.asarray(position, dtype=float)\n'
    assert function.count(old)==1
    function=function.replace(old,"""        if not math.isfinite(early_position_m) or not 0.0 < early_position_m <= 0.015:
            return False
"""+old,1)
    assert function.count('agrees(0.006, early_angle_degrees)')==2
    function=function.replace('agrees(0.006, early_angle_degrees)','agrees(early_position_m, early_angle_degrees)')
    result=code[:start]+function+code[end:]
    old="**{'early_angle_degrees': 7.0} if opening_wrist_confirmation and object_name == 'green cabinet door' else {}"
    assert result.count(old)==1
    result=result.replace(old,"**{'early_angle_degrees': 7.0, 'early_position_m': 0.015} if opening_wrist_confirmation and object_name == 'green cabinet door' else {}",1)
    compile(result,'task_33.py','exec')
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline-dir',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest=json.loads((args.baseline_dir/'MANIFEST.json').read_text());entry=manifest['tasks']['combo_33']
    original=(args.baseline_dir/entry['file']).read_bytes()
    assert hashlib.sha256(original).hexdigest()==entry['sha256']
    changed=patch_program(original.decode());freeze_manual_source(args.baseline_dir,args.output_dir)
    (args.output_dir/entry['file']).write_text(changed)
    entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured')
    (args.output_dir/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    paths=[args.output_dir/'MANIFEST.json']+[args.output_dir/e['file']for e in manifest['tasks'].values()]
    (args.output_dir/'public_source_manifest.json').write_text(json.dumps({'files':{
        p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(paths))}},indent=2)+'\n')
    (args.output_dir/'candidate_provenance.json').write_text(json.dumps(dict(
        task='combo_33',baseline_dir=str(args.baseline_dir),baseline_code_sha256=hashlib.sha256(original).hexdigest(),candidate_code_sha256=entry['sha256'],
        change='Green opening explicitly uses existing final15mm/7deg gate for early wrist confirmation across another3-step command. Other callers retain6mm default, final tolerance and40-step budget unchanged; preservev452 public front-face extraction.',
        public_api_only=True,shared_tool_changes=False,assets_changed=False,other_tasks_byte_identical=True),indent=2)+'\n')


if __name__=='__main__':main()
