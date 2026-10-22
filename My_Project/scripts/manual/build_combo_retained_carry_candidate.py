"""Keep verified carrying posture instead of repeating and raising it again."""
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
    names={'guidance_home','guidance_carry','guidance_route_carry','guidance_current_carry_ready'}
    fresh={n.name:ast.get_source_segment(template,n)for n in ast.parse(template).body
           if isinstance(n,ast.FunctionDef)and n.name in names}
    nodes=[n for n in ast.parse(code).body if isinstance(n,ast.FunctionDef)and n.name in names]
    found={n.name for n in nodes}
    assert names-{'guidance_current_carry_ready'}<=found<=names
    lines=code.splitlines(keepends=True)
    for n in sorted(nodes,key=lambda n:n.lineno,reverse=True):lines[n.lineno-1:n.end_lineno]=[fresh[n.name]+'\n']
    result=''.join(lines)
    if 'guidance_current_carry_ready'not in found:
        tree=ast.parse(result)
        node=next(n for n in tree.body if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='RESULT'for t in n.targets))
        lines=result.splitlines(keepends=True);lines.insert(node.lineno-1,fresh['guidance_current_carry_ready']+'\n\n')
        result=''.join(lines)
    compile(result,'retained_carry','exec');return result


def build(baseline,output):
    assert not output.exists()
    assert output.resolve().is_relative_to('/data-training/lyt/outputs')
    manifest=json.loads((baseline/'MANIFEST.json').read_text());prepared={};provenance={}
    for task,entry in manifest['tasks'].items():
        original=compile_program(task,baseline);changed=patch_program(original)
        entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured')
        prepared[entry['file']]=changed;provenance[task]=dict(baseline_sha256=hashlib.sha256(original.encode()).hexdigest(),candidate_sha256=entry['sha256'])
    freeze_manual_source(baseline,output)
    for name,code in prepared.items():(output/name).write_text(code)
    (output/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    files=[output/'MANIFEST.json']+[output/name for name in prepared]
    (output/'public_source_manifest.json').write_text(json.dumps({'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(files)}},indent=2)+'\n')
    (output/'candidate_provenance.json').write_text(json.dumps(dict(baseline_dir=str(baseline),tasks=provenance,public_api_only=True,shared_tool_changes=False,assets_changed=False,change='Record successful coarse carrying posture from public TCP/base pose and retained contact; do not require grasp/release precision for transport. Repeated carry/home/route recovery skips another fold if that posture remains measured and held; empty home clears memory. Prevent lift-optimisation height ratchet. Keep original checked departure retries and all formal predicates/deadlines.'),indent=2)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--baseline-dir',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True);a=p.parse_args();build(a.baseline_dir,a.output_dir)
