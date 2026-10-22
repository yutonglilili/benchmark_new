"""Update public carry calibration/path while preserving task-specific fixes."""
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
    fresh={n.name:ast.get_source_segment(template,n)for n in ast.parse(template).body
           if isinstance(n,ast.FunctionDef)and n.name in {'guidance_home','guidance_carry','guidance_body_arc_open'}}
    nodes=[n for n in ast.parse(code).body if isinstance(n,ast.FunctionDef)and n.name in fresh]
    assert len(nodes)==3
    lines=code.splitlines(keepends=True)
    for node in sorted(nodes,key=lambda n:n.lineno,reverse=True):
        replacement=fresh[node.name]
        if node.name=='guidance_body_arc_open'and 'guidance_public_waypoint('in ast.get_source_segment(code,node):
            replacement=replacement.replace('move_hand(','guidance_public_waypoint(')
        lines[node.lineno-1:node.end_lineno]=[replacement+'\n']
    result=''.join(lines)
    if 'def guidance_current_carry_ready('not in result:
        helper=next(ast.get_source_segment(template,n)for n in ast.parse(template).body
                    if isinstance(n,ast.FunctionDef)and n.name=='guidance_current_carry_ready')
        node=next(n for n in ast.parse(result).body if isinstance(n,ast.Assign)
                  and any(isinstance(t,ast.Name)and t.id=='RESULT'for t in n.targets))
        lines=result.splitlines(keepends=True);lines.insert(node.lineno-1,helper+'\n\n');result=''.join(lines)
    for helper_name in ('guidance_contact_door_scene','guidance_retained_arc_hand','guidance_contact_hinge_refinement','guidance_arc_base_move'):
        helper=next(ast.get_source_segment(template,n)for n in ast.parse(template).body
                    if isinstance(n,ast.FunctionDef)and n.name==helper_name)
        existing=[n for n in ast.parse(result).body if isinstance(n,ast.FunctionDef)and n.name==helper_name]
        if existing:
            assert len(existing)==1
            n=existing[0];lines=result.splitlines(keepends=True);lines[n.lineno-1:n.end_lineno]=[helper+'\n'];result=''.join(lines)
        else:
            node=next(n for n in ast.parse(result).body if isinstance(n,ast.Assign)
                      and any(isinstance(t,ast.Name)and t.id=='RESULT'for t in n.targets))
            lines=result.splitlines(keepends=True);lines.insert(node.lineno-1,helper+'\n\n');result=''.join(lines)
    compile(result,'calibrated_policy','exec');return result


def build(baseline,output):
    assert not output.exists()
    assert output.resolve().is_relative_to('/data-training/lyt/outputs')
    manifest=json.loads((baseline/'MANIFEST.json').read_text());prepared={};provenance={}
    for task in manifest['tasks']:
        original=compile_program(task,baseline);changed=patch_program(original)
        entry=manifest['tasks'][task]
        entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured')
        prepared[entry['file']]=changed
        provenance[task]=dict(baseline_sha256=hashlib.sha256(original.encode()).hexdigest(),candidate_sha256=entry['sha256'])
    freeze_manual_source(baseline,output)
    for name,code in prepared.items():(output/name).write_text(code)
    (output/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    files=[output/'MANIFEST.json']+[output/name for name in prepared]
    (output/'public_source_manifest.json').write_text(json.dumps({'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(files)}},indent=2)+'\n')
    (output/'candidate_provenance.json').write_text(json.dumps(dict(baseline_dir=str(baseline),tasks=provenance,public_api_only=True,shared_tool_changes=False,assets_changed=False,change='Replace only guidance_home/carry/body_arc_open in all10 tasks: calibrate home relative to lift, fold inward while gaining height, obtain60cm observed face separation before contact, and attempt each handle-arc segment with the arm before checked half/full base-orbit assistance. Partial/failed motion never counts as success. Preserve task28 batched navigation and task29 centered direct opener/vertical semantics. No formal protocol changes.'),indent=2)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--baseline-dir',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True);a=p.parse_args();build(a.baseline_dir,a.output_dir)
