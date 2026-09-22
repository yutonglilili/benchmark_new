"""Apply the user's explicit node4 perception layout without changing models."""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--sam3-pid', type=int, required=True)
    parser.add_argument('--graspnet-pid', type=int, required=True)
    parser.add_argument('--gpu', type=int, choices=range(8), required=True)
    args = parser.parse_args()
    if socket.gethostname() != 'node4':
        raise RuntimeError('node4-only migration')
    output = args.output.resolve()
    output.relative_to(ROOT / 'outputs')
    output.mkdir(parents=True, mode=0o700, exist_ok=False)
    specs = [('sam3', args.sam3_pid, 'robolab.services.servers.sam3_server', str(args.gpu)),
             ('graspnet', args.graspnet_pid, 'robolab.services.servers.contact_graspnet_server', str(args.gpu))]
    saved = []
    for name, pid, identity, gpu in specs:
        proc = Path(f'/proc/{pid}')
        if proc.stat().st_uid != os.getuid():
            raise RuntimeError('Service owner mismatch')
        raw = (proc / 'cmdline').read_bytes()
        argv = raw.decode().rstrip('\0').split('\0')
        if identity not in argv:
            raise RuntimeError('Service identity mismatch')
        argv[0] = str((proc / 'exe').resolve())
        env_raw = (proc / 'environ').read_bytes()
        env = dict(x.split('=', 1) for x in env_raw.decode().rstrip('\0').split('\0') if '=' in x)
        cwd = str((proc / 'cwd').resolve())
        folder = output / name
        folder.mkdir(mode=0o700)
        (folder / 'original-cmdline.nul').write_bytes(raw)
        (folder / 'original-environ.nul').write_bytes(env_raw)
        (folder / 'original-environ.nul').chmod(0o600)
        env['CUDA_VISIBLE_DEVICES'] = gpu
        saved.append((name, pid, identity, gpu, argv, env, cwd, folder))
    for name, pid, identity, gpu, argv, env, cwd, folder in saved:
        subprocess.run([sys.executable, str(ROOT / 'scripts/stop_owned_stage.py'), '--pid', str(pid),
            '--match', identity, '--record', str(folder / 'stop.json')], check=True, timeout=45)
        with (folder / 'service.log').open('w') as log:
            child = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                     stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        record = {'service': name, 'old_pid': pid, 'pid': child.pid, 'gpu': int(gpu), 'argv': argv,
                  'change': 'CUDA_VISIBLE_DEVICES only; executable resolved to same interpreter'}
        (folder / 'launch.json').write_text(json.dumps(record, indent=2))
        print(json.dumps(record), flush=True)


if __name__ == '__main__':
    main()
