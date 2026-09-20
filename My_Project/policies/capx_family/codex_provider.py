"""Tool-free Codex CLI completion transport for the native CaP-X loop.

The ASPIRE campaign and this adapter share the same Codex authentication and
app-server implementation.  CaP-X remains the only agent/controller here:
each request is an isolated model turn with no shell, workspace, plugin, app,
skill, or robot tools, and only the returned text is handed back to CaP-X.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
from pathlib import Path
import threading
import time
import uuid
from typing import Any

from robolab.benchmark.codex_cli_agent import (
    close_codex_cli_session,
    run_codex_cli_agent,
)


_REQUEST_LOCK = threading.Lock()
_REQUEST_INDEX = 0
_CAPX_CREDENTIAL_ENV = {
    "ASPIRE_OPENAI_API_KEY",
    "ASPIRE_OPENAI_BASE_URL",
    "OPENAI_API_KEY",
    "OPENAI_BASE_URL",
    "CODEX_ACCESS_TOKEN",
    "CODEX_OAUTH_ID_TOKEN",
    "CODEX_OAUTH_ACCESS_TOKEN",
    "CODEX_OAUTH_REFRESH_TOKEN",
    "CODEX_OAUTH_ACCOUNT_ID",
    "CODEX_OAUTH_LAST_REFRESH",
}


def _next_request_id() -> str:
    global _REQUEST_INDEX
    with _REQUEST_LOCK:
        _REQUEST_INDEX += 1
        index = _REQUEST_INDEX
    return f"request_{index:06d}_{uuid.uuid4().hex[:12]}"


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def capx_codex_environment(
    environment: dict[str, str] | None = None,
) -> dict[str, str]:
    """Select an optional CaP-X-only Codex account without affecting ASPIRE."""

    configured = dict(os.environ if environment is None else environment)
    capx_home = str(configured.get("CAPX_CODEX_HOME") or "").strip()
    if not capx_home:
        return configured
    resolved_home = Path(capx_home).expanduser().resolve()
    if not resolved_home.is_dir():
        raise FileNotFoundError(f"CAPX_CODEX_HOME does not exist: {resolved_home}")
    if configured.get("CAPX_ACCOUNT_CHANNEL") == "codex_proxy":
        import tomllib

        auth_file = resolved_home / "auth.json"
        config_file = resolved_home / "config.toml"
        auth = json.loads(auth_file.read_text(encoding="utf-8"))
        config = tomllib.loads(config_file.read_text(encoding="utf-8"))
        if not auth.get("OPENAI_API_KEY") or not config.get("openai_base_url"):
            raise RuntimeError("codex_proxy requires an API key and openai_base_url in CAPX_CODEX_HOME")
    # A dedicated authenticated home is authoritative. Remove generic relay,
    # API-key, access-token, and project OAuth variables so none can override
    # its ChatGPT auth.json or reintroduce a custom endpoint.
    for name in _CAPX_CREDENTIAL_ENV:
        configured.pop(name, None)
    configured["CODEX_HOME"] = str(resolved_home)
    return configured


def messages_to_codex_input(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert OpenAI-style chat messages to ordered Codex app-server input."""

    inputs: list[dict[str, Any]] = []
    for message in messages:
        if not isinstance(message, dict):
            raise TypeError("CaP-X model messages must be objects")
        role = str(message.get("role") or "user").upper()
        content = message.get("content", "")
        if isinstance(content, str):
            inputs.append({"type": "text", "text": f"[{role}]\n{content}"})
            continue
        if not isinstance(content, list):
            raise TypeError("CaP-X message content must be text or a content list")
        inputs.append({"type": "text", "text": f"[{role}]"})
        for item in content:
            if not isinstance(item, dict):
                inputs.append({"type": "text", "text": _text(item)})
                continue
            kind = item.get("type")
            if kind in {"text", "input_text"}:
                inputs.append({"type": "text", "text": _text(item.get("text", ""))})
                continue
            if kind in {"image_url", "input_image"}:
                image = item.get("image_url")
                url = image.get("url") if isinstance(image, dict) else image
                if not isinstance(url, str) or not url:
                    raise ValueError("CaP-X image input is missing image_url")
                converted: dict[str, Any] = {"type": "image", "url": url}
                detail = item.get("detail")
                if detail is None and isinstance(image, dict):
                    detail = image.get("detail")
                if detail in {"low", "high", "auto", "original"}:
                    converted["detail"] = detail
                inputs.append(converted)
                continue
            raise ValueError(f"unsupported CaP-X model content type: {kind!r}")
    if not inputs:
        raise ValueError("CaP-X model request cannot be empty")
    inputs.append(
        {
            "type": "text",
            "text": (
                "Act only as a completion model for the supplied messages. Do not use "
                "tools or inspect files. Return exactly the response requested by the "
                "messages; CaP-X, not you, controls execution and the robot environment."
            ),
        }
    )
    return inputs


