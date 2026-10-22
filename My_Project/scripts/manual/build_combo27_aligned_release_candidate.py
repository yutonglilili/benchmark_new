"""Task27-only public shape-aligned first release; shared tools unchanged."""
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
    node=nodes['place_held'];body=ast.get_source_segment(code,node)
    old="    grasp_position, quaternion = held['grasp']"
    assert body.count(old)==1
    body=body.replace(old,"    grasp_position, grasp_reference = held['grasp']\n    quaternion = held.get('placement_quaternion_wxyz', grasp_reference)",1)
    old="local_points = Rotation.from_quat(to_xyzw(quaternion)).inv().apply(source['points']-grasp_position)"
    assert body.count(old)==1
    body=body.replace(old,"local_points = Rotation.from_quat(to_xyzw(grasp_reference)).inv().apply(source['points']-grasp_position)",1)
    replacements[node.name]=body
    node=nodes['combo27_place'];body=ast.get_source_segment(code,node)
    old="        centre,floor=combo27_bin_release_target(held.get('source_geometry') or geometry,destination)"
    assert body.count(old)==1
    body=body.replace(old,"""        plan=guidance27_aligned_release(held,held.get('source_geometry') or geometry,destination)
        if plan is None:return False
        desired,centre,floor=plan
        held['placement_quaternion_wxyz']=desired""",1)
    replacements[node.name]=body
    lines=code.splitlines(keepends=True)
    for name in sorted(replacements,key=lambda name:nodes[name].lineno,reverse=True):
        n=nodes[name];lines[n.lineno-1:n.end_lineno]=[replacements[name]+'\n']
    result=''.join(lines);helper=Path(__file__).with_name('combo27_aligned_release_public.py').read_text()
    entry=next(n for n in ast.parse(result).body if isinstance(n,ast.Assign)
               and any(isinstance(t,ast.Name)and t.id=='RESULT'for t in n.targets))
    lines=result.splitlines(keepends=True);lines.insert(entry.lineno-1,helper+'\n\n')
    result=''.join(lines);compile(result,'aligned_banana_release','exec');return result


def build(baseline,output):
    assert not output.exists()and output.resolve().is_relative_to('/data-training/lyt/outputs')
    original=compile_program('combo_27',baseline);changed=patch_program(original)
    freeze_manual_source(baseline,output)
    manifest=json.loads((output/'MANIFEST.json').read_text());entry=manifest['tasks']['combo_27']
    (output/entry['file']).write_text(changed)
    entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured')
    (output/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    files=[output/'MANIFEST.json']+[output/e['file']for e in manifest['tasks'].values()]
    (output/'public_source_manifest.json').write_text(json.dumps({'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(files))}},indent=2)+'\n')
    (output/'candidate_provenance.json').write_text(json.dumps(dict(task='combo_27',baseline_dir=str(baseline),baseline_code_sha256=hashlib.sha256(original.encode()).hexdigest(),candidate_code_sha256=entry['sha256'],other_tasks_byte_identical=True,public_api_only=True,shared_tool_changes=False,assets_changed=False,change='Align the public observed banana shape normal with world up and long axis with receiving bin long axis; compensate median-to-bounds in the new orientation, retaining the original actual grasp reference for offsets. Preserve original contact gates, release checks and formal predicates.'),indent=2)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--baseline-dir',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True);a=p.parse_args();build(a.baseline_dir,a.output_dir)
