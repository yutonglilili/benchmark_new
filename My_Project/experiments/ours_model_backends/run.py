#!/usr/bin/env python3
"""Isolated Fix-continuation trials with selectable Qwen/Codex model backends."""
from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager
from functools import partial
import fcntl
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from experiments.ours_model_backends.configuration import DEFAULT_CONFIG, resolve_trial, trial_environment
from robolab.benchmark.storage import OUTPUT_ROOT as STORAGE_OUTPUT_ROOT, output_path as data_output_path, prepare_storage

OUTPUT_ROOT = STORAGE_OUTPUT_ROOT / 'ours_model_backends'


def write_json(path, value):
    from robolab.benchmark.deepseek_harness_agent import _json
    _json(Path(path), value)


def output_path(parent, backend):
    try:
        path = (data_output_path(parent) / backend).resolve()
    except ValueError as exc:
        raise ValueError('invalid trial output; formal runs are protected: ' + str(exc)) from None
    allowed = (OUTPUT_ROOT.resolve(), (ROOT / 'outputs/ours_model_backends').resolve())
    if not any(path.is_relative_to(root) and path != root for root in allowed):
        raise ValueError('trial output must be below /data-training/lyt/outputs/ours_model_backends; formal runs are protected')
    return path


@contextmanager
def output_lock(output):
    output.mkdir(parents=True, exist_ok=True)
    with (output / '.launcher.lock').open('a') as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('This experiment already has a live launcher') from None
        yield


def verify_resolved(output, cfg, *, repair_reason=None):
    path = output / 'resolved.json'
    if not path.exists():
        return
    before = json.loads(path.read_text())
    if before['config_sha256'] == cfg['config_sha256']:
        return
    stable = lambda value: {k: v for k, v in value.items()
                            if k not in {'config_sha256', 'source_sha256'}}
    changed = {name for name in before['source_sha256'].keys() | cfg['source_sha256'].keys()
               if before['source_sha256'].get(name) != cfg['source_sha256'].get(name)}
    framework = lambda name: (Path(name).suffix in {'.py', '.md'}
        and '..' not in Path(name).parts and not Path(name).is_absolute()
        and (name.startswith('policies/ours/') or name.startswith('experiments/ours_model_backends/')
             or name == 'robolab/benchmark/cuda_mps.py'))
    if (not repair_reason or not repair_reason.strip() or stable(before) != stable(cfg)
            or not changed or not all(framework(name) for name in changed)):
        raise ValueError('Configuration/source/backend changed; use a new output directory')
    write_json(output / 'configuration_repairs' / (str(time.time_ns()) + '.json'),
               {'reason': repair_reason, 'before': before, 'after': cfg,
                'changed_sources': sorted(changed), 'model_or_search_budgets_reset': False})


@contextmanager
def configured_environment(cfg, output):
    import tempfile
    previous = dict(os.environ)
    previous_tmp = tempfile.tempdir
    configured = trial_environment(cfg, output)
    os.environ.clear()
    try:
        os.environ.update(prepare_storage(configured))
        yield
    finally:
        tempfile.tempdir = previous_tmp
        os.environ.clear()
        os.environ.update(previous)


def check_services(cfg):
    """Same perception endpoints, without requiring a Qwen agent for Codex."""
    if not Path(cfg['deployment']['python']).is_file():
        raise FileNotFoundError('Configured Isaac Python is absent')
    services = cfg['services']
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    results = []
    for endpoint, parse in ((services['sam3'] + '/health', True),
            (services['contact_graspnet'] + '/health', True),
            (services['molmo'].removesuffix('/v1') + '/health', False)):
        with opener.open(endpoint, timeout=10) as response:
            if parse and json.load(response).get('status') not in ('ok', 'healthy'):
                raise RuntimeError('Unhealthy perception service: ' + endpoint)
        results.append({'url': endpoint, 'status': 'ok'})
    return results


def check_model(cfg):
    if cfg['backend_trial']['backend'] == 'qwen':
        from scripts.ours.run_fix_continuation import check_models
        from robolab.benchmark.deepseek_harness_agent import runtime_paths
        runtime_paths(os.environ)
        return check_models(cfg)
    from robolab.benchmark.codex_cli_agent import inspect_codex_configuration, probe_codex_authentication
    executable = shutil.which(cfg['model']['executable'])
    if executable is None:
        raise FileNotFoundError('Codex executable is absent')
    meta = inspect_codex_configuration(os.environ)
    # Metadata contains no credentials; catalog/login checks are not an
    # inference entitlement check. --smoke-model verifies actual model access.
    result = probe_codex_authentication(environment=os.environ, executable=executable)
    if result['status'] != 'passed':
        raise RuntimeError('Codex authentication preflight failed: ' + json.dumps(result))
    return {'configuration': meta, 'authentication': result,
            'cli_version': subprocess.check_output([executable, '--version'], text=True).strip(),
            'inference_access': 'not_checked; use --smoke-model'}


