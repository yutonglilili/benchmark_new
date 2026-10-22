"""Use cropped public cabinet geometry only to choose a fresh viewing heading."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.build_combo28_relational_candidate import OBSERVER
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


def hint_observer():
    observer=OBSERVER.replace("    rgb,_=get_env_observation()\n",
        "    globals().pop('COMBO_RECEIVING_CABINET_VIEW_HINT',None)\n    rgb,_=get_env_observation()\n",1)
    observer=observer.replace(
        '        if len(xx)<4 or xx.min()<2 or xx.max()>mask.shape[1]-3:continue',
        '        if len(xx)<4:continue\n        cropped=xx.min()<2 or xx.max()>mask.shape[1]-3',1)
    old='        _PERCEPTION_LABELS[name]=pointer\n'
    new="""        if cropped:
            # This qualified fragment is only a camera-heading hint. It is
            # never returned as receiving geometry or a placement target.
            globals()['COMBO_RECEIVING_CABINET_VIEW_HINT']=np.asarray(position,dtype=float)
            continue
        _PERCEPTION_LABELS[name]=pointer
"""
    assert observer.count(old)==1
    return observer.replace(old,new,1)


HELPER='''
def combo28_observe_cabinet_from_hint(held):
    hint=globals().pop('COMBO_RECEIVING_CABINET_VIEW_HINT',None)
    if hint is None:return None
    hint=np.asarray(hint,dtype=float)
    base,_,yaw=get_robot_position();base=np.asarray(base,dtype=float)
    if hint.shape!=(3,)or base.shape!=(3,)or not np.isfinite(np.r_[hint,base,yaw]).all():return None
    delta=hint[:2]-base[:2];distance=float(np.linalg.norm(delta))
    if not .25<=distance<=3. or not check_object_in_hand(arm=held['arm']):return None
    desired=math.atan2(delta[1],delta[0])
    if abs(math.atan2(math.sin(desired-yaw),math.cos(desired-yaw)))<math.radians(10.):return None
    result=navigate_to_pose([float(base[0]),float(base[1]),desired])
    if not check_object_in_hand(arm=held['arm'])or not result.get('requested_goal_reached'):return None
    save_current_observation('combo_receiving_cabinet_hint_reobserve')
    # Only a fresh query passing the full uncropped gate can be returned.
    return combo_query('open cabinet next to microwave')

'''


def patch_program(code):
    start=code.index('\ndef combo_open_cabinet_geometry(')
    end=code.index('\ndef ',start+2)
    code=code[:start]+'\n'+hint_observer()+code[end:]
    old="""def combo_receiving_cabinet_local_view(held):
    observed=combo_query('open cabinet next to microwave')
    if observed is not None:return observed
"""
    new=old+"""    observed=combo28_observe_cabinet_from_hint(held)
    if observed is not None:return observed
"""
    assert code.count(old)==1
    result=HELPER+code.replace(old,new,1)
    compile(result,'task_28.py','exec')
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline-dir',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest=json.loads((args.baseline_dir/'MANIFEST.json').read_text())
    entry=manifest['tasks']['combo_28'];original=(args.baseline_dir/entry['file']).read_bytes()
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
        'task':'combo_28','baseline_dir':str(args.baseline_dir),
        'baseline_code_sha256':hashlib.sha256(original).hexdigest(),
        'candidate_code_sha256':entry['sha256'],
        'change':'A cropped candidate still must pass semantic, counter-overlap,3D and relative-height gates before becoming a one-shot public viewing hint. Turn toward its public3D point, then require a fresh complete receiving observation. Never use fragment as navigation docking or placement geometry.',
        'public_api_only':True,'shared_tool_changes':False,
        'other_tasks_byte_identical':True},indent=2)+'\n')


if __name__=='__main__':
    main()
