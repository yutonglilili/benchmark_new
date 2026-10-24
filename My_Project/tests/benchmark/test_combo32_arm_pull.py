import ast
import math
from pathlib import Path

import numpy as np
import pytest

from scripts.manual.build_combo32_arm_pull_candidate import source_extension


@pytest.mark.parametrize('source,blocked', [(True, False), (True, True), (False, False)])
def test_source_pull_keeps_base_fixed_and_releases_handle(source, blocked):
    code = (Path('/data-training/lyt/manual_code_archives/20261025_manual_code_cleanup/project_combo_skill_formal/task_32.py')).read_text()
    extension = source_extension(code)
    compile(extension, '<source-drawer-extension>', 'exec')
    node = ast.parse(extension).body[0]
    state = dict(tcp=np.array([.5, 0., .8]), bases=0, opened=0, pulls=[])

    def pose(**kwargs):
        return state['tcp'].copy(), [0., 0., 0., 1.]

    def move(position, *args, **kwargs):
        position = np.asarray(position)
        if position[0] < .499:
            state['pulls'].append(position.copy())
            if blocked:
                return False
        state['tcp'] = position.copy()
        return True

    def base(position, *args, **kwargs):
        state['bases'] += 1
        state['tcp'] = np.asarray(position).copy()
        return True

    def opened(**kwargs):
        state['opened'] += 1
        return True

    scope = dict(np=np, math=math, ARM_PRIMARY=0,
                 have=lambda name: True, _log=lambda message: None,
                 get_robot_position=lambda: ([0., 0., 0.], None, 0.),
                 handle_fits_panel=lambda *args: True,
                 observed_drawer_pull_direction=lambda *args: np.array([-1., 0., 0.]),
                 horizontal_wxyz=lambda v: [1., 0., 0., 0.],
                 rotate_wxyz=lambda q, *args: q,
                 combo_planned_drawer_pregrasp=lambda *args: True,
                 try_move_to=move, get_current_eef_pose=pose,
                 close_gripper=lambda **kwargs: True, open_gripper=opened,
                 check_object_in_hand=lambda **kwargs: True,
                 combo_stabilize_pull_grasp=lambda *args: True,
                 _continue_pull_with_base=base,
                 combo_reobserve_pull_handle=lambda *args: None,
                 home=lambda arm: True)
    exec(compile(ast.Module(body=[node], type_ignores=[]), '<pull>', 'exec'), scope)
    points = np.array([[.5, 0., .8], [.5, 0., .8]])
    name = 'drawer on the dining table' if source else 'drawer on the coffee table'
    result = scope['guidance32_pull_open'](name, .18,
                                         observed=({'points': points}, {'points': points}))
    assert result is not blocked
    assert state['opened'] >= 2  # pre-grasp and release; no retained-fixture mode
    if source:
        assert state['bases'] == 0
        if not blocked:
            assert len(state['pulls']) == 3
            np.testing.assert_allclose(np.diff([.5]+[p[0] for p in state['pulls']]), -.06)
    else:
        assert state['bases'] == 9
