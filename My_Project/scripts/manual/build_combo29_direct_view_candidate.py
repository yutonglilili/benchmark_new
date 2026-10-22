"""Let the public centered contact observer own microwave opening readiness."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import compile_program,freeze_manual_source


def patch_program(code):
    nodes={n.name:n for n in ast.parse(code).body if isinstance(n,ast.FunctionDef)}
    replacements={}
    n=nodes['combo_fixture'];body=ast.get_source_segment(code,n)
    old='        if opening and not combo29_full_front_view():return False'
    assert body.count(old)==1
    body=body.replace(old,"        if opening:save_current_observation('combo29_delegate_public_contact_view')",1)
    replacements[n.name]=body
    n=nodes['guidance29_prepare_view'];body=ast.get_source_segment(code,n)
    old='    needs_heading=True'
    assert body.splitlines().count(old)==1
    body=body.replace('\n'+old+'\n',"\n    scene=guidance29_current_scene()\n    if scene is not None:return scene\n"+old+'\n',1)
    replacements[n.name]=body
    lines=code.splitlines(keepends=True)
    for name in sorted(replacements,key=lambda name:nodes[name].lineno,reverse=True):
        n=nodes[name];lines[n.lineno-1:n.end_lineno]=[replacements[name]+'\n']
    result=''.join(lines);compile(result,'direct_microwave_contact_view','exec');return result


def build(baseline,output):
    assert not output.exists()and output.resolve().is_relative_to('/data-training/lyt/outputs')
    original=compile_program('combo_29',baseline);changed=patch_program(original)
    freeze_manual_source(baseline,output)
    manifest=json.loads((output/'MANIFEST.json').read_text());entry=manifest['tasks']['combo_29']
    (output/entry['file']).write_text(changed)
    entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured')
    (output/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    files=[output/'MANIFEST.json']+[output/e['file']for e in manifest['tasks'].values()]
    (output/'public_source_manifest.json').write_text(json.dumps({'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(files))}},indent=2)+'\n')
    (output/'candidate_provenance.json').write_text(json.dumps(dict(task='combo_29',baseline_dir=str(baseline),baseline_code_sha256=hashlib.sha256(original.encode()).hexdigest(),candidate_code_sha256=entry['sha256'],other_tasks_byte_identical=True,public_api_only=True,shared_tool_changes=False,assets_changed=False,change='Remove redundant composition full-front-view prerequisite before the centered public contact observer. The component still requires qualified panel/handle geometry, unclipped vertical handle cloud and measured contact. Reuse an already-qualified current view before extra body-centering navigation. Original room/body dock, closing,600s and formal predicates unchanged.'),indent=2)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--baseline-dir',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True);a=p.parse_args();build(a.baseline_dir,a.output_dir)
