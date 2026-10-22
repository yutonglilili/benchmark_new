#!/usr/bin/env python3
"""Sequence the existing single-skill, multi-skill and frozen-transfer experiment."""
import argparse
from pathlib import Path
import sys
import yaml
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.benchmark import main as benchmark


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path, help='YAML: config plus batches mapping to task ID lists')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--resume', action='store_true')
    args = parser.parse_args(argv)
    manifest = yaml.safe_load(args.manifest.read_text())
    batches = ('single_skill', 'multi_skill', 'zero_shot')
    if set(manifest['batches']) != set(batches):
        raise ValueError('Expected single_skill, multi_skill and zero_shot task lists')
    skills = None
    for batch in batches:
        root = args.output.resolve() / batch
        command = ['run', '--architecture', 'aspire-transfer' if batch == 'zero_shot' else 'aspire',
            '--config', str(manifest['config']), '--output', str(root), '--tasks', *manifest['batches'][batch]]
        if skills is not None: command += ['--skill-library', str(skills)]
        if args.resume and root.exists(): command += ['--resume']
        result = benchmark(command)
        if result: return result
        skills = root / 'aspire/skill-library/frozen'
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
