"""A2 implementation self-test on 1–5 examples, using the formal isolated worker.

Native call: self_test({}). No full-case scan, candidate execution or READY here.
"""
import argparse
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from ours_delivery import normalize_critic, python_entries
from ours_critic_api import assessment, valid_verdict, applicability_case, public_case
from ours_public_api import public_context
from public_codec import restore_public
from dependency_core import DependencyError
from validation import (validate_input, validate_output, validate_metrics, classification,
    canonical_value, self_test_samples, check_expectation, CRITIC_SIGNATURES)
from case_data import load_prepared_case
from authoring import effect_sample

INPUTS = Path(__file__).resolve().parent
sys.path.insert(0, str(INPUTS / 'dependencies'))


def read_json(path):
    from ours_storage import load_json
    return load_json(path)


class RemoteCallError(ValueError):
    def __init__(self, response):
        self.response = response
        self.remote_type = response.get('error', 'RuntimeError').partition(':')[0]
        super().__init__(response.get('error', response['status']))


class SelfTestStopped(BaseException):
    pass


def check_call(response, *, step):
    if response.get('status') == 'ok':
        return
    if response.get('status') in ('interrupted', 'cancelled'):
        raise SelfTestStopped('interrupted')
    if response.get('status') == 'resource_limit':
        raise SelfTestStopped('timeout')
    if response.get('status') == 'infrastructure_error':
        raise DependencyError(response.get('error', 'isolated infrastructure failed'))
    error = RemoteCallError(response)
    error.reason_code = 'preparer_execution_error' if step == 'prepare' else 'critic_execution_error'
    error.error_domain = 'preparer' if step == 'prepare' else 'critic'
    raise error


def install_stop_handlers(timeout, stop):
    import math
    import signal
    import time
    if timeout is not None and (not math.isfinite(timeout) or timeout <= 0):
        raise ValueError("timeout-seconds must be positive and finite")
    handlers = {sig:signal.getsignal(sig) for sig in (signal.SIGTERM,signal.SIGINT,signal.SIGALRM)}
    previous = signal.getitimer(signal.ITIMER_REAL)
    started = time.monotonic()
    for sig in handlers:
        signal.signal(sig,stop)
    if timeout is not None:
        signal.setitimer(signal.ITIMER_REAL,timeout)
    return handlers, previous, started


def restore_stop_handlers(saved):
    if saved is None:
        return
    import signal
    import time
    handlers, previous, started = saved
    signal.setitimer(signal.ITIMER_REAL,0)
    for sig,handler in handlers.items():
        signal.signal(sig,handler)
    delay,interval = previous
    if delay:
        signal.setitimer(signal.ITIMER_REAL,max(1e-6,delay-(time.monotonic()-started)),interval)


def begin_report(role, out, **selected):
    """Initialization errors use the same structured failure surface; never overwrite."""
    from uuid import uuid4
    from test_report import TestReport
    out = Path(out).resolve() if out else INPUTS.parent / "outputs/self_test" / ("attempt_" + uuid4().hex)
    try:
        if not out.is_relative_to(INPUTS.parent / "outputs/self_test"):
            raise ValueError("self-test results must be under outputs/self_test")
        return TestReport(out, dict(role=role, **selected))
    except (OSError, ValueError) as exc:
        print(json.dumps(dict(state="incomplete", passed=False, failures=[dict(error_domain="delivery",
            reason_code="check_initialization_error", error_type=type(exc).__name__, message=str(exc),
            file=str(out), details_file=None)])))
        return None

