"""Restricted OpenAI Responses agent for ASPIRE reasoning workspaces."""

from __future__ import annotations

import base64
import fnmatch
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, Mapping

import numpy as np
from openai import OpenAI

from robolab.benchmark.campaign_manifest import ASPIRE_AGENT_MODEL
from robolab.benchmark.context_compaction import ResponsesContextManager


# Keep individual file reads small enough that repeated tool rounds do not
# push Qwen requests beyond the remote server's practical context window.
MAX_TEXT_CHARS = 65_536
MAX_WRITE_FILE_CHARS = 32_768
MAX_IMAGE_BYTES = 12 * 1024 * 1024
MAX_ARRAY_BYTES = 256 * 1024 * 1024
MAX_LIST_RESULTS = 500
MAX_GREP_RESULTS = 300
MAX_TOOL_ROUNDS = 64

SYSTEM_INSTRUCTIONS = """You are the ASPIRE reasoning agent for one isolated task workspace.
Use only the supplied workspace tools. Paths must be relative to the workspace. Read task,
API, skill, and evidence files as needed. You may create or change files only below outputs/.
Do not infer or request any parent-project path, hidden state, network, environment,
or data that the Controller did not explicitly place in this workspace. Validation,
evaluation, and held-out facts may be used only when present in the workspace for the
requested reporting role. Complete the requested artifact before replying.
The supplied bash tool runs python/python3 from the Controller's Python environment,
with real NumPy available. Use numpy.load(..., allow_pickle=False) or read_array for
NPY evidence; never implement an NPY parser or a fake NumPy module.
The Controller owns real Isaac replay. After an evidence-based policy edit, run a
syntax check and return the artifact promptly. Do not create or debug mock robot
APIs, fake physics, NumPy shims, or synthetic success tests. They do not validate
robot behavior. Do not import /tmp/shim or reuse earlier mock-test files.
For a large existing code artifact that must be preserved, use copy_file to make the
required output copy first, then use edit_file for the small verified changes. Do not
reconstruct unchanged source code by emitting it in a new write_file call.
When evidence/agent-evidence-catalog.json exists, treat it as the authoritative
mode-invariant Tool evidence index. Start with the specific failed replay paths
provided in the request: its compact summary, trace, and relevant keyframes.
Read raw operation manifests and additional observations only to resolve a concrete
question. Stage-0 scene exploration is not evidence of a policy replay failure.
"""


_TEXT_TOOL_BLOCK = re.compile(r"<tool_call>\s*(.*?)\s*</tool_call>", re.DOTALL)
_TEXT_TOOL_FUNCTION = re.compile(r"<function=([^>\n]+)>\s*(.*?)\s*</function>", re.DOTALL)
_TEXT_TOOL_PARAMETER = re.compile(
    r"<parameter=([^>\n]+)>\s*(.*?)\s*</parameter>", re.DOTALL
)


