"""ASPIRE low-level adapter for the project-owned RoboLab Lift2 runtime."""

from __future__ import annotations

import json
import weakref
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aspire.sim.cap.envs.base import BaseEnv, get_env


@dataclass
class Lift2SuiteConfig:
    tool_ids: tuple[str, ...]
    service_config: str
    output_dir: str
    device: str
    evaluation_mode: str
    instance_ids: tuple[int, ...] | None = None
    preflight_report: str | None = None
    seed_file: str | None = None


_SUITE_CONFIG: Lift2SuiteConfig | None = None
_ACTIVE_ENVS: weakref.WeakSet[RoboLabLift2LowLevel] = weakref.WeakSet()


def configure_lift2_suite(
    tool_ids: tuple[str, ...],
    *,
    service_config: str,
    output_dir: str,
    device: str,
    evaluation_mode: str = "full",
    instance_ids: tuple[int, ...] | None = None,
    preflight_report: str | None = None,
    seed_file: str | None = None,
) -> None:
    """Configure sessions and trial-to-instance mapping before env creation."""

    if not tool_ids:
        raise ValueError("ASPIRE Lift2 requires at least one task-selected tool")
    normalized_instances = None
    if instance_ids is not None:
        normalized_instances = tuple(int(item) for item in instance_ids)
        if not normalized_instances:
            raise ValueError("instance_ids cannot be empty")
        if len(set(normalized_instances)) != len(normalized_instances):
            raise ValueError("instance_ids must not contain duplicates")
    global _SUITE_CONFIG
    _SUITE_CONFIG = Lift2SuiteConfig(
        tool_ids=tuple(tool_ids),
        service_config=str(service_config),
        output_dir=str(output_dir),
        device=str(device),
        evaluation_mode=str(evaluation_mode),
        instance_ids=normalized_instances,
        preflight_report=(
            None if preflight_report is None else str(preflight_report)
        ),
        seed_file=None if seed_file is None else str(seed_file),
    )


