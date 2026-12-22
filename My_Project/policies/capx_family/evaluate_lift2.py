#!/usr/bin/env python3
"""Run the native CaP-X trial loop on a RoboLab Lift2 task file."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import traceback
import types
from datetime import datetime
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
CAPX_ROOT = PROJECT_ROOT / "policies" / "cap-x"
for path in (PROJECT_ROOT, CAPX_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))


def _install_minimal_capx_packages() -> None:
    """Avoid importing simulator/API families that this Lift2 adapter never uses.

    CaP-X eagerly imports every built-in simulator from ``capx.envs`` and every
    built-in robot API from ``capx.integrations``.  That is useful for its native
    benchmark launcher, but it also pulls Robosuite, LIBERO, local PyRoKi/JAX,
    and real-Franka visualization dependencies into the Isaac/RoboLab process.
    This launcher registers its simulator and sole API explicitly, so namespace
    packages are sufficient and keep the RoboLab environment dependency-minimal.
    """

    package_paths = {
        "capx.envs.simulators": CAPX_ROOT / "capx" / "envs" / "simulators",
        "capx.integrations": CAPX_ROOT / "capx" / "integrations",
    }
    for package_name, package_path in package_paths.items():
        if package_name in sys.modules:
            continue
        package = types.ModuleType(package_name)
        package.__package__ = package_name
        package.__path__ = [str(package_path)]
        sys.modules[package_name] = package


_install_minimal_capx_packages()


def _existing_file(value: str) -> str:
    path = Path(value).expanduser()
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"file does not exist: {value}")
    return str(path.resolve())


DEFAULT_MODEL = "gpt-5.5"
DEFAULT_SERVER_URL = "http://127.0.0.1:8110/chat/completions"
# Default to the currently deployed local service.  Cloud DashScope remains
# selectable by setting QWEN_BASE_URL and DASHSCOPE_API_KEY.
QWEN_DEFAULT_MODEL = "Qwen3.8-27B"
QWEN_DEFAULT_BASE_URL = "http://127.0.0.1:8000/v1"


def _qwen_chat_completions_url(base_url: str) -> str:
    """Convert DashScope's documented ``/v1`` base URL to a POST endpoint."""

    endpoint = base_url.rstrip("/")
    if endpoint.endswith("/chat/completions"):
        return endpoint
    return f"{endpoint}/chat/completions"


def _configure_cli_provider_defaults() -> None:
    """Resolve provider-specific defaults before output paths and Isaac start."""

    if args_cli.model_provider == "qwen":
        args_cli.model = (
            args_cli.model
            or os.environ.get("QWEN_MODEL")
            or QWEN_DEFAULT_MODEL
        )
        qwen_base_url = (
            args_cli.server_url
            or os.environ.get("QWEN_BASE_URL")
            or os.environ.get("DASHSCOPE_BASE_URL")
            or QWEN_DEFAULT_BASE_URL
        )
        args_cli.server_url = _qwen_chat_completions_url(qwen_base_url)
        args_cli.api_key = args_cli.api_key or os.environ.get(
            "DASHSCOPE_API_KEY"
        ) or os.environ.get("QWEN_API_KEY")
        # API keys are required by DashScope but commonly omitted by a local
        # vLLM/OpenAI-compatible server (for example power3:8000).  The
        # transport adds Authorization only when a key is actually supplied.
        return

    args_cli.model = args_cli.model or DEFAULT_MODEL
    args_cli.server_url = args_cli.server_url or DEFAULT_SERVER_URL