WORKSPACE_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "name": "bash",
        "description": "Run a bounded Bash command from the task workspace and return stdout, stderr, and exit code.",
        "parameters": {
            "type": "object",
            "properties": {
                "command": {"type": "string"},
                "timeout_seconds": {"type": "integer", "minimum": 1, "maximum": 3600},
            },
            "required": ["command", "timeout_seconds"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "read_file",
        "description": "Read a UTF-8 text file inside the task workspace.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "start_line": {"type": ["integer", "null"]},
                "end_line": {"type": ["integer", "null"]},
            },
            "required": ["path", "start_line", "end_line"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "read_image",
        "description": "View a PNG, JPEG, or WEBP image inside the task workspace.",
        "parameters": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "read_array",
        "description": (
            "Read a safe NumPy NPY/NPZ Agent-evidence array. Returns metadata, "
            "statistics, and values for bounded selections."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "array_name": {"type": ["string", "null"]},
                "selection": {
                    "type": ["array", "null"],
                    "items": {
                        "anyOf": [
                            {"type": "integer"},
                            {
                                "type": "array",
                                "items": {"type": ["integer", "null"]},
                                "minItems": 2,
                                "maxItems": 3,
                            },
                        ]
                    },
                },
                "max_values": {"type": "integer", "minimum": 1, "maximum": 2048},
            },
            "required": ["path", "array_name", "selection", "max_values"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "write_file",
        "description": (
            "Write a complete UTF-8 file below outputs/. For an existing file larger than "
            "32K, use copy_file first and then edit_file; do not rewrite the whole file."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "content": {"type": "string"},
            },
            "required": ["path", "content"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "copy_file",
        "description": (
            "Copy an existing workspace file byte-for-byte to a destination below outputs/. "
            "Use this before edit_file when most of a large code artifact is unchanged. "
            "The source remains read-only and both paths must stay inside this workspace."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "source": {"type": "string"},
                "destination": {"type": "string"},
            },
            "required": ["source", "destination"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "edit_file",
        "description": "Replace exact text in an existing UTF-8 file below outputs/.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "old_text": {"type": "string"},
                "new_text": {"type": "string"},
                "replace_all": {"type": "boolean"},
            },
            "required": ["path", "old_text", "new_text", "replace_all"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "glob_files",
        "description": "List workspace paths matching a relative glob pattern.",
        "parameters": {
            "type": "object",
            "properties": {"pattern": {"type": "string"}},
            "required": ["pattern"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "grep_files",
        "description": "Search UTF-8 workspace files with a regular expression.",
        "parameters": {
            "type": "object",
            "properties": {
                "pattern": {"type": "string"},
                "path": {"type": "string"},
                "file_glob": {"type": ["string", "null"]},
            },
            "required": ["pattern", "path", "file_glob"],
            "additionalProperties": False,
        },
        "strict": True,
    },
]


def _strip_textual_thinking(text: str) -> str:
    """Return the visible answer from Qwen-style inline thinking output."""

    if "</think>" not in text:
        return text
    return text.rsplit("</think>", 1)[1].lstrip()


def _tool_property_types(name: str) -> dict[str, set[str]]:
    for tool in WORKSPACE_TOOLS:
        if tool.get("name") != name:
            continue
        properties = tool.get("parameters", {}).get("properties", {})
        result: dict[str, set[str]] = {}
        for key, schema in properties.items():
            declared = schema.get("type") if isinstance(schema, dict) else None
            values = declared if isinstance(declared, list) else [declared]
            result[str(key)] = {str(value) for value in values if value is not None}
        return result
    return {}


def _decode_textual_parameter(value: str, expected_types: set[str]) -> Any:
    value = value.strip()
    # File contents, paths, patterns, and other string arguments must remain
    # text even when they happen to contain valid JSON.
    if "string" in expected_types:
        return value
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return value


def _textual_function_calls(text: str, response_id: str) -> list[dict[str, Any]]:
    """Normalize tool calls emitted as text by vLLM without a tool parser."""

    calls: list[dict[str, Any]] = []
    for index, match in enumerate(_TEXT_TOOL_BLOCK.finditer(text), start=1):
        block = match.group(1).strip()
        name: str | None = None
        arguments: dict[str, Any] | None = None
        try:
            payload = json.loads(block)
        except json.JSONDecodeError:
            payload = None
        if isinstance(payload, dict):
            candidate_name = payload.get("name") or payload.get("function")
            candidate_arguments = payload.get("arguments") or payload.get("parameters")
            if isinstance(candidate_name, str) and isinstance(candidate_arguments, dict):
                name = candidate_name.strip()
                arguments = candidate_arguments
        if name is None:
            function = _TEXT_TOOL_FUNCTION.fullmatch(block)
            if function is None:
                continue
            name = function.group(1).strip()
            property_types = _tool_property_types(name)
            arguments = {
                parameter.group(1).strip(): _decode_textual_parameter(
                    parameter.group(2),
                    property_types.get(parameter.group(1).strip(), set()),
                )
                for parameter in _TEXT_TOOL_PARAMETER.finditer(function.group(2))
            }
        if not name or arguments is None:
            continue
        calls.append(
            {
                "type": "function_call",
                "name": name,
                "arguments": json.dumps(arguments, ensure_ascii=False),
                "call_id": f"call_text_{response_id}_{index}",
            }
        )
    return calls


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def _safe_path(workspace: Path, value: str, *, writable: bool = False) -> Path:
    relative = Path(value)
    if not value or relative.is_absolute() or ".." in relative.parts:
        raise ValueError("path must be a non-empty workspace-relative path without '..'")
    workspace = workspace.resolve()
    candidate = workspace.joinpath(relative)
    resolved = candidate.resolve(strict=False)
    if resolved != workspace and workspace not in resolved.parents:
        raise ValueError("path escapes the task workspace")
    if writable and (not relative.parts or relative.parts[0] != "outputs"):
        raise PermissionError("writes are allowed only below outputs/")
    return candidate


def _read_text(path: Path) -> str:
    if not path.is_file():
        raise FileNotFoundError(path.name)
    if path.stat().st_size > MAX_TEXT_CHARS * 4:
        raise ValueError("text file exceeds the workspace read limit")
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("file is not UTF-8 text; use read_image for supported images") from exc


def _text_output(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True)


def _dispatch_tool(
    workspace: Path, name: str, arguments: dict[str, Any]
) -> str | list[dict[str, str]]:
    if name == "bash":
        command = arguments.get("command")
        timeout_seconds = arguments.get("timeout_seconds", 120)
        if not isinstance(command, str) or not command.strip():
            raise ValueError("command must be a non-empty string")
        if (not isinstance(timeout_seconds, int) or isinstance(timeout_seconds, bool)
                or not 1 <= timeout_seconds <= 3600):
            raise ValueError("timeout_seconds must be an integer from 1 to 3600")
        workspace = workspace.resolve(strict=True)
        shell_env = {key: os.environ[key] for key in ("PATH", "LANG", "LC_ALL", "TZ") if key in os.environ}
        shell_env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + shell_env.get("PATH", os.defpath)
        shell_env["HOME"] = str(workspace)
        try:
            completed = subprocess.run(
                ["bash", "--noprofile", "--norc", "-c", command],
                cwd=workspace, env=shell_env, text=True, capture_output=True,
                timeout=timeout_seconds, check=False,
            )
            return _text_output({
                "ok": completed.returncode == 0, "command": command,
                "returncode": completed.returncode,
                "stdout": completed.stdout[-MAX_TEXT_CHARS:],
                "stderr": completed.stderr[-MAX_TEXT_CHARS:],
            })
        except subprocess.TimeoutExpired as exc:
            return _text_output({
                "ok": False, "command": command, "returncode": None,
                "stdout": (exc.stdout or "")[-MAX_TEXT_CHARS:],
                "stderr": (exc.stderr or "")[-MAX_TEXT_CHARS:],
                "error": f"bash timeout after {timeout_seconds}s",
            })
    if name == "read_file":
        path = _safe_path(workspace, str(arguments["path"]))
        text = _read_text(path)
        lines = text.splitlines(keepends=True)
        start = arguments.get("start_line")
        end = arguments.get("end_line")
        if start is not None and (not isinstance(start, int) or isinstance(start, bool) or start < 1):
            raise ValueError("start_line must be null or an integer >= 1")
        if end is not None and (not isinstance(end, int) or isinstance(end, bool) or end < 1):
            raise ValueError("end_line must be null or an integer >= 1")
        first = 1 if start is None else start
        last = len(lines) if end is None else min(end, len(lines))
        if last < first:
            raise ValueError("end_line must not precede start_line")
        content = "".join(lines[first - 1:last])
        if len(content) > MAX_TEXT_CHARS:
            content = content[:MAX_TEXT_CHARS] + "\n<workspace-read-truncated>\n"
        return _text_output(
            {"ok": True, "path": str(arguments["path"]), "start_line": first, "end_line": last, "content": content}
        )

    if name == "read_image":
        path = _safe_path(workspace, str(arguments["path"]))
        if not path.is_file() or path.stat().st_size > MAX_IMAGE_BYTES:
            raise ValueError("image is missing or exceeds the workspace image limit")
        mime, _ = mimetypes.guess_type(path.name)
        if mime not in {"image/png", "image/jpeg", "image/webp"}:
            raise ValueError("read_image supports PNG, JPEG, and WEBP only")
        data = base64.b64encode(path.read_bytes()).decode("ascii")
        return [
            {"type": "input_text", "text": _text_output({"ok": True, "path": str(arguments["path"])})},
            {"type": "input_image", "image_url": f"data:{mime};base64,{data}", "detail": "high"},
        ]

    if name == "read_array":
        path = _safe_path(workspace, str(arguments["path"]))
        if (
            not path.is_file()
            or path.suffix.lower() not in {".npy", ".npz"}
            or path.stat().st_size > MAX_ARRAY_BYTES
        ):
            raise ValueError("array is missing, unsupported, or exceeds the read limit")
        if "agent_evidence" not in path.relative_to(workspace).parts:
            raise PermissionError("read_array is restricted to Agent evidence")
        array_name = arguments.get("array_name")
        selection = arguments.get("selection")
        max_values = arguments.get("max_values")
        if not isinstance(max_values, int) or isinstance(max_values, bool):
            raise TypeError("max_values must be an integer")
        loaded = np.load(path, allow_pickle=False, mmap_mode="r" if path.suffix == ".npy" else None)
        try:
            if isinstance(loaded, np.lib.npyio.NpzFile):
                names = list(loaded.files)
                if array_name is None:
                    return _text_output(
                        {"ok": True, "path": str(arguments["path"]), "arrays": names}
                    )
                if array_name not in loaded.files:
                    raise ValueError(f"array_name must be one of {names}")
                array = np.asarray(loaded[array_name])
            else:
                if array_name is not None:
                    raise ValueError("array_name must be null for NPY files")
                array = np.asarray(loaded)
            if selection is not None:
                if not isinstance(selection, list) or len(selection) > array.ndim:
                    raise ValueError("selection must be null or have at most one item per axis")
                indices = []
                for item in selection:
                    if isinstance(item, bool):
                        raise TypeError("boolean array indices are forbidden")
                    if isinstance(item, int):
                        indices.append(item)
                    elif isinstance(item, list) and 2 <= len(item) <= 3:
                        start, stop = item[:2]
                        step = item[2] if len(item) == 3 else None
                        if any(
                            value is not None and (
                                not isinstance(value, int) or isinstance(value, bool)
                            )
                            for value in (start, stop, step)
                        ):
                            raise TypeError("slice values must be integers or null")
                        indices.append(slice(start, stop, step))
                    else:
                        raise TypeError("each selection item must be an integer or [start, stop, step]")
                indices.extend(slice(None) for _ in range(array.ndim - len(indices)))
                array = np.asarray(array[tuple(indices)])
            finite = (
                array[np.isfinite(array)]
                if np.issubdtype(array.dtype, np.number)
                else np.asarray([], dtype=np.float64)
            )
            result: dict[str, Any] = {
                "ok": True,
                "path": str(arguments["path"]),
                "array_name": array_name,
                "shape": list(array.shape),
                "dtype": str(array.dtype),
                "size": int(array.size),
            }
            if finite.size:
                result["statistics"] = {
                    "finite_count": int(finite.size),
                    "min": float(np.min(finite)),
                    "max": float(np.max(finite)),
                    "mean": float(np.mean(finite)),
                }
            if array.size <= max_values:
                result["values"] = array.tolist()
            else:
                result["values_omitted"] = (
                    f"selection contains {array.size} values; refine selection to "
                    f"at most {max_values}"
                )
            return _text_output(result)
        finally:
            close = getattr(loaded, "close", None)
            if callable(close):
                close()

    if name == "write_file":
        path = _safe_path(workspace, str(arguments["path"]), writable=True)
        content = arguments["content"]
        if not isinstance(content, str):
            raise TypeError("content must be a string")
        if len(content) > MAX_WRITE_FILE_CHARS:
            raise ValueError(
                "write_file is limited to 32768 characters; use copy_file first, "
                "then edit_file for a large existing artifact"
            )
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_text(content, encoding="utf-8")
        temporary.replace(path)
        return _text_output({"ok": True, "path": str(arguments["path"]), "chars": len(content)})

    if name == "copy_file":
        source = _safe_path(workspace, str(arguments["source"]))
        destination = _safe_path(workspace, str(arguments["destination"]), writable=True)
        if not source.is_file():
            raise FileNotFoundError(source.name)
        resolved_source = source.resolve(strict=True)
        resolved_workspace = workspace.resolve()
        if resolved_source != resolved_workspace and resolved_workspace not in resolved_source.parents:
            raise PermissionError("source escapes the task workspace")
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_name(destination.name + ".tmp")
        shutil.copyfile(resolved_source, temporary)
        temporary.replace(destination)
        return _text_output({"ok": True, "source": str(arguments["source"]),
                             "path": str(arguments["destination"]),
                             "bytes": destination.stat().st_size})

    if name == "edit_file":
        path = _safe_path(workspace, str(arguments["path"]), writable=True)
        text = _read_text(path)
        old = arguments["old_text"]
        new = arguments["new_text"]
        replace_all = arguments["replace_all"]
        if not isinstance(old, str) or not old:
            raise ValueError("old_text must be a non-empty string")
        if not isinstance(new, str) or not isinstance(replace_all, bool):
            raise TypeError("new_text must be a string and replace_all must be a boolean")
        count = text.count(old)
        if count == 0:
            raise ValueError("old_text was not found")
        if count > 1 and not replace_all:
            raise ValueError("old_text is not unique; set replace_all or provide more context")
        updated = text.replace(old, new, -1 if replace_all else 1)
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_text(updated, encoding="utf-8")
        temporary.replace(path)
        return _text_output({"ok": True, "path": str(arguments["path"]), "replacements": count if replace_all else 1})

    if name == "glob_files":
        pattern = str(arguments["pattern"])
        _safe_path(workspace, pattern.replace("*", "x").replace("?", "x"))
        matches: list[str] = []
        for path in workspace.glob(pattern):
            try:
                resolved = path.resolve(strict=False)
            except OSError:
                continue
            if resolved != workspace.resolve() and workspace.resolve() not in resolved.parents:
                continue
            matches.append(path.relative_to(workspace).as_posix() + ("/" if path.is_dir() else ""))
            if len(matches) >= MAX_LIST_RESULTS:
                break
        return _text_output({"ok": True, "pattern": pattern, "matches": sorted(matches), "truncated": len(matches) >= MAX_LIST_RESULTS})

    if name == "grep_files":
        expression = re.compile(str(arguments["pattern"]))
        root = _safe_path(workspace, str(arguments["path"]))
        file_glob = arguments.get("file_glob")
        if file_glob is not None and not isinstance(file_glob, str):
            raise TypeError("file_glob must be null or a string")
        candidates = [root] if root.is_file() else root.rglob("*")
        matches: list[dict[str, Any]] = []
        workspace_resolved = workspace.resolve()
        for path in candidates:
            try:
                resolved = path.resolve(strict=False)
            except OSError:
                continue
            if (
                resolved != workspace_resolved
                and workspace_resolved not in resolved.parents
            ):
                continue
            if not path.is_file():
                continue
            relative = path.relative_to(workspace).as_posix()
            if file_glob and not fnmatch.fnmatch(relative, file_glob):
                continue
            try:
                text = _read_text(path)
            except (OSError, ValueError):
                continue
            for line_number, line in enumerate(text.splitlines(), start=1):
                if expression.search(line):
                    matches.append({"path": relative, "line": line_number, "text": line[:2000]})
                    if len(matches) >= MAX_GREP_RESULTS:
                        return _text_output({"ok": True, "matches": matches, "truncated": True})
        return _text_output({"ok": True, "matches": matches, "truncated": False})

    raise ValueError(f"unknown workspace tool: {name}")


def execute_workspace_tool(
    workspace: Path, name: str, raw_arguments: str
) -> str | list[dict[str, str]]:
    try:
        arguments = json.loads(raw_arguments)
        if not isinstance(arguments, dict):
            raise TypeError("tool arguments must be a JSON object")
        return _dispatch_tool(workspace.resolve(), name, arguments)
    except Exception as exc:
        return _text_output({"ok": False, "error": f"{type(exc).__name__}: {exc}"})


def _dump(item: Any) -> dict[str, Any]:
    if isinstance(item, dict):
        return item
    return item.model_dump(exclude_none=True)


def _usage_dict(response: Any) -> dict[str, int]:
    raw = _dump(response.usage) if getattr(response, "usage", None) is not None else {}
    input_details = raw.get("input_tokens_details") or {}
    output_details = raw.get("output_tokens_details") or {}
    return {
        "input_tokens": int(raw.get("input_tokens") or 0),
        "cache_read_input_tokens": int(input_details.get("cached_tokens") or 0),
        "output_tokens": int(raw.get("output_tokens") or 0),
        "thinking_tokens": int(output_details.get("reasoning_tokens") or 0),
    }


def _latest_history(role_root: Path, turn: int, session_id: str) -> list[dict[str, Any]]:
    for prior in range(turn - 1, 0, -1):
        response = role_root / f"turn_{prior:03d}" / "response.json"
        if not response.is_file():
            continue
        try:
            payload = json.loads(response.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        history = payload.get("session_history")
        # A timeout or output-budget stop can still leave a complete atomic
        # session history. Reusing it lets the Controller ask the same Actor
        # to finish the requested artifact without replaying earlier turns.
        resumable_reason = payload.get("terminal_reason") in {
            "budget_exceeded", "incomplete_response", "timeout",
            "tool_round_limit", "api_error",
        }
        if (
            payload.get("session_id") == session_id
            and (payload.get("is_error") is False or resumable_reason)
            and isinstance(history, list)
            and all(isinstance(item, dict) for item in history)
        ):
            return history
    return []


def _agent_payload(
    *,
    model: str,
    session_id: str,
    history: list[dict[str, Any]],
    response_ids: list[str],
    api_calls: list[dict[str, Any]],
    totals: dict[str, int],
    started: float,
    result: str,
    is_error: bool,
    terminal_reason: str,
) -> dict[str, Any]:
    usage = {
        "input_tokens": totals["input_tokens"],
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": totals["cache_read_input_tokens"],
        "output_tokens": totals["output_tokens"],
        "output_tokens_details": {"thinking_tokens": totals["thinking_tokens"]},
    }
    return {
        "type": "result",
        "provider": "openai_responses",
        "is_error": is_error,
        "result": result,
        "terminal_reason": terminal_reason,
        "duration_ms": round((time.monotonic() - started) * 1000),
        "num_turns": len(response_ids),
        "session_id": session_id,
        "provider_response_ids": response_ids,
        # Per-request telemetry is deliberately retained verbatim enough to
        # support later accounting without choosing an aggregation policy at
        # evaluation time. Session history below retains the actual model and
        # workspace-tool messages.
        "api_calls": api_calls,
        "usage": usage,
        "modelUsage": {
            model: {
                "provider": "openai_responses",
                "inputTokens": totals["input_tokens"],
                "cacheReadInputTokens": totals["cache_read_input_tokens"],
                "cacheCreationInputTokens": 0,
                "outputTokens": totals["output_tokens"],
                "thinkingTokens": totals["thinking_tokens"],
                "costUSD": None,
            }
        },
        "total_cost_usd": None,
        "session_history": history,
    }


def run_openai_workspace_agent(
    *,
    prompt: str,
    model: str,
    reasoning_effort: str,
    workspace: Path,
    role_root: Path,
    turn: int,
    session_id: str,
    timeout_seconds: int,
    max_output_tokens: int,
    response_path: Path,
    log_path: Path,
    environment: Mapping[str, str] | None = None,
    client_factory: Callable[..., Any] = OpenAI,
) -> tuple[int, dict[str, Any]]:
    """Run one Controller invocation and atomically persist its complete response."""
    started = time.monotonic()
    deadline = started + timeout_seconds
    history = _latest_history(role_root, turn, session_id)
    history.append({"role": "user", "content": prompt})
    totals = {
        key: 0
        for key in (
            "input_tokens",
            "cache_read_input_tokens",
            "output_tokens",
            "thinking_tokens",
        )
    }
    response_ids: list[str] = []
    api_calls: list[dict[str, Any]] = []
    configured = os.environ if environment is None else environment
    api_key = configured.get("ASPIRE_OPENAI_API_KEY") or configured.get("OPENAI_API_KEY")
    base_url = configured.get("ASPIRE_OPENAI_BASE_URL") or configured.get("OPENAI_BASE_URL")
    context_manager = None

    def finish(result: str, *, error: bool, reason: str) -> tuple[int, dict[str, Any]]:
        payload = _agent_payload(
            model=model,
            session_id=session_id,
            history=history,
            response_ids=response_ids,
            api_calls=api_calls,
            totals=totals,
            started=started,
            result=result,
            is_error=error,
            terminal_reason=reason,
        )
        if context_manager is not None:
            payload["context_compactions"] = context_manager.events
            payload["context_compaction_calls"] = context_manager.summary_calls
        _atomic_json(response_path, payload)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as stream:
            stream.write(f"\n[{time.time()}] GPT agent {reason}: {result}\n")
        return (1 if error else 0), payload

    if not api_key or not base_url:
        return finish(
            "OPENAI_API_KEY and OPENAI_BASE_URL are required",
            error=True,
            reason="configuration_error",
        )
    try:
        client = client_factory(api_key=api_key, base_url=base_url, timeout=timeout_seconds, max_retries=0)
        if model.casefold().startswith("qwen") and configured.get("QWEN_CONTEXT_COUNTER_URL"):
            context_manager = ResponsesContextManager(
                counter_url=configured["QWEN_CONTEXT_COUNTER_URL"], base_url=base_url,
                model=model, instructions=SYSTEM_INSTRUCTIONS, tools=WORKSPACE_TOOLS,
                client=client, archive_root=role_root / "context-archives",
                session_id=session_id, deadline=deadline, effort=reasoning_effort)
        for _ in range(MAX_TOOL_ROUNDS):
            remaining_seconds = deadline - time.monotonic()
            remaining_tokens = max_output_tokens - totals["output_tokens"]
            if remaining_seconds <= 0:
                return finish("Agent invocation timed out", error=True, reason="timeout")
            if remaining_tokens <= 0:
                return finish("Agent output token budget exhausted", error=True, reason="budget_exceeded")
            request_started_at = time.time()
            request_started = time.monotonic()
            try:
                request_kwargs: dict[str, Any] = {
                    "model": model,
                    "instructions": SYSTEM_INSTRUCTIONS,
                    "input": history,
                    "tools": WORKSPACE_TOOLS,
                    "parallel_tool_calls": False,
                    "reasoning": {"effort": reasoning_effort},
                    "max_output_tokens": remaining_tokens,
                    "store": False,
                    "timeout": max(1.0, remaining_seconds),
                }
                # Use the same thinking policy as the CAP-X model endpoint.
                # The server's native parser separates reasoning from tools.
                if model.casefold().startswith("qwen"):
                    request_kwargs["extra_body"] = {
                        "chat_template_kwargs": {"enable_thinking": True}
                    }
                    per_request_limit = int(configured.get("QWEN_MAX_TOKENS", "20480"))
                    if per_request_limit < 1:
                        raise ValueError("QWEN_MAX_TOKENS must be positive")
                    request_kwargs["max_output_tokens"] = min(remaining_tokens, per_request_limit)
                    request_kwargs["timeout"] = min(200, max(1.0, remaining_seconds))
                    if context_manager is not None:
                        history = context_manager.admit(history, request_kwargs["max_output_tokens"])
                        request_kwargs["input"] = history
                        remaining_seconds = deadline - time.monotonic()
                        if remaining_seconds <= 0:
                            raise TimeoutError("Agent deadline reached during context admission")
                        request_kwargs["timeout"] = min(200, remaining_seconds)
                response = client.responses.create(
                    **request_kwargs
                )
            except Exception as exc:
                api_calls.append(
                    {
                        "schema_version": 1,
                        "round": len(api_calls) + 1,
                        "started_at": request_started_at,
                        "finished_at": time.time(),
                        "duration_ms": round(
                            (time.monotonic() - request_started) * 1000
                        ),
                        "model": model,
                        "reasoning_effort": reasoning_effort,
                        "max_output_tokens": request_kwargs["max_output_tokens"],
                        "status": "error",
                        "error_type": type(exc).__name__,
                        "error": str(exc),
                    }
                )
                raise
            response_ids.append(str(response.id))
            current = _usage_dict(response)
            structured_calls = [
                item
                for item in [_dump(raw) for raw in response.output]
                if item.get("type") == "function_call"
            ]
            textual_calls = (
                []
                if structured_calls
                else _textual_function_calls(
                    str(getattr(response, "output_text", "") or ""),
                    str(response.id),
                )
            )
            calls = structured_calls or textual_calls
            api_calls.append(
                {
                    "schema_version": 1,
                    "round": len(api_calls) + 1,
                    "started_at": request_started_at,
                    "finished_at": time.time(),
                    "duration_ms": round(
                        (time.monotonic() - request_started) * 1000
                    ),
                    "model": model,
                    "reasoning_effort": reasoning_effort,
                    "response_id": str(response.id),
                    "status": str(getattr(response, "status", None) or "unknown"),
                    "max_output_tokens": request_kwargs["max_output_tokens"],
                    "usage": current,
                    "output_item_types": [
                        str(getattr(item, "type", "unknown"))
                        for item in response.output
                    ],
                    "function_calls": [
                        {
                            "name": str(call["name"]),
                            "call_id": str(call["call_id"]),
                            "arguments_bytes": len(
                                str(call["arguments"]).encode("utf-8")
                            ),
                        }
                        for call in calls
                    ],
                }
            )
            for key, value in current.items():
                totals[key] += value
            output_items = [_dump(item) for item in response.output]
            # Do not retain duplicated XML when it has been normalized into a
            # function call. The normalized call and output are sufficient
            # context for the next Responses turn.
            history.extend(textual_calls if textual_calls else output_items)
            if totals["output_tokens"] > max_output_tokens:
                return finish("Agent exceeded output token budget", error=True, reason="budget_exceeded")
            if not calls:
                if getattr(response, "status", None) not in {None, "completed"}:
                    return finish(
                        f"Responses API ended with status {response.status}",
                        error=True,
                        reason="incomplete_response",
                    )
                text = _strip_textual_thinking(
                    str(
                        getattr(response, "output_text", "")
                        or "Agent completed requested workspace edits."
                    )
                )
                return finish(text, error=False, reason="completed")
            for call in calls:
                tool_output = execute_workspace_tool(
                    workspace, str(call["name"]), str(call["arguments"])
                )
                history.append(
                    {
                        "type": "function_call_output",
                        "call_id": str(call["call_id"]),
                        "output": tool_output,
                    }
                )
        return finish("Agent exceeded workspace tool round limit", error=True, reason="tool_round_limit")
    except Exception as exc:
        return finish(f"{type(exc).__name__}: {exc}", error=True, reason="api_error")


def probe_openai_responses(
    *,
    model: str,
    reasoning_effort: str,
    timeout_seconds: int = 120,
    environment: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    configured = os.environ if environment is None else environment
    api_key = configured.get("ASPIRE_OPENAI_API_KEY") or configured.get("OPENAI_API_KEY")
    base_url = configured.get("ASPIRE_OPENAI_BASE_URL") or configured.get("OPENAI_BASE_URL")
    if not api_key or not base_url:
        return {
            "status": "failed",
            "requested_model": model,
            "error": "OPENAI_API_KEY and OPENAI_BASE_URL are required",
        }
    try:
        client = OpenAI(api_key=api_key, base_url=base_url, timeout=timeout_seconds, max_retries=0)
        request_kwargs: dict[str, Any] = {
            "model": model,
            "input": "Reply with exactly READY.",
            "reasoning": {"effort": reasoning_effort},
            "max_output_tokens": 256,
            "store": False,
        }
        if model.casefold().startswith("qwen"):
            request_kwargs["extra_body"] = {
                "chat_template_kwargs": {"enable_thinking": True}
            }
        response = client.responses.create(
            **request_kwargs
        )
        usage = _usage_dict(response)
        response_status = str(response.status)
        if response_status != "completed":
            return {
                "status": "failed",
                "requested_model": model,
                "resolved_model": str(response.model),
                "response_status": response_status,
                "usage": usage,
                "error": f"Responses API ended with status {response_status}",
            }
        return {
            "status": "passed",
            "requested_model": model,
            "resolved_model": str(response.model),
            "response_status": response_status,
            "usage": usage,
        }
    except Exception as exc:
        return {
            "status": "failed",
            "requested_model": model,
            "error": f"{type(exc).__name__}: {exc}",
        }


__all__ = [
    "ASPIRE_AGENT_MODEL",
    "WORKSPACE_TOOLS",
    "execute_workspace_tool",
    "probe_openai_responses",
    "run_openai_workspace_agent",
]
