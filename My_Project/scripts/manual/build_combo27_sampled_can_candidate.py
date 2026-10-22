"""Prefer sampled side grasps for the can; retain banana acquisition order."""
import argparse,ast,hashlib,json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


def patch_program(code):
    old="held=_open_top_grasp(source,arm,fixed_object=True) or _execute_grasp(source,arm,prefer_top_down=True)"
    assert code.count(old)==1
    changed=code.replace(old,'held=combo27_acquire_for_placement(source,arm)')
    entry=next(n for n in ast.parse(changed).body if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='RESULT'for t in n.targets))
    lines=changed.splitlines(keepends=True);lines.insert(entry.lineno-1,Path(__file__).with_name('combo27_sampled_can_public.py').read_text()+'\n\n');changed=''.join(lines);compile(changed,'task_27.py','exec');return changed


def build(baseline,output):
    assert not output.exists()and output.resolve().is_relative_to('/data-training/lyt/outputs')
    original=(baseline/'task_27.py').read_text();changed=patch_program(original);freeze_manual_source(baseline,output);(output/'task_27.py').write_text(changed)
    m=json.loads((output/'MANIFEST.json').read_text());m['tasks']['combo_27'].update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured');(output/'MANIFEST.json').write_text(json.dumps(m,indent=2)+'\n')
    files=[output/'MANIFEST.json']+[output/e['file']for e in m['tasks'].values()]
    (output/'public_source_manifest.json').write_text(json.dumps({'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(files))}},indent=2)+'\n')
    (output/'candidate_provenance.json').write_text(json.dumps({'task':'combo_27','baseline_dir':str(baseline),'baseline_code_sha256':hashlib.sha256(original.encode()).hexdigest(),'candidate_code_sha256':hashlib.sha256(changed.encode()).hexdigest(),'change':'Prefer existing sampled side approach for can before tilted top attempt. Banana order, placement and release unchanged.','public_api_only':True,'shared_tools_changed':False,'assets_changed':False,'predicates_changed':False,'native_success_unproven':True},indent=2)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--baseline-dir',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True);a=p.parse_args();build(a.baseline_dir,a.output_dir)