parser = argparse.ArgumentParser(description="Evaluate CaP-X on one RoboLab Lift2 task.")
parser.add_argument("--task-file", type=_existing_file, required=True)
parser.add_argument(
    "--code-file",
    type=_existing_file,
    default=None,
    help=(
        "Execute this hand-written Python program instead of querying the LLM. "
        "The program runs with the task's normal injected tool API."
    ),
)
parser.add_argument(
    "--config-path",
    type=_existing_file,
    default=str(Path(__file__).with_name("lift2_capx.yaml")),
)
parser.add_argument(
    "--service-config",
    type=_existing_file,
    default=str(PROJECT_ROOT / "configs/agent_tools/services.yaml"),
)
parser.add_argument(
    "--model",
    default=None,
    help="Model name. Qwen mode defaults to QWEN_MODEL or Qwen3.8-27B.",
)
parser.add_argument(
    "--model-provider",
    choices=("codex_cli", "chat_completions", "qwen"),
    default="codex_cli",
    help=(
        "Model transport. qwen uses DashScope's OpenAI-compatible endpoint; "
        "codex_cli uses the isolated Codex channel."
    ),
)
parser.add_argument(
    "--server-url",
    default=None,
    help="Chat Completions URL; Qwen mode accepts its documented /v1 base URL.",
)
parser.add_argument(
    "--api-key",
    default=None,
    help="API key override. Prefer DASHSCOPE_API_KEY in the environment.",
)
parser.add_argument(
    "--visual-differencing-model",
    default=None,
    help="VDM model; defaults to --model.",
)
parser.add_argument(
    "--visual-differencing-server-url",
    default=None,
    help="VDM endpoint; defaults to --server-url.",
)
parser.add_argument(
    "--ensemble-mode",
    choices=("off", "single", "multi"),
    default="single",
    help="off generates once without synthesis. single uses 9 samples from one model. multi uses 3x3.",
)
parser.add_argument(
    "--ensemble-models",
    nargs="+",
    default=None,
    help="Three candidate model names for --ensemble-mode multi.",
)
parser.add_argument(
    "--ensemble-synthesis-model",
    default=None,
    help="Synthesis model for --ensemble-mode multi; defaults to --model.",
)
parser.add_argument("--temperature", type=float, default=1.0)
parser.add_argument("--max-tokens", type=int, default=20480)
parser.add_argument("--reasoning-effort", default="low")
parser.add_argument(
    "--max-trial-attempts",
    type=int,
    default=None,
    help="Maximum timeout attempts per trial; use 1 to disable timeout retries.",
)
parser.add_argument("--total-trials", type=int, default=None)
parser.add_argument(
    "--instance-ids",
    type=int,
    nargs="+",
    default=None,
    help=(
        "Ordered Lift2 instance IDs. CaP-X trial N resets instance_ids[N-1]; "
        "the list length determines trials unless --total-trials is given."
    ),
)
parser.add_argument("--output-dir", default=None)
parser.add_argument(
    "--preflight-report",
    type=Path,
    default=None,
    help=(
        "Path for the shared CaP-X/ASPIRE Tool API consistency report. "
        "Defaults to preflight_report.json in the final run directory."
    ),
)
parser.add_argument("--instruction-type", default="default")
parser.add_argument("--seed-file", type=_existing_file, default=None, help="Offline benchmark seed manifest JSON")
parser.add_argument("--seed-id", type=int, default=None, help="Seed id to replay in the single evaluation environment")
parser.add_argument("--registration-decimation", type=int, default=8)
parser.add_argument("--renderer", choices=("realtime", "pathtracing"), default="realtime")
parser.add_argument("--rendering-type", choices=("performance", "balanced", "quality"), default=None)
parser.add_argument("--debug", action="store_true")
parser.add_argument(
    "--evaluation-mode",
    choices=("fast", "diagnostic", "full"),
    default="fast",
    help="Output recording profile only; does not change agent observations or tools.",
)
parser.add_argument(
    "--record-video",
    action=argparse.BooleanOptionalAction,
    default=True,
    help="Persist operator-facing MP4 files; independent of agent observations.",
)
parser.add_argument(
    "--record-agent-evidence",
    action=argparse.BooleanOptionalAction,
    default=True,
    help=(
        "Persist the RGB-D evidence tree consumed by ASPIRE repair/evolution. "
        "CaP-X does not read this tree during its native multi-turn loop."
    ),
)

# Prime the process-local version cache before the simulator starts its
# threads. The first visual query must not spawn a version probe mid-trial.
if os.environ.get("CAPX_BOUNDED_ROUNDS") == "1" and os.environ.get("BENCHMARK_MODEL_CONFIG"):
    from robolab.benchmark.model_runtime import configured_model, verified_codex
    launch_model = configured_model()
    if launch_model["provider"] == "codex_cli":
        print("[CAP-X] Verified", verified_codex(launch_model, os.environ)[1])

