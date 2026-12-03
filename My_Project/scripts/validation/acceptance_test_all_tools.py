#!/usr/bin/env python3
"""Acceptance-test every public Tool against the project Lift2 contract.

This is intentionally one indivisible acceptance run.  It performs a source-level
contract audit and then invokes every registered Tool through Lift2ToolSession in
Isaac Sim.  It has no phase, selection, or skip flags: missing model evidence,
missing artifacts, motion mismatch, or an untested Tool fails the complete run.
"""

from __future__ import annotations

import argparse
import ast
from dataclasses import dataclass
from datetime import datetime
import hashlib
import inspect
import json
import os
from pathlib import Path
import sys
import time
import traceback
from typing import Any, Callable

import imageio.v3 as iio
import numpy as np
from PIL import Image
from scipy.spatial.transform import Rotation


PROJECT_ROOT = Path(__file__).resolve().parents[2]
CAPABILITY_SOURCE = PROJECT_ROOT / "robolab/core/capabilities/lift2.py"
CONTRACT_PATH = PROJECT_ROOT / "configs/agent_tools/contracts/lift2_tool_contract.json"
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


TOOL_ORDER = (
    "lift2.get_env_observation@1",
    "lift2.segment_sam3_text_prompt@1",
    "lift2.segment_sam3_point_prompt@1",
    "lift2.point_prompt_molmo@1",
    "lift2.navigate_to_pose@1",
    "lift2.get_navigation_pose@1",
    "lift2.measure_surface_clearance@1",
    "lift2.navigate_relative@1",
    "lift2.get_sam3_mask@1",
    "lift2.get_object_pose@1",
    "lift2.sample_grasp_pose@1",
    "lift2.get_current_joint_positions@1",
    "lift2.get_current_eef_pose@1",
    "lift2.get_robot_relative_eef_pose@1",
    "lift2.solve_ik@1",
    "lift2.move_to_joint_positions@1",
    "lift2.goto_home_joint_position@1",
    "lift2.move_hand@1",
    "lift2.lift_arm@1",
    "lift2.open_gripper@1",
    "lift2.close_gripper@1",
    "lift2.check_object_in_hand@1",
    "lift2.get_robot_position@1",
    "lift2.get_room_context@1",
    "lift2.get_room_navigation_route@1",
    "lift2.find_object_base_rotate@1",
    "lift2.save_current_observation@1",
    "lift2.write_video@1",
    "lift2.move_lift@1",
    "lift2.grasp_object@1",
)


EXPECTED_DYNAMIC_CASE_COUNTS = {
    "lift2.get_current_eef_pose@1": 2,
    "lift2.get_robot_relative_eef_pose@1": 2,
    "lift2.solve_ik@1": 2,
    "lift2.move_to_joint_positions@1": 24,
    "lift2.goto_home_joint_position@1": 1,
    "lift2.move_hand@1": 21,
    "lift2.lift_arm@1": 2,
    "lift2.open_gripper@1": 2,
    "lift2.close_gripper@1": 2,
    "lift2.check_object_in_hand@1": 2,
    "lift2.move_lift@1": 1,
    "lift2.grasp_object@1": 2,
}


# These are explicit, reviewable semantic anchors.  A changed implementation must
# either retain them or update this acceptance contract with a documented reason.
REQUIRED_LOGIC = {
    "get_env_observation": ("head_camera", "np.uint8", "np.float32", "np.isfinite"),
    "segment_sam3_text_prompt": ("sam3_segment", "text_prompt", "save_sam3_debug_images"),
    "segment_sam3_point_prompt": ("sam3_point_segment", "Image.fromarray", "point_coords"),
    "point_prompt_molmo": ("molmo_point", "Image.fromarray", "objects=[text_prompt]"),
    "get_navigation_pose": (
        "ConvexHull",
        "np.median",
        "_current_lift2_body_footprint",
        "_nearest_point_cloud_docking_pose",
    ),
    "measure_surface_clearance": (
        "_current_lift2_body_footprint",
        "support_distance",
        "arms_and_grippers_excluded",
    ),
    "navigate_relative": (
        "world_delta",
        "Relative navigation translation is limited",
        "fallback_candidates_used",
    ),
    "get_sam3_mask": ("segment_sam3_text_prompt", "max(results", "sum()"),
    "get_object_pose": ("segment_sam3_text_prompt", "_filtered_object_geometry", "decompose_pose_matrix"),
    "sample_grasp_pose": ("segment_sam3_text_prompt", "_plan_grasp", "contact_grasp_camera_to_tcp_world"),
    "get_current_joint_positions": ("get_joint_positions",),
    "get_current_eef_pose": ("get_tcp_pose_world", "quaternion_wxyz_to_xyzw"),
    "get_robot_relative_eef_pose": ("get_tcp_pose_base", "quaternion_wxyz_to_xyzw"),
    "solve_ik": ("solve_lift2_ik_world", "offset_translation"),
    "move_to_joint_positions": ("reshape(20)", "max_steps=max_steps", "settle_steps=settle_steps"),
    "goto_home_joint_position": ("get_home_arm_joint_positions", "move_arm_to_joint_positions"),
    "move_hand": ("plan_and_execute", "target_pose", "arm=arm"),
    "lift_arm": ("_postgrasp_lift",),
    "open_gripper": ("command_gripper", "1.0", "max_steps=32"),
    "close_gripper": ("command_gripper", "0.0", "max_steps=32"),
    "check_object_in_hand": ("check_object_in_hand",),
    "grasp_object": ("_require_single_grasp_pair", "pregrasp_plan_execute", "grasp_joints", "close_gripper", "_postgrasp_lift"),
    "get_robot_position": ("get_base_pose_world", "quaternion_wxyz_to_xyzw"),
    "get_room_context": ("get_room_context",),
    "get_room_navigation_route": ("get_room_navigation_route",),
    "navigate_to_pose": ("NAVIGATION_CANDIDATE_OFFSET", "offsets =", "runtime.navigate_to_pose"),
    "find_object_base_rotate": ("heading_offsets =", "search_angular_speed = 1.2", "execute_base_pose_trajectory", "segment_sam3_text_prompt"),
    "save_current_observation": ("save_current_observation",),
    "write_video": ("get_video_frames", "left_wrist", "right_wrist", "imageio.get_writer"),
    "move_lift": ("move_lift", "max_steps=max_steps"),
}


@dataclass
class Settings:
    task_file: Path
    service_config: Path
    output_dir: Path
    object_name: str
    seed: int
    device: str
    renderer: str
    rendering_type: str | None
    registration_decimation: int
    cartesian_delta: float
    orientation_delta_degrees: float
    joint_delta: float
    lift_delta: float


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _jsonable(value: Any, *, max_array: int = 64) -> Any:
    if isinstance(value, np.ndarray):
        if value.size <= max_array:
            return value.tolist()
        finite = value[np.isfinite(value)] if np.issubdtype(value.dtype, np.number) else []
        return {
            "type": "ndarray",
            "shape": list(value.shape),
            "dtype": str(value.dtype),
            "min": float(np.min(finite)) if len(finite) else None,
            "max": float(np.max(finite)) if len(finite) else None,
        }
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Image.Image):
        return {"type": "PIL.Image", "mode": value.mode, "size": list(value.size)}
    if isinstance(value, tuple):
        return [_jsonable(item, max_array=max_array) for item in value]
    if isinstance(value, list):
        return [_jsonable(item, max_array=max_array) for item in value]
    if isinstance(value, dict):
        return {str(k): _jsonable(v, max_array=max_array) for k, v in value.items()}
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return {"type": type(value).__name__, "repr": repr(value)[:500]}


def _method_node(path: Path, method_name: str) -> tuple[ast.FunctionDef, str]:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == method_name:
            return node, source
    raise AssertionError(f"{method_name} is absent from {path}")


def _parameters(node: ast.FunctionDef, *, drop_first: bool) -> list[dict[str, Any]]:
    args = list(node.args.posonlyargs) + list(node.args.args)
    if drop_first:
        args = args[1:]
    defaults: list[ast.expr | None] = [None] * (len(args) - len(node.args.defaults)) + list(node.args.defaults)
    result = []
    for argument, default in zip(args, defaults, strict=True):
        result.append(
            {
                "name": argument.arg,
                "default": None if default is None else ast.unparse(default),
            }
        )
    return result


def _loaded_parameters(node: ast.FunctionDef, parameters: list[dict[str, Any]]) -> dict[str, bool]:
    loaded = {
        child.id
        for child in ast.walk(node)
        if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load)
    }
    return {item["name"]: item["name"] in loaded for item in parameters}


