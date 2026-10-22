from __future__ import annotations

import ast
import importlib.util
from pathlib import Path
import sys

from robolab.agent_tools import create_default_registry


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = PROJECT_ROOT / 'scripts/validation' / 'acceptance_test_all_tools.py'


def _load_acceptance_module():
    spec = importlib.util.spec_from_file_location(
        "all_tools_acceptance_for_test", SCRIPT_PATH
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _dynamic_test_ids() -> set[str]:
    tree = ast.parse(SCRIPT_PATH.read_text(encoding="utf-8"), filename=str(SCRIPT_PATH))
    main = next(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "main"
    )
    assignment = next(
        node
        for node in ast.walk(main)
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "tests" for target in node.targets)
    )
    assert isinstance(assignment.value, ast.Dict)
    return {
        ast.literal_eval(key)
        for key in assignment.value.keys
        if key is not None
    }


def test_acceptance_script_covers_the_exact_registered_tool_set():
    acceptance = _load_acceptance_module()
    registered = set(create_default_registry().ids)

    assert len(registered) == 30
    assert len(acceptance.TOOL_ORDER) == 30
    assert set(acceptance.TOOL_ORDER) == registered
    assert _dynamic_test_ids() == registered


def test_acceptance_source_contract_audit_passes_for_all_tools():
    acceptance = _load_acceptance_module()

    audit = acceptance.source_audit(create_default_registry())

    assert audit["status"] == "pass"
    assert set(audit["tools"]) == set(acceptance.TOOL_ORDER)
    assert all(item["status"] == "pass" for item in audit["tools"].values())


def test_acceptance_cli_has_no_partial_or_skip_controls():
    source = SCRIPT_PATH.read_text(encoding="utf-8")

    for forbidden in (
        '"--phase"',
        '"--tools"',
        '"--skip"',
        '"--include-grasp"',
        '"--include-navigation"',
    ):
        assert forbidden not in source


def test_all_motion_tools_have_dynamic_acceptance_tests():
    registry = create_default_registry()
    tested = _dynamic_test_ids()
    motion_tools = {
        tool_id
        for tool_id in registry.ids
        if registry.definition(tool_id).spec.side_effect == "robot_motion"
    }

    assert motion_tools
    assert motion_tools <= tested


def test_multi_case_motion_coverage_is_fixed_by_contract():
    acceptance = _load_acceptance_module()

    assert acceptance.EXPECTED_DYNAMIC_CASE_COUNTS[
        "lift2.move_to_joint_positions@1"
    ] == 24
    assert acceptance.EXPECTED_DYNAMIC_CASE_COUNTS["lift2.move_hand@1"] == 21
    assert acceptance.EXPECTED_DYNAMIC_CASE_COUNTS["lift2.lift_arm@1"] == 2
    assert acceptance.EXPECTED_DYNAMIC_CASE_COUNTS["lift2.grasp_object@1"] == 2


def test_old_partial_tool_test_scripts_are_absent():
    for relative_path in (
        "scripts/test_tool_pool.py",
        "scripts/test_curobo_motion.py",
        "scripts/test_tool_pool.sh",
    ):
        assert not (PROJECT_ROOT / relative_path).exists()
