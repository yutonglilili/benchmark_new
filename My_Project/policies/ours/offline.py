"""Bounded offline execution; generated tools never run in the controller."""
import json
import hashlib
import math
import os
from pathlib import Path
import signal
import shutil
import subprocess
import sys
import tempfile
import time
from collections import defaultdict

from robolab.benchmark.aspire_execution import ROOT, digest, write_json


class OfflineRunner:
    def __init__(self, settings, *, cancelled=None):
        self.settings, self.cancelled = settings, cancelled
        self.baseline_replays = {}
        self.critic_assessments = {}
        self.aggregations = {}

    def call(self, source, request):
        start = time.monotonic()
        with tempfile.TemporaryDirectory(prefix='ours-offline-') as temporary:
            job = Path(temporary)
            for name in ('input', 'scratch', 'jail'):
                (job / name).mkdir()
            (job / 'input/submitted.py').write_bytes(Path(source).read_bytes())
            # A candidate may share public helpers across registered modules.
            # Copy that declared code, never the developer workspace/inputs.
            source = Path(source)
            package = source.parent.parent
            if (request['mode'] in ('probe', 'tool') and source.parent.name == 'tools'
                    and (package / 'registry.json').is_file()):
                from .artifacts import safe_file
                from .registry import validate_registry
                safe_file(package, 'registry.json')
                registry = validate_registry(package)
                (job / 'input/tools').mkdir()
                for tid in registry['tools']:
                    shutil.copyfile(safe_file(package, f'tools/{tid}.py'), job / f'input/tools/{tid}.py')
                adapter = package / 'pose_api.py'
                if adapter.exists():
                    if safe_file(package, 'pose_api.py').read_bytes() != Path(__file__).with_name('pose_api.py').read_bytes():
                        raise ValueError('controller-owned pose adapter changed')
            if request['mode'] in ('probe', 'tool'):
                # Unsealed drafts do not contain generated controller files.
                # Give them the same public numerical adapter as sealed tools;
                # never depend on, or copy code from, the developer's inputs.
                shutil.copyfile(Path(__file__).with_name('pose_api.py'), job / 'input/pose_api.py')
            request = request | {'memory_mb': self.settings['offline_memory_mb'],
                                 'max_bytes': self.settings['max_trace_bytes']}
            write_json(job / 'input/request.json', request)
            env = {key: os.environ[key] for key in ('PATH', 'LD_LIBRARY_PATH', 'LANG') if key in os.environ}
            env.update(PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE='1', PYTHONUNBUFFERED='1',
                       OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1', HOME=str(job / 'scratch'))
            command = [sys.executable, '-B', '-m', 'policies.ours.offline_worker', str(job)]
            package = Path(__file__).resolve().parent
            if package != ROOT/'policies/ours':
                from robolab.benchmark.storage import method_snapshot_allowed
                if not method_snapshot_allowed(package, ROOT):
                    raise ValueError('offline method snapshot must belong to experiment storage')
                command = [sys.executable, '-B', '-c',
                    'import sys, runpy, policies.ours; policies.ours.__path__ = [sys.argv.pop(1)]; '
                    'runpy.run_module("policies.ours.offline_worker", run_name="__main__")', str(package), str(job)]
            with (job / 'worker.log').open('wb') as log:
                process = subprocess.Popen(command,
                    cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
                try:
                    while process.poll() is None:
                        if self.cancelled is not None and self.cancelled.is_set():
                            raise InterruptedError('Ours campaign cancelled')
                        # The isolated child can finish while its namespace
                        # supervisor is still being reaped by the kernel.
                        # The worker publishes this file atomically only after
                        # computation and serialization have finished. Waiting
                        # for process exit first can mislabel a completed call
                        # as a tool timeout during namespace teardown.
                        if (job / 'scratch/result.json').is_file():
                            break
                        if time.monotonic() - start > self.settings['offline_timeout_seconds']:
                            return {'status': 'timeout', 'seconds': time.monotonic() - start}
                        try:
                            process.wait(timeout=0.05)
                        except subprocess.TimeoutExpired:
                            pass
                finally:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    process.wait()
            result = job / 'scratch/result.json'
            if not result.is_file():
                detail = (job / 'worker.log').read_text(errors='replace')[-2000:]
                if (job / 'scratch/ready.json').exists():
                    return {'status': 'error', 'error': f'submitted code terminated the worker ({process.returncode}): {detail}'}
                raise RuntimeError(f'offline worker failed without result ({process.returncode}): {detail}')
            if result.stat().st_size > self.settings['max_trace_bytes']:
                return {'status': 'error', 'error': 'oversized worker output'}
            try:
                response = json.loads(result.read_text())
                if not isinstance(response, dict) or 'status' not in response:
                    raise ValueError('worker response must contain status')
            except ValueError as exc:
                return {'status': 'error', 'error': f'invalid worker output: {exc}'}
            if response['status'] == 'infrastructure_error':
                raise RuntimeError('offline isolation unavailable: ' + response['error'])
            return response | {'seconds': time.monotonic() - start}

    def tool(self, source, case):
        return self.call(source, {k: case[k] for k in ('inputs', 'random_state', 'numpy_state') if k in case}
                         | {'mode': 'tool'})

    def assess(self, critic, case, output, *, evaluation_spec=None, cache=True):
        context = {key: case[key] for key in ('task_id', 'tool_id', 'context_id', 'call_site_id', 'caller_frames', 'spec') if key in case}
        if evaluation_spec is not None:
            context['evaluation_spec'] = evaluation_spec
        request = {'mode': 'critic', 'inputs': case['inputs'], 'output': output, 'context': context}
        key = (digest(Path(critic)), hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest())
        if cache and key in self.critic_assessments:
            return self.critic_assessments[key] | {'cache_hit': True}
        result = self.call(critic, request)
        if result['status'] != 'ok':
            return {'status': 'unknown', 'error': result.get('error', result['status'])}
        value = result.get('assessment')
        if not isinstance(value, dict) or value.get('status') not in {'pass', 'fail', 'unknown'}:
            return {'status': 'unknown', 'error': 'invalid Critic status'}
        probability = value.get('probability_success')
        if probability is not None and (type(probability) not in (int, float)
                or not math.isfinite(probability) or not 0 <= probability <= 1):
            return {'status': 'unknown', 'error': 'probability_success must be finite and in [0, 1]'}
        if value['status'] == 'unknown':
            probability = None
        metrics = value.get('metrics', {})
        if not isinstance(metrics, dict) or any(
                not isinstance(k, str) or (v is not None and (type(v) not in (int, float, bool) or not math.isfinite(v)))
                for k, v in metrics.items()):
            return {'status': 'unknown', 'error': 'Critic metrics must map names to finite numeric scalars or null'}
        if evaluation_spec is not None and set(metrics) - set(evaluation_spec['metrics']):
            return {'status': 'unknown', 'error': 'Critic returned undeclared evaluation metrics'}
        support = (evaluation_spec or {}).get('probability_model', {}).get('feature_ranges', {})
        if probability is not None and any(metrics.get(n) is None or not lo <= metrics[n] <= hi for n, (lo, hi) in support.items()):
            probability = None
            value = value | {'probability_unknown_reason': 'candidate features outside observed calibration support'}
        assessment = {**value, 'probability_success': probability}
        if cache:
            self.critic_assessments[key] = assessment
        return assessment

    def aggregate(self, critic, assessments, context, *, cache=True):
        request = {'mode': 'aggregate', 'assessments': [{k: v for k, v in a.items() if k != 'cache_hit'} for a in assessments], 'context': context}
        key = (digest(Path(critic)), hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest())
        if cache and key in self.aggregations:
            return self.aggregations[key]
        result = self.call(critic, request)
        value = result.get('probability')
        if result['status'] != 'ok':
            return None
        if value is None:
            if cache:
                self.aggregations[key] = None
            return None
        if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1:
            return None
        if cache:
            self.aggregations[key] = value
        return value

    def evaluate(self, tool, critic, data, *, calibrated, output, baseline, calibration_id=None,
                 evaluation_spec=None, verified_metrics=()):
        from .registry import fingerprint
        from .runtime import decode
        from .contract_checks import check
        from .replay_compare import equivalent
        identity = {'tool': tool['version'], 'baseline_tool': baseline['version'],
                    'contexts': tool['contexts'], 'critic': digest(Path(critic)),
                    'data': fingerprint(data), 'calibrated': calibrated,
                    'calibration_id': calibration_id, 'settings': self.settings,
                    'evaluation_spec': evaluation_spec, 'verified_metrics': list(verified_metrics)}
        output = Path(output)
        if output.exists():
            previous = json.loads(output.read_text())
            if previous['identity'] != identity:
                raise ValueError('offline result identity changed')
            return previous
        began = time.monotonic()
        readiness = self.call(tool['source'], {'mode': 'probe'})
        rows = []
        for case in data['cases']:
            row = {'case_id': case['id'], 'group': case['group'], 'execution_id': case['execution_id'],
                   'inputs': case.get('inputs'), 'baseline_output': case.get('output'),
                   'baseline_success': case['baseline_success'], 'status': 'unknown',
                   'caller_frames': case.get('caller_frames', [])}
            rows.append(row)
            if readiness['status'] != 'ok':
                row.update(status='tool_error', execution=readiness); continue
            if (not case.get('input_replayable') or not tool['spec']['replayable']
                    or case.get('context_id') not in tool['contexts'].values()):
                row['reason'] = 'incomplete input/output, non-replayable tool or unsupported context'; continue
            key = fingerprint([baseline['version'], baseline['contexts'], case])
            old = self.baseline_replays.get(key)
            if old is None:
                old = self.tool(baseline['source'], case)
                if old['status'] == 'ok' and case.get('output_replayable') and equivalent(old.get('output'), case.get('output'), baseline['spec']):
                    self.baseline_replays[key] = old
            else:
                old = old | {'cache_hit': True}
            row['baseline_replay'] = old
            reproduced_error = bool(case.get('tool_error') and old.get('error') == case['tool_error'])
            reproduced_output = bool(case.get('output_replayable') and old['status'] == 'ok'
                                     and equivalent(old.get('output'), case.get('output'), baseline['spec']))
            row['baseline_reproducible'] = reproduced_error or reproduced_output
            if not row['baseline_reproducible']:
                row['reason'] = 'baseline output not reproducible'
            row['baseline_hard_errors'] = (check(decode(old['output']), baseline['spec'].get('output_schema', {}))
                                           if old['status'] == 'ok' else [])
            row['baseline_contract_valid'] = (not row['baseline_hard_errors']) if reproduced_output else None
            new = old if baseline['version'] == tool['version'] else self.tool(tool['source'], case)
            row['execution'] = new
            if new['status'] != 'ok':
                row['status'] = 'tool_error'; continue
            row['candidate_output'] = new['output']
            row['hard_errors'] = check(decode(new['output']), tool['spec'].get('output_schema', {}))
            row['baseline'] = ({'status': 'unknown', 'probability_success': None, 'reason': 'baseline exception or non-reproducible output'}
                               if not reproduced_output else self.assess(critic, case, old['output'], evaluation_spec=evaluation_spec))
            row['candidate'] = self.assess(critic, case, new['output'], evaluation_spec=evaluation_spec)
            row['output_changed'] = reproduced_output and not equivalent(old['output'], new['output'], baseline['spec'])
            row['contract_repair'] = bool(reproduced_output and row['baseline_hard_errors'] and not row['hard_errors'])
            row['contract_regression'] = (bool(row['hard_errors']) if row['baseline_contract_valid'] is True else
                                          (False if reproduced_output and not row['hard_errors'] else None))
            # A repaired declared interface is an objective local repair, not
            # a task success label or an ECE prediction. Reproduction is required.
            row['objective_repair'] = bool((reproduced_error and not row['hard_errors']) or row['contract_repair'])
            row['metric_deltas'] = {}
            for name in verified_metrics:
                before = row['baseline'].get('metrics', {}).get(name)
                after = row['candidate'].get('metrics', {}).get(name)
                direction = (evaluation_spec or {}).get('metrics', {}).get(name, {}).get('direction')
                if before is not None and after is not None and direction in {'min', 'max', 'constraint'}:
                    row['metric_deltas'][name] = (before - after if direction in {'min', 'constraint'} else after - before)
            row['status'] = 'replayed'
        by_id = {r['case_id']: r for r in rows}
        groups = []
        for execution in data['executions']:
            calls = [by_id[c] for c in execution['case_ids'] if c in by_id]
            full = (execution.get('capture_complete', False) and bool(calls)
                    and len(calls) == execution.get('target_total', len(execution['case_ids']))
                    and all(r['status'] == 'replayed' and r.get('baseline_reproducible') for r in calls))
            p0 = p1 = None
            if calibrated and full:
                context = {'tool_id': tool['tool_id'], 'contexts': tool['contexts'], 'spec': tool['spec']}
                p0 = self.aggregate(critic, [r['baseline'] for r in calls], context)
                p1 = self.aggregate(critic, [r['candidate'] for r in calls], context)
            groups.append({'group': execution['group'], 'execution_id': execution['id'],
                'baseline_success': execution['success'], 'baseline': p0, 'candidate': p1,
                'known': p0 is not None and p1 is not None,
                'reason': None if p0 is not None and p1 is not None else 'untrusted predictor, missing calls, or unknown aggregation'})
        known = [g for g in groups if g['known']]
        failures = [g for g in groups if not g['baseline_success']]
        successes = [g for g in groups if g['baseline_success']]
        def score(values, regression=False, subset=False):
            selected = [g for g in values if g['known']]
            if not selected or (not subset and len(selected) != len(values)):
                return None
            return sum(max(0., g['baseline'] - g['candidate']) if regression else g['candidate'] - g['baseline'] for g in selected) / len(selected)
        assessments = [r['candidate'] for r in rows if 'candidate' in r]
        report = {'source_kind': 'offline_replay', 'identity': identity, 'readiness': readiness, 'rows': rows, 'prediction_groups': groups,
            'tool_id': tool['tool_id'], 'context_id': fingerprint(tool['contexts']), 'calibrated': calibrated,
            'verified_metrics': list(verified_metrics),
            'unknown_metrics': sorted(set((evaluation_spec or {}).get('metrics', {})) - set(verified_metrics)),
            'ece_pred': score(failures), 'cre_pred': score(successes, True),
            'covered_subset': {'ece_pred': score(failures, subset=True), 'cre_pred': score(successes, True, True),
                'failed_known': sum(g['known'] for g in failures), 'failed_total': len(failures),
                'success_known': sum(g['known'] for g in successes), 'success_total': len(successes)},
            'prediction_coverage': len(known) / len(groups) if groups else 0.,
            'tool_errors': sum(r['status'] == 'tool_error' for r in rows),
            'hard_errors': sum(len(r.get('hard_errors', [])) for r in rows),
            'baseline_hard_errors': sum(len(r.get('baseline_hard_errors', [])) for r in rows),
            'baseline_contract_valid_count': sum(r.get('baseline_contract_valid') is True for r in rows),
            'contract_repair_count': sum(bool(r.get('contract_repair')) for r in rows),
            'contract_regression_count': sum(r.get('contract_regression') is True for r in rows),
            'critic_errors': sum('error' in a for a in assessments),
            'diagnostic_coverage': sum(a['status'] != 'unknown' for a in assessments) / len(rows) if rows else 0.,
            'reproducible_count': sum(r['status'] == 'replayed' and bool(r.get('baseline_reproducible')) for r in rows),
            'candidate_valid_count': sum(r['status'] == 'replayed' and not r.get('hard_errors') for r in rows),
            'objective_repair_count': sum(bool(r.get('objective_repair')) for r in rows),
            'output_changed_count': sum(bool(r.get('output_changed')) for r in rows),
            'diagnostic_improvement_count': sum(any(v > 1e-9 for v in r.get('metric_deltas', {}).values())
                                              and not any(v < -1e-9 for v in r.get('metric_deltas', {}).values()) for r in rows),
            'diagnostic_regression_count': sum(any(v < -1e-9 for v in r.get('metric_deltas', {}).values()) for r in rows),
            'case_count': len(rows), 'scene_count': len(groups),
            'called_scenes': sum(bool(e['case_ids']) for e in data['executions']),
            'total_calls': sum(e.get('target_total', 0) for e in data['executions']),
            'capture_complete': all(e.get('capture_complete') for e in data['executions']),
            'wall_seconds': time.monotonic() - began}
        write_json(output, report)
        return report
