"""Bind journalled batch outputs before deterministic candidate materialization."""
from pathlib import Path

from robolab.benchmark.aspire_execution import digest
from .artifacts import read_json, safe_file, write_json


def freeze_outputs(root, workspace, stage, facts):
    output = Path(workspace) / facts['output']
    if output.is_symlink() or not output.resolve().is_relative_to((Path(workspace) / 'outputs').resolve()):
        raise ValueError('batch output must stay in its generating workspace')
    hashes = {}
    for name in facts['allowed_write_files']:
        path = output / name
        hashes[name] = digest(safe_file(output, name)) if path.exists() or path.is_symlink() else None
    value = {'mode': facts['mode'], 'output': facts['output'], 'files': hashes}
    record = Path(root) / 'batch_deliveries' / (stage + '.json')
    if record.exists():
        if read_json(record) != value:
            raise ValueError('journalled batch output changed on resume: ' + stage)
    else:
        write_json(record, value)
        record.chmod(0o444)
    return value