def run_critic_self_test(directory, *, problem_id=None, out=None, timeout_seconds=None):
    """Check the submitted critic only on the selected small examples, once each."""
    import signal
    import traceback
    from validation import SelfTestError
    directory = Path(directory).resolve()
    report = begin_report('A2', out, problem_id=problem_id, mode='implementation_examples')
    if report is None:
        return 1
    out = report.directory
    state, saved_signals, samples = 'incomplete', None, []
    not_tested, loaded, executed = [], {}, set()
    def stop(signum, frame):
        raise SelfTestStopped('timeout' if signum == signal.SIGALRM else 'interrupted')
    def call(mode, code, request, assets=None):
        response = isolated_call(mode, code, request, out, assets=assets or {})
        check_call(response, step=mode)
        return response
    try:
        saved_signals = install_stop_handlers(timeout_seconds, stop)
        try:
            problem = read_json(INPUTS / 'problem.json')
            bundle = read_json(INPUTS / 'prepared' / problem['id'] / 'bundle.json')
            packet = read_json(INPUTS / 'stage_context.json')
            profiles = read_json(INPUTS / packet['reference_profiles_file'])
            catalog = read_json(INPUTS / packet['formal_tools_file'])
            public_operations = {entry['name'] for entry in catalog.values() if entry.get('locked') is True}
        except (OSError, ValueError, TypeError, KeyError) as exc:
            raise DependencyError('fixed self-test materials could not be loaded') from exc
        if problem_id not in (None, problem['id']):
            raise ValueError('problem differs from the issued A1 goal')
        problem_id = problem['id']
        config = normalize_critic(read_json(directory / 'critic.json'), profiles,
            bundle['target']['primary_Q'], public_operations=public_operations)
        target = read_json(directory / 'target.json')
        samples = self_test_samples(restore_public(read_json(directory / 'self_test_cases.json')),
            {entry['case_ref'] for entry in bundle['preview']},
            {spec['checker_id'] for spec in config['effect_checkers']})
        code = (directory / 'critic.py').read_text()
        prepare = (directory / 'prepare_inputs.py').read_text()
        python_entries(prepare, ('prepare_inputs',))
        report.plan([dict(kind='import')] + [dict(kind='sample', case_ref=str(i)) for i in range(1, len(samples)+1)])
        report.active = dict(kind='import', step='import', file='critic.py')
        call('import', code, dict(inputs={}, entries={name:list(args) for name,args in CRITIC_SIGNATURES.items() if name != 'prepare_inputs'}))
        report.add(dict(kind='import', status='completed'))
        for index, sample in enumerate(samples, 1):
            report.active = dict(kind='sample', case_ref=str(index), step='load', file='self_test_cases.json', json_pointer='/'+str(index-1))
            report.save()
            key = sample.get('case_ref', 'synthetic_'+str(index))
            if key not in loaded:
                if 'case_ref' in sample:
                    current = load_prepared_case(problem_id, key, directory / 'critic.json')
                    case, _, diag = current
                    references, assets = diag['references'], diag['assets']
                else:
                    case = SimpleNamespace(**sample['case'])
                    references, assets = sample.get('references', {}), {}
                    if set(references) != {r['id'] for r in config['references']}:
                        raise SelfTestError('synthetic references must match the declared names')
                    for spec in config['references']:
                        ref = references[spec['id']]
                        if type(ref.get('available')) is not bool or any(ref.get(k) != spec[k] for k in ('semantic','frame','unit')):
                            raise SelfTestError('synthetic reference binding/units differ: '+spec['id'])
                validate_input(case.inputs, target['input_schema'])
                report.active['step'] = 'prepare'
                extracted = call('prepare', prepare, dict(inputs=public_context(case.context)))
                actual = restore_public(extracted['output'])
                validate_input(actual, target['input_schema'])
                if canonical_value(actual) != canonical_value(case.inputs):
                    raise SelfTestError('preparer output differs from this example inputs', pointer='/inputs', expected=canonical_value(case.inputs), actual=canonical_value(actual))
                report.active['step'] = 'classify'
                required = {r['id']:references[r['id']] for r in config['references'] if r['required']}
                label = classification(call('classify', code, dict(inputs=applicability_case(vars(case)), references=required, parameters=config['parameters']), assets)['assessment'])
                if label['evaluation_status'] == 'expected_rejection' and target['output_schema']['rejection'] is None:
                    raise ValueError('expected_rejection requires a declared rejection output')
                loaded[key] = case, references, assets, label
            case, references, assets, label = loaded[key]
            report.active['step'] = 'evaluate'
            validate_output(sample['output'], target['output_schema'])
            result = dict(measurements={})
            if label['evaluation_status'] == 'quality':
                if any(not references[r['id']]['available'] for r in config['references'] if r['required']):
                    raise ValueError('quality classification lacks required independent evidence')
                result = assessment(call('critic', code, dict(inputs=public_case(vars(case)), output=sample['output'], references=references, parameters=config['parameters']), assets))
                if result is None:
                    raise ValueError('evaluate requires finite score and measurements')
                validate_metrics(result, config['metrics'], output=sample['output'])
            tolerance = dict(atol=sample.get('atol', 1e-6), rtol=sample.get('rtol', 1e-6))
            check_expectation(sample.get('expected', {}), dict(result, evaluation_status=label['evaluation_status']), **tolerance)
            effects = []
            for spec in config['effect_checkers']:
                name = spec['checker_id']
                evidence = sample.get('effects', {}).get(name, {})
                if spec['goal_kind'] == 'execution_effect' and name not in sample.get('effects', {}):
                    not_tested.append(dict(case_ref=str(index), checker_id=name, reason='no action evidence example; no physical conclusion'))
                    continue
                report.active['step'] = 'check_effect:'+name
                event = effect_sample(spec, case, sample['output'], evidence)
                refs = evidence.get('references', references)
                if not isinstance(refs, dict) or any(r not in refs for r in spec['reference_ids']):
                    raise SelfTestError('effect example lacks declared reference names: '+name)
                refs = {r:refs[r] for r in spec['reference_ids']}
                if not event['checkpoint']['reached'] or any(not r['available'] for r in refs.values()):
                    verdict = dict(status='unknown', measurements={}, reason='checkpoint/reference unavailable; checker not executed')
                    checker_executed = False
                else:
                    verdict = call('effect', code, dict(inputs=event, references=refs, parameters=config['parameters']), assets)['assessment']
                    if not valid_verdict(verdict):
                        raise ValueError('check_effect requires pass/fail/unknown, measurements and reason')
                    validate_metrics(verdict, config['metrics'], scope=spec['goal_kind'], output=event['subjects'][0]['output'] if len(event['subjects']) == 1 else None)
                    executed.add(name)
                    checker_executed = True
                check_expectation(evidence.get('expected', {}), verdict, **tolerance)
                effects.append(dict(checker_id=name, checker_executed=checker_executed, **verdict))
            report.add(dict(kind='sample', status='completed', classification=label, **result, effects=effects))
        for spec in config['effect_checkers']:
            if spec['checker_id'] not in executed:
                not_tested.append(dict(checker_id=spec['checker_id'], reason='check_effect not executed on the supplied examples'))
        state = 'complete'
    except SelfTestStopped as exc:
        state = str(exc)
        report.add(dict(report.active or {}, status=state, message=state))
    except (Exception, SystemExit) as exc:
        report.add(dict(report.active or dict(kind='setup'), status='error', error_type=getattr(exc, 'remote_type', type(exc).__name__),
            error_domain=getattr(exc, 'error_domain', 'infrastructure' if isinstance(exc, DependencyError) else 'critic'),
            reason_code=getattr(exc, 'reason_code', 'fixed_material_error' if isinstance(exc, DependencyError) else 'critic_validation_error'),
            message=str(exc), traceback=traceback.format_exc(), **getattr(exc, 'location', {}), call_response=getattr(exc, 'response', None)))
    finally:
        restore_stop_handlers(saved_signals)
        summary = report.finish(state)
    passed = state == 'complete' and not summary['counts'].get('error')
    summary.update(passed=passed, sample_count=len(samples), checked_input_count=len(loaded), not_tested=not_tested)
    (out / 'summary.json').write_text(json.dumps(summary, allow_nan=False))
    print(json.dumps(summary))
    return int(not passed)


