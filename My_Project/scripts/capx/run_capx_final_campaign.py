#!/usr/bin/env python3
"""Run the final 24-task CaP-X evaluation with task-bundle GPU scheduling.

One GPU owns one task at a time.  Its eight immutable evaluation seeds run as
eight independent single-environment processes.  Only after all eight reach a
terminal evaluation record does that GPU take another task from the shared
queue.  Normal task failure is a valid result and is never retried by this
controller; CaP-X's native timeout attempts remain internal to each process.
"""

from __future__ import annotations

import argparse
import ast
import fcntl
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from typing import Any

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from robolab.benchmark import (  # noqa: E402
    load_seed_manifest,
    resolve_seed_scene,
    validate_seed_for_task,
)
from robolab.benchmark.cuda_mps import MpsPool, gpu_environment
from robolab.benchmark.codex_cli_agent import (  # noqa: E402
    inspect_codex_configuration,
    probe_codex_authentication,
)
from policies.capx_family.codex_provider import capx_codex_environment  # noqa: E402
from robolab.agent_tools.agent_evidence import (  # noqa: E402
    seal_interrupted_agent_evidence,
    validate_agent_evidence,
)


EXPECTED_PROTOCOL = {
    "provider": "codex_cli",
    "account_channel": "chatgpt_oauth_official",
    "codex_home": "/home/lyt/.codex",
    "model": "gpt-5.5",
    "reasoning_effort": "medium",
    "max_tokens": 20480,
    "ensemble_mode": "single",
    "parallel_samples": 9,
    "synthesis": True,
    "image_differencing": True,
    "visual_feedback": False,
    "video_differencing": False,
    "skill_evolution": False,
    "multiturn_limit": 10,
    "max_trial_attempts": 3,
}
EXPECTED_SEEDS = tuple(range(9, 17))
EXPECTED_GPUS = (4, 5)
TERMINAL_SEED_STATUSES = {"complete"}
PROTOCOL_SOURCE_PATHS = {
    "campaign_controller": PROJECT_ROOT / "scripts/capx/run_capx_final_campaign.py",
    "cuda_mps_launcher": PROJECT_ROOT / "robolab/benchmark/cuda_mps.py",
    "evaluation_wrapper": PROJECT_ROOT / "scripts/run_evaluation.sh",
    "architecture_router": PROJECT_ROOT / "scripts/evaluate.py",
    "capx_lift2_evaluator": PROJECT_ROOT / "policies/capx_family/evaluate_lift2.py",
    "capx_lift2_config": PROJECT_ROOT / "policies/capx_family/lift2_capx.yaml",
    "capx_codex_provider": PROJECT_ROOT / "policies/capx_family/codex_provider.py",
    "codex_app_server_channel": PROJECT_ROOT / "robolab/benchmark/codex_cli_agent.py",
    "seed_manifest_contract": PROJECT_ROOT / "robolab/benchmark/seed_manifest.py",
    "capx_llm_client": PROJECT_ROOT / "policies/cap-x/capx/llm/client.py",
    "capx_launch": PROJECT_ROOT / "policies/cap-x/capx/envs/launch.py",
    "capx_runner": PROJECT_ROOT / "policies/cap-x/capx/envs/runner.py",
    "capx_executor": PROJECT_ROOT / "policies/cap-x/capx/envs/tasks/base.py",
    "capx_timeouts": PROJECT_ROOT / "policies/cap-x/capx/envs/timeouts.py",
    "capx_trial": PROJECT_ROOT / "policies/cap-x/capx/envs/trial.py",
    "capx_launch_utils": PROJECT_ROOT / "policies/cap-x/capx/utils/launch_utils.py",
    "capx_lift2_simulator": (
        PROJECT_ROOT / "policies/cap-x/capx/envs/simulators/lift2_robolab.py"
    ),
    "capx_lift2_tool_api": (
        PROJECT_ROOT / "policies/cap-x/capx/integrations/lift2/control.py"
    ),
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path: Path, payload: Any) -> None:
    if path.exists() and path.is_symlink():
        raise RuntimeError(f"refusing to overwrite symlink: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def _project_file(value: Any, field: str) -> Path:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field} must be a non-empty path string")
    lexical = Path(value).expanduser()
    path = (PROJECT_ROOT / lexical).resolve() if not lexical.is_absolute() else lexical.resolve()
    try:
        path.relative_to(PROJECT_ROOT.resolve())
    except ValueError as exc:
        raise ValueError(f"{field} must stay inside the project root: {path}") from exc
    if not path.is_file() or path.is_symlink():
        raise FileNotFoundError(f"{field} is not a regular file: {path}")
    return path


