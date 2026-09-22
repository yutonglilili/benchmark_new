"""Bounded, sequential repeatability checks; no benchmark or simulator changes."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output', type=Path, required=True)
parser.add_argument('--rounds', type=int, default=8)
parser.add_argument('--repetition-penalty', type=float, default=None)
args = parser.parse_args()
if not 1 <= args.rounds <= 20:
    raise ValueError('Diagnostic rounds must be bounded to1..20')
args.output.mkdir(parents=True, exist_ok=False)
root = Path(__file__).resolve().parents[1]
results = []
for index in range(args.rounds):
    port = 8100 + index % 2
    output = args.output / f'round_{index:02d}_port_{port}'
    command = [sys.executable, str(root / 'scripts/probe_deepseek_harness.py'),
        '--dsh', '/home/lyt/.local/share/qwen-harness-20260921/node_modules/.bin/dsh',
        '--endpoint', f'http://172.31.0.119:{port}/v1', '--model', 'Qwen3.8-27B-FP8',
        '--output', str(output), '--with-image', '--marker', 'fa7c3efab5924c188b900dab3259b45c']
    began = time.time()
    if args.repetition_penalty is not None:
        command.extend(['--repetition-penalty', str(args.repetition_penalty)])
    with (args.output / f'round_{index:02d}.log').open('w') as log:
        completed = subprocess.run(command, cwd=root, stdout=log, stderr=subprocess.STDOUT)
    summary_path = output / 'summary.json'
    result = {'round': index, 'port': port, 'seconds': time.time()-began,
              'returncode': completed.returncode,
              'summary': json.loads(summary_path.read_text()) if summary_path.exists() else None}
    results.append(result)
    (args.output / 'results.json').write_text(json.dumps(results, indent=2))
    print(json.dumps(result), flush=True)
