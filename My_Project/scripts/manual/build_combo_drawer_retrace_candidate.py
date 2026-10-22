"""Reverse a pitched lip-crossing entry for drawer payloads before withdrawal."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source

def patch_program(code):
    old="            if name=='apple' and not combo_retrace_drawer_entry(held,pregrasp,q):return None"
    new="            if (name=='apple' or lip_obstructs) and not combo_retrace_drawer_entry(held,pregrasp,q):return None"
    assert code.count(old)==1
    changed=code.replace(old,new,1)
    changed=changed.replace('            # a purely horizontal pull can drag the apple into the lip.',
        '            # a purely horizontal pull can drag the payload into the lip.',1)
    compile(changed,'task_32.py','exec')
    return changed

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
        'change':'When existing public geometry selects pitched entry because lip_obstructs, reuse the already-defined checked reverse-entry motion before horizontal withdrawal. Apple and unobstructed snack behavior remain. No task geometry truth or new tool capability.',
        'public_api_only':True,'shared_tool_changes':False,
        'other_tasks_byte_identical':True},indent=2)+'\n')

if __name__=='__main__':main()
