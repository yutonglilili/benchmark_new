from __future__ import annotations

import ast
import typing
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TRIAL_SOURCE = ROOT / "policies/cap-x/capx/envs/trial.py"


def _load_finished_predicate():
    tree = ast.parse(TRIAL_SOURCE.read_text())
    function = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "_task_execution_finished"
    )
    namespace = {"Any": typing.Any}
    exec(compile(ast.Module(body=[function], type_ignores=[]), str(TRIAL_SOURCE), "exec"), namespace)
    return namespace["_task_execution_finished"]


_task_execution_finished = _load_finished_predicate()


def test_completed_task_stops_before_multi_turn_decision():
    assert _task_execution_finished({"task_completed": True}, 1.0, True)


def test_terminated_environment_stops_even_without_completion_flag():
    assert _task_execution_finished({}, 0.0, True)


def test_incomplete_step_still_allows_multi_turn_decision():
    assert not _task_execution_finished({"task_completed": False}, 0.0, False)
