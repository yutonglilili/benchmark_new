"""Read-only local deployment inventory; excludes credentials and environments."""
import hashlib
import json
from pathlib import Path
import socket
import subprocess
import urllib.request


def main():
    rows = []
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():
            continue
        try:
            argv = proc.joinpath('cmdline').read_bytes().decode().strip('\0').split('\0')
            if not any(Path(arg).name in ('qwen_openai_server.py', 'serve_qwen_uniform_thinking_budget.py') for arg in argv):
                continue
            env = dict(item.split('=', 1) for item in proc.joinpath('environ').read_bytes().decode().split('\0') if '=' in item)
            row = {'pid': int(proc.name), 'uid': proc.stat().st_uid, 'argv': argv,
                   'gpu': env.get('CUDA_VISIBLE_DEVICES'),
                   'port_env': env.get('PORT'), 'start_ticks': proc.joinpath('stat').read_text().split()[21]}
            rows.append(row)
        except (OSError, UnicodeError):
            continue
    model_root = Path('/data-training/lyt/models/Qwen3.8-27B-FP8')
    hashes = {}
    configs = {}
    for name in ('config.json', 'generation_config.json', 'model.safetensors.index.json', 'tokenizer_config.json'):
        path = model_root / name
        if path.exists():
            hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
            if name in ('config.json', 'generation_config.json'):
                config = json.loads(path.read_text())
                if name == 'config.json':
                    config = {key: config.get(key) for key in ('architectures', 'model_type', 'text_config', 'vision_config', 'quantization_config')}
                    config['quantization_config'] = {key: value for key, value in config['quantization_config'].items() if key != 'modules_to_not_convert'}
                configs[name] = config
    endpoints = {}
    for port in (range(8100, 8106) if socket.gethostname() == 'node1' else range(8000, 8004)):
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{port}/v1/models', timeout=5) as response:
                endpoints[str(port)] = json.load(response)
        except Exception as exc:
            endpoints[str(port)] = {'error': str(exc)}
    print(json.dumps({'node': socket.gethostname(), 'services': rows, 'model_metadata_sha256': hashes,
                      'model_configs': configs, 'endpoints': endpoints,
                      'gpu_processes': subprocess.check_output(['nvidia-smi', '--query-compute-apps=gpu_uuid,pid,used_memory', '--format=csv,noheader'], text=True)}, indent=2))


if __name__ == '__main__':
    main()