def source_audit(registry) -> dict[str, Any]:
    contract = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    registered = set(registry.ids)
    expected = set(TOOL_ORDER)
    if registered != expected:
        raise AssertionError(
            f"Registry mismatch: missing={sorted(expected - registered)}, "
            f"unexpected={sorted(registered - expected)}"
        )
    if contract.get("contract_id") != "lift2-tool-contract":
        raise AssertionError("Unexpected Lift2 contract identity")
    if set(contract["tools"]) != {
        item.removeprefix("lift2.").removesuffix("@1") for item in TOOL_ORDER
    }:
        raise AssertionError("Frozen Lift2 contract does not cover every registered Tool")

    results: dict[str, Any] = {}
    for tool_id in TOOL_ORDER:
        name = tool_id.removeprefix("lift2.").removesuffix("@1")
        definition = registry.definition(tool_id)
        wrapper_path = Path(inspect.getsourcefile(definition.implementation) or "")
        wrapper_node, wrapper_text = _method_node(wrapper_path, name)
        wrapper_params = _parameters(wrapper_node, drop_first=True)
        owner_path = (
            wrapper_path
            if name in {"get_navigation_pose", "measure_surface_clearance"}
            else CAPABILITY_SOURCE
        )
        owner_lookup_name = (
            "_navigate_to_pose_candidates" if name == "navigate_to_pose" else name
        )
        if name == "grasp_object":
            # The public capability method is a stable-result adapter; audit
            # the unchanged execution implementation for the required grasp
            # sequence and keep the adapter's exception boundary separate.
            owner_lookup_name = "_grasp_object_impl"
        owner_node, owner_text = _method_node(owner_path, owner_lookup_name)
        owner_source = ast.get_source_segment(owner_text, owner_node) or ""
        wrapper_source = ast.get_source_segment(wrapper_text, wrapper_node) or ""
        checks: list[dict[str, Any]] = []

        wrapper_usage = _loaded_parameters(wrapper_node, wrapper_params)
        for parameter in wrapper_params:
            param_name = parameter["name"]
            checks.append(
                {
                    "check": f"public_parameter_consumed:{param_name}",
                    "passed": wrapper_usage[param_name],
                }
            )
        for token in REQUIRED_LOGIC[name]:
            checks.append(
                {
                    "check": f"required_logic:{token}",
                    "passed": token in owner_source,
                }
            )
        checks.append(
            {
                "check": "conformance_reference_present",
                "passed": definition.spec.conformance_ref
                == (
                    "configs/agent_tools/contracts/lift2_tool_contract.json"
                    f"#tools.{name}"
                ),
                "value": definition.spec.conformance_ref,
            }
        )
        checks.append(
            {
                "check": "registry_signature_is_canonical",
                "passed": definition.spec.python_signature
                == str(definition.signature),
            }
        )
        results[tool_id] = {
            "status": "pass" if all(item["passed"] for item in checks) else "fail",
            "checks": checks,
            "public_signature": str(definition.signature),
            "wrapper_parameters": wrapper_params,
            "wrapper_parameter_usage": wrapper_usage,
            "wrapper_source": {"path": str(wrapper_path), "line": wrapper_node.lineno, "sha256": hashlib.sha256(wrapper_source.encode()).hexdigest()},
            "logic_source": {"path": str(owner_path), "line": owner_node.lineno, "sha256": hashlib.sha256(owner_source.encode()).hexdigest()},
            "contract": contract["tools"][name],
        }
    return {
        "status": "pass" if all(v["status"] == "pass" for v in results.values()) else "fail",
        "lift2_capabilities_sha256": _sha256(CAPABILITY_SOURCE),
        "tool_contract_sha256": _sha256(CONTRACT_PATH),
        "tools": results,
    }


class EvidenceTracer:
    def __init__(self, output_dir: Path) -> None:
        self.output_dir = output_dir / "evidence"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.events: list[dict[str, Any]] = []
        self.tool_name = "setup"

    def begin(self, tool_name: str) -> None:
        self.tool_name = tool_name
        self.events = []

    def wrap(self, owner: Any, attribute: str, component: str) -> None:
        original = getattr(owner, attribute, None)
        if original is None or getattr(original, "_acceptance_traced", False):
            return

        def traced(*args, **kwargs):
            event: dict[str, Any] = {
                "component": component,
                "method": attribute,
                "inputs": _jsonable({"args": args, "kwargs": kwargs}),
                "started_at": datetime.now().isoformat(),
            }
            if component == "trajectory_executor" and args:
                trajectory = np.asarray(args[0])
                path = self.output_dir / f"{self.tool_name}_{len(self.events):03d}_trajectory.npz"
                np.savez_compressed(path, positions=trajectory)
                event["trajectory_file"] = str(path)
                event["trajectory_shape"] = list(trajectory.shape)
                event["trajectory_first"] = _jsonable(trajectory[0]) if len(trajectory) else None
                event["trajectory_last"] = _jsonable(trajectory[-1]) if len(trajectory) else None
            start = time.perf_counter()
            try:
                result = original(*args, **kwargs)
                event["output"] = _jsonable(result)
                if component == "sam3" and isinstance(result, list):
                    arrays = {
                        f"mask_{index}": np.asarray(item["mask"])
                        for index, item in enumerate(result)
                        if isinstance(item, dict) and "mask" in item
                    }
                    if arrays:
                        path = self.output_dir / f"{self.tool_name}_{len(self.events):03d}_{attribute}.npz"
                        np.savez_compressed(path, **arrays)
                        event["raw_output_file"] = str(path)
                elif component == "contact_graspnet" and isinstance(result, tuple):
                    path = self.output_dir / f"{self.tool_name}_{len(self.events):03d}_{attribute}.npz"
                    np.savez_compressed(
                        path,
                        **{f"output_{index}": np.asarray(item) for index, item in enumerate(result)},
                    )
                    event["raw_output_file"] = str(path)
                event["status"] = "returned"
                return result
            except Exception as error:
                event["status"] = "raised"
                event["exception"] = {"type": type(error).__name__, "message": str(error)}
                raise
            finally:
                event["elapsed_s"] = time.perf_counter() - start
                self.events.append(event)

        traced._acceptance_traced = True
        setattr(owner, attribute, traced)

    def count(self, component: str, method: str | None = None) -> int:
        return sum(
            event["component"] == component
            and (method is None or event["method"] == method)
            for event in self.events
        )


