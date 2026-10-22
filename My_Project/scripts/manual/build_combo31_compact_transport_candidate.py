"""Add one public collision-planned compact carry waypoint after uprighting."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


def patch_program(code):
    node=next(n for n in ast.parse(code).body if isinstance(n,ast.FunctionDef)and n.name=='guidance31_vertical_carry')
    body=ast.get_source_segment(code,node)
    old='    if delta.magnitude()<=math.radians(7.):return True\n'
    assert body.count(old)==1
    body=body.replace(old,'')
    old='    steps=max(1,int(math.ceil(delta.magnitude()/math.radians(30.))))'
    assert body.count(old)==1
    body=body.replace(old,'    steps=0 if delta.magnitude()<=math.radians(7.) else max(1,int(math.ceil(delta.magnitude()/math.radians(30.))))')
    old='    base,_,yaw=get_robot_position();actual,actual_q=get_current_eef_pose(arm=arm)'
    assert body.count(old)==1
    body=body.replace(old,'    if not guidance31_compact_transport(arm):return False\n'+old)
    lines=code.splitlines(keepends=True);lines[node.lineno-1:node.end_lineno]=[body+'\n'];changed=''.join(lines)
    entry=next(n for n in ast.parse(changed).body if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='RESULT'for t in n.targets))
    lines=changed.splitlines(keepends=True);lines.insert(entry.lineno-1,Path(__file__).with_name('combo31_compact_transport_public.py').read_text()+'\n\n');changed=''.join(lines);compile(changed,'task_31.py','exec');return changed


def build(baseline,output):
    assert not output.exists()and output.resolve().is_relative_to('/data-training/lyt/outputs')
    original=(baseline/'task_31.py').read_text();changed=patch_program(original)
    freeze_manual_source(baseline,output);(output/'task_31.py').write_text(changed)
    m=json.loads((output/'MANIFEST.json').read_text());m['tasks']['combo_31'].update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured');(output/'MANIFEST.json').write_text(json.dumps(m,indent=2)+'\n')
    files=[output/'MANIFEST.json']+[output/e['file']for e in m['tasks'].values()]
    (output/'public_source_manifest.json').write_text(json.dumps({'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(files))}},indent=2)+'\n')
    (output/'candidate_provenance.json').write_text(json.dumps({'task':'combo_31','baseline_dir':str(baseline),'baseline_code_sha256':hashlib.sha256(original.encode()).hexdigest(),'candidate_code_sha256':hashlib.sha256(changed.encode()).hexdigest(),'change':'One public move_hand waypoint after upright edge pinch: robot-relative x0.16m, side0.17m, z at least1.05m above base root. Preserve wrist; stop on planner failure/contact loss. No joint fallback.','public_api_only':True,'assets_changed':False,'shared_tools_changed':False,'predicates_changed':False,'native_success_unproven':True},indent=2)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--baseline-dir',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True);a=p.parse_args();build(a.baseline_dir,a.output_dir)