# Importing and launching Isaac must precede the RoboLab and CaP-X runtime imports.
import cv2  # noqa: E402, F401
# Kit's bundled Warp 1.7.1 cannot resolve cuDeviceGetUuid on driver 580.
# Load the tested wheel before Kit adds its extension paths. Keep its JIT
# artifacts separate from those produced by the bundled version.
warp_root = Path.home() / ".local/share/robolab/warp-1.8.1"
if os.environ.get("CAPX_BOUNDED_ROUNDS") == "1" and warp_root.is_dir():
    sys.path.insert(0, str(warp_root))
    try:
        import warp
    finally:
        sys.path.pop(0)
    if warp.__version__ != "1.8.1":
        raise RuntimeError(f"Unexpected CAP-X Warp version {warp.__version__}")
    if os.environ.get("WARP_CACHE_PATH"):
        cache = Path(os.environ["WARP_CACHE_PATH"]).with_name("isaac-5.0-warp-1.8.1")
        cache.mkdir(parents=True, exist_ok=True)
        os.environ["WARP_CACHE_PATH"] = str(cache)
    print(f"[CAP-X] Warp {warp.__version__} loaded from {warp.__file__}")
from isaaclab.app import AppLauncher  # noqa: E402

AppLauncher.add_app_launcher_args(parser)
args_cli, unknown_args = parser.parse_known_args()
if unknown_args:
    parser.error("Unrecognized arguments: " + " ".join(unknown_args))
_configure_cli_provider_defaults()
if (args_cli.seed_file is None) != (args_cli.seed_id is None):
    parser.error("--seed-file and --seed-id must be provided together")
if args_cli.seed_file is not None and args_cli.total_trials not in (None, 1):
    parser.error("seed replay currently supports exactly one trial; omit --total-trials or use --total-trials 1")
if args_cli.seed_file is not None and args_cli.total_trials is None:
    args_cli.total_trials = 1
if args_cli.seed_file is not None and args_cli.instance_ids is None:
    args_cli.instance_ids = [int(args_cli.seed_id)]
if args_cli.instance_ids is not None:
    if len(set(args_cli.instance_ids)) != len(args_cli.instance_ids):
        parser.error("--instance-ids must not contain duplicates")
    if (
        args_cli.total_trials is not None
        and args_cli.total_trials != len(args_cli.instance_ids)
    ):
        parser.error(
            "--total-trials must equal the number of --instance-ids "
            f"({args_cli.total_trials} != {len(args_cli.instance_ids)})"
        )
    args_cli.total_trials = len(args_cli.instance_ids)
args_cli.enable_cameras = True

# Direct Lift2 agent runs use the same protocol as the benchmark controller.
# Keep manual programs and trajectory replay on their own execution paths.
if args_cli.code_file is None and not os.environ.get("CAPX_REPLAY_SOURCE"):
    from robolab.benchmark.unified import capx_protocol, capx_trial_environment

    # The controller already resolved the protocol for every worker. Only a
    # standalone invocation should read configuration again at seed startup.
    if os.environ.get("ROBOLAB_BENCHMARK_ENTRY") != "1":
        os.environ.update(capx_trial_environment(capx_protocol(args_cli.task_file)))
    if os.environ.get("ENSEMBLE_MODE") == "off":
        args_cli.ensemble_mode = "off"
    args_cli.max_trial_attempts = int(os.environ["CAPX_MAX_TRIAL_ATTEMPTS"])

# A schema-v2 seed is a complete immutable USD, not a pose patch.  Resolve and
# verify it before importing the task module or registering its scene class.
RESOLVED_SEED_SCENE: Path | None = None
if args_cli.seed_file is not None:
    from robolab.benchmark import resolve_seed_scene

    RESOLVED_SEED_SCENE = resolve_seed_scene(args_cli.seed_file, args_cli.seed_id)
if RESOLVED_SEED_SCENE is None:
    os.environ.pop("ROBOLAB_TASK_SCENE_USD", None)
else:
    os.environ["ROBOLAB_TASK_SCENE_USD"] = str(RESOLVED_SEED_SCENE)


