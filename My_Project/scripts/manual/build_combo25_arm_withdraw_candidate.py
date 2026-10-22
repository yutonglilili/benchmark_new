"""Isolate a public arm-first drawer extraction before any base retreat."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source
import textwrap


ARM_WITHDRAW = '''
    # Extract along the observed drawer front with the arm first. A short
    # base goal may still be inside the conservative tabletop projection.
    # Keep lift fixed until the object has cleared the observed front.
    try:
        move_hand((goal,q),arm=arm,allow_lift=False)
    except TimeoutError:
        pass
    actual,actual_q=get_current_eef_pose(arm=arm)
    actual=np.asarray(actual,dtype=float)
    if not check_object_in_hand(arm=arm):return False
    error=(Rotation.from_quat(actual_q).inv()*Rotation.from_quat(q)).magnitude()
    if np.linalg.norm(actual-goal)<=.02 and error<=math.radians(7.):return True
    # The old bounded base fallback is only eligible when arm planning
    # left the measured grasp pose unchanged. Do not stack motions after
    # a partly executed or unexpectedly rotated extraction.
    if np.linalg.norm(actual-tcp)>.005 or error>math.radians(3.):return False
'''


def patch_program(code, *, allow_carriage=False):
    start=code.index('\ndef combo_withdraw_drawer_payload(')
    end=code.index('\ndef ',start+2)
    function=code[start:end]
    old='    if not move_tcp_with_checked_base(goal,to_wxyz(q),arm,step_m=.04,maximum_distance=.40):return False\n'
    assert function.count(old)==1
    block=ARM_WITHDRAW
    if allow_carriage:
        block=block.replace('    # Keep lift fixed until the object has cleared the observed front.\n',
            '    # Keep the same TCP goal height; try fixed carriage first, then\n'
            '    # the existing coupled-carriage planner only after no motion.\n')
        block=block.replace('allow_lift=False','allow_lift=allow_lift')
        block='\n    for allow_lift in (False,True):\n'+textwrap.indent(block.strip('\n')+'\n','    ')
    function=function.replace(old,block+old,1)
    result=code[:start]+function+code[end:]
    compile(result,'task_25.py','exec')
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline-dir',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    parser.add_argument('--allow-carriage',action='store_true')
    args=parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest=json.loads((args.baseline_dir/'MANIFEST.json').read_text())
    entry=manifest['tasks']['combo_25']
    original=(args.baseline_dir/entry['file']).read_bytes()
    assert hashlib.sha256(original).hexdigest()==entry['sha256']
    result=patch_program(original.decode(),allow_carriage=args.allow_carriage)
    freeze_manual_source(args.baseline_dir, args.output_dir)
    (args.output_dir/entry['file']).write_text(result)
    entry.update(sha256=hashlib.sha256(result.encode()).hexdigest(),status='unmeasured')
    (args.output_dir/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    paths=[args.output_dir/'MANIFEST.json']+[args.output_dir/e['file']for e in manifest['tasks'].values()]
    (args.output_dir/'public_source_manifest.json').write_text(json.dumps({
        'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(paths))}},indent=2)+'\n')
    (args.output_dir/'candidate_provenance.json').write_text(json.dumps({
        'task':'combo_25','baseline_dir':str(args.baseline_dir),
        'baseline_code_sha256':hashlib.sha256(original).hexdigest(),
        'candidate_code_sha256':entry['sha256'],
        'change':'Fixed-lift arm extraction along observed drawer front before existing base fallback; measured pose/contact gates',
        'coupled_carriage_retry_on_no_motion_only':args.allow_carriage,
        'other_task_programs':'byte-identical to baseline; no score inherited',
        'public_api_only':True},indent=2)+'\n')


if __name__=='__main__':
    main()
