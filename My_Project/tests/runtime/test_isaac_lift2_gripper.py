"""Actuator step budgets, using the real command method without Isaac startup."""

from types import SimpleNamespace

import numpy as np
import pytest

from robolab.core.runtime.isaac_lift2 import IsaacLift2Runtime


def runtime(*, prior=1.0, closed=False, initial=(.044, .044), samples=None):
    robot = object.__new__(IsaacLift2Runtime)
    robot._action = np.zeros((1, 2))
    robot.schema = SimpleNamespace(gripper_term=lambda name: name)
    robot._term_slice = lambda name, count: slice(0, 1) if name == 'left' else slice(1, 2)
    robot._gripper_closed_command = {0: closed, 1: False}
    if prior is not None:
        robot._gripper_opening_fraction_command = {0: prior, 1: 1.0}
    robot._object_in_hand = {0: 'previous', 1: 'other'}
    robot._last_terminated = robot._last_truncated = False
    robot.positions = np.array(initial)
    robot.steps = []
    robot.released = []
    robot.release_grasp_retention = lambda arm: robot.released.append(arm)
    robot._gripper_joint_positions = lambda arm: robot.positions.copy()
    robot._detect_grasped_object = lambda arm: None
    def step():
        robot.steps.append(robot._action.copy())
        if samples is not None:
            robot.positions = np.asarray(samples(len(robot.steps)))
    robot._step_once = step
    return robot


@pytest.mark.parametrize('arm', [0, 1])
def test_repeated_full_open_holds_target_for_three_confirmation_steps(arm):
    robot = runtime()
    assert robot.command_gripper(arm, 1.0)
    assert len(robot.steps) == 3
    np.testing.assert_array_equal(robot.steps, np.zeros((3, 1, 2)))
    assert robot.released == [arm]
    assert robot._object_in_hand[arm] is None
    assert not robot._gripper_closed_command[arm]


@pytest.mark.parametrize('bad_step', [1, 2, 3])
def test_any_failed_confirmation_uses_full_original_budget_without_half_close(bad_step):
    robot = runtime(samples=lambda step: (.041, .044) if step == bad_step else (.044, .044))
    assert robot.command_gripper(0, 1.0)
    assert len(robot.steps) == 32
    assert all(step[0, 0] == 0.0 for step in robot.steps)


@pytest.mark.parametrize('kwargs', [
    {'prior': 0.0, 'closed': True},
    {'prior': .5},
    {'prior': None},
    {'initial': (.041, .044)},
    {'initial': (.044, .041)},
    {'initial': (float('nan'), .044)},
    {'initial': (float('inf'), .044)},
])
def test_noneligible_open_retains_half_open_transition_and_original_budget(kwargs):
    robot = runtime(**kwargs)
    assert robot.command_gripper(0, 1.0) == bool(np.all(robot.positions >= .042))
    assert len(robot.steps) == 32
    assert robot.steps[0][0, 0] == .5
    assert all(step[0, 0] == 0.0 for step in robot.steps[1:])


@pytest.mark.parametrize('prior', [0.0, 1.0])
def test_close_retains_transition_contact_detection_and_full_budget(prior):
    robot = runtime(prior=prior)
    robot._detect_grasped_object = lambda arm: 'contact'
    assert robot.command_gripper(0, 0.0)
    assert len(robot.steps) == 32
    assert robot.steps[0][0, 0] == .5
    assert all(step[0, 0] == 1.0 for step in robot.steps[1:])
    assert robot._object_in_hand[0] == 'contact'
    assert robot._gripper_closed_command[0]
    assert robot.released == []


def test_partial_open_retains_original_interval():
    robot = runtime()
    robot.command_gripper(0, .75)
    assert len(robot.steps) == 32
    assert robot.steps[0][0, 0] == .5
    assert all(step[0, 0] == .25 for step in robot.steps[1:])


@pytest.mark.parametrize('budget', [0, 1, 2, 3, 8])
def test_repeated_open_respects_callers_smaller_budget(budget):
    robot = runtime()
    robot.command_gripper(0, 1.0, max_steps=budget)
    assert len(robot.steps) == min(budget, 3)


@pytest.mark.parametrize('field', ['_last_terminated', '_last_truncated'])
def test_repeated_open_stops_when_environment_finishes(field):
    robot = runtime()
    def step():
        robot.steps.append(robot._action.copy())
        setattr(robot, field, True)
    robot._step_once = step
    robot.command_gripper(0, 1.0)
    assert len(robot.steps) == 1


def test_confirmation_failure_reports_measured_failure_after_full_budget():
    robot = runtime(samples=lambda step: (.041, .044))
    assert not robot.command_gripper(0, 1.0)
    assert len(robot.steps) == 32
