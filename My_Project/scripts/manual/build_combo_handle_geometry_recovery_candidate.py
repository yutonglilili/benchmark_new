"""Continue public mask selection after documented degenerate-geometry errors."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source

def patch_program(code):
    start=code.index('\ndef combo_blue_handle_candidates(')
    end=code.index('\ndef ',start+2)
    function=code[start:end]
    old='        position,q,extent,points,_=get_object_pose(name,return_bbox_extent=True,mask=mask)\n'
    new='''        try:
            position,q,extent,points,_=get_object_pose(name,return_bbox_extent=True,mask=mask)
        except RuntimeError as error:
            # The public tool documents geometry exceptions. An unresolved
            # candidate is not a handle and must not abort the whole search.
            message=str(error)
            if 'Qhull' not in message and 'fewer than four inlier' not in message:raise
            _log('Skip candidate with unresolved public point-cloud geometry')
            continue
'''
    assert function.count(old)==1
    result=code[:start]+function.replace(old,new,1)+code[end:]
    compile(result,'manual-candidate','exec')
    return result

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline-dir',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    parser.add_argument('--task',choices=['combo_33'],required=True)
    args=parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest=json.loads((args.baseline_dir/'MANIFEST.json').read_text())
    entry=manifest['tasks'][args.task]
    original=(args.baseline_dir/entry['file']).read_bytes()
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
        'task':args.task,'baseline_dir':str(args.baseline_dir),
        'baseline_code_sha256':hashlib.sha256(original).hexdigest(),
        'candidate_code_sha256':entry['sha256'],
        'change':'Skip only documented Qhull/fewer-than-four-inlier geometry failures in public handle-mask candidate projection. Preserve confidence, frame, handle/panel matching and motion gates. Unexpected runtime errors still propagate.',
        'public_api_only':True,'shared_tool_changes':False,
        'other_tasks_byte_identical':True},indent=2)+'\n')

if __name__=='__main__':main()
