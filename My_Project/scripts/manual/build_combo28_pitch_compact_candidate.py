"""Add public retained-wrist leveling before the compact gum transport pose."""
import argparse,hashlib,json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


def build(baseline,output):
    assert not output.exists()and output.resolve().is_relative_to('/data-training/lyt/outputs')
    original=(baseline/'task_28.py').read_text();anchor="RESULT = run_combo('combo_28', globals())";assert original.count(anchor)==1
    changed=original.replace(anchor,Path(__file__).with_name('combo28_pitch_compact_public.py').read_text()+'\n'+anchor);compile(changed,'task_28.py','exec');freeze_manual_source(baseline,output);(output/'task_28.py').write_text(changed)
    m=json.loads((output/'MANIFEST.json').read_text());m['tasks']['combo_28'].update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured');(output/'MANIFEST.json').write_text(json.dumps(m,indent=2)+'\n');files=[output/'MANIFEST.json']+[output/e['file']for e in m['tasks'].values()]
    (output/'public_source_manifest.json').write_text(json.dumps({'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(files))}},indent=2)+'\n')
    (output/'candidate_provenance.json').write_text(json.dumps({'task':'combo_28','baseline_dir':str(baseline),'baseline_code_sha256':hashlib.sha256(original.encode()).hexdigest(),'candidate_code_sha256':hashlib.sha256(changed.encode()).hexdigest(),'change':'After existing source-clearance carry, level retained wrist in<=20deg public motion increments then compact to above/front robot-relative20cm,17cm,105cm. Pose/contact checks bound drift; refresh carry memo so repeat calls retain the measured posture. No new joint fallback.','public_api_only':True,'shared_tools_changed':False,'assets_changed':False,'predicates_changed':False,'native_success_unproven':True},indent=2)+'\n')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--baseline-dir',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True);a=p.parse_args();build(a.baseline_dir,a.output_dir)
