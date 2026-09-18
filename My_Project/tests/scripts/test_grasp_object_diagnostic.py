#!/usr/bin/env python3
"""Run an evidence-first, left-arm-only diagnostic of ``lift2.grasp_object``.

The script deliberately invokes the public Tool once for each explicit pose pair
returned by ``sample_grasp_pose``.  It does not alter grasp execution or add any
form of assisted attachment.  Artifacts make a failed grasp attributable to an
IK/pose error, missing finger contact, closure ejection, or loss during lifting.
"""

from __future__ import annotations

import argparse
import copy
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import traceback
from typing import Any, Callable

import imageio.v3 as iio
import numpy as np
from scipy.spatial.transform import Rotation


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from robolab.core.motion.frames import (
    LIFT2_TCP_APPROACH_AXIS,
    quaternion_wxyz_to_xyzw,
    world_pose_to_base,
)

TOOL_IDS = (
    "lift2.sample_grasp_pose@1",
    "lift2.grasp_object@1",
    "lift2.move_hand@1",
    "lift2.check_object_in_hand@1",
    "lift2.write_video@1",
)


def _jsonable(value: Any) -> Any:
    if all(hasattr(value, name) for name in ("center", "extent", "R")):
        return {name: np.asarray(getattr(value, name)).tolist() for name in ("center", "extent", "R")}
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, tuple):
        return [_jsonable(item) for item in value]
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    return value


