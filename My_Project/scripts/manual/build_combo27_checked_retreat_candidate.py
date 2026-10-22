"""Replace only task27 can's unchecked post-release joint retreat."""
import argparse,ast,hashlib,json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import compile_program,freeze_manual_source


def patch_program(code):
    node=next(n for n in ast.parse(code).body if isinstance(n,ast.FunctionDef)and n.name=='place_held')
    body=ast.get_source_segment(code,node)
    old='''    try_move_to(approach, quaternion, arm=arm)
    return True'''
    assert body.count(old)==1
    new='''    if 'red bull' in source.get('name','').lower() or 'redbull' in source.get('name','').lower():
        return guidance27_empty_retreat(arm,approach)
    try_move_to(approach, quaternion, arm=arm)
    return True'''
    lines=code.splitlines(keepends=True);lines[node.lineno-1:node.end_lineno]=[body.replace(old,new)+'\n'];changed=''.join(lines)
    entry=next(n for n in ast.parse(changed).body if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='RESULT'for t in n.targets))
    lines=changed.splitlines(keepends=True);lines.insert(entry.lineno-1,Path(__file__).with_name('combo27_checked_retreat_public.py').read_text()+'\n\n');changed=''.join(lines);compile(changed,'checked_can_retreat','exec');return changed


def build(baseline,output):
    assert not output.exists()and output.resolve().is_relative_to('/data-training/lyt/outputs')
    original=compile_program('combo_27',baseline);changed=patch_program(original)
    freeze_manual_source(baseline,output)
    manifest=json.loads((output/'MANIFEST.json').read_text());entry=manifest['tasks']['combo_27'];(output/entry['file']).write_text(changed);entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured');(output/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    files=[output/'MANIFEST.json']+[output/e['file']for e in manifest['tasks'].values()];(output/'public_source_manifest.json').write_text(json.dumps({'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(files))}},indent=2)+'\n')
    (output/'candidate_provenance.json').write_text(json.dumps(dict(task='combo_27',baseline_dir=str(baseline),baseline_code_sha256=hashlib.sha256(original.encode()).hexdigest(),candidate_code_sha256=entry['sha256'],change='Can release unchanged; replace unchecked joint retreat by three measured public move_hand vertical clearance steps before original home.',public_api_only=True,shared_tool_changes=False,assets_changed=False,predicates_changed=False,other_tasks_byte_identical=True),indent=2)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--baseline-dir',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True);a=p.parse_args();build(a.baseline_dir,a.output_dir)
