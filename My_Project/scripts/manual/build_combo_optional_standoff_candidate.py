"""Refresh public hinge control, including an incremental retained base arc."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import compile_program,freeze_manual_source


def patch_program(code):
    template=Path(__file__).with_name('combo_user_guidance_public.py').read_text()
    new=next(ast.get_source_segment(template,n)for n in ast.parse(template).body
             if isinstance(n,ast.FunctionDef)and n.name=='guidance_body_arc_open')
    # Preserve the v471 PUBLIC waypoint fallback in the replacement function.
    new=new.replace('move_hand(','guidance_public_waypoint(')
    node=next(n for n in ast.parse(code).body if isinstance(n,ast.FunctionDef)and n.name=='guidance_body_arc_open')
    lines=code.splitlines(keepends=True);lines[node.lineno-1:node.end_lineno]=[new+'\n']
    result=''.join(lines)
    for helper_name in ('guidance_contact_door_scene','guidance_retained_arc_hand','guidance_contact_hinge_refinement','guidance_arc_base_move'):
        helper=next(ast.get_source_segment(template,n)for n in ast.parse(template).body
                    if isinstance(n,ast.FunctionDef)and n.name==helper_name)
        existing=[n for n in ast.parse(result).body if isinstance(n,ast.FunctionDef)and n.name==helper_name]
        if existing:
            assert len(existing)==1
            n=existing[0];lines=result.splitlines(keepends=True)
            lines[n.lineno-1:n.end_lineno]=[helper+'\n'];result=''.join(lines)
        else:
            entry=next(n for n in ast.parse(result).body if isinstance(n,ast.Assign)
                       and any(isinstance(t,ast.Name)and t.id=='RESULT'for t in n.targets))
            lines=result.splitlines(keepends=True);lines.insert(entry.lineno-1,helper+'\n\n');result=''.join(lines)
    compile(result,'optional_standoff','exec');return result


def build(baseline,output):
    assert not output.exists()
    assert output.resolve().is_relative_to('/data-training/lyt/outputs')
    manifest=json.loads((baseline/'MANIFEST.json').read_text());prepared={};provenance={}
    for task,entry in manifest['tasks'].items():
        original=compile_program(task,baseline);changed=patch_program(original)
        entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured')
        prepared[entry['file']]=changed;provenance[task]=dict(baseline_sha256=hashlib.sha256(original.encode()).hexdigest(),candidate_sha256=entry['sha256'])
    freeze_manual_source(baseline,output)
    for name,code in prepared.items():(output/name).write_text(code)
    (output/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    files=[output/'MANIFEST.json']+[output/name for name in prepared]
    (output/'public_source_manifest.json').write_text(json.dumps({'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(files)}},indent=2)+'\n')
    (output/'candidate_provenance.json').write_text(json.dumps(dict(baseline_dir=str(baseline),tasks=provenance,public_api_only=True,shared_tool_changes=False,assets_changed=False,change='Refresh hinge controller: optional stationary-rejected standoff, pure current-frame contact perception with labelled public TCP occlusion estimate, native Cartesian-only retained arc (no forced joint fallback after a held-hinge planning rejection). Base assistance orbits the CURRENT base by only the remaining measured segment angle, then verifies the residual hand pose. Preserve public IK for precontact staging, all other policy AST,600s and formal predicates.'),indent=2)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--baseline-dir',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True);a=p.parse_args();build(a.baseline_dir,a.output_dir)
