"""Refresh named existing public policy functions in one frozen task only."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import compile_program,freeze_manual_source


def patch_program(code,helper,names):
    names=set(names)
    if not names or not all(name.startswith('guidance')for name in names):
        raise ValueError('Explicit guidance policy function names required')
    source_nodes=[n for n in ast.parse(helper).body if isinstance(n,ast.FunctionDef)and n.name in names]
    target_nodes=[n for n in ast.parse(code).body if isinstance(n,ast.FunctionDef)and n.name in names]
    if (len(source_nodes)!=len(names)or len(target_nodes)!=len(names)
            or {n.name for n in source_nodes}!=names or {n.name for n in target_nodes}!=names):
        raise ValueError('Each named function must exist exactly once in helper and program')
    replacements={n.name:ast.get_source_segment(helper,n)for n in source_nodes}
    lines=code.splitlines(keepends=True)
    for n in sorted(target_nodes,key=lambda n:n.lineno,reverse=True):
        lines[n.lineno-1:n.end_lineno]=[replacements[n.name]+'\n']
    result=''.join(lines);compile(result,'refreshed_public_policy','exec');return result


def build(baseline,output,task,helper_source,names):
    assert not output.exists()and output.resolve().is_relative_to('/data-training/lyt/outputs')
    original=compile_program(task,baseline)
    helper=helper_source.read_text();changed=patch_program(original,helper,names)
    freeze_manual_source(baseline,output)
    manifest=json.loads((output/'MANIFEST.json').read_text());entry=manifest['tasks'][task]
    (output/entry['file']).write_text(changed)
    entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured')
    (output/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    files=[output/'MANIFEST.json']+[output/e['file']for e in manifest['tasks'].values()]
    (output/'public_source_manifest.json').write_text(json.dumps({'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(files))}},indent=2)+'\n')
    (output/'candidate_provenance.json').write_text(json.dumps(dict(task=task,baseline_dir=str(baseline),baseline_code_sha256=hashlib.sha256(original.encode()).hexdigest(),candidate_code_sha256=entry['sha256'],helper_source=str(helper_source.resolve()),helper_sha256=hashlib.sha256(helper.encode()).hexdigest(),replaced_functions=list(names),other_tasks_byte_identical=True,public_api_only=True,shared_tool_changes=False,assets_changed=False),indent=2)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--baseline-dir',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True);p.add_argument('--task',required=True);p.add_argument('--helper-source',type=Path,required=True);p.add_argument('--functions',nargs='+',required=True);a=p.parse_args();build(a.baseline_dir,a.output_dir,a.task,a.helper_source,a.functions)
