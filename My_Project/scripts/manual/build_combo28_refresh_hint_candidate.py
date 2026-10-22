"""Consume newly observed cropped-cabinet hints during a public view scan."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


def patch_program(code):
    start=code.index('\ndef combo_receiving_cabinet_local_view(')
    end=code.index('\ndef ',start+2);function=code[start:end]
    # Each unsuccessful full-geometry query may have produced a fresh,
    # qualified camera-heading hint. Reuse the existing reobservation helper.
    old="""            observed=combo_query('open cabinet next to microwave')
            if observed is not None:return observed
        if widening or heading_reached:return None
"""
    new="""            observed=combo_query('open cabinet next to microwave')
            if observed is not None:return observed
            observed=combo28_observe_cabinet_from_hint(held)
            if not check_object_in_hand(arm=held['arm']):return None
            if observed is not None:return observed
        if widening or heading_reached:return None
"""
    assert function.count(old)==1
    result=code[:start]+function.replace(old,new,1)+code[end:]
    compile(result,'task_28.py','exec')
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline-dir',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest=json.loads((args.baseline_dir/'MANIFEST.json').read_text());entry=manifest['tasks']['combo_28']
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
        task='combo_28',baseline_dir=str(args.baseline_dir),baseline_code_sha256=hashlib.sha256(original).hexdigest(),candidate_code_sha256=entry['sha256'],
        change='During the existing local cabinet view scan, consume fresh qualified cropped hints using the existing heading helper after each failed full-geometry query; recheck retention before further scans. Preserve all full receiving-geometry gates and navigation semantics.',
        public_api_only=True,shared_tool_changes=False,assets_changed=False,other_tasks_byte_identical=True),indent=2)+'\n')


if __name__=='__main__':main()