def load_manifest(path: Path) -> dict[str, Any]:
    manifest_path = path.expanduser().resolve()
    if not manifest_path.is_file() or manifest_path.is_symlink():
        raise FileNotFoundError(manifest_path)
    payload = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise TypeError("CaP-X campaign manifest must be a mapping")
    allowed = {
        "schema_version", "architecture", "suite", "stage", "task_count",
        "protocol", "seed_protocol", "execution", "services", "outputs", "tasks",
    }
    unknown = set(payload) - allowed
    if unknown:
        raise ValueError(f"unknown campaign fields: {sorted(unknown)}")
    if payload.get("schema_version") != 1:
        raise ValueError("campaign schema_version must be 1")
    if payload.get("architecture") != "capx" or payload.get("suite") != "lift2":
        raise ValueError("campaign must select architecture=capx and suite=lift2")
    if payload.get("stage") != "single_skill_final_evaluation":
        raise ValueError("campaign stage must be single_skill_final_evaluation")

    protocol = payload.get("protocol")
    if protocol != EXPECTED_PROTOCOL:
        raise ValueError(
            "campaign protocol differs from the frozen final protocol: "
            f"{protocol!r} != {EXPECTED_PROTOCOL!r}"
        )
    seed_protocol = payload.get("seed_protocol")
    if not isinstance(seed_protocol, dict):
        raise TypeError("seed_protocol must be a mapping")
    if seed_protocol.get("schema_version") != 2:
        raise ValueError("final campaign requires schema-v2 immutable seed scenes")
    if seed_protocol.get("partition") != "evaluation":
        raise ValueError("final campaign may use only the evaluation partition")
    if tuple(seed_protocol.get("seed_ids") or ()) != EXPECTED_SEEDS:
        raise ValueError(f"seed_protocol.seed_ids must be {list(EXPECTED_SEEDS)}")
    if seed_protocol.get("verify_base_scene_hash") is not True:
        raise ValueError("base scene hash verification must be enabled")
    if seed_protocol.get("verify_seed_scene_hash") is not True:
        raise ValueError("seed scene hash verification must be enabled")

    execution = payload.get("execution")
    if not isinstance(execution, dict):
        raise TypeError("execution must be a mapping")
    exact_execution = {
        "gpu_ids": list(EXPECTED_GPUS),
        "tasks_parallel": len(EXPECTED_GPUS),
        "seed_processes_per_task": 8,
        "envs_per_process": 1,
        "capx_internal_workers": 1,
        "infrastructure_retries": 0,
        "evaluation_mode": "fast",
        "record_video": True,
        "record_agent_evidence": True,
        "dynamic_task_queue": True,
        "waves": False,
    }
    for key, expected in exact_execution.items():
        if execution.get(key) != expected:
            raise ValueError(f"execution.{key} must be {expected!r}")
    timeout = execution.get("seed_process_timeout_seconds")
    if isinstance(timeout, bool) or not isinstance(timeout, int) or timeout < 3000:
        raise ValueError("execution.seed_process_timeout_seconds must be >= 3000")

    services = payload.get("services")
    outputs = payload.get("outputs")
    if not isinstance(services, dict) or set(services) != {"config"}:
        raise ValueError("services must contain exactly config")
    if not isinstance(outputs, dict) or outputs.get("require_all_192_results") is not True:
        raise ValueError("outputs.require_all_192_results must be true")
    service_config = _project_file(services["config"], "services.config")

    tasks = payload.get("tasks")
    if not isinstance(tasks, list) or len(tasks) != 24 or payload.get("task_count") != 24:
        raise ValueError("final campaign requires exactly 24 tasks")
    normalized_tasks: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, task in enumerate(tasks):
        if not isinstance(task, dict):
            raise TypeError(f"tasks[{index}] must be a mapping")
        if set(task) != {"task_id", "task_file", "scene_usd", "seed_file", "seeds"}:
            raise ValueError(f"tasks[{index}] has an invalid field set")
        task_id = task.get("task_id")
        if not isinstance(task_id, str) or not task_id or task_id in seen:
            raise ValueError(f"invalid or duplicate task_id: {task_id!r}")
        seen.add(task_id)
        task_file = _project_file(task["task_file"], f"{task_id}.task_file")
        scene_usd = _project_file(task["scene_usd"], f"{task_id}.scene_usd")
        seed_file = _project_file(task["seed_file"], f"{task_id}.seed_file")
        seeds = tuple(task.get("seeds") or ())
        if seeds != EXPECTED_SEEDS:
            raise ValueError(f"{task_id}.seeds must be {list(EXPECTED_SEEDS)}")
        seed_manifest = load_seed_manifest(seed_file)
        if seed_manifest.get("schema_version") != 2:
            raise ValueError(f"{task_id} does not use a schema-v2 seed manifest")
        if (seed_manifest.get("partitions") or {}).get("evaluation") != 8:
            raise ValueError(f"{task_id} seed manifest must declare 8 evaluation seeds")
        evaluation_ids = tuple(
            int(item["seed_id"])
            for item in seed_manifest.get("seeds") or ()
            if isinstance(item, dict) and item.get("partition") == "evaluation"
        )
        if evaluation_ids != EXPECTED_SEEDS:
            raise ValueError(
                f"{task_id} evaluation seed IDs must be {list(EXPECTED_SEEDS)}"
            )
        manifest_task_name = seed_manifest.get("task_name")
        if (
            not isinstance(manifest_task_name, str)
            or manifest_task_name.casefold() != task_file.stem.casefold()
        ):
            raise ValueError(
                f"{task_id} seed task_name {manifest_task_name!r} "
                f"!= {task_file.stem!r}"
            )
        for seed_id in seeds:
            seed_result = validate_seed_for_task(
                seed_file, seed_id, task_scene=scene_usd
            )
            if seed_result.get("partition") != "evaluation":
                raise ValueError(f"{task_id} seed {seed_id} is not evaluation data")
            resolve_seed_scene(seed_file, seed_id)
        normalized_tasks.append({
            "task_id": task_id,
            "task_file": task_file,
            "scene_usd": scene_usd,
            "seed_file": seed_file,
            "seeds": seeds,
        })
    payload["_path"] = manifest_path
    payload["_service_config"] = service_config
    payload["_tasks"] = normalized_tasks
    return payload


def _visible_gpu_ids() -> set[int]:
    result = subprocess.run(
        ["nvidia-smi", "--query-gpu=index", "--format=csv,noheader,nounits"],
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"nvidia-smi failed: {result.stderr.strip()}")
    return {int(line.strip()) for line in result.stdout.splitlines() if line.strip()}


