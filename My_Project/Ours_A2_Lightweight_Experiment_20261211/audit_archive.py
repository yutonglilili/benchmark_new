"""Verify archived evidence and frozen source identities without running a model."""
from pathlib import Path
import datetime
import gzip
import hashlib
import json
import subprocess
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parent
sys.path.insert(0, str(PROJECT))
from policies.ours.tool_pool.storage import identity


def read(path):
    return json.loads(Path(path).read_text())


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def git(*args, cwd=PROJECT):
    return subprocess.check_output(['git', *args], cwd=cwd, text=True).strip()


m = read(ROOT / 'manifest.json')
plan = read(ROOT / 'plan_identity.json')
assert digest(plan['source']) == plan['sha256'] == digest(ROOT / plan['archive'])
plan_git_status = git('status', '--short', '--', plan['source'])
production = read(ROOT / 'production_source.json')
assert git('rev-parse', production['commit']) == production['commit']
assert digest(ROOT / production['patch']) == production['sha256']
assert not git('diff', '--name-only', production['commit'], '--', 'policies/ours', 'robolab', 'scripts/ours')
default_changes = git('diff', '--name-only', m['arms']['E0']['commit'], '--', 'policies/ours', 'robolab', 'scripts/ours').splitlines()
assert set(default_changes) == {
    'My_Project/scripts/ours/experiments/workload.py',
    'My_Project/scripts/ours/tests/test_stagewise_replay.py',
}
arms = {}
for name, arm in m['arms'].items():
    actual = git('rev-parse', 'HEAD', cwd=arm['project_root'])
    status = git('status', '--porcelain', cwd=arm['project_root'])
    assert actual == arm['commit'] and not status, (name, actual, status)
    arms[name] = dict(commit=actual, clean=True)

assert digest(Path(m['source_execution']['path']) / 'resolved.json') == m['source_execution']['resolved_sha256']
with gzip.open(ROOT / 'source_inputs.json.gz', 'rt') as stream:
    inventory = json.load(stream)
files = inventory['files']
assert len(files) == m['source_inputs']['file_count']
inventory_hash = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
assert inventory_hash == m['source_inputs']['files_sha256']
del inventory, files

summary = read(ROOT / 'summary.json')
a2 = [row for row in summary['rows'] if row['role'] == 'A2']
a3 = [row for row in summary['rows'] if row['role'] == 'A3']
assert len(a2) == 5 and len(a3) == 2
assert all(row['delivery'] == 'accepted' and row['usage_complete'] and row['run_outcome'] == 'complete' for row in a2 + a3)
assert all(row['repair_index'] == 0 for row in a2 + a3)
assert all(read(ROOT / name)['state'] == 'complete' for name in ('screen_status.json', 'confirmation_status.json', 'chain_status.json'))
assert 'Ran 70 tests' in (ROOT / 'validation/final_default_cpu.log').read_text()
assert (ROOT / 'validation/final_default_cpu.log').read_text().strip().endswith('OK')

scientific_files = 0
preparations = 0
for row in read(ROOT / 'receipt_index.json'):
    parts = Path(row['run']).parts[:3]
    folder = ROOT / 'accepted' / ('_'.join((*parts, 'target_critic')))
    state = read(ROOT / 'receipts' / row['run'] / 'a2_state_summary.json')
    for name, expected in state['source_files'].items():
        assert digest(folder / name) == expected, folder / name
        scientific_files += 1
    assert digest(ROOT / row['archived_preparation']) == row['archive_sha256']
    with gzip.open(ROOT / row['archived_preparation'], 'rt') as stream:
        assert identity(json.load(stream)) == row['prepared_result_identity']
    for version in row['preparation_history']:
        assert digest(ROOT / version['archive']) == version['sha256']
        preparations += 1

chain_rows = 0
resolved_payloads = 0
chains = read(ROOT / 'chain_index.json')
assert len(chains) == 2
for chain in chains:
    assert chain['status'] == 'complete' and chain['formal_case_results'] == 144
    assert len(chain['new_candidates']) == 3
    folder = ROOT / 'chains' / '_'.join(Path(chain['run']).parts[:3])
    records = list((folder / 'case_results').glob('*/*.json'))
    assert len(records) == chain['formal_case_results']
    chain_rows += len(records)
    for path in records:
        value = read(path)
        for name, payload in value['resolved'].items():
            assert identity(payload) == value['record'][name + '_ref']['sha256'], path
            resolved_payloads += 1
    for version in chain['new_candidates']:
        assert identity(read(folder / 'artifacts' / (version + '.json'))['implementation']) == version

subprocess.run([
    'git', 'diff', '--cached', '--check', '--', '.',
    ':(exclude)' + ROOT.name + '/code_changes/*.patch',
], cwd=PROJECT, check=True)

audit_path = ROOT / 'validation/final_archive_audit.json'
stdout_path = ROOT / 'validation/final_archive_audit.log'
paths = list(ROOT.rglob('*'))
assert not any(path.is_symlink() for path in paths)
assert not any(path.name == '__pycache__' for path in paths)
archive_files = [path for path in paths if path.is_file() and path not in (audit_path, stdout_path)]
assert all(path.stat().st_size <= 100_000_000 for path in archive_files)
largest = max(archive_files, key=lambda path: path.stat().st_size)
result = dict(
    status='passed', utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
    archive_root=str(ROOT),
    size_scope='All archive files except this audit and its stdout log',
    file_count=len(archive_files), total_bytes=sum(path.stat().st_size for path in archive_files),
    largest_file=str(largest.relative_to(ROOT)), largest_bytes=largest.stat().st_size,
    max_file_bytes=100_000_000, symlinks=0, frozen_arms=arms,
    production_source_commit=production['commit'], default_source_changes_from_E0=default_changes,
    original_plan_preserved=True, original_plan_git_status=plan_git_status,
    source_inventory_files=m['source_inputs']['file_count'],
    source_inventory_hash=inventory_hash, accepted_A2=len(a2), accepted_A3=len(a3),
    complete_numeric_usage=True, host_technical_continuations=0,
    accepted_scientific_files_verified=scientific_files, preparation_versions_verified=preparations,
    formal_case_results_verified=chain_rows, resolved_payloads_verified=resolved_payloads,
    default_cpu_tests=70,
    git_whitespace_check='Passed for staged files excluding serialized code_changes/*.patch; raw unified-diff blank context lines are preserved with their verified SHA.',
    limitations='Integrity and accounting audit only. Known scientific probe failures remain reported in comparison.md and independent_checks/.',
)
data = (json.dumps(result, indent=2, ensure_ascii=False) + '\n').encode()
assert len(data) <= 100_000_000
audit_path.write_bytes(data)
print(json.dumps(result, ensure_ascii=False))
