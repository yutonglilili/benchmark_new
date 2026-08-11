# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""JSON schema for fixed-scene, absolute-IK waypoint skills."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

SCHEMA_VERSION = 1


def _finite_tuple(values, length: int, field_name: str) -> tuple[float, ...]:
    if len(values) != length:
        raise ValueError(f"{field_name} must contain {length} values, got {values!r}.")
    result = tuple(float(value) for value in values)
    if not all(math.isfinite(value) for value in result):
        raise ValueError(f"{field_name} contains a non-finite value: {values!r}.")
    return result


@dataclass(frozen=True)
class PoseRecord:
    position: tuple[float, float, float]
    quaternion_wxyz: tuple[float, float, float, float]

    def __post_init__(self) -> None:
        object.__setattr__(self, "position", _finite_tuple(self.position, 3, "position"))
        quaternion = _finite_tuple(self.quaternion_wxyz, 4, "quaternion_wxyz")
        norm = math.sqrt(sum(value * value for value in quaternion))
        if norm < 1.0e-8:
            raise ValueError("quaternion_wxyz must have non-zero norm.")
        object.__setattr__(self, "quaternion_wxyz", tuple(value / norm for value in quaternion))

    def to_dict(self) -> dict:
        return {
            "position": list(self.position),
            "quaternion_wxyz": list(self.quaternion_wxyz),
        }

    @classmethod
    def from_dict(cls, payload: dict) -> "PoseRecord":
        return cls(
            position=payload["position"],
            quaternion_wxyz=payload["quaternion_wxyz"],
        )


@dataclass(frozen=True)
class WaypointRecord:
    name: str
    tcp_world: PoseRecord
    tcp_reference: PoseRecord
    base_world: PoseRecord
    base_reference: PoseRecord
    gripper_closed: bool
    max_steps: int = 180
    arm: str = "left"
    lift_position: float | None = None
    capture_group: str | None = None
    joint_names: tuple[str, ...] = ()
    joint_positions: tuple[float, ...] = ()
    joint_velocities: tuple[float, ...] = ()
    target_body_world: PoseRecord | None = None

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("Waypoint name must not be empty.")
        if int(self.max_steps) <= 0:
            raise ValueError("Waypoint max_steps must be positive.")
        if self.arm not in ("left", "right"):
            raise ValueError(f"Waypoint arm must be 'left' or 'right', got {self.arm!r}.")
        object.__setattr__(self, "max_steps", int(self.max_steps))
        object.__setattr__(self, "gripper_closed", bool(self.gripper_closed))
        if self.lift_position is not None:
            lift_position = float(self.lift_position)
            if not math.isfinite(lift_position):
                raise ValueError("Waypoint lift_position must be finite.")
            if not 0.0 <= lift_position <= 0.46:
                raise ValueError(f"Waypoint lift_position must be within [0.0, 0.46], got {lift_position}.")
            object.__setattr__(self, "lift_position", lift_position)
        if self.capture_group is not None:
            capture_group = str(self.capture_group).strip()
            if not capture_group:
                raise ValueError("Waypoint capture_group must not be empty when provided.")
            object.__setattr__(self, "capture_group", capture_group)
        joint_names = tuple(str(name) for name in self.joint_names)
        joint_positions = _finite_tuple(self.joint_positions, len(joint_names), "joint_positions")
        joint_velocities = _finite_tuple(self.joint_velocities, len(joint_names), "joint_velocities")
        if len(set(joint_names)) != len(joint_names):
            raise ValueError("Waypoint joint_names must be unique.")
        object.__setattr__(self, "joint_names", joint_names)
        object.__setattr__(self, "joint_positions", joint_positions)
        object.__setattr__(self, "joint_velocities", joint_velocities)

    def to_dict(self) -> dict:
        payload = {
            "name": self.name,
            "tcp_world": self.tcp_world.to_dict(),
            "tcp_reference": self.tcp_reference.to_dict(),
            "base_world": self.base_world.to_dict(),
            "base_reference": self.base_reference.to_dict(),
            "gripper_closed": self.gripper_closed,
            "max_steps": self.max_steps,
            "arm": self.arm,
        }
        if self.lift_position is not None:
            payload["lift_position"] = self.lift_position
        if self.capture_group is not None:
            payload["capture_group"] = self.capture_group
        if self.joint_names:
            payload["joint_names"] = list(self.joint_names)
            payload["joint_positions"] = list(self.joint_positions)
            payload["joint_velocities"] = list(self.joint_velocities)
        if self.target_body_world is not None:
            payload["target_body_world"] = self.target_body_world.to_dict()
        return payload

    @classmethod
    def from_dict(cls, payload: dict, *, default_arm: str = "left") -> "WaypointRecord":
        return cls(
            name=str(payload["name"]),
            tcp_world=PoseRecord.from_dict(payload["tcp_world"]),
            tcp_reference=PoseRecord.from_dict(payload["tcp_reference"]),
            base_world=PoseRecord.from_dict(payload["base_world"]),
            base_reference=PoseRecord.from_dict(payload["base_reference"]),
            gripper_closed=bool(payload["gripper_closed"]),
            max_steps=int(payload.get("max_steps", 180)),
            arm=str(payload.get("arm", default_arm)),
            lift_position=payload.get("lift_position"),
            capture_group=payload.get("capture_group"),
            joint_names=payload.get("joint_names", ()),
            joint_positions=payload.get("joint_positions", ()),
            joint_velocities=payload.get("joint_velocities", ()),
            target_body_world=(
                PoseRecord.from_dict(payload["target_body_world"])
                if payload.get("target_body_world") is not None
                else None
            ),
        )


