"""Retreat from the observed source before rotating the retained biscuit."""
import argparse,ast,hashlib,json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


def patch_program(original):
    node=next(n for n in ast.parse(original).body if isinstance(n,ast.FunctionDef)and n.name=='guidance31_vertical_carry');body=ast.get_source_segment(original,node)
    before="    position,qxy=get_current_eef_pose(arm=arm)"
    after="""    if not held.get('combo31_source_retreat_done'):
        # The prior public carry has cleared the pickup. Gain chassis
        # clearance before rotating the package near the source background.
        retreat=combo_source_retreat(arm)
        if not retreat.get('success')or not check_object_in_hand(arm=arm):return False
        held['combo31_source_retreat_done']=True
        save_current_observation('combo31_source_clear_before_wrist_rotation')
    position,qxy=get_current_eef_pose(arm=arm)"""
    assert body.count(before)==1
    lines=original.splitlines(keepends=True);lines[node.lineno-1:node.end_lineno]=[body.replace(before,after)+'\n'];changed=''.join(lines);compile(changed,'task_31.py','exec');return changed


def build(baseline,output):
    assert not output.exists()and output.resolve().is_relative_to('/data-training/lyt/outputs')
    original=(baseline/'task_31.py').read_text();changed=patch_program(original);freeze_manual_source(baseline,output);(output/'task_31.py').write_text(changed)
    m=json.loads((output/'MANIFEST.json').read_text());m['tasks']['combo_31'].update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured');(output/'MANIFEST.json').write_text(json.dumps(m,indent=2)+'\n');files=[output/'MANIFEST.json']+[output/e['file']for e in m['tasks'].values()]
    (output/'public_source_manifest.json').write_text(json.dumps({'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(files))}},indent=2)+'\n')
    (output/'candidate_provenance.json').write_text(json.dumps({'task':'combo_31','baseline_dir':str(baseline),'baseline_code_sha256':hashlib.sha256(original.encode()).hexdigest(),'candidate_code_sha256':hashlib.sha256(changed.encode()).hexdigest(),'change':'After original pickup clearance, reuse existing checked public source-retreat policy once per held biscuit before wrist rotation. Preserve orientation increments, compact endpoint, all tools/assets/predicates.','public_api_only':True,'shared_tools_changed':False,'assets_changed':False,'predicates_changed':False,'native_success_unproven':True},indent=2)+'\n')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--baseline-dir',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True);a=p.parse_args();build(a.baseline_dir,a.output_dir)
