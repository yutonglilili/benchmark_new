"""Freeze public pre-close pose feedback, leaving the pull trajectory intact."""
import argparse
import ast
from pathlib import Path

from scripts.manual.build_combo_policy_extension_candidate import build


def source_extension(code):
    nodes=[n for n in ast.parse(code).body
           if isinstance(n,ast.FunctionDef)and n.name=='pull_open']
    assert len(nodes)==1
    body=ast.get_source_segment(code,nodes[0])
    body=body.replace('def pull_open(', 'def guidance25_precise_pull_open(',1)
    old='        preclose_pose = get_current_eef_pose(arm=candidate_arm)'
    assert body.count(old)==1
    body=body.replace(old,"""        if (object_name=='drawer on the dining table'
                and globals().get('GUIDANCE25_KEEP_FIXTURE',False)):
            if not guidance25_align_open_handle(grasp,quaternion,handle,candidate_arm):
                home(candidate_arm)
                continue
"""+old,1)
    helper=Path(__file__).with_name('combo25_handle_precision_public.py').read_text()
    return helper+'\n\n'+body+'\n\npull_open=guidance25_precise_pull_open\n'


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--baseline-dir',type=Path,required=True)
    p.add_argument('--output-dir',type=Path,required=True)
    p.add_argument('--extension-source',type=Path,required=True)
    args=p.parse_args()
    assert not args.extension_source.exists()
    assert args.extension_source.resolve().is_relative_to('/data-training/lyt/outputs')
    args.extension_source.write_text(source_extension((args.baseline_dir/'task_25.py').read_text()))
    build(args.baseline_dir,args.output_dir,'combo_25',args.extension_source)
