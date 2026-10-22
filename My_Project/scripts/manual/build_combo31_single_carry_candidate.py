"""Let the ordinary planner handle a cleared package's final carry motion."""
import argparse
import ast
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.build_combo_policy_extension_candidate import build


def extension(code):
    nodes=[n for n in ast.parse(code).body if isinstance(n,ast.FunctionDef)and n.name=='guidance_carry']
    assert len(nodes)==1
    source=ast.get_source_segment(code,nodes[0])
    anchor='    for waypoint in (first, second, target):'
    assert source.count(anchor)==1
    source=source.replace(anchor,'''    # Extraction has already raised and withdrawn this package. Ask the
    # same collision planner for one complete path to the SAME carry target;
    # it supplies its own continuous trajectory and collision checks.
    # Unextracted objects and larger climbs retain the staged trajectory.
    cleared_package=(held.get('index')=='public_side_edge'
        and held.get('source_withdrawn') is True
        and held.get('lift_done') is True
        and np.linalg.norm(target-start)<=.30 and 0.<=rise<=.15)
    waypoints=(target,) if cleared_package else (first, second, target)
    for waypoint in waypoints:''')
    return source+'\n\ncombo_compact_carry=guidance_carry\ncombo_compact_carry_arm_only=guidance_carry\n'


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--baseline-dir',type=Path,required=True)
    p.add_argument('--output-dir',type=Path,required=True)
    p.add_argument('--extension-path',type=Path,required=True)
    a=p.parse_args()
    a.extension_path.write_text(extension((a.baseline_dir/'task_31.py').read_text()))
    build(a.baseline_dir,a.output_dir,'combo_31',a.extension_path)
