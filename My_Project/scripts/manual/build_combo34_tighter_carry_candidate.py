"""Retract a verified carry pose once before checked room-route departure."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source

HELPER = '''
def combo34_try_tighter_carry(destination, route, arm):
    """Return route and whether further checked recovery is still safe.

    A wrist fold can leave the carried body farther forward than the wrist.
    Try one short, robot-local arm retraction using the existing planner.
    This does not query collision geometry or create a successful route.
    """
    if not check_object_in_hand(arm=arm) or check_object_in_hand(arm=1-arm):return route,False
    base,_,yaw=get_robot_position()
    tcp,q=get_current_eef_pose(arm=arm)
    tcp=np.asarray(tcp,dtype=float);q=np.asarray(q,dtype=float)
    if tcp.shape!=(3,) or q.shape!=(4,) or not np.isfinite(np.r_[tcp,q,yaw]).all():return route,False
    forward=np.array([math.cos(yaw),math.sin(yaw),0.])
    reach=float(np.dot(tcp-np.asarray(base,dtype=float),forward))
    if not .20<reach<=.45 or tcp[2]<.85:return route,True
    goal=tcp-.10*forward
    try:move_hand((goal,q),arm=arm,allow_lift=True)
    except (ValueError,RuntimeError,TimeoutError):pass
    actual,actual_q=get_current_eef_pose(arm=arm)
    actual=np.asarray(actual,dtype=float)
    if actual.shape!=(3,) or not np.isfinite(actual).all():return route,False
    if not check_object_in_hand(arm=arm) or check_object_in_hand(arm=1-arm):return route,False
    angle=float((Rotation.from_quat(actual_q).inv()*Rotation.from_quat(q)).magnitude())
    if np.linalg.norm(actual-goal)<=.015 and angle<=math.radians(7.):
        return get_room_navigation_route(destination),True
    # Do not stack a base recovery on a partly executed or rotated arm move.
    if np.linalg.norm(actual-tcp)>.005 or angle>math.radians(3.):return route,False
    return route,True

'''


def patch_program(code):
    start = code.index('\ndef combo34_route_after_retained_departure(')
    end = code.index('\ndef ', start+2)
    function = code[start:end]
    needle = '    arm=arms[0]\n    for _ in range(2):\n'
    assert function.count(needle) == 1
    function = function.replace(needle, '''    arm=arms[0]
    route,verified=combo34_try_tighter_carry(destination,route,arm)
    if not verified or route.get('success'):return route
    if (route.get('failure_code')!='NO_COLLISION_FREE_ROOM_ROUTE'
            or route.get('goal_pose_collision_free')is not True):return route
    for _ in range(2):
''', 1)
    result = HELPER+code[:start]+function+code[end:]
    compile(result, 'task_34.py', 'exec')
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--baseline-dir', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest = json.loads((args.baseline_dir/'MANIFEST.json').read_text())
    entry = manifest['tasks']['combo_34']
    original = (args.baseline_dir/entry['file']).read_bytes()
    assert hashlib.sha256(original).hexdigest() == entry['sha256']
    changed = patch_program(original.decode())
    freeze_manual_source(args.baseline_dir, args.output_dir)
    (args.output_dir/entry['file']).write_text(changed)
    entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(), status='unmeasured')
    (args.output_dir/'MANIFEST.json').write_text(json.dumps(manifest, indent=2)+'\n')
    paths = [args.output_dir/'MANIFEST.json']+[args.output_dir/e['file'] for e in manifest['tasks'].values()]
    (args.output_dir/'public_source_manifest.json').write_text(json.dumps({'files':{
        p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(set(paths))}}, indent=2)+'\n')
    (args.output_dir/'candidate_provenance.json').write_text(json.dumps(dict(
        task='combo_34', baseline_dir=str(args.baseline_dir),
        baseline_code_sha256=hashlib.sha256(original).hexdigest(), candidate_code_sha256=entry['sha256'],
        change='After collision-free room goal but NO_COLLISION_FREE_ROOM_ROUTE, attempt one10cm robot-local carry retraction with unchanged public planner and measured TCP/contact gates before existing bounded departure. Partial movement stops recovery; only fresh public route query can succeed.',
        public_api_only=True, shared_tool_changes=False, assets_changed=False,
        other_tasks_byte_identical=True), indent=2)+'\n')


if __name__ == '__main__':
    main()
