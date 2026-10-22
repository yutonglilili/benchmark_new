"""Batch task28's level retained-payload translations through public navigation."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import compile_program, freeze_manual_source


HELPER = '''
def combo28_level_base_translation(position,quaternion_wxyz,arm,require_contact=True,
                                  step_m=.02,maximum_distance=.8,position_tolerance=.015,
                                  final_step_lead=0.):
    # Empty contact approaches and sub-centimetre precision retain their old
    # sampling. Only level carrying in this non-articulated receiving task
    # submits the entire displacement, which the PUBLIC navigator sweeps.
    if not require_contact or position_tolerance<.01 or final_step_lead>0.:
        return COMBO28_ORIGINAL_CHECKED_BASE(position,quaternion_wxyz,arm,
            require_contact=require_contact,step_m=step_m,maximum_distance=maximum_distance,
            position_tolerance=position_tolerance,final_step_lead=final_step_lead)
    try:
        target=np.asarray(position,dtype=float)
        desired=Rotation.from_quat(to_xyzw(quaternion_wxyz))
        if (target.shape!=(3,) or not np.isfinite(target).all()
                or not math.isfinite(step_m) or not .005<=step_m<=.08
                or not math.isfinite(maximum_distance) or not 0.<maximum_distance<=1.
                or not math.isfinite(position_tolerance) or not .01<=position_tolerance<=.015
                or not math.isfinite(final_step_lead) or final_step_lead!=0.):return False
        actual,q=get_current_eef_pose(arm=arm);actual=np.asarray(actual,dtype=float)
        if actual.shape!=(3,) or not np.isfinite(actual).all():return False
        delta=target-actual;distance=float(np.linalg.norm(delta[:2]))
        if (distance>maximum_distance or abs(float(delta[2]))>.015
                or (Rotation.from_quat(q).inv()*desired).magnitude()>math.radians(7.)
                or not check_object_in_hand(arm=arm)):return False
        if np.linalg.norm(delta)<=position_tolerance:return True
        if distance<.005:return False
        _,_,yaw=get_robot_position()
        if not math.isfinite(yaw):return False
        c,s=math.cos(yaw),math.sin(yaw)
        result=navigate_relative(forward_m=float(c*delta[0]+s*delta[1]),
                                 lateral_m=float(-s*delta[0]+c*delta[1]))
        # No fallback after a failed/partial full request. The unchanged
        # navigator brakes on loss of its verified payload contact.
        if not result.get('success') or not check_object_in_hand(arm=arm):return False
        final,final_q=get_current_eef_pose(arm=arm);final=np.asarray(final,dtype=float)
        return bool(final.shape==(3,) and np.isfinite(final).all()
            and np.linalg.norm(final-target)<=position_tolerance
            and (Rotation.from_quat(final_q).inv()*desired).magnitude()<=math.radians(7.))
    except (ValueError,RuntimeError,TypeError,TimeoutError):return False

COMBO28_ORIGINAL_CHECKED_BASE=move_tcp_with_checked_base
move_tcp_with_checked_base=combo28_level_base_translation
'''


def patch_program(code):
    marker='\nRESULT = '
    assert code.count(marker)==1
    result=code.replace(marker,'\n'+HELPER+marker)
    compile(result,'task_28.py','exec')
    return result


def build(baseline,output):
    assert not output.exists()
    assert output.resolve().is_relative_to('/data-training/lyt/outputs')
    original=compile_program('combo_28',baseline)
    changed=patch_program(original)
    freeze_manual_source(baseline,output)
    manifest=json.loads((output/'MANIFEST.json').read_text());entry=manifest['tasks']['combo_28']
    (output/entry['file']).write_text(changed)
    entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured')
    (output/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    files=[output/'MANIFEST.json']+[output/e['file']for e in manifest['tasks'].values()]
    (output/'public_source_manifest.json').write_text(json.dumps({'files':{
        p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(files))}},indent=2)+'\n')
    (output/'candidate_provenance.json').write_text(json.dumps(dict(
        task='combo_28',baseline_dir=str(baseline),baseline_code_sha256=hashlib.sha256(original.encode()).hexdigest(),
        candidate_code_sha256=entry['sha256'],other_tasks_byte_identical=True,
        public_api_only=True,shared_tool_changes=False,assets_changed=False,
        change='Submit the complete bounded level retained-payload translation once to the same public navigator instead of4/5cm stop-start subgoals. Preserve original precision/empty-hand paths, full swept collision checks, final pose/contact gates and600s deadline.'),indent=2)+'\n')
    compile_program('combo_28',output)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--baseline-dir',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True)
    a=p.parse_args();build(a.baseline_dir,a.output_dir)
