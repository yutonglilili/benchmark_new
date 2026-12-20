"""One backend dispatch for Benchmark agents and tool-free completions."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import signal
import sys
import threading
from contextlib import contextmanager
from functools import lru_cache
import yaml

ROOT = Path(__file__).resolve().parents[2]
PROFILES = ('harness_qwen', 'codex_deepseek')
# A checked-in GNU utility shared by isolation, independent of either model runtime.
NATIVE_LS = 'configs/harness/native/coreutils/ls'
NATIVE_LS_SOURCES = (NATIVE_LS, 'configs/harness/native/coreutils/manifest.json')


@lru_cache(maxsize=4)
def codex_version(executable):
    env = dict(os.environ, TOKIO_WORKER_THREADS="2", RAYON_NUM_THREADS="2")
    return subprocess.check_output([executable, '--version'], env=env, text=True, timeout=60).strip()


def verified_codex(model, env):
    executable = env.get('ROBOLAB_CODEX_EXECUTABLE') or model['executable']
    if executable == 'codex' and not env.get('ROBOLAB_CODEX_EXECUTABLE'):
        # The user's interactive CLI can update independently of the benchmark.
        pinned = Path.home() / '.local/share/robolab' / f"codex-{model['codex_version']}" / 'bin/codex'
        if pinned.is_file():
            executable = str(pinned.resolve())
    executable = shutil.which(executable, path=env.get('PATH'))
    if not executable:
        raise FileNotFoundError('Configured Codex executable is unavailable')
    version = codex_version(executable)
    if version.split()[-1] != model['codex_version']:
        raise ValueError('Codex version differs from the selected model profile')
    return executable, version


def resolve_model(settings):
    settings = copy.deepcopy(settings)
    profile = settings.pop('profile', None)
    overrides = settings.pop('overrides', {})
    if profile is None:
        return validate_context_config(settings)  # Also validate explicit resolved configs.
    if profile not in PROFILES:
        raise ValueError(f'Unknown model profile: {profile}')
    if not isinstance(overrides, dict) or overrides.keys() - set(PROFILES):
        raise ValueError('Model overrides must be keyed by a supported profile')
    settings = {**overrides.get(profile, {}), **settings}
    model = yaml.safe_load((ROOT / 'configs/models' / f'{profile}.yaml').read_text())
    unknown = settings.keys() - model.keys()
    if unknown:
        raise ValueError(f'Unknown model overrides: {sorted(unknown)}')
    model.update(settings)
    model['profile'] = profile
    return validate_context_config(model)


def validate_context_config(model):
    limit = model.get('auto_compact_token_limit')
    if model.get('provider')=='codex_cli':
        capacity=model.get('context_window')
        if type(capacity) is not int or capacity<=0:
            raise ValueError('Codex context_window must be a positive non-bool integer')
        if limit is None and not 0 < int(capacity * .8) < capacity:
            raise ValueError('default Codex compaction threshold must be positive and below context_window')
    if limit is not None:
        capacity = model.get('context_window')
        if type(capacity) is not int or type(limit) is not int or not 0 < limit < capacity:
            raise ValueError('auto_compact_token_limit must be a positive non-bool integer below context_window')
    return model


def model_route(model):
    return {key:model[key] for key in ('profile','provider','name','endpoints','codex_version') if key in model}


def agent_system_instructions(model):
    if model['provider'] == 'deepseek_harness':
        from .harness_native_tools import INSTRUCTIONS
    else:
        from .workspace_tools import SYSTEM_INSTRUCTIONS as INSTRUCTIONS
    return INSTRUCTIONS


def check_model_runtime(model, environment):
    if model['provider'] == 'deepseek_harness':
        from robolab.benchmark.deepseek_harness_agent import runtime_paths
        runtime_paths(environment)
    else:
        verified_codex(model, environment)
        if not environment.get(model['api_key_env']):
            raise ValueError(f"Set {model['api_key_env']} before starting the experiment")


@contextmanager
def _settle_on_signal(external):
    """Main-thread completion workers persist results before propagating stop.

    Campaign worker threads already receive the campaign's cancellation event.
    Only the owning process main thread may install signal handlers.
    """
    if threading.current_thread() is not threading.main_thread():
        yield external
        return
    event = threading.Event()
    received = []

    class Stop:
        def is_set(self):
            return event.is_set() or (external is not None and external.is_set())

    def stop(signum, _frame):
        received.append(signum)
        event.set()

    handlers = {s: signal.signal(s, stop) for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)}
    try:
        yield Stop()
    finally:
        for sig, handler in handlers.items():
            signal.signal(sig, handler)
    if received:
        raise KeyboardInterrupt(f'Model stopped by signal {received[0]}; response and usage saved')


def run_model_agent(*, model_config, **kwargs):
    with _settle_on_signal(kwargs.get('cancel_event')) as stop:
        return _run_model_agent(model_config=model_config, **{**kwargs, 'cancel_event': stop})


def _run_model_agent(*, model_config, **kwargs):
    if model_config['provider'] == 'deepseek_harness':
        from robolab.benchmark.deepseek_harness_agent import run_deepseek_harness_agent
        return run_deepseek_harness_agent(**kwargs)
    if model_config['provider'] == 'codex_cli':
        from robolab.benchmark.codex_runtime import run_codex_task
        executable, version = verified_codex(model_config, kwargs.get('environment') if kwargs.get('environment') is not None else os.environ)
        rc, payload = run_codex_task(model_config=model_config, executable=executable,
            runtime_metadata=dict(runtime_version=version,model_route=model_route(model_config)),**kwargs)
        return rc, payload
    raise ValueError('Unsupported model runtime')


def close_model_runtimes(model=None):
    # Only runtimes created/imported by this process can own sessions. Cleanup
    # must not install/import the unselected backend just to discover no jobs.
    providers = {model["provider"]} if model else {"codex_cli", "deepseek_harness"}
    for provider, module, closer in (
        ("deepseek_harness", "robolab.benchmark.deepseek_harness_agent", "close_harness_children"),
        ("codex_cli", "robolab.benchmark.codex_cli_agent", "close_codex_cli_sessions")):
        loaded = sys.modules.get(module)
        if provider in providers and loaded is not None:
            getattr(loaded, closer)()


def configured_model(environment=None):
    env = os.environ if environment is None else environment
    return json.loads(env['BENCHMARK_MODEL_CONFIG'])


HARNESS_ONLY = {
    "robolab/benchmark/deepseek_harness_agent.py", "robolab/benchmark/harness_native_tools.py",
    "robolab/benchmark/harness_runtime.mjs", "robolab/benchmark/harness_transport.mjs",
    "robolab/benchmark/harness_stage_clock.mjs", "robolab/benchmark/harness_native_tools.mjs",
}
CODEX_ONLY = {"robolab/benchmark/codex_cli_agent.py", "robolab/benchmark/codex_runtime.py"}


def backend_sources(model, deployment, sources):
    """Shared pool/budgets remain shared; only the selected transport is required."""
    harness = model["provider"] == "deepseek_harness"
    result = set(sources) - (CODEX_ONLY if harness else HARNESS_ONLY)
    result.update(NATIVE_LS_SOURCES)
    if not harness:
        result.update(CODEX_ONLY)
        return sorted(result)
    result.update(HARNESS_ONLY)
    result.update(("configs/harness/package.json", "configs/harness/package-lock.json",
        "configs/harness/packages/manifest.json", "configs/qwen/manifest.json", "configs/qwen/deployment.json",
        "requirements/qwen-runtime.txt"))
    result.update(str(p.relative_to(ROOT)) for p in (ROOT/"configs/qwen/vllm").rglob("*.py"))
    if not deployment.get("dsh"):
        raise ValueError("selected Harness backend requires deployment.dsh")
    modules = Path(deployment["dsh"]).resolve().parents[3]
    result.update(str(modules / "@deepseek-ai" / package / "lib/index.js") for package in (
        "dsh-tools", "dsh-fs-local", "dsh-tool-fs", "dsh-tool-fs-search", "dsh-subprocess-local",
        "dsh-bash-local", "dsh-shell-env", "dsh-jobs-local", "dsh-tool-jobs", "dsh-tool-bash", "dsh-attachment-local"))
    result.update(str(modules/name) for name in (
        "@deepseek-ai/dsh-compaction-basic/lib/index.js", "@deepseek-ai/dsh-compaction-basic/lib/types/types.d.ts",
        "@deepseek-ai/dsh-compaction-basic/lib/types/region.d.ts", "@deepseek-ai/dsh-llm/lib/types/types.d.ts",
        "@deepseek-ai/dsh-llm-pi-ai/lib/index.js", "@earendil-works/pi-ai/dist/api/simple-options.js",
        "openai/client.js", "openai/client.mjs"))
    return sorted(result)


def backend_environment(model, deployment):
    native = {"ROBOLAB_NATIVE_LS": str(ROOT / NATIVE_LS)}
    if model["provider"] == "codex_cli":
        return native
    return dict(ASPIRE_DSH_BIN=deployment["dsh"], HARNESS_DSH_BIN=deployment["dsh"],
        HARNESS_BASE_URL=model["endpoints"][0], DSH_QWEN_THINKING_BUDGET=str(model.get("thinking_budget",0)),
        QWEN_MAX_TOKENS=str(model["max_tokens"]), QWEN_CONTEXT_WINDOW=str(model["context_window"]),
        **native)
