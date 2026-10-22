"""Retry small remaining base endpoint residuals without changing public tool gates."""
import argparse,ast,hashlib,json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


def build(baseline,output):
    assert not output.exists()and output.resolve().is_relative_to('/data-training/lyt/outputs')
    original=(baseline/'task_26.py').read_text();node=next(n for n in ast.parse(original).body if isinstance(n,ast.FunctionDef)and n.name=='guidance_arc_base_move');lines=original.splitlines(keepends=True);lines[node.lineno-1:node.end_lineno]=[Path(__file__).with_name('combo26_arc_endpoint_feedback_public.py').read_text()+'\n'];changed=''.join(lines);compile(changed,'task_26.py','exec');freeze_manual_source(baseline,output);(output/'task_26.py').write_text(changed)
    m=json.loads((output/'MANIFEST.json').read_text());m['tasks']['combo_26'].update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured');(output/'MANIFEST.json').write_text(json.dumps(m,indent=2)+'\n');files=[output/'MANIFEST.json']+[output/e['file']for e in m['tasks'].values()]
    (output/'public_source_manifest.json').write_text(json.dumps({'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(files))}},indent=2)+'\n')
    (output/'candidate_provenance.json').write_text(json.dumps({'task':'combo_26','baseline_dir':str(baseline),'baseline_code_sha256':hashlib.sha256(original.encode()).hexdigest(),'candidate_code_sha256':hashlib.sha256(changed.encode()).hexdigest(),'change':'At most2 residual-only strict base endpoint retries after executed timeout, only with retained single-hand contact, <=2cm/3deg residual and observed progress. Keep2mm/0.25deg tool arrival gate; never convertFalse toTrue.','public_api_only':True,'shared_tools_changed':False,'assets_changed':False,'predicates_changed':False,'native_success_unproven':True},indent=2)+'\n')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--baseline-dir',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True);a=p.parse_args();build(a.baseline_dir,a.output_dir)
