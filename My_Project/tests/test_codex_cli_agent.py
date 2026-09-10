from __future__ import annotations

import json
import os
from types import SimpleNamespace
from pathlib import Path

from robolab.benchmark import codex_cli_agent


class _FakeProcess:
    def __init__(self):
        self.returncode = None

    def poll(self):
        return self.returncode


class _FakeSession:
    instances = []

    def __init__(self, **kwargs):
        self.workspace = kwargs["workspace"]
        self.private_home = kwargs["private_home"]
        self.temp_dir = kwargs["temp_dir"]
        self.environment = kwargs["environment"]
        self.thread_id = kwargs.get("thread_id") or "thread-1"
        self.process = _FakeProcess()
        self.command = [kwargs["executable"], "app-server", "--listen", "stdio://"]
        self.turns = []
        self.__class__.instances.append(self)

    def turn(self, prompt, *, timeout):
        self.turns.append((prompt, timeout))
        return {
            "text": "written",
            "usage": {"input_tokens": 12, "output_tokens": 7, "thinking_tokens": 2},
            "response_ids": ["item-1"],
            "terminal_status": "completed",
            "stderr": "",
        }

    def close(self):
        self.process.returncode = 0


def test_codex_inner_sandbox_defers_to_outer_landlock_policy():
    # workspace-write launches bubblewrap and hangs on the benchmark host,
    # where unprivileged user namespaces are disabled. dangerFullAccess is
    # safe here only because the app-server is started under Landlock.
    assert codex_cli_agent._CODEX_SANDBOX_MODE == "danger-full-access"
    assert codex_cli_agent._CODEX_SANDBOX_POLICY == {"type": "dangerFullAccess"}


def test_app_server_reader_drains_multiple_buffered_json_events():
    read_fd, write_fd = os.pipe()
    try:
        os.write(write_fd, b'{"event":1}\n{"event":2}\n')
        os.close(write_fd)
        write_fd = -1

        class Process:
            stdout = os.fdopen(read_fd, "rb", buffering=0)

        session = object.__new__(codex_cli_agent._CodexAppServerSession)
        session.process = Process()
        session._stdout_buffer = b""
        session._stderr_lines = []
        assert session._read_line(1) == {"event": 1}
        assert session._read_line(1) == {"event": 2}
        session.process.stdout.close()
    finally:
        if write_fd >= 0:
            os.close(write_fd)


def test_cli_agent_is_rooted_at_private_workspace_and_records_usage(monkeypatch, tmp_path: Path):
    workspace = tmp_path / "role-workspace"
    workspace.mkdir()
    _FakeSession.instances.clear()
    monkeypatch.setattr(codex_cli_agent, "_CodexAppServerSession", _FakeSession)
    codex_cli_agent.close_codex_cli_sessions()
    rc, payload = codex_cli_agent.run_codex_cli_agent(
        prompt="write the report",
        model="gpt-5.5",
        reasoning_effort="medium",
        workspace=workspace,
        response_path=tmp_path / "invocation/response.json",
        log_path=tmp_path / "invocation/agent.log",
        timeout_seconds=30,
        max_output_tokens=20,
    )

    assert rc == 0
    assert payload["provider"] == "codex_cli"
    assert payload["session_id"] == "thread-1"
    assert payload["usage"]["input_tokens"] == 12
    assert payload["usage"]["output_tokens"] == 7
    session = _FakeSession.instances[0]
    assert session.private_home != Path("~/.codex").expanduser()
    assert session.workspace == workspace
    assert session.turns and "Controller constraint" in session.turns[0][0]
    assert session.turns[0][1] == 30
    assert not (workspace / ".codex-home/auth.json").exists()
    assert json.loads((tmp_path / "invocation/response.json").read_text())["result"] == "written"


