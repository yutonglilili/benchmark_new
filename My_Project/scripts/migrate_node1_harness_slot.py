"""One explicitly identified, backed-up node1 service; no broad process kills."""
import argparse
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import time

ROOT = Path('/home/lyt/.local/share/qwen-harness-node1-20260921')
OLD_PID = 3967297
OLD_COMMAND = ['/home/lyt/miniconda3/envs/qwen/bin/python', '-u',
               '/home/lyt/benchmark_new/My_Project/scripts/qwen_openai_server.py']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['migrate', 'restart', 'restore'])
    args = parser.parse_args()
    if socket.gethostname() != 'node1':
        raise RuntimeError('This migration is scoped to node1 only')
    state = ROOT / 'migration.json'
    if args.action == 'migrate':
        if state.exists():
            raise RuntimeError('Migration already recorded; inspect instead of overwriting')
        proc = Path(f'/proc/{OLD_PID}')
        if proc.stat().st_uid != os.getuid():
            raise RuntimeError('Process is not owned by this user')
        if proc.joinpath('cmdline').read_bytes().split(b'\0')[:-1] != [x.encode() for x in OLD_COMMAND]:
            raise RuntimeError('Process command changed')
        if proc.joinpath('stat').read_text().split()[21] != (ROOT / 'original-stat.txt').read_text().split()[21]:
            raise RuntimeError('PID was reused')
        pids = subprocess.check_output(['nvidia-smi', '-i', '2', '--query-compute-apps=pid', '--format=csv,noheader,nounits'], text=True)
        if pids.strip() != str(OLD_PID):
            raise RuntimeError('GPU2 has other processes; refusing migration')
        connections = subprocess.check_output(['ss', '-Htn', 'state', 'established', 'sport', '=', ':8102'], text=True)
        if connections.strip():
            raise RuntimeError('Selected endpoint has active connections')
        os.kill(OLD_PID, signal.SIGTERM)
        deadline = time.monotonic() + 45
        while proc.exists() and time.monotonic() < deadline:
            time.sleep(.5)
        if proc.exists():
            raise RuntimeError('Old process did not stop; no forced kill was performed')
        command = ['bash', str(ROOT / 'start_node1_harness_qwen.sh')]
        environment = dict(os.environ)
        log_name = 'vllm.log'
    else:
        # Restore only after the replacement has fully stopped. Never kill an
        # unverified PID or a broad GPU/process group to perform rollback.
        sockets = subprocess.check_output(['ss', '-Hltn', 'sport', '=', ':8102'], text=True)
        pids = subprocess.check_output(['nvidia-smi', '-i', '2', '--query-compute-apps=pid', '--format=csv,noheader,nounits'], text=True)
        if sockets.strip() or pids.strip():
            raise RuntimeError('Port/GPU still occupied; inspect and stop only the recorded replacement first')
        if args.action == 'restore':
            command = [x.decode() for x in (ROOT / 'original-cmdline.nul').read_bytes().split(b'\0') if x]
            environment = dict(item.decode().split('=', 1) for item in (ROOT / 'original-environ.nul').read_bytes().split(b'\0') if item)
            log_name = 'restored-transformers.log'
        else:
            for record_path in ROOT.glob('*migration*.json'):
                pid = json.loads(record_path.read_text())['pid']
                if Path(f'/proc/{pid}').exists():
                    raise RuntimeError('A recorded launcher PID still exists; inspect before restarting')
            command = ['bash', str(ROOT / 'start_node1_harness_qwen.sh')]
            environment = dict(os.environ)
            log_name = 'vllm.log'
    with (ROOT / log_name).open('a') as log:
        child = subprocess.Popen(command, cwd='/home/lyt/benchmark_new/My_Project', env=environment,
                                 stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    record = {'action': args.action, 'pid': child.pid, 'command': command, 'gpu': 2, 'port': 8102,
              'old_pid': OLD_PID, 'started_at': time.time(), 'log': str(ROOT / log_name)}
    record_path = state if args.action == 'migrate' else ROOT / f'{args.action}-migration-{time.time_ns()}.json'
    record_path.write_text(json.dumps(record, indent=2))
    print(json.dumps(record))


if __name__ == '__main__':
    main()