@contextmanager
def model_pool(cfg, output, *, resume=False):
    """The original Qwen admission path; Codex does not start a local pool."""
    if cfg['backend_trial']['backend'] != 'qwen':
        yield
        return
    from robolab.benchmark.harness_model_pool import ModelPools, make_server
    listener = output / 'model-pool-listener.json'
    port = json.loads(listener.read_text())['port'] if resume and listener.exists() else 0
    server = make_server(ModelPools({'benchmark': [
        {'base_url': url, 'model': cfg['model']['name']} for url in cfg['model']['endpoints']
    ]}, cfg['model']['max_inflight_per_backend']), port, output / 'model-pool-events.jsonl')
    previous = os.environ.get('DSH_MODEL_POOL_URL')
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        os.environ['DSH_MODEL_POOL_URL'] = f'http://127.0.0.1:{server.server_address[1]}'
        write_json(listener, {'port': server.server_address[1]})
        yield
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
        if previous is None:
            os.environ.pop('DSH_MODEL_POOL_URL', None)
        else:
            os.environ['DSH_MODEL_POOL_URL'] = previous


def usage_summary(root):
    paths = sorted(Path(root).glob('**/turn_*/response.json'))
    responses = [json.loads(path.read_text()) for path in paths]
    def total(key):
        values = [r.get('usage', {}).get(key) for r in responses]
        return {'known_sum': sum(v for v in values if type(v) is int),
                'missing_measurements': sum(v is None for v in values)}
    return {'agent_invocations': len(responses), 'input_tokens': total('input_tokens'),
            'output_tokens_including_thinking': total('output_tokens'),
            'incomplete_usage_invocations': sum(not r.get('usage_complete', False) for r in responses),
            'api_requests': None, 'compaction_requests': None,
            'scope': 'Codex cumulative thread deltas, including tool-loop requests and compaction. '
                     'Per-request counts are unavailable. Shared Harness cost counters do not measure Codex; '
                     'use this file for Codex token totals. Unknown usage is not zero.'}


def smoke_model(cfg, output):
    """Exercise real file tools and a process restart; never starts Isaac."""
    from experiments.ours_model_backends.codex_session import CodexStageSession, close_sessions
    from robolab.benchmark.agent_session import AgentSession
    backend = cfg['backend_trial']['backend']
    model = dict(cfg['model'], time_budget={'analysis_seconds': 90, 'closeout_seconds': 30})
    root = output / 'model-smoke' / str(time.time_ns())
    workspace = root / 'workspace'
    for name in ('inputs', 'evidence', 'outputs'):
        (workspace / name).mkdir(parents=True, exist_ok=True)
    session_type = CodexStageSession if backend == 'codex' else AgentSession
    nonce = uuid.uuid4().hex
    record = {'status': 'running', 'backend': backend, 'model': model['name'],
              'reasoning_effort': model['reasoning_effort'], 'robot_trials': 0, 'root': str(root)}
    try:
        session = session_type(model, root / 'actor', workspace)
        policy = session.request_policy({'read_paths': [], 'read_trees': ['outputs'],
            'write_paths': ['outputs/first.json'], 'write_trees': [],
            'required_files': ['outputs/first.json']})
        first = session.run('first', 'Use write_file to save outputs/first.json containing exactly '
            + json.dumps({'nonce': nonce}) + '. Then finish.', request_policy=policy,
            workspace_instructions='Connection smoke test. Use the Controller file tools only.')
        if json.loads((workspace / 'outputs/first.json').read_text()) != {'nonce': nonce}:
            raise ValueError('First model deliverable did not match')
        if backend == 'codex':
            close_sessions()  # Resume the same thread in a fresh app-server process.
        session = session_type(model, root / 'actor', workspace)
        policy = session.request_policy({'read_paths': ['outputs/first.json'], 'read_trees': [],
            'write_paths': ['outputs/second.json'], 'write_trees': [],
            'required_files': ['outputs/second.json']})
        second = session.run('second', 'Read outputs/first.json with read_file, then use write_file '
            'to save the same JSON object in outputs/second.json. Then finish.', request_policy=policy,
            workspace_instructions='Connection smoke test. Use the Controller file tools only.')
        if json.loads((workspace / 'outputs/second.json').read_text()) != {'nonce': nonce}:
            raise ValueError('Resumed model deliverable did not match')
        if first['session_id'] != second['session_id']:
            raise ValueError('Model session did not resume its original thread')
        record.update(status='passed', session_id=second['session_id'],
                      tool_calls=sum(len(r.get('tool_calls', [])) for r in (first, second)))
        return record
    except BaseException as exc:
        record.update(status='failed', error=f'{type(exc).__name__}: {exc}')
        raise
    finally:
        close_sessions()
        if backend == 'qwen':
            from robolab.benchmark.deepseek_harness_agent import close_harness_children
            close_harness_children()
        write_json(output / 'model_smoke.json', record)
        if backend == 'codex':
            write_json(output / 'model_smoke_usage.json', usage_summary(output / 'model-smoke'))


