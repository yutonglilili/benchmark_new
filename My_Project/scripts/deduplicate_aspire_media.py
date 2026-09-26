"""Migrate quiescent ASPIRE reasoning media to the immutable media cache.

Run only with evaluation controllers stopped. Native replay artifacts are never
linked or modified. Each replacement is atomic and its bytes are verified.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from robolab.benchmark.aspire_workspace import _copy_if_changed


def migrate(root: Path, report: Path) -> None:
    root = root.resolve()
    for process in Path('/proc').iterdir():
        if not process.name.isdigit() or int(process.name) == os.getpid():
            continue
        try:
            command = (process / 'cmdline').read_bytes().split(b'\0')
        except (OSError, ProcessLookupError):
            continue
        args = [arg.decode(errors='replace') for arg in command]
        if any(str(root) in arg for arg in args) and any(
            Path(arg).name in {'run_aspire_campaign.py', 'run_aspire_parallel_campaign.py',
                               'run_aspire_wave_campaign.py', 'benchmark.py'} for arg in args
        ):
            raise RuntimeError(f'Run controller is still alive: {process.name}')
    media = []
    cache_roots = []
    for reasoning in root.glob('run/aspire/waves/*/campaign/children/*/tasks/*/reasoning'):
        cache_roots.append(reasoning / '.media-cache')
        for workspace in reasoning.iterdir():
            evidence = workspace / 'evidence'
            if evidence.is_dir():
                media.extend(p for p in evidence.rglob('*') if p.is_file()
                             and not p.is_symlink()
                             and p.suffix.lower() in {'.npy', '.npz', '.png', '.jpg', '.jpeg'})
    if not media:
        raise RuntimeError('No reasoning media found; check run root')

    def allocated():
        seen = set()
        size = 0
        paths = media + [p for c in cache_roots for p in c.rglob('*') if p.is_file()]
        for path in paths:
            s = path.stat()
            identity = (s.st_dev, s.st_ino)
            if identity not in seen:
                seen.add(identity)
                size += s.st_blocks * 512
        return size

    started = time.time()
    before = allocated()
    report.parent.mkdir(parents=True, exist_ok=True)
    journal = report.with_suffix('.files.jsonl')
    with journal.open('w') as stream:
        for index, path in enumerate(sorted(media), 1):
            s = path.stat()
            expected = sha256(path.read_bytes()).hexdigest()
            parent_mode = stat.S_IMODE(path.parent.stat().st_mode)
            try:
                path.parent.chmod(parent_mode | stat.S_IWUSR)
                _copy_if_changed(path, path, deduplicate_existing=True)
            finally:
                path.parent.chmod(parent_mode)
            actual = sha256(path.read_bytes()).hexdigest()
            if actual != expected or path.stat().st_mode & 0o222:
                raise RuntimeError(f'Media integrity/permissions failed: {path}')
            stream.write(json.dumps({'path': str(path.relative_to(root)), 'bytes': s.st_size,
                                     'sha256_before': expected, 'sha256_after': actual}) + '\n')
            if index % 2000 == 0:
                stream.flush()
                print(f'verified {index}/{len(media)}', flush=True)
    after = allocated()
    result = {'files_verified': len(media), 'allocated_before': before,
              'allocated_after': after, 'bytes_saved': before-after,
              'elapsed_seconds': time.time()-started, 'journal': str(journal),
              'all_bytes_equal': True, 'native_artifacts_modified': False}
    report.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--report', required=True, type=Path)
    args = parser.parse_args()
    migrate(args.root, args.report)
