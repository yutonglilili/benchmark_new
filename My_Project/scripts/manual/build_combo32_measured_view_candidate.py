"""Restore a measured drawer working lift after the empty-arm cleanup."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source

HELPER='''
COMBO_FIXTURE_LIFTS={}

def combo32_measured_lift():
    joints=np.asarray(get_current_joint_positions(),dtype=float)
    if joints.shape!=(20,)or not np.isfinite(joints).all():return None
    value=float(joints[3])
    # Clamp only endpoint measurement noise, never invent a working height.
    return float(np.clip(value,0.,.46)) if -.0001<=value<=.4601 else None

def combo32_restore_source_view():
    target=COMBO_FIXTURE_LIFTS.get('drawer on the dining table')
    if target is None or not np.isfinite(target)or not 0.<=target<=.46:return False
    if check_object_in_hand(arm=0)or check_object_in_hand(arm=1):return False
    if move_lift(target)is False:return False
    save_current_observation('combo_source_drawer_restored_measured_view')
    return True

'''

def patch_fixture(function):
    needle='    if open_gripper(arm=arm) is False:return False\n'
    assert function.count(needle)==1
    function=function.replace(needle,"""    source_lift=None
    if result and family=='pull' and label=='drawer on the dining table':
        source_lift=combo32_measured_lift()
        if source_lift is None:return False
"""+needle,1)
    needle='        COMBO_FIXTURE_VIEWS[label]=working_view\n'
    assert function.count(needle)==1
    function=function.replace(needle,needle+"        if source_lift is not None:COMBO_FIXTURE_LIFTS[label]=source_lift\n",1)
    needle="        _log('Pull component failed; empty cleared arm and visible source payload permit a pickup attempt')\n"
    assert function.count(needle)==1
    function=function.replace(needle,"""        source_lift=combo32_measured_lift()
        if source_lift is None:return False
        COMBO_FIXTURE_LIFTS[label]=source_lift
"""+needle,1)
    return function

def patch_program(code):
    start=code.index('\ndef combo_fixture(');end=code.index('\ndef ',start+2)
    function=patch_fixture(code[start:end])
    result=code[:start]+function+code[end:]
    needle="""        # Opening left a qualified public view of the payload and drawer.
        # Keep that measured approach instead of raising the camera and
        # redocking on a different edge before the first pickup attempt.
        save_current_observation('combo_source_drawer_retained_pickup_view')
"""
    assert result.count(needle)==1
    result=result.replace(needle,"""        # Cleanup can raise the shared camera carriage. Restore the measured
        # successful opening view before the first fresh pickup observation.
        if not combo32_restore_source_view():return False
""",1)
    result=HELPER+result
    compile(result,'task_32.py','exec')
    return result

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline-dir',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest=json.loads((args.baseline_dir/'MANIFEST.json').read_text())
    entry=manifest['tasks']['combo_32'];original=(args.baseline_dir/entry['file']).read_bytes()
    assert hashlib.sha256(original).hexdigest()==entry['sha256']
    changed=patch_program(original.decode())
    freeze_manual_source(args.baseline_dir,args.output_dir)
    (args.output_dir/entry['file']).write_text(changed)
    entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured')
    (args.output_dir/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    paths=[args.output_dir/'MANIFEST.json']+[args.output_dir/e['file']for e in manifest['tasks'].values()]
    (args.output_dir/'public_source_manifest.json').write_text(json.dumps({'files':{
        p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(paths))}},indent=2)+'\n')
    (args.output_dir/'candidate_provenance.json').write_text(json.dumps({
        'task':'combo_32','baseline_dir':str(args.baseline_dir),
        'baseline_code_sha256':hashlib.sha256(original).hexdigest(),
        'candidate_code_sha256':entry['sha256'],
        'change':'Cache measured joint4 before successful source-drawer cleanup; after cleared empty arms restore it through public move_lift before a fresh pickup query. Failed-component public recovery caches the currently qualified view. No fixed world coordinates or task state.',
        'public_api_only':True,'shared_tool_changes':False,
        'other_tasks_byte_identical':True},indent=2)+'\n')

if __name__=='__main__':main()
