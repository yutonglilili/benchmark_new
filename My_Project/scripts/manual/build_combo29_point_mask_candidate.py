"""Try public point segmentation when text segmentation merges the panel."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import compile_program,freeze_manual_source


def patch_program(code):
    n=next(n for n in ast.parse(code).body if isinstance(n,ast.FunctionDef)and n.name=='guidance29_current_scene')
    body=ast.get_source_segment(code,n);old='    if mask is None:return None'
    assert body.count(old)==1
    body=body.replace(old,'    if mask is None:mask=guidance29_point_handle_mask(rgb)\n'+old,1)
    lines=code.splitlines(keepends=True);lines[n.lineno-1:n.end_lineno]=[body+'\n'];result=''.join(lines)
    helper=Path(__file__).with_name('combo29_point_mask_public.py').read_text()
    entry=next(n for n in ast.parse(result).body if isinstance(n,ast.Assign)
               and any(isinstance(t,ast.Name)and t.id=='RESULT'for t in n.targets))
    lines=result.splitlines(keepends=True);lines.insert(entry.lineno-1,helper+'\n\n');result=''.join(lines)
    compile(result,'public_point_handle','exec');return result


def build(baseline,output):
    assert not output.exists()and output.resolve().is_relative_to('/data-training/lyt/outputs')
    original=compile_program('combo_29',baseline);changed=patch_program(original)
    freeze_manual_source(baseline,output)
    manifest=json.loads((output/'MANIFEST.json').read_text());entry=manifest['tasks']['combo_29']
    (output/entry['file']).write_text(changed)
    entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured')
    (output/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    files=[output/'MANIFEST.json']+[output/e['file']for e in manifest['tasks'].values()]
    (output/'public_source_manifest.json').write_text(json.dumps({'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(files))}},indent=2)+'\n')
    (output/'candidate_provenance.json').write_text(json.dumps(dict(task='combo_29',baseline_dir=str(baseline),baseline_code_sha256=hashlib.sha256(original.encode()).hexdigest(),candidate_code_sha256=entry['sha256'],other_tasks_byte_identical=True,public_api_only=True,shared_tool_changes=False,assets_changed=False,change='After qualified text-mask selection fails, try existing public Molmo point + SAM3 point segmentation. Candidate score>=0.02 requires semantic-point agreement, unclipped narrow vertical image shape, then unchanged current-scene RGB-D axis/panel association and contact validation. No perception/model/tool threshold or task predicate changes;600s unchanged.'),indent=2)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--baseline-dir',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True);a=p.parse_args();build(a.baseline_dir,a.output_dir)
