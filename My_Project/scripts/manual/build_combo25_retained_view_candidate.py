"""Freeze a public compensated-carriage observation strategy for combo25."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import compile_program,freeze_manual_source


def patch_program(code):
    node=next(n for n in ast.parse(code).body if isinstance(n,ast.FunctionDef)and n.name=='guidance25_extract_with_other_hand')
    lines=code.splitlines(keepends=True);body=''.join(lines[node.lineno-1:node.end_lineno])
    old="    source=combo_grasp_geometry('apple')"
    assert body.count(old)==1
    body=body.replace(old,'    source=guidance25_visible_apple_retaining_drawer(fixture_arm)',1)
    lines[node.lineno-1:node.end_lineno]=[body];result=''.join(lines)
    helper=Path(__file__).with_name('combo25_retained_view_public.py').read_text()
    entry=next(n for n in ast.parse(result).body if isinstance(n,ast.Assign)
               and any(isinstance(t,ast.Name)and t.id=='RESULT'for t in n.targets))
    lines=result.splitlines(keepends=True);lines.insert(entry.lineno-1,helper+'\n\n')
    result=''.join(lines);compile(result,'retained_camera_view','exec');return result


def build(baseline,output):
    assert not output.exists()and output.resolve().is_relative_to('/data-training/lyt/outputs')
    original=compile_program('combo_25',baseline);changed=patch_program(original)
    freeze_manual_source(baseline,output)
    manifest=json.loads((output/'MANIFEST.json').read_text());entry=manifest['tasks']['combo_25']
    (output/entry['file']).write_text(changed)
    entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured')
    (output/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    files=[output/'MANIFEST.json']+[output/e['file']for e in manifest['tasks'].values()]
    (output/'public_source_manifest.json').write_text(json.dumps({'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(files))}},indent=2)+'\n')
    (output/'candidate_provenance.json').write_text(json.dumps(dict(task='combo_25',baseline_dir=str(baseline),baseline_code_sha256=hashlib.sha256(original.encode()).hexdigest(),candidate_code_sha256=entry['sha256'],other_tasks_byte_identical=True,public_api_only=True,shared_tool_changes=False,assets_changed=False,change='When the apple is not visible while holding the drawer open, raise the carriage in at most three6cm compensated lift/arm joint commands; preserve the observed fixture TCP, other arm and gripper commands, then acquire fresh public apple geometry. Stop on contact loss or measured TCP drift. Keep vertical extraction and all formal predicates.'),indent=2)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--baseline-dir',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True);a=p.parse_args();build(a.baseline_dir,a.output_dir)
