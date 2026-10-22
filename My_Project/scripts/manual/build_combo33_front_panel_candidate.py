"""Restore public front-face extraction bypassed by the independent opener."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source

WRAPPER = '''
COMBO33_ORIGINAL_REFERENCE_OBSERVE=_validated_green_observe_door

def _validated_green_observe_door(object_name,closer=False):
    scene=COMBO33_ORIGINAL_REFERENCE_OBSERVE(object_name,closer=closer)
    if scene is None or object_name!='green cabinet door':return scene
    panel,handle=scene
    # The independent opener adapts the colour-qualified cabinet body, which
    # includes roof and sides. The composition opener already filters this
    # public cloud; the independent path must use the same front-face helper.
    face=combo_vertical_door_front(panel,handle,get_robot_position()[0][:2])
    if face is panel:return None
    return face,handle

'''


def patch_program(code):
    assert 'COMBO33_ORIGINAL_REFERENCE_OBSERVE=' not in code, 'Front-face adapter already applied'
    assert '\ndef combo_vertical_door_front(' in code
    assert '\ndef _validated_green_observe_door(' in code
    needle="\nRESULT = run_combo('combo_33', globals())\n"
    assert code.count(needle) == 1
    result=code.replace(needle,'\n'+WRAPPER+needle,1)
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
    entry=manifest['tasks']['combo_33']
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
    (args.output_dir/'candidate_provenance.json').write_text(json.dumps(dict(
        task='combo_33',baseline_dir=str(args.baseline_dir),
        baseline_code_sha256=hashlib.sha256(original).hexdigest(),candidate_code_sha256=entry['sha256'],
        change='Apply existing public vertical-front extraction to independent green opener observations, before fitting hinge. Reject unresolved whole-body fallback. Navigation retains full body geometry. Shared tools, assets, predicate, wrist gates and original2cm arc sampling unchanged.',
        public_api_only=True,shared_tool_changes=False,assets_changed=False,
        other_tasks_byte_identical=True),indent=2)+'\n')


if __name__=='__main__':main()
