"""Build filesystem-confined workspaces for ASPIRE reasoning agents."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import shutil
from typing import Any

from robolab.agent_tools import (
    create_default_registry,
    read_literal_agent_tools,
    read_literal_task_instruction,
    render_tool_spec_docs,
)


EVIDENCE_JSON_NAMES = frozenset({
    # The selected Tool API is already exposed as inputs/tool-spec.json and
    # inputs/api-reference.md.  The native run's agent_tool_manifest contains
    # the same contract plus controller paths, so publishing it would only
    # duplicate tens of KB in every semantic-agent context.
    "attempt-manifest.json",
    "benchmark_results.json",
    "candidate-manifest.json",
    "candidate_result.json",
    "evosearch-selection.json",
    "evaluation_profile.json",
    "instance_map.json",
    "iteration-manifest.json",
    "iter_summary.json",
    "result.json",
    "replay-manifest.json",
    "replay-summary.json",
    "terminal_status.json",
    "trace.json",
    "tool_contract_validation.json",
})
EVIDENCE_TEXT_NAMES = frozenset({
    "stderr.txt",
    "stdout.txt",
    "summaries.txt",
    "summary.txt",
    "tool_trace.jsonl",
})
EVIDENCE_MEDIA_SUFFIXES = frozenset({".jpeg", ".jpg", ".mp4", ".png", ".webm"})
SENSITIVE_JSON_KEYS = frozenset({
    "artifacts",
    "generated_config",
    "preflight_report",
    "scene_usd",
    "seed_file",
    "service_config",
    "task_config",
    "task_file",
})


def _tree_sha256(path: Path) -> str:
    digest = sha256()
    for item in sorted(candidate for candidate in path.rglob("*") if candidate.is_file()):
        digest.update(item.relative_to(path).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(item.read_bytes())
    return digest.hexdigest()


def _write_json(path: Path, value: Any) -> None:
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def _make_tree_writable(path: Path) -> None:
    if not path.exists():
        return
    for item in path.rglob("*"):
        item.chmod(0o755 if item.is_dir() else 0o644)
    path.chmod(0o755)


def _make_tree_read_only(path: Path) -> None:
    for item in path.rglob("*"):
        item.chmod(0o555 if item.is_dir() else 0o444)
    path.chmod(0o555)


def _sanitize_json(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _sanitize_json(item)
            for key, item in value.items()
            if str(key) not in SENSITIVE_JSON_KEYS
        }
    if isinstance(value, list):
        return [_sanitize_json(item) for item in value]
    if isinstance(value, str) and value.startswith("/"):
        return "<controller-artifact>"
    return value


def publish_development_evidence(
    source: Path,
    destination: Path,
    *,
    include_media: bool = True,
) -> int:
    """Copy agent-visible development evidence, sanitizing controller paths.

    Semantic reports consume structured traces and summaries.  Callers can
    omit media for those turns so the CLI does not waste context on binary
    videos and debug frames; native evaluation artifacts remain untouched.
    """
    source = source.expanduser().resolve()
    destination = destination.expanduser().resolve()
    if not source.is_dir():
        raise FileNotFoundError(source)
    if source == destination or source in destination.parents:
        raise ValueError("evidence destination must not be inside its source")
    destination.mkdir(parents=True, exist_ok=True)
    copied = 0
    for item in sorted(candidate for candidate in source.rglob("*") if candidate.is_file()):
        relative = item.relative_to(source)
        if item.name in EVIDENCE_JSON_NAMES or item.parent.name == "tool_trace":
            try:
                value = json.loads(item.read_text(encoding="utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            _write_json(target, _sanitize_json(value))
        elif item.name in EVIDENCE_TEXT_NAMES:
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            text = item.read_text(encoding="utf-8", errors="replace")
            target.write_text(text.replace(str(source), "<controller-artifact>"), encoding="utf-8")
        elif include_media and item.suffix.lower() in EVIDENCE_MEDIA_SUFFIXES:
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)
        else:
            continue
        copied += 1
    # Evidence is controller-authored input.  Keep it immutable while an
    # Agent reasons over it; only the sibling outputs/ tree is writable.
    _make_tree_read_only(destination)
    return copied


def prepare_task_agent_workspace(
    *,
    task_file: Path,
    skill_library: Path,
    workspace: Path,
    instruction_type: str = "default",
) -> dict[str, Any]:
    """Materialize only public, task-scoped inputs in a private directory."""
    task_file = task_file.expanduser().resolve()
    skill_library = skill_library.expanduser().resolve()
    workspace = workspace.expanduser().resolve()
    if not skill_library.is_dir():
        raise FileNotFoundError(skill_library)

    selected = read_literal_agent_tools(task_file)
    registry = create_default_registry()
    specs = tuple(registry.definition(tool_id).spec for tool_id in selected)
    instruction = read_literal_task_instruction(task_file, instruction_type)

    inputs = workspace / "inputs"
    outputs = workspace / "outputs"
    evidence = workspace / "evidence"
    _make_tree_writable(inputs)
    if inputs.exists():
        shutil.rmtree(inputs)
    _make_tree_writable(evidence)
    if evidence.exists():
        shutil.rmtree(evidence)
    inputs.mkdir(parents=True, exist_ok=True)
    outputs.mkdir(exist_ok=True)
    evidence.mkdir(exist_ok=True)
    skills = inputs / "skills"
    shutil.copytree(skill_library, skills)

    (inputs / "task.md").write_text(
        f"# Task\n\n{instruction}\n", encoding="utf-8"
    )
    (inputs / "api-reference.md").write_text(
        "# Allowed Python Tool API\n\n" + render_tool_spec_docs(specs) + "\n",
        encoding="utf-8",
    )
    _write_json(inputs / "tool-spec.json", registry.manifest(selected))
    manifest = {
        "schema_version": 1,
        "instruction_type": instruction_type,
        "task_instruction_sha256": sha256(instruction.encode("utf-8")).hexdigest(),
        "tool_schema_sha256": registry.schema_hash(selected),
        "selected_tool_ids": list(selected),
        "skill_library_sha256": _tree_sha256(skills),
    }
    _write_json(inputs / "workspace-manifest.json", manifest)
    _make_tree_read_only(inputs)
    return manifest


__all__ = ["prepare_task_agent_workspace", "publish_development_evidence"]
