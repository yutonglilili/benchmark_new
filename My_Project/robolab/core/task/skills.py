# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any


BASE_DIRECTIONS = ("forward", "backward", "left", "right", "turn_left", "turn_right")
PNP_OFFSET_PHASES = (
    "pre_grasp",
    "grasp",
    "post_grasp",
    "pre_place",
    "place",
    "post_place",
)


@dataclass(frozen=True)
class PnPOffsets:
    """Named task-level TCP offsets for one complete pick-and-place operation."""

    name: str
    pre_grasp: tuple[float, float, float]
    grasp: tuple[float, float, float]
    post_grasp: tuple[float, float, float]
    pre_place: tuple[float, float, float]
    place: tuple[float, float, float]
    post_place: tuple[float, float, float]

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("PnPOffsets.name must not be empty.")
        for phase in PNP_OFFSET_PHASES:
            raw_offset = getattr(self, phase)
            if len(raw_offset) != 3:
                raise ValueError(
                    f"PnPOffsets {self.name!r} phase {phase!r} must contain (x, y, z), "
                    f"got {raw_offset!r}."
                )
            offset = tuple(float(value) for value in raw_offset)
            if not all(math.isfinite(value) for value in offset):
                raise ValueError(
                    f"PnPOffsets {self.name!r} phase {phase!r} contains a non-finite value: "
                    f"{raw_offset!r}."
                )
            object.__setattr__(self, phase, offset)


@dataclass(frozen=True)
class SkillStep:
    name: str
    params: dict[str, Any] = field(default_factory=dict)
    arm: str | None = None
    base: bool = False
    success: str | None = None


def _step(name: str, arm: str | None = None, base: bool = False, success: str | None = None, **params) -> SkillStep:
    return SkillStep(name=name, params=params, arm=arm, base=base, success=success)


def grasp(
    object: str,
    arm: str | None = None,
    success: str | None = None,
    *,
    pnp_offsets: PnPOffsets,
    **params,
) -> SkillStep:
    return _step(
        "grasp",
        arm=arm,
        success=success,
        object=object,
        pnp_offsets=pnp_offsets,
        **params,
    )


def place(
    object: str,
    target: str,
    arm: str | None = None,
    success: str | None = None,
    *,
    pnp_offsets: PnPOffsets,
    **params,
) -> SkillStep:
    return _step(
        "place",
        arm=arm,
        success=success,
        object=object,
        target=target,
        pnp_offsets=pnp_offsets,
        **params,
    )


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


def waypoint_skill(
    skill_file: str,
    *,
    arm: str | None = None,
    success: str | None = None,
    navigate: bool = True,
    **params,
) -> SkillStep:
    """Replay captured base poses and execute an absolute-IK waypoint file.

    ``navigate=True`` first plans to the initial captured base pose and then
    replays every later captured base pose once per ``capture_group``.
    ``navigate=False`` executes the skill without base navigation. Other
    keyword arguments configure navigation and captured-base replay.
    """
    if not str(skill_file).strip():
        raise ValueError("waypoint_skill requires a non-empty skill_file.")
    return _step(
        "waypoint_skill",
        arm=arm,
        success=success,
        skill_file=str(skill_file),
        navigate=bool(navigate),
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


def navigate_to_object(
    object: str,
    *,
    purpose: str = "reach",
    arm: str | None = None,
    success: str | None = None,
    **params,
) -> SkillStep:
    """Navigate the mobile base to a computed docking pose near an object."""
    return _step(
        "navigate_to_object",
        arm=arm,
        base=True,
        success=success,
        object=object,
        purpose=purpose,
        **params,
    )


def navigate_to_pose(
    pose: tuple[float, float] | tuple[float, float, float],
    *,
    success: str | None = None,
    **params,
) -> SkillStep:
    """Navigate the mobile base to a scene-local (x, y[, yaw]) pose."""
    if len(pose) not in (2, 3):
        raise ValueError(f"navigate_to_pose pose must be (x, y) or (x, y, yaw), got {pose!r}.")
    payload = {"x": float(pose[0]), "y": float(pose[1])}
    if len(pose) == 3:
        payload["yaw"] = float(pose[2])
    return _step("navigate_to_pose", base=True, success=success, **payload, **params)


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


def resolve_pnp_offsets(step: SkillStep) -> PnPOffsets:
    """Return and validate the task-selected offset group for a grasp/place step."""
    offsets = step.params.get("pnp_offsets")
    if not isinstance(offsets, PnPOffsets):
        raise TypeError(
            f"{step.name} requires pnp_offsets=PnPOffsets(...); define the offset group "
            "in the task file and select it in the skill plan."
        )
    return offsets


def validate_skill_plan(skill_plan: list[SkillStep] | tuple[SkillStep, ...], robot_profile) -> None:
    manip_skills = {
        "grasp", "place", "open_gripper", "close_gripper", "move_arm_to",
        "press", "turn", "open_articulation", "waypoint_skill",
    }
    base_skills = {"move_base", "delta_base", "navigate_to_object", "navigate_to_pose"}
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
        if (
            step.name == "waypoint_skill"
            and bool(step.params.get("navigate", True))
            and not robot_profile.active_base
        ):
            raise ValueError(
                f"{label} (waypoint_skill navigate=True) requires robot_profile.active_base=True."
            )
        if step.name not in manip_skills:
            return
        if step.name in ("grasp", "place"):
            resolve_pnp_offsets(step)
        if step.name == "waypoint_skill":
            if not step.params.get("skill_file"):
                raise ValueError(f"{label} (waypoint_skill) requires skill_file=...")
            # A mixed-arm file carries the arm on each waypoint; the task-level
            # step must remain arm-agnostic. Single-arm files may still select
            # an explicit arm for backward compatibility.
            if step.arm is None:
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