def _static_task_agent_tools(task_file: str) -> tuple[str, ...]:
    """Read a literal task allowlist before Isaac is launched."""

    from policies.capx_family.tool_profile import CAPX_LIFT2_PROFILE
    from robolab.agent_tools import (
        create_default_registry,
        read_literal_agent_tools,
        resolve_tool_selection,
    )

    return resolve_tool_selection(
        read_literal_agent_tools(task_file),
        CAPX_LIFT2_PROFILE,
        create_default_registry(),
    )


# Fail closed on the exact task/profile selection before AppLauncher starts Isaac.
TASK_TOOL_IDS = _static_task_agent_tools(args_cli.task_file)


def _safe_output_component(value: str) -> str:
    """Convert a model/task label into one filesystem path component."""

    component = re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._-")
    return component or "unnamed"


def _resolve_output_dirs() -> tuple[Path, Path]:
    """Return CaP-X's input path and its final artifact root.

    CaP-X's native runner inserts the model name immediately before the last
    component of ``output_dir``.  RoboLab does not.  Compute that transformation
    here so RoboLab can target the same *final* path from environment creation
    onward instead of creating a second sibling directory.
    """

    if args_cli.output_dir:
        capx_base_dir = Path(args_cli.output_dir).expanduser().resolve()
    else:
        task_dir = f"capx_{_safe_output_component(Path(args_cli.task_file).stem)}"
        run_dir = f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        from robolab.benchmark.storage import OUTPUT_ROOT
        capx_base_dir = (OUTPUT_ROOT / task_dir / run_dir).resolve()

    # Keep this identical to capx.envs.runner._setup_output_dir().
    # Hand-written runs are not associated with an LLM.  Keep their artifacts
    # under an explicit ``manual`` namespace instead of the evaluator's model
    # default (currently google/gemini-3.1-pro-preview).
    model_dir = "manual" if args_cli.code_file is not None else str(args_cli.model).replace("/", "_")
    final_run_dir = capx_base_dir.parent / model_dir / capx_base_dir.name
    return capx_base_dir, final_run_dir.resolve()


# Resolve this before importing RoboLab.  ``robolab.constants`` reads
# LYT_OUTPUT_DIR at import time, while CaP-X reads CAPX_OUTPUT_DIR from YAML.
# CaP-X receives CAPX_BASE_OUTPUT_DIR and transforms it to RUN_OUTPUT_DIR;
# RoboLab writes directly to RUN_OUTPUT_DIR.  Both therefore converge on the
# same physical directory after CaP-X's native model-name insertion.
CAPX_BASE_OUTPUT_DIR, RUN_OUTPUT_DIR = _resolve_output_dirs()
if not os.environ.get('ROBOLAB_EXPERIMENT_STORAGE_DIR'):
    from robolab.benchmark.storage import output_path, storage_environment, prepare_storage
    args_cli.output_dir = str(output_path(CAPX_BASE_OUTPUT_DIR))
    CAPX_BASE_OUTPUT_DIR, RUN_OUTPUT_DIR = _resolve_output_dirs()
    os.environ.update(prepare_storage(storage_environment(CAPX_BASE_OUTPUT_DIR)))
RUN_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
args_cli.output_dir = str(CAPX_BASE_OUTPUT_DIR)
os.environ["CAPX_OUTPUT_DIR"] = str(CAPX_BASE_OUTPUT_DIR)
os.environ["LYT_OUTPUT_DIR"] = str(RUN_OUTPUT_DIR)
os.environ["LYT_EVALUATION_MODE"] = args_cli.evaluation_mode
os.environ["CAPX_PROVIDER_ARTIFACT_DIR"] = str(
    RUN_OUTPUT_DIR / "provider_invocations"
)
print(f"[RoboLab/CaP-X] Unified output directory: {RUN_OUTPUT_DIR}")
print(f"[RoboLab/CaP-X] Evaluation output mode: {args_cli.evaluation_mode}")
profile = {
    "evaluation_mode": args_cli.evaluation_mode,
    "agent_observation_cameras": [
        "head_camera",
        "left_wrist_camera",
        "right_wrist_camera",
    ],
    "record_video": bool(args_cli.record_video),
    "recorded_video_cameras": ([
        "head_camera",
        "left_wrist_camera",
        "right_wrist_camera",
        *(["over_shoulder_left_camera", "egocentric_mirrored_camera"] if args_cli.evaluation_mode == "full" else []),
    ] if args_cli.record_video else []),
    "tool_trace_level": args_cli.evaluation_mode,
    "debug_artifacts": args_cli.evaluation_mode in {"diagnostic", "full"},
    "third_person_video": bool(
        args_cli.record_video and args_cli.evaluation_mode == "full"
    ),
    "agent_evidence": bool(args_cli.record_agent_evidence),
    "visual_feedback_files": False,
}
(RUN_OUTPUT_DIR / "evaluation_profile.json").write_text(
    json.dumps(profile, indent=2, sort_keys=True) + "\n",
    encoding="utf-8",
)

