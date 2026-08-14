# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RobotActionSchema:
    """Robot-owned action layout metadata for generic runners."""

    robot_name: str
    mode: str
    arms: tuple[str, ...]
    default_arm: str
    has_base: bool
    terms: dict[str, str]
    joint_state_groups: tuple[tuple[str, tuple[str, ...]], ...] = ()
    pose_state_groups: tuple[tuple[str, str, str], ...] = ()
    pnp_tcp_rpy_b_deg: tuple[float, float, float] | None = None

    def arm_term(self, arm: str) -> str:
        key = "arm" if arm in ("single", "arm") else f"{arm}_arm"
        if key not in self.terms:
            raise KeyError(f"No action term registered for arm '{arm}'. Available terms: {self.terms}")
        return self.terms[key]

    def gripper_term(self, arm: str) -> str:
        key = "gripper" if arm in ("single", "arm") else f"{arm}_gripper"
        if key not in self.terms:
            raise KeyError(f"No gripper action term registered for arm '{arm}'. Available terms: {self.terms}")
        return self.terms[key]

    @property
    def base_term(self) -> str | None:
        return self.terms.get("base")

    @property
    def lift_term(self) -> str | None:
        return self.terms.get("lift")
