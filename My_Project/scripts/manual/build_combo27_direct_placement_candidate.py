"""Compare public direct IK control with Cartesian trajectory planning for placement.

This changes a manual policy only. Direct joint control is a public capability;
it does not supply a collision-free-path guarantee. No planner settings change.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


HELPER = '''
def combo27_direct_placement(target_pose,arm=0,allow_lift=True):
    # Public IK and direct joint execution, with bounded increments and live
    # retention/pose checks. This primitive has no collision-free-path guarantee.
    if not check_object_in_hand(arm=arm):return False
    target,target_q=map(lambda x:np.asarray(x,dtype=float),target_pose)
    if target.shape!=(3,) or target_q.shape!=(4,) or not np.isfinite(np.r_[target,target_q]).all():return False
    start,start_q=get_current_eef_pose(arm=arm)
    start=np.asarray(start,dtype=float)
    initial=Rotation.from_quat(start_q)
    delta=initial.inv()*Rotation.from_quat(target_q)
    count=max(1,int(math.ceil(np.linalg.norm(target-start)/.04)),
        int(math.ceil(delta.magnitude()/math.radians(8.))))
    if count>24:return False
    for i in range(1,count+1):
        if not check_object_in_hand(arm=arm):return False
        fraction=i/count
        position=start+fraction*(target-start)
        quaternion=(initial*Rotation.from_rotvec(fraction*delta.as_rotvec())).as_quat()
        current=np.asarray(get_current_joint_positions(),dtype=float)
        try:
            goal=np.asarray(solve_ik(position,to_wxyz(quaternion),arm=arm,
                include_lift=allow_lift),dtype=float)
        except (RuntimeError,ValueError):return False
        other=slice(10,16) if arm==0 else slice(4,10)
        active=slice(4,10) if arm==0 else slice(10,16)
        if (goal.shape!=(20,) or not np.isfinite(goal).all()
                or np.max(np.abs(goal[other]-current[other]))>1e-5
                or abs(goal[3]-current[3])>.03
                or np.max(np.abs(goal[active]-current[active]))>.35):return False
        move_to_joint_positions(goal,max_steps=40,settle_steps=3)
        if not check_object_in_hand(arm=arm):return False
        actual,actual_q=get_current_eef_pose(arm=arm)
        if (np.linalg.norm(np.asarray(actual)-position)>.015
                or (Rotation.from_quat(actual_q).inv()*Rotation.from_quat(quaternion)).magnitude()>math.radians(7.)):return False
    return True

'''


def placement_helper(joint_steps=40, retry_steps=0):
    if not 1 <= joint_steps <= 40 or not 0 <= retry_steps <= 20:
        raise ValueError('Joint steps must be1..40 and retry steps0..20')
    if joint_steps == 40 and retry_steps == 0:
        return HELPER
    old='''        move_to_joint_positions(goal,max_steps=40,settle_steps=3)
        if not check_object_in_hand(arm=arm):return False
        actual,actual_q=get_current_eef_pose(arm=arm)
        if (np.linalg.norm(np.asarray(actual)-position)>.015
                or (Rotation.from_quat(actual_q).inv()*Rotation.from_quat(quaternion)).magnitude()>math.radians(7.)):return False
'''
    budgets=(joint_steps,retry_steps) if retry_steps else (joint_steps,)
    new=f'''        for step_budget in {budgets!r}:
            move_to_joint_positions(goal,max_steps=step_budget,settle_steps=3)
            if not check_object_in_hand(arm=arm):return False
            actual,actual_q=get_current_eef_pose(arm=arm)
            if (np.linalg.norm(np.asarray(actual)-position)<=.015
                    and (Rotation.from_quat(actual_q).inv()*Rotation.from_quat(quaternion)).magnitude()<=math.radians(7.)):break
        else:return False
'''
    assert HELPER.count(old)==1
    return HELPER.replace(old,new,1)


def patch_program(code, *, joint_steps=40, retry_steps=0, central_first=False):
    if central_first:
        old='''    used_nearer=False
    result=False
    if target=='pink storage box':
        result=combo27_try_nearer_bin(held,held.get('source_geometry') or geometry,destination)
        used_nearer=bool(result)
        if not result and not check_object_in_hand(arm=held['arm']):return False
    if not result:
        result=place_held(held,held.get('source_geometry') or geometry,
            destination['points'],top_down=True,clearance=.10,**placement)
'''
        new='''    # Direct IK can now attempt the observed central landing point.
    # Avoid a deliberately nearer-edge release followed by a full regrasp.
    result=place_held(held,held.get('source_geometry') or geometry,
        destination['points'],top_down=True,clearance=.10,**placement)
'''
        assert code.count(old)==1
        code=code.replace(old,new,1)
        for name in ('combo27_try_nearer_bin','combo27_nearer_bin_target'):
            start=code.index('\ndef '+name+'(')
            end=code.index('\ndef ',start+2)
            code=code[:start]+code[end:]
    start = code.index('\ndef place_held(')
    end = code.index('\ndef ', start + 2)
    function = code[start:end]
    assert 'def placement_move_hand' not in function
    function = function.replace('move_hand(', 'placement_move_hand(')
    anchor = "    arm = held['arm']\n"
    assert function.count(anchor) == 1
    function = function.replace(anchor, anchor + '''    def placement_move_hand(target_pose,arm=arm,allow_lift=True):
        if source.get('name')=='banana':
            return combo27_direct_placement(target_pose,arm,allow_lift)
        return move_hand(target_pose,arm=arm,allow_lift=allow_lift)
''', 1)
    result = code[:start] + '\n' + placement_helper(joint_steps,retry_steps) + function + code[end:]
    compile(result, 'task_27.py', 'exec')
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--baseline-dir', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--joint-steps', type=int, default=40)
    parser.add_argument('--retry-steps', type=int, default=0)
    parser.add_argument('--central-first', action='store_true')
    args = parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest = json.loads((args.baseline_dir/'MANIFEST.json').read_text())
    entry = manifest['tasks']['combo_27']
    original = (args.baseline_dir/entry['file']).read_bytes()
    assert hashlib.sha256(original).hexdigest() == entry['sha256']
    changed = patch_program(original.decode(),joint_steps=args.joint_steps,
                            retry_steps=args.retry_steps,central_first=args.central_first)
    freeze_manual_source(args.baseline_dir, args.output_dir)
    (args.output_dir/entry['file']).write_text(changed)
    entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(), status='unmeasured')
    if args.central_first:
        entry['candidate_strategy']='central_with_bounded_regrasp'
    (args.output_dir/'MANIFEST.json').write_text(json.dumps(manifest, indent=2)+'\n')
    paths = [args.output_dir/'MANIFEST.json'] + [args.output_dir/e['file'] for e in manifest['tasks'].values()]
    (args.output_dir/'public_source_manifest.json').write_text(json.dumps({
        'files': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(set(paths))}}, indent=2)+'\n')
    (args.output_dir/'candidate_provenance.json').write_text(json.dumps({
        'task': 'combo_27', 'baseline_dir': str(args.baseline_dir),
        'baseline_code_sha256': hashlib.sha256(original).hexdigest(),
        'candidate_code_sha256': entry['sha256'],
        'change': 'Banana placement uses public IK + direct joint execution in bounded pose/joint increments with contact/endpoint checks. No collision-free-path guarantee or tool change.',
        'joint_steps':args.joint_steps,'retry_steps':args.retry_steps,
        'central_first':args.central_first,
        'public_api_only': True, 'other_tasks_byte_identical': True}, indent=2)+'\n')


if __name__ == '__main__':
    main()
