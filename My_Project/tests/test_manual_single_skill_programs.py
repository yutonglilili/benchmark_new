from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
MANUAL = ROOT / "manual_codes/single_skill"
sys.path.insert(0, str(MANUAL))
import tools_common as tc
import runner
import oracle


def test_campaign_tasks_have_individual_manual_entries():
    selected = [task["task_id"] for wave in __import__("yaml").safe_load(
        (ROOT / "campaigns/archive/20260923/aspire_single_skill_24_waves.yaml").read_text()
    )["waves"] for task in wave["tasks"]]
    assert len(selected) == 24
    assert len(set(selected)) == 24
    for stem in selected:
        assert (MANUAL / f"{stem}.py").is_file()
        source = (MANUAL / f"{stem}.py").read_text()
        assert f'runner.run("{stem}"' in source
        assert stem in runner.TASKS


def test_sampled_xyzw_is_converted_to_ik_wxyz(monkeypatch):
    q_xyzw = np.array([0.1, 0.2, 0.3, 0.9])
    monkeypatch.setattr(tc, "sample_grasp_pose", lambda name: ([(np.zeros(3), q_xyzw)], [(np.ones(3), q_xyzw)]), raising=False)
    pre, grasp = tc.grasp_candidates("x")
    np.testing.assert_allclose(grasp[0][1], [0.9, 0.1, 0.2, 0.3])


def test_candidate_order_uses_approach_direction(monkeypatch):
    calls = []
    top = tc.topdown_wxyz()
    horizontal = tc.horizontal_wxyz([1, 0, 0])
    monkeypatch.setattr(tc, "sample_grasp_pose", lambda name: (
        [(np.zeros(3), tc.to_xyzw(horizontal)), (np.zeros(3), tc.to_xyzw(top))],
        [(np.ones(3), tc.to_xyzw(horizontal)), (np.ones(3), tc.to_xyzw(top))],
    ), raising=False)
    monkeypatch.setattr(tc, "open_gripper", lambda **kw: True, raising=False)
    monkeypatch.setattr(tc, "move_to", lambda *args, **kw: True, raising=False)
    monkeypatch.setattr(tc, "close_gripper", lambda **kw: True, raising=False)
    monkeypatch.setattr(tc, "check_object_in_hand", lambda **kw: True, raising=False)
    result = tc._execute_grasp("x", 0, prefer_top_down=True)
    assert result["index"] == 1


def test_navigation_failure_is_not_reported_as_success(monkeypatch, tmp_path):
    monkeypatch.setattr(tc, "geometry_of", lambda name: {
        "position": np.array([1., 0., 1.]), "points": np.array([[1., 0., 1.]] * 20),
        "extent": np.ones(3), "quaternion_wxyz": np.array([1., 0., 0., 0.]),
    })
    monkeypatch.setattr(tc, "get_navigation_pose", lambda a, b: np.array([1., 0., 0.]), raising=False)
    monkeypatch.setattr(tc, "navigate_to_pose", lambda goal: {"success": False, "requested_goal_reached": False}, raising=False)
    monkeypatch.setattr(tc, "save_current_observation", lambda name: None, raising=False)
    monkeypatch.setattr(tc, "have", lambda name: False)
    assert tc.navigate_to("x", max_rounds=2) is False


def test_world_axis_quaternion_composition_rotates_world_axis():
    q = tc.horizontal_wxyz([1., 0., 0.])
    rotated = tc.rotate_wxyz(q, [0., 0., 1.], np.pi / 2)
    np.testing.assert_allclose(tc._approach_vector(rotated), [0., 1., 0.], atol=1e-6)


def test_void_gripper_contract_does_not_abort_successful_contact(monkeypatch):
    monkeypatch.setattr(tc, 'move_to', lambda *args, **kw: True)
    monkeypatch.setattr(tc, 'close_gripper', lambda **kw: None, raising=False)
    monkeypatch.setattr(tc, 'check_object_in_hand', lambda **kw: True, raising=False)
    pose = (np.zeros(3), np.array([1., 0., 0., 0.]))
    assert tc._grasp_with_pair(pose, pose, 0) == (True, 'ok')


def test_void_gripper_contract_still_requires_contact(monkeypatch):
    monkeypatch.setattr(tc, 'move_to', lambda *args, **kw: True)
    monkeypatch.setattr(tc, 'close_gripper', lambda **kw: None, raising=False)
    monkeypatch.setattr(tc, 'check_object_in_hand', lambda **kw: False, raising=False)
    pose = (np.zeros(3), np.array([1., 0., 0., 0.]))
    assert tc._grasp_with_pair(pose, pose, 0) == (False, 'gripper')


def test_airfryer_close_uses_signed_reference_and_open_stays_inside_limits():
    # Task30 closes along +axis even when approached from its opposite side.
    assert oracle.signed_joint_delta(-.093319, .106681, .12, .106681) == .106681
    assert oracle.signed_joint_delta(-.176275, .023725, .144) == -.144
    assert oracle.signed_joint_delta(-89.715, .285, 98) == -89.715
    assert oracle.signed_joint_delta(-35.882,54.118,40,-35.882) == -35.882


def test_rotated_drawer_panel_is_not_selected_as_its_handle():
    panel=(.40,np.array([5.1911,-1.592,1.1905]),np.array([.4995,.0801,.2199]))
    handle=(.42,np.array([5.1941,-1.6141,1.239]),np.array([.2235,.0572,.0184]))
    selected=oracle.choose_handle_mesh([panel,handle])
    np.testing.assert_allclose(selected[1],handle[1])
