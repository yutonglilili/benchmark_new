"""Build filesystem-confined workspaces for ASPIRE reasoning agents."""

from __future__ import annotations

from hashlib import sha256
import json
import filecmp
import os
from pathlib import Path
import re
import shutil
import tempfile
from typing import Any

from PIL import Image

from robolab.agent_tools import (
    create_default_registry,
    read_literal_agent_tools,
    read_literal_task_instruction,
    render_tool_spec_docs,
)
from robolab.agent_tools.agent_evidence import (
    seal_interrupted_agent_evidence,
    validate_agent_evidence,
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
    "tool_contract_validation.json",
})
EVIDENCE_TEXT_NAMES = frozenset({
    "stderr.txt",
    "stdout.txt",
    "summaries.txt",
    "summary.txt",
})
SENSITIVE_JSON_KEYS = frozenset({
    "artifacts",
    "generated_config",
    "preflight_report",
    "scene_usd",
    "seed_file",
    "service_config",
    "task_config",
    "task_file",
    "task_success_terminated",
    "task_success",
    "success_predicate",
    "success_predicates",
    "reward",
    "prim_path",
    "prim_paths",
    "debug_enabled",
    "raw_artifact",
    "overlay_artifact",
    "artifact",
    "artifacts",
    "artifact_error",
    "debug_artifacts",
    "debug_head_camera_video",
    "navigation_debug_artifacts",
    "execution_trace_debug_image",
    "sensor_name",
    "contact_object_names",
    "bilateral_contact_indices",
    "bilateral_contact_objects",
    "tracked_object_in_hand",
    "held_object",
    "force_norms_by_finger_and_object",
})
_CONTROLLER_PATH = re.compile(
    r"(?<![A-Za-z0-9_.-])/(?:home|tmp|mnt|workspace)/[^\s\"']+"
)


