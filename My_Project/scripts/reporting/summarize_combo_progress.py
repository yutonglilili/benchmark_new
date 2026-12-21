"""Read persisted combo and Frozen milestones without importing Isaac or calling models."""
import argparse
import json
from pathlib import Path
import time


def collect(root):
    root = Path(root)
    paths = [root] if root.is_file() else sorted(root.rglob('subtask_progress.json'))
    rows = []
    for path in paths:
        try:
            data = json.loads(path.read_text())
            for env in data['environments']:
                rows.append(dict(task=data['task'], seed=data.get('seed'), env_id=env['env_id'],
                    completed=env['completed'], total=env['total'], task_success=env['task_success'],
                    score=env.get('score'), **({'historical_fraction': env['fraction']} if 'fraction' in env else {}),
                    completed_stages=[n for n, v in env['stages'].items() if v['completed']],
                    pending_stages=[n for n, v in env['stages'].items() if not v['completed']],
                    step=env['step'], seconds_since_observation=round(time.time()-env['observed_at'], 1),
                    context=data['context'], path=str(path)))
        except (OSError, ValueError, KeyError) as exc:
            rows.append({'path': str(path), 'error': str(exc)})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    args = parser.parse_args()
    print(json.dumps(collect(args.root), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