def _request_manifest(
    *,
    model: str,
    reasoning_effort: str,
    max_tokens: int,
    temperature: float,
    inputs: list[dict[str, Any]],
    concurrency_limit: int | None,
) -> dict[str, Any]:
    image_urls = [item["url"] for item in inputs if item.get("type") == "image"]
    text_inputs = [item.get("text", "") for item in inputs if item.get("type") == "text"]
    return {
        "schema_version": 1,
        "provider": "codex_cli",
        "account_channel": os.environ.get("CAPX_ACCOUNT_CHANNEL", "unspecified"),
        "model": model,
        "reasoning_effort": reasoning_effort,
        "max_output_tokens": int(max_tokens),
        "requested_temperature_label": float(temperature),
        "temperature_applied": False,
        "input_text_sha256": hashlib.sha256(
            "\n".join(text_inputs).encode("utf-8")
        ).hexdigest(),
        "image_count": len(image_urls),
        "image_sha256": [
            hashlib.sha256(url.encode("utf-8")).hexdigest() for url in image_urls
        ],
        "tools_enabled": False,
        "provider_concurrency_limit": concurrency_limit,
    }


def query_codex_cli(args: Any, messages: list[dict[str, Any]]) -> dict[str, Any]:
    """Execute one isolated, tool-free Codex model turn for CaP-X."""

    artifact_root_raw = os.environ.get("CAPX_PROVIDER_ARTIFACT_DIR")
    if not artifact_root_raw:
        raise RuntimeError("CAPX_PROVIDER_ARTIFACT_DIR is required for Codex provider provenance")
    artifact_root = Path(artifact_root_raw).expanduser().resolve()
    request_dir = artifact_root / _next_request_id()
    workspace = request_dir / "workspace"
    output_dir = workspace / "outputs"
    output_dir.mkdir(parents=True, exist_ok=False)

    inputs = messages_to_codex_input(messages)
    model = str(args.model)
    effort = str(getattr(args, "reasoning_effort", "medium"))
    max_tokens = int(args.max_tokens)
    temperature = float(getattr(args, "temperature", 1.0))
    timeout_seconds = int(os.environ.get("CAPX_CODEX_REQUEST_TIMEOUT_SECONDS", "200"))
    if timeout_seconds <= 0:
        raise ValueError("CAPX_CODEX_REQUEST_TIMEOUT_SECONDS must be positive")
    concurrency_raw = os.environ.get("CAPX_CODEX_MAX_CONCURRENCY", "").strip()
    concurrency_limit: int | None = None
    if concurrency_raw:
        concurrency_limit = int(concurrency_raw)
        if concurrency_limit <= 0:
            raise ValueError("CAPX_CODEX_MAX_CONCURRENCY must be positive")
    provider_environment = capx_codex_environment(dict(os.environ))
    if concurrency_limit is None:
        # ASPIRE's semantic-role throttle is intentionally not part of the
        # final CaP-X protocol, whose candidate requests run concurrently.
        provider_environment.pop("ASPIRE_AGENT_MAX_CONCURRENCY", None)
    else:
        provider_environment["ASPIRE_AGENT_MAX_CONCURRENCY"] = str(concurrency_limit)

    manifest = _request_manifest(
        model=model,
        reasoning_effort=effort,
        max_tokens=max_tokens,
        temperature=temperature,
        inputs=inputs,
        concurrency_limit=concurrency_limit,
    )
    (request_dir / "request.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    response_path = output_dir / "response.json"
    log_path = output_dir / "provider.log"
    retry = 0
    while True:
        try:
            returncode, payload = run_codex_cli_agent(
                prompt="CaP-X isolated completion request",
                model=model,
                reasoning_effort=effort,
                workspace=workspace,
                response_path=response_path,
                log_path=log_path,
                timeout_seconds=timeout_seconds,
                max_output_tokens=max_tokens,
                environment=provider_environment,
                input_items=inputs,
                disable_builtin_tools=True,
                # Upstream CaP-X owns the retry loop. Disable the generic
                # adapter's shared-deadline retries so each attempt receives
                # the upstream per-request timeout independently.
                max_transient_attempts=1,
            )
        finally:
            close_codex_cli_session(workspace)

        if returncode == 0 and not payload.get("is_error"):
            break

        # Match upstream capx/llm/client.py: retry HTTP 404 and server/gateway
        # 5xx responses indefinitely. The enclosing trial SIGALRM supplies
        # the overall bound. Do not retry 429, authentication/connection
        # failures, or an individual request timeout here.
        failure = "\n".join(
            str(payload.get(key) or "")
            for key in ("terminal_status", "terminal_reason", "result", "stderr")
        ).lower()
        retryable_markers = (
            "http 404", "status 404",
            "http 500", "status 500", "internal server error",
            "http 502", "status 502", "bad gateway",
            "http 503", "status 503", "service unavailable",
            "http 504", "status 504", "gateway timeout",
        )
        if not any(marker in failure for marker in retryable_markers):
            break

        retry += 1
        sleep_time = 240 + random.uniform(-90, 90)
        print(
            f"Retry {retry}. Codex model query failed with a retryable upstream "
            f"server error. Retrying in {sleep_time:.2f} seconds..."
        )
        time.sleep(sleep_time)
    if returncode != 0 or payload.get("is_error"):
        raise RuntimeError(str(payload.get("result") or "Codex provider request failed"))
    content = payload.get("result")
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("Codex provider returned an empty completion")
    return {
        "content": content,
        "reasoning": None,
        "provider": "codex_cli",
        "usage": payload.get("usage"),
        "provider_response_ids": payload.get("provider_response_ids", []),
    }


__all__ = ["capx_codex_environment", "messages_to_codex_input", "query_codex_cli"]
