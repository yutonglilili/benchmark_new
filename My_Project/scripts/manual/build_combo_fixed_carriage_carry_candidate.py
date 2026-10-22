"""Reuse fixed-carriage carry planning for any held object after no-motion failure."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


def patch_program(code):
    start=code.index('\ndef combo_compact_carry_arm_only(')
    end=code.index('\ndef ',start+2)
    function=code[start:end]
    marker="                        if held.get('source_geometry',{}).get('name')=='biscuit box':\n"
    assert function.count(marker)==1
    a=function.index(marker)
    b=function.index('                            partial=(start+endpoint)/2.\n',a)
    lines=function[a:b].splitlines(keepends=True)
    assert lines[0]==marker
    assert 'combo_biscuit_fixed_carry(endpoint,q,arm)'in ''.join(lines)
    # Lift the existing fixed-carriage attempt and unchanged-pose checks
    # outside the object-name condition. Keep biscuit's partial-fold recovery.
    general=''.join(line[4:] if line.startswith('    ') else line for line in lines[1:])
    function=function[:a]+'''                        # A coupled-carriage rejection need not invalidate
                        # the same endpoint at the current carriage height.
'''+general+marker+function[b:]
    result=code[:start]+function+code[end:]
    result=result.replace('combo_biscuit_fixed_carry','combo_fixed_carriage_carry')
    compile(result,'manual-fixed-carriage-carry','exec')
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline-dir',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    parser.add_argument('--task',default='combo_25')
    args=parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest=json.loads((args.baseline_dir/'MANIFEST.json').read_text());entry=manifest['tasks'][args.task]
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
        task=args.task,baseline_dir=str(args.baseline_dir),baseline_code_sha256=hashlib.sha256(original).hexdigest(),candidate_code_sha256=entry['sha256'],
        change='After a coupled carry plan fails without measured movement, reuse existing fixed-carriage public move_hand planning and measured pose/contact gates for all held objects. Rename generic helper. Biscuit partial-fold recovery remains object-specific; no joint-only bypass or collision-rule change.',
        public_api_only=True,shared_tool_changes=False,assets_changed=False,other_tasks_byte_identical=True),indent=2)+'\n')


if __name__=='__main__':main()
