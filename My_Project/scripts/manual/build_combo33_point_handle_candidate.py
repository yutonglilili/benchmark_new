"""Require same-frame semantic agreement for lower-score handle candidates."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


def patch_program(code):
    start=code.index('\ndef combo_blue_handle_candidates(');end=code.index('\ndef ',start+2)
    function=code[start:end]
    old="""    items=segment_sam3_text_prompt(rgb,'small cabinet handle')
    for item in sorted(items,key=lambda value:float(value.get('score',0.)),reverse=True):
        mask=np.asarray(item['mask'],dtype=bool)
        if mask.shape!=rgb.shape[:2] or float(item.get('score',0.))<.2 or mask.sum()<4:continue
"""
    new="""    items=segment_sam3_text_prompt(rgb,'small cabinet handle')
    point_checked=False;point=None
    for item in sorted(items,key=lambda value:float(value.get('score',0.)),reverse=True):
        mask=np.asarray(item['mask'],dtype=bool)
        score=float(item.get('score',0.))
        if mask.shape!=rgb.shape[:2] or not math.isfinite(score) or score<.1 or mask.sum()<4:continue
        if score<.2:
            if not point_checked:
                point_checked=True
                query='white vertical handle on the blue cabinet door'
                try:point=point_prompt_molmo(rgb,query).get(query)
                except (RuntimeError,ValueError,TimeoutError,TypeError):point=None
            if point is None or len(point)!=2 or point[0] is None or point[1] is None:continue
            if not np.isfinite(point).all():continue
            x,y=point
            if not(0<=x<rgb.shape[1] and 0<=y<rgb.shape[0]):continue
            x,y=int(x),int(y)
            if not mask[max(0,y-2):min(mask.shape[0],y+3),max(0,x-2):min(mask.shape[1],x+3)].any():continue
"""
    assert function.count(old)==1
    result=code[:start]+function.replace(old,new,1)+code[end:]
    compile(result,'task_33.py','exec')
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline-dir',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest=json.loads((args.baseline_dir/'MANIFEST.json').read_text());entry=manifest['tasks']['combo_33']
    original=(args.baseline_dir/entry['file']).read_bytes()
    assert hashlib.sha256(original).hexdigest()==entry['sha256']
    changed=patch_program(original.decode());freeze_manual_source(args.baseline_dir,args.output_dir)
    (args.output_dir/entry['file']).write_text(changed)
    entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured')
    (args.output_dir/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    paths=[args.output_dir/'MANIFEST.json']+[args.output_dir/e['file']for e in manifest['tasks'].values()]
    (args.output_dir/'public_source_manifest.json').write_text(json.dumps({'files':{
        p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(paths))}},indent=2)+'\n')
    (args.output_dir/'candidate_provenance.json').write_text(json.dumps(dict(
        task='combo_33',baseline_dir=str(args.baseline_dir),baseline_code_sha256=hashlib.sha256(original).hexdigest(),candidate_code_sha256=entry['sha256'],
        change='Keep existing high-score generic handle candidates first; candidates scoring0.1..0.2 additionally require same-frame public Molmo point agreement before explicit-mask RGB-D projection. Preserve original3D panel fit, point-count gates and geometry-exception handling.',
        public_api_only=True,shared_tool_changes=False,assets_changed=False,other_tasks_byte_identical=True),indent=2)+'\n')


if __name__=='__main__':main()
