from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import tempfile
import hashlib
import json

import pytest

from robolab.benchmark.landlock_exec import _install_policy


def _run_landlocked(workspace: Path, source: str) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory(dir=Path.home()) as sandbox:
        return subprocess.run(
        [
            sys.executable,
            "-m",
            "robolab.benchmark.landlock_exec",
            "--root",
            str(workspace),
            '--sandbox-root', sandbox,
            "--",
            sys.executable,
            "-c",
            source,
        ],
        text=True,
        capture_output=True,
        check=False,
    )


@pytest.mark.skipif(sys.platform != 'linux', reason='Landlock is Linux-only')
def test_task_uses_private_gnu_ls_without_changing_host(tmp_path: Path):
    workspace = tmp_path / 'workspace'
    (workspace / 'inputs').mkdir(parents=True)
    (workspace / 'inputs' / 'space name').write_text('public')
    host_hash = hashlib.sha256(Path('/usr/bin/ls').read_bytes()).hexdigest()
    native = Path(__file__).resolve().parents[2] / 'configs/harness/native/coreutils'
    expected = json.loads((native / 'manifest.json').read_text())['files']['ls']
    source = f'''
import hashlib, os, subprocess
from pathlib import Path
for command in ('ls', '/usr/bin/ls', '/bin/ls'):
    result = subprocess.run([command, '-1', 'inputs'], text=True, capture_output=True)
    assert result.returncode == 0 and result.stdout == 'space name\\n', result
assert hashlib.sha256(Path('/usr/bin/ls').read_bytes()).hexdigest() == {expected!r}
os.chdir('/tmp/scratch')
Path('scratch-file').write_text('temporary')
assert subprocess.check_output(['ls', '-1'], text=True) == 'scratch-file\\n'
assert subprocess.run(['ls', '--invalid-option'], capture_output=True).returncode == 2
try:
    Path('/usr/bin/ls').write_bytes(b'changed')
    raise AssertionError('runtime writable')
except OSError as exc:
    assert exc.errno in (13, 30)
'''
    result = _run_landlocked(workspace, source)
    assert result.returncode == 0, result.stderr
    assert hashlib.sha256(Path('/usr/bin/ls').read_bytes()).hexdigest() == host_hash


@pytest.mark.skipif(sys.platform != 'linux', reason='Landlock is Linux-only')
def test_installed_command_aliases_work_and_remain_readonly(tmp_path: Path):
    workspace = tmp_path / 'workspace'
    (workspace / 'inputs').mkdir(parents=True)
    (workspace / 'inputs' / 'words.txt').write_text('alpha beta\n')
    secret = tmp_path / 'private.txt'
    secret.write_text('not published')
    commands = ('/usr/bin/awk', '/usr/bin/which')
    hashes = {name: hashlib.sha256(Path(name).read_bytes()).hexdigest() for name in commands}
    source = f'''
import subprocess
from pathlib import Path
assert subprocess.check_output(['awk', '{{print $2}}', 'inputs/words.txt'], text=True) == 'beta\\n'
found = subprocess.check_output(['which', 'bash'], text=True).strip()
assert Path(found).samefile('/usr/bin/bash')
for name in {commands!r}:
    with Path(name).open('rb') as stream:
        assert stream.read(4)
    try:
        Path(name).open('r+b')
        raise AssertionError('runtime command writable: ' + name)
    except OSError as exc:
        assert exc.errno in (13, 30)
assert not Path({str(secret)!r}).exists()
assert not Path('/etc/passwd').exists()
'''
    result = _run_landlocked(workspace, source)
    assert result.returncode == 0, result.stderr
    assert {name: hashlib.sha256(Path(name).read_bytes()).hexdigest() for name in commands} == hashes


@pytest.mark.skipif(sys.platform != "linux", reason="Landlock is Linux-only")
def test_landlock_allows_workspace_and_denies_sibling_reads(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "outputs").mkdir()
    secret = Path(__file__).resolve().parents[2] / "ASPIRE_EXPERIMENT_PROTOCOL_BASELINE.md"
    assert secret.is_file()

    allowed = _run_landlocked(
        workspace,
        "from pathlib import Path; Path('outputs/result.txt').write_text('ok'); print(Path('outputs/result.txt').read_text())",
    )
    if "Landlock is unavailable" in allowed.stderr:
        pytest.skip(allowed.stderr)
    assert allowed.returncode == 0, allowed.stderr
    assert (workspace / "outputs/result.txt").read_text(encoding="utf-8") == "ok"

    denied = _run_landlocked(
        workspace,
        f"from pathlib import Path; print(Path({str(secret)!r}).read_text())",
    )
    assert denied.returncode != 0
    assert "FileNotFoundError" in denied.stderr  # host checkout is absent from the Actor root


@pytest.mark.skipif(sys.platform != "linux", reason="Landlock is Linux-only")
def test_landlock_denies_project_root_from_campaign_workspace(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "outputs").mkdir()
    project_file = Path(__file__).resolve().parents[2] / "ASPIRE_EXPERIMENT_PROTOCOL_BASELINE.md"
    assert project_file.is_file()

    denied = _run_landlocked(
        workspace,
        f"from pathlib import Path; print(Path({str(project_file)!r}).read_text())",
    )
    if "Landlock is unavailable" in denied.stderr:
        pytest.skip(denied.stderr)
    assert denied.returncode != 0
    assert "FileNotFoundError" in denied.stderr


