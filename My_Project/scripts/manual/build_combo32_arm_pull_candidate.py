"""Reuse the proven source-drawer arm pull without retaining its handle."""
import argparse
import ast
from pathlib import Path

from scripts.manual.build_combo_policy_extension_candidate import build


def source_extension(code):
    functions = [n for n in ast.parse(code).body
                 if isinstance(n, ast.FunctionDef) and n.name == 'pull_open']
    assert len(functions) == 1
    body = ast.get_source_segment(code, functions[0])
    body = body.replace('def pull_open(', 'def guidance32_pull_open(', 1)
    old = "        pull_with_base = have('navigate_relative')\n        count = max(1, int(math.ceil(remaining/.02)))"
    assert body.count(old) == 1
    body = body.replace(old, """        # Keep the robot close enough to reach the snack after opening.
        # Preserve the normal release below; task25's retained-handle mode
        # belongs to its two-hand extraction, not this source opening.
        keep_source_close = object_name == 'drawer on the dining table'
        pull_with_base = have('navigate_relative') and not keep_source_close
        count = max(1, int(math.ceil(remaining/(.06 if keep_source_close else .02))))""", 1)
    old = '''                    reached = _continue_pull_with_base(waypoint, candidate_arm, max_corrections=2)
                    pull_with_base = reached'''
    assert body.count(old) == 1
    body = body.replace(old, '''                    if keep_source_close:
                        # Do not silently change the subsequent reach geometry.
                        break
                    reached = _continue_pull_with_base(waypoint, candidate_arm, max_corrections=2)
                    pull_with_base = reached''', 1)
    return body + '\n\npull_open = guidance32_pull_open\n'


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--baseline-dir', type=Path, required=True)
    p.add_argument('--output-dir', type=Path, required=True)
    p.add_argument('--extension-source', type=Path, required=True)
    args = p.parse_args()
    assert not args.extension_source.exists()
    assert args.extension_source.resolve().is_relative_to('/data-training/lyt/outputs')
    args.extension_source.write_text(source_extension((args.baseline_dir/'task_32.py').read_text()))
    build(args.baseline_dir, args.output_dir, 'combo_32', args.extension_source)
