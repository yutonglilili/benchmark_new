"""Lazy CaP-X low-level entry point for the RoboLab ARX Lift2 backend."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from dataclasses import dataclass

from capx.envs.base import BaseEnv


@dataclass(frozen=True)
class _ToolSessionConfig:
    tool_ids: tuple[str, ...]
    service_config: str
    output_dir: str
    device: str
    evaluation_mode: str
    record_agent_evidence: bool
    instance_ids: tuple[int, ...] | None = None
    preflight_report: str | None = None
    seed_file: str | None = None
    seed_id: int | None = None


_TOOL_SESSION_CONFIG: _ToolSessionConfig | None = None


def configure_tool_session(
    tool_ids: tuple[str, ...],
    *,
    service_config: str,
    output_dir: str,
    device: str,
    evaluation_mode: str = "full",
    record_agent_evidence: bool = True,
    instance_ids: tuple[int, ...] | None = None,
    preflight_report: str | None = None,
    seed_file: str | None = None,
    seed_id: int | None = None,
) -> None:
    if not tool_ids:
        raise ValueError("CaP-X Lift2 requires at least one task-selected tool")
    normalized_instances = None
    if instance_ids is not None:
        normalized_instances = tuple(int(item) for item in instance_ids)
        if not normalized_instances:
            raise ValueError("instance_ids cannot be empty")
        if len(set(normalized_instances)) != len(normalized_instances):
            raise ValueError("instance_ids must not contain duplicates")
    global _TOOL_SESSION_CONFIG
    _TOOL_SESSION_CONFIG = _ToolSessionConfig(
        tool_ids=tuple(tool_ids),
        service_config=str(service_config),
        output_dir=str(output_dir),
        device=str(device),
        evaluation_mode=str(evaluation_mode),
        record_agent_evidence=bool(record_agent_evidence),
        instance_ids=normalized_instances,
        preflight_report=(
            None if preflight_report is None else str(preflight_report)
        ),
        seed_file=None if seed_file is None else str(seed_file),
        seed_id=None if seed_id is None else int(seed_id),
    )


class RoboLabLift2LowLevel(BaseEnv):
    """Expose the project RoboLab backend without importing IsaacSim at module load."""

    def __init__(self, **kwargs: Any) -> None:
        if _TOOL_SESSION_CONFIG is None:
            raise RuntimeError("CaP-X Lift2 tool session is not configured")
        from robolab.core.runtime import IsaacLift2Runtime
        from robolab.eval.tool_session import Lift2ToolSession

        kwargs['preload_navigation'] = True
        if os.environ.get("CAPX_BOUNDED_ROUNDS") == "1" and not os.environ.get("CAPX_REPLAY_SOURCE"):
            kwargs["limit_episode_steps"] = False
        self._backend = IsaacLift2Runtime(**kwargs)
        from capx.envs.timeouts import guard_simulation_step

        self._backend.env.step = guard_simulation_step(self._backend.env.step)
        self._config = _TOOL_SESSION_CONFIG
        self._instance_map: dict[int, int] = {}
        try:
            self._tool_session = Lift2ToolSession.create(
                self._backend,
                _TOOL_SESSION_CONFIG.tool_ids,
                output_dir=_TOOL_SESSION_CONFIG.output_dir,
                service_config=_TOOL_SESSION_CONFIG.service_config,
                device=_TOOL_SESSION_CONFIG.device,
                evaluation_mode=_TOOL_SESSION_CONFIG.evaluation_mode,
                record_agent_evidence=_TOOL_SESSION_CONFIG.record_agent_evidence,
            )
            if self._config.preflight_report is not None:
                from robolab.eval.agent_preflight import (
                    validate_runtime_tool_manifest,
                )

                validate_runtime_tool_manifest(
                    architecture="capx",
                    preflight_report=self._config.preflight_report,
                    runtime_manifest=self._tool_session.manifest_path,
                )
        except Exception:
            if hasattr(self, "_tool_session"):
                self._tool_session.close()
            self._backend.close()
            raise
        self._backend.set_termination_callback(self._tool_session.mark_terminated)

    def get_tool_session(self):
        return self._tool_session

    def _instance_id(self, trial: int | None, seed: int | None) -> int:
        if self._config.instance_ids is None:
            candidate = seed if seed is not None else trial
            if candidate is None:
                raise ValueError("Lift2 reset requires a trial or seed")
            return int(candidate)
        if trial is None:
            raise ValueError("CaP-X instance mapping requires options['trial']")
        if trial < 1 or trial > len(self._config.instance_ids):
            raise IndexError(
                f"CaP-X trial {trial} has no configured Lift2 instance; "
                f"available trials are 1..{len(self._config.instance_ids)}"
            )
        return self._config.instance_ids[trial - 1]

    def _write_instance_map(self, trial: int, instance_id: int) -> None:
        self._instance_map[trial] = instance_id
        output = Path(self._config.output_dir) / "instance_map.json"
        output.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": 1,
            "architecture": "capx",
            "configured_instance_ids": (
                None
                if self._config.instance_ids is None
                else list(self._config.instance_ids)
            ),
            "trials": [
                {"trial": key, "instance_id": value}
                for key, value in sorted(self._instance_map.items())
            ],
        }
        output.write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    def reset(self, *, seed=None, options=None):
        reset_options = dict(options or {})
        trial_value = reset_options.get("trial")
        trial = None if trial_value is None else int(trial_value)
        instance_id = self._instance_id(trial, seed)
        reset_options["instance_id"] = instance_id
        obs, info = self._backend.reset(seed=instance_id, options=reset_options)
        if self._config.seed_file is not None:
            from robolab.benchmark import (
                apply_seed_result,
                load_seed_result,
                resolve_seed_scene,
            )
            if self._config.seed_id is None:
                raise ValueError("seed_file requires seed_id")
            result = load_seed_result(self._config.seed_file, self._config.seed_id)
            seed_scene = resolve_seed_scene(self._config.seed_file, self._config.seed_id)
            if seed_scene is None:
                # Legacy schema-v1 manifests store pose deltas rather than one
                # immutable USD per seed.
                apply_seed_result(self._backend.env, result, env_id=0)
                obs = self._backend.get_observation()
            info = dict(info)
            info.update({
                "benchmark_seed_id": self._config.seed_id,
                "benchmark_seed_file": self._config.seed_file,
                "benchmark_seed_scene": None if seed_scene is None else str(seed_scene),
            })
        self._tool_session.begin_episode()
        mapped_trial = int(seed if trial is None else trial)
        self._write_instance_map(mapped_trial, instance_id)
        info = dict(info)
        info.update({"trial": mapped_trial, "instance_id": instance_id})
        return obs, info

    def set_execution_check(self, callback) -> None:
        self._backend.set_execution_check(callback)

    def step(self, action):
        return self._backend.step(action)

    def get_observation(self):
        return self._backend.get_observation()

    def get_camera_observation(self, camera_name: str):
        """Expose a read-only camera snapshot to manual diagnostics only."""

        return self._backend.get_camera_observation(camera_name)

    def settle_after_program(self):
        self._backend.settle_after_program()

    def compute_reward(self):
        return self._backend.compute_reward()

    def task_completed(self) -> bool:
        return self._backend.task_completed()

    def policy_task_completed(self) -> bool:
        # The simulator only sets the terminal flag after the stability window.
        # Avoid reading device state after ordinary perception and motion calls.
        return (self._backend._last_terminated and not self._backend._last_truncated
                and self._backend.task_completed())

    def render(self, mode: str = "rgb_array"):
        return self._backend.render(mode=mode)

    @property
    def max_steps(self) -> int | None:
        return self._backend.max_steps

    @property
    def _sim_step_count(self) -> int:
        return self._backend._sim_step_count

    def render_wrist(self):
        return self._backend.render_wrist()

    def enable_video_capture(
        self, enabled: bool = True, *, clear: bool = True, wrist_camera: bool = False
    ) -> None:
        self._backend.enable_video_capture(
            enabled, clear=clear, wrist_camera=wrist_camera
        )

    def start_streaming_video_capture(
        self,
        spool_root,
        *,
        retain_turn_frames: bool = False,
        fps: int = 30,
    ) -> None:
        self._backend.start_streaming_video_capture(
            spool_root,
            retain_turn_frames=retain_turn_frames,
            fps=fps,
        )

    def start_streaming_video_turn(self, turn: int) -> None:
        self._backend.start_streaming_video_turn(turn)

    def finish_streaming_video_turn(self) -> None:
        self._backend.finish_streaming_video_turn()

    def has_streaming_video_capture(self) -> bool:
        return self._backend.has_streaming_video_capture()

    def finalize_streaming_video_capture(self, output_dir):
        return self._backend.finalize_streaming_video_capture(output_dir)

    def discard_streaming_video_capture(self) -> None:
        self._backend.discard_streaming_video_capture()

    def get_video_frames(self, *, clear: bool = False):
        return self._backend.get_video_frames(clear=clear)

    def get_video_frames_by_camera(self, *, clear: bool = False):
        return self._backend.get_video_frames_by_camera(clear=clear)

    def get_video_frame_count(self) -> int:
        return self._backend.get_video_frame_count()

    def get_video_frames_range(self, start: int, end: int):
        return self._backend.get_video_frames_range(start, end)

    def get_wrist_video_frames(self, *, clear: bool = False):
        return self._backend.get_wrist_video_frames(clear=clear)

    def get_wrist_video_frames_range(self, start: int, end: int):
        return self._backend.get_wrist_video_frames_range(start, end)

    def close(self) -> None:
        try:
            self._tool_session.close()
        finally:
            self._backend.close()


__all__ = ["RoboLabLift2LowLevel", "configure_tool_session"]
