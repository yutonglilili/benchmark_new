"""One isolated offline call, using RoboLab's existing filesystem/network jail."""
import importlib.util
import json
import os
from pathlib import Path
import random
import resource
import sys
import traceback

from policies.ours.runtime import decode, encode
from robolab.benchmark.landlock_exec import enter_task_tmp, _install_policy


def publish_result(path, text):
    """A visible result is complete, even if namespace teardown is delayed."""
    temporary = path.with_name(path.name + '.pending')
    temporary.write_text(text)
    temporary.replace(path)


def main():
    import numpy as np
    project_root = Path(__file__).resolve().parent
    import robolab
    repository_root = Path(robolab.__file__).resolve().parent.parent
    job = Path(sys.argv[1]).resolve()
    request = json.loads((job / 'input/request.json').read_text())
    result = job / 'scratch/result.json'
    try:
        enter_task_tmp(job / 'scratch', {job / 'input': job / 'input'},
                       readonly=(job / 'input',), actor_root=job / 'jail')
        result = Path('/tmp/result.json')
        _install_policy(job / 'input', private_rw_roots=(Path('/tmp'),), read_only_roots=(job / 'input',))
        os.chdir('/tmp')
        os.environ.pop('PYTHONPATH', None)
        sys.path[:] = [p for p in sys.path if p and not any(
            Path(p).resolve().is_relative_to(root) for root in (repository_root, project_root))]
        sys.path.insert(0, str(job / 'input'))
        resource.setrlimit(resource.RLIMIT_AS, (request['memory_mb'] * 1024**2,) * 2)
        resource.setrlimit(resource.RLIMIT_FSIZE, (request['max_bytes'],) * 2)
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    except Exception as exc:
        publish_result(result, json.dumps({'status': 'infrastructure_error', 'error': f'{type(exc).__name__}: {exc}'}))
        return 2
    try:
        Path('/tmp/ready.json').write_text('{"ready": true}')
        if request['mode'] in ('critic', 'aggregate'):
            random.seed(0)
            np.random.seed(0)
        spec = importlib.util.spec_from_file_location('submitted', job / 'input/submitted.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        if request['mode'] == 'probe':
            import inspect
            inspect.signature(module.run).bind(object())
            response = {'status': 'ok', 'callable': True}
        elif request['mode'] == 'tool':
            if request.get('random_state'):
                random.setstate(decode(request['random_state']))
            if request.get('numpy_state'):
                np.random.set_state(decode(request['numpy_state']))
            value = module.run(decode(request['inputs']))
            response = {'status': 'ok', 'output': encode(value)}
        elif request['mode'] == 'aggregate':
            rows = request['assessments']
            if not rows or any(r.get('status') == 'unknown' or r.get('probability_success') is None for r in rows):
                probability = None
            elif hasattr(module, 'aggregate'):
                probability = module.aggregate(rows, request['context'])
            else:
                probability = sum(r['probability_success'] for r in rows) / len(rows)
            response = {'status': 'ok', 'probability': probability}
        elif request['mode'] == 'critic':
            value = module.assess(decode(request['inputs']), decode(request['output']), request['context'])
            response = {'status': 'ok', 'assessment': value}
        else:
            raise ValueError('unknown offline mode')
        text = json.dumps(response, allow_nan=False)
        if len(text.encode()) > request['max_bytes']:
            raise ValueError('offline result exceeds size limit')
    except BaseException as exc:
        text = json.dumps({'status': 'error', 'error': f'{type(exc).__name__}: {exc}',
                           'traceback': traceback.format_exc(limit=5)})
    publish_result(result, text)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
