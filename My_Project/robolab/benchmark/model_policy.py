"""Shared stage budgets and mechanical delivery checks for every model runtime."""
from __future__ import annotations

import ast
import hashlib
import json
import os
from pathlib import Path
from typing import Any, Mapping
from robolab.benchmark.model_defaults import QWEN_LOW_CLOSEOUT_THINKING_BUDGET

def model_request_policy(model: Mapping | None = None, scope: dict | None = None) -> dict:
    """Shared wall-time policy for tool agents and independent completions."""
    model = model or {}
    if ('request_budget' in model
            or any(k in (scope or {}) for k in ('limit', 'reserve'))):
        raise ValueError('Request-count budgets are removed; configure model.time_budget')
    if any(k in model or k in (scope or {}) for k in
           ('max_delivery_extensions', 'delivery_extension_seconds', 'stage_retry')):
        raise ValueError('delivery extensions and same-stage retries are removed; use the next bounded round')
    budget = model.get('time_budget', {'analysis_seconds': 1800, 'closeout_seconds': 1200})
    if (set(budget) != {'analysis_seconds', 'closeout_seconds'}
            or any(type(v) not in (int, float) or not 0 < v < float('inf') for v in budget.values())):
        raise ValueError('time_budget requires positive finite analysis_seconds and closeout_seconds')
    mode = model.get('delivery_mode', 'legacy')
    if mode not in {'legacy', 'progressive'}:
        raise ValueError('model.delivery_mode must be legacy or progressive')
    thinking = model.get('closeout_thinking_token_budget', QWEN_LOW_CLOSEOUT_THINKING_BUDGET)
    if type(thinking) is not int or thinking <= 0:
        raise ValueError('model.closeout_thinking_token_budget must be a positive integer')
    return {'read_paths': [], 'read_trees': [], 'write_paths': [], 'write_trees': [],
            'project_pending_context': True,
            **(scope or {}), 'time_budget': dict(budget),
            'closeout_thinking_token_budget': thinking, 'delivery_mode': mode}


def _json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    with temp.open('w', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    temp.replace(path)


def delivery_baselines(workspace: Path, required_files: list[str]) -> dict[str, str | None]:
    """Capture required-file contents before a stage starts.

    A missing file has no prior content to replace.  Existing deliverables are
    fingerprinted so closeout can distinguish a file carried over from the
    previous stage from work actually published by the current stage.
    """
    from robolab.benchmark.readonly_evidence import snapshot_path_resolver
    resolve = snapshot_path_resolver(workspace)
    baselines = {}
    for name in required_files:
        try:
            path = resolve(workspace / name)
            baselines[name] = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
        except OSError:
            baselines[name] = None
    return baselines


def delivery_artifact_paths(policy: dict) -> list[str]:
    """Track published manifests for progressive alternative-format deliveries."""
    paths = list(policy.get('required_files', []))
    inner = policy.get('inner_batch_check')
    if policy.get('delivery_mode') == 'progressive' and inner:
        directory = inner['directory']
        paths.extend(str(Path(directory) / name) for name in ('batch.json', 'decision.json'))
    return list(dict.fromkeys(paths))


def delivery_status(workspace: Path, required_files: list[str],
        required_file_baselines: Mapping[str, str | None] | None = None,
        distinct_files: list[str] | None = None, preparation_check: dict | None = None,
        integration_check: dict | None = None, inner_batch_check: dict | None = None,
        optional_files: list[str] | None = None) -> dict:
    """Mechanical delivery feedback; never execute or assess generated strategy."""
    from robolab.benchmark.readonly_evidence import snapshot_path_resolver, validate_program_context
    resolve = snapshot_path_resolver(workspace)
    baselines = required_file_baselines or {}
    problems = []
    distinct_code = {}
    for name in dict.fromkeys([*required_files, *(optional_files or [])]):
        try:
            path = resolve(workspace / name)
            if name not in required_files and not path.exists():
                continue
            if not path.is_file():
                raise FileNotFoundError('required regular file is missing')
            content = path.read_text()
            if not content.strip():
                raise ValueError('empty file')
            baseline = baselines.get(name)
            if baseline is not None and hashlib.sha256(path.read_bytes()).hexdigest() == baseline:
                raise ValueError('file is unchanged since this stage began')
            if path.suffix == '.json':
                json.loads(content)
            if path.suffix == '.py':
                compile(content, name, 'exec')
                if name in (distinct_files or ()):
                    canonical = ast.dump(ast.parse(content), include_attributes=False)
                    prior = distinct_code.get(canonical)
                    if prior is not None:
                        raise ValueError(f'candidate code duplicates {prior}; implement a distinct strategy')
                    distinct_code[canonical] = name
                context = resolve(workspace / (name + '.context.json'))
                if context.exists():
                    validate_program_context(workspace, json.loads(context.read_text()))
        except (OSError, ValueError, SyntaxError, KeyError, TypeError) as exc:
            problems.append({'path': name, 'error': f'{type(exc).__name__}: {exc}'})
    if preparation_check is not None:
        try:
            from policies.ours.preparation_check import check_preparation
            directory = resolve(workspace / preparation_check['directory'])
            if not directory.is_relative_to((workspace / 'outputs').resolve()):
                raise ValueError('preparation directory must remain in workspace outputs')
            if preparation_check.get('plan_only'):
                from policies.ours.preparation_check import check_plan_coverage
                plan = json.loads((directory / 'plan.json').read_text())
                if not isinstance(plan, dict) or not isinstance(plan.get('skeleton_selection', {}), dict):
                    raise ValueError('plan and skeleton_selection must be objects')
                version = plan.get('skeleton_selection', {}).get('base_version', preparation_check['default_version'])
                versions = preparation_check['source_refs_by_version']
                if version not in versions:
                    raise ValueError('unknown skeleton base_version: ' + str(version))
                check_plan_coverage(plan, versions[version])
                result = {'passed': True, 'problems': []}
            else:
                result = check_preparation(directory, preparation_check['required_tool_ids'],
                                           preparation_check.get('required_source_refs'))
            problems.extend({'path': preparation_check['directory'], 'error': problem}
                            for problem in result['problems'])
            if result['passed'] and not preparation_check.get('plan_only'):
                from policies.ours.coordination import check_call_bindings
                check_call_bindings(directory, json.loads((directory / 'registry.json').read_text()))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            problems.append({'path': preparation_check.get('directory', ''),
                             'error': f'{type(exc).__name__}: {exc}'})
    if inner_batch_check is not None:
        try:
            from policies.ours.inner.search import inner_batch_delivery_problems
            problems.extend(inner_batch_delivery_problems(workspace, inner_batch_check))
        except (OSError, ValueError, SyntaxError, KeyError, TypeError) as exc:
            problems.append({'path': inner_batch_check.get('directory', ''),
                             'error': f'{type(exc).__name__}: {exc}'})
    if integration_check is not None:
        try:
            from policies.ours.coordination import integration_delivery_problems
            problems.extend(integration_delivery_problems(workspace, integration_check))
        except (OSError, ValueError, SyntaxError, KeyError, TypeError) as exc:
            problems.append({'path': integration_check.get('directory', ''),
                             'error': f'{type(exc).__name__}: {exc}'})
    return {'complete': not problems, 'problems': problems}