from policies.agent_tool_preflight import write_agent_preflight_report  # noqa: E402

PREFLIGHT_REPORT_PATH = (
    RUN_OUTPUT_DIR / "preflight_report.json"
    if args_cli.preflight_report is None
    else args_cli.preflight_report.expanduser().resolve()
)
write_agent_preflight_report(
    PREFLIGHT_REPORT_PATH,
    task_file=args_cli.task_file,
    service_config=args_cli.service_config,
    model=args_cli.model,
    evaluation_mode=args_cli.evaluation_mode,
    instance_ids=args_cli.instance_ids,
)
print(f"[RoboLab/CaP-X] Tool API preflight: {PREFLIGHT_REPORT_PATH}")

from robolab.eval.runtime_setup import evaluation_app_startup, evaluation_kit_args
args_cli.kit_args = evaluation_kit_args(args_cli.kit_args)
with evaluation_app_startup():
    app_launcher = AppLauncher(args_cli)
simulation_app = app_launcher.app


def _resolve_instruction(task_class: type, variant: str) -> str:
    instruction = getattr(task_class, "instruction", "Complete the task.")
    if isinstance(instruction, dict):
        if variant not in instruction:
            available = ", ".join(sorted(instruction))
            raise KeyError(f"Instruction variant {variant!r} not found; available: {available}")
        instruction = instruction[variant]
    return str(instruction)


def _task_agent_tools(task_class: type) -> tuple[str, ...]:
    configured = getattr(task_class, "agent_tools", None)
    if configured is None:
        raise ValueError(
            f"{task_class.__name__} must declare agent_tools explicitly; "
            "the Lift2 evaluator does not expose every robot capability by default"
        )
    if isinstance(configured, str):
        raise TypeError("task agent_tools must be a sequence, not one string")
    names = tuple(configured)
    if not names:
        raise ValueError("task agent_tools cannot be empty")
    if len(set(names)) != len(names):
        raise ValueError(f"task agent_tools contains duplicates: {names}")
    if names != TASK_TOOL_IDS:
        raise ValueError(
            "Imported task agent_tools differs from the pre-launch static selection"
        )
    return names


