"""Obtain a complete public microwave view before the single-skill opener."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


HELPER='''
def combo29_full_front_view():
    for attempt in range(4):
        if check_object_in_hand(arm=0)or check_object_in_hand(arm=1):return False
        rgb,_=get_env_observation()
        mask=select_visible_mask('microwave',verify_point=True,text_prompt='microwave',rgb=rgb)
        if mask is None:return False
        mask=np.asarray(mask,dtype=bool)
        if mask.shape!=np.asarray(rgb).shape[:2]:return False
        yy,xx=np.nonzero(mask)
        if len(xx)<12:return False
        if xx.min()>=2 and xx.max()<=mask.shape[1]-3 and yy.min()>=2 and yy.max()<=mask.shape[0]-3:
            save_current_observation('combo_microwave_complete_front_view')
            return True
        if attempt==3:return False
        if not navigate_relative(forward_m=-.15).get('success'):return False
    return False

'''


def patch_program(code):
    old="        save_current_observation('combo_microwave_opening_high_view' if opening else 'combo_microwave_close_working_view')"
    new="""        # A close body dock can crop the initial panel and fool handle
        # localisation. Obtain a complete public view before the component
        # caches its geometry and performs its own contact approach.
        if opening and not combo29_full_front_view():return False
        save_current_observation('combo_microwave_opening_front_view' if opening else 'combo_microwave_close_working_view')"""
    assert code.count(old)==1
    result=HELPER+code.replace(old,new,1)
    compile(result,'task_29.py','exec')
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline-dir',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest=json.loads((args.baseline_dir/'MANIFEST.json').read_text())
    entry=manifest['tasks']['combo_29'];original=(args.baseline_dir/entry['file']).read_bytes()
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
        'task':'combo_29','baseline_dir':str(args.baseline_dir),
        'baseline_code_sha256':hashlib.sha256(original).hexdigest(),
        'candidate_code_sha256':entry['sha256'],
        'change':'Before opening component caches panel/handle, require full public microwave mask inside camera borders. At most three empty-robot15cm checked retreats, fresh frames and same semantic selection. Closing unchanged; no tool, physics or predicate changes.',
        'public_api_only':True,'shared_tool_changes':False,
        'other_tasks_byte_identical':True},indent=2)+'\n')


if __name__=='__main__':
    main()
