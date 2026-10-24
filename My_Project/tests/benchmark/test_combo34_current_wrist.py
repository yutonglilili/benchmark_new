"""The bin placer must use measured wrist orientation after chassis turns."""
import ast
import numpy as np
import pytest
from pathlib import Path

from scripts.manual.build_combo34_current_wrist_candidate import patch_program


@pytest.mark.parametrize('target', ['trash can', 'plate'])
def test_delivery_retains_source_frame_and_only_bin_uses_measured_wrist(target):
    # Exercise the actual current full program's delivery function.
    baseline = Path('/data-training/lyt/manual_code_archives/20261025_manual_code_cleanup/project_combo_skill_formal/task_34.py')
    code = patch_program(baseline.read_text())
    function = next(n for n in ast.parse(code).body
                    if isinstance(n, ast.FunctionDef) and n.name == 'combo_deliver')
    calls = []
    pickup = (np.array([1., 2., 3.]), np.array([1., 0., 0., 0.]))
    current_xyzw = np.array([0., 0., np.sqrt(.5), np.sqrt(.5)])
    held = {'arm': 0, 'grasp': pickup, 'source_geometry': {'name': 'Fanta bottle'}}
    def place(h, source, points, **kwargs):
        calls.append((h.copy(), kwargs))
        return True
    scope = dict(combo_compact_carry=lambda h: True, combo_dock=lambda *a, **k: True,
        check_object_in_hand=lambda **k: True,
        combo_query=lambda name: {'points': np.zeros((12, 3))},
        get_current_eef_pose=lambda **k: ([0., 0., 1.], current_xyzw),
        to_wxyz=lambda q: np.asarray(q)[[3, 0, 1, 2]], place_held=place,
        home=lambda arm: True)
    exec(compile(ast.Module([function], type_ignores=[]), 'actual_combo_deliver', 'exec'), scope)
    assert scope['combo_deliver'](held, target, 'dining_room')
    recorded, options = calls[0]
    assert recorded['grasp'] is pickup
    assert 'fixed_grasp_transport' not in recorded
    if target == 'trash can':
        np.testing.assert_allclose(recorded['placement_quaternion_wxyz'], current_xyzw[[3, 0, 1, 2]])
        assert options['strict_orientation'] is True
    else:
        assert 'placement_quaternion_wxyz' not in recorded
        assert 'strict_orientation' not in options
    assert options['top_down'] is True
