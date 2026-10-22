"""Append a reviewed public policy extension before the frozen entry point."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import compile_program,freeze_manual_source


def patch_program(code,extension):
    tree=ast.parse(code)
    entry=next(n for n in tree.body if isinstance(n,ast.Assign)
               and any(isinstance(t,ast.Name)and t.id=='RESULT'for t in n.targets))
    lines=code.splitlines(keepends=True);lines.insert(entry.lineno-1,extension+'\n\n')
    result=''.join(lines);compile(result,'extended_public_policy','exec');return result


def build(baseline,output,task,extension_source):
    assert not output.exists()and output.resolve().is_relative_to('/data-training/lyt/outputs')
    original=compile_program(task,baseline);extension=extension_source.read_text()
    changed=patch_program(original,extension)
    freeze_manual_source(baseline,output)
    manifest=json.loads((output/'MANIFEST.json').read_text());entry=manifest['tasks'][task]
    (output/entry['file']).write_text(changed)
    entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured')
    (output/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    files=[output/'MANIFEST.json']+[output/e['file']for e in manifest['tasks'].values()]
    (output/'public_source_manifest.json').write_text(json.dumps({'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(files))}},indent=2)+'\n')
    (output/'candidate_provenance.json').write_text(json.dumps(dict(task=task,baseline_dir=str(baseline),baseline_code_sha256=hashlib.sha256(original.encode()).hexdigest(),candidate_code_sha256=entry['sha256'],extension_source=str(extension_source.resolve()),extension_sha256=hashlib.sha256(extension.encode()).hexdigest(),other_tasks_byte_identical=True,public_api_only=True,shared_tool_changes=False,assets_changed=False),indent=2)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--baseline-dir',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True);p.add_argument('--task',required=True);p.add_argument('--extension-source',type=Path,required=True);a=p.parse_args();build(a.baseline_dir,a.output_dir,a.task,a.extension_source)
