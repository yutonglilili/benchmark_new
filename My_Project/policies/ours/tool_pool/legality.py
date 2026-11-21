"""Mechanical restrictions on deployable tool definitions and reusable parameter records."""

import ast
from .agent import DeliveryError

INSTANCE_KEYS = {
    "task_id",
    "instance_id",
    "seed",
    "seed_id",
    "canonical_seed_id",
    "execution_id",
    "record_id",
}
ANSWER_KEYS = {
    "seed_answers",
    "answers_by_seed",
    "answers_by_task",
    "private_capture",
    "ground_truth",
    "target_world_coordinates",
    "task_instance_pose",
    "private_reference",
}


def check_parameters(parameters):
    if not isinstance(parameters, list):
        raise DeliveryError("parameters must be a list")
    for item in parameters:
        if not isinstance(item, dict) or not all(
            isinstance(item.get(k), str) and item[k] for k in ("name", "source", "kind", "unit", "frame")
        ):
            raise DeliveryError("parameters must specify their origin, kind, unit and frame")
        if item["name"] in ANSWER_KEYS or item["kind"] in {"instance_answer", "seed_lookup", "private_truth"}:
            raise DeliveryError("instance-specific parameter")
        if (
            item.get("frame") == "world"
            and item.get("kind") in {"target_position", "object_pose", "target_waypoint"}
            and "value" in item
        ):
            raise DeliveryError("fixed instance target in world frame")


def check_reusable(code):
    tree = ast.parse(code)
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in ANSWER_KEYS:
            raise DeliveryError("private answer lookup: " + node.id)
        if isinstance(node, ast.Dict) and any(
            isinstance(k, ast.Constant) and isinstance(k.value, str) and k.value in ANSWER_KEYS for k in node.keys
        ):
            raise DeliveryError("private answer table")
        if (
            isinstance(node, ast.Subscript)
            and isinstance(node.slice, ast.Subscript)
            and isinstance(node.slice.slice, ast.Constant)
            and node.slice.slice.value in INSTANCE_KEYS
        ):
            raise DeliveryError("instance-indexed lookup in reusable tool")
