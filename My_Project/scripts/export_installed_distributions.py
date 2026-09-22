"""Export named, already-installed distributions for an isolated peer overlay.

Stdout is a tar stream containing only RECORD-listed site-package files; source
environments are never modified. Console entry points outside site-packages are
deliberately excluded. Use only between matching Python/OS/architecture hosts.
"""
import importlib.metadata as metadata
import json
from pathlib import Path
import sys
import sysconfig
import tarfile


def main():
    site = Path(sysconfig.get_paths()['purelib']).resolve()
    files = set()
    versions = {}
    for name in sys.argv[1:]:
        dist = metadata.distribution(name)
        versions[name] = dist.version
        if not dist.files:
            raise RuntimeError(f'{name} has no installed-file manifest')
        for item in dist.files:
            path = Path(dist.locate_file(item)).absolute()
            if '..' in path.relative_to(site).parts:
                continue
            if not path.is_file():
                continue
            if not path.resolve().is_relative_to(Path(sys.prefix).resolve()):
                raise RuntimeError(f'Package symlink outside source environment: {path}')
            files.add(path)
    print(json.dumps({'source': sys.prefix, 'versions': versions, 'files': len(files)}), file=sys.stderr)
    with tarfile.open(fileobj=sys.stdout.buffer, mode='w|', dereference=True) as archive:
        for path in sorted(files):
            archive.add(path, arcname=str(path.relative_to(site)), recursive=False)


if __name__ == '__main__':
    main()
