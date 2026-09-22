"""Restart only explicit owned Qwen API process trees with standard medium budget.

Preserves GPU placement/runtime/environment. Private rollback material is saved
before any signal; other GPU occupants are never selected.
"""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pids', type=int, nargs='+', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, mode=0o700, exist_ok=False)
    plans = []
    for pid in args.pids:
        proc = Path('/proc') / str(pid)
        if proc.stat().st_uid != os.getuid():
            raise RuntimeError('Refusing another user process')
        argv = proc.joinpath('cmdline').read_bytes().decode().strip('\0').split('\0')
        if not any(x.endswith('/serve_qwen_uniform_thinking_budget.py') for x in argv):
            raise RuntimeError('Not the expected owned Qwen launcher')
        if '/data-training/lyt/models/Qwen3.8-27B-FP8' not in argv:
            raise RuntimeError('Unexpected model')
        port = int(argv[argv.index('--port') + 1])
        folder = args.output / str(port)
        folder.mkdir(mode=0o700)
        raw_env = proc.joinpath('environ').read_bytes()
        env = dict(x.decode().split('=', 1) for x in raw_env.split(b'\0') if x)
        envfile = folder / 'original-environ.nul'
        envfile.write_bytes(raw_env)
        envfile.chmod(0o600)
        cwd = str(proc.joinpath('cwd').resolve())
        original = list(argv)
        argv[argv.index('--thinking-budget') + 1] = '16384'
        index = argv.index('--override-generation-config') + 1
        config = json.loads(argv[index])
        config.update(temperature=1.0, top_p=0.95, top_k=20, min_p=0.0,
                      presence_penalty=0.0, repetition_penalty=1.0)
        argv[index] = json.dumps(config)
        plan = {'old_pid': pid, 'port': port, 'original_command': original,
                'command': argv, 'cwd': cwd, 'gpu': env.get('CUDA_VISIBLE_DEVICES')}
        (folder / 'plan.json').write_text(json.dumps(plan, indent=2))
        plans.append((plan, folder, env))
    for plan, folder, env in plans:
        subprocess.run([sys.executable, str(Path(__file__).with_name('stop_owned_stage.py')),
                        '--pid', str(plan['old_pid']), '--match', 'serve_qwen_uniform_thinking_budget.py',
                        '--record', str(folder / 'stop.json')], check=True)
        for _ in range(30):
            with socket.socket() as sock:
                if sock.connect_ex(('127.0.0.1', plan['port'])) != 0:
                    break
            time.sleep(1)
        else:
            raise RuntimeError('Port still in use; refusing replacement')
        with (folder / 'server.log').open('w') as log:
            child = subprocess.Popen(plan['command'], cwd=plan['cwd'], env=env,
                                     stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                     start_new_session=True)
        (folder / 'launch.json').write_text(json.dumps({**plan, 'pid': child.pid}, indent=2))
        print(json.dumps({'port': plan['port'], 'pid': child.pid, 'gpu': plan['gpu'],
                          'thinking_budget': 16384, 'log': str(folder / 'server.log')}), flush=True)


if __name__ == '__main__':
    main()
