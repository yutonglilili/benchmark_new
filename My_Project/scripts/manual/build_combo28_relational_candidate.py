"""Try relational receiving descriptions through the complete public geometry gate."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


OBSERVER='''
def combo_open_cabinet_geometry():
    name='open cabinet next to microwave'
    rgb,_=get_env_observation()
    counter_masks=None
    counter_surface=None
    for pointer,noun in (
            (name,'open cabinet'),
            ('open wooden shelving unit next to the microwave','wooden shelf'),
            ('small wooden open cabinet','cabinet')):
        mask=select_visible_mask(pointer,verify_point=True,text_prompt=noun,rgb=rgb)
        if mask is None:continue
        yy,xx=np.nonzero(mask)
        if len(xx)<4 or xx.min()<2 or xx.max()>mask.shape[1]-3:continue
        if counter_masks is None:
            counter_masks=segment_sam3_text_prompt(rgb,'kitchen counter')
        counter_overlap=False
        for item in counter_masks:
            counter=np.asarray(item['mask'],dtype=bool)
            if counter.shape!=mask.shape or float(item.get('score',0.))<.2:continue
            overlap=float(np.count_nonzero(counter&mask))/max(1,int(mask.sum()))
            if overlap>=.8:
                counter_overlap=True
                break
        if counter_overlap:continue
        position,quaternion,extent,points,_=get_object_pose(name,return_bbox_extent=True,mask=mask)
        if position is None or points is None:continue
        points=np.asarray(points,dtype=float)
        if len(points)<12 or not np.isfinite(points).all():continue
        span=np.ptp(points,axis=0)
        if span[2]<.12 or min(span[:2])<.04 or max(span)>1.5:continue
        if counter_surface is None:
            observed_counter=geometry_of('kitchen counter')
            if observed_counter is None:return None
            cloud=np.asarray(observed_counter['points'],dtype=float)
            if (cloud.ndim!=2 or cloud.shape[1]!=3 or len(cloud)<12
                    or not np.isfinite(cloud).all()):return None
            counter_surface=float(np.percentile(cloud[:,2],75))
        if (float(np.percentile(points[:,2],10))<counter_surface-.06
                or float(np.percentile(points[:,2],90))<counter_surface+.08):continue
        _PERCEPTION_LABELS[name]=pointer
        _log('Verified receiving cabinet via public description: '+pointer)
        return dict(name=name,position=np.asarray(position,dtype=float),
            quaternion_wxyz=np.asarray(quaternion,dtype=float),
            extent=np.asarray(extent,dtype=float),points=points,approximate=False)
    return None

'''


def patch_program(code):
    start=code.index('\ndef combo_open_cabinet_geometry(')
    end=code.index('\ndef ',start+2)
    result=code[:start]+'\n'+OBSERVER+code[end:]
    compile(result,'task_28.py','exec')
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline-dir',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest=json.loads((args.baseline_dir/'MANIFEST.json').read_text())
    entry=manifest['tasks']['combo_28'];original=(args.baseline_dir/entry['file']).read_bytes()
    assert hashlib.sha256(original).hexdigest()==entry['sha256']
    code=patch_program(original.decode())
    freeze_manual_source(args.baseline_dir,args.output_dir)
    (args.output_dir/entry['file']).write_text(code)
    entry.update(sha256=hashlib.sha256(code.encode()).hexdigest(),status='unmeasured')
    (args.output_dir/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    paths=[args.output_dir/'MANIFEST.json']+[args.output_dir/e['file'] for e in manifest['tasks'].values()]
    (args.output_dir/'public_source_manifest.json').write_text(json.dumps({
        'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(paths))}},indent=2)+'\n')
    (args.output_dir/'candidate_provenance.json').write_text(json.dumps({
        'task':'combo_28','baseline_dir':str(args.baseline_dir),
        'baseline_code_sha256':hashlib.sha256(original).hexdigest(),
        'candidate_code_sha256':entry['sha256'],
        'change':'Each public relational mask must pass full lateral/overlap/3D/relative-counter-height checks. Rejection continues to the next description, instead of suppressing a valid alternate. Same thresholds; no simulator truth.',
        'public_api_only':True,'shared_tool_changes':False,
        'other_tasks_byte_identical':True},indent=2)+'\n')


if __name__=='__main__':
    main()
