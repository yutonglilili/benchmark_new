"""Reuse tested public extraction/carry strategies before closing the source drawer."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.manual.build_combo25_arm_withdraw_candidate import patch_program as arm_withdraw
from scripts.manual.build_combo28_retreat_candidate import patch_program as compact_carry
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


def patch_program(code):
    code=arm_withdraw(code,allow_carriage=True)
    code=compact_carry(code,fold_first=True,skip_source_retreat=True,carry_forward_m=.25)
    anchor="""        if held is None:return False
        if not combo_stage('close_source_drawer',lambda:combo_fixture('task_26_close_drawerA1','drawer on the dining table','dining_room',1-held['arm'])):return False
"""
    assert code.count(anchor)==1
    code=code.replace(anchor,anchor.replace(
        "        if held is None:return False\n",
        "        if held is None:return False\n"
        "        # Fold the retained payload before the empty arm closes its source.\n"
        "        if not combo_compact_carry(held):return False\n"),1)
    code=code.replace('Withdraw retained apple from observed drawer front',
                      'Withdraw retained payload from observed drawer front')
    compile(code,'task_32.py','exec')
    return code


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline-dir',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest=json.loads((args.baseline_dir/'MANIFEST.json').read_text())
    entry=manifest['tasks']['combo_32']
    original=(args.baseline_dir/entry['file']).read_bytes()
    assert hashlib.sha256(original).hexdigest()==entry['sha256']
    code=patch_program(original.decode())
    freeze_manual_source(args.baseline_dir,args.output_dir)
    (args.output_dir/entry['file']).write_text(code)
    entry.update(sha256=hashlib.sha256(code.encode()).hexdigest(),status='unmeasured')
    (args.output_dir/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    paths=[args.output_dir/'MANIFEST.json']+[args.output_dir/e['file'] for e in manifest['tasks'].values()]
    (args.output_dir/'public_source_manifest.json').write_text(json.dumps({
        'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(set(paths))}},indent=2)+'\n')
    (args.output_dir/'candidate_provenance.json').write_text(json.dumps({
        'task':'combo_32','baseline_dir':str(args.baseline_dir),
        'baseline_code_sha256':hashlib.sha256(original).hexdigest(),
        'candidate_code_sha256':entry['sha256'],
        'change':'Reuse arm-first drawer extraction with no-motion coupled-carriage retry, then require compact verified carry before source closure. No extra source base retreat. Existing public grasp/closure and contact gates retained.',
        'public_api_only':True,'shared_tool_changes':False,
        'other_tasks_byte_identical':True},indent=2)+'\n')


if __name__=='__main__':
    main()