def isolated_call(mode, source, request, out, *, helpers=None, assets=None, seconds=300):
    """Formal call_core in a fresh process, scratch, RNG and read allowlist."""
    import os
    import signal
    import subprocess
    import time
    from uuid import uuid4
    from public_codec import encode
    started = time.monotonic()
    timing = {}
    root = Path(out) / "calls" / uuid4().hex
    for name in ("input", "scratch"):
        (root / name).mkdir(parents=True)
    payload = dict(request)
    if "references" in payload:
        payload["references"] = {k:{f:v for f,v in ref.items() if f != "asset_files"} for k,ref in payload["references"].items()}
    for field in ("inputs", "output", "references", "recorded_read"):
        if field in payload:
            payload[field] = encode(restore_public(payload[field]))
    (root / "input/request.json").write_text(json.dumps(dict(payload, mode=mode), allow_nan=False))
    timing["input_encode_write_seconds"] = time.monotonic()-started
    materializing = time.monotonic()
    (root / "input/submitted.py").write_text(source)
    files = {name: (INPUTS / name).read_bytes() for name in
             ("ours_public_api.py", "ours_critic_api.py", "critic_math.py", "public_codec.py", "tool_runtime.py", "validation.py")}
    files.update(helpers or {})
    files.update({name:Path(path).read_bytes() for name,path in (assets or {}).items()})
    for name,data in files.items():
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("invalid self-test dependency path")
        file = root / "input" / relative
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data.encode() if isinstance(data,str) else data)
    timing["materialize_seconds"] = time.monotonic()-materializing
    env = dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    with (root / "stdout.log").open("wb") as stdout, (root / "stderr.log").open("wb") as stderr:
        spawning = time.monotonic()
        child = subprocess.Popen([sys.executable, "-B", str(INPUTS / "self_test_worker.py"), str(root)],
                                 stdout=stdout, stderr=stderr, start_new_session=True, env=env)
        timing["popen_seconds"] = time.monotonic()-spawning
        waiting = time.monotonic()
        try:
            child.wait(timeout=seconds)
        except subprocess.TimeoutExpired:
            return dict(status="resource_limit", error="self-test call timed out", detail_path=str(root),
                        timing=dict(timing,wall_seconds=time.monotonic()-started))
        finally:
            timing["wait_seconds"] = time.monotonic()-waiting
            cleaning = time.monotonic()
            # A child cannot retain subprocesses after a completed/error/timeout call.
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
            child.wait(timeout=5)
            timing["parent_cleanup_seconds"] = time.monotonic()-cleaning
            timing["wall_seconds"] = time.monotonic()-started
            (root/"parent_timing.json").write_text(json.dumps(timing))
    result = root / "scratch/result.json"
    if not result.exists():
        return dict(status="resource_limit" if (root/"scratch/ready.json").exists() else "infrastructure_error",
                    error="self-test worker exited without result", detail_path=str(root),timing=timing)
    value = read_json(result)
    if child.returncode != 0:
        return dict(status="error", error="self-test worker nonzero exit: " + str(child.returncode),
                    detail_path=str(root), returncode=child.returncode, timing=timing)
    value["detail_path"] = str(root)
    value["parent_timing"] = timing
    return value


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('role', choices=['A2'])
    parser.add_argument('directory', type=Path)
    parser.add_argument('--out', type=Path)
    parser.add_argument('--timeout-seconds', type=float)
    args = parser.parse_args()
    raise SystemExit(run_critic_self_test(args.directory, out=args.out, timeout_seconds=args.timeout_seconds))
