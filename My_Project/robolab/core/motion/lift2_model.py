"""Project-owned URDF forward and inverse kinematics for ARX Lift2."""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation


ARM_JOINT_NAMES = {
    0: tuple(f"left_joint1{index}" for index in range(1, 7)),
    1: tuple(f"right_joint2{index}" for index in range(1, 7)),
}
TCP_LINK_NAMES = {0: "left_gripper_center", 1: "right_gripper_center"}
BASE_JOINT_NAMES = ("joint1", "joint2", "joint3")
LIFT_JOINT_NAMES = ("joint4",)
GRIPPER_JOINT_NAMES = {
    0: ("left_joint17", "left_joint18"),
    1: ("right_joint27", "right_joint28"),
}
FULL_JOINT_NAMES = (
    *BASE_JOINT_NAMES,
    *LIFT_JOINT_NAMES,
    *ARM_JOINT_NAMES[0],
    *ARM_JOINT_NAMES[1],
    *GRIPPER_JOINT_NAMES[0],
    *GRIPPER_JOINT_NAMES[1],
)
# Symmetric tucked pose used while the mobile base navigates. Relative to the
# all-zero arm configuration, each TCP moves roughly 11 cm rearward and 11 cm
# upward at joint4=0.45 m, reducing the forward planar footprint from about
# 0.41 m to 0.30 m.
LIFT2_NAVIGATION_ARM_HOME = (0.0, 0.0, 0.766, -0.963, 0.0, 0.0)


def validate_arm(arm: int) -> int:
    if isinstance(arm, bool) or arm not in (0, 1):
        raise ValueError(f"arm must be 0 (left) or 1 (right), got {arm!r}")
    return int(arm)


def resolve_lift2_urdf() -> Path:
    """Resolve only the project asset or an explicit operator override."""

    project_root = Path(__file__).resolve().parents[3]
    candidates = [project_root / "assets/robots/ARX-lift2/urdf/lift2.urdf"]
    configured = os.environ.get("ROBOLAB_LIFT2_URDF")
    if configured:
        candidates.insert(0, Path(configured).expanduser())
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    raise FileNotFoundError(
        "Lift2 URDF was not found in the project asset closure. Searched: "
        + ", ".join(str(path) for path in candidates)
    )


class Lift2Kinematics:
    """Side-effect-free FK/IK contract with fixed platform height."""

    def __init__(self, urdf_path: str | Path | None = None) -> None:
        from yourdfpy import URDF

        self.urdf_path = Path(urdf_path or resolve_lift2_urdf()).resolve()
        self._urdf = URDF.load(str(self.urdf_path), load_meshes=False)
        self._limits: dict[int, tuple[np.ndarray, np.ndarray]] = {}
        for arm, names in ARM_JOINT_NAMES.items():
            lower = []
            upper = []
            for name in names:
                joint = self._urdf.joint_map[name]
                if (
                    joint.limit is None
                    or joint.limit.lower is None
                    or joint.limit.upper is None
                ):
                    raise ValueError(f"Lift2 IK joint {name!r} has no finite limits")
                lower.append(float(joint.limit.lower))
                upper.append(float(joint.limit.upper))
            self._limits[arm] = (np.asarray(lower), np.asarray(upper))

    def has_link(self, link_name: str) -> bool:
        return link_name in self._urdf.link_map

    def link_transform(
        self, link_name: str, joint_positions: dict[str, float]
    ) -> np.ndarray:
        if not self.has_link(link_name):
            raise KeyError(f"Lift2 URDF has no link named {link_name!r}")
        self._urdf.update_cfg(joint_positions)
        return np.asarray(
            self._urdf.get_transform(link_name, "base_link"), dtype=np.float64
        )

    def forward(self, arm: int, q_arm: np.ndarray, q4: float) -> np.ndarray:
        arm = validate_arm(arm)
        configuration = {"joint4": float(q4)}
        configuration.update(
            dict(zip(ARM_JOINT_NAMES[arm], np.asarray(q_arm).reshape(6), strict=True))
        )
        return self.link_transform(TCP_LINK_NAMES[arm], configuration)

    def solve(
        self,
        arm: int,
        target_transform_base: np.ndarray,
        initial_q_arm: np.ndarray,
        q4: float,
        *,
        position_tolerance: float = 0.03,
        orientation_tolerance_degrees: float = 12.0,
    ) -> np.ndarray:
        arm = validate_arm(arm)
        target = np.asarray(target_transform_base, dtype=np.float64).reshape(4, 4)
        target_position = target[:3, 3]
        target_rotation = Rotation.from_matrix(target[:3, :3])
        lower, upper = self._limits[arm]
        initial = np.clip(np.asarray(initial_q_arm).reshape(6), lower, upper)

        def residual(q_arm: np.ndarray) -> np.ndarray:
            reached = self.forward(arm, q_arm, q4)
            position_error = target_position - reached[:3, 3]
            rotation_error = (
                target_rotation * Rotation.from_matrix(reached[:3, :3]).inv()
            ).as_rotvec()
            return np.concatenate((10.0 * position_error, rotation_error))

        result = least_squares(
            residual,
            initial,
            bounds=(lower, upper),
            max_nfev=300,
            xtol=1.0e-9,
            ftol=1.0e-9,
            gtol=1.0e-9,
        )
        solution = np.asarray(result.x, dtype=np.float64)
        reached = self.forward(arm, solution, q4)
        position_error = float(np.linalg.norm(target_position - reached[:3, 3]))
        orientation_error = float(
            np.linalg.norm(
                (
                    target_rotation * Rotation.from_matrix(reached[:3, :3]).inv()
                ).as_rotvec()
            )
        )
        if (
            not np.all(np.isfinite(solution))
            or position_error > position_tolerance
            or orientation_error > np.deg2rad(orientation_tolerance_degrees)
        ):
            side = "left" if arm == 0 else "right"
            raise RuntimeError(
                f"Lift2 {side} arm IK failed "
                f"(position error={position_error:.4f} m, "
                f"orientation error={np.rad2deg(orientation_error):.2f} deg): "
                f"{result.message}"
            )
        return solution


__all__ = [
    "ARM_JOINT_NAMES",
    "BASE_JOINT_NAMES",
    "FULL_JOINT_NAMES",
    "GRIPPER_JOINT_NAMES",
    "LIFT_JOINT_NAMES",
    "LIFT2_NAVIGATION_ARM_HOME",
    "Lift2Kinematics",
    "TCP_LINK_NAMES",
    "resolve_lift2_urdf",
    "validate_arm",
]
