"""Run the shared CAP-X protocol on a separately reserved model pool and GPUs."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import benchmark


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--accept-source-update', action='store_true')
    args = parser.parse_args()
    cfg = benchmark.resolve(args.config, 'capx')
    if Path(sys.executable).resolve() != Path(cfg['deployment']['python']).resolve():
        raise RuntimeError('Use deployment.python')
    root = args.output.resolve()
    if args.accept_source_update and not args.resume:
        raise ValueError('--accept-source-update requires --resume')
    if root.exists() and not args.resume:
        raise RuntimeError('Use a fresh output directory')
    previous_config = None
    if args.resume:
        previous_config = json.loads((root/'resolved.json').read_text())
        ignored = {'source_sha256', 'config_sha256'} if args.accept_source_update else set()
        if {k:v for k,v in previous_config.items() if k not in ignored} != {k:v for k,v in cfg.items() if k not in ignored}:
            raise RuntimeError('Resume changes task, seed, model or execution configuration')
        if (root/'pause-new-seeds.json').exists():
            raise RuntimeError('Remove the launch barrier after the old controller exits')
    # Existing legacy benchmark controllers retain their global lock. Inspect
    # their frozen allocation rather than taking or releasing that lock.
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit() or int(proc.name) == os.getpid():
            continue
        try:
            argv = proc.joinpath('cmdline').read_bytes().decode().split('\0')
        except (OSError, UnicodeError):
            continue
        if not any(Path(a).name in ('benchmark.py', 'run_capx_independent_campaign.py') for a in argv):
            continue
        if '--output' not in argv:
            continue
        other_root = Path(argv[argv.index('--output')+1])
        if not other_root.is_absolute():
            other_root = proc.joinpath('cwd').resolve()/other_root
        frozen = other_root/'resolved.json'
        if not frozen.exists():
            raise RuntimeError(f'Controller {proc.name} has no frozen resource allocation')
        other = json.loads(frozen.read_text())
        if set(cfg['model']['endpoints']) & set(other['model']['endpoints']):
            raise RuntimeError(f'Model endpoints overlap controller {proc.name}')
        if set(benchmark.physical_gpu_ids(cfg['runtime'])) & set(benchmark.physical_gpu_ids(other['runtime'])):
            raise RuntimeError(f'Simulator GPUs overlap controller {proc.name}')
    locks = []
    for endpoint in sorted(cfg['model']['endpoints']):
        key = hashlib.sha256(endpoint.rstrip('/').encode()).hexdigest()
        lock = open(f'/tmp/robolab-model-{os.getuid()}-{key}.lock', 'a')
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        locks.append(lock)
    health = benchmark.check(cfg)
    root.mkdir(parents=True, exist_ok=args.resume)
    if args.resume:
        history = root/'controller_history'/str(time.time_ns())
        history.mkdir(parents=True)
        for name in ('resolved.json', 'run.json', 'capx-state.json'):
            (history/name).write_bytes((root/name).read_bytes())
        (history/'source-update.json').write_text(json.dumps({
            'accepted': args.accept_source_update,
            'changed_sources': [name for name, digest in cfg['source_sha256'].items()
                                if previous_config['source_sha256'].get(name) != digest]}, indent=2))
    (root/'resolved.json').write_text(json.dumps(cfg, indent=2))
    (root/'health.json').write_text(json.dumps(health, indent=2))
    record = dict(status='running', pid=os.getpid(), started_at=time.time(),
                  architecture='capx', config_sha256=cfg['config_sha256'])
    (root/'run.json').write_text(json.dumps(record, indent=2))
    env = benchmark.environment(cfg, root)
    hosts = ['127.0.0.1', 'localhost', '172.31.0.120']
    env['NO_PROXY'] = ','.join(filter(None, [env.get('NO_PROXY', ''), *hosts]))
    env['no_proxy'] = env['NO_PROXY']
    members = [{'base_url': u, 'model': cfg['model']['name']} for u in cfg['model']['endpoints']]
    server = benchmark.make_server(benchmark.ModelPools({'benchmark': members}, cfg['model'].get('max_inflight_per_backend')),
                                   0, root/'model-pool-events.jsonl')
    threading.Thread(target=server.serve_forever, daemon=True).start()
    env['DSH_MODEL_POOL_URL'] = f'http://127.0.0.1:{server.server_address[1]}'
    os.environ.clear()
    os.environ.update(env)
    try:
        rc = benchmark.run_capx(cfg, root, args.resume)
        record.update(status='complete' if rc == 0 else 'failed', returncode=rc)
        return rc
    except BaseException as exc:
        record.update(status='interrupted' if isinstance(exc, KeyboardInterrupt) else 'failed', error=str(exc))
        raise
    finally:
        record['finished_at'] = time.time()
        (root/'run.json').write_text(json.dumps(record, indent=2))
        server.shutdown()
        server.server_close()
        for lock in locks:
            lock.close()


if __name__ == '__main__':
    raise SystemExit(main())
