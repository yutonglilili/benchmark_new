"""Refine green-door contact-following samples without changing shared tools."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source

def patch_program(code):
    start=code.index('\ndef _validated_green__swing_door_once(')
    end=code.index('\ndef ',start+2)
    function=code[start:end]
    old='''        if fine_contact and radius > 1e-06:
            step_limit = min(step_limit, 2.0 * math.asin(min(1.0, 0.02 / (2.0 * radius))))
'''
    new='''        if fine_contact and radius > 1e-06:
            # Green opening lost bilateral contact during a coarse follow
            # translation. Refine this policy's arc samples; navigator arrival
            # tolerance and physical contact still require live feedback.
            chord_limit = 0.01 if fine_opening else 0.02
            step_limit = min(step_limit, 2.0 * math.asin(min(1.0, chord_limit / (2.0 * radius))))
'''
    assert function.count(old)==1
    result=code[:start]+function.replace(old,new,1)+code[end:]
    compile(result,'task_33.py','exec')
    return result

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline-dir',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest=json.loads((args.baseline_dir/'MANIFEST.json').read_text())
    entry=manifest['tasks']['combo_33'];original=(args.baseline_dir/entry['file']).read_bytes()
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
        'task':'combo_33','baseline_dir':str(args.baseline_dir),
        'baseline_code_sha256':hashlib.sha256(original).hexdigest(),
        'candidate_code_sha256':entry['sha256'],
        'change':'Green fine-opening policy samples use1cm rather than2cm chord bound. Other fine contact and coarse modes unchanged; pose gates, navigation acceptance, physics, success criteria and public API unchanged. Actual base displacement can differ due arrival tolerance and residual correction.',
        'public_api_only':True,'shared_tool_changes':False,
        'other_tasks_byte_identical':True},indent=2)+'\n')

if __name__=='__main__':main()