def _write_task_capx_config(config_path: str, tool_ids: tuple[str, ...]) -> str:
    """Write a run-local CaP-X config with the task's API allowlist."""

    from omegaconf import OmegaConf

    config = OmegaConf.load(config_path)
    if config.env.cfg.prompt is None:
        from robolab.eval.lift2_prompt import CAPX_CODE_PROMPT
        config.env.cfg.prompt = CAPX_CODE_PROMPT
    config.env.cfg.apis = ["Lift2ToolPoolApi"]
    config.benchmark_task_name = Path(args_cli.task_file).stem
    config.benchmark_seed_file = args_cli.seed_file
    config.benchmark_seed_id = args_cli.seed_id
    config.benchmark_seed_scene = (
        None if RESOLVED_SEED_SCENE is None else str(RESOLVED_SEED_SCENE)
    )
    config.model_provider = args_cli.model_provider
    config.model_account_channel = os.environ.get(
        "CAPX_ACCOUNT_CHANNEL", "unspecified"
    )
    config.reasoning_effort = args_cli.reasoning_effort
    config.max_tokens = args_cli.max_tokens
    config.evolve_skill_library = False
    config.skill_library_path = None
    config.record_video = bool(args_cli.record_video)
    config.use_parallel_ensemble = args_cli.ensemble_mode != "off"
    config.use_multimodel = args_cli.ensemble_mode == "multi"
    if args_cli.code_file is None and not os.environ.get("CAPX_REPLAY_SOURCE"):
        image_mode = os.environ["CAPX_IMAGE_MODE"]
        config.use_visual_feedback = image_mode == "direct"
        config.feedback_cameras = list(filter(None, os.environ["CAPX_FEEDBACK_CAMERAS"].split(",")))
        config.use_img_differencing = image_mode == "difference"
        config.use_video_differencing = False
        if config.feedback_cameras and "lift2.get_env_observation@1" not in tool_ids:
            parser.error("Camera feedback requires the task's public get_env_observation API")
    # CaP-X consumes these images from memory during the same trial. Separate
    # PNG copies are operator diagnostics and duplicate prompt/input records.
    config.save_visual_feedback_artifacts = False
    if args_cli.total_trials is not None:
        config.trials = args_cli.total_trials
    if args_cli.code_file is not None:
        # Reuse CaP-X's normal oracle-code execution path.  This keeps the
        # simulator, API registry, reward, traces, and video handling exactly
        # the same as an agent run, while replacing only the LLM query.
        code_path = Path(args_cli.code_file).expanduser().resolve()
        code = code_path.read_text(encoding="utf-8")
        if not code.strip():
            parser.error(f"--code-file is empty: {code_path}")
        config.env.cfg.oracle_code = code
        config.use_oracle_code = True
        # A hand-written run is a single fixed program.  Do not ask the model
        # for a regeneration/finish decision after executing it.
        config.env.cfg.multi_turn_prompt = None
        config.use_parallel_ensemble = False
        # Manual execution must not invoke the VLM used for initial image
        # differencing; otherwise a code-only run still makes a gpt-5.4 query.
        config.use_visual_feedback = False
        config.use_img_differencing = False
        config.use_video_differencing = False
        # Manual benchmark programs need read-only access to the low-level
        # session for timing evidence.  This flag is enabled only for a
        # hand-written program and never for an evaluated agent program.
        config.env.cfg.expose_backend_globals = True
        print(f"[RoboLab/CaP-X] Manual code: {code_path}")
    if "api_servers" in config:
        del config["api_servers"]
    output_path = RUN_OUTPUT_DIR / "capx_task_config.yaml"
    OmegaConf.save(config=config, f=output_path, resolve=False)
    print(f"[RoboLab/CaP-X] Agent tools: {', '.join(tool_ids)}")
    print(f"[RoboLab/CaP-X] Task-specific config: {output_path}")
    return str(output_path)


def _register_model_capabilities(model: str) -> None:
    """Map provider-local model aliases to CaP-X capability lists.

    RightCode requires the outbound model name ``gpt-5.4``, while CaP-X
    registers the same model as ``openai/gpt-5.4``. Keep the outbound name
    unchanged, but let CaP-X know that this alias supports visual input.
    """

    from capx.llm.client import GPT_MODELS, VLM_MODELS

    if model in {"gpt-5.5", "openai/gpt-5.5"}:
        if model not in GPT_MODELS:
            GPT_MODELS.append(model)
        if model not in VLM_MODELS:
            VLM_MODELS.append(model)
        return

    # DashScope model IDs are not prefixed with ``openai/``.  Qwen's
    # compatible endpoint accepts the same multimodal message shape used by
    # CaP-X, so register the selected alias before trial.py validates the
    # image-differencing model.
    if model.casefold().startswith("qwen") or model == 'deepseek-flash':
        if model not in VLM_MODELS:
            VLM_MODELS.append(model)
        return

    if model in VLM_MODELS:
        return

    canonical_model = f"openai/{model}"
    if canonical_model in VLM_MODELS:
        VLM_MODELS.append(model)
        print(
            f"[RoboLab/CaP-X] Registered VLM alias: "
            f"{model!r} -> {canonical_model!r}"
        )


def _configure_model_provider() -> None:
    """Bind CaP-X model calls to the selected transport before trial imports."""

    if args_cli.model_provider != "codex_cli":
        if args_cli.model_provider == "qwen":
            print(
                "[RoboLab/CaP-X] Model provider: qwen "
                f"(DashScope OpenAI-compatible endpoint; model={args_cli.model})"
            )
        return
    if not os.environ.get('BENCHMARK_MODEL_CONFIG'):
        parser.error('Codex API runs require the shared Benchmark config; use scripts/benchmark.sh')
    os.environ['CAPX_AGENT_PROVIDER'] = 'codex_cli'



