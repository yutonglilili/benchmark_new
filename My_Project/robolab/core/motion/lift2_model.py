"""Project-owned URDF forward and inverse kinematics for ARX Lift2."""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
from scipy.stats import qmc


ARM_JOINT_NAMES = {
    0: tuple(f"left_joint1{index}" for index in range(1, 7)),
    1: tuple(f"right_joint2{index}" for index in range(1, 7)),
}
EEF_LINK_NAMES = {0: "left_link16", 1: "right_link26"}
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
    """Side-effect-free FK/IK with fixed-lift and arm-plus-lift modes.

    The IK path deliberately remains independent from CuRobo so callers can
    compose the low-level ``solve_ik`` and direct joint-control tools.  Unlike
    the old single-start solve, it uses the current configuration as a warm
    start, a small rest-pose cost, and deterministic workspace-wide restarts.
    This mirrors the useful stability properties of the PyRoKi integrations
    without turning an IK query into trajectory planning.
    """

    _POSITION_WEIGHT = 50.0
    _ORIENTATION_WEIGHT = 10.0
    _REST_WEIGHT = 0.05
    _GLOBAL_RESTARTS = 12
    _MAX_NFEV = 500
    _EXCELLENT_POSITION_ERROR_M = 0.002
    _EXCELLENT_ORIENTATION_ERROR_DEGREES = 2.0

    def __init__(self, urdf_path: str | Path | None = None) -> None:
        from yourdfpy import URDF

        self.urdf_path = Path(urdf_path or resolve_lift2_urdf()).resolve()
        self._urdf = URDF.load(str(self.urdf_path), load_meshes=False)
        # yourdfpy mutates its internal configuration in ``update_cfg``.
        # Serialize FK calls so an IK solve cannot race another state query.
        self._lock = threading.RLock()
        self.last_solve_diagnostics: dict[str, Any] | None = None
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
        lift_joint = self._urdf.joint_map[LIFT_JOINT_NAMES[0]]
        if (
            lift_joint.limit is None
            or lift_joint.limit.lower is None
            or lift_joint.limit.upper is None
        ):
            raise ValueError("Lift2 IK joint 'joint4' has no finite limits")
        self._lift_limits = (
            float(lift_joint.limit.lower),
            float(lift_joint.limit.upper),
        )

        # Compile the fixed base -> lift -> arm -> TCP chain only once.
        self._chains = {}
        children = {j.child: j for j in self._urdf.joint_map.values()}
        for arm, names in ARM_JOINT_NAMES.items():
            joints = [lift_joint, *(self._urdf.joint_map[n] for n in names),
                      children[TCP_LINK_NAMES[arm]]]
            if (joints[0].parent != "base_link" or joints[-1].type != "fixed"
                    or any(a.child != b.parent for a, b in zip(joints, joints[1:]))
                    or any(j.type != "revolute" for j in joints[1:-1])):
                raise ValueError("Unexpected Lift2 base-to-TCP chain")
            origins = np.stack([j.origin for j in joints])
            axes = np.array([j.axis for j in joints[:-1]], dtype=float)
            axes /= np.linalg.norm(axes, axis=1, keepdims=True)
            self._chains[arm] = origins, axes, origins[0, :3, :3] @ axes[0]

    def _objective(self, arm, initial, span, fixed_lift, target_position, target_rotation,
                   position_tolerance):
        origins, axes, lift_axis = self._chains[arm]
        # No joint rotation can stretch a link. Measure from the closest
        # attainable shoulder along the lift, including the acceptance margin.
        shoulder = (origins[0] @ origins[1])[:3, 3]
        delta = target_position - shoulder
        height = (np.clip(delta @ lift_axis, *self._lift_limits)
                  if fixed_lift is None else fixed_lift)
        reach = np.linalg.norm(origins[2:, :3, 3], axis=1).sum()
        if np.linalg.norm(delta - height * lift_axis) > reach + position_tolerance + 1e-8:
            self.last_solve_diagnostics = dict(status="failed", arm=arm, attempts=[],
                attempt_count=0, include_lift=fixed_lift is None, reason="outside_reach")
            raise RuntimeError("Lift2 arm IK failed: target beyond maximum reach")

        rest = self._REST_WEIGHT / span
        if fixed_lift is None:
            rest[6] *= 3
        rest_jac = np.diag(rest)
        # All scratch state is local to this solve. SciPy asks for the
        # Jacobian at the last residual point after each accepted step.
        last = None
        def residual(q):
            nonlocal last
            frames = origins.copy()
            frames[0, :3, 3] += lift_axis * (q[6] if fixed_lift is None else fixed_lift)
            frames[1:7, :3, :3] = origins[1:7, :3, :3] @ Rotation.from_rotvec(
                axes[1:] * q[:6, None]).as_matrix()
            for i in range(1, len(frames)):
                frames[i] = frames[i-1] @ frames[i]
            tcp = frames[-1]
            error = (target_rotation * Rotation.from_matrix(tcp[:3, :3]).inv()).as_rotvec()
            last = q.copy(), frames, error
            return np.concatenate((self._POSITION_WEIGHT * (target_position - tcp[:3, 3]),
                                   self._ORIENTATION_WEIGHT * error, rest * (q - initial)))

        def jacobian(q):
            if last is None or not np.array_equal(last[0], q):
                residual(q)
            _, frames, error = last
            angular = (frames[1:7, :3, :3] @ axes[1:, :, None]).squeeze(-1)
            linear = np.cross(angular, frames[-1, :3, 3] - frames[1:7, :3, 3])
            # Right inverse Jacobian of log(R_target R_tcp^T).
            x, y, z = error
            skew = np.array([[0., -z, y], [z, 0., -x], [-y, x, 0.]])
            theta = np.linalg.norm(error)
            coeff = (1/12 if theta < 1e-4 else (1 - theta/2 / np.tan(theta/2)) / theta**2)
            inverse = np.eye(3) + 0.5 * skew + coeff * (skew @ skew)
            jac = np.zeros((6 + q.size, q.size))
            jac[:3, :6] = -self._POSITION_WEIGHT * linear.T
            jac[3:6, :6] = -self._ORIENTATION_WEIGHT * (inverse @ angular.T)
            if fixed_lift is None:
                jac[:3, 6] = -self._POSITION_WEIGHT * lift_axis
            jac[6:] = rest_jac
            return jac
        return residual, jacobian

    def validate_arm_positions(self, arm: int, target: np.ndarray) -> None:
        arm = validate_arm(arm)
        lower, upper = self._limits[arm]
        for i in np.flatnonzero((target < lower - 1e-6) | (target > upper + 1e-6) | ~np.isfinite(target)):
            name = ARM_JOINT_NAMES[arm][i]
            raise ValueError(f"{name} must be within [{lower[i]}, {upper[i]}] rad")

    def has_link(self, link_name: str) -> bool:
        return link_name in self._urdf.link_map

    @property
    def lift_limits(self) -> tuple[float, float]:
        """Return the finite joint4 limits read from the canonical URDF."""

        return self._lift_limits

    def link_transform(
        self, link_name: str, joint_positions: dict[str, float]
    ) -> np.ndarray:
        if not self.has_link(link_name):
            raise KeyError(f"Lift2 URDF has no link named {link_name!r}")
        with self._lock:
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
        """Solve one 6-DoF arm with deterministic multi-start optimization.

        ``initial_q_arm`` is both the first warm start and the rest pose used
        to rank redundant/local solutions.  The lift remains fixed by contract.
        Every returned solution is independently checked with FK.
        """

        self.last_solve_diagnostics = None
        arm = validate_arm(arm)
        target = np.asarray(target_transform_base, dtype=np.float64).reshape(4, 4)
        if not np.all(np.isfinite(target)):
            raise ValueError("target_transform_base must contain only finite values")
        target_position = target[:3, 3]
        target_rotation = Rotation.from_matrix(target[:3, :3])
        lower, upper = self._limits[arm]
        requested_initial = np.asarray(initial_q_arm, dtype=np.float64).reshape(6)
        if not np.all(np.isfinite(requested_initial)):
            raise ValueError("initial_q_arm must contain only finite values")
        initial = np.clip(requested_initial, lower, upper)
        joint_span = upper - lower

        residual, jacobian = self._objective(
            arm, initial, joint_span, q4, target_position, target_rotation, position_tolerance)

        attempts: list[dict[str, Any]] = []
        valid: list[tuple[float, np.ndarray, dict[str, Any]]] = []
        seeds = self._candidate_seeds(initial, lower, upper)
        orientation_tolerance = np.deg2rad(orientation_tolerance_degrees)
        for seed_index, seed in enumerate(seeds):
            try:
                result = least_squares(
                    residual,
                    seed,
                    jac=jacobian,
                    bounds=(lower, upper),
                    max_nfev=self._MAX_NFEV,
                    xtol=1.0e-9,
                    ftol=1.0e-9,
                    gtol=1.0e-9,
                    x_scale="jac",
                )
                solution = np.asarray(result.x, dtype=np.float64)
                position_error, orientation_error = self._pose_errors(
                    arm, solution, q4, target_position, target_rotation
                )
                finite = bool(np.all(np.isfinite(solution)))
                accepted = bool(
                    finite
                    and position_error <= position_tolerance
                    and orientation_error <= orientation_tolerance
                )
                normalized_rest_distance = float(
                    np.linalg.norm((solution - initial) / joint_span)
                )
                attempt = {
                    "seed_index": seed_index,
                    "accepted": accepted,
                    "optimizer_success": bool(result.success),
                    "position_error_m": position_error,
                    "orientation_error_degrees": float(
                        np.rad2deg(orientation_error)
                    ),
                    "rest_distance": normalized_rest_distance,
                    "nfev": int(result.nfev),
                    "message": str(result.message),
                }
                attempts.append(attempt)
                if accepted:
                    # Pose accuracy dominates; rest distance selects a stable,
                    # nearby branch when solutions have comparable accuracy.
                    rank = (
                        position_error / position_tolerance
                        + orientation_error / orientation_tolerance
                        + 0.01 * normalized_rest_distance
                    )
                    valid.append((rank, solution.copy(), attempt))
                    if (
                        position_error <= self._EXCELLENT_POSITION_ERROR_M
                        and np.rad2deg(orientation_error)
                        <= self._EXCELLENT_ORIENTATION_ERROR_DEGREES
                    ):
                        break
            except Exception as error:
                attempts.append(
                    {
                        "seed_index": seed_index,
                        "accepted": False,
                        "error": f"{type(error).__name__}: {error}",
                    }
                )

        if not valid:
            side = "left" if arm == 0 else "right"
            finite_attempts = [
                attempt for attempt in attempts if "position_error_m" in attempt
            ]
            best = min(
                finite_attempts,
                key=lambda item: (
                    item["position_error_m"] / position_tolerance
                    + np.deg2rad(item["orientation_error_degrees"])
                    / orientation_tolerance
                ),
                default=None,
            )
            self.last_solve_diagnostics = {
                "status": "failed",
                "arm": arm,
                "attempt_count": len(attempts),
                "position_tolerance_m": float(position_tolerance),
                "orientation_tolerance_degrees": float(
                    orientation_tolerance_degrees
                ),
                "best_attempt": best,
                "attempts": attempts,
            }
            best_text = (
                "no finite optimizer result"
                if best is None
                else (
                    f"best position error={best['position_error_m']:.4f} m, "
                    "orientation error="
                    f"{best['orientation_error_degrees']:.2f} deg"
                )
            )
            raise RuntimeError(
                f"Lift2 {side} arm IK failed after {len(attempts)} deterministic "
                f"starts ({best_text})"
            )

        _, solution, selected = min(valid, key=lambda item: item[0])
        self.last_solve_diagnostics = {
            "status": "success",
            "arm": arm,
            "attempt_count": len(attempts),
            "valid_solution_count": len(valid),
            "selected_attempt": selected,
            "position_tolerance_m": float(position_tolerance),
            "orientation_tolerance_degrees": float(orientation_tolerance_degrees),
            "attempts": attempts,
        }
        return solution

    def solve_arm_and_lift(
        self,
        arm: int,
        target_transform_base: np.ndarray,
        initial_q_arm: np.ndarray,
        initial_q4: float,
        *,
        position_tolerance: float = 0.03,
        orientation_tolerance_degrees: float = 12.0,
    ) -> tuple[np.ndarray, float]:
        """Solve the selected 6-DoF arm together with the shared lift.

        The mobile-base joints remain fixed.  Joint4 is a real prismatic
        degree of freedom and is optimized in the same pose residual as the
        arm, with a rest-pose cost discouraging unnecessary joint travel. This
        cost does not guarantee a fixed lift whenever an arm-only solution
        exists. The result is still a read-only kinematic query.
        """

        self.last_solve_diagnostics = None
        arm = validate_arm(arm)
        target = np.asarray(target_transform_base, dtype=np.float64).reshape(4, 4)
        if not np.all(np.isfinite(target)):
            raise ValueError("target_transform_base must contain only finite values")
        target_position = target[:3, 3]
        target_rotation = Rotation.from_matrix(target[:3, :3])
        arm_lower, arm_upper = self._limits[arm]
        lift_lower, lift_upper = self._lift_limits
        lower = np.concatenate((arm_lower, [lift_lower]))
        upper = np.concatenate((arm_upper, [lift_upper]))
        requested_arm = np.asarray(initial_q_arm, dtype=np.float64).reshape(6)
        requested_q4 = float(initial_q4)
        initial = np.concatenate((requested_arm, [requested_q4]))
        if not np.all(np.isfinite(initial)):
            raise ValueError("initial arm and joint4 values must be finite")
        initial = np.clip(initial, lower, upper)
        joint_span = upper - lower

        residual, jacobian = self._objective(
            arm, initial, joint_span, None, target_position, target_rotation, position_tolerance)

        attempts: list[dict[str, Any]] = []
        valid: list[tuple[float, np.ndarray, dict[str, Any]]] = []
        seeds = self._candidate_arm_lift_seeds(initial, lower, upper)
        orientation_tolerance = np.deg2rad(orientation_tolerance_degrees)
        for seed_index, seed in enumerate(seeds):
            try:
                optimized = least_squares(
                    residual,
                    seed,
                    jac=jacobian,
                    bounds=(lower, upper),
                    max_nfev=self._MAX_NFEV,
                    xtol=1.0e-9,
                    ftol=1.0e-9,
                    gtol=1.0e-9,
                    x_scale="jac",
                )
                solution = np.asarray(optimized.x, dtype=np.float64)
                position_error, orientation_error = self._pose_errors(
                    arm,
                    solution[:6],
                    float(solution[6]),
                    target_position,
                    target_rotation,
                )
                finite = bool(np.all(np.isfinite(solution)))
                accepted = bool(
                    finite
                    and position_error <= position_tolerance
                    and orientation_error <= orientation_tolerance
                )
                normalized_rest_distance = float(
                    np.linalg.norm((solution - initial) / joint_span)
                )
                attempt = {
                    "seed_index": seed_index,
                    "accepted": accepted,
                    "optimizer_success": bool(optimized.success),
                    "position_error_m": position_error,
                    "orientation_error_degrees": float(np.rad2deg(orientation_error)),
                    "rest_distance": normalized_rest_distance,
                    "joint4_m": float(solution[6]),
                    "nfev": int(optimized.nfev),
                    "message": str(optimized.message),
                }
                attempts.append(attempt)
                if accepted:
                    rank = (
                        position_error / position_tolerance
                        + orientation_error / orientation_tolerance
                        + 0.01 * normalized_rest_distance
                    )
                    valid.append((rank, solution.copy(), attempt))
                    if (
                        position_error <= self._EXCELLENT_POSITION_ERROR_M
                        and np.rad2deg(orientation_error)
                        <= self._EXCELLENT_ORIENTATION_ERROR_DEGREES
                    ):
                        break
            except Exception as error:
                attempts.append(
                    {
                        "seed_index": seed_index,
                        "accepted": False,
                        "error": f"{type(error).__name__}: {error}",
                    }
                )

        if not valid:
            side = "left" if arm == 0 else "right"
            finite_attempts = [
                attempt for attempt in attempts if "position_error_m" in attempt
            ]
            best = min(
                finite_attempts,
                key=lambda item: (
                    item["position_error_m"] / position_tolerance
                    + np.deg2rad(item["orientation_error_degrees"])
                    / orientation_tolerance
                ),
                default=None,
            )
            self.last_solve_diagnostics = {
                "status": "failed",
                "arm": arm,
                "include_lift": True,
                "attempt_count": len(attempts),
                "position_tolerance_m": float(position_tolerance),
                "orientation_tolerance_degrees": float(
                    orientation_tolerance_degrees
                ),
                "best_attempt": best,
                "attempts": attempts,
            }
            best_text = (
                "no finite optimizer result"
                if best is None
                else (
                    f"best position error={best['position_error_m']:.4f} m, "
                    f"orientation error={best['orientation_error_degrees']:.2f} deg"
                )
            )
            raise RuntimeError(
                f"Lift2 {side} arm+lift IK failed after {len(attempts)} "
                f"deterministic starts ({best_text})"
            )

        _, solution, selected = min(valid, key=lambda item: item[0])
        self.last_solve_diagnostics = {
            "status": "success",
            "arm": arm,
            "include_lift": True,
            "attempt_count": len(attempts),
            "valid_solution_count": len(valid),
            "selected_attempt": selected,
            "position_tolerance_m": float(position_tolerance),
            "orientation_tolerance_degrees": float(orientation_tolerance_degrees),
            "attempts": attempts,
        }
        return solution[:6], float(solution[6])

    @classmethod
    def _candidate_seeds(
        cls, initial: np.ndarray, lower: np.ndarray, upper: np.ndarray
    ) -> tuple[np.ndarray, ...]:
        """Return deterministic warm, home, center, and global restart seeds."""

        margin = np.minimum(1.0e-5, 1.0e-5 * (upper - lower))
        safe_lower = lower + margin
        safe_upper = upper - margin
        candidates = [
            np.clip(initial, safe_lower, safe_upper),
            np.clip(
                np.asarray(LIFT2_NAVIGATION_ARM_HOME, dtype=np.float64),
                safe_lower,
                safe_upper,
            ),
            0.5 * (safe_lower + safe_upper),
        ]
        # Unscrambled Halton points make retries reproducible across processes
        # and experiment seeds. Skip the all-zero first point on joint limits.
        samples = qmc.Halton(d=6, scramble=False).random(cls._GLOBAL_RESTARTS + 1)[1:]
        candidates.extend(qmc.scale(samples, safe_lower, safe_upper))

        unique: list[np.ndarray] = []
        for candidate in candidates:
            value = np.asarray(candidate, dtype=np.float64)
            if all(not np.allclose(value, seen, atol=1.0e-10) for seen in unique):
                unique.append(value)
        return tuple(unique)

    @classmethod
    def _candidate_arm_lift_seeds(
        cls, initial: np.ndarray, lower: np.ndarray, upper: np.ndarray
    ) -> tuple[np.ndarray, ...]:
        """Return deterministic 7-DoF arm-plus-platform restart seeds."""

        margin = np.minimum(1.0e-5, 1.0e-5 * (upper - lower))
        safe_lower = lower + margin
        safe_upper = upper - margin
        home = np.concatenate(
            (np.asarray(LIFT2_NAVIGATION_ARM_HOME, dtype=np.float64), [0.45])
        )
        candidates = [
            np.clip(initial, safe_lower, safe_upper),
            np.clip(home, safe_lower, safe_upper),
            0.5 * (safe_lower + safe_upper),
        ]
        # Include several platform heights paired with the current arm before
        # global restarts. This directly covers low and high support surfaces.
        for fraction in (0.1, 0.3, 0.5, 0.7, 0.9):
            value = np.clip(initial, safe_lower, safe_upper).copy()
            value[6] = safe_lower[6] + fraction * (safe_upper[6] - safe_lower[6])
            candidates.append(value)
        samples = qmc.Halton(d=7, scramble=False).random(cls._GLOBAL_RESTARTS + 1)[1:]
        candidates.extend(qmc.scale(samples, safe_lower, safe_upper))
        unique: list[np.ndarray] = []
        for candidate in candidates:
            value = np.asarray(candidate, dtype=np.float64)
            if all(not np.allclose(value, seen, atol=1.0e-10) for seen in unique):
                unique.append(value)
        return tuple(unique)

    def _pose_errors(
        self,
        arm: int,
        solution: np.ndarray,
        q4: float,
        target_position: np.ndarray,
        target_rotation: Rotation,
    ) -> tuple[float, float]:
        reached = self.forward(arm, solution, q4)
        position_error = float(np.linalg.norm(target_position - reached[:3, 3]))
        orientation_error = float(
            np.linalg.norm(
                (
                    target_rotation * Rotation.from_matrix(reached[:3, :3]).inv()
                ).as_rotvec()
            )
        )
        return position_error, orientation_error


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
