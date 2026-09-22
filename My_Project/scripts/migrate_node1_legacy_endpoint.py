"""Migrate one explicitly identified idle legacy service, preserving peer GPU headroom."""
import argparse
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import time

ROOT = Path('/home/lyt/.local/share/qwen-harness-node1-20260921')
LEGACY = '/home/lyt/benchmark_new/My_Project/scripts/qwen_openai_server.py'


def gpu_rows(gpu):
    output = subprocess.check_output(['nvidia-smi', '-i', str(gpu), '--query-compute-apps=pid,used_memory', '--format=csv,noheader,nounits'], text=True)
    return {int(row.split(',')[0]): int(row.split(',')[1]) for row in output.splitlines() if row.strip()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--start-ticks', required=True)
    parser.add_argument('--gpu', type=int, choices=[0, 1, 5, 6, 7], required=True)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--uniform-90', action='store_true', help='Explicit user-approved 90 percent budget; supports existing vLLM too')
    args = parser.parse_args()
    if socket.gethostname() != 'node1' or args.port != {0: 8100, 1: 8101, 5: 8103, 6: 8104, 7: 8105}[args.gpu]:
        raise RuntimeError('Node/endpoint outside allowed migration scope')
    proc = Path(f'/proc/{args.pid}')
    if proc.stat().st_uid != os.getuid():
        raise RuntimeError('Not owned by current user')
    command = proc.joinpath('cmdline').read_bytes()
    argv_old = [part.decode() for part in command.split(b'\0') if part]
    legacy = argv_old == ['/home/lyt/miniconda3/envs/qwen/bin/python', '-u', LEGACY]
    vllm = (args.uniform_90 and argv_old[0] == str(ROOT / 'runtime/bin/python')
            and str(ROOT / 'serve_qwen_uniform_thinking_budget.py') in argv_old
            and '--port' in argv_old and argv_old[argv_old.index('--port') + 1] == str(args.port))
    if not (legacy or vllm):
        raise RuntimeError('Not the exact legacy service')
    stat = proc.joinpath('stat').read_text()
    if stat.split()[21] != args.start_ticks:
        raise RuntimeError('PID identity changed')
    env_bytes = proc.joinpath('environ').read_bytes()
    env = dict(item.decode().split('=', 1) for item in env_bytes.split(b'\0') if item)
    if env.get('CUDA_VISIBLE_DEVICES') != str(args.gpu) or (legacy and env.get('PORT') != str(args.port)):
        raise RuntimeError('GPU/port identity mismatch')
    if subprocess.check_output(['ss', '-Htn', 'state', 'established', 'sport', '=', f':{args.port}'], text=True).strip():
        raise RuntimeError('Active endpoint connections: refusing migration')
    before = gpu_rows(args.gpu)
    owned = {args.pid}
    for _ in range(8):
        for candidate in Path('/proc').iterdir():
            if not candidate.name.isdigit():
                continue
            try:
                fields = candidate.joinpath('stat').read_text().rsplit(')', 1)[1].split()
                if int(fields[1]) in owned and candidate.stat().st_uid == os.getuid():
                    owned.add(int(candidate.name))
            except (OSError, ValueError):
                continue
    model_pids = set(before) & owned
    if not model_pids:
        raise RuntimeError('No verified GPU model process')
    total = int(subprocess.check_output(['nvidia-smi', '-i', str(args.gpu), '--query-gpu=memory.total', '--format=csv,noheader,nounits'], text=True).strip())
    # Round down and retain another 2% of total memory below the previous model.
    fraction = .90 if args.uniform_90 else int((sum(before[pid] for pid in model_pids) / total - .02) * 100) / 100
    if not args.uniform_90 and (fraction < .60 or fraction > .70):
        raise RuntimeError('Unexpected legacy footprint: manual review required')
    peers = {pid: memory for pid, memory in before.items() if pid not in model_pids}
    if total * (1 - fraction) - sum(peers.values()) < 4096:
        raise RuntimeError('Insufficient headroom for peers and runtime margin')
    record = {'old_pid': args.pid, 'old_start_ticks': args.start_ticks, 'gpu': args.gpu, 'port': args.port,
              'gpu_processes_before': before, 'memory_fraction': fraction, 'time': time.time()}
    print(json.dumps(record), flush=True)
    if not args.apply:
        return
    slot = ROOT / (f'uniform90-{args.port}' if args.uniform_90 else f'legacy-migration-{args.port}')
    slot.mkdir(mode=0o700, exist_ok=False)
    slot.joinpath('original-cmdline.nul').write_bytes(command)
    slot.joinpath('original-environ.nul').write_bytes(env_bytes)
    slot.joinpath('original-stat.txt').write_text(stat)
    slot.joinpath('original-server.py').write_bytes(Path(LEGACY).read_bytes())
    slot.joinpath('before.json').write_text(json.dumps(record, indent=2))
    os.kill(args.pid, signal.SIGTERM)
    deadline = time.monotonic() + 45
    while (proc.exists() or model_pids & set(gpu_rows(args.gpu))) and time.monotonic() < deadline:
        time.sleep(.5)
    if proc.exists() or model_pids & set(gpu_rows(args.gpu)):
        raise RuntimeError('Legacy process did not stop; no forced kill attempted')
    if subprocess.check_output(['ss', '-Hltn', 'sport', '=', f':{args.port}'], text=True).strip():
        raise RuntimeError('Port still occupied; no replacement started')
    after = gpu_rows(args.gpu)
    if set(after) != set(peers):
        raise RuntimeError('Peer GPU membership changed; inspect before proceeding')
    launch_env = dict(os.environ)
    launch_env['CUDA_VISIBLE_DEVICES'] = str(args.gpu)
    launch_env['LD_LIBRARY_PATH'] = '/home/lyt/miniconda3/envs/qwen/lib' + (':' + launch_env['LD_LIBRARY_PATH'] if launch_env.get('LD_LIBRARY_PATH') else '')
    launch_env['PATH'] = str(ROOT / 'runtime/bin') + ':/home/lyt/miniconda3/envs/qwen/bin:/usr/local/cuda/bin:' + launch_env.get('PATH', '')
    argv = [str(ROOT / 'runtime/bin/python'), str(ROOT / 'serve_qwen_uniform_thinking_budget.py'),
            '--thinking-budget', '2048', '--', '/data-training/lyt/models/Qwen3.8-27B-FP8',
            '--served-model-name', 'Qwen3.8-27B-FP8', '--host', '0.0.0.0', '--port', str(args.port),
            '--tensor-parallel-size', '1', '--dtype', 'auto', '--gpu-memory-utilization', str(fraction),
            '--max-model-len', '131072', '--max-num-batched-tokens', '8192', '--max-num-seqs', '32',
            '--enable-prefix-caching', '--limit-mm-per-prompt', '{"image":16,"video":0}',
            '--mm-processor-cache-gb', '1', '--reasoning-parser', 'qwen3', '--enable-auto-tool-choice',
            '--tool-call-parser', 'qwen3_coder', '--override-generation-config',
            '{"max_new_tokens":20480,"temperature":1.0,"top_p":0.8,"top_k":20}']
    with slot.joinpath('vllm.log').open('a') as log:
        child = subprocess.Popen(argv, env=launch_env, cwd='/home/lyt/benchmark_new/My_Project',
                                 stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    record.update(pid=child.pid, command=argv, gpu_peers_after_stop=after,
                  new_start_ticks=Path(f'/proc/{child.pid}/stat').read_text().split()[21])
    slot.joinpath('migration.json').write_text(json.dumps(record, indent=2))
    print(json.dumps({'started_pid': child.pid, 'evidence': str(slot)}), flush=True)


if __name__ == '__main__':
    main()
