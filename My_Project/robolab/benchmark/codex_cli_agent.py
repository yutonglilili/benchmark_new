"""Run semantic ASPIRE roles through the local Codex CLI.

The Controller can expose the same small, filesystem-confined tool surface as
dynamic app-server tools for policy Actors, while evidence roles use the CLI's
built-in workspace tools.  The CLI's working directory is always the role's
private workspace; it never receives the project root as a working directory.
"""

from __future__ import annotations

import json
import hashlib
import atexit
import fcntl
import os
import select
import shutil
import subprocess
import tempfile
import threading
import time
import tomllib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from robolab.benchmark.landlock_exec import _install_policy
from robolab.benchmark.readonly_evidence import reference_roots


# Codex's workspace-write sandbox requires unprivileged user namespaces on
# Linux. They are unavailable on the benchmark host, so command execution
# would otherwise hang while bubblewrap starts. This disables only Codex's
# inner sandbox: _install_policy() below still confines the app-server and all
# command-tool descendants to the role workspace with Landlock.
_CODEX_SANDBOX_MODE = "danger-full-access"
_CODEX_SANDBOX_POLICY = {"type": "dangerFullAccess"}
_CODEX_PASSTHROUGH_ENV = {"CODEX_HOME", "CODEX_ACCESS_TOKEN", "CODEX_CA_CERTIFICATE"}
_CODEX_OAUTH_ENV = {
    "CODEX_OAUTH_ID_TOKEN",
    "CODEX_OAUTH_ACCESS_TOKEN",
    "CODEX_OAUTH_REFRESH_TOKEN",
    "CODEX_OAUTH_ACCOUNT_ID",
    "CODEX_OAUTH_LAST_REFRESH",
}
from robolab.benchmark.storage import RUNTIME_ROOT
_CODEX_RUNTIME_ROOT = RUNTIME_ROOT / "codex"


def _codex_runtime_root(configured):
    return Path(configured.get('ROBOLAB_CODEX_RUNTIME_DIR', _CODEX_RUNTIME_ROOT))


def _benchmark_codex_home(workspace, configured):
    """Materialize only the selected API provider, never personal OAuth/config."""
    from .model_runtime import validate_context_config
    model = validate_context_config(json.loads(configured['BENCHMARK_CODEX_PROVIDER']))
    key = configured.get(model['api_key_env'])
    if not key:
        raise ValueError(f"Set {model['api_key_env']} in the project .env or environment")
    session_scope = configured.get("BENCHMARK_CONVERSATION_ROOT", str(workspace))
    tool_output_limit = int(configured.get('BENCHMARK_TOOL_OUTPUT_LIMIT', 10000))
    if not 0 < tool_output_limit <= model['context_window']:
        raise ValueError('tool output display limit must be positive and within context capacity')
    tool_scope = (':tool_output_limit=' + str(tool_output_limit)) if 'BENCHMARK_TOOL_OUTPUT_LIMIT' in configured else ''
    identity = hashlib.sha256((session_scope + json.dumps(model, sort_keys=True) + key + tool_scope).encode()).hexdigest()[:24]
    home = _codex_runtime_root(configured) / identity
    home.mkdir(parents=True, exist_ok=True)
    home.chmod(0o700)
    # The catalog supplies capabilities, not another persona or method prompt.
    catalog = {'models': [{
        'slug': model['name'], 'display_name': 'DeepSeek Flash',
        'description': 'DeepSeek API with image input', 'visibility': 'list',
        'support_verbosity': True, 'default_verbosity': 'low',
        'apply_patch_tool_type': None, 'web_search_tool_type': 'text',
        'truncation_policy': {'mode': 'tokens', 'limit': tool_output_limit},
        'tool_mode': None, 'multi_agent_version': None, 'use_responses_lite': False,
        'include_skills_usage_instructions': False, 'auto_review_model_override': None,
        'auto_compact_token_limit': None, 'comp_hash': '3000',
        'reasoning_summary_format': 'experimental', 'default_reasoning_summary': 'none',
        'minimal_client_version': '0.144.0', 'availability_nux': None, 'upgrade': None,
        'experimental_supported_tools': [],
        'supported_in_api': True, 'priority': 1, 'prefer_websockets': False,
        'input_modalities': ['text', 'image'], 'supports_image_detail_original': True,
        'context_window': model['context_window'], 'max_context_window': model['context_window'],
        'effective_context_window_percent': 100, 'default_reasoning_level': model['reasoning_effort'],
        'supported_reasoning_levels': [{'effort': v, 'description': v} for v in ('low', 'high', 'max')],
        'supports_parallel_tool_calls': True, 'shell_type': 'shell_command',
        'model_messages': {'instructions_template': configured.get('BENCHMARK_CODEX_INSTRUCTIONS', '')},
    }]}
    (home / 'models.json').write_text(json.dumps(catalog))
    lines = [
        'model_provider = "benchmark"', 'forced_login_method = "api"',
        'web_search = "disabled"', 'disable_response_storage = true',
        'features.view_image = false', 'features.goals = false',
        'tools.experimental_request_user_input.enabled = false',
        'tools.update_plan.enabled = false',
        'include_permissions_instructions = false',
        'skills.config = [' + ', '.join(
            '{path=' + json.dumps(str(home / 'skills/.system' / name / 'SKILL.md')) + ', enabled=false}'
            for name in ('imagegen', 'openai-docs', 'skill-creator', 'skill-installer')) + ']',
        'features.default_mode_request_user_input = false', 'features.multi_agent = false',
        f'model_catalog_json = {json.dumps(str(home / "models.json"))}',
        f'model_context_window = {model["context_window"]}',
        f'model_auto_compact_token_limit = {model.get("auto_compact_token_limit") if model.get("auto_compact_token_limit") is not None else int(model["context_window"] * .8)}',
        '[model_providers.benchmark]', 'name = "DeepSeek"',
        f'base_url = {json.dumps(model["endpoints"][0])}', 'wire_api = "responses"',
        'env_key = "BENCHMARK_CODEX_API_KEY"', 'requires_openai_auth = false',
        'supports_websockets = false',
    ]
    (home / 'config.toml').write_text('\n'.join(lines) + '\n')
    (home / 'config.toml').chmod(0o600)
    configured['BENCHMARK_CODEX_API_KEY'] = key
    configured['CODEX_HOME'] = str(home)
    for name in [*_CODEX_OAUTH_ENV, 'CODEX_ACCESS_TOKEN', 'OPENAI_API_KEY',
                 'ASPIRE_OPENAI_API_KEY', 'OPENAI_BASE_URL', 'ASPIRE_OPENAI_BASE_URL']:
        configured.pop(name, None)
    return home


def _acquire_provider_slot(configured: Mapping[str, str]):
    """Queue cross-process Agent turns behind provider-scoped flock slots."""
    raw_limit = str(configured.get("ASPIRE_AGENT_MAX_CONCURRENCY") or "").strip()
    if not raw_limit:
        return None
    try:
        limit = max(1, int(raw_limit))
    except ValueError as exc:
        raise ValueError("ASPIRE_AGENT_MAX_CONCURRENCY must be an integer") from exc
    base_url = str(
        configured.get("ASPIRE_OPENAI_BASE_URL")
        or configured.get("OPENAI_BASE_URL")
        or "default-provider"
    )
    provider_id = hashlib.sha256(base_url.encode("utf-8")).hexdigest()[:16]
    # Admission is shared across experiments, even when session data is private.
    lock_root = _CODEX_RUNTIME_ROOT / "provider-slots" / provider_id
    lock_root.mkdir(parents=True, exist_ok=True)
    while True:
        for slot in range(limit):
            handle = (lock_root / f"slot-{slot:02d}.lock").open("a+")
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return handle
            except BlockingIOError:
                handle.close()
        time.sleep(0.25)


def _release_provider_slot(handle: Any) -> None:
    if handle is None:
        return
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    finally:
        handle.close()


def _oauth_environment_payload(configured: Mapping[str, str]) -> dict[str, Any] | None:
    """Build the ChatGPT auth-cache payload from project .env fields."""
    values = {name: str(configured.get(name) or "").strip() for name in _CODEX_OAUTH_ENV}
    present = any(values.values())
    if not present:
        return None
    missing = [
        name for name in (
            "CODEX_OAUTH_ACCESS_TOKEN",
            "CODEX_OAUTH_REFRESH_TOKEN",
            "CODEX_OAUTH_ACCOUNT_ID",
        )
        if not values[name]
    ]
    if missing:
        raise ValueError(
            "incomplete Codex OAuth environment; missing " + ", ".join(missing)
        )
    tokens: dict[str, str] = {
        "access_token": values["CODEX_OAUTH_ACCESS_TOKEN"],
        "refresh_token": values["CODEX_OAUTH_REFRESH_TOKEN"],
        "account_id": values["CODEX_OAUTH_ACCOUNT_ID"],
    }
    if values["CODEX_OAUTH_ID_TOKEN"]:
        tokens["id_token"] = values["CODEX_OAUTH_ID_TOKEN"]
    return {
        "auth_mode": "chatgpt",
        "OPENAI_API_KEY": None,
        "tokens": tokens,
        "last_refresh": values["CODEX_OAUTH_LAST_REFRESH"]
        or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }


