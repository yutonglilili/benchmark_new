import fcntl
import json
import os
from pathlib import Path

import pytest

from scripts.benchmark import benchmark_lease, process_start_ticks, resource_keys


def config(gpu=6, port=18010):
    return {'runtime': {'gpu_groups': [[gpu]]},
            'model': {'endpoints': [f'http://127.0.0.1:{port}/v1']}}


def live_run(root, cfg):
    root.mkdir()
    (root/'resolved.json').write_text(json.dumps(cfg))
    (root/'run.json').write_text(json.dumps({'status': 'running', 'pid': os.getpid(),
        'process_start_ticks': process_start_ticks(os.getpid())}))
    return root


def test_default_remains_exclusive_and_explicit_disjoint_run_works(tmp_path):
    path = tmp_path/'global.lock'
    root = live_run(tmp_path/'old', config(0, 18000))
    with path.open('a') as legacy:
        fcntl.flock(legacy, fcntl.LOCK_EX | fcntl.LOCK_NB)
        kw = dict(lock_path=path, resource_dir=tmp_path/'resources')
        with pytest.raises(RuntimeError, match='shared Qwen pool'):
            with benchmark_lease(config(), **kw): pass
        with benchmark_lease(config(), root, **kw):
            with pytest.raises(RuntimeError, match='already reserved'):
                with benchmark_lease(config(), root, **kw): pass
        # Closing a lease releases all its resources.
        with benchmark_lease(config(), root, **kw): pass


@pytest.mark.parametrize('candidate', [config(0, 18010), config(6, 18000)])
def test_overlapping_legacy_resources_are_rejected(tmp_path, candidate):
    path = tmp_path/'global.lock'
    root = live_run(tmp_path/'old', config(0, 18000))
    with path.open('a') as legacy:
        fcntl.flock(legacy, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(RuntimeError, match='resources overlap'):
            with benchmark_lease(candidate, root, lock_path=path, resource_dir=tmp_path/'r'): pass


def test_stale_owner_cannot_authorize_concurrent_run(tmp_path):
    path = tmp_path/'global.lock'
    root = live_run(tmp_path/'old', config(0, 18000))
    p = root/'run.json'; d = json.loads(p.read_text()); d['process_start_ticks'] = 'stale'
    p.write_text(json.dumps(d))
    with path.open('a') as legacy:
        fcntl.flock(legacy, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(RuntimeError, match='verifiably running'):
            with benchmark_lease(config(), root, lock_path=path, resource_dir=tmp_path/'r'): pass


def test_endpoint_alias_and_paths_do_not_separate_capacity():
    a = config(); b = config()
    b['model']['endpoints'] = ['http://localhost:18010/different']
    assert (resource_keys(a) & resource_keys(b)) - {'gpu:6'}
