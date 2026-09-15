from __future__ import annotations

import ast
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
import pytest

from robolab.core.motion.lift2_base_curobo import (
    BASE_CSPACE_JOINT_NAMES,
    CAPX_BASE_POSITION_TOLERANCE,
    CAPX_BASE_YAW_TOLERANCE,
    CAPX_BATCH_SIZE,
    CAPX_DEFAULT_ATTACHED_OBJECT_SCALE,
    CAPX_MAX_ATTEMPTS_PER_CALL,
    CAPX_MAX_INTER_DISTANCE,
    CAPX_TIMEOUT_S,
)
from robolab.core.runtime import Lift2RuntimeFacade


ROOT = Path(__file__).resolve().parents[2]


def test_base_urdf_has_exact_capx_virtual_joint_chain_and_limits():
    tree = ET.parse(ROOT / "assets/robots/ARX-lift2/urdf/lift2.urdf")
    joints = {joint.attrib["name"]: joint for joint in tree.findall("joint")}

    assert tuple(joints[name].attrib["type"] for name in BASE_CSPACE_JOINT_NAMES) == (
        "prismatic",
        "prismatic",
        "revolute",
    )
    assert [joints[name].find("parent").attrib["link"] for name in BASE_CSPACE_JOINT_NAMES] == [
        "base_footprint_x",
        "base_footprint_y",
        "base_footprint_rz",
    ]
    assert [joints[name].find("child").attrib["link"] for name in BASE_CSPACE_JOINT_NAMES] == [
        "base_footprint_y",
        "base_footprint_rz",
        "base_link",
    ]
    limits = [joints[name].find("limit") for name in BASE_CSPACE_JOINT_NAMES]
    np.testing.assert_allclose(
        [float(limit.attrib["lower"]) for limit in limits],
        [-5.0, -5.0, -2.0 * np.pi],
    )
    np.testing.assert_allclose(
        [float(limit.attrib["upper"]) for limit in limits],
        [5.0, 5.0, 2.0 * np.pi],
    )


def test_base_planner_constants_preserve_capx_values():
    assert CAPX_BATCH_SIZE == 2
    assert CAPX_MAX_ATTEMPTS_PER_CALL == 50
    assert CAPX_TIMEOUT_S == 60.0
    assert CAPX_MAX_INTER_DISTANCE == 0.01
    assert CAPX_BASE_POSITION_TOLERANCE == 0.005
    assert CAPX_BASE_YAW_TOLERANCE == 0.03
    assert CAPX_DEFAULT_ATTACHED_OBJECT_SCALE == 0.8


def test_base_planner_keeps_held_object_in_collision_model():
    source = (
        ROOT / "robolab/core/motion/lift2_base_curobo.py"
    ).read_text(encoding="utf-8")
    assert 'ATTACHMENT_LINKS = ("left_attached_object", "right_attached_object")' in source
    assert "collision_mesh_count" in source
    assert "manager.attach(" in source
    assert "num_spheres=16" in source
    assert "manager.detach(link_name=link_name)" in source
    assert "No live collision meshes found for held object" in source


def test_collision_kernel_uses_bounded_workers_without_dropping_obstacles():
    regular = (
        ROOT
        / "third_party/curobo/curobo/_src/geom/collision/wp_collision_kernel.py"
    ).read_text(encoding="utf-8")
    swept = (
        ROOT
        / "third_party/curobo/curobo/_src/geom/collision/wp_sweep_collision_kernel.py"
    ).read_text(encoding="utf-8")
    for source in (regular, swept):
        assert "OBSTACLE_WORKERS_PER_SPHERE = wp.constant(128)" in source
        assert "while obs_local_idx < obs_set.n_per_env[env_idx]" in source
        assert "obs_local_idx += OBSTACLE_WORKERS_PER_SPHERE" in source


def test_runtime_facade_routes_navigation_to_agent_tool_backend_without_curobo():
    calls = []

    class Backend:
        def navigate_to_pose(self, goal, **kwargs):
            calls.append((goal, kwargs))
            return {"planned": True, "executed": True, "reached": True}

    runtime = Lift2RuntimeFacade(Backend())
    result = runtime.navigate_to_pose(
        (1.0, 2.0, 0.3), candidate_index=2
    )
    assert result["reached"]
    assert calls == [((1.0, 2.0, 0.3), {
        "candidate_index": 2,
        "requested_goal_pose": None,
        "candidate_waypoints": None,
        "footprint_joint_positions": None,
        "debug_call_number": None,
        "debug_movement_number": None,
        "final_xy_tolerance": 0.08,
        "final_yaw_tolerance": pytest.approx(0.13962634015954636),
        "footprint_scope": "full",
    })]


def test_collision_extractor_requires_collision_api_and_excludes_robot():
    source = ast.parse(
        (ROOT / "robolab/core/navigation/curobo_scene.py").read_text(
            encoding="utf-8"
        )
    )
    text = ast.unparse(source)
    assert "UsdPhysics.CollisionAPI(prim)" in text
    assert "excluded_no_collision_api" in text
    assert "prim_path.startswith(robot_prefix)" in text
    assert "excluded_robot_geometry" in text


def test_navigation_diagnostic_covers_four_navigation_tools():
    source = (
        ROOT / "tests/scripts/test_navigation_tools_diagnostic.py"
    ).read_text(encoding="utf-8")
    assert '"lift2.navigate_to_pose@1"' in source
    assert 'self.tools["navigate_to_pose"]' in source
    assert "candidate_attempts" in source
    assert '"lift2.find_object_base_rotate@1"' in source
