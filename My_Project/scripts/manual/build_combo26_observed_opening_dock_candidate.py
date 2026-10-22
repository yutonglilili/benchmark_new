"""Preserve verified precontact panel geometry through a close handle dock."""
import argparse,ast,hashlib,json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


def patch_program(original):
    node=next(n for n in ast.parse(original).body if isinstance(n,ast.FunctionDef)and n.name=='_validated_brown_run')
    body=ast.get_source_segment(original,node)
    before="        approached = _validated_brown_approach_observed_door_contact(observed) if push_scene else _validated_brown_navigate_to(object_name, surface_name=None)"
    after="""        if family=='swing_open' and object_name=='brown cabinet door' and observed is not None:
            observed=combo26_dock_observed_opening(observed)
            approached=observed is not None
        else:
            approached = _validated_brown_approach_observed_door_contact(observed) if push_scene else _validated_brown_navigate_to(object_name, surface_name=None)"""
    assert body.count(before)==1
    lines=original.splitlines(keepends=True);lines[node.lineno-1:node.end_lineno]=[body.replace(before,after)+'\n']
    changed=Path(__file__).with_name('combo26_observed_opening_dock_public.py').read_text()+'\n'+''.join(lines)
    compile(changed,'task_26.py','exec');return changed


def build(baseline,output):
    assert not output.exists()and output.resolve().is_relative_to('/data-training/lyt/outputs')
    original=(baseline/'task_26.py').read_text();changed=patch_program(original);freeze_manual_source(baseline,output);(output/'task_26.py').write_text(changed)
    m=json.loads((output/'MANIFEST.json').read_text());m['tasks']['combo_26'].update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured');(output/'MANIFEST.json').write_text(json.dumps(m,indent=2)+'\n')
    files=[output/'MANIFEST.json']+[output/e['file']for e in m['tasks'].values()]
    (output/'public_source_manifest.json').write_text(json.dumps({'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(files))}},indent=2)+'\n')
    (output/'candidate_provenance.json').write_text(json.dumps({'task':'combo_26','baseline_dir':str(baseline),'baseline_code_sha256':hashlib.sha256(original.encode()).hexdigest(),'candidate_code_sha256':hashlib.sha256(changed.encode()).hexdigest(),'change':'Dock once from verified panel/contact, preserve panel world geometry only when fresh public handle passes3cm median/nearest-surface continuity and existing panel compatibility. Original whole-panel recognition gates remain unchanged.','public_api_only':True,'shared_tools_changed':False,'assets_changed':False,'predicates_changed':False,'native_success_unproven':True},indent=2)+'\n')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--baseline-dir',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True);a=p.parse_args();build(a.baseline_dir,a.output_dir)
