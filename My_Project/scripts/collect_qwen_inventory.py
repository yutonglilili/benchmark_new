"""Collect read-only SSH inventories with immutable timestamped local evidence."""
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess

root = Path(__file__).resolve().parents[1]
source = (root / 'scripts/inventory_qwen_node.py').read_bytes()
output = root / 'outputs/harness_integration' / ('inventory_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
output.mkdir(parents=True, exist_ok=False)
records = {}
for node, host, python in [('node1', '172.31.0.119', '/home/lyt/miniconda3/envs/qwen/bin/python'),
                           ('node3', '172.31.0.120', '/home/lyt/miniconda3/envs/qwen38/bin/python')]:
    result = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', f'lyt@{host}', python, '-'], input=source, capture_output=True, check=True, timeout=90)
    record = json.loads(result.stdout)
    records[node] = record
    (output / f'{node}.json').write_text(json.dumps(record, indent=2))
print(json.dumps({'evidence': str(output), 'matching_metadata': records['node1']['model_metadata_sha256'] == records['node3']['model_metadata_sha256'],
                  'services': {node: [{'pid': row['pid'], 'gpu': row['gpu'], 'port': row['port_env'] or row['argv'][row['argv'].index('--port')+1]} for row in record['services']] for node, record in records.items()}}, indent=2))