def _write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(_jsonable(value), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _orientation_error_deg(target_xyzw: np.ndarray, actual_wxyz: np.ndarray) -> float:
    target = Rotation.from_quat(np.asarray(target_xyzw, dtype=np.float64).reshape(4))
    actual = Rotation.from_quat(np.asarray(actual_wxyz, dtype=np.float64).reshape(4)[[1, 2, 3, 0]])
    return float(np.rad2deg((target * actual.inv()).magnitude()))


def _pose_record(
    position: np.ndarray, quaternion: np.ndarray, *, quaternion_order: str
) -> dict[str, Any]:
    """Return one pose with explicit frame-independent numeric conventions."""

    position = np.asarray(position, dtype=np.float64).reshape(3)
    quaternion = np.asarray(quaternion, dtype=np.float64).reshape(4)
    quaternion_xyzw = (
        quaternion_wxyz_to_xyzw(quaternion)
        if quaternion_order == "wxyz"
        else quaternion
    )
    return {
        "xyz_m": position,
        "rpy_xyz_deg": Rotation.from_quat(quaternion_xyzw).as_euler(
            "xyz", degrees=True
        ),
        f"quaternion_{quaternion_order}": quaternion,
        "quaternion_xyzw": quaternion_xyzw,
    }


class GraspDiagnostic:
    def __init__(self, backend: Any, session: Any, tools: dict[str, Callable[..., Any]], output_dir: Path, object_name: str, seed: int = 1) -> None:
        self.backend = backend
        self.session = session
        self.runtime = session.runtime
        self.capabilities = session.capabilities
        self.tools = tools
        self.output_dir = output_dir
        self.object_name = object_name
        self.seed = int(seed)
        self.stages: list[dict[str, Any]] = []
        self._targets: dict[str, tuple[np.ndarray, np.ndarray]] = {}

    def _rigid_object(self) -> tuple[str | None, Any | None]:
        objects = getattr(self.backend.env.scene, "rigid_objects", {})
        exact = objects.get(self.object_name)
        if exact is not None:
            return self.object_name, exact
        needle = self.object_name.lower()
        for name, obj in objects.items():
            if needle in str(name).lower():
                return str(name), obj
        return None, None

    def _contact_state(self, arm: int = 0) -> dict[str, Any]:
        arm_name = "left" if arm == 0 else "right"
        sensor = self.backend.env.scene.sensors.get(f"{arm_name}_gripper__all_objs")
        if sensor is None:
            return {"sensor_available": False}
        force = sensor.data.force_matrix_w[0].detach().cpu().numpy().astype(np.float64)
        norms = np.linalg.norm(force, axis=-1)
        candidates = [name for name in (getattr(self.backend.env_cfg, "contact_object_list", None) or []) if name != "table"]
        return {
            "sensor_available": True,
            "force_matrix_w": force,
            "force_norms": norms,
            "both_fingers_contact_indices": np.flatnonzero((norms > 0.1).sum(axis=0) >= 2),
            "contact_object_candidates": candidates,
        }

    def snapshot(self, label: str, *, target: tuple[np.ndarray, np.ndarray] | None = None) -> dict[str, Any]:
        tcp_position, tcp_quat_wxyz = self.runtime.get_tcp_pose_world(0)
        tcp_base_position, tcp_base_quat_wxyz = self.runtime.get_tcp_pose_base(0)
        object_key, rigid_object = self._rigid_object()
        object_state: dict[str, Any] = {"name": object_key}
        if rigid_object is not None:
            object_position = rigid_object.data.root_pos_w[0, :3].detach().cpu().numpy()
            object_quaternion_wxyz = rigid_object.data.root_quat_w[0].detach().cpu().numpy()
            object_state.update({
                "position_world": object_position,
                "quaternion_wxyz_world": object_quaternion_wxyz,
                "pose_world": _pose_record(
                    object_position, object_quaternion_wxyz, quaternion_order="wxyz"
                ),
                "linear_velocity_world": rigid_object.data.root_lin_vel_w[0, :3].detach().cpu().numpy(),
                "angular_velocity_world": rigid_object.data.root_ang_vel_w[0, :3].detach().cpu().numpy(),
            })
        entry: dict[str, Any] = {
            "label": label,
            "sim_step": int(getattr(self.backend, "_sim_step_count", -1)),
            "tcp_world": _pose_record(
                tcp_position, tcp_quat_wxyz, quaternion_order="wxyz"
            ),
            "tcp_base": _pose_record(
                tcp_base_position, tcp_base_quat_wxyz, quaternion_order="wxyz"
            ),
            "joints_20": self.runtime.get_joint_positions(),
            "joint_control": self.backend.get_joint_control_snapshot(),
            "left_gripper_positions": self.backend._gripper_joint_positions(0),
            "object": object_state,
            "contact": self._contact_state(0),
            "check_object_in_hand": bool(self.tools["check_object_in_hand"](arm=0)),
        }
        if target is not None:
            target_position, target_quat_xyzw = target
            base_position, base_quat_wxyz, _ = self.runtime.get_base_pose_world()
            target_base_position, target_base_quat_wxyz = world_pose_to_base(
                target_position,
                np.asarray(target_quat_xyzw, dtype=np.float64)[[3, 0, 1, 2]],
                base_position,
                base_quat_wxyz,
            )
            entry["target_tcp_world"] = _pose_record(
                target_position, target_quat_xyzw, quaternion_order="xyzw"
            )
            entry["target_tcp_base"] = _pose_record(
                target_base_position, target_base_quat_wxyz, quaternion_order="wxyz"
            )
            entry["tcp_position_error_m"] = float(np.linalg.norm(np.asarray(tcp_position) - target_position))
            entry["tcp_orientation_error_deg"] = _orientation_error_deg(target_quat_xyzw, tcp_quat_wxyz)
            if rigid_object is not None:
                tcp_rotation = Rotation.from_quat(np.asarray(tcp_quat_wxyz)[[1, 2, 3, 0]]).as_matrix()
                entry["object_position_in_tcp_m"] = tcp_rotation.T @ (np.asarray(object_state["position_world"]) - tcp_position)
        self.stages.append(entry)
        return entry

    def _install_stage_hooks(self, pregrasp: tuple[np.ndarray, np.ndarray], grasp: tuple[np.ndarray, np.ndarray]) -> Callable[[], None]:
        caps = self.capabilities
        original_open = caps.open_gripper
        original_move = caps.move_to_joint_positions
        original_close = caps.close_gripper
        original_postgrasp_lift = caps._postgrasp_lift
        original_move_hand = caps.move_hand
        move_count = 0
        in_postgrasp_lift = False

        def open_hook(arm: int = 0):
            result = original_open(arm)
            self.snapshot("after_open_gripper")
            return result

        def move_hook(target_joint_positions, max_steps: int = 20, settle_steps: int = 10):
            nonlocal move_count
            result = original_move(target_joint_positions, max_steps=max_steps, settle_steps=settle_steps)
            move_count += 1
            if move_count == 1:
                self.snapshot("after_pregrasp", target=pregrasp)
            elif move_count == 2:
                self.snapshot("after_grasp", target=grasp)
            else:
                self.snapshot(f"after_joint_motion_{move_count}")
            return result

        def close_hook(arm: int = 0):
            result = original_close(arm)
            self.snapshot("after_close_gripper", target=grasp)
            return result

        def postgrasp_lift_hook(arm: int = 0):
            nonlocal in_postgrasp_lift
            in_postgrasp_lift = True
            try:
                result = original_postgrasp_lift(arm)
            finally:
                in_postgrasp_lift = False
            entry = self.snapshot("after_lift_arm")
            planner = getattr(caps, "motion_planner", None)
            entry["curobo_plan_diagnostics"] = copy.deepcopy(
                getattr(planner, "last_plan_diagnostics", None)
            )
            entry["lift_command_succeeded"] = bool(result)
            return result

        def move_hand_hook(target_pose, arm: int = 0, **kwargs):
            # Record both the pregrasp and postgrasp CuRobo calls while
            # preserving the current public signature (notably allow_lift).
            label = (
                "before_lift_curobo_plan"
                if in_postgrasp_lift
                else "before_pregrasp_curobo_plan"
            )
            self.snapshot(label, target=target_pose)
            return original_move_hand(target_pose, arm=arm, **kwargs)

        caps.open_gripper = open_hook
        caps.move_to_joint_positions = move_hook
        caps.close_gripper = close_hook
        caps._postgrasp_lift = postgrasp_lift_hook
        caps.move_hand = move_hand_hook

        def restore() -> None:
            caps.open_gripper = original_open
            caps.move_to_joint_positions = original_move
            caps.close_gripper = original_close
            caps._postgrasp_lift = original_postgrasp_lift
            caps.move_hand = original_move_hand
        return restore

    def _postgrasp_validation(self) -> dict[str, Any]:
        """Validate real lift motion and object co-motion, not cached contact."""

        labels = {entry["label"]: entry for entry in self.stages}
        before = labels.get("before_lift_curobo_plan")
        after = labels.get("after_lift_arm")
        if before is None or after is None:
            return {"lift_attempted": False}

        before_tcp = np.asarray(before["tcp_world"]["xyz_m"], dtype=np.float64)
        after_tcp = np.asarray(after["tcp_world"]["xyz_m"], dtype=np.float64)
        target = np.asarray(
            before["target_tcp_world"]["xyz_m"], dtype=np.float64
        )
        before_object = np.asarray(
            before["object"].get("position_world", [np.nan] * 3), dtype=np.float64
        )
        after_object = np.asarray(
            after["object"].get("position_world", [np.nan] * 3), dtype=np.float64
        )
        before_relative = before_object - before_tcp
        after_relative = after_object - after_tcp
        return {
            "lift_attempted": True,
            "lift_command_succeeded": bool(after.get("lift_command_succeeded", False)),
            "curobo_plan_outcome": (after.get("curobo_plan_diagnostics") or {}).get("outcome"),
            "tcp_command_delta_world_m": target - before_tcp,
            "tcp_actual_delta_world_m": after_tcp - before_tcp,
            "tcp_target_error_m": float(np.linalg.norm(after_tcp - target)),
            "object_actual_delta_world_m": after_object - before_object,
            "object_relative_to_tcp_before_m": before_relative,
            "object_relative_to_tcp_after_m": after_relative,
            "object_relative_to_tcp_change_m": float(
                np.linalg.norm(after_relative - before_relative)
            ),
            "contact_after_lift": bool(after["check_object_in_hand"]),
        }

    def _classify(
        self, exception: dict[str, str] | None, postgrasp: dict[str, Any]
    ) -> str:
        if exception:
            text = (exception.get("type", "") + " " + exception.get("message", "")).lower()
            return "graspnet_ik_unreachable" if "ik" in text or "joint limit" in text else "runtime_exception"
        labels = {entry["label"]: entry for entry in self.stages}
        pre = labels.get("after_pregrasp")
        grasp = labels.get("after_grasp")
        close = labels.get("after_close_gripper")
        lift = labels.get("after_lift_arm")
        if pre is None:
            return "pregrasp_execution_error"
        if grasp is None:
            return "grasp_execution_error"
        if float(grasp.get("tcp_position_error_m", np.inf)) > 0.03 or float(grasp.get("tcp_orientation_error_deg", np.inf)) > 12.0:
            return "tcp_pose_mismatch"
        if close is None:
            return "close_gripper_not_reached"
        norms = np.asarray(close["contact"].get("force_norms", []))
        if norms.size == 0 or not np.any(norms > 0.1):
            return "no_finger_contact"
        if not np.any((norms > 0.1).sum(axis=0) >= 2):
            return "single_finger_contact"
        if lift is None:
            return "postgrasp_lift_not_attempted"
        if not postgrasp.get("lift_command_succeeded", False):
            return "postgrasp_planning_failed"
        if float(postgrasp.get("tcp_target_error_m", np.inf)) > 0.03:
            return "postgrasp_execution_error"
        if not lift["check_object_in_hand"]:
            return "dropped_after_lift"
        # A held object must move with the commanded TCP, not merely preserve a
        # sensor contact at its original table pose.
        if float(postgrasp.get("object_actual_delta_world_m", [0.0, 0.0, 0.0])[2]) < 0.06:
            return "object_not_lifted"
        if float(postgrasp.get("object_relative_to_tcp_change_m", np.inf)) > 0.03:
            return "object_slipped_during_lift"
        return "held_after_lift"

    def run_candidate(self, index: int, pregrasp: tuple[np.ndarray, np.ndarray], grasp: tuple[np.ndarray, np.ndarray]) -> dict[str, Any]:
        self.stages = []
        candidate_type = f"sample_grasp_pose_candidate_{index}"
        candidate_dir = self.output_dir / f"candidate_{index:02d}_{candidate_type}"
        candidate_dir.mkdir(parents=True, exist_ok=True)
        self.backend.reset(seed=self.seed)
        self.backend.enable_video_capture(True, clear=True, wrist_camera=True)
        self.session.begin_episode()
        self.snapshot("before_grasp_object")
        self.backend.start_joint_control_trace(max_samples=5000)
        restore = self._install_stage_hooks(pregrasp, grasp)
        exception = None
        value: Any = None
        try:
            value = self.tools["grasp_object"](pregrasp, grasp, self.object_name, arm=0)
        except Exception as error:  # Preserve the exception as diagnostic evidence, then test the next candidate.
            exception = {"type": type(error).__name__, "message": str(error)}
        finally:
            restore()
        self.snapshot("after_grasp_object_return")
        self.backend._settle_robot(steps=60)
        self.snapshot("post_lift_observe")
        trace = self.backend.stop_joint_control_trace()
        frames = self.backend.get_video_frames_by_camera(clear=False)
        video_paths = {}
        for camera, camera_frames in frames.items():
            path = candidate_dir / f"{camera}.mp4"
            if camera_frames:
                iio.imwrite(path, np.asarray(camera_frames), fps=30, codec="libx264", pixelformat="yuv420p")
                video_paths[camera] = path
        approach_axis_tcp = LIFT2_TCP_APPROACH_AXIS
        postgrasp_validation = self._postgrasp_validation()
        report = {
            "candidate_index": index,
            "candidate_type": candidate_type,
            "arm": 0,
            "object_name": self.object_name,
            "pregrasp_pose_world": pregrasp,
            "grasp_pose_world": grasp,
            "physical_approach_axis_tcp_local": approach_axis_tcp,
            "approach_direction_world": Rotation.from_quat(grasp[1]).apply(approach_axis_tcp),
            "tool_return": value,
            "exception": exception,
            "final_check_object_in_hand": bool(self.tools["check_object_in_hand"](arm=0)),
            "postgrasp_validation": postgrasp_validation,
            "classification": self._classify(exception, postgrasp_validation),
            "stages": self.stages,
            "videos": video_paths,
        }
        _write_json(candidate_dir / "report.json", report)
        np.savez_compressed(candidate_dir / "joint_control_trace.npz", snapshots=np.asarray([json.dumps(_jsonable(item)) for item in trace]))
        return report


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task-file", default=str(PROJECT_ROOT / "robolab/tasks/apple_plate.py"))
    parser.add_argument("--service-config", default=str(PROJECT_ROOT / "configs/agent_tools/services_remote_models.yaml"))
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--object-name", default="apple")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument(
        "--candidate-index",
        type=int,
        default=None,
        help="Run only one sampled candidate (default: run every candidate).",
    )
    parser.add_argument("--registration-decimation", type=int, default=8)
    parser.add_argument("--renderer", choices=("realtime", "pathtracing"), default="realtime")
    parser.add_argument("--rendering-type", choices=("performance", "balanced", "quality"), default=None)
    parser.add_argument("--yes", action="store_true", help="Required: runs left-arm grasp_object twice in Isaac Sim.")
    from isaaclab.app import AppLauncher
    AppLauncher.add_app_launcher_args(parser)
    args = parser.parse_args()
    if not args.yes:
        parser.error("--yes is required because this run moves the left arm and gripper")
    args.enable_cameras = True
    return args