@dataclass(frozen=True)
class WaypointSkillTemplate:
    skill_id: str
    arm: str
    reference_name: str
    reference_prim_path: str | None
    tcp_offset: tuple[float, float, float]
    waypoints: tuple[WaypointRecord, ...]
    target_body_name: str | None = None
    target_body_prim_path: str | None = None
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported waypoint schema_version={self.schema_version}; expected {SCHEMA_VERSION}."
            )
        if not self.skill_id.strip():
            raise ValueError("skill_id must not be empty.")
        if self.arm not in ("left", "right", "mixed"):
            raise ValueError(f"arm must be 'left', 'right', or 'mixed', got {self.arm!r}.")
        if not self.reference_name.strip():
            raise ValueError("reference_name must not be empty.")
        if self.target_body_name is not None:
            target_body_name = str(self.target_body_name).strip()
            if not target_body_name:
                raise ValueError("target_body_name must not be empty when provided.")
            object.__setattr__(self, "target_body_name", target_body_name)
        elif self.target_body_prim_path is not None:
            raise ValueError("target_body_prim_path requires target_body_name.")
        object.__setattr__(self, "tcp_offset", _finite_tuple(self.tcp_offset, 3, "tcp_offset"))
        object.__setattr__(self, "waypoints", tuple(self.waypoints))
        for waypoint in self.waypoints:
            if self.arm != "mixed" and waypoint.arm != self.arm:
                raise ValueError(
                    f"Waypoint {waypoint.name!r} uses arm={waypoint.arm!r}, "
                    f"but skill arm is {self.arm!r}."
                )

    def to_dict(self) -> dict:
        payload = {
            "schema_version": self.schema_version,
            "skill_id": self.skill_id,
            "arm": self.arm,
            "reference_name": self.reference_name,
            "reference_prim_path": self.reference_prim_path,
            "tcp_offset": list(self.tcp_offset),
            "waypoints": [waypoint.to_dict() for waypoint in self.waypoints],
        }
        if self.target_body_name is not None:
            payload["target_body"] = {
                "name": self.target_body_name,
                "prim_path": self.target_body_prim_path,
            }
        return payload

    @classmethod
    def from_dict(cls, payload: dict) -> "WaypointSkillTemplate":
        skill_arm = str(payload["arm"])
        target_body = payload.get("target_body")
        if target_body is not None and not isinstance(target_body, dict):
            raise ValueError("target_body must be an object containing name and prim_path.")
        default_arm = skill_arm if skill_arm in ("left", "right") else "left"
        if skill_arm == "mixed" and any("arm" not in item for item in payload["waypoints"]):
            raise ValueError("Mixed-arm waypoint skills require an arm field on every waypoint.")
        return cls(
            schema_version=int(payload["schema_version"]),
            skill_id=str(payload["skill_id"]),
            arm=skill_arm,
            reference_name=str(payload["reference_name"]),
            reference_prim_path=payload.get("reference_prim_path"),
            tcp_offset=payload["tcp_offset"],
            waypoints=tuple(
                WaypointRecord.from_dict(
                    item,
                    default_arm=default_arm,
                )
                for item in payload["waypoints"]
            ),
            target_body_name=target_body.get("name") if target_body is not None else None,
            target_body_prim_path=target_body.get("prim_path") if target_body is not None else None,
        )


@dataclass(frozen=True)
class WaypointPhase:
    """One executable phase derived from a captured waypoint."""

    name: str
    waypoint: WaypointRecord
    gripper_closed: bool
    max_steps: int
    adaptive: bool
    arm: str = "left"


def expand_waypoint_phases(
    template: WaypointSkillTemplate,
    *,
    initial_gripper_closed: bool = False,
    gripper_steps: int = 15,
) -> tuple[WaypointPhase, ...]:
    """Expand captured points into motion phases and fixed-pose gripper phases.

    A waypoint is always reached with the gripper state that was active before
    that waypoint was captured. If the captured state differs, a second phase
    changes the gripper at the reached pose. This keeps a large TCP motion from
    being combined with a gripper transition.
    """
    if gripper_steps <= 0:
        raise ValueError(f"gripper_steps must be positive, got {gripper_steps}.")

    phases: list[WaypointPhase] = []
    current_gripper: dict[str, bool] = {}
    for waypoint in template.waypoints:
        arm = waypoint.arm
        arm_gripper = current_gripper.get(arm, bool(initial_gripper_closed))
        phases.append(
            WaypointPhase(
                name=waypoint.name,
                waypoint=waypoint,
                gripper_closed=arm_gripper,
                max_steps=waypoint.max_steps,
                adaptive=True,
                arm=arm,
            )
        )
        if waypoint.gripper_closed != arm_gripper:
            phases.append(
                WaypointPhase(
                    name=f"{waypoint.name}_gripper",
                    waypoint=waypoint,
                    gripper_closed=waypoint.gripper_closed,
                    max_steps=gripper_steps,
                    adaptive=False,
                    arm=arm,
                )
            )
            current_gripper[arm] = waypoint.gripper_closed
        else:
            current_gripper[arm] = arm_gripper
    return tuple(phases)


def load_waypoint_skill(path: str | Path) -> WaypointSkillTemplate:
    path = Path(path).expanduser().resolve()
    return WaypointSkillTemplate.from_dict(json.loads(path.read_text(encoding="utf-8")))


def save_waypoint_skill(template: WaypointSkillTemplate, path: str | Path) -> Path:
    path = Path(path).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(template.to_dict(), indent=2) + "\n", encoding="utf-8")
    return path