class RoboLabLift2LowLevel(BaseEnv):
    """Explicit ASPIRE protocol surface over one project Lift2 tool session."""

    def __init__(self, **kwargs: Any) -> None:
        if _SUITE_CONFIG is None:
            raise RuntimeError("ASPIRE Lift2 suite is not configured")
        from robolab.core.runtime import IsaacLift2Runtime
        from robolab.eval.tool_session import Lift2ToolSession

        self._config = _SUITE_CONFIG
        self._backend = IsaacLift2Runtime(**kwargs)
        self.viser_debug = bool(kwargs.get("viser_debug", False))
        self._closed = False
        self._episode_retargeted = False
        self._instance_map: dict[int, int] = {}
        try:
            self._tool_session = Lift2ToolSession.create(
                self._backend,
                self._config.tool_ids,
                output_dir=self._config.output_dir,
                service_config=self._config.service_config,
                device=self._config.device,
                evaluation_mode=self._config.evaluation_mode,
            )
            if self._config.preflight_report is not None:
                from robolab.eval.agent_preflight import (
                    validate_runtime_tool_manifest,
                )

                validate_runtime_tool_manifest(
                    architecture="aspire",
                    preflight_report=self._config.preflight_report,
                    runtime_manifest=self._tool_session.manifest_path,
                )
        except Exception:
            if hasattr(self, "_tool_session"):
                self._tool_session.close()
            self._backend.close()
            raise
        self._backend.set_termination_callback(self._tool_session.mark_terminated)
        _ACTIVE_ENVS.add(self)

    def get_tool_session(self):
        return self._tool_session

    def configure_episode(
        self,
        *,
        instance_id: int,
        output_dir: str,
        evaluation_mode: str,
        preflight_report: str | None = None,
        seed_file: str | None = None,
    ) -> None:
        """Retarget a resident environment to one queued replay.

        The complete scene USD is immutable for this environment lifetime;
        the worker recycles its child before a different schema-v2 scene.
        """
        self._config.instance_ids = (int(instance_id),)
        self._config.output_dir = str(Path(output_dir).expanduser().resolve())
        self._config.evaluation_mode = str(evaluation_mode)
        self._config.preflight_report = preflight_report
        self._config.seed_file = seed_file
        self._instance_map.clear()
        # Runtime-owned navigation/grasp diagnostics consult these fields
        # directly, while other diagnostics consult LYT_OUTPUT_DIR. Keep both
        # routes aligned with the current queue job.
        self._backend.output_dir = Path(self._config.output_dir)
        self._backend.evaluation_mode = self._config.evaluation_mode
        self._episode_retargeted = True

    def _instance_id(self, trial: int | None, seed: int | None) -> int:
        if self._config.instance_ids is None:
            candidate = seed if seed is not None else trial
            if candidate is None:
                raise ValueError("Lift2 reset requires a trial or seed")
            return int(candidate)
        if trial is None:
            raise ValueError("ASPIRE instance mapping requires options['trial']")
        if trial < 1 or trial > len(self._config.instance_ids):
            raise IndexError(
                f"ASPIRE trial {trial} has no configured Lift2 instance; "
                f"available trials are 1..{len(self._config.instance_ids)}"
            )
        return self._config.instance_ids[trial - 1]

    def _write_instance_map(self, trial: int, instance_id: int) -> None:
        self._instance_map[trial] = instance_id
        output = Path(self._config.output_dir) / "instance_map.json"
        output.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": 1,
            "architecture": "aspire",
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
        # Apply the benchmark's deterministic object randomization after the
        # native RoboLab reset.  The native runtime still owns reset/physics;
        # this is only the project seed-to-scene mapping hook.
        if self._config.seed_file is not None:
            from robolab.benchmark import validate_seed_for_task, apply_seed_result
            task_scene = getattr(self._backend, "scene_usd", None)
            if task_scene is None:
                task_scene = Path(__file__).resolve().parents[7] / "assets/optimized_tasks/scene_1_apple_plate/scene.usda"
            result = validate_seed_for_task(
                self._config.seed_file, instance_id, task_scene=task_scene
            )
            apply_seed_result(self._backend.env, result, env_id=0)
            scene = getattr(self._backend.env, "scene", None)
            if scene is not None and hasattr(scene, "write_data_to_sim"):
                scene.write_data_to_sim()
            # Refresh the observation after writing object poses.
            obs = self._backend.get_observation()
            info = dict(info)
            info.update({"benchmark_seed_id": instance_id, "benchmark_seed_file": self._config.seed_file})
        if getattr(self, "_episode_retargeted", False):
            self._tool_session.begin_episode(
                output_dir=self._config.output_dir,
                evaluation_mode=self._config.evaluation_mode,
            )
        else:
            self._tool_session.begin_episode()
        mapped_trial = int(seed if trial is None else trial)
        self._write_instance_map(mapped_trial, instance_id)
        info = dict(info)
        info.update({"trial": mapped_trial, "instance_id": instance_id})
        return obs, info

    def step(self, action):
        return self._backend.step(action)

    def get_observation(self):
        return self._backend.get_observation()

    def compute_reward(self):
        return self._backend.compute_reward()

    def task_completed(self) -> bool:
        return self._backend.task_completed()

    def render(self, mode="rgb_array"):
        return self._backend.render(mode=mode)

    def render_wrist(self):
        return self._backend.render_wrist()

    def enable_video_capture(
        self,
        enabled: bool = True,
        *,
        clear: bool = True,
        wrist_camera: bool = False,
    ) -> None:
        self._backend.enable_video_capture(
            enabled,
            clear=clear,
            wrist_camera=wrist_camera,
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
        return self._backend.get_video_frames_by_camera(clear=clear)

    def get_video_frame_count(self) -> int:
        return self._backend.get_video_frame_count()

    def get_video_frames_range(self, start: int, end: int):
        return self._backend.get_video_frames_range(start, end)

    def get_wrist_video_frames(self, *, clear: bool = False):
        return self._backend.get_wrist_video_frames(clear=clear)

    def get_wrist_video_frames_range(self, start: int, end: int):
        return self._backend.get_wrist_video_frames_range(start, end)

    @property
    def max_steps(self) -> int:
        return self._backend.max_steps

    @property
    def _sim_step_count(self) -> int:
        return self._backend._sim_step_count

    def close(self) -> None:
        if self._closed:
            return
        try:
            self._tool_session.close()
        finally:
            self._backend.close()
            self._closed = True
            _ACTIVE_ENVS.discard(self)


def close_active_lift2_envs() -> None:
    """Close sessions created by ASPIRE's cached low-level env factory."""

    for env in tuple(_ACTIVE_ENVS):
        env.close()
    get_env.cache_clear()


__all__ = [
    "Lift2SuiteConfig",
    "RoboLabLift2LowLevel",
    "close_active_lift2_envs",
    "configure_lift2_suite",
]
