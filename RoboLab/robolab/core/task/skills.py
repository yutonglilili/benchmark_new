# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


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
    manip_skills = {"grasp", "place", "open_gripper", "close_gripper", "press", "turn", "open_articulation"}
    valid_arms = set(robot_profile.active_arms)

    for idx, step in enumerate(skill_plan):
        if step.name in {"move_base_to", "delta_base"} and not robot_profile.active_base:
            raise ValueError(
                f"Skill step {idx} ({step.name}) requires a mobile base, "
                f"but robot_profile.active_base is False."
            )

        if step.name not in manip_skills:
            continue

        arm = resolve_skill_arm(step, robot_profile)
        if arm is None:
            raise ValueError(
                f"Skill step {idx} ({step.name}) has no arm. Set step.arm or "
                "robot_profile.default_arm in the task file."
            )
        if valid_arms and arm not in valid_arms:
            raise ValueError(
                f"Skill step {idx} ({step.name}) resolved arm '{arm}' is not "
                f"in robot_profile.active_arms={robot_profile.active_arms}."
            )

