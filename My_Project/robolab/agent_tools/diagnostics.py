"""Sidecar diagnostics for agent-tool calls without changing tool contracts."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import math
from pathlib import Path
import traceback
from typing import Any, Mapping
import warnings

import numpy as np


def json_safe(value: Any, *, array_limit: int = 256) -> Any:
    """Convert common runtime values to bounded JSON-compatible data."""

    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, np.generic):
        return json_safe(value.item(), array_limit=array_limit)
    if isinstance(value, np.ndarray):
        if value.size <= array_limit:
            return json_safe(value.tolist(), array_limit=array_limit)
        finite = value[np.isfinite(value)] if np.issubdtype(value.dtype, np.number) else None
        summary: dict[str, Any] = {
            "type": "ndarray_summary",
            "shape": list(value.shape),
            "dtype": str(value.dtype),
            "size": int(value.size),
        }
        if finite is not None and finite.size:
            summary.update(
                min=float(np.min(finite)),
                max=float(np.max(finite)),
                mean=float(np.mean(finite)),
                finite_count=int(finite.size),
            )
        return summary
    if hasattr(value, "detach") and hasattr(value, "cpu"):
        try:
            return json_safe(value.detach().cpu().numpy(), array_limit=array_limit)
        except Exception:
            pass
    if isinstance(value, Mapping):
        return {
            str(key): json_safe(item, array_limit=array_limit)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        if len(value) > array_limit:
            return {"type": type(value).__name__, "length": len(value)}
        return [json_safe(item, array_limit=array_limit) for item in value]
    if isinstance(value, BaseException):
        return f"{type(value).__name__}: {value}"
    return {"type": type(value).__name__, "repr": repr(value)[:500]}


def pose_record(position: Any, quaternion: Any, *, order: str) -> dict[str, Any]:
    """Return one explicit XYZ/quaternion/RPY record for human diagnostics."""

    position_array = np.asarray(position, dtype=np.float64).reshape(3)
    quaternion_array = np.asarray(quaternion, dtype=np.float64).reshape(4)
    if order == "wxyz":
        quaternion_xyzw = np.roll(quaternion_array, -1)
    elif order == "xyzw":
        quaternion_xyzw = quaternion_array
    else:
        raise ValueError(f"Unsupported quaternion order: {order}")
    quaternion_xyzw = quaternion_xyzw / np.linalg.norm(quaternion_xyzw)
    from scipy.spatial.transform import Rotation

    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="Gimbal lock detected.*")
        rpy_deg = Rotation.from_quat(quaternion_xyzw).as_euler("xyz", degrees=True)
    return {
        "xyz_m": position_array.tolist(),
        f"quaternion_{order}": quaternion_array.tolist(),
        "rpy_deg_xyz": rpy_deg.tolist(),
        "euler_convention": "extrinsic_xyz",
    }


def summarize_result(tool_id: str, result: Any) -> Any:
    """Preserve useful outputs while bounding masks, images, and point clouds."""

    if tool_id.endswith(("segment_sam3_text_prompt@1", "segment_sam3_point_prompt@1")):
        summaries = []
        for item in result or []:
            mask = np.asarray(item.get("mask")) if "mask" in item else None
            summaries.append(
                {
                    "score": json_safe(item.get("score")),
                    "mask_shape": None if mask is None else list(mask.shape),
                    "mask_pixel_count": None
                    if mask is None
                    else int(np.asarray(mask, dtype=bool).sum()),
                    "box": json_safe(item.get("box", item.get("bbox"))),
                }
            )
        return {"detection_count": len(summaries), "detections": summaries}
    if tool_id.endswith("get_object_pose@1") and isinstance(result, tuple):
        if not result or result[0] is None:
            return {"localized": False}
        position, quaternion, extent, points, _obb = result
        points_array = np.asarray(points)
        return {
            "localized": True,
            "pose_world": pose_record(position, quaternion, order="wxyz"),
            "extent_m": json_safe(extent),
            "point_count": int(points_array.shape[0]) if points_array.ndim else 0,
        }
    if tool_id.endswith("sample_grasp_pose@1") and isinstance(result, tuple):
        pregrasps, grasps = result
        if pregrasps is None or grasps is None:
            return {"candidate_count": 0}
        return {
            "candidate_count": min(len(pregrasps), len(grasps)),
            "pregrasp_world": [pose_record(*pose, order="xyzw") for pose in pregrasps],
            "grasp_world": [pose_record(*pose, order="xyzw") for pose in grasps],
        }
    return json_safe(result)


def state_snapshot(context: Any, arm: int | None) -> dict[str, Any]:
    """Capture the complete public robot state without simulator ground truth."""

    snapshot: dict[str, Any] = {}
    capability = getattr(context, "motion", None)
    if capability is None:
        return snapshot
    try:
        snapshot["joint_positions_rad"] = json_safe(
            capability.get_current_joint_positions()
        )
    except Exception as error:
        snapshot["joint_state_error"] = f"{type(error).__name__}: {error}"
    try:
        position, quaternion, yaw = capability.get_robot_position()
        snapshot["base_world"] = {
            **pose_record(position, quaternion, order="xyzw"),
            "yaw_rad": float(yaw),
        }
    except Exception as error:
        snapshot["base_world_error"] = f"{type(error).__name__}: {error}"
    snapshot["selected_arm"] = arm
    snapshot["arms"] = {}
    for current_arm in (0, 1):
        arm_snapshot: dict[str, Any] = {}
        try:
            arm_snapshot["tcp_world"] = pose_record(
                *capability.get_current_eef_pose(current_arm), order="xyzw"
            )
        except Exception as error:
            arm_snapshot["tcp_world_error"] = f"{type(error).__name__}: {error}"
        try:
            arm_snapshot["tcp_base"] = pose_record(
                *capability.get_robot_relative_eef_pose(current_arm), order="xyzw"
            )
        except Exception as error:
            arm_snapshot["tcp_base_error"] = f"{type(error).__name__}: {error}"
        runtime = getattr(capability, "runtime", None)
        reader = (
            None
            if runtime is None
            else getattr(runtime, "get_gripper_diagnostic_snapshot", None)
        )
        if reader is not None:
            try:
                raw = reader(current_arm)
                # Contact object names and internal sensor names are simulator
                # bookkeeping, not public observations.  Keep measured
                # finger/command values and aggregate force/contact evidence,
                # never simulator object-slot identities.
                if isinstance(raw, Mapping):
                    allowed = {
                        key: raw.get(key)
                        for key in (
                            "arm",
                            "sim_step",
                            "force_threshold",
                            "finger_joint_positions_rad",
                            "gripper_closed_command",
                            "gripper_close_fraction_command",
                            "gripper_target_opening_m",
                        )
                        if key in raw
                    }
                    raw_forces = raw.get("force_norms_by_finger_and_object")
                    if raw_forces is not None:
                        try:
                            forces = np.asarray(raw_forces, dtype=np.float64)
                            if forces.ndim == 2:
                                allowed["finger_contact_force_norm_max"] = (
                                    np.max(forces, axis=1).tolist()
                                    if forces.shape[1]
                                    else [0.0] * forces.shape[0]
                                )
                        except (TypeError, ValueError):
                            pass
                    bilateral = raw.get("bilateral_contact_indices")
                    if isinstance(bilateral, (list, tuple, np.ndarray)):
                        allowed["bilateral_contact_count"] = len(bilateral)
                    arm_snapshot["gripper"] = json_safe(allowed)
                else:
                    arm_snapshot["gripper"] = json_safe(raw)
            except Exception as error:
                arm_snapshot["gripper_state_error"] = (
                    f"{type(error).__name__}: {error}"
                )
        snapshot["arms"][str(current_arm)] = arm_snapshot
    return snapshot


class ToolTraceWriter:
    """Append-only per-session tool trace with one detailed JSON per call."""

    schema_version = 1

    def __init__(self, output_dir: str | Path, *, level: str = "full") -> None:
        if level not in {"fast", "diagnostic", "full"}:
            raise ValueError(f"Unsupported tool trace level: {level!r}")
        self.level = level
        self.output_dir = Path(output_dir).expanduser().resolve()
        self.detail_dir = self.output_dir / "tool_trace"
        self.summary_path = self.output_dir / "tool_trace.jsonl"
        existing_ids = []
        if self.detail_dir.is_dir():
            for path in self.detail_dir.glob("*.json"):
                suffix = path.stem.rsplit("_", 1)[-1]
                if suffix.isdigit():
                    existing_ids.append(int(suffix))
        self._next_id = max(existing_ids, default=0) + 1

    @staticmethod
    def _planner_summary(planner: Any) -> Any:
        if not isinstance(planner, Mapping):
            return planner
        keys = (
            "outcome",
            "failure_code",
            "elapsed_s",
            "planning_duration_s",
            "execution_time_s",
            "trajectory_shape",
            "trajectory",
            "start_tcp_world",
            "target_tcp_world",
            "final_tcp_world",
            "terminal_position_error_m",
            "terminal_orientation_error_deg",
            "final_joint_positions_rad",
            "controller_before",
            "controller_after",
        )
        return {key: planner[key] for key in keys if key in planner}

    def _event_for_level(self, event: dict[str, Any]) -> dict[str, Any]:
        if self.level == "full":
            return event
        failed = event.get("status") != "completed" or event.get("failure_code")
        common_keys = (
            "schema_version",
            "operation_id",
            "tool_id",
            "public_name",
            "side_effect",
            "started_at",
            "duration_s",
            "status",
            "failure_code",
            "arguments",
            "result",
            "exception",
        )
        compact = {key: event.get(key) for key in common_keys}
        if self.level == "diagnostic" or failed:
            compact["state_before"] = event.get("state_before")
            compact["state_after"] = event.get("state_after")
            compact["capability_events"] = event.get("capability_events")
            compact["planner"] = self._planner_summary(event.get("planner"))
        return compact

    def next_operation_id(self, public_name: str) -> str:
        operation_id = f"{public_name}_{self._next_id:06d}"
        self._next_id += 1
        return operation_id

    def write(self, event: dict[str, Any]) -> Path:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.detail_dir.mkdir(parents=True, exist_ok=True)
        safe_event = json_safe(self._event_for_level(event), array_limit=4096)
        detail_path = self.detail_dir / f"{event['operation_id']}.json"
        detail_path.write_text(
            json.dumps(safe_event, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        summary = {
            "schema_version": self.schema_version,
            "operation_id": event["operation_id"],
            "tool_id": event["tool_id"],
            "started_at": event["started_at"],
            "duration_s": event["duration_s"],
            "status": event["status"],
            "failure_code": event.get("failure_code"),
            "artifact": str(detail_path.relative_to(self.output_dir)),
        }
        with self.summary_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(summary, sort_keys=True) + "\n")
        return detail_path


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def exception_record(error: BaseException) -> dict[str, Any]:
    return {
        "type": type(error).__name__,
        "message": str(error),
        "traceback": "".join(traceback.format_exception(error)),
    }
