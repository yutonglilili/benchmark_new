# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


BASE_DIRECTIONS = ("forward", "backward", "left", "right", "turn_left", "turn_right")


@dataclass(frozen=True)
class SkillStep:
    name: str
    params: dict[str, Any] = field(default_factory=dict)
    arm: str | None = None
    base: bool = False
    success: str | None = None


def _step(name: str, arm: str | None = None, base: bool = False, success: str | None = None, **params) -> SkillStep:
    return SkillStep(name=name, params=params, arm=arm, base=base, success=success)


def grasp(object: str, arm: str | None = None, success: str | None = None, **params) -> SkillStep:
    return _step("grasp", arm=arm, success=success, object=object, **params)


def place(object: str, target: str, arm: str | None = None, success: str | None = None, **params) -> SkillStep:
    return _step("place", arm=arm, success=success, object=object, target=target, **params)


def open_gripper(arm: str | None = None, success: str | None = None, **params) -> SkillStep:
    return _step("open_gripper", arm=arm, success=success, **params)


def close_gripper(arm: str | None = None, success: str | None = None, **params) -> SkillStep:
    return _step("close_gripper", arm=arm, success=success, **params)


def move_arm_to(
    target: str | None = None,
    arm: str | None = None,
    *,
    position: tuple[float, float, float] | None = None,
    offset: tuple[float, float, float] = (0.0, 0.0, 0.0),
    gripper: str | float | None = None,
    success: str | None = None,
    **params,
) -> SkillStep:
    """Move one TCP to a scene object or an absolute world position."""
    if target is None and position is None:
        raise ValueError("move_arm_to requires target=... or position=(x, y, z).")
    return _step(
        "move_arm_to",
        arm=arm,
        success=success,
        target=target,
        position=position,
        offset=offset,
        gripper=gripper,
        **params,
    )


def dual_arm(left: SkillStep, right: SkillStep, success: str | None = None, **params) -> SkillStep:
    """Execute left and right child skills in synchronized simulation loops."""
    return _step("dual_arm", success=success, left=left, right=right, **params)


def go_home(arm: str | None = None, success: str | None = None, **params) -> SkillStep:
    """Return one arm, or every active arm, to its reset pose without moving the base or lift."""
    return _step("go_home", arm=arm, success=success, **params)


def move_base(
    direction: str,
    amount: float,
    *,
    speed: float | None = None,
    success: str | None = None,
    **params,
) -> SkillStep:
    """Move in a discrete direction; amount is meters or radians."""
    direction = direction.lower()
    if direction not in BASE_DIRECTIONS:
        raise ValueError(f"Unknown base direction {direction!r}; expected one of {BASE_DIRECTIONS}.")
    return _step(
        "move_base",
        base=True,
        success=success,
        direction=direction,
        amount=float(amount),
        speed=speed,
        **params,
    )


def base_forward(distance: float, **params) -> SkillStep:
    return move_base("forward", distance, **params)


def base_backward(distance: float, **params) -> SkillStep:
    return move_base("backward", distance, **params)


def base_left(distance: float, **params) -> SkillStep:
    return move_base("left", distance, **params)


def base_right(distance: float, **params) -> SkillStep:
    return move_base("right", distance, **params)


def base_turn_left(angle: float, **params) -> SkillStep:
    return move_base("turn_left", angle, **params)


def base_turn_right(angle: float, **params) -> SkillStep:
    return move_base("turn_right", angle, **params)


def move_base_to(target: str, success: str | None = None, **params) -> SkillStep:
    return _step("move_base_to", base=True, success=success, target=target, **params)


def delta_base(x: float, y: float, yaw: float, success: str | None = None, **params) -> SkillStep:
    return _step("delta_base", base=True, success=success, x=x, y=y, yaw=yaw, **params)


def press(target: str, arm: str | None = None, success: str | None = None, **params) -> SkillStep:
    return _step("press", arm=arm, success=success, target=target, **params)


def turn(target: str, arm: str | None = None, success: str | None = None, **params) -> SkillStep:
    return _step("turn", arm=arm, success=success, target=target, **params)


def open_articulation(target: str, arm: str | None = None, success: str | None = None, **params) -> SkillStep:
    return _step("open_articulation", arm=arm, success=success, target=target, **params)


def resolve_skill_arm(step: SkillStep, robot_profile) -> str | None:
    if step.arm is not None:
        return step.arm
    if robot_profile.default_arm is not None:
        return robot_profile.default_arm
    if len(robot_profile.active_arms) == 1:
        return robot_profile.active_arms[0]
    return None


def validate_skill_plan(skill_plan: list[SkillStep] | tuple[SkillStep, ...], robot_profile) -> None:
    manip_skills = {
        "grasp", "place", "open_gripper", "close_gripper", "move_arm_to",
        "press", "turn", "open_articulation",
    }
    base_skills = {"move_base", "move_base_to", "delta_base"}
    valid_arms = set(robot_profile.active_arms)

    def validate_step(step: SkillStep, label: str, forced_arm: str | None = None) -> None:
        if not isinstance(step, SkillStep):
            raise TypeError(f"{label} must be a SkillStep, got {type(step).__name__}.")
        if step.name == "go_home":
            if step.arm is not None and valid_arms and step.arm not in valid_arms:
                raise ValueError(f"{label} selected arm {step.arm!r}, not in active_arms={robot_profile.active_arms}.")
            return
        if step.name == "dual_arm":
            if not {"left", "right"}.issubset(valid_arms):
                raise ValueError(f"{label} requires active left and right arms; got {robot_profile.active_arms}.")
            for child_arm in ("left", "right"):
                child = step.params.get(child_arm)
                if not isinstance(child, SkillStep):
                    raise ValueError(f"{label} requires a SkillStep in params[{child_arm!r}].")
                validate_step(child, f"{label}.{child_arm}", forced_arm=child_arm)
            return
        if step.name in base_skills and not robot_profile.active_base:
            raise ValueError(f"{label} ({step.name}) requires robot_profile.active_base=True.")
        if step.name not in manip_skills:
            return
        arm = forced_arm or resolve_skill_arm(step, robot_profile)
        if arm is None:
            raise ValueError(f"{label} ({step.name}) has no arm; set step.arm or robot_profile.default_arm.")
        if forced_arm is not None and step.arm not in (None, forced_arm):
            raise ValueError(f"{label} must use arm={forced_arm!r}, got {step.arm!r}.")
        if valid_arms and arm not in valid_arms:
            raise ValueError(f"{label} resolved arm {arm!r}, not in active_arms={robot_profile.active_arms}.")

    for index, plan_step in enumerate(skill_plan):
        validate_step(plan_step, f"Skill step {index}")
