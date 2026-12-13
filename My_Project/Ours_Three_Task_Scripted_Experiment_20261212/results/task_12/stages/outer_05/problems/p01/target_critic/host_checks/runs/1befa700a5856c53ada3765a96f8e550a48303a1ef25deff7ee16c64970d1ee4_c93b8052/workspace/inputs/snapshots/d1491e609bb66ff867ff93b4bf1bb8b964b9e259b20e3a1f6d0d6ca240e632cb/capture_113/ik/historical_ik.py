"""Read-only Lift2 IK on one captured state. Shipped beside the exact solver and URDF."""

import hashlib
from importlib.metadata import version
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation


def transform(position, quaternion_wxyz):
    pose = np.eye(4)
    pose[:3, 3] = np.asarray(position, dtype=float).reshape(3)
    q = np.asarray(quaternion_wxyz, dtype=float).reshape(4)
    pose[:3, :3] = Rotation.from_quat(q[[1, 2, 3, 0]]).as_matrix()
    if not np.isfinite(pose).all():
        raise ValueError("nonfinite transform")
    return pose


def evaluate_ik(snapshot, pose, arm, include_lift):
    """pose contains position_world, quaternion_wxyz_world and optional local offset_translation."""
    try:
        from ik_model import ARM_JOINT_NAMES, FULL_JOINT_NAMES, TCP_LINK_NAMES, Lift2Kinematics, validate_arm

        arm = validate_arm(arm)
        if type(include_lift) is not bool or list(FULL_JOINT_NAMES) != snapshot["joint_names"]:
            raise ValueError("incompatible joint convention")
        root = Path(__file__).resolve().parent
        for name in ("ik_model.py", "lift2.urdf", "historical_ik.py"):
            if hashlib.sha256((root / name).read_bytes()).hexdigest() != snapshot["sha256"][name]:
                raise ValueError("snapshot solver or model changed")
        if any(version(k) != v for k, v in snapshot["dependencies"].items()):
            raise ValueError("solver dependencies changed")
        model = Lift2Kinematics(root / "lift2.urdf")
        q = np.array(snapshot["joint_positions"], dtype=float, copy=True)
        if q.shape != (len(FULL_JOINT_NAMES),) or not np.isfinite(q).all():
            raise ValueError("invalid historical joints")
        if snapshot["tcp_links"][arm] != TCP_LINK_NAMES[arm]:
            raise ValueError("incompatible TCP")
        base = transform(snapshot["base_position_world"], snapshot["base_quaternion_wxyz_world"])
        target = np.linalg.solve(base, transform(pose["position_world"], pose["quaternion_wxyz_world"]))
        offset = np.asarray(pose.get("offset_translation", [0, 0, 0]), dtype=float).reshape(3)
        target[:3, 3] -= target[:3, :3] @ offset
        indices = [FULL_JOINT_NAMES.index(j) for j in ARM_JOINT_NAMES[arm]]
        lift = FULL_JOINT_NAMES.index("joint4")
        try:
            if include_lift:
                q[indices], q[lift] = model.solve_arm_and_lift(arm, target, q[indices], q[lift])
            else:
                q[indices] = model.solve(arm, target, q[indices], q[lift])
        except RuntimeError as exc:
            diagnostics = model.last_solve_diagnostics or {}
            if diagnostics.get("status") == "failed" and any(
                a.get("position_error_m") is not None for a in diagnostics["attempts"]
            ):
                return dict(status="NOT_FOUND", attempts=diagnostics["attempt_count"], reason=str(exc))
            raise
        achieved = model.forward(arm, q[indices], q[lift])
        lo, hi = model._limits[arm]
        within = (
            np.all((lo <= q[indices]) & (q[indices] <= hi)) and model.lift_limits[0] <= q[lift] <= model.lift_limits[1]
        )
        return dict(
            status="FOUND",
            joint_positions=q.tolist(),
            tcp=TCP_LINK_NAMES[arm],
            position_error_m=float(np.linalg.norm(achieved[:3, 3] - target[:3, 3])),
            orientation_error_rad=float(Rotation.from_matrix(achieved[:3, :3].T @ target[:3, :3]).magnitude()),
            arm_and_lift_within_limits=bool(within),
            collision_checked=False,
        )
    except (ImportError, KeyError, TypeError, ValueError, OSError, RuntimeError, np.linalg.LinAlgError) as exc:
        return dict(status="UNAVAILABLE", reason=str(exc))
