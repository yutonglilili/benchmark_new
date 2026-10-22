"""Rebase copied validated packages without inheriting task-probability trust."""
from pathlib import Path
import shutil

from robolab.benchmark.aspire_execution import digest, write_json
from .artifacts import read_json, verify_bundle
from .registry import fingerprint


def relocate_skill(package, *, destination=None):
    package = Path(package)
    destination = Path(destination or package).resolve()
    manifest = read_json(package / 'bundle.json')
    context = read_json(package / 'code.py.context.json')
    imports = Path(context['import_directory']).relative_to(Path(context['working_directory']))
    files = {name: str(destination / name) for name in manifest['files']}
    for name, expected in manifest['hashes'].items():
        if digest(package / name) != expected:
            raise ValueError('copied skill changed: ' + name)
    references = {}
    for tid, reference in manifest.get('extraction_references', {}).items():
        target = package / 'extraction_references' / (tid + '.py')
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(reference['source'], target)
        if fingerprint(target.read_text()) != reference['source_hash']:
            raise ValueError('skill extraction reference changed: ' + tid)
        references[tid] = reference | {'source': str(destination / 'extraction_references' / (tid + '.py'))}
    write_json(package / 'code.py.context.json', context | {
        'working_directory': str(destination / 'workspace'),
        'import_directory': str(destination / 'workspace' / imports)})
    write_json(package / 'bundle.json', manifest | {'files': files,
        'code': str(destination / 'code.py'), 'extraction_references': references})
    for state in (package / 'critics').glob('*/state.json'):
        value = read_json(state)
        write_json(state, value | {'source': str(destination / 'critics' / state.parent.name / 'critic.py'),
                                  'status': 'diagnostic_only', 'calibrated': False,
                                  'trust_scope': 'recalibrate in the new comparison context'})
    if destination == package.resolve():
        verify_bundle(read_json(package / 'bundle.json'))


def relocate_library(root):
    for manifest in Path(root).glob('*/*/bundle.json'):
        relocate_skill(manifest.parent)