def test_cli_agent_fails_closed_when_reported_output_exceeds_budget(monkeypatch, tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    class BudgetSession(_FakeSession):
        def turn(self, prompt, *, timeout):
            return {
                "text": "too long",
                "usage": {"input_tokens": 1, "output_tokens": 8, "thinking_tokens": 0},
                "response_ids": [], "terminal_status": "completed", "stderr": "",
            }

    monkeypatch.setattr(codex_cli_agent, "_CodexAppServerSession", BudgetSession)
    codex_cli_agent.close_codex_cli_sessions()
    rc, payload = codex_cli_agent.run_codex_cli_agent(
        prompt="report",
        model="gpt-5.5",
        reasoning_effort="low",
        workspace=workspace,
        response_path=tmp_path / "response.json",
        log_path=tmp_path / "agent.log",
        timeout_seconds=30,
        max_output_tokens=3,
    )

    assert rc == 1
    assert payload["is_error"] is True
    assert payload["terminal_reason"] == "budget_exceeded"
    assert "budget exceeded" in payload["result"]


def test_cli_agent_resume_uses_recorded_session_without_changing_workspace(monkeypatch, tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    instances = []

    class ResumeSession(_FakeSession):
        def __init__(self, **kwargs):
            instances.append(kwargs)
            super().__init__(**kwargs)

    monkeypatch.setattr(codex_cli_agent, "_CodexAppServerSession", ResumeSession)
    codex_cli_agent.close_codex_cli_sessions()
    codex_cli_agent.run_codex_cli_agent(
        prompt="continue",
        model="gpt-5.5",
        reasoning_effort="medium",
        workspace=workspace,
        response_path=tmp_path / "response.json",
        log_path=tmp_path / "agent.log",
        timeout_seconds=10,
        max_output_tokens=20,
        session_id="prior-id",
    )
    assert instances[0]["thread_id"] == "prior-id"
    assert _FakeSession.instances[-1].thread_id == "prior-id"


def test_cli_agent_uses_explicit_codex_home_without_leaking_secret(monkeypatch, tmp_path: Path):
    source_home = tmp_path / "source-codex"
    source_home.mkdir()
    (source_home / "auth.json").write_text(
        '{"OPENAI_API_KEY":"secret-value"}\n', encoding="utf-8"
    )
    (source_home / "config.toml").write_text(
        'model_provider = "proxy"\n'
        '[model_providers.proxy]\n'
        'base_url = "https://proxy.invalid/v1"\n'
        'wire_api = "responses"\n',
        encoding="utf-8",
    )
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    monkeypatch.setattr(codex_cli_agent, "_CodexAppServerSession", _FakeSession)
    codex_cli_agent.close_codex_cli_sessions()
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    rc, payload = codex_cli_agent.run_codex_cli_agent(
        prompt="report",
        model="gpt-5.5",
        reasoning_effort="low",
        workspace=workspace,
        response_path=tmp_path / "response.json",
        log_path=tmp_path / "agent.log",
        timeout_seconds=30,
        max_output_tokens=10,
        environment={"CODEX_HOME": str(source_home)},
    )
    assert rc == 0
    assert not (workspace / "auth.json").exists()
    assert "secret-value" not in json.dumps(payload)
    config = codex_cli_agent.inspect_codex_configuration({"CODEX_HOME": str(source_home)})
    assert config["base_url"] == "https://proxy.invalid/v1"
    assert config["auth_source"] == "auth.json"


def test_access_token_is_passed_to_cli_but_not_persisted(monkeypatch, tmp_path: Path):
    source_home = tmp_path / "source-codex"
    source_home.mkdir()
    (source_home / "auth.json").write_text(
        '{"OPENAI_API_KEY":"stale-key"}\n', encoding="utf-8"
    )
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    _FakeSession.instances.clear()
    monkeypatch.setattr(codex_cli_agent, "_CodexAppServerSession", _FakeSession)
    codex_cli_agent.close_codex_cli_sessions()

    rc, _ = codex_cli_agent.run_codex_cli_agent(
        prompt="write",
        model="gpt-5.5",
        reasoning_effort="low",
        workspace=workspace,
        response_path=tmp_path / "response.json",
        log_path=tmp_path / "agent.log",
        timeout_seconds=10,
        max_output_tokens=10,
        environment={
            "CODEX_HOME": str(source_home),
            "CODEX_ACCESS_TOKEN": "ephemeral-token",
        },
    )

    assert rc == 0
    session = _FakeSession.instances[-1]
    assert session.private_home != source_home
    assert not (session.private_home / "auth.json").exists()
    assert session.environment["CODEX_ACCESS_TOKEN"] == "ephemeral-token"


def test_chatgpt_auth_cache_is_distinguished_from_api_key(tmp_path: Path):
    home = tmp_path / "codex"
    home.mkdir()
    (home / "auth.json").write_text(
        json.dumps({
            "auth_mode": "chatgpt",
            "OPENAI_API_KEY": None,
            "tokens": {
                "access_token": "a",
                "refresh_token": "r",
                "account_id": "id",
            },
        }),
        encoding="utf-8",
    )
    result = codex_cli_agent.inspect_codex_configuration({"CODEX_HOME": str(home)})
    assert result["auth_source"] == "auth.json_chatgpt"


def test_oauth_env_is_materialized_in_private_home_only(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    configured = {
        "CODEX_OAUTH_ACCESS_TOKEN": "access",
        "CODEX_OAUTH_REFRESH_TOKEN": "refresh",
        "CODEX_OAUTH_ACCOUNT_ID": "account",
        "CODEX_OAUTH_ID_TOKEN": "identity",
    }

    private_home = codex_cli_agent._prepare_private_codex_home(workspace, configured)

    payload = json.loads((private_home / "auth.json").read_text(encoding="utf-8"))
    assert payload["auth_mode"] == "chatgpt"
    assert payload["tokens"] == {
        "access_token": "access",
        "refresh_token": "refresh",
        "account_id": "account",
        "id_token": "identity",
    }
    assert configured["CODEX_HOME"] == str(private_home)
    assert not (workspace / "auth.json").exists()


def test_oauth_env_is_hidden_from_codex_child_environment(monkeypatch, tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    _FakeSession.instances.clear()
    monkeypatch.setattr(codex_cli_agent, "_CodexAppServerSession", _FakeSession)
    codex_cli_agent.close_codex_cli_sessions()

    rc, _ = codex_cli_agent.run_codex_cli_agent(
        prompt="write",
        model="gpt-5.5",
        reasoning_effort="low",
        workspace=workspace,
        response_path=tmp_path / "response.json",
        log_path=tmp_path / "agent.log",
        timeout_seconds=10,
        max_output_tokens=10,
        environment={
            "CODEX_OAUTH_ACCESS_TOKEN": "access",
            "CODEX_OAUTH_REFRESH_TOKEN": "refresh",
            "CODEX_OAUTH_ACCOUNT_ID": "account",
        },
    )

    assert rc == 0
    child_environment = _FakeSession.instances[-1].environment
    assert all(not name.startswith("CODEX_OAUTH_") for name in child_environment)
    assert (Path(child_environment["CODEX_HOME"]) / "auth.json").is_file()


def test_inspect_and_probe_oauth_env_use_ephemeral_home(monkeypatch, tmp_path: Path):
    environment = {
        "CODEX_OAUTH_ACCESS_TOKEN": "access",
        "CODEX_OAUTH_REFRESH_TOKEN": "refresh",
        "CODEX_OAUTH_ACCOUNT_ID": "account",
        "CODEX_HOME": str(tmp_path / "does-not-exist"),
    }
    metadata = codex_cli_agent.inspect_codex_configuration(environment)
    assert metadata["auth_source"] == "oauth_env"
    assert metadata["auth_present"] is False

    observed = {}

    def fake_run(command, *, env, **_kwargs):
        observed["command"] = command
        observed["home"] = env["CODEX_HOME"]
        observed["has_auth"] = (Path(env["CODEX_HOME"]) / "auth.json").is_file()
        observed["oauth_names"] = [name for name in env if name.startswith("CODEX_OAUTH_")]
        return SimpleNamespace(returncode=0, stdout="Logged in using ChatGPT\n", stderr="")

    monkeypatch.setattr(codex_cli_agent.subprocess, "run", fake_run)
    result = codex_cli_agent.probe_codex_authentication(environment=environment)

    assert result == {"status": "passed", "auth_source": "oauth_env"}
    assert observed["command"][-2:] == ["login", "status"]
    assert observed["has_auth"] is True
    assert observed["oauth_names"] == []
    assert not Path(observed["home"]).exists()
