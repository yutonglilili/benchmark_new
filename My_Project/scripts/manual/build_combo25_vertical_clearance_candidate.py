"""Try a measured upward exit after a retraced apple's horizontal plan fails."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source

HELPER = '''
def combo25_raise_retraced_payload(held, source, fixture):
    """Return None if ineligible; once a move is attempted, fail closed.

    A successful reverse entry may already put the fruit above the drawer.
    A further horizontal arm retraction can be infeasible. Use the fitted
    public sphere and measured TCP frame to check an upward clearance exit.
    This is an estimated retained shape, not an object-truth observation.
    """
    model=source.get('combo_public_sphere')
    if not held.get('entry_retraced') or model is None:return None
    arm=held['arm']
    if not check_object_in_hand(arm=arm):return False
    points=np.asarray(fixture['points'],dtype=float)
    if points.ndim!=2 or points.shape[1]!=3 or len(points)<24 or not np.isfinite(points).all():return None
    centre=np.asarray(model['centre'],dtype=float)
    radius=float(model['radius']);residual=float(model['residual'])
    if centre.shape!=(3,) or not np.isfinite(centre).all():return None
    if not np.isfinite([radius,residual]).all() or not .02<=radius<=.06 or not 0.<=residual<=.004:return None
    grasp,grasp_q=held['grasp']
    local=Rotation.from_quat(to_xyzw(grasp_q)).inv().apply(centre-np.asarray(grasp,dtype=float))
    if np.linalg.norm(local)>radius+.015:return None
    tcp,q=get_current_eef_pose(arm=arm)
    tcp=np.asarray(tcp,dtype=float);rotation=Rotation.from_quat(q)
    current_centre=tcp+rotation.apply(local)
    roof=float(np.max(points[:,2]))
    noise=max(.003,2.*residual)
    # Do not try to lift through a roof while the inferred body is still
    # under it. This fallback is only for an already retraced, clear body.
    if current_centre[2]-radius<=roof+noise:return None
    rise=max(0.,roof+radius+.03+noise-current_centre[2])
    if rise>.12:return None
    if rise<.005:return True
    goal=tcp.copy();goal[2]+=rise
    try:move_hand((goal,np.asarray(q,dtype=float)),arm=arm,allow_lift=True)
    except (ValueError,RuntimeError,TimeoutError):pass
    actual,actual_q=get_current_eef_pose(arm=arm)
    actual=np.asarray(actual,dtype=float)
    if not check_object_in_hand(arm=arm):return False
    actual_rotation=Rotation.from_quat(actual_q)
    bottom=float((actual+actual_rotation.apply(local))[2]-radius)
    angle=float((actual_rotation.inv()*rotation).magnitude())
    return bool(np.linalg.norm(actual-goal)<=.015 and angle<=math.radians(7.)
        and bottom>=roof+.02+noise)

'''


def patch_program(code):
    needle="    adjusted['position']=position\n    return adjusted\n"
    assert code.count(needle) == 1
    code = code.replace(needle, "    adjusted['position']=position\n    adjusted['combo_public_sphere']={'centre':centre.copy(),'radius':math.sqrt(radius_squared),'residual':residual}\n    return adjusted\n", 1)
    needle="            if name=='apple' and not combo_retrace_drawer_entry(held,pregrasp,q):return None\n"
    assert code.count(needle) == 1
    code = code.replace(needle, needle+"            held['entry_retraced']=name=='apple'\n", 1)
    needle="    if not move_tcp_with_checked_base(goal,to_wxyz(q),arm,step_m=.04,maximum_distance=.40):return False\n"
    assert code.count(needle) == 1
    code = code.replace(needle, "    clearance=combo25_raise_retraced_payload(held,source,fixture)\n    if clearance is not None:return clearance\n"+needle, 1)
    code = HELPER + code
    compile(code, 'task_25.py', 'exec')
    return code


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--baseline-dir', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest = json.loads((args.baseline_dir/'MANIFEST.json').read_text())
    entry = manifest['tasks']['combo_25']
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
        task='combo_25', baseline_dir=str(args.baseline_dir),
        baseline_code_sha256=hashlib.sha256(original).hexdigest(), candidate_code_sha256=entry['sha256'],
        change='After two horizontal planning failures with no motion, allow a bounded upward clearance plan only for a successfully retraced public sphere model already above the observed drawer roof. Check actual TCP, retained contact and model clearance; an attempted failed move stops further fallback.',
        public_api_only=True, shared_tool_changes=False, assets_changed=False,
        other_tasks_byte_identical=True), indent=2)+'\n')


if __name__ == '__main__':
    main()