def _configure_ensemble() -> bool:
    """Configure CaP-Agent0's paper-defined 1M or 3M candidate sampling."""

    if args_cli.ensemble_mode == "off":
        print("[RoboLab/CaP-X] Single generation per round, synthesis disabled")
        return False

    import capx.llm.client as client

    use_multimodel = args_cli.ensemble_mode == "multi"
    synthesis_model = args_cli.model
    if use_multimodel and args_cli.ensemble_synthesis_model:
        synthesis_model = args_cli.ensemble_synthesis_model
    if use_multimodel:
        models = args_cli.ensemble_models or [
            "google/gemini-3.1-pro-preview",
            "anthropic/claude-opus-4-5",
            "openai/gpt-5.4",
        ]
        if len(models) != 3:
            parser.error("--ensemble-mode multi requires exactly three --ensemble-models")
        client.ENSEMBLE_CONFIGS[:] = [
            (model, [0.1, 0.5, 0.9]) for model in models
        ]

        native_query_model_ensemble = client.query_model_ensemble

        def configured_query_model_ensemble(
            query_args,
            prompt,
            is_multiturn=False,
        ):
            return native_query_model_ensemble(
                query_args,
                prompt,
                synthesis_model=synthesis_model,
                is_multiturn=is_multiturn,
            )

        client.query_model_ensemble = configured_query_model_ensemble
        client._query_model_ensemble = configured_query_model_ensemble
        print(
            "[RoboLab/CaP-X] Ensemble: 3M (3 models x 3 temperatures): "
            + ", ".join(models)
        )
    else:
        print(
            f"[RoboLab/CaP-X] Ensemble: 1M "
            f"({args_cli.model}, 9 temperatures 0.1..0.9)"
        )
    print(f"[RoboLab/CaP-X] Ensemble synthesis model: {synthesis_model}")
    return use_multimodel


