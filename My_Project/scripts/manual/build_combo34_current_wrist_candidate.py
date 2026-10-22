"""Keep the transported drink's measured wrist for a top-down bin release."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


def patch_program(code):
    node = next(n for n in ast.parse(code).body
                if isinstance(n, ast.FunctionDef) and n.name == 'combo_deliver')
    body = ast.get_source_segment(code, node)
    anchor = "    options={}\n    if name=='desk'"
    assert body.count(anchor) == 1
    replacement = """    options={}
    if name=='trash can':
        # Navigation changes the held wrist's world heading. Keep its current
        # measured orientation instead of unwinding back to the pickup yaw.
        # The original grasp frame remains the source-cloud reference.
        _,current_q=get_current_eef_pose(arm=held['arm'])
        held['placement_quaternion_wxyz']=to_wxyz(current_q)
        options['strict_orientation']=True
    if name=='desk'"""
    lines = code.splitlines(keepends=True)
    lines[node.lineno-1:node.end_lineno] = [body.replace(anchor, replacement)+'\n']
    changed = ''.join(lines)
    compile(changed, 'task_34.py', 'exec')
    return changed


def build(baseline, output):
    assert not output.exists()
    assert output.resolve().is_relative_to('/data-training/lyt/outputs')
    original = (baseline/'task_34.py').read_text()
    changed = patch_program(original)
    freeze_manual_source(baseline, output)
    (output/'task_34.py').write_text(changed)
    manifest = json.loads((output/'MANIFEST.json').read_text())
    manifest['tasks']['combo_34'].update(
        sha256=hashlib.sha256(changed.encode()).hexdigest(), status='unmeasured')
    (output/'MANIFEST.json').write_text(json.dumps(manifest, indent=2)+'\n')
    files = [output/'MANIFEST.json']+[output/e['file'] for e in manifest['tasks'].values()]
    (output/'public_source_manifest.json').write_text(json.dumps(
        {'files': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(set(files))}}, indent=2)+'\n')
    (output/'candidate_provenance.json').write_text(json.dumps({
        'task': 'combo_34', 'baseline_dir': str(baseline),
        'baseline_code_sha256': hashlib.sha256(original.encode()).hexdigest(),
        'candidate_code_sha256': hashlib.sha256(changed.encode()).hexdigest(),
        'change': 'Trashcan release retains measured transported wrist; original grasp/cloud frame and lift planning remain unchanged.',
        'public_api_only': True, 'shared_tools_changed': False,
        'assets_changed': False, 'predicates_changed': False, 'native_success_unproven': True,
    }, indent=2)+'\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--baseline-dir', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    build(args.baseline_dir, args.output_dir)
