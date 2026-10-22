"""Freeze a public-geometry retreat while preserving active pinch feedback."""
import argparse
import ast
from pathlib import Path

from scripts.manual.build_combo_policy_extension_candidate import build


def source_extension(code):
    tree=ast.parse(code)
    active='pull_open'
    for node in tree.body:
        if (isinstance(node,ast.Assign)and isinstance(node.value,ast.Name)
                and any(isinstance(t,ast.Name)and t.id=='pull_open'for t in node.targets)):
            active=node.value.id
    nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name==active]
    assert len(nodes)==1
    body=ast.get_source_segment(code,nodes[0])
    body=body.replace('def '+active+'(', 'def guidance25_adaptive_pull_open(',1)
    old='            back = navigate_relative(forward_m=-.18)'
    assert body.count(old)==1
    body=body.replace(old,"""            if (object_name=='drawer on the dining table'
                    and globals().get('GUIDANCE25_KEEP_FIXTURE',False)):
                back=guidance25_precontact_retreat(grasp)
            else:
                back=navigate_relative(forward_m=-.18)""",1)
    helper=Path(__file__).with_name('combo25_pregrasp_retreat_public.py').read_text()
    return helper+'\n\n'+body+'\n\npull_open=guidance25_adaptive_pull_open\n'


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
