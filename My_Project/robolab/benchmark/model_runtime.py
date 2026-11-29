"""One backend dispatch for Benchmark agents and tool-free completions."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import signal
import threading
from contextlib import contextmanager
from functools import lru_cache
import yaml

ROOT = Path(__file__).resolve().parents[2]
PROFILES = ('harness_qwen', 'codex_deepseek')


@lru_cache(maxsize=4)
def codex_version(executable):
    return subprocess.check_output([executable, '--version'], text=True, timeout=10).strip()


def verified_codex(model, env):
    executable = env.get('ROBOLAB_CODEX_EXECUTABLE') or model['executable']
    if not shutil.which(executable):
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
        return settings  # Explicit inline configs remain useful for controlled checks.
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
    return model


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
        rc, payload = run_codex_task(model_config=model_config, executable=executable, **kwargs)
        payload['runtime_version'] = version
        from robolab.benchmark.model_policy import _json
        _json(Path(kwargs['response_path']), payload)
        return rc, payload
    raise ValueError('Unsupported model runtime')


def close_model_runtimes():
    from robolab.benchmark.deepseek_harness_agent import close_harness_children
    from robolab.benchmark.codex_cli_agent import close_codex_cli_sessions
    close_harness_children()
    close_codex_cli_sessions()


def configured_model(environment=None):
    env = os.environ if environment is None else environment
    return json.loads(env['BENCHMARK_MODEL_CONFIG'])
