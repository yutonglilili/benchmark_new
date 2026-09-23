#!/usr/bin/env python3
"""Create a separate three-task diagnostic; never edit benchmark baselines."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import sys
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from robolab.benchmark.campaign_manifest import load_campaign_manifest


def prepare(output: Path, gpu: int):
    baseline_path = ROOT / 'campaigns/archive/20260923/aspire_qwen_128k_two_task_diagnostic.yaml'
    catalog_path = ROOT / 'campaigns/archive/20260923/aspire_qwen_low_5tasks_actual.yaml'
    baseline = yaml.safe_load(baseline_path.read_text())
    catalog = yaml.safe_load(catalog_path.read_text())
    payload = copy.deepcopy(baseline)
    selected = ['task_01_banana_plate', 'task_16_bowl_basket', 'task_41_nav2_microwave']
    lookup = {task['task_id']: task for task in catalog['tasks']}
    payload['tasks'] = [copy.deepcopy(lookup[name]) for name in selected]
    for task in payload['tasks']:
        task['instances'] = {'development': [1], 'validation': [5], 'evaluation': [9]}
    payload['execution'].update(gpu_ids=[gpu], isaac_processes=1, max_parallel_jobs=1)
    identity = hashlib.sha256(str(output.resolve()).encode()).hexdigest()[:20]
    payload['scheduler'].update(agent_workers=1, category_order=[t['category'] for t in payload['tasks']],
        queue_path=f'outputs/queues/harness-stage-{identity}.db')
    assert payload['protocol'] == baseline['protocol']
    assert payload['experiment'] == baseline['experiment']
    output.mkdir(parents=True, exist_ok=False)
    path = output / 'manifest.yaml'
    path.write_text(yaml.safe_dump(payload, sort_keys=False))
    load_campaign_manifest(path)
    audit = {'baseline': str(baseline_path), 'baseline_sha256': hashlib.sha256(baseline_path.read_bytes()).hexdigest(),
             'task_catalog': str(catalog_path), 'manifest': str(path),
             'allowed_changes': ['task subset', 'one disjoint seed per split', 'one simulation slot', 'isolated queue'],
             'protocol_unchanged': True, 'experiment_unchanged': True,
             'not_capacity_acceptance': True}
    (output / 'configuration-audit.json').write_text(json.dumps(audit, indent=2))
    return path


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--gpu', type=int, default=1)
    args = parser.parse_args()
    print(prepare(args.output, args.gpu))
