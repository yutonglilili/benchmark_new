"""Allow one higher carry goal only after a no-motion low-goal IK rejection."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


def patch_program(code):
    start=code.index('\ndef combo34_try_tighter_carry(')
    end=code.index('\ndef ',start+2)
    function=code[start:end].rstrip()+'\n'
    first=function.index('    goal=tcp-.10*forward\n')
    tail=function[first:]
    assert tail.count('    try:move_hand(')==1
    assert tail.endswith('    return route,True\n')
    head=function[:first]
    tail=tail.replace('    goal=tcp-.10*forward\n','',1)
    # The original target check and no-partial-motion safety gates execute
    # independently after each goal. An accepted goal returns a fresh route.
    body=tail.removesuffix('    return route,True\n')
    changed=head+'''    low=tcp-.10*forward
    goals=[low]
    high=low.copy();high[2]=max(float(low[2]),1.05)
    if high[2]-low[2]>=.03:goals.append(high)
    for goal in goals:
'''+''.join('    '+line if line.strip() else line for line in body.splitlines(keepends=True))+'''    return route,True
'''
    result=code[:start]+changed+code[end:]
    compile(result,'task_34.py','exec')
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline-dir',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest=json.loads((args.baseline_dir/'MANIFEST.json').read_text());entry=manifest['tasks']['combo_34']
    original=(args.baseline_dir/entry['file']).read_bytes()
    assert hashlib.sha256(original).hexdigest()==entry['sha256']
    changed=patch_program(original.decode());freeze_manual_source(args.baseline_dir,args.output_dir)
    (args.output_dir/entry['file']).write_text(changed)
    entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured')
    (args.output_dir/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    paths=[args.output_dir/'MANIFEST.json']+[args.output_dir/e['file']for e in manifest['tasks'].values()]
    (args.output_dir/'public_source_manifest.json').write_text(json.dumps({'files':{
        p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(paths))}},indent=2)+'\n')
    (args.output_dir/'candidate_provenance.json').write_text(json.dumps(dict(
        task='combo_34',baseline_dir=str(args.baseline_dir),baseline_code_sha256=hashlib.sha256(original).hexdigest(),
        candidate_code_sha256=entry['sha256'],
        change='After no-motion rejection of original10cm retraction, try same XY at1.05m world height once. Preserve measured pose/contact checks, fail on partial motion, and require fresh public room route. Existing low goal remains first.',
        public_api_only=True,shared_tool_changes=False,assets_changed=False,other_tasks_byte_identical=True),indent=2)+'\n')


if __name__=='__main__':main()