def _configured_environment() -> dict[str, str]:
    """Return the launch environment after applying the project .env file."""

    dot_env = PROJECT_ROOT / ".env"
    if not dot_env.is_file():
        return dict(os.environ)
    result = subprocess.run(
        ["bash", "-lc", "set -a; source .env; set +a; env -0"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError("failed to load the project .env file")
    configured: dict[str, str] = {}
    for entry in result.stdout.split(b"\0"):
        if not entry or b"=" not in entry:
            continue
        key, value = entry.split(b"=", 1)
        configured[key.decode("utf-8")] = value.decode("utf-8")
    return configured


def build_preflight(manifest: dict[str, Any]) -> dict[str, Any]:
    issues: list[str] = []
    raw_environment = _configured_environment()
    raw_environment["CAPX_CODEX_HOME"] = manifest["protocol"]["codex_home"]
    raw_environment["CAPX_ACCOUNT_CHANNEL"] = manifest["protocol"]["account_channel"]
    configured_environment = capx_codex_environment(raw_environment)
    codex_configuration = inspect_codex_configuration(configured_environment)
    source_constants = {
        PROJECT_ROOT / "policies/cap-x/capx/envs/trial.py": {
            "MULTITURN_LIMIT": EXPECTED_PROTOCOL["multiturn_limit"]
        },
        PROJECT_ROOT / "policies/cap-x/capx/envs/runner.py": {
            "MAX_TRIAL_RETRIES": EXPECTED_PROTOCOL["max_trial_attempts"]
        },
    }
    for source, expected_constants in source_constants.items():
        tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        actual: dict[str, Any] = {}
        for node in tree.body:
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                value = node.value
                for target in targets:
                    if isinstance(target, ast.Name) and value is not None:
                        try:
                            actual[target.id] = ast.literal_eval(value)
                        except (ValueError, TypeError):
                            pass
        for name, expected in expected_constants.items():
            if actual.get(name) != expected:
                issues.append(
                    f"{source.relative_to(PROJECT_ROOT)}:{name}="
                    f"{actual.get(name)!r}, expected {expected!r}"
                )
    lift_config = yaml.safe_load(
        (PROJECT_ROOT / "policies/capx_family/lift2_capx.yaml").read_text(
            encoding="utf-8"
        )
    )
    expected_lift_config = {
        "record_video": True,
        "use_visual_feedback": False,
        "use_img_differencing": True,
        "use_video_differencing": False,
        "use_parallel_ensemble": True,
        "use_multimodel": False,
        "trials": 1,
        "num_workers": 1,
    }
    for key, expected in expected_lift_config.items():
        if lift_config.get(key) != expected:
            issues.append(
                f"lift2_capx.yaml:{key}={lift_config.get(key)!r}, expected {expected!r}"
            )
    if (lift_config.get("env") or {}).get("cfg", {}).get("expose_backend_globals") is not False:
        issues.append("lift2_capx.yaml must keep expose_backend_globals=false")
    try:
        missing_gpus = set(EXPECTED_GPUS) - _visible_gpu_ids()
        if missing_gpus:
            issues.append(f"requested GPUs are unavailable: {sorted(missing_gpus)}")
    except Exception as exc:
        issues.append(f"GPU probe failed: {type(exc).__name__}: {exc}")
    eval_python = Path(
        os.environ.get(
            "ROBOLAB_EVAL_PYTHON",
            "/home/lyt/miniconda3/envs/lyt_isaac50/bin/python",
        )
    ).expanduser()
    if not eval_python.is_file() or not os.access(eval_python, os.X_OK):
        issues.append(f"evaluation Python is not executable: {eval_python}")
    codex = shutil.which("codex")
    codex_version = None
    if codex is None:
        issues.append("codex CLI is unavailable")
    else:
        version = subprocess.run([codex, "--version"], text=True, capture_output=True)
        if version.returncode != 0:
            issues.append("codex --version failed")
        else:
            codex_version = version.stdout.strip() or version.stderr.strip()
        auth = probe_codex_authentication(
            environment=configured_environment,
            executable=codex,
            timeout_seconds=30,
        )
        if auth.get("status") != "passed":
            issues.append(
                "Codex authentication preflight failed: "
                + str(auth.get("error") or "unknown error")
            )
        if configured_environment.get("CAPX_CODEX_HOME"):
            if codex_configuration.get("auth_source") != "auth.json_chatgpt":
                issues.append(
                    "CAPX_CODEX_HOME must contain a ChatGPT OAuth auth.json"
                )
            if codex_configuration.get("provider") is not None:
                issues.append(
                    "CAPX_CODEX_HOME must not configure a custom model_provider"
                )
    return {
        "schema_version": 1,
        "status": "passed" if not issues else "failed",
        "issues": issues,
        "checked_at": _now(),
        "manifest": {
            "path": str(manifest["_path"]),
            "sha256": _sha256(manifest["_path"]),
        },
        "task_count": len(manifest["_tasks"]),
        "seed_count": sum(len(task["seeds"]) for task in manifest["_tasks"]),
        "gpu_ids": list(EXPECTED_GPUS),
        "evaluation_python": str(eval_python),
        "codex": {
            "path": codex,
            "version": codex_version,
            "configuration": codex_configuration,
            "capx_home_override": configured_environment.get("CAPX_CODEX_HOME"),
        },
        "service_config": {
            "path": str(manifest["_service_config"]),
            "sha256": _sha256(manifest["_service_config"]),
        },
        "source_sha256": {
            name: _sha256(path) for name, path in sorted(PROTOCOL_SOURCE_PATHS.items())
        },
        "task_asset_sha256": {
            task["task_id"]: {
                "task_file": _sha256(task["task_file"]),
                "base_scene": _sha256(task["scene_usd"]),
                "seed_manifest": _sha256(task["seed_file"]),
                "seed_scenes": {
                    str(seed_id): _sha256(resolve_seed_scene(task["seed_file"], seed_id))
                    for seed_id in task["seeds"]
                },
            }
            for task in manifest["_tasks"]
        },
    }


def _new_state(manifest: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "status": "running",
        "started_at": _now(),
        "updated_at": _now(),
        "manifest_sha256": _sha256(manifest["_path"]),
        "tasks": {
            task["task_id"]: {
                "status": "pending",
                "gpu_id": None,
                "started_at": None,
                "finished_at": None,
                "seeds": {
                    str(seed): {
                        "status": "pending",
                        "returncode": None,
                        "result": None,
                    }
                    for seed in task["seeds"]
                },
            }
            for task in manifest["_tasks"]
        },
    }


def _result_dir(root: Path, task_id: str, model: str, seed_id: int) -> Path:
    return root / "tasks" / task_id / model.replace("/", "_") / f"seed_{seed_id:04d}"


def _validate_run_artifacts(
    result_dir: Path, result: dict[str, Any], account_channel: str = "chatgpt_oauth_official"
) -> dict[str, Any]:
    profile_path = result_dir / "evaluation_profile.json"
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    if (
        profile.get("evaluation_mode") != "fast"
        or profile.get("record_video") is not True
        or profile.get("agent_evidence") is not True
        or profile.get("visual_feedback_files") is not False
        or profile.get("third_person_video") is not False
        or profile.get("recorded_video_cameras") != [
            "head_camera", "left_wrist_camera", "right_wrist_camera"
        ]
    ):
        raise RuntimeError("result did not use the frozen artifact-minimal profile")

    artifact_records = result.get("artifacts")
    required_artifacts = {
        "task_config", "preflight_report", "agent_tool_manifest",
        "tool_contract_validation", "evaluation_profile", "instance_map",
    }
    if not isinstance(artifact_records, dict) or not required_artifacts.issubset(
        artifact_records
    ):
        raise RuntimeError("result is missing required provenance artifacts")
    for name in sorted(required_artifacts):
        record = artifact_records[name]
        if not isinstance(record, dict):
            raise RuntimeError(f"artifact {name} record is invalid")
        path = Path(str(record.get("path") or "")).expanduser().resolve()
        try:
            path.relative_to(result_dir.resolve())
        except ValueError as exc:
            raise RuntimeError(f"artifact {name} escaped its seed result directory") from exc
        digest = record.get("sha256")
        if not path.is_file() or path.is_symlink() or digest != _sha256(path):
            raise RuntimeError(f"artifact {name} is missing or has a digest mismatch")

    tool_manifest_path = Path(artifact_records["agent_tool_manifest"]["path"])
    tool_manifest = json.loads(tool_manifest_path.read_text(encoding="utf-8"))
    if tool_manifest.get("record_agent_evidence") is not True:
        raise RuntimeError("runtime tool manifest disabled agent evidence")
    task_config_path = Path(artifact_records["task_config"]["path"])
    task_config = yaml.safe_load(task_config_path.read_text(encoding="utf-8"))
    if (
        not isinstance(task_config, dict)
        or task_config.get("record_video") is not True
        or task_config.get("save_visual_feedback_artifacts") is not False
    ):
        raise RuntimeError("runtime CaP-X config enabled operator artifacts")

    videos = [
        path for path in result_dir.rglob("*.mp4")
        if path.is_file() and not path.is_symlink() and path.stat().st_size > 0
    ]
    video_camera_patterns = {
        "head": re.compile(
            r"^(?:prelude|turn_\d+|video_turn_\d+|video_combined)_ego\.mp4$"
        ),
        "left_wrist": re.compile(
            r"^(?:prelude|turn_\d+|video_turn_\d+|video_combined)_left_wrist\.mp4$"
        ),
        "right_wrist": re.compile(
            r"^(?:prelude|turn_\d+|video_turn_\d+|video_combined)_right_wrist\.mp4$"
        ),
    }
    for camera_name, pattern in video_camera_patterns.items():
        if not any(pattern.fullmatch(path.name) for path in videos):
            raise RuntimeError(f"missing non-empty {camera_name} observation video")
    unexpected_videos = [
        path for path in videos
        if not any(
            pattern.fullmatch(path.name)
            for pattern in video_camera_patterns.values()
        )
    ]
    if unexpected_videos:
        raise RuntimeError("evaluation produced non-observation video streams")
    evidence_root = result_dir / "agent_evidence"
    # A controller restart can leave an operation manifest written before its
    # index record. ASPIRE seals those interrupted records before validation;
    # use the same recovery contract for resumable CaP-X runs.
    seal_interrupted_agent_evidence(evidence_root)
    evidence_issues = validate_agent_evidence(evidence_root)
    if evidence_issues:
        raise RuntimeError(
            "agent evidence is incomplete: " + "; ".join(evidence_issues[:5])
        )
    candidate_files = [
        path for path in result_dir.rglob("ensemble_candidates.txt")
        if path.is_file() and path.stat().st_size > 0
    ]
    synthesis_files = [
        path for path in result_dir.rglob("ensemble_synthesis.txt")
        if path.is_file() and path.stat().st_size > 0
    ]
    if not candidate_files or not synthesis_files:
        raise RuntimeError("CaP-Agent0 candidate or synthesis artifacts are missing")

    successful_temperature_labels: list[float] = []
    request_count = 0
    interrupted_request_count = 0
    provider_usage = {"input_tokens": 0, "output_tokens": 0, "thinking_tokens": 0}
    for request_path in sorted((result_dir / "provider_invocations").glob(
        "request_*/request.json"
    )):
        request = json.loads(request_path.read_text(encoding="utf-8"))
        if (
            request.get("provider") != "codex_cli"
            or request.get("account_channel") != account_channel
            or request.get("model") != "gpt-5.5"
            or request.get("reasoning_effort") != "medium"
            or request.get("max_output_tokens") != 20480
            or request.get("tools_enabled") is not False
            or request.get("temperature_applied") is not False
        ):
            raise RuntimeError(f"provider request protocol mismatch: {request_path}")
        response_path = request_path.parent / "workspace" / "outputs" / "response.json"
        if not response_path.is_file():
            # Preserve a request directory left by controller interruption, but
            # do not treat it as a completed provider call or charge its absent
            # usage record. Complete calls still have to satisfy the frozen
            # candidate/synthesis protocol below.
            interrupted_request_count += 1
            continue
        response = json.loads(response_path.read_text(encoding="utf-8"))
        request_count += 1
        usage = response.get("usage") or {}
        output_details = usage.get("output_tokens_details") or {}
        provider_usage["input_tokens"] += int(usage.get("input_tokens") or 0)
        provider_usage["output_tokens"] += int(usage.get("output_tokens") or 0)
        provider_usage["thinking_tokens"] += int(
            output_details.get("thinking_tokens") or 0
        )
        if response.get("provider") == "codex_cli" and response.get("is_error") is False:
            successful_temperature_labels.append(
                float(request["requested_temperature_label"])
            )
    required_labels = {round(index / 10, 1) for index in range(1, 10)}
    attempted_labels = {
        round(float(json.loads(path.read_text(encoding="utf-8"))[
            "requested_temperature_label"
        ]), 1)
        for path in (result_dir / "provider_invocations").glob("request_*/request.json")
    }
    if request_count < 10 or not required_labels.issubset(attempted_labels):
        raise RuntimeError("CaP-Agent0 did not attempt all nine candidate slots and synthesis")
    if len(successful_temperature_labels) < 2:
        raise RuntimeError("too few successful provider requests for candidate synthesis")
    return {
        "provider_requests": request_count,
        "interrupted_provider_requests": interrupted_request_count,
        "videos": len(videos),
        "ensemble_artifact_sets": min(len(candidate_files), len(synthesis_files)),
        "provider_usage": provider_usage,
    }


def _validate_result(
    result_dir: Path, task: dict[str, Any], seed_id: int, manifest: dict[str, Any]
) -> dict[str, Any]:
    result_path = result_dir / "benchmark_results.json"
    done = result_dir / "aaa_done_flag" / "aaa_done_flag.txt"
    if not result_path.is_file() or result_path.is_symlink() or done.read_text().strip() != "1":
        raise RuntimeError("CaP-X process omitted its result or completion flag")
    result = json.loads(result_path.read_text(encoding="utf-8"))
    if result.get("architecture") != "capx" or result.get("protocol") != "cap_agent0":
        raise RuntimeError("result architecture/protocol mismatch")
    protocol = manifest["protocol"]
    expected = {
        "model": protocol["model"],
        "model_provider": protocol["provider"],
        "model_account_channel": protocol["account_channel"],
        "reasoning_effort": protocol["reasoning_effort"],
        "max_tokens": protocol["max_tokens"],
        "ensemble_mode": "single_model_9_sample",
        "skill_evolution": False,
    }
    for key, value in expected.items():
        if result.get(key) != value:
            raise RuntimeError(f"result {key} mismatch: {result.get(key)!r} != {value!r}")
    seed = result.get("benchmark_seed") or {}
    expected_scene = resolve_seed_scene(task["seed_file"], seed_id)
    if (
        seed.get("seed_id") != seed_id
        or Path(str(seed.get("seed_file"))).resolve() != task["seed_file"]
        or Path(str(seed.get("seed_scene"))).resolve() != expected_scene
    ):
        raise RuntimeError("result seed provenance mismatch")
    task_result = (result.get("tasks") or {}).get(task["task_file"].stem)
    trials = task_result.get("trials") if isinstance(task_result, dict) else None
    if not isinstance(trials, list) or len(trials) != 1:
        raise RuntimeError("result must contain exactly one trial")
    trial = trials[0]
    if trial.get("instance_id") != seed_id:
        raise RuntimeError("result instance_id does not match seed_id")
    attempts = trial.get("attempts")
    if isinstance(attempts, bool) or not isinstance(attempts, int) or not 1 <= attempts <= 3:
        raise RuntimeError("result attempts must be in [1, 3]")
    artifact_counts = _validate_run_artifacts(
        result_dir, result, protocol["account_channel"]
    )
    return {
        "path": str(result_path),
        "sha256": _sha256(result_path),
        "task_completed": bool(trial.get("task_completed")),
        "reward": float(trial.get("reward", 0.0)),
        "attempts": attempts,
        **artifact_counts,
    }


class CampaignController:
    def __init__(self, manifest: dict[str, Any], root: Path, state: dict[str, Any]) -> None:
        self.manifest = manifest
        self.root = root
        self.state = state
        self.state_path = root / "controller-state.json"
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.active: dict[tuple[str, int], subprocess.Popen[str]] = {}
        self.base_environment = _configured_environment()

    def save(self) -> None:
        with self.lock:
            self.state["updated_at"] = _now()
            _write_json(self.state_path, self.state)

    def terminate_children(self) -> None:
        self.stop.set()
        with self.lock:
            children = list(self.active.values())
        for process in children:
            if process.poll() is None:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
        deadline = time.monotonic() + 15
        for process in children:
            if process.poll() is None:
                try:
                    process.wait(timeout=max(0.1, deadline - time.monotonic()))
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass

    def _command_environment(
        self, task: dict[str, Any], seed_id: int, gpu_id: int, output_base: Path
    ) -> dict[str, str]:
        # Load project defaults once, then let the frozen manifest win. The
        # shell launcher skips re-sourcing .env so it cannot silently replace
        # SERVICE_CONFIG or another campaign-owned value.
        env = self.base_environment.copy()
        env.update({
            "ROBOLAB_ENV_LOADED": "1",
            "ARCHITECTURE": "capx",
            "TASK_FILE": str(task["task_file"]),
            "GPT_MODEL": self.manifest["protocol"]["model"],
            "SERVICE_CONFIG": str(self.manifest["_service_config"]),
            "ENSEMBLE_MODE": "single",
            "CAPX_MODEL_PROVIDER": self.manifest["protocol"]["provider"],
            "CAPX_ACCOUNT_CHANNEL": self.manifest["protocol"]["account_channel"],
            "CAPX_CODEX_HOME": self.manifest["protocol"]["codex_home"],
            "REASONING_EFFORT": self.manifest["protocol"]["reasoning_effort"],
            "MAX_TOKENS": str(self.manifest["protocol"]["max_tokens"]),
            "EVALUATION_MODE": "fast",
            "RECORD_VIDEO": "true",
            "RECORD_AGENT_EVIDENCE": "true",
            "SEED_FILE": str(task["seed_file"]),
            "SEED_ID": str(seed_id),
            "INSTANCE_IDS": str(seed_id),
            "TOTAL_TRIALS": "1",
            "OUTPUT_DIR": str(output_base),
            "CUDA_VISIBLE_DEVICES": str(gpu_id),
            "PYTHONUNBUFFERED": "1",
            "OMNI_KIT_ACCEPT_EULA": "YES",
            "ACCEPT_EULA": "Y",
            "PRIVACY_CONSENT": "Y",
        })
        return gpu_environment(env, gpu_id)

    def run_task(self, task: dict[str, Any], gpu_id: int) -> None:
        task_id = task["task_id"]
        task_state = self.state["tasks"][task_id]
        # A controller may have died after an evaluator atomically completed
        # but before its state update was persisted. Reconcile only results that
        # pass the complete frozen-protocol validator; partial output is rerun.
        for seed_id in task["seeds"]:
            seed_state = task_state["seeds"][str(seed_id)]
            if seed_state["status"] in TERMINAL_SEED_STATUSES:
                continue
            result_dir = _result_dir(
                self.root, task_id, self.manifest["protocol"]["model"], seed_id
            )
            try:
                result = _validate_result(
                    result_dir, task, seed_id, self.manifest
                )
            except (FileNotFoundError, OSError, ValueError, RuntimeError, json.JSONDecodeError):
                continue
            seed_state.update(
                status="complete",
                returncode=0,
                result=result,
                error=None,
                pid=None,
                finished_at=seed_state.get("finished_at") or _now(),
                recovered_from_artifact=True,
            )
        self.save()
        pending = [
            seed for seed in task["seeds"]
            if task_state["seeds"][str(seed)]["status"] not in TERMINAL_SEED_STATUSES
        ]
        if not pending:
            task_state["status"] = "complete"
            self.save()
            return
        task_state.update(status="running", gpu_id=gpu_id, started_at=_now(), finished_at=None)
        self.save()
        processes: dict[int, tuple[subprocess.Popen[str], Any, Path]] = {}
        open_log_handle = None
        try:
            for seed_id in pending:
                if self.stop.is_set():
                    raise KeyboardInterrupt("campaign termination requested")
                output_base = self.root / "tasks" / task_id / f"seed_{seed_id:04d}"
                log_dir = self.root / "logs" / task_id
                log_dir.mkdir(parents=True, exist_ok=True)
                log_path = log_dir / f"seed_{seed_id:04d}_gpu_{gpu_id}.log"
                open_log_handle = log_path.open("a", encoding="utf-8")
                command = [
                    "bash", str(PROJECT_ROOT / "scripts" / "run_evaluation.sh"),
                    "--device", "cuda:0",
                ]
                process = subprocess.Popen(
                    command,
                    cwd=PROJECT_ROOT,
                    env=self._command_environment(task, seed_id, gpu_id, output_base),
                    stdout=open_log_handle,
                    stderr=subprocess.STDOUT,
                    text=True,
                    start_new_session=True,
                )
                processes[seed_id] = (process, open_log_handle, log_path)
                open_log_handle = None
                with self.lock:
                    self.active[(task_id, seed_id)] = process
                    task_state["seeds"][str(seed_id)].update(
                        status="running", gpu_id=gpu_id, pid=process.pid,
                        log=str(log_path), started_at=_now(), returncode=None, result=None,
                    )
                self.save()

            deadline = (
                time.monotonic()
                + self.manifest["execution"]["seed_process_timeout_seconds"]
            )
            unfinished = set(processes)
            while unfinished and not self.stop.is_set():
                for seed_id in tuple(unfinished):
                    process = processes[seed_id][0]
                    if process.poll() is not None:
                        unfinished.remove(seed_id)
                if unfinished and time.monotonic() >= deadline:
                    for seed_id in unfinished:
                        process = processes[seed_id][0]
                        try:
                            os.killpg(process.pid, signal.SIGTERM)
                        except ProcessLookupError:
                            pass
                    time.sleep(2)
                    for seed_id in unfinished:
                        process = processes[seed_id][0]
                        if process.poll() is None:
                            try:
                                os.killpg(process.pid, signal.SIGKILL)
                            except ProcessLookupError:
                                pass
                    break
                time.sleep(1)
        except BaseException:
            if open_log_handle is not None:
                open_log_handle.close()
            for seed_id, (process, log_handle, _log_path) in processes.items():
                if process.poll() is None:
                    try:
                        os.killpg(process.pid, signal.SIGTERM)
                    except ProcessLookupError:
                        pass
                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    process.wait()
                log_handle.close()
                with self.lock:
                    self.active.pop((task_id, seed_id), None)
            raise

        infrastructure_failed = False
        for seed_id, (process, log_handle, _log_path) in processes.items():
            returncode = process.wait()
            log_handle.close()
            with self.lock:
                self.active.pop((task_id, seed_id), None)
            seed_state = task_state["seeds"][str(seed_id)]
            seed_state.update(returncode=returncode, finished_at=_now(), pid=None)
            if returncode == 0:
                try:
                    result = _validate_result(
                        _result_dir(
                            self.root, task_id, self.manifest["protocol"]["model"], seed_id
                        ),
                        task,
                        seed_id,
                        self.manifest,
                    )
                    seed_state.update(status="complete", result=result, error=None)
                except Exception as exc:
                    infrastructure_failed = True
                    seed_state.update(
                        status="infrastructure_failed",
                        error=f"{type(exc).__name__}: {exc}",
                    )
            else:
                infrastructure_failed = True
                seed_state.update(
                    status="infrastructure_failed",
                    error=f"evaluation process exited with status {returncode}",
                )
            self.save()
        task_state.update(
            status="infrastructure_failed" if infrastructure_failed else "complete",
            finished_at=_now(),
        )
        self.save()

    def finalize(self) -> bool:
        seed_states = [
            seed
            for task in self.state["tasks"].values()
            for seed in task["seeds"].values()
        ]
        complete = len(seed_states) == 192 and all(
            seed["status"] == "complete" for seed in seed_states
        )
        successes = sum(bool((seed.get("result") or {}).get("task_completed")) for seed in seed_states)
        usage_totals = {"input_tokens": 0, "output_tokens": 0, "thinking_tokens": 0}
        for seed in seed_states:
            usage = (seed.get("result") or {}).get("provider_usage") or {}
            for key in usage_totals:
                usage_totals[key] += int(usage.get(key) or 0)
        self.state.update(
            status="complete" if complete else "infrastructure_failed",
            finished_at=_now(),
            aggregate={
                "expected_results": 192,
                "complete_results": sum(seed["status"] == "complete" for seed in seed_states),
                "task_successes": successes,
                "task_failures": sum(
                    seed["status"] == "complete"
                    and not bool((seed.get("result") or {}).get("task_completed"))
                    for seed in seed_states
                ),
                "infrastructure_failures": sum(
                    seed["status"] != "complete" for seed in seed_states
                ),
                "success_rate": successes / 192 if len(seed_states) == 192 else None,
                "provider_requests": sum(
                    int((seed.get("result") or {}).get("provider_requests") or 0)
                    for seed in seed_states
                ),
                "provider_usage": usage_totals,
            },
        )
        self.save()
        _write_json(self.root / "final-report.json", self.state)
        return complete


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "manifest", type=Path,
        nargs="?", default=Path("campaigns/archive/20260923/capx_single_skill_24_final.yaml")
    )
    parser.add_argument("--campaign-root", type=Path)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument(
        "--resume-after-controller-fix",
        action="store_true",
        help=(
            "Allow an audited resume only when campaign_controller is the sole "
            "changed protocol source; task assets and the frozen manifest must match."
        ),
    )
    parser.add_argument(
        "--resume-after-timeout-fix",
        action="store_true",
        help=(
            "Resume after the audited CaP-X trial-timeout propagation fix; "
            "affected completed seeds must first be reset for reevaluation."
        ),
    )
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args(argv)
    if args.resume_after_controller_fix and not args.resume:
        parser.error("--resume-after-controller-fix requires --resume")
    if args.resume_after_timeout_fix and not args.resume:
        parser.error("--resume-after-timeout-fix requires --resume")
    manifest = load_manifest(args.manifest)
    preflight = build_preflight(manifest)
    if args.preflight_only:
        print(json.dumps(preflight, indent=2, sort_keys=True))
        return 0 if preflight["status"] == "passed" else 2
    if preflight["status"] != "passed":
        raise SystemExit("preflight failed: " + "; ".join(preflight["issues"]))
    template = str(manifest["outputs"]["root_template"])
    default_root = PROJECT_ROOT / template.format(
        timestamp=datetime.now().strftime("%Y%m%d-%H%M%S")
    )
    root = (args.campaign_root or default_root).expanduser().resolve()
    try:
        root.relative_to(PROJECT_ROOT.resolve())
    except ValueError as exc:
        raise SystemExit("campaign root must be inside the project root") from exc
    if root.exists() and any(root.iterdir()) and not args.resume:
        raise SystemExit(f"campaign root is non-empty; use --resume: {root}")
    root.mkdir(parents=True, exist_ok=True)
    lock_handle = (root / "controller.lock").open("a+")
    try:
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        raise SystemExit(f"campaign controller is already running: {root}") from exc
    preflight_path = root / "preflight-report.json"
    manifest_copy = root / "campaign-manifest.yaml"
    state_path = root / "controller-state.json"
    if args.resume:
        if not state_path.is_file() or state_path.is_symlink():
            raise SystemExit("--resume requires an existing controller-state.json")
        if not preflight_path.is_file() or preflight_path.is_symlink():
            raise SystemExit("--resume requires an existing preflight-report.json")
        original_preflight = json.loads(preflight_path.read_text(encoding="utf-8"))
        original_sources = original_preflight.get("source_sha256") or {}
        current_sources = preflight.get("source_sha256") or {}
        if original_sources != current_sources:
            changed_sources = sorted(
                key
                for key in set(original_sources) | set(current_sources)
                if original_sources.get(key) != current_sources.get(key)
            )
            controller_only = (
                args.resume_after_controller_fix
                and changed_sources == ["campaign_controller"]
            )
            timeout_fix_sources = {
                "campaign_controller", "capx_executor", "capx_runner", "capx_timeouts"
            }
            timeout_fix = (
                args.resume_after_timeout_fix
                and set(changed_sources).issubset(timeout_fix_sources)
                and bool(
                    set(changed_sources)
                    & {"capx_executor", "capx_runner", "capx_timeouts"}
                )
            )
            if not (controller_only or timeout_fix):
                raise SystemExit(
                    "resume protocol source hashes differ from the original campaign"
                )
            if timeout_fix:
                revision_reason = (
                    "prevent the 1000-second trial watchdog from being swallowed by "
                    "agent-generated Exception handlers; rerun affected seeds"
                )
            else:
                revision_reason = (
                    "accept finalized three-camera video filenames during result "
                    "validation; evaluation protocol and policy execution unchanged"
                )
            revision = {
                "recorded_at": _now(),
                "reason": revision_reason,
                "changed_sources": changed_sources,
                "before": {
                    key: original_sources.get(key) for key in changed_sources
                },
                "after": {key: current_sources.get(key) for key in changed_sources},
            }
            with (root / "protocol-revisions.jsonl").open(
                "a", encoding="utf-8"
            ) as stream:
                stream.write(json.dumps(revision, sort_keys=True) + "\n")
        if original_preflight.get("task_asset_sha256") != preflight.get(
            "task_asset_sha256"
        ):
            raise SystemExit("resume task or seed asset hashes differ from the original campaign")
        if not manifest_copy.is_file() or manifest_copy.is_symlink():
            raise SystemExit("--resume requires the frozen campaign-manifest.yaml")
        if _sha256(manifest_copy) != _sha256(manifest["_path"]):
            raise SystemExit("frozen campaign manifest differs from the requested manifest")
        state = json.loads(state_path.read_text(encoding="utf-8"))
        if state.get("manifest_sha256") != _sha256(manifest["_path"]):
            raise SystemExit("resume manifest hash differs from the original campaign")
    else:
        state = _new_state(manifest)
        shutil.copy2(manifest["_path"], manifest_copy)
    _write_json(preflight_path, preflight)
    controller = CampaignController(manifest, root, state)
    controller.save()

    work: queue.Queue[dict[str, Any]] = queue.Queue()
    for task in manifest["_tasks"]:
        task_state = state["tasks"][task["task_id"]]
        if task_state.get("status") != "complete":
            work.put(task)

    worker_errors: list[str] = []

    def gpu_worker(gpu_id: int) -> None:
        while not controller.stop.is_set():
            try:
                task = work.get_nowait()
            except queue.Empty:
                return
            try:
                controller.run_task(task, gpu_id)
            except BaseException as exc:
                worker_errors.append(
                    f"GPU {gpu_id}, {task['task_id']}: {type(exc).__name__}: {exc}"
                )
                task_state = state["tasks"][task["task_id"]]
                task_state.update(status="infrastructure_failed", finished_at=_now())
                controller.save()
            finally:
                work.task_done()

    previous_handlers: dict[int, Any] = {}

    def terminate(signum: int, _frame: Any) -> None:
        controller.terminate_children()
        raise KeyboardInterrupt(f"received signal {signum}")

    for signum in (signal.SIGINT, signal.SIGTERM):
        previous_handlers[signum] = signal.signal(signum, terminate)
    threads = [
        threading.Thread(target=gpu_worker, args=(gpu,), name=f"capx-gpu-{gpu}")
        for gpu in EXPECTED_GPUS
    ]
    mps = None
    try:
        if os.environ.get("CAPX_CUDA_MPS", "1") == "1" and not work.empty():
            mps = MpsPool(EXPECTED_GPUS, root / "mps")
            controller.base_environment = mps.environment(controller.base_environment)
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    finally:
        controller.terminate_children()
        for thread in threads:
            if thread.ident is not None:
                thread.join()
        if mps is not None:
            mps.close()
        for signum, handler in previous_handlers.items():
            signal.signal(signum, handler)
    complete = controller.finalize()
    if worker_errors:
        _write_json(root / "controller-errors.json", worker_errors)
    return 0 if complete and not worker_errors else 1


if __name__ == "__main__":
    if os.environ.get("ROBOLAB_BENCHMARK_ENTRY") != "1" and os.environ.get("ROBOLAB_ALLOW_LEGACY_LAUNCH") != "1":
        raise SystemExit("Legacy entry disabled. Use scripts/benchmark.py run --architecture aspire|capx; historical reproduction requires ROBOLAB_ALLOW_LEGACY_LAUNCH=1.")
    raise SystemExit(main())