def _tree_sha256(path: Path) -> str:
    digest = sha256()
    for item in sorted(candidate for candidate in path.rglob("*") if candidate.is_file()):
        digest.update(item.relative_to(path).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(item.read_bytes())
    return digest.hexdigest()


def _write_json(path: Path, value: Any) -> None:
    _write_text_if_changed(path, json.dumps(value, indent=2, sort_keys=True) + "\n")


def _write_text_if_changed(path: Path, content: str) -> None:
    if path.is_file():
        try:
            if path.read_text(encoding="utf-8") == content:
                return
        except UnicodeDecodeError:
            pass
    path.write_text(content, encoding="utf-8")


def _copy_if_changed(
    source: Path, destination: Path, *, deduplicate_existing: bool = False
) -> None:
    if not deduplicate_existing and destination.is_file() and filecmp.cmp(source, destination, shallow=False):
        return
    # Published media may share an immutable inode. Never overwrite it in place.
    cache = next((p / ".media-cache" for p in destination.parents
                  if p.name == "reasoning"), None)
    fd, name = tempfile.mkstemp(prefix=".media-", dir=destination.parent)
    os.close(fd)
    temporary = Path(name)
    try:
        if cache is None:
            shutil.copy2(source, temporary)
        else:
            data = source.read_bytes()
            key = sha256(data).hexdigest()
            blob = cache / key[:2] / key[2:]
            blob.parent.mkdir(parents=True, exist_ok=True)
            if not blob.exists():
                cache_fd, cache_name = tempfile.mkstemp(prefix=".new-", dir=blob.parent)
                staged = Path(cache_name)
                try:
                    with os.fdopen(cache_fd, "wb") as stream:
                        stream.write(data)
                    staged.chmod(0o444)
                    try:
                        os.link(staged, blob)
                    except FileExistsError:
                        pass
                finally:
                    staged.unlink(missing_ok=True)
            temporary.unlink()
            try:
                os.link(blob, temporary)
            except OSError:
                # Filesystems without hardlinks retain the original copy behavior.
                shutil.copy2(blob, temporary)
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


def _make_tree_writable(path: Path) -> None:
    if not path.exists():
        return
    for item in path.rglob("*"):
        # Only directory write permission is needed to remove a tree. Changing
        # file modes would also change other workspaces sharing cached media.
        if item.is_dir():
            item.chmod(0o755)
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
    if isinstance(value, str):
        if value.startswith("/"):
            return "<controller-artifact>"
        return _CONTROLLER_PATH.sub("<controller-path>", value)
    return value


def _sanitize_text(value: str) -> str:
    return _CONTROLLER_PATH.sub("<controller-path>", value)


def _compact_value(value: Any, *, depth: int = 0) -> Any:
    """Keep a diagnostic value readable without duplicating raw evidence."""
    if depth >= 5:
        return "<see operation manifest>"
    if isinstance(value, dict):
        return {
            str(key): _compact_value(item, depth=depth + 1)
            for key, item in value.items()
            if str(key) not in {"robot_state", "state_before", "state_after"}
        }
    if isinstance(value, list):
        compact = [_compact_value(item, depth=depth + 1) for item in value[:16]]
        if len(value) > 16:
            compact.append({"omitted_items": len(value) - 16})
        return compact
    return value


def _observation_manifest(root: Path, record: Any) -> Path | None:
    if not isinstance(record, dict):
        return None
    reference = record.get("manifest") or record.get("reference")
    if not isinstance(reference, str):
        return None
    candidate = (root / reference).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


def _publish_compact_evidence(root: Path) -> dict[str, Any]:
    """Create original-ASPIRE-style trace and bounded diagnostic keyframes."""
    index_path = root / "evidence-index.jsonl"
    records = [
        json.loads(line)
        for line in index_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    trace: list[dict[str, Any]] = []
    manifests: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for index, record in enumerate(records, 1):
        manifest_path = root / str(record["manifest"])
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifests.append((record, manifest))
        trace.append({
            "index": index,
            "operation_id": record.get("operation_id"),
            "tool_id": record.get("tool_id"),
            "tool": manifest.get("public_name"),
            "status": record.get("status"),
            "failure_code": record.get("failure_code"),
            "duration_s": manifest.get("duration_s"),
            "arguments": _compact_value(manifest.get("arguments")),
            "result": _compact_value(manifest.get("result")),
            "capability_events": _compact_value(manifest.get("capability_events", [])),
            "planner": _compact_value(manifest.get("planner")),
            "exception": _compact_value(manifest.get("exception")),
            "observation_before": (
                _observation_manifest(root, manifest.get("observation_before"))
                .relative_to(root).as_posix()
                if _observation_manifest(root, manifest.get("observation_before"))
                else None
            ),
            "observation_after": (
                _observation_manifest(root, manifest.get("observation_after"))
                .relative_to(root).as_posix()
                if _observation_manifest(root, manifest.get("observation_after"))
                else None
            ),
            "manifest": record.get("manifest"),
        })
    _write_json(root / "trace.json", trace)

    # Fixed, bounded visual entry points: initial and final head views plus
    # before/after three-camera views for failed Tool operations.
    selections: list[tuple[str, Path]] = []
    if manifests:
        first_manifest = manifests[0][1]
        last_manifest = manifests[-1][1]
        for label, observation in (
            ("initial", first_manifest.get("observation_before")),
            ("final", last_manifest.get("observation_after")),
        ):
            obs = _observation_manifest(root, observation)
            if obs is not None:
                rgb = obs.parent / "head_camera" / "rgb.png"
                if rgb.is_file():
                    selections.append((f"{label}_head.png", rgb))
    failed = [
        (record, manifest)
        for record, manifest in manifests
        if record.get("status") != "completed" or record.get("failure_code")
    ]
    for record, manifest in failed[:4]:
        operation = str(record.get("operation_id") or "operation")
        for phase, observation in (
            ("before", manifest.get("observation_before")),
            ("after", manifest.get("observation_after")),
        ):
            obs = _observation_manifest(root, observation)
            if obs is None:
                continue
            for camera in ("head_camera", "left_wrist_camera", "right_wrist_camera"):
                rgb = obs.parent / camera / "rgb.png"
                if rgb.is_file():
                    selections.append((f"{operation}_{phase}_{camera}.png", rgb))
    keyframe_dir = root / "keyframes"
    keyframes: list[str] = []
    seen: set[tuple[str, str]] = set()
    for name, source in selections:
        identity = (name, sha256(source.read_bytes()).hexdigest())
        if identity in seen:
            continue
        seen.add(identity)
        keyframe_dir.mkdir(parents=True, exist_ok=True)
        destination = keyframe_dir / name
        _copy_if_changed(source, destination)
        keyframes.append(destination.relative_to(root).as_posix())
    summary = {
        "schema_version": 1,
        "operation_count": len(trace),
        "failed_operation_count": len(failed),
        "total_tool_duration_s": sum(
            float(item.get("duration_s") or 0.0) for item in trace
        ),
        "terminal_operation": trace[-1] if trace else None,
        "trace": "trace.json",
        "keyframes": keyframes,
        "raw_evidence": "operations/ and observations/",
    }
    _write_json(root / "trial-summary.json", summary)
    return summary


def _publish_stage0_entrypoint(destination: Path, root: Path) -> bool:
    """Expose deterministic three-camera scene images at fixed ASPIRE paths."""
    attempt_manifest = next(
        (
            parent / "attempt-manifest.json"
            for parent in root.parents
            if parent != destination and (parent / "attempt-manifest.json").is_file()
        ),
        None,
    )
    if attempt_manifest is None:
        return False
    attempt = json.loads(attempt_manifest.read_text(encoding="utf-8"))
    if attempt.get("purpose") != "stage0-exploration":
        return False
    trace = json.loads((root / "trace.json").read_text(encoding="utf-8"))
    if not trace:
        return False
    observation_rel = trace[0].get("observation_before")
    if not isinstance(observation_rel, str):
        return False
    observation_path = root / observation_rel
    if not observation_path.is_file():
        return False
    stage0 = destination / "stage0"
    stage0.mkdir(parents=True, exist_ok=True)
    copied: dict[str, str] = {}
    for camera, output_name in (
        ("head_camera", "scene_snapshot_head.jpg"),
        ("left_wrist_camera", "scene_snapshot_left_wrist.jpg"),
        ("right_wrist_camera", "scene_snapshot_right_wrist.jpg"),
    ):
        source = observation_path.parent / camera / "rgb.png"
        if not source.is_file():
            continue
        target = stage0 / output_name
        fd, name = tempfile.mkstemp(prefix=".stage0-", dir=stage0)
        os.close(fd)
        staged = Path(name)
        try:
            with Image.open(source) as image:
                image.convert("RGB").save(staged, format="JPEG", quality=92)
            _copy_if_changed(staged, target)
        finally:
            staged.unlink(missing_ok=True)
        copied[camera] = target.relative_to(destination).as_posix()
    _write_json(
        stage0 / "stage0-summary.json",
        {
            "schema_version": 1,
            "task_instruction": "inputs/task.md",
            "source_trial_summary": (root / "trial-summary.json")
            .relative_to(destination).as_posix(),
            "cameras": copied,
        },
    )
    return bool(copied)


def publish_development_evidence(
    source: Path,
    destination: Path,
    *,
    include_media: bool = True,
) -> int:
    """Copy agent-visible development evidence, sanitizing controller paths.

    Only the mode-invariant ``agent_evidence`` tree supplies visual/binary
    inputs to reasoning agents. ``include_media`` is retained for API
    compatibility and intentionally cannot publish operator videos or legacy
    mode-dependent keyframes.
    """
    source = source.expanduser().resolve()
    destination = destination.expanduser().resolve()
    if not source.is_dir():
        raise FileNotFoundError(source)
    if source == destination or source in destination.parents:
        raise ValueError("evidence destination must not be inside its source")
    destination.mkdir(parents=True, exist_ok=True)
    copied = 0
    # In-flight and infrastructure-abandoned attempts are not scored trials.
    # A queued worker may still finish after its controller stops; never seal
    # or publish that mutable tree as evidence for the next Agent turn.
    excluded_attempts = set()
    for manifest in source.rglob("attempt-manifest.json"):
        try:
            record = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if record.get("status") in {"running", "interrupted", "abandoned", "infrastructure_failed"}:
            excluded_attempts.add(manifest.parent)
    def excluded(path):
        return any(parent in excluded_attempts for parent in (path, *path.parents))
    for attempt in excluded_attempts:
        stale = destination / attempt.relative_to(source)
        if stale.is_dir():
            # Only remove the published copy. Native forensic records remain.
            for directory in [stale, *(x for x in stale.rglob("*") if x.is_dir())]:
                directory.chmod(0o755)
            shutil.rmtree(stale)
    agent_evidence_roots = sorted(
        path for path in source.rglob("agent_evidence") if path.is_dir() and not excluded(path)
    )
    for evidence_root in agent_evidence_roots:
        seal_interrupted_agent_evidence(evidence_root)
        issues = validate_agent_evidence(evidence_root)
        if issues:
            preview = "; ".join(issues[:8])
            raise RuntimeError(
                f"incomplete Agent evidence at {evidence_root}: {preview}"
            )

    for item in sorted(candidate for candidate in source.rglob("*")
                       if candidate.is_file() and not excluded(candidate)):
        relative = item.relative_to(source)
        is_agent_evidence = "agent_evidence" in relative.parts
        if (
            item.name in EVIDENCE_JSON_NAMES
            or (is_agent_evidence and item.suffix.lower() in {".json", ".jsonl"})
        ):
            try:
                if item.suffix.lower() == ".jsonl":
                    values = [
                        _sanitize_json(json.loads(line))
                        for line in item.read_text(encoding="utf-8").splitlines()
                        if line.strip()
                    ]
                    target = destination / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    _write_text_if_changed(
                        target,
                        "".join(json.dumps(value, sort_keys=True) + "\n" for value in values),
                    )
                    copied += 1
                    continue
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
            _write_text_if_changed(
                target,
                _sanitize_text(text.replace(str(source), "<controller-artifact>")),
            )
        elif is_agent_evidence and item.suffix.lower() in {
            ".jpeg", ".jpg", ".png", ".npy", ".npz"
        }:
            # Agent Evidence is protocol data, not optional operator media.
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            _copy_if_changed(item, target)
        else:
            continue
        copied += 1
    for evidence_root in sorted(
        path for path in destination.rglob("agent_evidence") if path.is_dir()
    ):
        issues = validate_agent_evidence(evidence_root)
        if issues:
            preview = "; ".join(issues[:8])
            raise RuntimeError(
                f"published Agent evidence failed integrity validation at "
                f"{evidence_root}: {preview}"
            )
        _publish_compact_evidence(evidence_root)
    published_agent_roots = sorted(
        path for path in destination.rglob("agent_evidence") if path.is_dir()
    )
    for evidence_root in published_agent_roots:
        if _publish_stage0_entrypoint(destination, evidence_root):
            copied += 4
            break
    if published_agent_roots:
        catalog = {
            "schema_version": 1,
            "contract": (
                "Mode-invariant development evidence. Each operation manifest "
                "contains public inputs/results, robot state, synchronized head/left-"
                "wrist/right-wrist RGB-D observations, semantic during phases, and "
                "hashed public Tool-result images when a Tool returns one."
            ),
            "roots": [
                {
                    "path": root.relative_to(destination).as_posix(),
                    "operation_count": len(
                        (root / "evidence-index.jsonl")
                        .read_text(encoding="utf-8")
                        .splitlines()
                    ),
                    "trial_summary": (
                        root / "trial-summary.json"
                    ).relative_to(destination).as_posix(),
                    "trace": (root / "trace.json").relative_to(destination).as_posix(),
                    "keyframes": (root / "keyframes").relative_to(destination).as_posix(),
                }
                for root in published_agent_roots
            ],
        }
        catalog_path = destination / "agent-evidence-catalog.json"
        _write_json(catalog_path, catalog)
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