def verify_frozen_evaluation(cfg, output):
    """Prove every task already reached a frozen, fully validated delivery."""
    from policies.ours.artifacts import verify_bundle
    records = {}
    for task in cfg['selected_tasks']:
        root = output / 'ours/tasks' / task['task_id']
        rounds = [json.loads(p.read_text()) for p in sorted((root / 'rounds').glob('[0-9][0-9][0-9].json'))]
        if (not rounds or [r['round'] for r in rounds] != list(range(1, len(rounds) + 1))
                or not rounds[-1].get('stop_reason')):
            raise ValueError('frozen evaluation requires completed development: ' + task['task_id'])
        versions = list(dict.fromkeys(['initial_000', rounds[-1]['retained']]))
        bundles = {v: verify_bundle(json.loads((root / 'bundles' / v / 'bundle.json').read_text())) for v in versions}
        index = json.loads((root / 'stage_index.json').read_text())['stages'].get('validation', {})
        if (index.get('status') != 'complete' or index.get('seeds') != cfg['seeds']['validation']
                or set(index.get('candidates', [])) != set(versions)):
            raise ValueError('frozen evaluation requires complete final validation: ' + task['task_id'])
        summary = json.loads((root / 'executions/validation/iter_summary.json').read_text())
        rows = {r['candidate']: r for r in summary['candidates']}
        if set(rows) != set(versions):
            raise ValueError('frozen validation candidates do not match final delivery')
        for v, row in rows.items():
            if (not row['complete'] or row['code_sha256'] != bundles[v]['hashes']['code.py']
                    or sorted(t['instance_id'] for t in row['trials']) != sorted(cfg['seeds']['validation'])
                    or any(t['status'] != 'complete' for t in row['trials'])):
                raise ValueError('frozen validation is incomplete or code changed: ' + v)
        records[task['task_id']] = {'delivered': rounds[-1]['retained'],
            'code_hashes': {v: b['hashes']['code.py'] for v, b in bundles.items()}}
    return records


