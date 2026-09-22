"""Recoverably clear only the superseded Harness experiment directories."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]


def main():
    sources = [ROOT / 'outputs' / name for name in ['harness_integration', 'harness_node1', 'harness_node4']]
    sources = [p for p in sources if p.exists()]
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():
            continue
        try:
            if proc.stat().st_uid != os.getuid():
                continue
            command = (proc / 'cmdline').read_bytes().decode(errors='replace').replace('\0', ' ')
            cwd = (proc / 'cwd').resolve()
        except (OSError, PermissionError):
            continue
        if any(str(source) in command or source == cwd or source in cwd.parents for source in sources):
            raise RuntimeError(f'Experiment still has a live owned process: {proc.name}')
    target = ROOT / 'outputs' / ('archived_harness_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    target.mkdir(exist_ok=False)
    queues = set()
    for source in sources:
        for path in source.rglob('manifest.yaml'):
            data = yaml.safe_load(path.read_text())
            if not isinstance(data, dict):
                continue
            value = (data.get('scheduler') or {}).get('queue_path')
            if value:
                queue = (ROOT / value).resolve()
                if queue.parent == ROOT / 'outputs/queues':
                    queues.add(queue)
    moved = []
    for source in sources:
        dest = target / source.name
        source.rename(dest)
        moved.append({'source': str(source), 'archive': str(dest)})
    (target / 'queues').mkdir()
    for queue in queues:
        for suffix in ['', '-wal', '-shm', '-journal']:
            source = Path(str(queue) + suffix)
            if source.exists():
                dest = target / 'queues' / source.name
                source.rename(dest)
                moved.append({'source': str(source), 'archive': str(dest)})
    (target / 'archive-manifest.json').write_text(json.dumps(moved, indent=2))
    print(json.dumps({'recoverable_archive': str(target), 'moved_paths': len(moved)}, indent=2))


if __name__ == '__main__':
    main()
