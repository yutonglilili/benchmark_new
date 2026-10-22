"""Submit the complete measured extraction goal to the public navigator."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source

HELPER='''
def combo25_base_withdraw_full_goal(goal,quaternion_xyzw,arm):
    """One checked translation; short intermediate goals can remain occupied."""
    goal=np.asarray(goal,dtype=float);q=np.asarray(quaternion_xyzw,dtype=float)
    if goal.shape!=(3,) or q.shape!=(4,) or not np.isfinite(np.r_[goal,q]).all():return False
    if not check_object_in_hand(arm=arm):return False
    tcp,actual_q=get_current_eef_pose(arm=arm);tcp=np.asarray(tcp,dtype=float)
    base,_,yaw=get_robot_position()
    if tcp.shape!=(3,) or not np.isfinite(np.r_[tcp,yaw]).all():return False
    delta=goal-tcp;distance=float(np.linalg.norm(delta[:2]))
    angle=(Rotation.from_quat(actual_q).inv()*Rotation.from_quat(q)).magnitude()
    if abs(delta[2])>.015 or angle>math.radians(7.) or distance>.40:return False
    if np.linalg.norm(delta)<=.02:return True
    c,s=math.cos(yaw),math.sin(yaw)
    try:
        result=navigate_relative(forward_m=float(c*delta[0]+s*delta[1]),
            lateral_m=float(-s*delta[0]+c*delta[1]))
    except (ValueError,RuntimeError,TimeoutError):return False
    # The unchanged navigator owns the entire swept-path/overlap checks.
    # A partial or rejected request never becomes an extraction success.
    if not result.get('success') or not check_object_in_hand(arm=arm):return False
    actual,actual_q=get_current_eef_pose(arm=arm);actual=np.asarray(actual,dtype=float)
    if actual.shape!=(3,) or not np.isfinite(actual).all():return False
    angle=(Rotation.from_quat(actual_q).inv()*Rotation.from_quat(q)).magnitude()
    return bool(np.linalg.norm(actual-goal)<=.02 and angle<=math.radians(7.))

'''


def patch_program(code):
    start=code.index('\ndef combo_withdraw_drawer_payload(');end=code.index('\ndef ',start+2)
    function=code[start:end]
    old='    if not move_tcp_with_checked_base(goal,to_wxyz(q),arm,step_m=.04,maximum_distance=.40):return False\n'
    assert function.count(old)==1
    function=function.replace(old,'    if not combo25_base_withdraw_full_goal(goal,q,arm):return False\n',1)
    result=HELPER+code[:start]+function+code[end:]
    compile(result,'task_25.py','exec')
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline-dir',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest=json.loads((args.baseline_dir/'MANIFEST.json').read_text());entry=manifest['tasks']['combo_25']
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
        task='combo_25',baseline_dir=str(args.baseline_dir),baseline_code_sha256=hashlib.sha256(original).hexdigest(),candidate_code_sha256=entry['sha256'],
        change='After existing no-motion arm failures and ineligible public clearance fallback, submit the complete bounded measured extraction translation instead of4cm subgoals. Keep unchanged public navigation sweep/overlap checks and measured pose/contact gates; no extra retreat or collision bypass.',
        public_api_only=True,shared_tool_changes=False,assets_changed=False,other_tasks_byte_identical=True),indent=2)+'\n')


if __name__=='__main__':main()
