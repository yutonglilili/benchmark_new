from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from policies.capx_family import codex_provider


def test_capx_home_override_removes_all_generic_provider_credentials(tmp_path: Path):
    home = tmp_path / "codex-home"
    home.mkdir()
    environment = codex_provider.capx_codex_environment({
        "CAPX_CODEX_HOME": str(home),
        "CODEX_HOME": "/relay",
        "OPENAI_API_KEY": "secret",
        "OPENAI_BASE_URL": "https://relay.invalid/v1",
        "ASPIRE_OPENAI_API_KEY": "secret-2",
        "CODEX_ACCESS_TOKEN": "secret-3",
        "CODEX_OAUTH_ACCESS_TOKEN": "secret-4",
    })

    assert environment["CODEX_HOME"] == str(home.resolve())
    assert environment["CAPX_CODEX_HOME"] == str(home)
    assert not codex_provider._CAPX_CREDENTIAL_ENV.intersection(environment)


def test_proxy_home_requires_api_key_and_endpoint(tmp_path: Path):
    home = tmp_path / "codex-home"
    home.mkdir()
    (home / "auth.json").write_text('{"OPENAI_API_KEY":"proxy-key"}')
    (home / "config.toml").write_text(
        'model_provider = "openai"\nopenai_base_url = "http://proxy.test"\n'
    )
    environment = codex_provider.capx_codex_environment({
        "CAPX_CODEX_HOME": str(home),
        "CAPX_ACCOUNT_CHANNEL": "codex_proxy",
        "OPENAI_BASE_URL": "https://wrong.test",
    })
    assert environment["CODEX_HOME"] == str(home.resolve())
    assert "OPENAI_BASE_URL" not in environment


def test_messages_to_codex_input_preserves_roles_text_and_images():
    inputs = codex_provider.messages_to_codex_input([
        {"role": "system", "content": "system prompt"},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "inspect"},
                {
                    "type": "image_url",
                    "image_url": {"url": "data:image/png;base64,AAAA", "detail": "high"},
                },
            ],
        },
    ])

    assert inputs[:4] == [
        {"type": "text", "text": "[SYSTEM]\nsystem prompt"},
        {"type": "text", "text": "[USER]"},
        {"type": "text", "text": "inspect"},
        {"type": "image", "url": "data:image/png;base64,AAAA", "detail": "high"},
    ]
    assert "Do not use tools" in inputs[-1]["text"]


def test_messages_to_codex_input_rejects_unknown_content_type():
    with pytest.raises(ValueError, match="unsupported"):
        codex_provider.messages_to_codex_input([
            {"role": "user", "content": [{"type": "audio", "audio": "x"}]}
        ])


def test_query_codex_cli_isolated_request_and_provenance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    calls: list[dict] = []
    closed: list[Path] = []

    def fake_run(**kwargs):
        calls.append(kwargs)
        kwargs["response_path"].write_text("{}", encoding="utf-8")
        kwargs["log_path"].write_text("ok\n", encoding="utf-8")
        return 0, {
            "result": "```python\npass\n```",
            "usage": {"output_tokens": 7},
            "provider_response_ids": ["response-1"],
        }

    monkeypatch.setenv("CAPX_PROVIDER_ARTIFACT_DIR", str(tmp_path / "provider"))
    monkeypatch.setenv("CAPX_ACCOUNT_CHANNEL", "chatgpt_oauth_official")
    monkeypatch.setenv("ASPIRE_AGENT_MAX_CONCURRENCY", "2")
    monkeypatch.setattr(codex_provider, "run_codex_cli_agent", fake_run)
    monkeypatch.setattr(
        codex_provider, "close_codex_cli_session", lambda workspace: closed.append(workspace)
    )
    result = codex_provider.query_codex_cli(
        SimpleNamespace(
            model="gpt-5.5",
            reasoning_effort="medium",
            max_tokens=20480,
            temperature=0.7,
        ),
        [{"role": "user", "content": "write code"}],
    )

    assert result["content"].startswith("```python")
    assert result["provider"] == "codex_cli"
    assert calls[0]["model"] == "gpt-5.5"
    assert calls[0]["reasoning_effort"] == "medium"
    assert calls[0]["disable_builtin_tools"] is True
    assert calls[0]["timeout_seconds"] == 200
    assert calls[0]["max_transient_attempts"] == 1
    assert "ASPIRE_AGENT_MAX_CONCURRENCY" not in calls[0]["environment"]
    assert closed == [calls[0]["workspace"]]
    request = json.loads(next((tmp_path / "provider").glob("request_*/request.json")).read_text())
    assert request["requested_temperature_label"] == 0.7
    assert request["temperature_applied"] is False
    assert request["tools_enabled"] is False
    assert request["account_channel"] == "chatgpt_oauth_official"
    assert request["provider_concurrency_limit"] is None


def test_query_codex_cli_retries_upstream_server_errors_like_original_capx(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    calls: list[dict] = []
    sleeps: list[float] = []

    def fake_run(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            return 1, {
                "is_error": True,
                "terminal_status": "failed",
                "stderr": "HTTP 503 Service Unavailable",
                "result": "provider failed",
            }
        return 0, {
            "is_error": False,
            "result": "```python\npass\n```",
            "usage": {},
            "provider_response_ids": ["response-2"],
        }

    monkeypatch.setenv("CAPX_PROVIDER_ARTIFACT_DIR", str(tmp_path / "provider"))
    monkeypatch.setattr(codex_provider, "run_codex_cli_agent", fake_run)
    monkeypatch.setattr(codex_provider, "close_codex_cli_session", lambda _workspace: None)
    monkeypatch.setattr(codex_provider.random, "uniform", lambda _low, _high: 0.0)
    monkeypatch.setattr(codex_provider.time, "sleep", sleeps.append)

    result = codex_provider.query_codex_cli(
        SimpleNamespace(
            model="gpt-5.5",
            reasoning_effort="medium",
            max_tokens=20480,
            temperature=0.1,
        ),
        [{"role": "user", "content": "write code"}],
    )

    assert result["content"].startswith("```python")
    assert len(calls) == 2
    assert sleeps == [240.0]
    assert all(call["timeout_seconds"] == 200 for call in calls)
    assert all(call["max_transient_attempts"] == 1 for call in calls)


def test_query_codex_cli_does_not_retry_non_upstream_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    calls: list[dict] = []

    def fake_run(**kwargs):
        calls.append(kwargs)
        return 1, {
            "is_error": True,
            "terminal_status": "failed",
            "stderr": "HTTP 429 Too Many Requests",
            "result": "rate limited",
        }

    monkeypatch.setenv("CAPX_PROVIDER_ARTIFACT_DIR", str(tmp_path / "provider"))
    monkeypatch.setattr(codex_provider, "run_codex_cli_agent", fake_run)
    monkeypatch.setattr(codex_provider, "close_codex_cli_session", lambda _workspace: None)

    with pytest.raises(RuntimeError, match="rate limited"):
        codex_provider.query_codex_cli(
            SimpleNamespace(
                model="gpt-5.5",
                reasoning_effort="medium",
                max_tokens=20480,
                temperature=0.1,
            ),
            [{"role": "user", "content": "write code"}],
        )

    assert len(calls) == 1