def _write_oauth_auth_file(home: Path, configured: Mapping[str, str]) -> bool:
    payload = _oauth_environment_payload(configured)
    if payload is None:
        return False
    home.mkdir(parents=True, exist_ok=True)
    auth_file = home / "auth.json"
    auth_file.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    auth_file.chmod(0o600)
    return True


def _dynamic_tool_output(result: str | list[dict[str, str]]) -> dict[str, Any]:
    """Convert a workspace tool result to app-server content items."""
    values = result if isinstance(result, list) else [{"type": "input_text", "text": result}]
    content_items: list[dict[str, str]] = []
    success = True
    for item in values:
        if not isinstance(item, dict):
            content_items.append({"type": "inputText", "text": str(item)})
            continue
        kind = item.get("type")
        if kind in {'input_text', 'text', 'inputText'}:
            try:
                details = json.loads(item.get('text', ''))
                if isinstance(details, dict) and details.get('ok') is False:
                    success = False
            except (ValueError, TypeError):
                pass
        if kind in {"input_image", "inputImage"} and isinstance(item.get("image_url"), str):
            content_items.append({"type": "inputImage", "imageUrl": item["image_url"]})
        elif kind in {"input_audio", "inputAudio"} and isinstance(item.get("audio_url"), str):
            content_items.append({"type": "inputAudio", "audioUrl": item["audio_url"]})
        else:
            content_items.append({"type": "inputText", "text": str(item.get("text", item))})
    return {"contentItems": content_items, "success": success}


def _prepare_private_codex_home(workspace: Path, configured: dict[str, str]) -> Path:
    """Copy provider config and auth into an isolated runtime home.

    A semantic role must not inherit the user's shared Codex rollout database:
    it can contain prompts and paths from unrelated campaigns.  The copied
    home is separately Landlock-allowlisted and lives outside the task tree.
    """
    # Capture the source home before removing CODEX_* variables from the child
    # environment.  A caller may intentionally use a non-default authenticated
    # Codex home; silently falling back to ~/.codex makes resume and provider
    # selection depend on the wrong account.
    if configured.get('BENCHMARK_CODEX_PROVIDER'):
        return _benchmark_codex_home(workspace, configured)
    oauth_payload = None
    api_key = str(
        configured.get("ASPIRE_OPENAI_API_KEY")
        or configured.get("OPENAI_API_KEY")
        or ""
    ).strip()
    # A browser ChatGPT OAuth cache is represented by separate project .env
    # fields. It must take precedence over any stale auth.json under CODEX_HOME
    # and is materialized only in the per-session temporary home below.
    if not configured.get("CODEX_ACCESS_TOKEN"):
        oauth_payload = _oauth_environment_payload(configured)
    source = Path(
        configured.get("CODEX_HOME")
        or os.environ.get("CODEX_HOME")
        or "~/.codex"
    ).expanduser()
    auth_file = source / "auth.json"
    chatgpt_auth_cache = False
    if auth_file.is_file():
        try:
            auth_payload = json.loads(auth_file.read_text(encoding="utf-8"))
            tokens = auth_payload.get("tokens")
            chatgpt_auth_cache = isinstance(tokens, dict) and all(
                isinstance(tokens.get(name), str) and tokens.get(name)
                for name in ("access_token", "refresh_token", "account_id")
            )
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            chatgpt_auth_cache = False
    identity = hashlib.sha256()
    identity.update(str(workspace).encode("utf-8"))
    if oauth_payload is not None:
        # Account ID is not written to the path; it only prevents two accounts
        # sharing one workspace from reusing a stale temporary auth cache.
        identity.update(b"\0oauth-env\0")
        identity.update(str(oauth_payload["tokens"]["account_id"]).encode("utf-8"))
        # A refresh may rotate the access/refresh pair in this cache. Include
        # only a digest of the refresh token in the directory identity so a
        # changed project credential gets a new home without exposing it in a
        # path, while repeated turns can retain Codex's refreshed cache.
        identity.update(
            hashlib.sha256(
                str(oauth_payload["tokens"]["refresh_token"]).encode("utf-8")
            ).digest()
        )
    elif api_key:
        # Keep the provider API key out of the project and role workspace.
        # Its digest only separates runtime homes belonging to different
        # credentials; the key itself is materialized below with mode 0600.
        identity.update(b"\0api-key-env\0")
        identity.update(hashlib.sha256(api_key.encode("utf-8")).digest())
    elif auth_file.is_file():
        identity.update(auth_file.read_bytes())
    # Keep credentials outside the task tree.  The runtime directory is
    # separately allowlisted for the CLI itself, while the task workspace and
    # its parents remain outside the model-visible filesystem root.
    private_home = _codex_runtime_root(configured) / identity.hexdigest()[:24]
    private_home.mkdir(parents=True, exist_ok=True)
    private_home.chmod(0o700)
    # The runtime home is a separately allowlisted Landlock root. Its parent is
    # outside the Agent workspace, and the shell tool does not inherit the
    # user's shared CODEX_HOME. This keeps unrelated rollout data out of view.
    # Keep the provider credential in a private runtime home rather than the
    # task workspace. shell_environment_policy.inherit=none below prevents the
    # command tool from receiving campaign environment credentials, while
    # Landlock prevents it from traversing the project checkout.
    private_auth = private_home / "auth.json"
    # An explicitly supplied access token is ephemeral and must take
    # precedence over a stale API-key cache.  When it is absent, copy the
    # complete Codex cache so the CLI can refresh ChatGPT tokens itself.
    if oauth_payload is not None:
        preserve_existing = False
        if private_auth.is_file():
            try:
                existing = json.loads(private_auth.read_text(encoding="utf-8"))
                existing_tokens = existing.get("tokens")
                preserve_existing = (
                    existing.get("auth_mode") == "chatgpt"
                    and isinstance(existing_tokens, dict)
                    and all(existing_tokens.get(name) for name in (
                        "access_token", "refresh_token", "account_id"
                    ))
                )
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                preserve_existing = False
        if not preserve_existing:
            _write_oauth_auth_file(private_home, configured)
        chatgpt_auth_cache = True
    elif api_key:
        private_auth.write_text(
            json.dumps({"OPENAI_API_KEY": api_key}, indent=2) + "\n",
            encoding="utf-8",
        )
        private_auth.chmod(0o600)
        chatgpt_auth_cache = False
    elif auth_file.is_file() and not configured.get("CODEX_ACCESS_TOKEN"):
        if auth_file.resolve() != private_auth.resolve():
            shutil.copy2(auth_file, private_auth)
        private_auth.chmod(0o600)
    elif private_auth.exists():
        private_auth.unlink()
    source_config = source / "config.toml"
    target_config = private_home / "config.toml"
    # A ChatGPT OAuth cache must use Codex's built-in OpenAI provider. A custom
    # provider copied from an API-key setup makes app-server send the OAuth
    # credential as an API key and results in 401 responses.
    if source_config.is_file() and not chatgpt_auth_cache:
        raw = tomllib.loads(source_config.read_text(encoding="utf-8"))
        provider_id = raw.get("model_provider")
        providers = raw.get("model_providers")
        provider = providers.get(provider_id) if isinstance(providers, dict) else None
        if isinstance(provider_id, str) and isinstance(provider, dict):
            lines = [
                f"model_provider = {json.dumps(provider_id)}",
                "disable_response_storage = true",
                "",
                f"[model_providers.{provider_id}]",
            ]
            for key in (
                "name", "base_url", "wire_api", "requires_openai_auth",
                "supports_websockets", "request_max_retries", "stream_max_retries",
                "stream_idle_timeout_ms", "websocket_connect_timeout_ms",
            ):
                value = provider.get(key)
                if isinstance(value, bool):
                    lines.append(f"{key} = {'true' if value else 'false'}")
                elif isinstance(value, (int, float)) and not isinstance(value, bool):
                    lines.append(f"{key} = {value}")
                elif isinstance(value, str):
                    lines.append(f"{key} = {json.dumps(value)}")
            target_config.write_text("\n".join(lines) + "\n", encoding="utf-8")
            target_config.chmod(0o600)
        elif provider_id in (None, "openai") and isinstance(raw.get("openai_base_url"), str):
            # The built-in OpenAI provider can be pointed at a compatible
            # relay without creating a separate model_providers entry.
            target_config.write_text(
                "openai_base_url = " + json.dumps(raw["openai_base_url"]) + "\n"
                "disable_response_storage = true\n",
                encoding="utf-8",
            )
            target_config.chmod(0o600)
        elif target_config.exists():
            target_config.unlink()
    elif target_config.exists():
        target_config.unlink()
    configured["CODEX_HOME"] = str(private_home)
    return private_home