def evaluation_only_campaign(base):
    class FrozenEvaluationCampaign(base):
        def _model(self, *args, **kwargs):
            raise RuntimeError('frozen evaluation continuation forbids model stages; no search budget consumed')
    return FrozenEvaluationCampaign


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=DEFAULT_CONFIG)
    parser.add_argument('--backend', choices=('qwen', 'codex'))
    parser.add_argument('--gpus', nargs='+', type=int)
    parser.add_argument('--output', type=Path,
        default=OUTPUT_ROOT / time.strftime('%Y%m%d_%H%M%S'))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--plan', action='store_true', help='Resolve and print; no output files/services/models')
    mode.add_argument('--prepare-only', action='store_true', help='Freeze/import only; no service/model/GPU use')
    mode.add_argument('--check', action='store_true', help='Read-only service/auth checks; no inference/simulation')
    mode.add_argument('--smoke-model', action='store_true', help='Two real model turns and file tools; no simulation')
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--frozen-evaluation-only', action='store_true',
        help='With --resume: continue already validated frozen programs without model access; reject any model stage')
    parser.add_argument('--repair-runtime', metavar='REASON',
        help='With --resume: record a stopped-run framework repair without resetting work or budgets')
    parser.add_argument('--recheck-submission', action='append', default=[], metavar='TASK/STAGE',
        help='With --repair-runtime: revalidate only this cached invalid delivery; do not rerun its model turn')
    parser.add_argument('--concurrent-with', type=Path,
        help='Verified live legacy benchmark owner; require disjoint GPU/model resources')
    args = parser.parse_args(argv)
    if args.frozen_evaluation_only and (not args.resume or args.plan or args.prepare_only or args.check or args.smoke_model or args.recheck_submission):
        parser.error('--frozen-evaluation-only requires ordinary --resume without generation/rechecks')
    if args.repair_runtime and (not args.resume or args.plan or args.prepare_only or args.check or args.smoke_model):
        parser.error('--repair-runtime requires --resume and an existing stopped run')
    if args.recheck_submission and not args.repair_runtime:
        parser.error('--recheck-submission requires --repair-runtime')
    cfg = resolve_trial(args.config, backend=args.backend, gpus=args.gpus)
    backend = cfg['backend_trial']['backend']
    for scope in args.recheck_submission:
        parts = scope.split('/')
        if (len(parts) != 2 or parts[0] not in {t['task_id'] for t in cfg['selected_tasks']}
                or not parts[1] or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_' for c in parts[1])):
            parser.error('--recheck-submission must name a selected TASK/STAGE')
    output = output_path(args.output, backend)
    if args.plan:
        print(json.dumps({'backend': backend, 'model': cfg['model'],
            'task_ids': [t['task_id'] for t in cfg['selected_tasks']], 'fix_source': cfg['backend_trial']['fix_source'],
            'gpu_groups': cfg['runtime']['gpu_groups'], 'output': str(output),
            'config_sha256': cfg['config_sha256'], 'formal_entrypoint_changed': False}, indent=2))
        return 0
    if args.check:
        with configured_environment(cfg, output):
            print(json.dumps({'perception': check_services(cfg), 'model': check_model(cfg)}, indent=2))
        return 0
    with output_lock(output):
        verify_resolved(output, cfg, repair_reason=args.repair_runtime)
        if args.smoke_model:
            with ExitStack() as smoke_cleanup:
                if backend == 'qwen':
                    from scripts.benchmark import benchmark_lease
                    smoke_cleanup.enter_context(benchmark_lease(cfg, args.concurrent_with))
                smoke_cleanup.enter_context(configured_environment(cfg, output))
                smoke_cleanup.enter_context(model_pool(cfg, output / 'smoke-routing'))
                print(json.dumps(smoke_model(cfg, output), indent=2))
            return 0
        if (output / 'run.json').exists() and not args.resume:
            raise ValueError('Use --resume for an existing run')
        if args.resume and not (output / 'resolved.json').is_file():
            raise ValueError('--resume requires an existing prepared experiment')
        from scripts.ours.run_fix_continuation import freeze_method, check_gpus
        snapshot = freeze_method(output, repair_reason=args.repair_runtime)
        import policies.ours
        for name in tuple(sys.modules):
            if name.startswith('policies.ours.'):
                del sys.modules[name]
        policies.ours.__path__ = [str(snapshot)]
        from policies.ours.fix_continuation import prepare_fix, FixContinuationCampaign
        from policies.ours.simulation import OursTrialExecutor
        imports = prepare_fix(cfg['backend_trial']['fix_source'], output, cfg)
        frozen_evaluation = None
        if args.frozen_evaluation_only:
            if backend != 'codex':
                raise ValueError('frozen evaluation continuation currently requires the Codex backend')
            frozen_evaluation = verify_frozen_evaluation(cfg, output)
        write_json(output / 'resolved.json', cfg)
        write_json(output / 'preparation.json', {'status': 'prepared', 'backend': backend,
            'task_ids': [t['task_id'] for t in cfg['selected_tasks']],
            'run_scope': 'selected_task_backend_trial', 'workers_per_task': 4,
            'gpu_groups': cfg['runtime']['gpu_groups'], 'runtime_snapshot': str(snapshot),
            'skill_library_updates_required': True, 'imported_file_count': len(imports['files'])})
        if args.prepare_only:
            print(json.dumps({'status': 'prepared', 'output': str(output)}))
            return 0
        if Path(sys.executable).resolve() != Path(cfg['deployment']['python']).resolve():
            raise ValueError('Run with deployment.python: ' + cfg['deployment']['python'])
        from scripts.benchmark import benchmark_lease, process_start_ticks
        from robolab.benchmark.cuda_mps import MpsPool
        from robolab.benchmark.unified import physical_gpu_ids
        from robolab.benchmark.aspire_execution import _close_resident_executors
        from experiments.ours_model_backends.codex_session import agent_type, close_sessions
        # Both backends honor the existing global benchmark/resource lock.
        # Never stop or bypass a formal run to obtain its GPUs.
        lease_cfg = dict(cfg)
        if backend == 'codex':
            lease_cfg['model'] = dict(cfg['model'], endpoints=[])
        with benchmark_lease(lease_cfg, args.concurrent_with), configured_environment(cfg, output):
            preflight = {'gpus': check_gpus(cfg), 'perception': check_services(cfg),
                'model': ({'status': 'not_required', 'scope': 'Frozen evaluated code; model stages forbidden.'}
                          if frozen_evaluation is not None else check_model(cfg))}
            write_json(output / 'service_preflight.json', preflight)
            if backend == 'codex' and frozen_evaluation is None:
                # Verify actual account/model/tool access before allocating any
                # robot trials or consuming Ours search submissions.
                preflight['model_inference'] = smoke_model(cfg, output)
                write_json(output / 'service_preflight.json', preflight)
            if (output / 'run.json').exists():
                previous = json.loads((output / 'run.json').read_text())
                write_json(output / 'invocations' / (str(time.time_ns()) + '.json'), previous)
            record = {'architecture': 'ours', 'experiment_mode': 'fix_continuation_backend_trial',
                'run_scope': 'selected_task_backend_trial', 'backend': backend, 'status': 'running',
                'pid': os.getpid(), 'process_start_ticks': process_start_ticks(os.getpid()),
                'started_at': time.time(), 'config_sha256': cfg['config_sha256'],
                'task_ids': [t['task_id'] for t in cfg['selected_tasks']],
                'gpu_groups': cfg['runtime']['gpu_groups'], 'workers_per_task': 4,
                'source_sha256': cfg['source_sha256'], 'calibration_independent': False}
            if frozen_evaluation is not None:
                record['frozen_evaluation_only'] = frozen_evaluation
            if args.concurrent_with is not None:
                record['concurrent_with'] = str(args.concurrent_with.resolve())
            repairs = sorted((output / 'runtime/repairs').glob('*/repair.json'))
            if repairs:
                record['debug_runtime_repairs'] = [str(p.relative_to(output)) for p in repairs]
                record['result_scope'] = 'Debugging continuation with recorded framework repairs; not one fixed-version effect experiment'
                record['submission_revalidation_scope'] = list(args.recheck_submission)
            write_json(output / 'run.json', record)
            try:
                with ExitStack() as cleanup:
                    cleanup.callback(close_sessions)
                    from robolab.benchmark.deepseek_harness_agent import close_harness_children
                    cleanup.callback(close_harness_children)
                    cleanup.enter_context(model_pool(cfg, output, resume=args.resume))
                    mps = MpsPool(physical_gpu_ids(cfg['runtime']), output / 'mps')
                    cleanup.callback(mps.close)
                    cleanup.callback(_close_resident_executors)
                    os.environ.update(mps.environment(dict(os.environ)))
                    campaign_type = (evaluation_only_campaign(FixContinuationCampaign)
                                     if frozen_evaluation is not None else FixContinuationCampaign)
                    campaign = campaign_type(cfg, output / 'ours', imports=imports,
                        experiment_root=output, agent_type=agent_type(backend),
                        executor_type=partial(OursTrialExecutor, source_snapshot=snapshot),
                        revalidate_failed_submissions=bool(args.repair_runtime),
                        revalidation_scope=args.recheck_submission)
                    def stop(signum, _frame):
                        campaign.cancel()
                        raise KeyboardInterrupt(f'signal {signum}')
                    for sig in (signal.SIGINT, signal.SIGTERM):
                        cleanup.callback(signal.signal, sig, signal.signal(sig, stop))
                    rc = campaign.run()
                record.update(status='complete' if rc == 0 else 'failed', returncode=rc)
                return rc
            except BaseException as exc:
                record.update(status='interrupted' if isinstance(exc, KeyboardInterrupt) else 'failed',
                              error=f'{type(exc).__name__}: {exc}')
                raise
            finally:
                record['finished_at'] = time.time()
                record['wall_seconds'] = record['finished_at'] - record['started_at']
                write_json(output / 'run.json', record)
                if backend == 'codex':
                    write_json(output / 'backend_usage.json', usage_summary(output / 'ours/tasks'))


if __name__ == '__main__':
    raise SystemExit(main())
