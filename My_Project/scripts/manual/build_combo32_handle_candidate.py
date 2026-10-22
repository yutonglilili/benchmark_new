"""Use a qualified public pointer with a short drawer-handle segmentation noun."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


HANDLE_OBSERVER = '''
COMBO32_ORIGINAL_GEOMETRY=geometry_of

def geometry_of(name,support_name=None):
    if 'drawer' in name and name.endswith(' handle'):
        try:
            rgb,_=get_env_observation()
            # The task phrase identifies which drawer. Segmentation uses the
            # ordinary visual noun, with the unchanged public score gate.
            mask=select_visible_mask('handle of the '+name[:-7],
                verify_point=True,text_prompt='drawer handle',rgb=rgb)
            if mask is not None:
                position,quaternion,extent,points,_=get_object_pose(name,
                    return_bbox_extent=True,mask=mask)
                if position is not None and points is not None and len(points)>=4:
                    points=np.asarray(points,dtype=float)
                    if np.isfinite(points).all():
                        return dict(name=name,position=np.asarray(position,dtype=float),
                            quaternion_wxyz=np.asarray(quaternion,dtype=float),
                            extent=None if extent is None else np.asarray(extent,dtype=float),
                            points=points,approximate=False)
        except (ValueError,RuntimeError) as error:
            _log(f'Qualified drawer-handle observation unavailable: {error}')
    return COMBO32_ORIGINAL_GEOMETRY(name,support_name=support_name)

'''


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline-dir',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest=json.loads((args.baseline_dir/'MANIFEST.json').read_text())
    entry=manifest['tasks']['combo_32']
    original=(args.baseline_dir/entry['file']).read_bytes()
    assert hashlib.sha256(original).hexdigest()==entry['sha256']
    marker="\nRESULT = run_combo('combo_32', globals())"
    code=original.decode()
    assert code.count(marker)==1
    code=code.replace(marker,'\n'+HANDLE_OBSERVER+marker,1)
    compile(code,'task_32.py','exec')
    freeze_manual_source(args.baseline_dir,args.output_dir)
    (args.output_dir/entry['file']).write_text(code)
    entry.update(sha256=hashlib.sha256(code.encode()).hexdigest(),status='unmeasured')
    (args.output_dir/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    paths=[args.output_dir/'MANIFEST.json']+[args.output_dir/e['file'] for e in manifest['tasks'].values()]
    (args.output_dir/'public_source_manifest.json').write_text(json.dumps({
        'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(set(paths))}},indent=2)+'\n')
    (args.output_dir/'candidate_provenance.json').write_text(json.dumps({
        'task':'combo_32','baseline_dir':str(args.baseline_dir),
        'baseline_code_sha256':hashlib.sha256(original).hexdigest(),
        'candidate_code_sha256':entry['sha256'],
        'change':'Qualified public drawer-handle pointing plus same-frame drawer handle text mask; original panel-compatibility/score/motion gates unchanged.',
        'public_api_only':True,'shared_tool_changes':False,
        'other_tasks_byte_identical':True},indent=2)+'\n')


if __name__=='__main__':
    main()
