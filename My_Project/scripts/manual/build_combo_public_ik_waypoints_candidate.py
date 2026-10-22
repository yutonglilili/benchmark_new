"""Use existing public IK/joint controls after a stationary planner rejection."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import compile_program,freeze_manual_source


HELPER='''
def guidance_public_waypoint(target_pose,arm=0,allow_lift=True):
    """An agent-side waypoint helper; the public move_hand API is unchanged."""
    position,qxy=target_pose
    position=np.asarray(position,dtype=float);qxy=np.asarray(qxy,dtype=float)
    if position.shape!=(3,)or qxy.shape!=(4,)or not np.isfinite(np.r_[position,qxy]).all():return False
    try:desired=Rotation.from_quat(qxy)
    except ValueError:return False
    start,start_q=get_current_eef_pose(arm=arm)
    before=np.asarray(get_current_joint_positions(),dtype=float)
    holding=bool(check_object_in_hand(arm=arm));other=bool(check_object_in_hand(arm=1-arm))
    result=False
    try:result=move_hand((position,qxy),arm=arm,allow_lift=allow_lift)
    except (ValueError,RuntimeError,TypeError,TimeoutError):pass
    actual,actual_q=get_current_eef_pose(arm=arm)
    after=np.asarray(get_current_joint_positions(),dtype=float)
    if ((holding and not check_object_in_hand(arm=arm))
            or(other and not check_object_in_hand(arm=1-arm))):return False
    error=float(np.linalg.norm(np.asarray(actual)-position))
    angle=float((Rotation.from_quat(actual_q).inv()*desired).magnitude())
    if error<=.015 and angle<=math.radians(7.):return True
    if result:return True  # Callers retain their measured endpoint gates.
    # The Cartesian planner must have left both the TCP and controlled
    # joints stationary. Do not stack another primitive after partial motion.
    indices=range(4+6*arm,10+6*arm)
    if (before.shape!=(20,)or after.shape!=(20,)or not np.isfinite(np.r_[before,after]).all()
            or np.linalg.norm(np.asarray(actual)-np.asarray(start))>.005
            or (Rotation.from_quat(actual_q).inv()*Rotation.from_quat(start_q)).magnitude()>math.radians(3.)
            or np.max(np.abs(after[list(indices)]-before[list(indices)]))>.02
            or abs(float(after[3]-before[3]))>.002):return False
    # solve_ik + move_to_joint_positions are existing public APIs, also used
    # by the single-skill manuals. This is a manually specified waypoint,
    # not a claim that endpoint IK certifies a collision-free trajectory.
    try_move_to(position,to_wxyz(qxy),arm=arm,include_lift=bool(allow_lift and not other),
                max_steps=80,settle_steps=3)
    if ((holding and not check_object_in_hand(arm=arm))
            or(other and not check_object_in_hand(arm=1-arm))):return False
    final,final_q=get_current_eef_pose(arm=arm)
    return bool(np.linalg.norm(np.asarray(final)-position)<=.02
        and (Rotation.from_quat(final_q).inv()*desired).magnitude()<=math.radians(7.))
'''


def patch_program(code):
    tree=ast.parse(code);names={'guidance_checked_hand','guidance_body_arc_open','guidance25_checked_empty_hand'}
    nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name in names]
    lines=code.splitlines(keepends=True)
    for n in sorted(nodes,key=lambda n:n.lineno,reverse=True):
        text=''.join(lines[n.lineno-1:n.end_lineno]);assert text.count('move_hand(')==1,n.name
        lines[n.lineno-1:n.end_lineno]=[text.replace('move_hand(','guidance_public_waypoint(')]
    code=''.join(lines);tree=ast.parse(code)
    result=next(n for n in tree.body if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='RESULT'for t in n.targets))
    lines=code.splitlines(keepends=True);lines.insert(result.lineno-1,HELPER+'\n')
    code=''.join(lines);compile(code,'public_ik_waypoints','exec');return code


def build(baseline,output):
    assert not output.exists()
    assert output.resolve().is_relative_to('/data-training/lyt/outputs')
    manifest=json.loads((baseline/'MANIFEST.json').read_text());prepared={};provenance={}
    for task,entry in manifest['tasks'].items():
        original=compile_program(task,baseline);changed=patch_program(original)
        entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured')
        prepared[entry['file']]=changed;provenance[task]=dict(baseline_sha256=hashlib.sha256(original.encode()).hexdigest(),candidate_sha256=entry['sha256'])
    freeze_manual_source(baseline,output)
    for name,code in prepared.items():(output/name).write_text(code)
    (output/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    files=[output/'MANIFEST.json']+[output/name for name in prepared]
    (output/'public_source_manifest.json').write_text(json.dumps({'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(files)}},indent=2)+'\n')
    (output/'candidate_provenance.json').write_text(json.dumps(dict(baseline_dir=str(baseline),tasks=provenance,public_api_only=True,shared_tool_changes=False,assets_changed=False,change='Only explicit new policy waypoint calls use an agent-side helper: after no-motion Cartesian rejection, try existing public solve_ik/joint control and verify measured pose/contact. Public move_hand remains bound to original RPC; all physics/collision settings and600s deadline unchanged.'),indent=2)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--baseline-dir',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True);a=p.parse_args();build(a.baseline_dir,a.output_dir)
