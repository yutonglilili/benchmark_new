import math
import ast
from pathlib import Path
import numpy as np
import pytest

from scripts.manual.build_combo28_retreat_candidate import RETREAT_HELPER, patch_program


def run_retreat(responses, *, moved=False, lost=False):
    calls = []
    rejected = {'success': False, 'failure_code': 'GOAL_IN_COLLISION',
                'planner': {'executed': False}}
    def navigate_relative(**kwargs):
        calls.append(kwargs['forward_m'])
        return responses[len(calls)-1] if len(calls)<=len(responses) else rejected
    scope = dict(np=np, math=math, navigate_relative=navigate_relative,
        get_robot_position=lambda: ([.02 if moved and calls else 0., 0., 0.], None, 0.),
        check_object_in_hand=lambda **kwargs: not lost)
    exec(RETREAT_HELPER, scope)
    return scope['combo_source_retreat'](0), calls


def test_farther_goal_after_unchanged_source_collision():
    rejected = {'success': False, 'failure_code': 'GOAL_IN_COLLISION',
                'planner': {'executed': False}}
    result, calls = run_retreat([rejected, {'success': True}])
    assert result['success'] and calls == [-.18, -.36]


@pytest.mark.parametrize('failure', ['PAYLOAD_CONTACT_LOST', 'NO_COLLISION_FREE_PATH', 'MAP_BUILD_FAILED'])
def test_other_failures_never_trigger_farther_motion(failure):
    result, calls = run_retreat([{'success': False, 'failure_code': failure,
                                'planner': {'executed': False}}])
    assert not result['success'] and calls == [-.18]


@pytest.mark.parametrize('moved,lost', [(True,False),(False,True)])
def test_changed_base_or_lost_contact_stops_retry(moved,lost):
    result, calls = run_retreat([], moved=moved, lost=lost)
    assert not result['success'] and calls == [-.18]


def test_source_retreat_is_bounded():
    result, calls = run_retreat([])
    assert not result['success'] and calls == [-.18, -.36, -.54]


@pytest.mark.parametrize('folded,contact,expected_calls', [
    (False,True,['fold']),
    (True,False,['fold','contact']),
    (True,True,['fold','contact','retreat','contact']),
])
def test_tabletop_candidate_checks_arm_and_contact_before_base_motion(folded,contact,expected_calls):
    source = Path('/data-training/lyt/manual_code_archives/20261025_manual_code_cleanup/project_combo_skill_formal/task_28.py')
    code = patch_program(source.read_text(), fold_first=True)
    node = next(n for n in ast.parse(code).body
                if isinstance(n,ast.FunctionDef) and n.name=='combo_compact_carry')
    calls = []
    scope = dict(combo_compact_carry_arm_only=lambda held:calls.append('fold') or folded,
                 check_object_in_hand=lambda **kw:calls.append('contact') or contact,
                 combo_source_retreat=lambda arm:calls.append('retreat') or {'success':True})
    exec(compile(ast.Module(body=[node],type_ignores=[]),'candidate_wrapper','exec'),scope)
    assert scope['combo_compact_carry']({'arm':0}) is (folded and contact)
    assert calls == expected_calls


@pytest.mark.parametrize('posture_flag,expected',[(None,True),('carry_posture_retained',False),('carry_posture_partial',False)])
def test_verified_fold_can_continue_to_receiving_navigation_without_extra_base_step(posture_flag,expected):
    source=Path('/data-training/lyt/manual_code_archives/20261025_manual_code_cleanup/project_combo_skill_formal/task_28.py')
    code=patch_program(source.read_text(),fold_first=True,skip_source_retreat=True)
    node=next(n for n in ast.parse(code).body if isinstance(n,ast.FunctionDef)
              and n.name=='combo_compact_carry')
    def forbidden(*args,**kwargs):raise AssertionError('No source retreat in this candidate')
    scope=dict(combo_compact_carry_arm_only=lambda held:True,
               check_object_in_hand=lambda **kwargs:True,combo_source_retreat=forbidden)
    exec(compile(ast.Module(body=[node],type_ignores=[]),'verified_fold_wrapper','exec'),scope)
    held={'arm':0}
    if posture_flag:held[posture_flag]=True
    assert scope['combo_compact_carry'](held) is expected
