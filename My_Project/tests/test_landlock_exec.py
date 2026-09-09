from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import pytest

from robolab.benchmark.landlock_exec import _install_policy


def _run_landlocked(workspace: Path, source: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "robolab.benchmark.landlock_exec",
            "--root",
            str(workspace),
            "--",
            sys.executable,
            "-c",
            source,
        ],
        text=True,
        capture_output=True,
        check=False,
    )


@pytest.mark.skipif(sys.platform != "linux", reason="Landlock is Linux-only")
def test_landlock_allows_workspace_and_denies_sibling_reads(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    secret = Path(__file__).resolve().parents[1] / "ASPIRE_EXPERIMENT_PROTOCOL_BASELINE.md"
    assert secret.is_file()

    allowed = _run_landlocked(
        workspace,
        "from pathlib import Path; Path('result.txt').write_text('ok'); print(Path('result.txt').read_text())",
    )
    if "Landlock is unavailable" in allowed.stderr:
        pytest.skip(allowed.stderr)
    assert allowed.returncode == 0, allowed.stderr
    assert (workspace / "result.txt").read_text(encoding="utf-8") == "ok"

    denied = _run_landlocked(
        workspace,
        f"from pathlib import Path; print(Path({str(secret)!r}).read_text())",
    )
    assert denied.returncode != 0
    assert "PermissionError" in denied.stderr


@pytest.mark.skipif(sys.platform != "linux", reason="Landlock is Linux-only")
def test_landlock_denies_project_root_from_campaign_workspace(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    project_file = Path(__file__).resolve().parents[1] / "ASPIRE_EXPERIMENT_PROTOCOL_BASELINE.md"
    assert project_file.is_file()

    denied = _run_landlocked(
        workspace,
        f"from pathlib import Path; print(Path({str(project_file)!r}).read_text())",
    )
    if "Landlock is unavailable" in denied.stderr:
        pytest.skip(denied.stderr)
    assert denied.returncode != 0
    assert "PermissionError" in denied.stderr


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
