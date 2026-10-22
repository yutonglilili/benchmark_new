"""Compose an experimental model profile over an unchanged benchmark config."""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
import tempfile

import yaml

from robolab.benchmark.unified import ROOT, environment, resolve

HERE = Path(__file__).resolve().parent
DEFAULT_CONFIG = HERE / 'config.yaml'


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def resolve_trial(path=DEFAULT_CONFIG, *, backend=None, gpus=None):
    path = Path(path).resolve(strict=True)
    spec = yaml.safe_load(path.read_text())
    required = {'schema_version', 'benchmark_config', 'fix_source', 'task_ids',
                'model_backend', 'model_backends'}
    if (not isinstance(spec, dict) or not required <= spec.keys()
            or spec.keys() - required - {'runtime_overrides', 'services_overrides', 'task_source_revisions'}
            or spec['schema_version'] != 1):
        raise ValueError('unsupported experimental backend configuration')
    backend = backend or spec['model_backend']
    if backend not in ('qwen', 'codex'):
        raise ValueError('model backend must be qwen or codex')
    if set(spec['model_backends']) != {'qwen', 'codex'}:
        raise ValueError('configure exactly the qwen and codex model profiles')
    base_path = (ROOT / spec['benchmark_config']).resolve(strict=True)
    base = yaml.safe_load(base_path.read_text())
    for section in ('runtime', 'services'):
        overrides = spec.get(section + '_overrides', {})
        if not isinstance(overrides, dict) or overrides.keys() - base[section].keys():
            raise ValueError('unknown ' + section + ' override')
        base[section].update(overrides)
    # Validate the shared task/method/runtime settings with the original resolver.
    # The Qwen profile is still validated by its original model validator.
    qwen = spec['model_backends']['qwen']
    if not isinstance(qwen, dict) or qwen.keys() - base['model'].keys():
        raise ValueError('unknown Qwen model override')
    base['model'].update(qwen)
    from robolab.benchmark.storage import runtime_root
    temporary_root = runtime_root() / 'configuration-tmp'
    temporary_root.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(prefix='ours-backend-config-', dir=temporary_root) as directory:
        composed = Path(directory) / 'benchmark.yaml'
        composed.write_text(yaml.safe_dump(base))
        cfg = resolve(composed, 'ours', tasks=spec['task_ids'],
                      gpus=[[gpu] for gpu in gpus] if gpus is not None else None)
    if (cfg['ours']['inner_mode'] != 'privileged'
            or cfg['runtime']['workers_per_task'] != 4
            or any(len(group) != 1 for group in cfg['runtime']['gpu_groups'])
            or any(task['tier'] != 'single_skill' for task in cfg['selected_tasks'])):
        raise ValueError('trial requires privileged single-skill Ours with four workers per GPU')
    cfg['benchmark_model'] = copy.deepcopy(cfg['model'])
    if backend == 'codex':
        model = copy.deepcopy(spec['model_backends']['codex'])
        keys = {'provider', 'name', 'reasoning_effort', 'executable',
                'max_concurrent_sessions', 'time_budget'}
        if (not isinstance(model, dict) or set(model) != keys
                or model['provider'] != 'codex_cli'
                or not isinstance(model['name'], str) or not model['name']
                or model['reasoning_effort'] not in ('low', 'medium', 'high', 'xhigh', 'max')
                or not isinstance(model['executable'], str) or not model['executable']
                or type(model['max_concurrent_sessions']) is not int
                or model['max_concurrent_sessions'] < 1):
            raise ValueError('invalid Codex model profile')
        from robolab.benchmark.deepseek_harness_agent import model_request_policy
        model_request_policy(model)  # Same stage wall-time validation as Qwen.
        cfg['model'] = model
    cfg['backend_trial'] = {'backend': backend, 'config': str(path),
        'fix_source': str((ROOT / spec['fix_source']).resolve(strict=True)),
        'scope': 'selected-task model-backend experiment, warm-started from Fix',
        'method_and_evaluation_unchanged': True}
    if 'task_source_revisions' in spec:
        revisions = copy.deepcopy(spec['task_source_revisions'])
        if not isinstance(revisions, dict) or revisions.keys() - set(spec['task_ids']):
            raise ValueError('task revisions must name selected tasks only')
        for revision in revisions.values():
            if not isinstance(revision, dict) or not isinstance(revision.get('source_file'), str):
                raise ValueError('invalid task source revision')
            revision['source_file'] = str((ROOT / revision['source_file']).resolve(strict=True))
        cfg['backend_trial']['task_source_revisions'] = revisions
    sources = [*HERE.glob('*.py'), path, base_path, ROOT / 'scripts/ours/run_fix_continuation.py']
    sources += [Path(r['source_file']) for r in cfg['backend_trial'].get('task_source_revisions', {}).values()]
    cfg['source_sha256'].update({str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p):
        hashlib.sha256(p.read_bytes()).hexdigest() for p in sources})
    cfg.pop('config_sha256', None)
    cfg['config_sha256'] = fingerprint(cfg)
    return cfg


def trial_environment(cfg, output):
    """Keep the shared simulator environment; isolate only model routing/auth."""
    if cfg['backend_trial']['backend'] == 'qwen':
        env = environment(cfg, output)
        return env
    base = copy.deepcopy(cfg)
    base['model'] = cfg['benchmark_model']
    env = environment(base, output)
    for name in tuple(env):
        if name.startswith(('DSH_', 'QWEN_', 'HARNESS_')) or name == 'ASPIRE_DSH_BIN':
            env.pop(name)
    # In particular, never turn the local-Qwen placeholder key into Codex auth.
    for name in ('ASPIRE_OPENAI_API_KEY', 'OPENAI_API_KEY',
                 'ASPIRE_OPENAI_BASE_URL', 'OPENAI_BASE_URL'):
        env.pop(name, None)
        if name in os.environ:
            env[name] = os.environ[name]
    env['ASPIRE_AGENT_PROVIDER'] = 'codex_cli'
    return env
