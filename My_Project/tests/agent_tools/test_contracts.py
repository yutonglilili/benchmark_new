from __future__ import annotations

import inspect

import numpy as np

from robolab.agent_tools import (
    create_default_registry,
    read_literal_agent_tools,
    read_literal_task_instruction,
    render_tool_spec_docs,
)


def _signature(tool_id: str):
    return create_default_registry().definition(tool_id).signature


def test_motion_signatures_and_defaults_match_project_contract():
    assert tuple(_signature("lift2.move_hand@1").parameters) == (
        "target_pose",
        "arm",
        "allow_lift",
    )
    solve = _signature("lift2.solve_ik@1").parameters
    assert tuple(solve) == (
        "position",
        "quaternion_wxyz",
        "arm",
        "offset_translation",
        "include_lift",
    )
    np.testing.assert_array_equal(
        solve["offset_translation"].default, np.zeros(3)
    )
    direct = _signature("lift2.move_to_joint_positions@1").parameters
    assert tuple(direct) == (
        "target_joint_positions",
        "max_steps",
        "settle_steps",
    )
    assert direct["max_steps"].default == 20
    assert direct["settle_steps"].default == 10


def test_navigation_and_molmo_parameter_names_match_project_contract():
    assert tuple(_signature("lift2.navigate_to_pose@1").parameters) == ("pose_2d",)
    assert tuple(_signature("lift2.get_navigation_pose@1").parameters) == (
        "P_table",
        "P_object",
    )
    assert tuple(_signature("lift2.measure_surface_clearance@1").parameters) == (
        "P_surface",
        "surface_kind",
    )
    assert tuple(_signature("lift2.navigate_relative@1").parameters) == (
        "forward_m",
        "lateral_m",
        "delta_yaw",
        "final_xy_tolerance",
        "final_yaw_tolerance",
    )
    assert tuple(_signature("lift2.point_prompt_molmo@1").parameters) == (
        "image",
        "text_prompt",
    )


def test_every_definition_has_context_hidden_from_public_signature():
    registry = create_default_registry()
    for tool_id in registry.ids:
        item = registry.definition(tool_id)
        assert next(iter(inspect.signature(item.implementation).parameters)) == "ctx"
        assert "ctx" not in item.signature.parameters
        assert item.spec.python_signature == str(item.signature)


def test_task_tools_are_readable_without_importing_isaac():
    registry = create_default_registry()
    selected = read_literal_agent_tools("robolab/tasks/apple_plate.py")
    assert len(selected) == 30
    assert "lift2.move_hand@1" in selected
    assert set(selected) == set(registry.ids)


def test_task_instruction_is_readable_without_importing_isaac():
    assert read_literal_task_instruction("robolab/tasks/apple_plate.py") == (
        "Pick up the apple and place it on the plate."
    )
    assert read_literal_task_instruction(
        "robolab/tasks/apple_plate.py", "vague"
    ) == "Put the apple on the plate."


def test_static_tool_docs_match_bound_doc_format():
    registry = create_default_registry()
    selected = read_literal_agent_tools("robolab/tasks/apple_plate.py")
    specs = [registry.definition(tool_id).spec for tool_id in selected]
    docs = render_tool_spec_docs(specs)
    assert "sample_grasp_pose(object_name: 'str', pregrasp_distance_m: 'float' = 0.06, graspnet_top_k: 'int' = 3, grasp_depth_adjustment_m: 'float' = 0.0)" in docs
    assert "ctx" not in docs