def inspect_codex_configuration(
    environment: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Return non-secret CLI configuration metadata for campaign preflight."""
    configured = dict(os.environ if environment is None else environment)
    oauth_values = {
        name: str(configured.get(name) or "").strip()
        for name in _CODEX_OAUTH_ENV
    }
    oauth_present = any(oauth_values.values())
    oauth_complete = all(
        oauth_values.get(name)
        for name in (
            "CODEX_OAUTH_ACCESS_TOKEN",
            "CODEX_OAUTH_REFRESH_TOKEN",
            "CODEX_OAUTH_ACCOUNT_ID",
        )
    )
    home = Path(
        configured.get("CODEX_HOME") or "~/.codex"
    ).expanduser().resolve()
    config_path = home / "config.toml"
    auth_path = home / "auth.json"
    auth_kind = None
    if auth_path.is_file():
        try:
            auth_payload = json.loads(auth_path.read_text(encoding="utf-8"))
            tokens = auth_payload.get("tokens")
            if isinstance(tokens, dict) and all(
                isinstance(tokens.get(name), str) and tokens.get(name)
                for name in ("access_token", "refresh_token", "account_id")
            ):
                auth_kind = "chatgpt"
            elif isinstance(auth_payload.get("OPENAI_API_KEY"), str):
                auth_kind = "api_key"
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            auth_kind = "invalid"
    result: dict[str, Any] = {
        "home": str(home),
        "config_path": str(config_path),
        "auth_path": str(auth_path),
        "config_present": config_path.is_file(),
        "auth_present": auth_path.is_file(),
        "auth_source": (
            "access_token_env" if configured.get("CODEX_ACCESS_TOKEN")
            else "oauth_env" if oauth_complete
            else "oauth_env_invalid" if oauth_present
            else "environment" if (
                configured.get("ASPIRE_OPENAI_API_KEY")
                or configured.get("OPENAI_API_KEY")
            )
            else "auth.json_chatgpt" if auth_path.is_file() and auth_kind == "chatgpt"
            else "auth.json" if auth_path.is_file()
            else "missing"
        ),
        "access_token_env": bool(configured.get("CODEX_ACCESS_TOKEN")),
        "oauth_env": oauth_complete,
        "provider": None,
        "base_url": None,
        "wire_api": None,
        "requires_openai_auth": None,
    }
    if config_path.is_file():
        try:
            raw = tomllib.loads(config_path.read_text(encoding="utf-8"))
            provider_id = raw.get("model_provider")
            providers = raw.get("model_providers")
            provider = providers.get(provider_id) if isinstance(providers, dict) else None
            if isinstance(provider_id, str):
                result["provider"] = provider_id
            if isinstance(provider, dict):
                result["base_url"] = provider.get("base_url")
                result["wire_api"] = provider.get("wire_api")
                result["requires_openai_auth"] = provider.get("requires_openai_auth")
            elif provider_id in (None, "openai") and isinstance(raw.get("openai_base_url"), str):
                result["base_url"] = raw["openai_base_url"]
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
            result["config_error"] = f"{type(exc).__name__}: {exc}"
    if result["base_url"] is None and result["auth_source"] in {
        "access_token_env", "oauth_env", "auth.json_chatgpt", "auth.json"
    }:
        # Codex's built-in OpenAI provider is used when no custom provider is
        # configured in the selected CODEX_HOME.
        result["base_url"] = "https://api.openai.com/v1"
    return result


def probe_codex_authentication(
    environment: Mapping[str, str] | None = None,
    *,
    executable: str = "codex",
    timeout_seconds: int = 15,
) -> dict[str, Any]:
    """Validate Codex CLI credentials without sending a model request.

    ``codex login status`` validates an ephemeral ``CODEX_ACCESS_TOKEN`` and
    can refresh a file-backed ChatGPT login. Its human-readable output is not
    persisted because it may contain account metadata.
    """
    configured = dict(os.environ if environment is None else environment)
    metadata = inspect_codex_configuration(configured)
    if metadata["auth_source"] in {"missing", "oauth_env_invalid"}:
        if metadata["auth_source"] == "oauth_env_invalid":
            return {
                "status": "failed",
                "error": "incomplete Codex OAuth environment; set access, refresh, and account tokens",
            }
        return {"status": "failed", "error": "Codex access token or auth.json is missing"}
    child_env = dict(configured)
    probe_home: Path | None = None
    probe_tmp: tempfile.TemporaryDirectory[str] | None = None
    try:
        if metadata["auth_source"] in {"oauth_env", "environment"}:
            # Never ask the CLI to read or refresh the user's shared home during
            # preflight. OAuth fields or a project-scoped provider API key are
            # materialized in a private home and removed immediately afterwards.
            probe_tmp = tempfile.TemporaryDirectory(prefix="aspire-codex-probe-")
            probe_workspace = Path(probe_tmp.name) / "workspace"
            probe_workspace.mkdir()
            probe_home = _prepare_private_codex_home(probe_workspace, child_env)
            child_env["CODEX_HOME"] = str(probe_home)
        for name in _CODEX_OAUTH_ENV:
            child_env.pop(name, None)
        result = subprocess.run(
            [executable, "login", "status"],
            text=True,
            capture_output=True,
            env=child_env,
            timeout=max(1, int(timeout_seconds)),
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"status": "failed", "error": f"Codex login status failed: {type(exc).__name__}"}
    finally:
        if probe_home is not None:
            shutil.rmtree(probe_home, ignore_errors=True)
        if probe_tmp is not None:
            probe_tmp.cleanup()
    if result.returncode != 0:
        return {"status": "failed", "error": "Codex login status failed"}
    return {"status": "passed", "auth_source": metadata["auth_source"]}


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open('w', encoding='utf-8') as stream:
        stream.write(json.dumps(payload, indent=2, sort_keys=True) + '\n')
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def _provider_response_ids(private_home: Path, thread_id: str | None, turn_ids: set[str]) -> list[str]:
    """Read only provider usage receipts for this call's native turns."""
    if not thread_id or not turn_ids:
        return []
    ids = {}
    for path in (private_home / "sessions").glob("*/*/*/rollout-*.jsonl"):
        if not path.name.endswith(f"-{thread_id}.jsonl"):
            continue
        with path.open("rb") as stream:
            for line in stream:
                if b'"token_usage_record"' not in line or not line.endswith(b"\n"):
                    continue
                event = json.loads(line)
                if event.get("type") == "token_usage_record":
                    receipt = event["payload"]
                    if (receipt.get("thread_id",thread_id) == thread_id
                            and receipt.get("turn_id") in turn_ids and receipt.get("response_id")):
                        ids[receipt["response_id"]] = None
    return list(ids)


def _response_stream_disconnected(error) -> bool:
    info = error.get("codexErrorInfo") if isinstance(error, dict) else None
    return isinstance(info, dict) and "responseStreamDisconnected" in info


class CodexWaitError(TimeoutError):
    def __init__(self, reason):
        self.reason=reason
        super().__init__(reason)


class _CodexAppServerSession:
    """One long-lived Codex app-server connection for a semantic workspace.

    The app-server protocol keeps the provider connection and loaded thread
    alive while the Python Controller remains the only component that starts a
    turn. The thread id is persisted by the Controller, so a crashed process
    can be replaced and resumed without issuing a duplicate turn.
    """

    def __init__(
        self,
        *,
        workspace: Path,
        private_home: Path,
        temp_dir: Path,
        model: str,
        reasoning_effort: str,
        executable: str,
        environment: Mapping[str, str],
        thread_id: str | None = None,
        dynamic_tools: list[dict[str, Any]] | None = None,
        tool_handler: Callable[[str, str], str | list[dict[str, str]]] | None = None,
        disable_builtin_tools: bool = False,
    ) -> None:
        self.workspace = workspace
        self.private_home = private_home
        self.temp_dir = temp_dir
        self.model = model
        self.reasoning_effort = reasoning_effort
        self.executable = executable
        self.environment = dict(environment)
        self.stage_deadline = float(environment.get('BENCHMARK_STAGE_DEADLINE', 0)) or None
        self._next_id = 1
        self._write_lock = threading.Lock()
        self._stderr_lines: list[str] = []
        self._stdout_buffer = b""
        self.thread_id: str | None = thread_id
        self.rpc_context={"method":None,"write_state":"not_written","thread_id":thread_id,"turn_id":None}
        self.last_turn_checkpoint=None
        self._usage_totals = {'inputTokens': 0, 'outputTokens': 0, 'reasoningOutputTokens': 0}
        self._usage_baseline_known = thread_id is None
        baseline_path = private_home / 'usage-baseline.json'
        if thread_id and baseline_path.is_file():
            baseline = json.loads(baseline_path.read_text())
            if baseline.get('thread_id') == thread_id:
                self._usage_totals = baseline['totals']
                self._usage_baseline_known = True
        self.dynamic_tools = list(dynamic_tools or [])
        self.tool_handler = tool_handler
        self.disable_builtin_tools = bool(disable_builtin_tools)
        command = [
            executable,
            "app-server",
            "--listen",
            "stdio://",
            "--disable",
            "apps",
            "--disable",
            "plugins",
            "--disable",
            "skill_search",
            "--disable",
            "multi_agent",
            "--config",
            'network_access="disabled"',
            "--config",
            'shell_environment_policy.inherit="none"',
            "--config",
            'shell_environment_policy.set={PATH="/usr/bin:/bin"}',
            "--config",
            "allow_login_shell=false",
            "--config",
            "include_apps_instructions=false",
            "--config",
            "include_collaboration_mode_instructions=false",
            "--config",
            "include_environment_context=false",
        ]
        if self.dynamic_tools or self.disable_builtin_tools:
            # Every ASPIRE role uses only Controller-provided dynamic tools.
            # Codex's built-in shell consults user-home helper paths and would
            # conflict with the benchmark's Landlock workspace boundary.
            command.extend(["--config", "features.shell_tool=false"])
        child_env = dict(self.environment)
        # Each CAP-X candidate has its own app-server. Size the I/O runtime
        # per process, not per visible CPU on the shared simulation host.
        if child_env.get("CAPX_BOUNDED_ROUNDS") == "1":
            child_env.update(TOKIO_WORKER_THREADS="2", RAYON_NUM_THREADS="2")
        child_env["CODEX_HOME"] = str(private_home)
        child_env["TMPDIR"] = str(temp_dir)
        # Codex/Node consults HOME/XDG paths during startup even when
        # CODEX_HOME is explicit. Point all of them at the allowlisted runtime
        # home; inheriting /home/lyt would make startup fail under Landlock and
        # would expose unrelated user configuration to the semantic role.
        child_env["HOME"] = str(private_home)
        child_env["XDG_CONFIG_HOME"] = str(private_home / "config")
        child_env["XDG_CACHE_HOME"] = str(private_home / "cache")
        child_env["XDG_STATE_HOME"] = str(private_home / "state")
        child_env["ASPIRE_CODEX_WORKSPACE"] = str(workspace)
        cli_path = shutil.which(executable, path=child_env.get("PATH"))
        if cli_path is None:
            raise FileNotFoundError(executable)
        cli_binary = Path(cli_path).resolve(strict=True)
        self.process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=False,
            bufsize=0,
            cwd=workspace,
            env=child_env,
            preexec_fn=lambda: _install_policy(
                workspace,
                private_rw_roots=(private_home, workspace / "outputs", temp_dir),
                read_only_roots=(workspace, cli_binary, *reference_roots(workspace),
                    *[Path(p).resolve() for p in ('/etc/ssl/openssl.cnf',
                        '/etc/resolv.conf', '/etc/hosts', '/etc/nsswitch.conf') if Path(p).exists()]),
            ),
        )
        self.command = command
        self._stderr_thread = threading.Thread(
            target=self._drain_stderr, name="aspire-codex-stderr", daemon=True
        )
        self._stderr_thread.start()
        try:
            self._request(
                "initialize",
                {
                    "clientInfo": {
                        "name": "aspire-campaign-controller",
                        "version": "1",
                    },
                    "capabilities": {"experimentalApi": True},
                },
                timeout=60 if child_env.get("CAPX_BOUNDED_ROUNDS") == "1" else 20,
            )
            self._notify("initialized")
            if self.thread_id:
                resume_params = {
                    "threadId": self.thread_id,
                    "cwd": str(workspace),
                    "approvalPolicy": "never",
                    "sandbox": _CODEX_SANDBOX_MODE,
                    "runtimeWorkspaceRoots": [str(workspace)],
                }
                if self.dynamic_tools:
                    resume_params["dynamicTools"] = self.dynamic_tools
                if self.environment.get('BENCHMARK_CODEX_INSTRUCTIONS'):
                    resume_params['baseInstructions'] = self.environment['BENCHMARK_CODEX_INSTRUCTIONS']
                self._request(
                    "thread/resume",
                    resume_params,
                    timeout=30,
                )
            else:
                start_params = {
                    "model": model,
                    "cwd": str(workspace),
                    "approvalPolicy": "never",
                    "sandbox": _CODEX_SANDBOX_MODE,
                    "ephemeral": False,
                    "runtimeWorkspaceRoots": [str(workspace)],
                }
                if self.dynamic_tools:
                    start_params["dynamicTools"] = self.dynamic_tools
                if self.environment.get('BENCHMARK_CODEX_INSTRUCTIONS'):
                    start_params['baseInstructions'] = self.environment['BENCHMARK_CODEX_INSTRUCTIONS']
                result = self._request(
                    "thread/start",
                    start_params,
                    timeout=30,
                )
                self.thread_id = _thread_id_from_result(result)
                if not self.thread_id:
                    raise RuntimeError("Codex app-server did not return a thread id")
        except Exception as exc:
            exc.codex_context=dict(self.rpc_context)
            self.close()
            raise

    def _save_rpc(self):
        environment=getattr(self,'environment',{})
        path=environment.get('BENCHMARK_CODEX_CALL_PATH')
        if path:
            _atomic_json(Path(path).with_suffix('.rpc.json'),dict(self.rpc_context,call=str(Path(path).resolve())))
        root=environment.get('BENCHMARK_CONVERSATION_ROOT')
        if root and self.thread_id:
            receipt=Path(root)/'native_thread.json'
            if receipt.exists() and json.loads(receipt.read_bytes())['session_id']!=self.thread_id:
                raise RuntimeError('native thread identity changed')
            if not receipt.exists():_atomic_json(receipt,{'session_id':self.thread_id})

    def _drain_stderr(self) -> None:
        stream = self.process.stderr
        if stream is None:
            return
        try:
            for line in stream:
                if isinstance(line, bytes):
                    line = line.decode("utf-8", errors="replace")
                self._stderr_lines.append(line)
        except (OSError, ValueError):
            return

    def _notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        self._send({"method": method, "params": params or {}})

    def _send(self, message: dict[str, Any]) -> None:
        if self.process.poll() is not None or self.process.stdin is None:
            raise RuntimeError("Codex app-server process is not running")
        with self._write_lock:
            data = (json.dumps(message, separators=(",", ":")) + "\n").encode("utf-8")
            if self.process.stdin.write(data) != len(data):
                raise BrokenPipeError("partial Codex RPC write; acknowledgement is unknown")
            self.process.stdin.flush()

    def _read_line(self, timeout: float, *, settlement=False) -> dict[str, Any]:
        if self.process.stdout is None:
            raise RuntimeError("Codex app-server has no stdout pipe")
        deadline = time.monotonic() + max(0.0, timeout)
        while b"\n" not in self._stdout_buffer:
            cancelled = getattr(self, 'cancel_event', None)
            if not settlement and cancelled is not None and cancelled.is_set():
                raise CodexWaitError('cancelled')
            stage_deadline = getattr(self, 'stage_deadline', None)
            if not settlement and stage_deadline is not None and time.time() >= stage_deadline:
                raise CodexWaitError('stage_time_exhausted')
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise CodexWaitError('rpc_transport_timeout')
            ready, _, _ = select.select([self.process.stdout], [], [], min(remaining, 0.25))
            if not ready:
                continue
            chunk = os.read(self.process.stdout.fileno(), 65536)
            if not chunk:
                detail = "".join(self._stderr_lines).strip()
                raise RuntimeError(
                    "Codex app-server exited unexpectedly"
                    + (f": {detail}" if detail else "")
                )
            self._stdout_buffer += chunk
        line, self._stdout_buffer = self._stdout_buffer.split(b"\n", 1)
        try:
            value = json.loads(line.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"invalid Codex app-server JSON: {line!r}") from exc
        if not isinstance(value, dict):
            raise RuntimeError("Codex app-server returned a non-object message")
        return value

    def _request(
        self, method: str, params: dict[str, Any], *, timeout: float
    ) -> dict[str, Any]:
        request_id = self._next_id
        self._next_id += 1
        self.rpc_context=dict(method=method,request_id=request_id,write_state='not_written',
                              thread_id=self.thread_id,turn_id=None)
        self._save_rpc()
        try:
            self.rpc_context['write_state']='write_started'
            self._save_rpc()
            self._send({"id": request_id, "method": method, "params": params})
            self.rpc_context['write_state']='written_unacknowledged'
            self._save_rpc()
            deadline = time.monotonic() + timeout
            while True:
                message = self._read_line(deadline - time.monotonic())
                if message.get("id") != request_id:
                    self._handle_server_request(message)
                    continue
                self.rpc_context['write_state']='ack_confirmed'
                result = message.get("result")
                if method=='thread/start' and isinstance(result,dict):
                    self.thread_id=_thread_id_from_result(result)
                    self.rpc_context['thread_id']=self.thread_id
                if method=='turn/start' and isinstance(result,dict):
                    self.rpc_context['turn_id']=(result.get('turn') or {}).get('id')
                self._save_rpc()
                if "error" in message:
                    raise RuntimeError(f"Codex app-server {method} failed: {message.get('error')}")
                return result if isinstance(result, dict) else {}
        except (OSError,RuntimeError,TimeoutError) as exc:
            exc.codex_context=dict(self.rpc_context)
            raise

    def _handle_server_request(self, message: dict[str, Any]) -> None:
        """Fail closed for unexpected approvals or server-side requests."""
        request_id = message.get("id")
        if request_id is None:
            return
        method = str(message.get("method") or "")
        if method == "item/tool/call":
            params = message.get("params")
            if not isinstance(params, dict) or self.tool_handler is None:
                self._send({
                    "id": request_id,
                    "result": {
                        "contentItems": [{
                            "type": "inputText",
                            "text": "Dynamic tool call rejected: no handler is configured.",
                        }],
                        "success": False,
                    },
                })
                return
            name = params.get("tool")
            arguments = params.get("arguments", "{}")
            if not isinstance(name, str):
                self._send({
                    "id": request_id,
                    "result": {
                        "contentItems": [{
                            "type": "inputText",
                            "text": "Dynamic tool call rejected: invalid tool name.",
                        }],
                        "success": False,
                    },
                })
                return
            raw_arguments = arguments if isinstance(arguments, str) else json.dumps(arguments)
            try:
                result = self.tool_handler(name, raw_arguments)
                response = _dynamic_tool_output(result)
            except Exception as exc:
                response = {
                    "contentItems": [{
                        "type": "inputText",
                        "text": f"Dynamic tool execution failed: {type(exc).__name__}: {exc}",
                    }],
                    "success": False,
                }
            self._send({"id": request_id, "result": response})
            return
        if method in {
            "item/commandExecution/requestApproval",
            "item/fileChange/requestApproval",
        }:
            self._send({"id": request_id, "result": {"decision": "decline"}})
            return
        self._send(
            {
                "id": request_id,
                "error": {
                    "code": -32601,
                    "message": f"unsupported server request: {method}",
                },
            }
        )

    def turn(
        self,
        prompt: str,
        *,
        timeout: float,
        input_items: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if not self.thread_id:
            raise RuntimeError("Codex app-server thread has not been initialized")
        self.last_turn_checkpoint=None
        turn_input = input_items or [{"type": "text", "text": prompt}]
        if not turn_input or any(not isinstance(item, dict) for item in turn_input):
            raise ValueError("Codex turn input must be a non-empty list of objects")
        result = self._request(
            "turn/start",
            {
                "threadId": self.thread_id,
                "input": turn_input,
                "model": self.model,
                "effort": self.reasoning_effort,
                "approvalPolicy": "never",
                "cwd": str(self.workspace),
                "sandboxPolicy": dict(_CODEX_SANDBOX_POLICY),
            },
            timeout=30,
        )
        turn = result.get("turn") if isinstance(result, dict) else None
        turn_id = turn.get("id") if isinstance(turn, dict) else None
        if not isinstance(turn_id, str) or not turn_id:
            raise RuntimeError("Codex app-server did not return a turn id")
        started = time.monotonic()
        deadline = started + timeout
        idle = float(getattr(self, 'environment', {}).get('BENCHMARK_COMPLETION_IDLE_SECONDS', 0))
        idle_deadline = started + idle if idle else float('inf')
        progress = {'idle_timeout_seconds': idle, 'turn_started_at': time.time()}
        final_text = ""
        totals = {"input_tokens": 0, "output_tokens": 0, "thinking_tokens": 0}
        usage_baseline = dict(self._usage_totals)
        usage_reported = False
        cumulative_usage_seen = False
        stream_disconnected = False
        terminal_status = "completed"
        stopping = None
        stopped_at = None
        settlement_deadline = None
        terminal_seen = False
        def checkpoint():
            value = {'thread_id': self.thread_id, 'turn_id': turn_id,
                     'usage_known': dict(totals), 'usage_reported': usage_reported and not stream_disconnected,
                     'response_stream_disconnected': stream_disconnected,
                     'terminal_seen': terminal_seen, 'stop_reason': stopping,
                     'updated_at': time.time(), 'terminal_status':terminal_status,
                     'progress':progress.copy(), 'text':final_text,'call':getattr(self,'environment',{}).get('BENCHMARK_CODEX_CALL_PATH')}
            if terminal_seen:value['stage_execution_finished_at']=time.time()
            self.last_turn_checkpoint = value
            callback = getattr(self, 'usage_checkpoint', None)
            if callback:
                callback(value)
        checkpoint()
        while True:
            cancelled = getattr(self, 'cancel_event', None)
            hard_deadline = getattr(self, 'stage_deadline', None)
            now = time.monotonic()
            expired = now >= deadline or (hard_deadline is not None and time.time() >= hard_deadline)
            if not stopping:
                if expired:
                    stopping = 'timeout'
                elif cancelled is not None and cancelled.is_set():
                    stopping = 'cancelled'
                elif now >= idle_deadline:
                    stopping = 'idle_timeout'
            if stopping and settlement_deadline is None:
                progress['interrupt_at'] = time.time()
                settlement_deadline = time.monotonic() + 10
                stopped_at = time.time()
                checkpoint()
                # Interrupt the turn, not the app-server process: it owns the
                # native transcript and final tokenUsage/turn-completed events.
                try:
                    ident = self._next_id
                    self._next_id += 1
                    self._send({'id': ident, 'method': 'turn/interrupt',
                                'params': {'threadId': self.thread_id, 'turnId': turn_id}})
                except (OSError, RuntimeError) as exc:
                    terminal_status = f'{stopping}: interrupt failed: {exc}'
                    break
            try:
                message = self._read_line((settlement_deadline if stopping else min(deadline, idle_deadline))
                                          - time.monotonic(), settlement=bool(stopping))
            except TimeoutError:
                if stopping:
                    terminal_status = stopping
                    break
                # Let the next iteration send turn/interrupt and drain usage.
                if time.monotonic() < idle_deadline and (cancelled is None or not cancelled.is_set()):
                    deadline = min(deadline, time.monotonic())
                continue
            except (OSError, RuntimeError) as exc:
                terminal_status = f'failed: {exc}'
                checkpoint()
                break
            message_id = message.get("id")
            if message_id is not None:
                if stopping and message.get('method') == 'item/tool/call':
                    self._send({'id': message_id, 'result': {'success': False,
                        'contentItems': [{'type': 'inputText', 'text': 'Stage stopped; no new tool execution.'}]}})
                else:
                    self._handle_server_request(message)
                continue
            params = message.get("params")
            if not isinstance(params, dict) or params.get("threadId") != self.thread_id:
                continue
            if params.get("turnId") not in (None, turn_id):
                continue
            method = str(message.get("method") or "")
            # Only real model progress refreshes the silence window. RPC
            # acknowledgements, keepalives and repeated usage do not.
            usage = params.get('tokenUsage') if method == 'thread/tokenUsage/updated' else None
            advanced = False
            if idle and isinstance(usage, dict):
                counters = usage.get('total') or usage.get('last') or usage
                advanced = isinstance(counters, dict) and any(
                    int(counters.get(source) or 0) > totals[target]
                    for source, target in (('outputTokens', 'output_tokens'),
                                           ('reasoningOutputTokens', 'thinking_tokens')))
            if not stopping and idle and (
                advanced or (method in ('item/agentMessage/delta', 'item/reasoning/textDelta',
                            'item/reasoning/summaryTextDelta') and params.get('delta'))
                or (method in ('item/started', 'item/completed')
                    and (params.get('item') or {}).get('type') in ('reasoning', 'agentMessage'))
            ):
                idle_deadline = time.monotonic() + idle
                now = time.time()
                progress.setdefault('first_activity_at', now)
                progress['last_activity_at'] = now
                if params.get('delta'):
                    progress.setdefault('first_text_at' if method == 'item/agentMessage/delta'
                                        else 'first_reasoning_at', now)
            if method == "error":
                if _response_stream_disconnected(params.get("error")):
                    stream_disconnected = True
                    checkpoint()
                continue
            if method == "thread/tokenUsage/updated":
                usage = params.get("tokenUsage")
                if isinstance(usage, dict):
                    cumulative = usage.get('total')
                    if isinstance(cumulative, dict):
                        cumulative_usage_seen = True
                        for source, target in [('inputTokens', 'input_tokens'),
                                ('outputTokens', 'output_tokens'), ('reasoningOutputTokens', 'thinking_tokens')]:
                            self._usage_totals[source] = int(cumulative.get(source) or 0)
                            # A resumed thread without a saved baseline has
                            # lifetime totals, not this stage's measured usage.
                            totals[target] = (self._usage_totals[source] - usage_baseline[source]
                                              if self._usage_baseline_known else 0)
                        usage_reported = self._usage_baseline_known
                        _atomic_json(self.private_home / 'usage-baseline.json',
                                     {'thread_id': self.thread_id, 'totals': self._usage_totals})
                        checkpoint()
                        continue
                    latest = (
                        usage.get("last")
                        if isinstance(usage.get("last"), dict)
                        else usage
                    )
                    totals["input_tokens"] = int(latest.get("inputTokens") or 0)
                    totals["output_tokens"] = int(latest.get("outputTokens") or 0)
                    totals["thinking_tokens"] = int(
                        latest.get("reasoningOutputTokens") or 0
                    )
                    checkpoint()
                continue
            if method == "item/completed":
                item = params.get("item")
                if isinstance(item, dict) and item.get("type") in {
                    "agentMessage",
                    "agent_message",
                    "message",
                }:
                    text_value = item.get("text")
                    if isinstance(text_value, str):
                        final_text = text_value
                    elif isinstance(item.get("content"), list):
                        parts = [
                            part.get("text")
                            for part in item["content"]
                            if isinstance(part, dict)
                            and isinstance(part.get("text"), str)
                        ]
                        if parts:
                            final_text = "".join(parts)
                continue
            if method == "item/agentMessage/delta":
                delta = params.get("delta")
                if isinstance(delta, str):
                    final_text += delta
                continue
            if method == "turn/completed":
                completed_turn = params.get("turn")
                if (
                    isinstance(completed_turn, dict)
                    and completed_turn.get("id") != turn_id
                ):
                    continue
                if isinstance(completed_turn, dict):
                    terminal_status = str(
                        completed_turn.get("status") or "completed"
                    )
                    error = completed_turn.get("error")
                    if error:
                        terminal_status = f"failed: {error}"
                        if _response_stream_disconnected(error):
                            stream_disconnected = True
                terminal_seen = True
                if stopping:
                    terminal_status = stopping
                checkpoint()
                break
        if cumulative_usage_seen:
            self._usage_baseline_known = True
        checkpoint()
        result = {
            "text": final_text,
            "usage": totals,
            "terminal_status": terminal_status,
            # A cancelled provider stream may omit its last usage chunk even
            # when the app-server confirms the turn was interrupted.
            "usage_reported": usage_reported and terminal_seen and not stopping and not stream_disconnected,
            "usage_known": dict(totals),
            "progress": progress,
            "shutdown": {'terminal_seen': terminal_seen, 'stop_reason': stopping,
                         'unsettled': not terminal_seen or bool(stopping),
                         'response_stream_disconnected': stream_disconnected},
            "stderr": "".join(self._stderr_lines),
            "turn": turn_id,
        }
        if terminal_seen:result['stage_execution_finished_at']=time.time()
        return result

    def close(self) -> None:
        process = getattr(self, "process", None)
        if process is None or process.poll() is not None:
            return
        try:
            if process.stdin is not None:
                process.stdin.close()
        except (OSError, ValueError):
            pass
        try:
            process.terminate()
            process.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            try:
                process.kill()
                process.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                pass


def _thread_id_from_result(result: dict[str, Any]) -> str | None:
    thread = result.get("thread") if isinstance(result, dict) else None
    if isinstance(thread, dict):
        value = thread.get("id") or thread.get("sessionId")
        return str(value) if value else None
    return None


_SESSION_REGISTRY: dict[Path, _CodexAppServerSession] = {}


def _cleanup_private_codex_home(home: Path) -> None:
    """Remove copied credentials, preserving native experiment sessions/logs."""
    try:
        resolved = home.resolve()
        if resolved.parent == _codex_runtime_root(os.environ).resolve():
            # sessions/ contains per-response usage and compaction records that
            # the aggregate app-server payload cannot reconstruct. Keep these
            # records in their original experiment-owned home; do not delete
            # them when retiring the CLI or make a redundant backup copy.
            (resolved / "auth.json").unlink(missing_ok=True)
    except OSError:
        return


def close_codex_cli_sessions() -> None:
    sessions = list(_SESSION_REGISTRY.items())
    errors=[]
    for workspace,session in sessions:
        try:
            session.close()
            _cleanup_private_codex_home(session.private_home)
            if _SESSION_REGISTRY.get(workspace) is session:_SESSION_REGISTRY.pop(workspace)
        except Exception as exc:
            errors.append(exc)
    if errors:
        for error in errors[1:]:errors[0].add_note('additional Codex cleanup failure: '+repr(error))
        raise errors[0]


def close_codex_cli_session(workspace: Path) -> None:
    """Close one workspace-scoped app-server session and its private auth copy."""

    resolved = workspace.expanduser().resolve()
    session = _SESSION_REGISTRY.pop(resolved, None)
    if session is None:
        return
    session.close()
    _cleanup_private_codex_home(session.private_home)


atexit.register(close_codex_cli_sessions)


def _make_payload(
    *,
    model: str,
    started: float,
    response_path: Path,
    log_path: Path,
    command: list[str],
    result_text: str,
    usage: dict[str, int],
    response_ids: list[str],
    session_id: str | None,
    terminal_status: str,
    stderr: str,
    max_output_tokens: int,
    usage_reported: bool = True,
) -> tuple[int, dict[str, Any]]:
    error: str | None = None
    if terminal_status != "completed":
        error = f"Codex app-server turn ended with status {terminal_status}"
    if max_output_tokens is not None and usage["output_tokens"] > int(max_output_tokens):
        error = (
            f"Agent output token budget exceeded: {usage['output_tokens']} > "
            f"{int(max_output_tokens)}"
        )
    if not result_text and not error:
        result_text = "Agent completed requested workspace edits."
    payload = {
        "type": "result",
        "provider": "codex_cli",
        "is_error": bool(error),
        "result": error or result_text,
        "terminal_reason": (
            "cancelled" if terminal_status == "cancelled" else "budget_exceeded"
            if error and "budget" in error.lower()
            else "timeout"
            if error and "timeout" in error.lower()
            else "cli_error"
            if error
            else "completed"
        ),
        "duration_ms": round((time.monotonic() - started) * 1000),
        "num_turns": 1,
        "session_id": session_id,
        "provider_response_ids": response_ids,
        "usage": {
            "input_tokens": usage["input_tokens"] if usage_reported else None,
            "cache_creation_input_tokens": None,
            "cache_read_input_tokens": None,
            "output_tokens": usage["output_tokens"] if usage_reported else None,
            "output_tokens_details": {"thinking_tokens": usage["thinking_tokens"] if usage_reported else None},
        },
        "modelUsage": {
            model: {
                "provider": "codex_cli",
                "inputTokens": usage["input_tokens"] if usage_reported else None,
                "cacheReadInputTokens": None,
                "cacheCreationInputTokens": None,
                "outputTokens": usage["output_tokens"] if usage_reported else None,
                "thinkingTokens": usage["thinking_tokens"] if usage_reported else None,
                "costUSD": None,
            }
        },
        "total_cost_usd": None,
        "command": command,
        "stderr": stderr,
        "usage_unknown": not usage_reported,
    }
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(
        f"command: {json.dumps(command)}\n\n--- stderr ---\n{stderr}\n",
        encoding="utf-8",
    )
    return (1 if payload["is_error"] else 0), payload


def _continue_capx_turn(session, first, deadline, cancel, audit):
    """One suffix-only turn on the live provider thread, within the original deadline."""
    if ("Incomplete response returned, reason: max_output_tokens" not in str(first.get("terminal_status"))
            or not first.get("shutdown", {}).get("terminal_seen")
            or first["shutdown"].get("unsettled") or not session.thread_id
            or (cancel is not None and cancel.is_set())):
        return None
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return None
    prefix = first.get("text") or ""
    audit.update(thread_id=session.thread_id, first_turn=first.get("turn"), prefix_chars=len(prefix))
    prompt = ("The provider truncated your previous response. Continue the same stage within "
              "the remaining time. Keep it short. ")
    if prefix:
        prompt += ("Return only the missing suffix. Your output will be appended verbatim. "
                   "Do not repeat the prefix or reopen a code fence. The saved prefix ends with "
                   + json.dumps(prefix[-800:], ensure_ascii=False))
    else:
        prompt += ("No answer text was delivered yet. Use the existing context and provide "
                   "the concise final answer in the originally requested format.")
    second = session.turn(prompt, timeout=remaining)
    audit["second_turn"] = second.get("turn")
    if session.thread_id != audit["thread_id"]:
        raise RuntimeError("CAP-X continuation changed thread")
    if second.get("terminal_status") == "completed":
        suffix = second.get("text") or ""
        if not suffix.strip():
            return dict(second, terminal_status="failed: empty CAP-X continuation")
        return dict(second, text=suffix if suffix.startswith(prefix) else prefix + suffix)
    return second


def run_codex_cli_agent(
    *,
    prompt: str,
    model: str,
    reasoning_effort: str,
    workspace: Path,
    response_path: Path,
    log_path: Path,
    timeout_seconds: int,
    max_output_tokens: int,
    session_id: str | None = None,
    environment: Mapping[str, str] | None = None,
    executable: str = "codex",
    dynamic_tools: list[dict[str, Any]] | None = None,
    tool_handler: Callable[[str, str], str | list[dict[str, str]]] | None = None,
    input_items: list[dict[str, Any]] | None = None,
    disable_builtin_tools: bool = False,
    max_transient_attempts: int = 3,
    cancel_event=None,
    deadline_at=None,
    enforce_output_budget: bool = True,
) -> tuple[int, dict[str, Any]]:
    """Run one Controller-triggered turn on a persistent isolated CLI session."""

    started = time.monotonic()
    if max_transient_attempts < 1:
        raise ValueError("max_transient_attempts must be positive")
    workspace = workspace.expanduser().resolve()
    if not workspace.is_dir():
        raise FileNotFoundError(workspace)
    configured = dict(os.environ if environment is None else environment)
    configured['BENCHMARK_CODEX_CALL_PATH']=str(response_path.resolve())
    for name in tuple(configured):
        # Keep OAuth fields long enough for _prepare_private_codex_home() to
        # materialize the temporary auth cache, then remove them before the
        # app-server and its command tool are launched.
        if (
            name.startswith("CODEX_")
            and name not in _CODEX_PASSTHROUGH_ENV
            and name not in _CODEX_OAUTH_ENV
        ):
            configured.pop(name)
    configured.setdefault("PYTHONUNBUFFERED", "1")
    private_home = _prepare_private_codex_home(workspace, configured)
    for name in tuple(configured):
        if name.startswith("CODEX_") and name not in _CODEX_PASSTHROUGH_ENV:
            configured.pop(name)
    # _prepare_private_codex_home replaced any caller-provided home with the
    # isolated copy. Keep that one variable so the CLI does not fall back to
    # ~/.codex, which is intentionally outside the Landlock allowlist.
    configured["CODEX_HOME"] = str(private_home)
    # Prefer the copied, role-specific auth file when it exists.  Responses
    # API credentials from the campaign environment must not silently override
    # the Codex provider selected in CODEX_HOME/config.toml.
    if (private_home / "auth.json").is_file():
        for name in (
            "OPENAI_API_KEY",
            "ASPIRE_OPENAI_API_KEY",
            "OPENAI_BASE_URL",
            "ASPIRE_OPENAI_BASE_URL",
        ):
            configured.pop(name, None)
    temp_dir = workspace / ".tmp"
    temp_dir.mkdir(exist_ok=True)
    configured["TMPDIR"] = str(temp_dir)
    # The CLI may use the user's authenticated provider configuration, but no
    # project rules or MCP/plugin configuration is allowed to affect a role.
    # Keep controller-created workspace roots read-only. The app-server stays
    # alive in this process; this function is still the only turn trigger.
    output_dir = workspace / "outputs"
    output_dir.mkdir(exist_ok=True)
    configured["ASPIRE_CODEX_WORKSPACE"] = str(workspace)
    command = [executable, "app-server", "--listen", "stdio://"]
    result_text = ""
    usage = {"input_tokens": 0, "output_tokens": 0, "thinking_tokens": 0}
    usage_reported = False
    usage_attempts = []
    settled_turns=set()
    continuation = {}
    rpc_context={"method":None,"write_state":"not_written","thread_id":session_id,"turn_id":None}
    failure_kind=None
    current=None
    def settle(result):
        nonlocal usage_reported
        key=(returned_session_id,result.get('turn'))
        if result.get('turn') and key in settled_turns:return
        settled_turns.add(key)
        usage_attempts.append(result)
        usage_reported=all(r.get('usage_reported',False) for r in usage_attempts)
        for name in usage:
            usage[name]+=int((result.get('usage_known') or result.get('usage') or {}).get(name) or 0)

    def recover_checkpoint():
        if current is None:return
        checkpoint=getattr(current,'last_turn_checkpoint',None)
        if (not isinstance(checkpoint,dict) or checkpoint.get('call')!=str(response_path.resolve())
                or checkpoint.get('thread_id')!=returned_session_id or not checkpoint.get('turn_id')):return
        result=dict(text=checkpoint.get('text',''),turn=checkpoint['turn_id'],usage_known=checkpoint['usage_known'],
            usage_reported=False,terminal_status=checkpoint.get('terminal_status','failed'),
            shutdown=dict(terminal_seen=checkpoint.get('terminal_seen',False),unsettled=not checkpoint.get('terminal_seen',False)))
        if 'stage_execution_finished_at' in checkpoint:result['stage_execution_finished_at']=checkpoint['stage_execution_finished_at']
        settle(result)
    terminal_status = "failed"
    stderr = ""
    session_recovery_note = ""
    returned_session_id = session_id
    # CAP-X completion requests are already parallelised by its ensemble
    # executor.  A second, process-wide flock here silently serialises those
    # requests (and makes the measured request time include an arbitrary wait).
    # The completion path opts out explicitly; Aspire's semantic-agent path
    # retains its provider admission policy.
    provider_slot = None
    if configured.get("BENCHMARK_COMPLETION_CONTRACT") != "1":
        provider_slot = _acquire_provider_slot(configured)
    try:
        current = _SESSION_REGISTRY.get(workspace)
        if current is None or current.process.poll() is not None or (
            session_id and current.thread_id != session_id
        ) or (current is not None and (
            current.model != model or current.dynamic_tools != list(dynamic_tools or [])
            or current.disable_builtin_tools != disable_builtin_tools
        )
        ):
            if current is not None:
                current.close()
                # The private home is deterministic per role workspace. This
                # call already refreshed that same directory above; deleting
                # it while replacing a session would make the next app-server
                # fail before startup. Only remove an actually different,
                # stale runtime home.
                if current.private_home.resolve() != private_home.resolve():
                    _cleanup_private_codex_home(current.private_home)
            session_kwargs = {
                "workspace": workspace,
                "private_home": private_home,
                "temp_dir": temp_dir,
                "model": model,
                "reasoning_effort": reasoning_effort,
                "executable": executable,
                "environment": configured,
                "dynamic_tools": dynamic_tools,
                "tool_handler": tool_handler,
                "disable_builtin_tools": disable_builtin_tools,
            }
            try:
                current = _CodexAppServerSession(
                    **session_kwargs,
                    thread_id=session_id,
                )
            except RuntimeError as exc:
                detail = str(exc).lower()
                if configured.get("BENCHMARK_CONVERSATION_ROOT") or not session_id or not (
                    "thread/resume" in detail
                    and (
                        "no rollout found" in detail
                        or "thread not found" in detail
                        or "unknown thread" in detail
                    )
                ):
                    raise
                # Some OpenAI-compatible relays do not retain Codex thread
                # state indefinitely. The Controller prompt and role
                # workspace are authoritative, so continue in a fresh remote
                # thread without discarding any local evidence or artifacts.
                session_recovery_note = (
                    f"remote session {session_id} was unavailable; "
                    "continued in a fresh thread\n"
                )
                current = _CodexAppServerSession(
                    **session_kwargs,
                    thread_id=None,
                )
            _SESSION_REGISTRY[workspace] = current
        # The first turn can disconnect after thread/start and before turn/completed.
        # Keep the confirmed ID so the experiment can resume that same native thread.
        returned_session_id = current.thread_id
        if configured.get("BENCHMARK_CONVERSATION_ROOT"):
            receipt = Path(configured["BENCHMARK_CONVERSATION_ROOT"]) / "native_thread.json"
            if receipt.exists():
                if json.loads(receipt.read_bytes())["session_id"] != returned_session_id:
                    raise RuntimeError("native thread differs from the registered experiment conversation")
            else:
                _atomic_json(receipt, {"session_id": returned_session_id})
        current.tool_handler = tool_handler
        if hasattr(current,'environment'):current.environment['BENCHMARK_CODEX_CALL_PATH']=str(response_path.resolve())
        current.usage_checkpoint = lambda value: _atomic_json(response_path.with_suffix('.usage.json'), value)
        current.cancel_event = cancel_event
        current.stage_deadline = deadline_at
        turn_prompt = (
            prompt.rstrip()
            + f"\n\nController constraint: keep the final response and reasoning within "
            f"{int(max_output_tokens)} output tokens.\n"
        )
        if not enforce_output_budget:
            turn_prompt = prompt
        # OpenAI-compatible relays can occasionally close a Responses stream
        # before response.completed even though the app-server and thread are
        # still healthy. Retrying that transport failure on the same thread is
        # safe: the failed turn is terminal and produced no atomic response.
        # Keep one wall-clock deadline and preserve usage/response IDs from
        # every transport attempt so accounting remains conservative.
        turn_deadline = time.monotonic() + max(1, int(timeout_seconds))
        retry_notes: list[str] = []
        for turn_attempt in range(1, max_transient_attempts + 1):
            remaining = (
                max(1, int(timeout_seconds))
                if turn_attempt == 1
                else max(1, int(turn_deadline - time.monotonic()))
            )
            effective_input = input_items
            if effective_input is not None and enforce_output_budget:
                effective_input = [dict(item) for item in effective_input]
                effective_input.append({
                    "type": "text",
                    "text": (
                        "Controller constraint: keep the final response and reasoning "
                        f"within {int(max_output_tokens)} output tokens."
                    ),
                })
            if effective_input is None:
                result = current.turn(turn_prompt, timeout=remaining)
            else:
                result = current.turn(
                    turn_prompt,
                    timeout=remaining,
                    input_items=effective_input,
                )
            returned_session_id = current.thread_id
            settle(result)
            if configured.get("BENCHMARK_COMPLETION_CONTRACT") == "1" and not continuation:
                if deadline_at is not None:
                    turn_deadline = min(turn_deadline, time.monotonic() + deadline_at - time.time())
                followup = _continue_capx_turn(current, result, turn_deadline, cancel_event, continuation)
                if followup is not None:
                    result = followup
                    settle(result)
            result_text = str(result.get("text") or "")
            attempt_usage = result.get("usage") or {}
            terminal_status = str(result.get("terminal_status") or "completed")
            attempt_stderr = str(result.get("stderr") or "")
            transient_detail = f"{terminal_status}\n{attempt_stderr}".lower()
            transient = terminal_status == "failed" and any(
                marker in transient_detail
                for marker in (
                    "stream disconnected before completion",
                    "stream closed before response.completed",
                    "connection reset",
                    "connection refused",
                    "connection closed",
                    "bad gateway",
                    "gateway timeout",
                    "service unavailable",
                    "status 502 bad gateway",
                    "status 503 service unavailable",
                    "status 504 gateway timeout",
                    "429 too many requests",
                    "http 429",
                    "http 502",
                    "http 503",
                    "http 504",
                )
            )
            if not transient or turn_attempt == max_transient_attempts:
                stderr = (
                    session_recovery_note
                    + "".join(retry_notes)
                    + attempt_stderr
                )
                break
            retry_notes.append(
                f"transient provider stream failure on turn attempt "
                f"{turn_attempt}/{max_transient_attempts}; retrying the same thread\n"
            )
            if time.monotonic() >= turn_deadline:
                terminal_status = "timeout"
                stderr = session_recovery_note + "".join(retry_notes)
                break
            time.sleep(min(2 ** (turn_attempt - 1), 4))
    except TimeoutError as exc:
        failure_kind=getattr(exc,'reason',None) or ('cancelled' if cancel_event is not None and cancel_event.is_set()
            else 'stage_time_exhausted' if deadline_at is not None and time.time()>=deadline_at else 'rpc_transport_timeout')
        terminal_status = 'cancelled' if failure_kind=='cancelled' else 'timeout' if failure_kind=='stage_time_exhausted' else 'failed'
        rpc_context=getattr(exc,'codex_context',getattr(current,'rpc_context',rpc_context))
        returned_session_id=rpc_context.get('thread_id') or returned_session_id
        recover_checkpoint()
        current = _SESSION_REGISTRY.pop(workspace, None)
        if current is not None:
            current.close()
            _cleanup_private_codex_home(current.private_home)
    except (OSError, RuntimeError) as exc:
        terminal_status = f"failed: {exc}"
        stderr = str(exc)
        rpc_context=getattr(exc,'codex_context',getattr(current,'rpc_context',rpc_context))
        returned_session_id=rpc_context.get('thread_id') or returned_session_id
        recover_checkpoint()
        current = _SESSION_REGISTRY.pop(workspace, None)
        if current is not None:
            current.close()
            _cleanup_private_codex_home(current.private_home)
    finally:
        _release_provider_slot(provider_slot)
    if current is not None:rpc_context=getattr(current,'rpc_context',rpc_context)
    rc, payload = _make_payload(
        model=model,
        started=started,
        response_path=response_path,
        log_path=log_path,
        command=command,
        result_text=result_text,
        usage=usage,
        response_ids=_provider_response_ids(private_home, returned_session_id,
            {r["turn"] for r in usage_attempts if r.get("turn")}),
        session_id=returned_session_id,
        terminal_status=terminal_status,
        stderr=stderr,
        max_output_tokens=max_output_tokens if enforce_output_budget else None,
        usage_reported=usage_reported,
    )
    if continuation:
        payload["capx_continuation"] = continuation
    if usage_attempts and usage_attempts[-1].get('progress'):
        payload['progress'] = usage_attempts[-1]['progress']
        payload['idle_timeout'] = usage_attempts[-1]['shutdown'].get('stop_reason') == 'idle_timeout'
    payload['usage_known'] = dict(usage)
    ended=bool(usage_attempts and usage_attempts[-1].get('shutdown',{}).get('terminal_seen'))
    not_submitted=not usage_attempts and (rpc_context.get('method')!='turn/start' or rpc_context.get('write_state')=='not_written')
    payload['native_turn_state']='ended' if ended else 'not_submitted' if not_submitted else 'unresolved'
    payload['rpc_context']=rpc_context
    if failure_kind:
        payload['failure_kind']=failure_kind
        payload['terminal_reason']='api_error' if failure_kind=='rpc_transport_timeout' else failure_kind
    if usage_attempts and 'stage_execution_finished_at' in usage_attempts[-1]:
        payload['stage_execution_finished_at']=usage_attempts[-1]['stage_execution_finished_at']
        payload['cleanup_seconds']=max(0.,time.time()-payload['stage_execution_finished_at'])
    payload['usage_accounting'] = {
        'known_usage': dict(usage), 'complete': usage_reported,
        'source': 'codex_token_usage_notifications', 'estimated': False,
        'attempts': [{'shutdown': r.get('shutdown'), 'usage_reported': r.get('usage_reported'),
                      'usage_known': r.get('usage_known'), 'turn': r.get('turn')} for r in usage_attempts]}
    _atomic_json(response_path, payload)
    return rc, payload



__all__ = [
    "close_codex_cli_session",
    "close_codex_cli_sessions",
    "inspect_codex_configuration",
    "probe_codex_authentication",
    "run_codex_cli_agent",
]
