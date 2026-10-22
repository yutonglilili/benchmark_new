"""Search nearby public entry views before visiting a distant room station."""
import argparse,ast,hashlib,json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


def patch_program(original):
    node=next(n for n in ast.parse(original).body if isinstance(n,ast.FunctionDef)and n.name=='combo_enter_drink_room');body=ast.get_source_segment(original,node);before='    if any(combo_query(name) is not None for name in names):return observed()';assert body.count(before)==1
    after=before+'\n    if combo34_scan_room_entry(room,names):return observed()';lines=original.splitlines(keepends=True);lines[node.lineno-1:node.end_lineno]=[body.replace(before,after)+'\n'];changed=Path(__file__).with_name('combo34_entry_scan_public.py').read_text()+'\n'+''.join(lines);compile(changed,'task_34.py','exec');return changed


def build(baseline,output):
    assert not output.exists()and output.resolve().is_relative_to('/data-training/lyt/outputs')
    original=(baseline/'task_34.py').read_text();changed=patch_program(original);freeze_manual_source(baseline,output);(output/'task_34.py').write_text(changed)
    m=json.loads((output/'MANIFEST.json').read_text());m['tasks']['combo_34'].update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured');(output/'MANIFEST.json').write_text(json.dumps(m,indent=2)+'\n');files=[output/'MANIFEST.json']+[output/e['file']for e in m['tasks'].values()];(output/'public_source_manifest.json').write_text(json.dumps({'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(files))}},indent=2)+'\n')
    (output/'candidate_provenance.json').write_text(json.dumps({'task':'combo_34','baseline_dir':str(baseline),'baseline_code_sha256':hashlib.sha256(original.encode()).hexdigest(),'candidate_code_sha256':hashlib.sha256(changed.encode()).hexdigest(),'change':'Two empty-hand public entry heading checks before long observation-station travel; unchanged qualified drink queries and original station fallback. Uses no object location priors.','public_api_only':True,'shared_tools_changed':False,'assets_changed_by_this_program':False,'predicates_changed':False,'native_success_unproven':True},indent=2)+'\n')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--baseline-dir',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True);a=p.parse_args();build(a.baseline_dir,a.output_dir)