def main() -> int:
    args = _parse_args()
    from isaaclab.app import AppLauncher
    app_launcher = AppLauncher(args)
    simulation_app = app_launcher.app
    backend = session = None
    try:
        from robolab.agent_tools import create_default_registry
        import robolab.constants as constants
        from robolab.core.runtime import IsaacLift2Runtime, configure_lift2_runtime
        from robolab.core.task.task_utils import load_task_from_file
        from robolab.eval.tool_session import Lift2ToolSession
        from robolab.registrations.full_scene import register_full_scene_envs

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_dir = Path(args.output_dir or PROJECT_ROOT / "outputs" / f"grasp_object_diagnostic_{timestamp}").expanduser().resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        os.environ["LYT_OUTPUT_DIR"] = str(output_dir)
        constants.set_output_dir(str(output_dir))
        load_task_from_file(str(Path(args.task_file).resolve()))
        generated = register_full_scene_envs(task=str(Path(args.task_file).resolve()), action_mode="joint_position", decimation=args.registration_decimation)
        env_cfg_type = generated[Path(args.task_file).stem]
        configure_lift2_runtime(env_cfg_type, device=args.device, renderer=args.renderer, rendering_mode=args.rendering_type)
        backend = IsaacLift2Runtime(enable_render=True)
        backend.reset(seed=args.seed)
        registry = create_default_registry()
        session = Lift2ToolSession.create(backend, TOOL_IDS, output_dir=output_dir, service_config=args.service_config, device=args.device, registry=registry)
        session.begin_episode()
        tools = dict(session.bound_tools.functions())
        pregrasps, grasps = tools["sample_grasp_pose"](args.object_name)
        if not pregrasps or not grasps or len(pregrasps) != len(grasps):
            raise RuntimeError("sample_grasp_pose did not return aligned grasp candidates")
        diagnostic = GraspDiagnostic(
            backend, session, tools, output_dir, args.object_name, seed=args.seed
        )
        indexed_candidates = list(enumerate(zip(pregrasps, grasps)))
        if args.candidate_index is not None:
            if not 0 <= args.candidate_index < len(indexed_candidates):
                raise ValueError(
                    f"candidate index {args.candidate_index} is outside "
                    f"[0, {len(indexed_candidates) - 1}]"
                )
            indexed_candidates = [indexed_candidates[args.candidate_index]]
        reports = [
            diagnostic.run_candidate(index, pregrasp, grasp)
            for index, (pregrasp, grasp) in indexed_candidates
        ]
        summary = {"output_dir": output_dir, "object_name": args.object_name, "arm": 0, "results": reports}
        _write_json(output_dir / "summary.json", summary)
        print(f"Diagnostic complete: {output_dir}")
        for report in reports:
            print(f"candidate {report['candidate_index']}: {report['classification']}, held={report['final_check_object_in_hand']}")
        return 0
    except Exception as error:
        print(f"[FATAL] {type(error).__name__}: {error}")
        traceback.print_exc()
        return 2
    finally:
        if session is not None:
            session.close()
        if backend is not None:
            backend.close()
        simulation_app.close()


if __name__ == "__main__":
    raise SystemExit(main())