@pytest.mark.skipif(sys.platform != "linux", reason="Landlock is Linux-only")
def test_landlock_keeps_role_evidence_read_only_but_allows_outputs(tmp_path: Path):
    workspace = tmp_path / "workspace"
    evidence = workspace / "evidence"
    outputs = workspace / "outputs"
    evidence.mkdir(parents=True)
    outputs.mkdir()
    (evidence / "trace.jsonl").write_text("original\n", encoding="utf-8")
    source = (
        "from pathlib import Path; "
        "Path('outputs/report.md').write_text('ok'); "
        "Path('evidence/trace.jsonl').write_text('tampered')"
    )
    result = subprocess.run(
        [sys.executable, "-c", source],
        cwd=workspace,
        text=True,
        capture_output=True,
        check=False,
        preexec_fn=lambda: _install_policy(
            workspace, read_only_roots=(workspace,), private_rw_roots=(outputs,)
        ),
    )
    if "Landlock is unavailable" in result.stderr:
        pytest.skip(result.stderr)
    assert result.returncode != 0
    assert (outputs / "report.md").read_text(encoding="utf-8") == "ok"
    assert (evidence / "trace.jsonl").read_text(encoding="utf-8") == "original\n"


@pytest.mark.skipif(sys.platform != 'linux', reason='Landlock is Linux-only')
def test_registered_external_file_and_directory_are_readonly(tmp_path):
    from robolab.benchmark.readonly_evidence import register_reference, reference_roots
    workspace = tmp_path/'workspace'
    for name in ('inputs','outputs','evidence'):
        (workspace/name).mkdir(parents=True)
    public = tmp_path/'public'
    public.mkdir()
    catalog = public/'catalog.json'
    catalog.write_text('catalog')
    trial = public/'trial'
    trial.mkdir()
    (trial/'trace.json').write_text('trace')
    secret = public/'private.txt'
    secret.write_text('private')
    for name, target in [('catalog.json',catalog), ('trial',trial)]:
        alias=workspace/'evidence'/name
        alias.symlink_to(target)
        register_reference(alias,target)
    source = f"""
from pathlib import Path
assert Path('evidence/catalog.json').read_text() == 'catalog'
assert Path('evidence/trial/trace.json').read_text() == 'trace'
Path('outputs/ok').write_text('ok')
try:
    Path('evidence/catalog.json').write_text('tampered')
    raise AssertionError('evidence write allowed')
except PermissionError:
    pass
try:
    Path({str(secret)!r}).read_text()
    raise AssertionError('sibling read allowed')
except PermissionError:
    pass
"""
    roots = reference_roots(workspace)
    result=subprocess.run([sys.executable,'-c',source],cwd=workspace,text=True,capture_output=True,
        preexec_fn=lambda: _install_policy(workspace,read_only_roots=(workspace,*roots),
                                          private_rw_roots=(workspace/'outputs',)))
    assert result.returncode == 0, result.stderr
    assert catalog.read_text() == 'catalog'


def test_closeout_only_published_guidance_and_current_deliverables(tmp_path):
    from robolab.benchmark.workspace_tools import CloseoutAccess
    ws = tmp_path/'workspace'; (ws/'inputs').mkdir(parents=True)
    (ws/'outputs').mkdir(); (ws/'evidence').mkdir()
    skills = tmp_path/'frozen-skills'; skills.mkdir(); (skills/'grasp.md').write_text('published')
    (ws/'inputs/skills').symlink_to(skills, target_is_directory=True)
    (ws/'evidence/trace.txt').write_text('private to closeout')
    (ws/'inputs/task.md').write_text('guidance')
    policy = {'read_paths': ['inputs/task.md', 'outputs/task_analysis.md'],
              'read_trees': ['inputs/skills'], 'write_paths': ['outputs/task_analysis.md'],
              'write_trees': ['outputs/iter_04/candidate_A']}
    access = CloseoutAccess(ws, policy); access.active = True
    access.check('read_file', {'path': 'inputs/skills/grasp.md'})
    access.check('write_file', {'path': 'outputs/iter_04/candidate_A/code.py'})
    access.check('write_file', {'path': str(ws/'outputs/task_analysis.md')})
    denied = [
        ('read_file', 'evidence/trace.txt'), ('read_file', '/etc/passwd'),
        ('read_file', '/tmp/scratch/trace.txt'), ('write_file', 'inputs/task.md'),
        ('write_file', 'outputs/iter_03/candidate_A/code.py'),
        ('write_file', 'outputs/iter_04/candidate_A/../../escape.py'),
    ]
    for name, path in denied:
        with pytest.raises(PermissionError): access.check(name, {'path': path})
    (ws/'outputs/task_analysis.md').symlink_to(ws/'evidence/trace.txt')
    for name in ('read_file', 'write_file', 'edit_file'):
        with pytest.raises(PermissionError): access.check(name, {'path': 'outputs/task_analysis.md'})
    (skills/'escape.md').symlink_to(ws/'evidence/trace.txt')
    with pytest.raises(PermissionError): access.check('read_file', {'path': 'inputs/skills/escape.md'})
    (ws/'inputs/skills').unlink(); (ws/'inputs/skills').symlink_to(ws/'evidence', target_is_directory=True)
    with pytest.raises(PermissionError): access.check('read_file', {'path': 'inputs/skills/trace.txt'})
    for arguments in (None, {'path': []}, {'path': 1}):
        with pytest.raises(TypeError): access.check('read_file', arguments)
