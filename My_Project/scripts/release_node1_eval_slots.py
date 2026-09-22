"""Release only the two explicitly selected, owned, idle Qwen API instances.

Run on node1. Persist a private restart/audit snapshot before SIGTERM. Never
signal another user's process, an unmatched PID, or a GPU-wide process list.
"""
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import time
import urllib.request


def main():
    if socket.gethostname() != 'node1':
        raise RuntimeError('This audited operation is node1-only')
    root = Path('/home/lyt/benchmark_new/pre_unified_harness_20260921_5pZqQa/released-models')
    root.mkdir(mode=0o700, exist_ok=False)
    targets = [(4045945, 8100, '0'), (4047978, 8101, '1')]
    snapshots = []
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for pid, port, gpu in targets:
        proc = Path(f'/proc/{pid}')
        if proc.stat().st_uid != os.getuid():
            raise RuntimeError('PID is not owned by current user')
        cmd = proc.joinpath('cmdline').read_bytes()
        argv = cmd.decode().rstrip('\0').split('\0')
        env_raw = proc.joinpath('environ').read_bytes()
        env = dict(x.split('=', 1) for x in env_raw.decode().rstrip('\0').split('\0') if '=' in x)
        if ('serve_qwen_uniform_thinking_budget.py' not in argv[1]
                or argv[argv.index('--port') + 1] != str(port)
                or env.get('CUDA_VISIBLE_DEVICES') != gpu):
            raise RuntimeError('PID/model/port/GPU identity mismatch')
        with opener.open(f'http://127.0.0.1:{port}/metrics', timeout=10) as response:
            metrics = response.read().decode()
        for line in metrics.splitlines():
            if line.startswith(('vllm:num_requests_running', 'vllm:num_requests_waiting')):
                if float(line.split()[-1]) != 0:
                    raise RuntimeError(f'Endpoint {port} has active requests')
        snapshot = root / str(port)
        snapshot.mkdir(mode=0o700)
        (snapshot / 'cmdline.nul').write_bytes(cmd)
        (snapshot / 'environ.nul').write_bytes(env_raw)
        stat = proc.joinpath('stat').read_text()
        (snapshot / 'stat.txt').write_text(stat)
        (snapshot / 'metrics.txt').write_text(metrics)
        snapshots.append((pid, port, stat.split(') ', 1)[1].split()[19]))
    (root / 'gpu-before.txt').write_text(subprocess.check_output(['nvidia-smi'], text=True))
    for pid, port, start in snapshots:
        if Path(f'/proc/{pid}/stat').read_text().split(') ', 1)[1].split()[19] != start:
            raise RuntimeError('PID reused')
        os.kill(pid, signal.SIGTERM)
        print(json.dumps({'stopping_owned_qwen_pid': pid, 'port': port}), flush=True)
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        if all(not Path(f'/proc/{pid}').exists() for pid, _, _ in snapshots):
            break
        time.sleep(1)
    alive = [pid for pid, _, _ in snapshots if Path(f'/proc/{pid}').exists()]
    (root / 'gpu-after.txt').write_text(subprocess.check_output(['nvidia-smi'], text=True))
    if alive:
        raise RuntimeError(f'Graceful shutdown incomplete; no force kill performed: {alive}')
    print('Both selected Qwen API processes stopped; snapshots retained.', flush=True)


if __name__ == '__main__':
    main()
