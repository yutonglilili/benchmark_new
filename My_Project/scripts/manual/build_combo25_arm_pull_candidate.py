"""Keep the source close by pulling its drawer with the arm, not the base."""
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
    n=nodes['pull_open'];body=ast.get_source_segment(code,n)
    old="        pull_with_base = have('navigate_relative')\n        count = max(1, int(math.ceil(remaining/.02)))"
    assert body.count(old)==1
    body=body.replace(old,"""        keep_source_close=bool(globals().get('GUIDANCE25_KEEP_FIXTURE',False)
            and object_name=='drawer on the dining table')
        pull_with_base = have('navigate_relative') and not keep_source_close
        count = max(1, int(math.ceil(remaining/(.06 if keep_source_close else .02))))""",1)
    old='''                    reached = _continue_pull_with_base(waypoint, candidate_arm, max_corrections=2)
                    pull_with_base = reached'''
    assert body.count(old)==1
    body=body.replace(old,'''                    if keep_source_close:
                        # Moving the base back cancels the apple's approach
                        # and makes the opposite top-down hand unreachable.
                        # Stop instead of changing the extraction geometry.
                        break
                    reached = _continue_pull_with_base(waypoint, candidate_arm, max_corrections=2)
                    pull_with_base = reached''',1)
    replacements[n.name]=body
    n=nodes['guidance25_extract_with_other_hand'];body=ast.get_source_segment(code,n)
    old='    source=guidance25_visible_apple_retaining_drawer(fixture_arm)'
    assert body.count(old)==1
    body=body.replace(old,'    if not guidance25_raise_retained_carriage(fixture_arm,.40):return None\n'+old,1)
    replacements[n.name]=body
    helper=Path(__file__).with_name('combo25_retained_view_public.py').read_text()
    helper_nodes={n.name:n for n in ast.parse(helper).body if isinstance(n,ast.FunctionDef)}
    replacements['guidance25_visible_apple_retaining_drawer']=ast.get_source_segment(helper,helper_nodes['guidance25_visible_apple_retaining_drawer'])
    lines=code.splitlines(keepends=True)
    for name in sorted(replacements,key=lambda name:nodes[name].lineno,reverse=True):
        n=nodes[name];lines[n.lineno-1:n.end_lineno]=[replacements[name]+'\n']
    result=''.join(lines)
    entry=next(n for n in ast.parse(result).body if isinstance(n,ast.Assign)
               and any(isinstance(t,ast.Name)and t.id=='RESULT'for t in n.targets))
    new_helper=ast.get_source_segment(helper,helper_nodes['guidance25_raise_retained_carriage'])
    lines=result.splitlines(keepends=True);lines.insert(entry.lineno-1,new_helper+'\n\n')
    result=''.join(lines);compile(result,'arm_only_source_pull','exec');return result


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
    (output/'candidate_provenance.json').write_text(json.dumps(dict(task='combo_25',baseline_dir=str(baseline),baseline_code_sha256=hashlib.sha256(original.encode()).hexdigest(),candidate_code_sha256=entry['sha256'],other_tasks_byte_identical=True,public_api_only=True,shared_tool_changes=False,assets_changed=False,change='Only retained source opening uses6cm arm pull segments with fixed base and lift, no base fallback. Keep handle retained; raise carriage toward0.40m with compensated fixture-arm IK increments<=6cm, comparing every endpoint to the original retained TCP so errors cannot accumulate. Preserve other arm/grippers. Then fresh public apple geometry, original top-down extraction/raise-before-release. No formal predicates or deadline changes.'),indent=2)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--baseline-dir',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True);a=p.parse_args();build(a.baseline_dir,a.output_dir)
