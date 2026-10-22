"""Let composition inspect a visible payload after its pull helper fails."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


HELPER='''
def combo32_source_payload_visible():
    if check_object_in_hand(arm=0)or check_object_in_hand(arm=1):return False
    payload=combo_drawer_snack_geometry()
    panel=geometry_of('drawer on the dining table')
    if payload is None or panel is None:return False
    a=np.asarray(payload['points'],dtype=float);b=np.asarray(panel['points'],dtype=float)
    if any(p.ndim!=2 or p.shape[1]!=3 or len(p)<12 or not np.isfinite(p).all()for p in (a,b)):return False
    centre=np.median(a,axis=0);front=np.median(b,axis=0)
    if np.linalg.norm(centre-front)>.45:return False
    if not float(np.percentile(b[:,2],2))-.03<=centre[2]<=float(np.percentile(b[:,2],98))+.20:return False
    base,_,_=get_robot_position();direction=front[:2]-np.asarray(base)[:2]
    distance=float(np.linalg.norm(direction))
    if distance<.10:return False
    direction/=distance;side=np.array([-direction[1],direction[0]])
    delta=centre[:2]-front[:2]
    if not -.05<=float(delta@direction)<=.40:return False
    if abs(float(delta@side))>.5*float(np.ptp(b[:,:2]@side))+.04:return False
    return True

'''


def patch_program(code):
    start=code.index('\ndef combo_fixture(');end=code.index('\ndef ',start+2)
    function=code[start:end]
    old='    return bool(result and cleared)\n'
    new="""    if (not result and cleared and family=='pull'
            and label=='drawer on the dining table' and combo32_source_payload_visible()):
        # Keep the component's False result in its trace. Composition may
        # attempt the visible next action after its own public postcondition.
        position,_,yaw=get_robot_position()
        COMBO_FIXTURE_VIEWS[label]=[float(position[0]),float(position[1]),float(yaw)]
        _log('Pull component failed; empty cleared arm and visible source payload permit a pickup attempt')
        return True
    return bool(result and cleared)
"""
    assert function.count(old)==1
    result=HELPER+code[:start]+function.replace(old,new,1)+code[end:]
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
    code=patch_program(original.decode())
    freeze_manual_source(args.baseline_dir,args.output_dir)
    (args.output_dir/entry['file']).write_text(code)
    entry.update(sha256=hashlib.sha256(code.encode()).hexdigest(),status='unmeasured')
    (args.output_dir/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    paths=[args.output_dir/'MANIFEST.json']+[args.output_dir/e['file']for e in manifest['tasks'].values()]
    (args.output_dir/'public_source_manifest.json').write_text(json.dumps({
        'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(paths))}},indent=2)+'\n')
    (args.output_dir/'candidate_provenance.json').write_text(json.dumps({
        'task':'combo_32','baseline_dir':str(args.baseline_dir),
        'baseline_code_sha256':hashlib.sha256(original).hexdigest(),
        'candidate_code_sha256':entry['sha256'],
        'change':'After failed source pull and successful existing arm homing, independently inspect qualified public snack-in-open-drawer and source panel clouds. Empty hands,3D proximity/height/front-lateral association permit pickup attempt. Original component failure remains recorded; no task predicate or tool threshold access/change.',
        'public_api_only':True,'shared_tool_changes':False,
        'other_tasks_byte_identical':True},indent=2)+'\n')


if __name__=='__main__':
    main()