def main() -> None:
    # Must happen before capx.envs.trial imports VLM_MODELS.
    _register_model_capabilities(args_cli.model)
    visual_differencing_model = args_cli.visual_differencing_model or args_cli.model
    visual_differencing_server_url = (
        args_cli.visual_differencing_server_url or args_cli.server_url
    )
    _register_model_capabilities(visual_differencing_model)
    _configure_model_provider()
    use_multimodel = _configure_ensemble()

    from capx.envs.launch import LaunchArgs, main as run_capx

    from capx.integrations.base_api import register_api
    from capx.integrations.lift2.control import Lift2ToolPoolApi
    from capx.envs.simulators.lift2_robolab import configure_tool_session
    import robolab.constants as robolab_constants
    from robolab.core.runtime import configure_lift2_runtime
    from robolab.core.task.task_utils import load_task_from_file
    from robolab.registrations.full_scene import register_full_scene_envs

    # Set the live global as well as LYT_OUTPUT_DIR.  This also covers the case
    # where an IsaacLab dependency imported robolab.constants before main().
    robolab_constants.set_output_dir(str(RUN_OUTPUT_DIR))

    task_file = str(Path(args_cli.task_file).resolve())
    task_class = load_task_from_file(task_file)
    if args_cli.seed_file is not None:
        from robolab.benchmark import load_seed_manifest, validate_seed_for_task
        seed_manifest = load_seed_manifest(args_cli.seed_file)
        manifest_task_name = seed_manifest.get("task_name")
        expected_task_name = Path(task_file).stem
        if (
            seed_manifest.get("schema_version") == 2
            and (
                not isinstance(manifest_task_name, str)
                or manifest_task_name.casefold() != expected_task_name.casefold()
            )
        ):
            raise ValueError(
                f"seed manifest task_name mismatch: {manifest_task_name!r} "
                f"!= {expected_task_name!r}"
            )
        task_scene = getattr(task_class, "SCENE_PATH", None)
        if task_scene is None:
            task_scene = getattr(task_class, "scene_path", None)
        if task_scene is None:
            # Task modules conventionally expose SCENE_PATH; defer scene
            # validation when a custom task has no such declaration.
            print("[benchmark-seed] warning: task has no SCENE_PATH; skipping scene path check")
        else:
            validate_seed_for_task(args_cli.seed_file, args_cli.seed_id, task_scene=task_scene)
        print(f"[benchmark-seed] validated seed_id={args_cli.seed_id} from {args_cli.seed_file}")
    task_tool_ids = _task_agent_tools(task_class)
    if os.environ.get('ROBOLAB_TRIAL_RECEIPT'):
        from robolab.benchmark.frozen_skills import install
        from robolab.agent_tools import create_default_registry
        from robolab.benchmark.skill_evidence import read, digest
        receipt = read(os.environ['ROBOLAB_TRIAL_RECEIPT'])
        if args_cli.seed_id!=receipt['seed'] or digest(RESOLVED_SEED_SCENE)!=receipt['scene_sha256']:
            raise ValueError('Frozen episode mismatch')
        registry = create_default_registry()
        install(task_class,task_tool_ids,[registry.definition(i).spec.public_name for i in task_tool_ids])
    generated = register_full_scene_envs(
        task=task_file,
        action_mode="joint_position",
        decimation=args_cli.registration_decimation,
        evaluation_mode=args_cli.evaluation_mode,
    )
    env_cfg_type = generated[Path(task_file).stem]

    object_prim_paths = getattr(task_class, "object_prim_paths", {})
    if not isinstance(object_prim_paths, dict):
        raise TypeError("task object_prim_paths must be a mapping")
    configure_lift2_runtime(
        env_cfg_type,
        device=args_cli.device,
        instruction_type=args_cli.instruction_type,
        renderer=args_cli.renderer,
        rendering_mode=args_cli.rendering_type,
        evaluation_mode=args_cli.evaluation_mode,
        dynamic_object_names=tuple(object_prim_paths),
        dynamic_object_prim_paths=tuple(object_prim_paths.values()),
    )
    configure_tool_session(
        task_tool_ids,
        service_config=args_cli.service_config,
        output_dir=str(RUN_OUTPUT_DIR),
        device=args_cli.device,
        evaluation_mode=args_cli.evaluation_mode,
        record_agent_evidence=args_cli.record_agent_evidence,
        instance_ids=(
            None
            if args_cli.instance_ids is None
            else tuple(args_cli.instance_ids)
        ),
        preflight_report=str(PREFLIGHT_REPORT_PATH),
        seed_file=args_cli.seed_file,
        seed_id=args_cli.seed_id,
    )
    register_api("Lift2ToolPoolApi", Lift2ToolPoolApi)

    os.environ["CAPX_TASK_INSTRUCTION"] = _resolve_instruction(
        task_class, args_cli.instruction_type
    )
    task_config_path = _write_task_capx_config(
        args_cli.config_path,
        task_tool_ids,
    )
    # Re-assert instead of using setdefault so a stale shell variable from a
    # previous evaluation cannot redirect only the CaP-X half of this run.
    os.environ["CAPX_OUTPUT_DIR"] = str(CAPX_BASE_OUTPUT_DIR)
    os.environ["LYT_OUTPUT_DIR"] = str(RUN_OUTPUT_DIR)

    capx_args = LaunchArgs(
        config_path=task_config_path,
        server_url=args_cli.server_url,
        # Keep CaP-X's model-directory insertion synchronized with the
        # run-local directory chosen above.  Manual programs are not tied to
        # the evaluator's default Gemini label.
        model="manual" if args_cli.code_file is not None else args_cli.model,
        temperature=args_cli.temperature,
        max_tokens=args_cli.max_tokens,
        max_trial_attempts=args_cli.max_trial_attempts,
        reasoning_effort=args_cli.reasoning_effort,
        api_key=args_cli.api_key,
        visual_differencing_model=visual_differencing_model,
        visual_differencing_model_server_url=visual_differencing_server_url,
        visual_differencing_model_api_key=args_cli.api_key,
        use_parallel_ensemble=args_cli.code_file is None and args_cli.ensemble_mode != "off",
        use_multimodel=use_multimodel,
        total_trials=args_cli.total_trials,
        num_workers=1,
        output_dir=args_cli.output_dir,
        debug=args_cli.debug,
    )
    run_capx(capx_args)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"\033[96m[RoboLab/CaP-X] Terminated with error: {error}\033[0m")
        traceback.print_exc()
        raise
    finally:
        simulation_app.close()