def _assert(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _expect_exception(
    operation: Callable[[], Any],
    exception_type: type[BaseException],
    label: str,
) -> dict[str, str]:
    try:
        operation()
    except exception_type as error:
        return {
            "case": label,
            "exception_type": type(error).__name__,
            "message": str(error),
        }
    except Exception as error:
        raise AssertionError(
            f"{label} raised {type(error).__name__}, expected {exception_type.__name__}"
        ) from error
    raise AssertionError(f"{label} did not raise {exception_type.__name__}")


def _quat_ok(quaternion: Any, *, atol: float = 1.0e-4) -> bool:
    value = np.asarray(quaternion, dtype=np.float64)
    return value.shape == (4,) and np.all(np.isfinite(value)) and abs(np.linalg.norm(value) - 1.0) <= atol


def _pose_ok(pose: Any) -> bool:
    return (
        isinstance(pose, (tuple, list))
        and len(pose) == 2
        and np.asarray(pose[0]).shape == (3,)
        and np.all(np.isfinite(pose[0]))
        and _quat_ok(pose[1])
    )


def _orientation_error_degrees(actual_xyzw, target_xyzw) -> float:
    actual = Rotation.from_quat(np.asarray(actual_xyzw, dtype=np.float64))
    target = Rotation.from_quat(np.asarray(target_xyzw, dtype=np.float64))
    return float(np.rad2deg((target * actual.inv()).magnitude()))


class AcceptanceRunner:
    POSITION_TOLERANCE = 0.03
    ORIENTATION_TOLERANCE_DEG = 12.0
    JOINT_TOLERANCE = 0.01
    LOCK_TOLERANCE = 0.003

    def __init__(self, settings: Settings, backend: Any, session: Any, registry: Any, static: dict[str, Any]) -> None:
        self.settings = settings
        self.backend = backend
        self.session = session
        self.registry = registry
        self.static = static
        self.tools = dict(session.bound_tools.functions())
        self.results: list[dict[str, Any]] = []
        self.tracer = EvidenceTracer(settings.output_dir)
        self._install_tracing()

    def _install_tracing(self) -> None:
        capabilities = self.session.capabilities
        for attribute, component in (
            ("sam3_segment", "sam3"),
            ("sam3_point_segment", "sam3"),
            ("molmo_point", "molmo"),
            ("graspnet_plan", "contact_graspnet"),
        ):
            self.tracer.wrap(capabilities, attribute, component)
        for attribute in (
            "solve_lift2_ik_world",
            "move_to_joint_positions",
            "command_gripper",
            "check_object_in_hand",
            "navigate_to_pose",
            "move_lift",
            "save_current_observation",
            "get_video_frames",
            "execute_active_joint_trajectory",
        ):
            component = "trajectory_executor" if attribute == "execute_active_joint_trajectory" else "lift2_runtime"
            self.tracer.wrap(self.session.runtime, attribute, component)
        if self.session.motion_planner is not None:
            self.tracer.wrap(self.session.motion_planner, "plan_and_execute", "curobo")

    def reset(self) -> None:
        self.backend.reset(seed=self.settings.seed)
        self.backend.enable_video_capture(True, clear=True, wrist_camera=True)
        self.session.begin_episode()

    def state(self) -> dict[str, Any]:
        joints = np.asarray(self.tools["get_current_joint_positions"](), dtype=np.float64)
        base_position, base_quaternion, base_yaw = self.tools["get_robot_position"]()
        return {
            "joints": joints,
            "base_position": np.asarray(base_position, dtype=np.float64),
            "base_quaternion_xyzw": np.asarray(base_quaternion, dtype=np.float64),
            "base_yaw": float(base_yaw),
            "eef": {
                arm: tuple(np.asarray(item, dtype=np.float64) for item in self.tools["get_current_eef_pose"](arm=arm))
                for arm in (0, 1)
            },
        }

    def locked(self, before: dict[str, Any], after: dict[str, Any], *, allow_base=False, allow_lift=False, allow_left=False, allow_right=False, allow_grippers=False) -> dict[str, float]:
        b = before["joints"]
        a = after["joints"]
        metrics = {
            "wheel_joint_max_delta": float(np.max(np.abs(a[:3] - b[:3]))),
            "base_position_delta_m": float(np.linalg.norm(after["base_position"][:2] - before["base_position"][:2])),
            "base_yaw_delta_rad": float(abs(np.arctan2(np.sin(after["base_yaw"] - before["base_yaw"]), np.cos(after["base_yaw"] - before["base_yaw"])))),
            "joint4_delta": float(abs(a[3] - b[3])),
            "left_arm_max_delta": float(np.max(np.abs(a[4:10] - b[4:10]))),
            "right_arm_max_delta": float(np.max(np.abs(a[10:16] - b[10:16]))),
            "gripper_max_delta": float(np.max(np.abs(a[16:20] - b[16:20]))),
        }
        if not allow_base:
            _assert(metrics["wheel_joint_max_delta"] <= self.LOCK_TOLERANCE, f"wheel joints moved unexpectedly: {metrics}")
            _assert(metrics["base_position_delta_m"] <= 0.01, f"base translated unexpectedly: {metrics}")
            _assert(metrics["base_yaw_delta_rad"] <= 0.01, f"base rotated unexpectedly: {metrics}")
        if not allow_lift:
            _assert(metrics["joint4_delta"] <= self.LOCK_TOLERANCE, f"joint4 moved unexpectedly: {metrics}")
        if not allow_left:
            _assert(metrics["left_arm_max_delta"] <= self.LOCK_TOLERANCE, f"left arm moved unexpectedly: {metrics}")
        if not allow_right:
            _assert(metrics["right_arm_max_delta"] <= self.LOCK_TOLERANCE, f"right arm moved unexpectedly: {metrics}")
        if not allow_grippers:
            _assert(metrics["gripper_max_delta"] <= self.LOCK_TOLERANCE, f"gripper moved unexpectedly: {metrics}")
        return metrics

    def _base_target_to_world(self, arm: int, translation: np.ndarray, rotation: Rotation | None = None):
        from robolab.core.motion.frames import base_pose_to_world, quaternion_wxyz_to_xyzw, quaternion_xyzw_to_wxyz

        position_base, quaternion_base_wxyz = self.session.runtime.get_tcp_pose_base(arm)
        base_position_world, base_quaternion_world_wxyz, _ = self.session.runtime.get_base_pose_world()
        quaternion_base_xyzw = quaternion_wxyz_to_xyzw(quaternion_base_wxyz)
        target_rotation = Rotation.from_quat(quaternion_base_xyzw) if rotation is None else rotation * Rotation.from_quat(quaternion_base_xyzw)
        position_world, quaternion_world_wxyz = base_pose_to_world(
            np.asarray(position_base) + np.asarray(translation),
            quaternion_xyzw_to_wxyz(target_rotation.as_quat()),
            base_position_world,
            base_quaternion_world_wxyz,
        )
        return np.asarray(position_world), quaternion_wxyz_to_xyzw(quaternion_world_wxyz)

    def require_component(self, component: str, minimum: int = 1) -> None:
        count = self.tracer.count(component)
        _assert(count >= minimum, f"required component {component!r} was called {count} times, expected >= {minimum}")

    def invalid_arm_evidence(
        self, tool_name: str, operation: Callable[[Any], Any]
    ) -> list[dict[str, str]]:
        return [
            _expect_exception(
                lambda arm=arm: operation(arm),
                ValueError,
                f"{tool_name}(arm={arm!r})",
            )
            for arm in (-1, 2, True)
        ]

    def run(self, tool_id: str, test: Callable[[], Any]) -> None:
        name = tool_id.removeprefix("lift2.").removesuffix("@1")
        print(f"\n[ACCEPTANCE] {tool_id}")
        self.reset()
        self.tracer.begin(name)
        before = self.state()
        record: dict[str, Any] = {
            "tool_id": tool_id,
            "public_signature": str(self.registry.definition(tool_id).signature),
            "source_audit": self.static["tools"][tool_id],
            "status": "running",
            "state_before": _jsonable(before),
        }
        try:
            evidence = test()
            after = self.state()
            record["dynamic_evidence"] = _jsonable(evidence)
            record["state_after"] = _jsonable(after)
            record["component_events"] = list(self.tracer.events)
            _assert(record["source_audit"]["status"] == "pass", "source audit failed")
            if tool_id in EXPECTED_DYNAMIC_CASE_COUNTS:
                actual_case_count = len(evidence.get("cases", []))
                expected_case_count = EXPECTED_DYNAMIC_CASE_COUNTS[tool_id]
                _assert(
                    actual_case_count == expected_case_count,
                    f"dynamic case coverage mismatch: {actual_case_count} != {expected_case_count}",
                )
            failed_cases = [
                case
                for case in evidence.get("cases", [])
                if isinstance(case, dict) and case.get("status") == "fail"
            ] if isinstance(evidence, dict) else []
            _assert(
                not failed_cases,
                f"{len(failed_cases)} acceptance case(s) failed: "
                + ", ".join(str(case.get("case")) for case in failed_cases),
            )
            record["status"] = "pass"
            print(f"[PASS] {tool_id}")
        except Exception as error:
            record["status"] = "fail"
            record["component_events"] = list(self.tracer.events)
            try:
                record["state_after_failure"] = _jsonable(self.state())
            except Exception as state_error:
                record["state_after_failure_error"] = {
                    "type": type(state_error).__name__,
                    "message": str(state_error),
                }
            record["exception"] = {
                "type": type(error).__name__,
                "message": str(error),
                "traceback": traceback.format_exc(),
            }
            print(f"[FAIL] {tool_id}: {type(error).__name__}: {error}")
        self.results.append(record)
        self.write_report()

    def collect_case(
        self,
        cases: list[dict[str, Any]],
        case: dict[str, Any],
        operation: Callable[[dict[str, Any]], None],
    ) -> None:
        try:
            operation(case)
            case["status"] = "pass"
        except Exception as error:
            case["status"] = "fail"
            case["exception"] = {
                "type": type(error).__name__,
                "message": str(error),
                "traceback": traceback.format_exc(),
            }
            try:
                case["state_after_failure"] = self.state()
            except Exception as state_error:
                case["state_after_failure_error"] = {
                    "type": type(state_error).__name__,
                    "message": str(state_error),
                }
        cases.append(case)

    def write_report(self) -> Path:
        total = len(TOOL_ORDER)
        completed = len(self.results)
        passed = sum(item["status"] == "pass" for item in self.results)
        report = {
            "report_version": 1,
            "acceptance_policy": "all registered Tools; no phases, selections, skips, or missing-evidence passes",
            "created_at": datetime.now().isoformat(),
            "settings": _jsonable(self.settings.__dict__),
            "source_audit": self.static,
            "manifest_path": str(self.session.manifest_path),
            "summary": {
                "registered": total,
                "completed": completed,
                "passed": passed,
                "failed": sum(item["status"] == "fail" for item in self.results),
                "unexecuted": total - completed,
                "overall_status": "pass" if completed == total and passed == total else "fail",
            },
            "results": self.results,
        }
        path = self.settings.output_dir / "all_tools_acceptance_report.json"
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        temporary.replace(path)
        return path

    def test_get_env_observation(self):
        rgb, depth = self.tools["get_env_observation"]()
        raw = self.session.runtime.get_camera_observation("head_camera")
        _assert(rgb.dtype == np.uint8 and rgb.ndim == 3 and rgb.shape[-1] == 3, f"invalid RGB: {rgb.shape} {rgb.dtype}")
        _assert(depth.dtype == np.float32 and depth.shape == rgb.shape[:2], f"invalid depth: {depth.shape} {depth.dtype}")
        _assert(np.array_equal(rgb, np.asarray(raw["images"]["rgb"])[..., :3].astype(np.uint8)), "RGB preprocessing differs from contract")
        _assert(not np.isposinf(depth).any(), "positive infinity was not clipped")
        return {"rgb": _jsonable(rgb), "depth": _jsonable(depth), "nan_pixels": int(np.isnan(depth).sum())}

    @staticmethod
    def _validate_sam(results, image_shape, *, require_box: bool):
        _assert(isinstance(results, list) and results, "SAM3 returned no detections")
        for result in results:
            _assert("mask" in result and "score" in result, f"invalid SAM3 result keys: {result.keys()}")
            mask = np.asarray(result["mask"])
            _assert(mask.shape == tuple(image_shape[:2]), f"SAM3 mask shape mismatch: {mask.shape}")
            _assert(np.isscalar(result["score"]) and np.isfinite(result["score"]), "invalid SAM3 score")
            if require_box:
                _assert(np.asarray(result.get("box")).shape == (4,), "SAM3 text result has no 4D box")
        return max(results, key=lambda item: float(item["score"]))

    def test_segment_sam3_text_prompt(self):
        rgb = self.tools["get_env_observation"]()[0]
        results = self.tools["segment_sam3_text_prompt"](rgb, self.settings.object_name)
        best = self._validate_sam(results, rgb.shape, require_box=True)
        self.require_component("sam3")
        _assert(float(best["score"]) > 0.1, f"{self.settings.object_name} detection confidence is too low")
        return {"detections": len(results), "best_score": float(best["score"]), "best_pixels": int(np.asarray(best["mask"]).sum())}

    def test_segment_sam3_point_prompt(self):
        rgb = self.tools["get_env_observation"]()[0]
        text = self.tools["segment_sam3_text_prompt"](rgb, self.settings.object_name)
        best = self._validate_sam(text, rgb.shape, require_box=True)
        rows, cols = np.nonzero(np.asarray(best["mask"]).astype(bool))
        _assert(len(rows) > 0, "text mask is empty")
        point = (float(np.median(cols)), float(np.median(rows)))
        before = self.tracer.count("sam3")
        results = self.tools["segment_sam3_point_prompt"](rgb, point)
        self._validate_sam(results, rgb.shape, require_box=False)
        _assert(self.tracer.count("sam3") == before + 1, "point-prompt SAM3 endpoint was not called exactly once")
        return {"input_point_xy": point, "detections": len(results)}

    def test_point_prompt_molmo(self):
        rgb = self.tools["get_env_observation"]()[0]
        result = self.tools["point_prompt_molmo"](rgb, self.settings.object_name)
        self.require_component("molmo")
        _assert(set(result) == {self.settings.object_name}, f"Molmo output keys differ: {result}")
        point = result[self.settings.object_name]
        _assert(isinstance(point, tuple) and len(point) == 2, f"invalid Molmo point: {point}")
        _assert(None not in point, f"Molmo did not produce a usable point: {point}")
        _assert(0 <= point[0] < rgb.shape[1] and 0 <= point[1] < rgb.shape[0], f"Molmo point outside image: {point}")
        return {"point_xy": point, "image_shape": list(rgb.shape)}

    def test_get_navigation_pose(self):
        table = np.array([[-0.5, -0.3, 0.8], [0.5, -0.3, 0.8], [0.5, 0.3, 0.8], [-0.5, 0.3, 0.8]])
        obj = np.array([[0.10, 0.02, 0.9], [0.12, 0.00, 0.91], [0.11, 0.01, 0.9]])
        value = self.tools["get_navigation_pose"](table, obj)
        _assert(isinstance(value, tuple) and len(value) == 3 and np.all(np.isfinite(value)), f"invalid navigation pose: {value}")
        _assert(
            abs(value[0] - 0.11) <= 0.02
            and abs(value[1]) > 0.60
            and abs(abs(value[1]) - 0.60) > 0.02,
            f"footprint-aware nearest-edge geometry is wrong: {value}",
        )
        return {"input_table": table, "input_object": obj, "output_xyyaw": value}

    def test_measure_surface_clearance(self):
        position, _, _ = self.tools["get_robot_position"]()
        x, y = float(position[0]), float(position[1])
        surface = np.array(
            [
                [x + 0.50, y - 0.50, 0.8],
                [x + 1.00, y - 0.50, 0.8],
                [x + 1.00, y + 0.50, 0.8],
                [x + 0.50, y + 0.50, 0.8],
            ]
        )
        value = self.tools["measure_surface_clearance"](surface)
        _assert(value.get("success") is True, f"clearance measurement failed: {value}")
        _assert(np.isfinite(value["body_clearance_m"]), "clearance is not finite")
        _assert(value["arms_and_grippers_excluded"] is True, "wrong footprint model")
        return value

    def test_get_sam3_mask(self):
        value = self.tools["get_sam3_mask"](self.settings.object_name)
        self.require_component("sam3")
        _assert(isinstance(value, np.integer), f"mask count must be numpy integer, got {type(value)}")
        _assert(int(value) > 0, "best SAM3 mask is empty")
        return {"mask_pixels": int(value)}

    def test_get_object_pose(self):
        value = self.tools["get_object_pose"](self.settings.object_name, True)
        self.require_component("sam3")
        _assert(isinstance(value, tuple) and len(value) == 5 and value[0] is not None, f"object pose failed: {value}")
        position, quaternion_wxyz, extent, points, obb = value
        _assert(np.asarray(position).shape == (3,) and np.all(np.isfinite(position)), "invalid object position")
        _assert(_quat_ok(quaternion_wxyz), "object quaternion must be normalized WXYZ")
        _assert(np.asarray(extent).shape == (3,) and np.all(np.asarray(extent) > 0), "invalid OBB extent")
        _assert(np.asarray(points).ndim == 2 and np.asarray(points).shape[1] == 3 and len(points) >= 4, "invalid object point cloud")
        _assert(np.linalg.norm(np.asarray(position) - np.asarray(obb.center)) <= 1e-6, "returned position differs from OBB center")
        return {"position": position, "quaternion_wxyz": quaternion_wxyz, "extent": extent, "point_count": len(points)}

    def test_sample_grasp_pose(self):
        pregrasps, grasps = self.tools["sample_grasp_pose"](self.settings.object_name)
        self.require_component("sam3")
        self.require_component("contact_graspnet")
        _assert(isinstance(pregrasps, list) and isinstance(grasps, list), "grasp candidates are not paired lists")
        _assert(
            len(pregrasps) == len(grasps) >= 6,
            "model output must contain at least one GraspNet and five geometric paired candidates",
        )
        for pregrasp, grasp in zip(pregrasps, grasps, strict=True):
            _assert(_pose_ok(pregrasp) and _pose_ok(grasp), "invalid grasp pose structure")
            _assert(np.linalg.norm(np.asarray(pregrasp[0]) - np.asarray(grasp[0])) >= 0.05, "pregrasp has no approach clearance")
        event = next(item for item in self.tracer.events if item["component"] == "contact_graspnet")
        _assert(event["status"] == "returned", "Contact-GraspNet did not return")
        return {"candidate_count": len(grasps), "pregrasps": pregrasps, "grasps": grasps}

    def test_get_current_joint_positions(self):
        value = self.tools["get_current_joint_positions"]()
        runtime = self.session.runtime.get_joint_positions()
        _assert(isinstance(value, np.ndarray) and value.shape == (20,) and value.dtype == np.float64, f"invalid joint output: {value.shape} {value.dtype}")
        _assert(np.all(np.isfinite(value)) and np.array_equal(value, np.asarray(runtime, dtype=np.float64)), "Tool joint state differs from runtime")
        return {"joint_positions": value}

    def test_get_current_eef_pose(self):
        cases = []
        from robolab.core.motion.frames import quaternion_wxyz_to_xyzw
        for arm in (0, 1):
            value = self.tools["get_current_eef_pose"](arm=arm)
            raw_position, raw_quaternion = self.session.runtime.get_tcp_pose_world(arm)
            _assert(_pose_ok(value), f"invalid EEF pose for arm {arm}: {value}")
            _assert(np.allclose(value[0], raw_position) and np.allclose(value[1], quaternion_wxyz_to_xyzw(raw_quaternion)), "EEF world pose conversion mismatch")
            cases.append({"arm": arm, "position": value[0], "quaternion_xyzw": value[1]})
        invalid = self.invalid_arm_evidence(
            "get_current_eef_pose",
            lambda arm: self.tools["get_current_eef_pose"](arm=arm),
        )
        return {"cases": cases, "invalid_inputs": invalid}

    def test_get_robot_relative_eef_pose(self):
        cases = []
        from robolab.core.motion.frames import base_pose_to_world, quaternion_wxyz_to_xyzw, quaternion_xyzw_to_wxyz
        base_position, base_quaternion, _ = self.session.runtime.get_base_pose_world()
        for arm in (0, 1):
            relative = self.tools["get_robot_relative_eef_pose"](arm=arm)
            world = self.tools["get_current_eef_pose"](arm=arm)
            _assert(_pose_ok(relative), f"invalid relative EEF pose for arm {arm}")
            reconstructed_position, reconstructed_quaternion = base_pose_to_world(relative[0], quaternion_xyzw_to_wxyz(relative[1]), base_position, base_quaternion)
            position_error = float(np.linalg.norm(np.asarray(reconstructed_position) - np.asarray(world[0])))
            orientation_error = _orientation_error_degrees(quaternion_wxyz_to_xyzw(reconstructed_quaternion), world[1])
            _assert(position_error <= 1e-5 and orientation_error <= 1e-3, f"base/world pose mismatch: {position_error}, {orientation_error}")
            cases.append({"arm": arm, "position_error_m": position_error, "orientation_error_degrees": orientation_error})
        invalid = self.invalid_arm_evidence(
            "get_robot_relative_eef_pose",
            lambda arm: self.tools["get_robot_relative_eef_pose"](arm=arm),
        )
        return {"cases": cases, "invalid_inputs": invalid}

    def test_solve_ik(self):
        cases = []
        for arm in (0, 1):
            def operation(case, arm=arm):
                self.reset()
                current = np.asarray(self.tools["get_current_joint_positions"]())
                target_position, target_xyzw = self._base_target_to_world(
                    arm, np.array([0.03, 0.0, 0.03])
                )
                target = self.tools["solve_ik"](
                    target_position,
                    target_xyzw[[3, 0, 1, 2]],
                    arm=arm,
                    offset_translation=np.zeros(3),
                )
                case.update(
                    {
                        "target_joint_positions": target,
                        "target_position_world": target_position,
                        "target_quaternion_xyzw": target_xyzw,
                    }
                )
                _assert(isinstance(target, np.ndarray) and target.shape == (20,) and np.all(np.isfinite(target)), "IK output is not a finite 20D target")
                preserved = np.r_[0:4, 10:20] if arm == 0 else np.r_[0:10, 16:20]
                _assert(np.max(np.abs(target[preserved] - current[preserved])) <= 1e-6, "IK modified joints outside the selected arm")
                moved = bool(self.tools["move_to_joint_positions"](target, max_steps=300, settle_steps=5))
                actual_position, actual_quaternion = self.tools["get_current_eef_pose"](arm=arm)
                position_error = float(np.linalg.norm(actual_position - target_position))
                orientation_error = _orientation_error_degrees(actual_quaternion, target_xyzw)
                case.update(
                    {
                        "move_returned": moved,
                        "actual_position_world": actual_position,
                        "actual_quaternion_xyzw": actual_quaternion,
                        "position_error_m": position_error,
                        "orientation_error_degrees": orientation_error,
                    }
                )
                _assert(moved and position_error <= self.POSITION_TOLERANCE and orientation_error <= self.ORIENTATION_TOLERANCE_DEG, f"IK solution did not realize target: {position_error}, {orientation_error}")

            self.collect_case(cases, {"case": f"arm_{arm}", "arm": arm}, operation)
        _assert(self.tracer.count("lift2_runtime", "solve_lift2_ik_world") >= 2, "runtime IK component was not called for both arms")
        position, quaternion_xyzw = self.tools["get_current_eef_pose"](arm=0)
        quaternion_wxyz = np.asarray(quaternion_xyzw)[[3, 0, 1, 2]]
        invalid = self.invalid_arm_evidence(
            "solve_ik",
            lambda arm: self.tools["solve_ik"](
                position, quaternion_wxyz, arm=arm
            ),
        )
        invalid.extend(
            (
                _expect_exception(
                    lambda: self.tools["solve_ik"](
                        np.zeros(2), quaternion_wxyz, arm=0
                    ),
                    ValueError,
                    "solve_ik(position_shape=(2,))",
                ),
                _expect_exception(
                    lambda: self.tools["solve_ik"](
                        position, np.zeros(3), arm=0
                    ),
                    ValueError,
                    "solve_ik(quaternion_shape=(3,))",
                ),
            )
        )
        return {"cases": cases, "invalid_inputs": invalid}

    def test_move_to_joint_positions(self):
        cases = []
        for arm, joint_slice in ((0, range(4, 10)), (1, range(10, 16))):
            for joint_index in joint_slice:
                for direction in (-1.0, 1.0):
                    def operation(case, arm=arm, joint_index=joint_index, direction=direction):
                        self.reset()
                        reference = np.asarray(self.tools["get_current_joint_positions"]()).copy()
                        limits = np.asarray(self.backend.env.scene["robot"].data.soft_joint_pos_limits[0].detach().cpu().numpy())
                        robot_names = self.backend.env.scene["robot"].joint_names
                        from robolab.core.motion.lift2_model import FULL_JOINT_NAMES
                        ordered = np.asarray([limits[robot_names.index(name)] for name in FULL_JOINT_NAMES])
                        target = reference.copy()
                        target[joint_index] = np.clip(reference[joint_index] + direction * self.settings.joint_delta, ordered[joint_index, 0] + 0.02, ordered[joint_index, 1] - 0.02)
                        before = self.state()
                        moved = bool(self.tools["move_to_joint_positions"](target, max_steps=300, settle_steps=5))
                        after = self.state()
                        error = float(abs(after["joints"][joint_index] - target[joint_index]))
                        case.update(
                            {
                                "target": target[joint_index],
                                "actual": after["joints"][joint_index],
                                "error": error,
                                "move_returned": moved,
                            }
                        )
                        _assert(moved and error <= self.JOINT_TOLERANCE, f"joint {joint_index} failed: error={error}")
                        case["locks"] = self.locked(before, after, allow_left=arm == 0, allow_right=arm == 1)

                    label = f"arm_{arm}_joint_{joint_index}_{'positive' if direction > 0 else 'negative'}"
                    self.collect_case(
                        cases,
                        {
                            "case": label,
                            "arm": arm,
                            "joint_index": joint_index,
                            "direction": direction,
                        },
                        operation,
                    )
        reference = np.asarray(self.tools["get_current_joint_positions"]()).copy()
        wheel_target = reference.copy()
        wheel_target[0] += 0.1
        lift_target = reference.copy()
        lift_target[3] += 0.1
        invalid = [
            _expect_exception(
                lambda: self.tools["move_to_joint_positions"](np.zeros(19)),
                ValueError,
                "move_to_joint_positions(shape=(19,))",
            ),
            _expect_exception(
                lambda: self.tools["move_to_joint_positions"](wheel_target),
                ValueError,
                "move_to_joint_positions(wheel_target_changed)",
            ),
            _expect_exception(
                lambda: self.tools["move_to_joint_positions"](lift_target),
                ValueError,
                "move_to_joint_positions(joint4_target_changed)",
            ),
            _expect_exception(
                lambda: self.tools["move_to_joint_positions"](
                    reference, max_steps=0
                ),
                ValueError,
                "move_to_joint_positions(max_steps=0)",
            ),
            _expect_exception(
                lambda: self.tools["move_to_joint_positions"](
                    reference, settle_steps=0
                ),
                ValueError,
                "move_to_joint_positions(settle_steps=0)",
            ),
        ]
        return {"cases": cases, "invalid_inputs": invalid}

    def test_goto_home_joint_position(self):
        """Move one arm away from reset, return it home, and save a dedicated video."""
        self.reset()
        arm = 0
        reference = np.asarray(self.tools["get_current_joint_positions"]()).copy()
        limits = np.asarray(self.backend.env.scene["robot"].data.soft_joint_pos_limits[0].detach().cpu().numpy())
        from robolab.core.motion.lift2_model import FULL_JOINT_NAMES
        robot_names = self.backend.env.scene["robot"].joint_names
        ordered = np.asarray([limits[robot_names.index(name)] for name in FULL_JOINT_NAMES])
        target = reference.copy()
        joint_index = 4
        target[joint_index] = np.clip(reference[joint_index] + 0.7, ordered[joint_index, 0] + 0.02, ordered[joint_index, 1] - 0.02)
        moved = bool(self.tools["move_to_joint_positions"](target, max_steps=360, settle_steps=10))
        displaced = self.state()
        home = bool(self.tools["goto_home_joint_position"](arm=arm, max_steps=360, settle_steps=10))
        self.backend._settle_robot(steps=30)
        after = self.state()
        home_target = np.asarray(self.backend.get_home_arm_joint_positions(arm))
        home_error = float(np.max(np.abs(after["joints"][4:10] - home_target)))
        _assert(moved and abs(displaced["joints"][joint_index] - reference[joint_index]) > 0.1, "arm was not visibly displaced before home")
        _assert(home and home_error <= self.JOINT_TOLERANCE, f"home mismatch: {home_error}")
        self.tools["write_video"]("acceptance_goto_home_joint_position")
        video = self.settings.output_dir / "video_acceptance_goto_home_joint_position.mp4"
        _assert(video.is_file() and video.stat().st_size > 1024, "missing goto-home video")
        first = next(iio.imiter(video), None)
        _assert(first is not None and np.asarray(first).std() > 1.0, "goto-home video is blank")
        return {
            "cases": [{
                "case": "left_arm_displace_then_home",
                "arm": arm,
                "joint_index": joint_index,
                "displaced_joint": float(displaced["joints"][joint_index]),
                "home_error": home_error,
                "video": str(video),
            }],
            "video": str(video),
        }

    def test_move_hand(self):
        translations = (
            ("forward_x", np.array([1.0, 0.0, 0.0])),
            ("backward_x", np.array([-1.0, 0.0, 0.0])),
            ("left_y", np.array([0.0, 1.0, 0.0])),
            ("right_y", np.array([0.0, -1.0, 0.0])),
            ("up_z", np.array([0.0, 0.0, 1.0])),
            ("down_z", np.array([0.0, 0.0, -1.0])),
        )
        rotations = (
            ("roll_x", Rotation.from_rotvec([np.deg2rad(self.settings.orientation_delta_degrees), 0.0, 0.0])),
            ("pitch_y", Rotation.from_rotvec([0.0, np.deg2rad(self.settings.orientation_delta_degrees), 0.0])),
            ("yaw_z", Rotation.from_rotvec([0.0, 0.0, np.deg2rad(self.settings.orientation_delta_degrees)])),
        )
        cases = []

        # The simulator reset pose is a kinematic boundary for backward and
        # downward moves while joint4 is correctly held fixed. Exercise all
        # Cartesian freedoms from a CuRobo-reached working pose instead.
        workspace_offset = np.array([0.05, 0.0, 0.05])

        def run_pose_case(
            arm: int,
            label: str,
            translation: np.ndarray,
            rotation: Rotation | None,
        ) -> None:
            def operation(case):
                self.reset()
                before = self.state()
                workspace_position, workspace_quaternion = self._base_target_to_world(
                    arm, workspace_offset, None
                )
                workspace_moved = bool(
                    self.tools["move_hand"](
                        (workspace_position, workspace_quaternion), arm=arm
                    )
                )
                workspace_actual_position, workspace_actual_quaternion = self.tools[
                    "get_current_eef_pose"
                ](arm=arm)
                workspace_position_error = float(
                    np.linalg.norm(workspace_actual_position - workspace_position)
                )
                workspace_orientation_error = _orientation_error_degrees(
                    workspace_actual_quaternion, workspace_quaternion
                )
                _assert(
                    workspace_moved
                    and workspace_position_error <= self.POSITION_TOLERANCE
                    and workspace_orientation_error <= self.ORIENTATION_TOLERANCE_DEG,
                    "CuRobo could not reach the move_hand workspace center: "
                    f"{workspace_position_error}, {workspace_orientation_error}",
                )
                target_position, target_quaternion = self._base_target_to_world(
                    arm, translation, rotation
                )
                case.update(
                    {
                        "workspace_center_position_world": workspace_position,
                        "workspace_center_quaternion_xyzw": workspace_quaternion,
                        "workspace_center_move_returned": workspace_moved,
                        "workspace_center_position_error_m": workspace_position_error,
                        "workspace_center_orientation_error_degrees": workspace_orientation_error,
                        "target_position_world": target_position,
                        "target_quaternion_xyzw": target_quaternion,
                    }
                )
                start_events = len(self.tracer.events)
                moved = bool(
                    self.tools["move_hand"](
                        (target_position, target_quaternion), arm=arm
                    )
                )
                actual_position, actual_quaternion = self.tools[
                    "get_current_eef_pose"
                ](arm=arm)
                after = self.state()
                position_error = float(
                    np.linalg.norm(actual_position - target_position)
                )
                orientation_error = _orientation_error_degrees(
                    actual_quaternion, target_quaternion
                )
                events = self.tracer.events[start_events:]
                case.update(
                    {
                        "move_returned": moved,
                        "actual_position_world": actual_position,
                        "actual_quaternion_xyzw": actual_quaternion,
                        "position_error_m": position_error,
                        "orientation_error_degrees": orientation_error,
                        "planner_diagnostics": getattr(
                            self.session.motion_planner,
                            "last_plan_diagnostics",
                            None,
                        ),
                    }
                )
                _assert(
                    any(item["component"] == "curobo" for item in events),
                    "CuRobo was not called",
                )
                _assert(
                    any(
                        item["component"] == "trajectory_executor"
                        for item in events
                    ),
                    "CuRobo trajectory was not executed",
                )
                _assert(
                    moved
                    and position_error <= self.POSITION_TOLERANCE
                    and orientation_error <= self.ORIENTATION_TOLERANCE_DEG,
                    f"move_hand {arm}/{label} mismatch: {position_error}, {orientation_error}",
                )
                case["locks"] = self.locked(
                    before,
                    after,
                    allow_left=arm == 0,
                    allow_right=arm == 1,
                )

            self.collect_case(
                cases,
                {"case": f"arm_{arm}_{label}", "arm": arm, "label": label},
                operation,
            )

        for arm in (0, 1):
            for label, axis in translations:
                run_pose_case(
                    arm,
                    label,
                    axis * self.settings.cartesian_delta,
                    None,
                )
            for label, rotation in rotations:
                run_pose_case(arm, label, np.zeros(3), rotation)

        # These are deliberately retained as negative cases. From the reset
        # pose their requested fixed-orientation targets are outside the arm
        # workspace with joint4 locked; returning False is the safe contract.
        for arm, label, axis in (
            (0, "reset_boundary_backward_x", np.array([-1.0, 0.0, 0.0])),
            (0, "reset_boundary_down_z", np.array([0.0, 0.0, -1.0])),
            (1, "reset_boundary_down_z", np.array([0.0, 0.0, -1.0])),
        ):
            def operation(case, arm=arm, label=label, axis=axis):
                self.reset()
                before = self.state()
                target_position, target_quaternion = self._base_target_to_world(
                    arm, axis * self.settings.cartesian_delta, None
                )
                start_events = len(self.tracer.events)
                moved = bool(
                    self.tools["move_hand"](
                        (target_position, target_quaternion), arm=arm
                    )
                )
                events = self.tracer.events[start_events:]
                case.update(
                    {
                        "target_position_world": target_position,
                        "target_quaternion_xyzw": target_quaternion,
                        "move_returned": moved,
                        "planner_diagnostics": getattr(
                            self.session.motion_planner,
                            "last_plan_diagnostics",
                            None,
                        ),
                    }
                )
                _assert(
                    any(item["component"] == "curobo" for item in events),
                    "CuRobo was not called for reset-boundary rejection",
                )
                _assert(not moved, f"{arm}/{label} was expected to be unreachable")
                case["locks"] = self.locked(before, self.state())

            self.collect_case(
                cases,
                {"case": f"arm_{arm}_{label}", "arm": arm, "label": label},
                operation,
            )
        position, quaternion = self.tools["get_current_eef_pose"](arm=0)
        invalid = self.invalid_arm_evidence(
            "move_hand",
            lambda arm: self.tools["move_hand"](
                (position, quaternion), arm=arm
            ),
        )
        return {"cases": cases, "invalid_inputs": invalid, "planner_calls": self.tracer.count("curobo"), "trajectory_executions": self.tracer.count("trajectory_executor")}

    def test_lift_arm(self):
        cases = []
        for arm in (0, 1):
            def operation(case, arm=arm):
                self.reset()
                before = self.state()
                before_position_base, before_quaternion_base = self.tools[
                    "get_robot_relative_eef_pose"
                ](arm=arm)
                target_position_world, target_quaternion_world = (
                    self._base_target_to_world(
                        arm,
                        np.array([0.0, 0.0, 0.10]),
                    )
                )
                start_events = len(self.tracer.events)
                value = self.tools["lift_arm"](arm=arm)
                events = self.tracer.events[start_events:]
                after = self.state()
                after_position_base, after_quaternion_base = self.tools[
                    "get_robot_relative_eef_pose"
                ](arm=arm)
                actual_position_world, actual_quaternion_world = after["eef"][arm]
                expected_position_base = np.asarray(before_position_base) + np.array(
                    [0.0, 0.0, 0.10]
                )
                base_position_error = float(
                    np.linalg.norm(after_position_base - expected_position_base)
                )
                world_position_error = float(
                    np.linalg.norm(actual_position_world - target_position_world)
                )
                base_orientation_error = _orientation_error_degrees(
                    after_quaternion_base,
                    before_quaternion_base,
                )
                world_orientation_error = _orientation_error_degrees(
                    actual_quaternion_world,
                    target_quaternion_world,
                )
                case.update(
                    {
                        "return_value": value,
                        "before_position_base": before_position_base,
                        "expected_position_base": expected_position_base,
                        "actual_position_base": after_position_base,
                        "target_position_world": target_position_world,
                        "actual_position_world": actual_position_world,
                        "base_position_error_m": base_position_error,
                        "world_position_error_m": world_position_error,
                        "base_orientation_error_degrees": base_orientation_error,
                        "world_orientation_error_degrees": world_orientation_error,
                        "planner_diagnostics": getattr(
                            self.session.motion_planner,
                            "last_plan_diagnostics",
                            None,
                        ),
                    }
                )
                _assert(type(value) is bool, "lift_arm must return bool")
                _assert(
                    any(item["component"] == "curobo" for item in events),
                    "CuRobo was not called for lift_arm",
                )
                _assert(
                    any(
                        item["component"] == "trajectory_executor"
                        for item in events
                    ),
                    "CuRobo trajectory was not executed for lift_arm",
                )
                _assert(
                    base_position_error <= self.POSITION_TOLERANCE
                    and world_position_error <= self.POSITION_TOLERANCE
                    and base_orientation_error <= self.ORIENTATION_TOLERANCE_DEG
                    and world_orientation_error <= self.ORIENTATION_TOLERANCE_DEG,
                    "lift_arm "
                    f"{arm} Cartesian mismatch: base={base_position_error}, "
                    f"world={world_position_error}, "
                    f"base_orientation={base_orientation_error}, "
                    f"world_orientation={world_orientation_error}",
                )
                case["locks"] = self.locked(
                    before,
                    after,
                    allow_left=arm == 0,
                    allow_right=arm == 1,
                )

            self.collect_case(
                cases, {"case": f"arm_{arm}", "arm": arm}, operation
            )
        invalid = self.invalid_arm_evidence(
            "lift_arm", lambda arm: self.tools["lift_arm"](arm=arm)
        )
        return {
            "cases": cases,
            "invalid_inputs": invalid,
            "planner_calls": self.tracer.count("curobo"),
            "trajectory_executions": self.tracer.count("trajectory_executor"),
        }

    def test_open_gripper(self):
        cases = []
        for arm, joint_slice in ((0, slice(16, 18)), (1, slice(18, 20))):
            def operation(case, arm=arm, joint_slice=joint_slice):
                self.reset()
                self.tools["close_gripper"](arm=arm)
                before = self.state()
                value = self.tools["open_gripper"](arm=arm)
                after = self.state()
                case.update(
                    {
                        "return_value": value,
                        "positions": after["joints"][joint_slice],
                    }
                )
                _assert(value is None and np.all(after["joints"][joint_slice] >= 0.038), f"gripper {arm} did not open")
                case["locks"] = self.locked(before, after, allow_grippers=True)

            self.collect_case(
                cases, {"case": f"arm_{arm}", "arm": arm}, operation
            )
        invalid = self.invalid_arm_evidence(
            "open_gripper", lambda arm: self.tools["open_gripper"](arm=arm)
        )
        return {"cases": cases, "invalid_inputs": invalid}

    def test_close_gripper(self):
        cases = []
        for arm, joint_slice in ((0, slice(16, 18)), (1, slice(18, 20))):
            def operation(case, arm=arm, joint_slice=joint_slice):
                self.reset()
                self.tools["open_gripper"](arm=arm)
                before = self.state()
                value = self.tools["close_gripper"](arm=arm)
                after = self.state()
                case.update(
                    {
                        "return_value": value,
                        "positions": after["joints"][joint_slice],
                    }
                )
                _assert(value is None and np.all(after["joints"][joint_slice] <= 0.003), f"empty gripper {arm} did not close")
                case["locks"] = self.locked(before, after, allow_grippers=True)

            self.collect_case(
                cases, {"case": f"arm_{arm}", "arm": arm}, operation
            )
        invalid = self.invalid_arm_evidence(
            "close_gripper", lambda arm: self.tools["close_gripper"](arm=arm)
        )
        return {"cases": cases, "invalid_inputs": invalid}

    def test_check_object_in_hand(self):
        cases = []
        for arm in (0, 1):
            def operation(case, arm=arm):
                self.tools["open_gripper"](arm=arm)
                value = self.tools["check_object_in_hand"](arm=arm)
                case["open_gripper_result"] = value
                _assert(type(value) is bool and value is False, f"open gripper {arm} falsely owns an object")

            self.collect_case(
                cases, {"case": f"arm_{arm}", "arm": arm}, operation
            )
        _assert(self.tracer.count("lift2_runtime", "check_object_in_hand") >= 2, "runtime held-object state was not queried for both arms")
        invalid = self.invalid_arm_evidence(
            "check_object_in_hand",
            lambda arm: self.tools["check_object_in_hand"](arm=arm),
        )
        return {"cases": cases, "invalid_inputs": invalid}

    def test_get_robot_position(self):
        value = self.tools["get_robot_position"]()
        raw_position, raw_wxyz, raw_yaw = self.session.runtime.get_base_pose_world()
        _assert(isinstance(value, tuple) and len(value) == 3, "base pose must be a three-tuple")
        _assert(np.asarray(value[0]).shape == (3,) and _quat_ok(value[1]) and np.asarray(value[2]).shape == (), "invalid base pose shapes")
        _assert(np.allclose(value[0], raw_position) and np.allclose(value[1], np.asarray(raw_wxyz)[[1, 2, 3, 0]]) and np.allclose(value[2], raw_yaw), "base pose differs from runtime or quaternion is not XYZW")
        return {"position": value[0], "quaternion_xyzw": value[1], "yaw": value[2]}

    def test_get_room_context(self):
        value = self.tools["get_room_context"]()
        _assert(value.get("success") is True, f"room context failed: {value}")
        _assert(value.get("current_room") in {"kitchen", "living_room", "dining_room", "bedroom"}, f"invalid room context: {value}")
        _assert(Path(value["map_image"]).is_file(), "room context did not save its map")
        return value

    def test_get_room_navigation_route(self):
        context = self.tools["get_room_context"]()
        destination = f"{context['current_room']}.transfer"
        value = self.tools["get_room_navigation_route"](destination)
        _assert(value.get("success") is True, f"room route failed: {value}")
        _assert(Path(value["route_image"]).is_file(), "room route did not save its map")
        _assert(len(value.get("waypoints_world_xyyaw", ())) >= 1, "room route has no waypoints")
        return value

    def test_navigate_to_pose(self):
        before = self.state()
        target = (
            before["base_position"][0] + 0.15,
            before["base_position"][1],
            before["base_yaw"],
        )
        self.tracer.events.clear()
        success = self.tools["navigate_to_pose"](target)
        after = self.state()
        self.require_component("lift2_runtime")
        _assert(success is True, "navigation fallback did not reach its target")
        _assert(self.tracer.count("lift2_runtime", "navigate_to_pose") >= 1, "navigation component was not called")
        _assert(np.linalg.norm(after["base_position"][:2] - np.asarray(target[:2])) <= 0.05, "base did not reach navigation target")
        locks = self.locked(before, after, allow_base=True)
        return {"target": target, "final_position": after["base_position"], "navigation_calls": self.tracer.count("lift2_runtime", "navigate_to_pose"), "locks": locks}

    def test_navigate_relative(self):
        before = self.state()
        result = self.tools["navigate_relative"](0.10, 0.0, 0.0)
        after = self.state()
        _assert(result.get("success") is True, f"relative navigation failed: {result}")
        _assert(result.get("fallback_candidates_used") is False, "relative navigation used fallback")
        _assert(np.linalg.norm(after["base_position"][:2] - before["base_position"][:2]) >= 0.06, "relative navigation produced no meaningful motion")
        return {"result": result, "locks": self.locked(before, after, allow_base=True)}

    def test_find_object_base_rotate(self):
        before = self.state()
        setup_yaw = before["base_yaw"] + np.pi
        setup_success = self.backend.navigate_to_pose((before["base_position"][0], before["base_position"][1], setup_yaw), max_steps=600)
        _assert(setup_success, "could not establish an away-facing navigation setup")
        setup = self.state()
        self.tracer.events.clear()
        found = bool(self.tools["find_object_base_rotate"](self.settings.object_name))
        after = self.state()
        self.require_component("sam3")
        _assert(self.tracer.count("lift2_runtime", "navigate_to_pose") >= 1, "navigation component was not called")
        _assert(found, f"SAM3 never found {self.settings.object_name} while rotating")
        locks = self.locked(setup, after, allow_base=True)
        _assert(locks["base_yaw_delta_rad"] > 0.05 or self.tracer.count("lift2_runtime", "navigate_to_pose") == 1, "base command produced no measurable rotation")
        return {"setup_yaw": setup_yaw, "final_yaw": after["base_yaw"], "found": found, "navigation_calls": self.tracer.count("lift2_runtime", "navigate_to_pose"), "sam3_calls": self.tracer.count("sam3"), "locks": locks}

    def test_save_current_observation(self):
        name = "acceptance_observation"
        value = self.tools["save_current_observation"](name)
        _assert(value is None, "save_current_observation must return None")
        paths = [self.settings.output_dir / "observations" / f"{name}_rgb.png", self.settings.output_dir / "observations" / f"{name}_external_rgb.png"]
        for path in paths:
            _assert(path.is_file() and path.stat().st_size > 0, f"missing observation artifact: {path}")
            image = iio.imread(path)
            _assert(image.ndim == 3 and image.shape[-1] in (3, 4) and image.size > 0, f"invalid saved image: {path}")
        self.require_component("lift2_runtime")
        unsafe_name = "../acceptance unsafe/name"
        self.tools["save_current_observation"](unsafe_name)
        sanitized = "acceptance_unsafe_name"
        sanitized_paths = [
            self.settings.output_dir / "observations" / f"{sanitized}_rgb.png",
            self.settings.output_dir / "observations" / f"{sanitized}_external_rgb.png",
        ]
        _assert(
            all(path.is_file() and path.stat().st_size > 0 for path in sanitized_paths),
            "unsafe observation name was not safely constrained",
        )
        return {
            "artifacts": [str(path) for path in paths],
            "lift2_filename_sanitization": {
                "input": unsafe_name,
                "sanitized_name": sanitized,
                "artifacts": [str(path) for path in sanitized_paths],
            },
        }

    def test_write_video(self):
        self.backend._settle_robot(steps=45)
        name = "acceptance_video"
        value = self.tools["write_video"](name)
        _assert(value is None, "write_video must return None")
        paths = [self.settings.output_dir / f"video_{name}{suffix}.mp4" for suffix in ("", "_ego", "_left_wrist", "_right_wrist")]
        metadata = []
        for path in paths:
            _assert(path.is_file() and path.stat().st_size > 1024, f"missing or empty video: {path}")
            frames = iio.imiter(path)
            first = next(frames, None)
            _assert(first is not None and np.asarray(first).ndim == 3 and np.asarray(first).std() > 1.0, f"video is blank: {path}")
            metadata.append({"path": str(path), "size_bytes": path.stat().st_size, "first_frame_shape": list(np.asarray(first).shape), "first_frame_std": float(np.asarray(first).std())})
        self.require_component("lift2_runtime")
        return {"videos": metadata}

    def test_move_lift(self):
        robot = self.backend.env.scene["robot"]
        joint_index = robot.joint_names.index("joint4")
        limits = np.asarray(robot.data.soft_joint_pos_limits[0, joint_index].detach().cpu().numpy())
        cases = []

        def operation(case):
            before = self.state()
            down = max(float(limits[0] + 0.01), float(before["joints"][3] - self.settings.lift_delta))
            moved_down = bool(self.tools["move_lift"](down, max_steps=360))
            middle = self.state()
            moved_up = bool(self.tools["move_lift"](float(before["joints"][3]), max_steps=360))
            after = self.state()
            down_error = float(abs(middle["joints"][3] - down))
            up_error = float(abs(after["joints"][3] - before["joints"][3]))
            case.update(
                {
                    "down_target": down,
                    "down_actual": middle["joints"][3],
                    "down_returned": moved_down,
                    "restored": after["joints"][3],
                    "restore_returned": moved_up,
                    "down_error": down_error,
                    "restore_error": up_error,
                }
            )
            _assert(moved_down and moved_up and down_error <= self.JOINT_TOLERANCE and up_error <= self.JOINT_TOLERANCE, f"move_lift mismatch: {down_error}, {up_error}")
            case["locks"] = self.locked(before, after, allow_lift=True)

        self.collect_case(cases, {"case": "down_then_restore"}, operation)
        current_lift = float(self.state()["joints"][3])
        invalid = [
            _expect_exception(
                lambda: self.tools["move_lift"](np.nan),
                ValueError,
                "move_lift(target_position=nan)",
            ),
            _expect_exception(
                lambda: self.tools["move_lift"](
                    current_lift, max_steps=0
                ),
                ValueError,
                "move_lift(max_steps=0)",
            ),
            _expect_exception(
                lambda: self.tools["move_lift"](float(limits[1] + 0.1)),
                ValueError,
                "move_lift(target_above_limit)",
            ),
        ]
        return {"cases": cases, "invalid_inputs": invalid}

    def test_grasp_object(self):
        invalid = {
            "missing_pregrasp": self.tools["grasp_object"](
                None, None, self.settings.object_name, arm=0
            )
        }
        _assert(
            isinstance(invalid["missing_pregrasp"], dict)
            and invalid["missing_pregrasp"].get("success") is False
            and invalid["missing_pregrasp"].get("failure_code")
            == "INVALID_GRASP_POSE",
            "missing grasp poses must return a structured validation failure",
        )
        cases = []
        for arm in (0, 1):
            def operation(case, arm=arm):
                # sample_grasp_pose returns aligned candidate lists.  A grasp
                # candidate can be geometrically valid yet unreachable for a
                # particular arm, so the acceptance test must exercise every
                # candidate before declaring the tool failed.
                self.reset()
                pregrasps, grasps = self.tools["sample_grasp_pose"](
                    self.settings.object_name
                )
                _assert(pregrasps and grasps, "no model-generated grasp candidate available")
                _assert(
                    len(pregrasps) == len(grasps),
                    "pregrasp/grasp candidate lists are not aligned",
                )
                attempts = []
                selected = None
                for index, (pregrasp, grasp) in enumerate(zip(pregrasps, grasps)):
                    self.reset()
                    before = self.state()
                    start = len(self.tracer.events)
                    attempt = {
                        "index": index,
                        "pregrasp": pregrasp,
                        "grasp": grasp,
                    }
                    try:
                        value = self.tools["grasp_object"](
                            pregrasp,
                            grasp,
                            self.settings.object_name,
                            arm=arm,
                        )
                        held = bool(self.tools["check_object_in_hand"](arm=arm))
                        attempt.update({"return_value": value, "held": held})
                    except Exception as error:
                        attempt.update(
                            {
                                "return_value": None,
                                "held": False,
                                "exception": {
                                    "type": type(error).__name__,
                                    "message": str(error),
                                },
                            }
                        )
                    events = self.tracer.events[start:]
                    methods = [
                        item["method"]
                        for item in events
                        if item["component"] == "lift2_runtime"
                    ]
                    attempt["runtime_methods"] = methods
                    attempts.append(attempt)
                    if attempt["held"]:
                        selected = (attempt, before, self.state())
                        break

                _assert(selected is not None, f"arm {arm} failed all grasp candidates")
                selected_attempt, before, after = selected
                methods = selected_attempt["runtime_methods"]
                for required in (
                    "command_gripper",
                    "solve_lift2_ik_world",
                    "move_to_joint_positions",
                ):
                    _assert(required in methods, f"grasp sequence did not call {required}")
                _assert(
                    isinstance(selected_attempt["return_value"], dict)
                    and selected_attempt["return_value"].get("success") is True,
                    "retained grasp must return a structured success result",
                )
                case.update(
                    {
                        "attempts": attempts,
                        "selected_candidate": selected_attempt["index"],
                        "pregrasp": selected_attempt["pregrasp"],
                        "grasp": selected_attempt["grasp"],
                        "return_value": selected_attempt["return_value"],
                        "held": True,
                        "runtime_methods": methods,
                    }
                )
                case["locks"] = self.locked(
                    before,
                    after,
                    allow_left=arm == 0,
                    allow_right=arm == 1,
                    allow_grippers=True,
                )

            self.collect_case(
                cases, {"case": f"arm_{arm}", "arm": arm}, operation
            )
        position, quaternion = self.tools["get_current_eef_pose"](arm=0)
        pose = (position, quaternion)
        invalid["invalid_arms"] = self.invalid_arm_evidence(
            "grasp_object",
            lambda arm: self.tools["grasp_object"](
                pose, pose, self.settings.object_name, arm=arm
            ),
        )
        return {"cases": cases, "invalid_inputs": invalid}


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task-file", required=True)
    parser.add_argument("--service-config", default=str(PROJECT_ROOT / "configs/agent_tools/services_remote_models.yaml"))
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--object-name", default="apple")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--registration-decimation", type=int, default=8)
    parser.add_argument("--renderer", choices=("realtime", "pathtracing"), default="realtime")
    parser.add_argument("--rendering-type", choices=("performance", "balanced", "quality"), default=None)
    parser.add_argument("--cartesian-delta", type=float, default=0.05)
    parser.add_argument("--orientation-delta-degrees", type=float, default=20.0)
    parser.add_argument("--joint-delta", type=float, default=0.15)
    parser.add_argument("--lift-delta", type=float, default=0.15)
    parser.add_argument("--yes", action="store_true", help="Required: this run moves the base, lift, both arms, and both grippers.")
    from isaaclab.app import AppLauncher
    AppLauncher.add_app_launcher_args(parser)
    args = parser.parse_args()
    if not args.yes:
        parser.error("--yes is required because the indivisible acceptance run executes every motion Tool")
    args.enable_cameras = True
    return args


