"""Fail-closed tool registry and episode-bound dispatcher."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from functools import update_wrapper
from hashlib import sha256
import inspect
import json
import logging
from pathlib import Path
import time
from types import MappingProxyType
from typing import Any

from .context import ToolContext
from .agent_evidence import AgentEvidenceRecorder
from .evidence_profiles import profile_for
from .contracts import ToolDefinition, ToolSpec
from .diagnostics import (
    ToolTraceWriter,
    exception_record,
    json_safe,
    state_snapshot,
    summarize_result,
    utc_now,
)


logger = logging.getLogger("robolab.tools")


def _result_failure(tool_id: str, result: Any) -> tuple[str, str] | None:
    if tool_id.endswith("check_navigation_reachability@1"):
        return None  # A negative map query is a valid observation.
    if result is False:
        return "returned_false", "TOOL_RETURNED_FALSE"
    if tool_id.endswith(("segment_sam3_text_prompt@1", "segment_sam3_point_prompt@1")):
        if not result:
            return "perception_failed", "PERCEPTION_NO_DETECTION"
    if tool_id.endswith("get_object_pose@1"):
        if isinstance(result, tuple) and result and result[0] is None:
            return "perception_failed", "PERCEPTION_POSE_NOT_FOUND"
    if tool_id.endswith("sample_grasp_pose@1"):
        if isinstance(result, tuple) and result and result[0] is None:
            return "perception_failed", "GRASP_CANDIDATES_EMPTY"
    return None


def _exception_failure(error: BaseException) -> str:
    message = str(error).lower()
    if "sam3" in message and ("no " in message or "detection" in message):
        return "PERCEPTION_NO_DETECTION"
    if " ik failed" in message or message.startswith("ik failed"):
        return "IK_FAILED"
    if isinstance(error, TimeoutError):
        return "TOOL_TIMEOUT"
    return "TOOL_EXCEPTION"


def _failure_summary(event: Mapping[str, Any]) -> dict[str, Any]:
    planner = event.get("planner")
    summary: dict[str, Any] = {
        "operation_id": event["operation_id"],
        "tool_id": event["tool_id"],
        "status": event["status"],
        "failure_code": event.get("failure_code"),
    }
    if isinstance(planner, Mapping):
        for key in (
            "start_tcp_base",
            "target_tcp_base",
            "final_tcp_base",
            "terminal_position_error_m",
            "terminal_orientation_error_deg",
            "elapsed_s",
        ):
            if key in planner:
                summary[key] = planner[key]
    state_before = event.get("state_before")
    if "start_tcp_base" not in summary and isinstance(state_before, Mapping):
        if "tcp_base" in state_before:
            summary["start_tcp_base"] = state_before["tcp_base"]
    capability_events = event.get("capability_events")
    if isinstance(capability_events, list) and capability_events:
        last_event = capability_events[-1]
        if isinstance(last_event, Mapping):
            summary["diagnostic_phase"] = (
                last_event.get("phase_name") or last_event.get("phase")
            )
            if "status" in last_event:
                summary["diagnostic_status"] = last_event["status"]
            for key in (
                "target_base",
                "error",
                "object_name",
                "sam3_score",
                "sam3_threshold",
                "terminal_position_error_m",
                "terminal_orientation_error_deg",
                "joint_goal_reached",
                "cartesian_pose_reached",
            ):
                if key in last_event:
                    summary[key] = last_event[key]
    exception = event.get("exception")
    if isinstance(exception, Mapping):
        summary["exception"] = {
            "type": exception.get("type"),
            "message": exception.get("message"),
        }
    return summary


class UnknownToolError(KeyError):
    pass


class ToolNotBoundError(PermissionError):
    pass


class ToolContextExpiredError(RuntimeError):
    pass


class ToolRegistry:
    """Immutable catalogue of all tool contracts supported by the benchmark."""

    def __init__(self, definitions: Iterable[ToolDefinition]) -> None:
        by_id: dict[str, ToolDefinition] = {}
        by_name: dict[str, ToolDefinition] = {}
        for item in definitions:
            if item.spec.tool_id in by_id:
                raise ValueError(f"Duplicate tool ID: {item.spec.tool_id}")
            if item.spec.public_name in by_name:
                raise ValueError(f"Duplicate public tool name: {item.spec.public_name}")
            by_id[item.spec.tool_id] = item
            by_name[item.spec.public_name] = item
        self._by_id = MappingProxyType(by_id)
        self._by_name = MappingProxyType(by_name)

    @property
    def ids(self) -> frozenset[str]:
        return frozenset(self._by_id)

    def definition(self, tool_id: str) -> ToolDefinition:
        try:
            return self._by_id[tool_id]
        except KeyError as error:
            raise UnknownToolError(tool_id) from error

    def manifest(self, tool_ids: Iterable[str] | None = None) -> list[dict[str, object]]:
        selected = sorted(self._by_id if tool_ids is None else tuple(tool_ids))
        return [self.definition(tool_id).spec.manifest() for tool_id in selected]

    def schema_hash(self, tool_ids: Iterable[str] | None = None) -> str:
        payload = json.dumps(
            self.manifest(tool_ids), sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        return sha256(payload).hexdigest()

    def bind(self, tool_ids: Iterable[str], context: ToolContext) -> "BoundToolPool":
        selected = tuple(tool_ids)
        if not selected:
            raise ValueError("A bound tool pool cannot be empty")
        if len(set(selected)) != len(selected):
            raise ValueError(f"Tool selection contains duplicates: {selected}")
        for tool_id in selected:
            self.definition(tool_id)
        return BoundToolPool(self, selected, context)


class _BoundCallable:
    def __init__(self, pool: "BoundToolPool", definition: ToolDefinition) -> None:
        self._pool = pool
        self._definition = definition
        update_wrapper(self, definition.implementation)
        self.__name__ = definition.spec.public_name
        self.__qualname__ = definition.spec.public_name
        self.__doc__ = definition.spec.summary
        self.__signature__ = definition.signature

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        bound = self.__signature__.bind(*args, **kwargs)
        bound.apply_defaults()
        return self._pool.invoke(self._definition.spec.tool_id, bound.arguments)


class BoundToolPool:
    """The exact allowlisted tools and context for one evaluation episode."""

    def __init__(
        self,
        registry: ToolRegistry,
        tool_ids: tuple[str, ...],
        context: ToolContext,
    ) -> None:
        self._registry = registry
        self._tool_ids = tool_ids
        self._allowed = frozenset(tool_ids)
        self._context = context
        self._trace_writer = (
            None
            if context.diagnostic_output_dir is None
            else ToolTraceWriter(
                context.diagnostic_output_dir,
                level=context.diagnostic_level,
            )
        )
        self._agent_evidence = (
            None
            if (
                context.diagnostic_output_dir is None
                or not context.record_agent_evidence
            )
            else AgentEvidenceRecorder(context.diagnostic_output_dir)
        )
        self._callables = MappingProxyType(
            {
                registry.definition(tool_id).spec.public_name: _BoundCallable(
                    self, registry.definition(tool_id)
                )
                for tool_id in tool_ids
            }
        )

    @property
    def tool_ids(self) -> tuple[str, ...]:
        return self._tool_ids

    @property
    def specs(self) -> tuple[ToolSpec, ...]:
        return tuple(self._registry.definition(item).spec for item in self._tool_ids)

    def functions(self) -> Mapping[str, Any]:
        return self._callables

    def invoke(self, tool_id: str, arguments: Mapping[str, Any]) -> Any:
        if tool_id not in self._allowed:
            raise ToolNotBoundError(f"Tool is not bound for this task: {tool_id}")
        if not self._context.episode.active:
            raise ToolContextExpiredError("Tool context belongs to a closed episode")
        definition = self._registry.definition(tool_id)
        if (
            self._context.episode.terminated
            and definition.spec.side_effect == "robot_motion"
        ):
            raise ToolContextExpiredError("Robot motion is disabled after termination")
        try:
            bound = definition.signature.bind(**dict(arguments))
        except TypeError as error:
            raise TypeError(f"Invalid arguments for {tool_id}: {error}") from error
        bound.apply_defaults()
        definition_name = definition.spec.public_name
        operation_id = (
            None
            if self._trace_writer is None
            else self._trace_writer.next_operation_id(definition_name)
        )
        arm_value = bound.arguments.get("arm")
        arm = int(arm_value) if arm_value is not None else None
        started_at = utc_now()
        started_clock = time.monotonic()
        diagnostic_cursor = None
        diagnostics_source = self._context.motion
        if hasattr(diagnostics_source, "diagnostic_cursor"):
            try:
                diagnostic_cursor = diagnostics_source.diagnostic_cursor()
            except Exception:
                diagnostic_cursor = None
        # Agent state evidence is mode-invariant.  The artifact mode may only
        # affect separate human-facing videos and visual debug products.
        capture_state = operation_id is not None and (
            self._agent_evidence is not None or self._context.diagnostic_level != "fast")
        before = state_snapshot(self._context, arm) if capture_state else {}
        if (
            self._agent_evidence is not None
            and operation_id is not None
        ):
            self._agent_evidence.begin_operation(
                operation_id=operation_id,
                tool_id=tool_id,
                public_name=definition_name,
                side_effect=definition.spec.side_effect,
                arguments=bound.arguments,
                context=self._context,
                state_before=before,
            )
            phases = profile_for(definition_name).phases
            if phases:
                def record_phase(phase, details):
                    if phase in phases:
                        self._agent_evidence.capture_phase(
                            phase, {**details, "robot_state": state_snapshot(self._context, arm)},
                            self._context)

                diagnostics_source._agent_evidence_phase_callback = record_phase
        timer = getattr(getattr(diagnostics_source, "runtime", None), "timing_snapshot", None)
        baseline = timer() if callable(timer) and definition.spec.side_effect == "robot_motion" else {}
        planner_object = getattr(self._context.motion, "motion_planner", None)
        planner_diagnostics_before = (
            None
            if planner_object is None
            else getattr(planner_object, "last_plan_diagnostics", None)
        )
        result: Any = None
        caught_error: BaseException | None = None
        try:
            result = definition.implementation(self._context, *bound.args, **bound.kwargs)
        except BaseException as error:
            caught_error = error
            logger.exception("Tool failed: %s", tool_id)
            raise
        finally:
            if self._trace_writer is not None and operation_id is not None:
                recording_interrupted = (caught_error is not None
                                         and not isinstance(caught_error, Exception))
                check = self._context.execution_check
                if not recording_interrupted and check is not None:
                    try:
                        check()
                    except BaseException as interruption:
                        if isinstance(interruption, Exception):
                            raise
                        recording_interrupted = True
                # Cancellation must not start new CUDA/state reads before the
                # trial can save its terminal result. Preserve existing state.
                after = ({'status': 'unavailable_after_execution_interruption'}
                         if recording_interrupted else
                         before if definition.spec.side_effect == "read" else
                         state_snapshot(self._context, arm) if capture_state else {})
                capability_events = []
                if diagnostic_cursor is not None and hasattr(
                    diagnostics_source, "diagnostic_events_since"
                ):
                    try:
                        capability_events = diagnostics_source.diagnostic_events_since(
                            diagnostic_cursor
                        )
                    except Exception as diagnostic_error:
                        capability_events = [
                            {
                                "phase": "diagnostic_collection",
                                "error": (
                                    f"{type(diagnostic_error).__name__}: "
                                    f"{diagnostic_error}"
                                ),
                            }
                        ]
                planner_diagnostics = None
                if definition.spec.side_effect == "robot_motion" and planner_object is not None:
                    candidate = getattr(planner_object, "last_plan_diagnostics", None)
                    if candidate is not planner_diagnostics_before:
                        planner_diagnostics = candidate
                result_failure = None if caught_error is not None else _result_failure(
                    tool_id, result
                )
                status = "exception" if caught_error is not None else (
                    "completed" if result_failure is None else result_failure[0]
                )
                failure_code = None if result_failure is None else result_failure[1]
                if caught_error is not None:
                    failure_code = _exception_failure(caught_error)
                if isinstance(planner_diagnostics, Mapping):
                    outcome = planner_diagnostics.get("outcome")
                    if outcome not in (None, "success", "planning"):
                        status = str(outcome)
                        failure_code = planner_diagnostics.get("failure_code") or {
                            "planning_timeout": "CUROBO_PLANNING_TIMEOUT",
                            "planning_failed": "CUROBO_PLANNING_FAILED_UNCLASSIFIED",
                            "trajectory_execution_failed": "TRAJECTORY_EXECUTION_FAILED",
                        }.get(str(outcome), failure_code)
                timing = {}
                if baseline:
                    timing.update({k: value - baseline[k] for k, value in timer().items()})
                if isinstance(planner_diagnostics, Mapping):
                    for key in ("planning_elapsed_s", "execution_elapsed_s"):
                        if key in planner_diagnostics:
                            timing[key] = planner_diagnostics[key]
                for detail in capability_events:
                    phase = detail.get("phase")
                    if phase in ("graspnet_request", "grasp_ik", "navigation_pose_candidate_check",
                                 "navigation_planning"):
                        timing[phase + "_s"] = timing.get(phase + "_s", 0.) + detail.get("duration_s", 0.)
                        timing[phase + "_count"] = timing.get(phase + "_count", 0) + detail.get("count", 1)
                        if phase == "graspnet_request":
                            for k in ("cache_hit", "http_s", "prediction_s", "queue_s"):
                                if k in detail:
                                    timing["graspnet_" + k] = detail[k]
                event = {
                    "timing": timing,
                    "schema_version": ToolTraceWriter.schema_version,
                    "operation_id": operation_id,
                    "tool_id": tool_id,
                    "public_name": definition_name,
                    "side_effect": definition.spec.side_effect,
                    "started_at": started_at,
                    "duration_s": time.monotonic() - started_clock,
                    "status": status,
                    "failure_code": failure_code,
                    "arguments": json_safe(bound.arguments),
                    # Keep the call outcome visible before the larger robot
                    # snapshots in incremental reads of the evidence manifest.
                    "result": None
                    if caught_error is not None
                    else summarize_result(tool_id, result),
                    "exception": None
                    if caught_error is None
                    else exception_record(caught_error),
                    "planner": planner_diagnostics,
                    "capability_events": capability_events,
                    "state_before": before,
                    "state_after": after,
                    "recording_interrupted": recording_interrupted,
                }
                try:
                    artifact_path = self._trace_writer.write(event)
                    if status != "completed":
                        print(
                            "[RoboLab/ToolTraceFailure] "
                            + json.dumps(_failure_summary(event), sort_keys=True)
                            + f" artifact={artifact_path}"
                        )
                except Exception:
                    logger.exception("Failed to write tool trace: %s", operation_id)
                finally:
                    setattr(
                        diagnostics_source,
                        "_agent_evidence_phase_callback",
                        None,
                    )
                if self._agent_evidence is not None:
                    try:
                        self._agent_evidence.finish_operation(
                            event=event,
                            raw_result=None if caught_error is not None else result,
                            context=self._context,
                        )
                    except Exception:
                        logger.exception(
                            "Failed to write Agent evidence: %s", operation_id
                        )
        if result is False and definition.spec.side_effect == "robot_motion":
            logger.warning("Tool returned failure: %s", tool_id)
        return result

    def begin_episode(
        self,
        *,
        output_dir: str | None = None,
        diagnostic_level: str | None = None,
    ) -> None:
        """Start a clean episode and optionally retarget its trace sink."""
        if output_dir is not None:
            level = diagnostic_level or self._context.diagnostic_level
            self._context.diagnostic_output_dir = Path(output_dir).expanduser().resolve()
            self._context.diagnostic_level = level
            self._trace_writer = ToolTraceWriter(
                self._context.diagnostic_output_dir,
                level=level,
            )
            self._agent_evidence = (
                AgentEvidenceRecorder(self._context.diagnostic_output_dir)
                if self._context.record_agent_evidence
                else None
            )
        self._context.episode.reset()

    def mark_terminated(self) -> None:
        self._context.episode.mark_terminated()

    def close(self) -> None:
        self._context.revoke()


def create_default_registry() -> ToolRegistry:
    """Load lightweight project tool modules and construct the full catalogue."""

    from .tools import DEFINITIONS

    return ToolRegistry(DEFINITIONS)