def main() -> int:
    args = _parse_args()
    args.task_file = str(Path(args.task_file).expanduser().resolve(strict=True))
    from robolab.benchmark.storage import output_path, storage_environment, prepare_storage
    args.output_dir = output_path(args.output_dir)
    args.output_dir.mkdir(parents=True, exist_ok=False)
    os.environ.update(prepare_storage(storage_environment(args.output_dir)))
    from isaaclab.app import AppLauncher
    app_launcher = AppLauncher(args)
    simulation_app = app_launcher.app
    session = None
    backend = None
    try:
        from robolab.agent_tools import create_default_registry
        import robolab.constants as constants
        from robolab.core.runtime import IsaacLift2Runtime, configure_lift2_runtime
        from robolab.core.task.task_utils import load_task_from_file
        from robolab.eval.tool_session import Lift2ToolSession
        from robolab.registrations.full_scene import register_full_scene_envs

        settings = Settings(
            task_file=Path(args.task_file).expanduser().resolve(),
            service_config=Path(args.service_config).expanduser().resolve(),
            output_dir=Path(args.output_dir).expanduser().resolve(),
            object_name=args.object_name,
            seed=args.seed,
            device=args.device,
            renderer=args.renderer,
            rendering_type=args.rendering_type,
            registration_decimation=args.registration_decimation,
            cartesian_delta=args.cartesian_delta,
            orientation_delta_degrees=args.orientation_delta_degrees,
            joint_delta=args.joint_delta,
            lift_delta=args.lift_delta,
        )
        settings.output_dir.mkdir(parents=True, exist_ok=True)
        os.environ["LYT_OUTPUT_DIR"] = str(settings.output_dir)
        constants.set_output_dir(str(settings.output_dir))

        registry = create_default_registry()
        static = source_audit(registry)
        (settings.output_dir / "source_contract_audit.json").write_text(
            json.dumps(static, indent=2) + "\n", encoding="utf-8"
        )

        load_task_from_file(str(settings.task_file))
        generated = register_full_scene_envs(
            task=str(settings.task_file),
            action_mode="joint_position",
            decimation=settings.registration_decimation,
        )
        env_cfg_type = generated[settings.task_file.stem]
        configure_lift2_runtime(
            env_cfg_type,
            device=settings.device,
            renderer=settings.renderer,
            rendering_mode=settings.rendering_type,
        )
        backend = IsaacLift2Runtime(enable_render=True)
        backend.reset(seed=settings.seed)
        backend.enable_video_capture(True, clear=True, wrist_camera=True)
        session = Lift2ToolSession.create(
            backend,
            TOOL_ORDER,
            output_dir=settings.output_dir,
            service_config=settings.service_config,
            device=settings.device,
            registry=registry,
        )
        session.begin_episode()
        runner = AcceptanceRunner(settings, backend, session, registry, static)
        tests = {
            "lift2.get_env_observation@1": runner.test_get_env_observation,
            "lift2.segment_sam3_text_prompt@1": runner.test_segment_sam3_text_prompt,
            "lift2.segment_sam3_point_prompt@1": runner.test_segment_sam3_point_prompt,
            "lift2.point_prompt_molmo@1": runner.test_point_prompt_molmo,
            "lift2.get_navigation_pose@1": runner.test_get_navigation_pose,
            "lift2.measure_surface_clearance@1": runner.test_measure_surface_clearance,
            "lift2.navigate_relative@1": runner.test_navigate_relative,
            "lift2.get_sam3_mask@1": runner.test_get_sam3_mask,
            "lift2.get_object_pose@1": runner.test_get_object_pose,
            "lift2.sample_grasp_pose@1": runner.test_sample_grasp_pose,
            "lift2.get_current_joint_positions@1": runner.test_get_current_joint_positions,
            "lift2.get_current_eef_pose@1": runner.test_get_current_eef_pose,
            "lift2.get_robot_relative_eef_pose@1": runner.test_get_robot_relative_eef_pose,
            "lift2.solve_ik@1": runner.test_solve_ik,
            "lift2.move_to_joint_positions@1": runner.test_move_to_joint_positions,
            "lift2.goto_home_joint_position@1": runner.test_goto_home_joint_position,
            "lift2.move_hand@1": runner.test_move_hand,
            "lift2.lift_arm@1": runner.test_lift_arm,
            "lift2.open_gripper@1": runner.test_open_gripper,
            "lift2.close_gripper@1": runner.test_close_gripper,
            "lift2.check_object_in_hand@1": runner.test_check_object_in_hand,
            "lift2.get_robot_position@1": runner.test_get_robot_position,
            "lift2.get_room_context@1": runner.test_get_room_context,
            "lift2.get_room_navigation_route@1": runner.test_get_room_navigation_route,
            "lift2.navigate_to_pose@1": runner.test_navigate_to_pose,
            "lift2.find_object_base_rotate@1": runner.test_find_object_base_rotate,
            "lift2.save_current_observation@1": runner.test_save_current_observation,
            "lift2.write_video@1": runner.test_write_video,
            "lift2.move_lift@1": runner.test_move_lift,
            "lift2.grasp_object@1": runner.test_grasp_object,
        }
        _assert(set(tests) == set(TOOL_ORDER), "acceptance implementation does not cover every registered Tool")
        for tool_id in TOOL_ORDER:
            runner.run(tool_id, tests[tool_id])
        report_path = runner.write_report()
        passed = sum(item["status"] == "pass" for item in runner.results)
        print(f"\nFinal report: {report_path}")
        print(f"Acceptance result: {passed}/{len(TOOL_ORDER)} Tools passed")
        return 0 if passed == len(TOOL_ORDER) and static["status"] == "pass" else 1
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
