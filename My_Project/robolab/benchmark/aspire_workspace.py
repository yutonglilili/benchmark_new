"""Build filesystem-confined workspaces for ASPIRE reasoning agents."""

from __future__ import annotations

from hashlib import sha256
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
from typing import Any

from robolab.agent_tools import (
    create_default_registry,
    read_literal_agent_tools,
    read_literal_task_instruction,
)


def _write_json(path: Path, value: Any) -> None:
    _write_text_if_changed(path, json.dumps(value, indent=2, sort_keys=True) + "\n")


def _write_text_if_changed(path: Path, content: str) -> None:
    if path.is_file():
        try:
            if path.read_text(encoding="utf-8") == content:
                return
        except UnicodeDecodeError:
            pass
    temporary = path.with_name(path.name + ".new")
    temporary.write_text(content, encoding="utf-8")
    os.replace(temporary, path)


def _copy_public_file(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".new")
    temporary.unlink(missing_ok=True)
    if not source.stat().st_mode & 0o222:
        # Recorder media is sealed before publication and replaced on update.
        # Share that version; mutable native logs still need an independent copy.
        os.link(source, temporary)
    else:
        shutil.copy2(source, temporary)
    temporary.replace(destination)


def _same_file_contents(left: Path, right: Path) -> bool:
    # Metadata alone is not an identity: same-size writes can share a filesystem
    # timestamp. Compare bytes without filecmp's mtime-based result cache.
    if left.stat().st_size != right.stat().st_size:
        return False
    with left.open('rb') as a, right.open('rb') as b:
        while chunk := a.read(1024 * 1024):
            if chunk != b.read(len(chunk)):
                return False
        return not b.read(1)


def _public_files(value, native_root: Path, workspace: Path):
    """Exact files returned by public APIs; never derive access from printed text."""
    if isinstance(value, dict):
        record = value.get('public_file')
        if isinstance(record, dict) and record.get('source_path'):
            path = native_root / record['source_path']
            from robolab.benchmark.readonly_evidence import task_host_path
            if (task_host_path(workspace, path) if workspace is not None else path).is_file():
                yield path
        for child in value.values():
            yield from _public_files(child, native_root, workspace)
    elif isinstance(value, list):
        for child in value:
            yield from _public_files(child, native_root, workspace)


def _public_file_snapshots(value, native_root: Path):
    """Exact public API artifacts and their sealed recorded versions.

    Do not copy arbitrary paths printed in logs. A source alias must stay in
    this native run and point to an already published agent_evidence snapshot.
    """
    if isinstance(value, dict):
        record = value.get('public_file')
        if isinstance(record, dict) and record.get('source_path') and record.get('path'):
            original = Path(record['source_path'])
            archived = Path(record['path'])
            if not original.is_absolute() and '..' not in original.parts and not archived.is_absolute() and '..' not in archived.parts:
                snapshot_root = (native_root / 'agent_evidence').resolve()
                snapshot = snapshot_root / archived
                if snapshot.is_file() and not snapshot.is_symlink() and snapshot.resolve().is_relative_to(snapshot_root):
                    yield native_root / original, snapshot
        for child in value.values():
            yield from _public_file_snapshots(child, native_root)
    elif isinstance(value, list):
        for child in value:
            yield from _public_file_snapshots(child, native_root)


def _evidence_file(root: Path, record: Any) -> Path | None:
    if not isinstance(record, dict):
        return None
    reference = record.get("manifest") or record.get("reference") or record.get("path")
    if not isinstance(reference, str):
        return None
    candidate = (root / reference).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


def _publish_stage0_entrypoint(destination: Path, root: Path) -> bool:
    """Expose deterministic three-camera scene images at fixed ASPIRE paths."""
    index = root / "evidence-index.jsonl"
    trace = [json.loads(line) for line in index.read_text().splitlines() if line.strip()] if index.exists() else []
    if not trace:
        return False
    first_path = _evidence_file(root, trace[0])
    if first_path is None:
        return False
    first = json.loads(first_path.read_text())
    observation = _evidence_file(root, first.get("observation_before"))
    names = ("head_camera", "left_wrist_camera", "right_wrist_camera")
    sources = {}
    calibration = {}
    if observation is not None:
        for camera in names:
            image = observation.parent / camera / "rgb.png"
            if image.is_file():
                sources[camera] = image
    else:
        # Use the exact public result for each initial view. Older scene programs
        # requested only the head and saved wrist keyframes separately.
        for entry in trace:
            path = _evidence_file(root, entry)
            if path is None:
                break
            manifest = first if path == first_path else json.loads(path.read_text())
            if manifest.get("public_name") != "get_env_observation":
                break
            camera = manifest["arguments"].get("camera", "head_camera")
            result = manifest.get("result")
            if not result or camera in sources or camera not in names:
                continue
            image = _evidence_file(root, result[0].get("public_file"))
            if image is None:
                continue
            sources[camera] = image
            if len(result) == 4:
                import numpy as np
                calibration[camera] = {}
                for key, item in zip(("K", "T_base_camera"), result[2:], strict=True):
                    array = _evidence_file(root, item["array"])
                    if array is None:
                        raise ValueError(f"Missing {camera} calibration matrix {key}")
                    calibration[camera][key] = np.load(array, allow_pickle=False).tolist()
            if len(sources) == len(names):
                break
    for camera in ("left_wrist_camera", "right_wrist_camera"):
        images = sorted(destination.glob(f"**/keyframes/final_obs_{camera}.jpg"))
        if images and camera not in sources:
            sources[camera] = images[-1]
    if not sources:
        return False
    stage0 = destination / "stage0"
    stage0.mkdir(parents=True, exist_ok=True)
    copied = {}
    for camera, source in sources.items():
        target = stage0 / ("scene_snapshot_" + camera.removesuffix("_camera") + source.suffix)
        _copy_public_file(source, target)
        copied[camera] = target.relative_to(destination).as_posix()
    _write_json(
        stage0 / "stage0-summary.json",
        {
            "schema_version": 1,
            "task_instruction": "inputs/task.md",
            "source_evidence_index": (root / "evidence-index.jsonl")
            .relative_to(destination).as_posix(),
            "cameras": copied,
            "calibration": calibration,
        },
    )
    return bool(copied)


def publish_development_evidence(source: Path, destination: Path, *, include_media: bool = True,
                                 scene_snapshot: bool = False, diagnostic: bool = False) -> int:
    """Publish public evidence, sharing sealed files and copying mutable ones."""
    source = source.resolve(strict=True)
    destination = destination.absolute()
    if destination == source or source in destination.parents:
        raise ValueError("evidence destination must be outside its source")
    destination.mkdir(parents=True, exist_ok=True)
    destination.chmod(0o755)
    touched = {destination}
    public_files = []
    public_aliases = {}
    workspace = next((p for p in destination.parents if (p / "inputs").is_dir() and (p / "outputs").is_dir()), None)
    published = set()
    count = 0
    def public_path(item):
        relative = item.relative_to(source)
        if not diagnostic:
            return relative
        # Native trial directory names contain reward and task completion.
        return Path(*(part.split('_sandboxrc_', 1)[0] if part.startswith('trial_') else part
                      for part in relative.parts))

    def artifacts():
        for directory, children, files in os.walk(source):
            children.sort()
            children[:] = [name for name in children if name not in {'program_workspace', 'operator_videos'}]
            for name in sorted(files):
                yield Path(directory) / name
    for item in artifacts():
        if not item.is_file() or item.is_symlink():
            continue
        if diagnostic and item.name == 'summary.txt':
            continue
        relative = public_path(item)
        public_observation = "agent_evidence" in relative.parts
        public_keyframe = "keyframes" in relative.parts and item.suffix.lower() in {".png", ".jpg", ".jpeg", ".npy", ".npz"}
        # Native Lift2 rgb/unsuffixed movies are the shoulder camera. Only the
        # native head/wrist stream names are public; API-created public movies
        # are already archived through agent_evidence operation manifests.
        public_video = (include_media and item.suffix.lower() == '.mp4'
            and item.name.startswith('video_')
            and item.stem.endswith(('_ego', '_left_wrist', '_right_wrist', '_wrist'))
            and not item.stem.endswith('_external_ego'))
        if not (public_observation or public_keyframe or public_video) and item.name not in {"trace.json", "summary.txt", "stdout.txt", "stderr.txt", "code.py"}:
            continue
        # Public Tool evidence and trace-logger keyframes contain observable images. Operator videos,
        # simulator state, predicate/debug files and controller histories stay private.
        if item.suffix.lower() in {".png", ".jpg", ".jpeg", ".npy", ".npz"}:
            if not public_observation and (not public_keyframe or not include_media):
                continue
        target = destination / relative
        published.add(target)
        for directory in reversed((target.parent, *target.parent.parents)):
            if directory not in touched and (directory == destination or destination in directory.parents):
                directory.mkdir(exist_ok=True)
                directory.chmod(0o755)
                touched.add(directory)
        if public_observation and item.name == 'manifest.json' and item.parent.parent.name == 'operations':
            manifest = json.loads(item.read_text())
            public_files.extend(_public_files(manifest, item.parents[3], workspace))
            # Preserve the intuitive evidence-relative name of an exact public
            # API return, using the recorded bytes rather than a mutable file.
            stamp = manifest.get('started_at', 0)
            if isinstance(stamp, str):
                try:
                    stamp = datetime.fromisoformat(stamp.replace('Z', '+00:00')).timestamp()
                except ValueError:
                    stamp = 0
            priority = (stamp if isinstance(stamp, (int, float)) else 0, str(item))
            for original, snapshot in _public_file_snapshots(manifest, item.parents[3]):
                relative_alias = public_path(original)
                previous = public_aliases.get(relative_alias)
                if previous is None or priority > previous[0]:
                    public_aliases[relative_alias] = (priority, snapshot)
        if target.is_file() and _same_file_contents(item, target):
            count += 1
            continue
        _copy_public_file(item, target)
        target.chmod(target.stat().st_mode & 0o555)
        count += 1
    for relative, (_priority, snapshot) in public_aliases.items():
        target = destination / relative
        if not snapshot.is_relative_to(source) or destination / public_path(snapshot) not in published:
            # A typed record must not bypass the publisher's existing private
            # directory exclusions (e.g. operator videos or program snapshots).
            continue
        if target in published:
            continue
        published.add(target)
        for directory in reversed((target.parent, *target.parent.parents)):
            if directory not in touched and (directory == destination or destination in directory.parents):
                directory.mkdir(exist_ok=True)
                directory.chmod(0o755)
                touched.add(directory)
        if not target.is_file() or not _same_file_contents(snapshot, target):
            _copy_public_file(snapshot, target)
            target.chmod(target.stat().st_mode & 0o555)
        count += 1
    if workspace is not None and public_files:
        from robolab.benchmark.readonly_evidence import register_public_files
        register_public_files(workspace, public_files, task_tmp_paths=True)
    for old in destination.rglob("*"):
        if old.is_file() and old not in published:
            old.parent.chmod(0o755)
            touched.add(old.parent)
            old.unlink()
    if scene_snapshot:
        # Scene collection is one candidate/seed. Attempt directories are ordered;
        # the final attempt is the scene result, not an older interrupted capture.
        roots = sorted(path for path in destination.rglob("agent_evidence") if path.is_dir())
        if roots:
            _publish_stage0_entrypoint(destination, roots[-1])
    for directory in touched:
        directory.chmod(0o555)
    return count


def bind_skill_version(workspace: Path, library: Path) -> dict:
    """Bind a committed library, never the Coordinator's mutable working tree."""
    from robolab.benchmark.readonly_evidence import register_reference
    library = library.resolve(strict=True)
    destination = workspace / 'inputs/skills'
    temporary = destination.with_name('skills.new')
    temporary.unlink(missing_ok=True)
    temporary.symlink_to(library, target_is_directory=True)
    temporary.replace(destination)
    register_reference(destination, library)
    path = workspace / 'inputs/workspace-manifest.json'
    manifest = json.loads(path.read_text())
    manifest['skill_version'] = library.name
    manifest['skill_files_sha256'] = {str(p.relative_to(library)): sha256(p.read_bytes()).hexdigest()
                                    for p in sorted(library.rglob('*')) if p.is_file()}
    _write_json(path, manifest)
    return manifest


def prepare_task_agent_workspace(*, task_file: Path, skill_library: Path,
                                 workspace: Path, instruction_type: str = "default", reference_revision: str | None = None) -> dict[str, Any]:
    """Refresh controller references on source changes, preserving task artifacts."""
    import inspect
    inputs = workspace / "inputs"
    selected = read_literal_agent_tools(task_file)
    registry = create_default_registry()
    tool_schema_sha256 = registry.schema_hash(selected)
    manifest_path = inputs / 'workspace-manifest.json'
    if manifest_path.is_file():
        previous = json.loads(manifest_path.read_text())
        if (previous.get('reference_revision') == reference_revision
                and previous.get('tool_schema_sha256') == tool_schema_sha256):
            return previous
        # Refresh only controller-owned reference documents between invocations.
        # Evaluated policies and their immutable execution snapshots stay intact.
        inputs.chmod(0o755)
        for name in ('research', 'public-source'):
            directory = inputs / name
            if directory.is_dir():
                directory.chmod(0o755)
                for path in directory.rglob('*'):
                    if path.is_dir(): path.chmod(0o755)
        for name in ('task.md', 'api-reference.md', 'agent-rules.md', 'analyze_evosearch_traces.py'):
            path = inputs / name
            if path.exists(): path.chmod(0o644)
    def static_files():
        return {p.relative_to(inputs).as_posix(): p.read_bytes()
                for name in ('task.md', 'api-reference.md', 'agent-rules.md', 'analyze_evosearch_traces.py', 'research', 'public-source')
                for p in ((inputs / name).rglob('*') if (inputs / name).is_dir() else [inputs / name])
                if p.is_file()}
    inputs.mkdir(parents=True, exist_ok=True)
    (workspace / "outputs").mkdir(exist_ok=True)
    (workspace / "evidence").mkdir(exist_ok=True)
    definitions = [registry.definition(tool_id) for tool_id in selected]
    instruction = read_literal_task_instruction(task_file, instruction_type)
    from robolab.benchmark.readonly_evidence import register_reference
    skill_binding = inputs / "skills"
    if skill_binding.is_symlink():
        # A source refresh is not a new ASPIRE stage.  Keep the immutable skill
        # snapshot already bound to this Actor until refresh_inputs() starts an
        # actual turn and bind_skill_version() replaces the link and manifest
        # together.  Pointing the manifest at a newer publication while leaving
        # the link unchanged makes the workspace internally inconsistent and
        # prevents an interrupted turn from resuming.
        bound_skills = skill_binding.resolve(strict=True)
    else:
        bound_skills = skill_library.resolve(strict=True)
        skill_binding.symlink_to(bound_skills, target_is_directory=True)
    register_reference(skill_binding, bound_skills)
    (inputs / "task.md").write_text("# Task\n\n" + instruction + "\n")
    project = Path(__file__).resolve().parents[2]
    guides = project / "policies/ASPIRE/aspire/sim/.claude/lift2"
    rules = (guides / "agent-rules.md").read_text()
    (inputs / "agent-rules.md").write_text(rules)
    from robolab.agent_tools.contracts import load_public_contract, coordinate_guidance
    contract = load_public_contract()
    from robolab.agent_tools.adapters.python_functions import PUBLIC_API_EVIDENCE_GUIDANCE
    api = ["# Available Lift2 APIs", "These functions are injected as globals into controller-executed robot policy code, "
           "not automatically into Bash scratch scripts. Only the robot functions listed here are available; "
           "the current stage defines whether a separate replay interface is permitted.",
           PUBLIC_API_EVIDENCE_GUIDANCE,
           coordinate_guidance(contract, [d.spec.public_name for d in definitions]),
           "Robot-self collision checking is not full-scene obstacle avoidance. "
           "Read the relevant API below; source references are available when implementation details are needed."]
    for definition in definitions:
        spec = definition.spec
        api.append("## " + spec.public_name + "\n\n```python\n" + spec.public_name + spec.python_signature + "\n```\n\n" + spec.summary)
        details = []
        for key, value in contract['tools'][spec.public_name].items():
            if key in {"signature", "coordinate_definition", "returns", "return_geometry", "behavior", "action", "sequence"}:
                continue  # Already covered by the signature, structured description and coordinate guide.
            rendered = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
            details.append(f"- **{key.replace('_', ' ')}** {rendered}")
        if details:
            api.append("### Additional constraints and fields\n\n" + "\n".join(details))
        implementation = definition.implementation
        source = Path(inspect.getsourcefile(implementation)).relative_to(project)
        line = inspect.getsourcelines(implementation)[1]
        api.append(f"**Source** `inputs/public-source/{source.as_posix()}`, line {line}.")
    (inputs / "api-reference.md").write_text("\n\n".join(api) + "\n")
    shutil.copyfile(project / 'policies/ASPIRE/aspire/sim/scripts/libero/analyze_evosearch_traces.py',
                    inputs / 'analyze_evosearch_traces.py')
    # These directories contain only controller-owned static references. Rebuild
    # them so removed/renamed source files cannot survive beside their replacements.
    research = inputs / "research"
    if research.exists():
        shutil.rmtree(research)
    research.mkdir()
    for path in (guides / "evosearch/skills").glob("*.md"):
        if path.name not in {"README.md", "evosearch-iteration.md", "development-replay.md"}:
            shutil.copyfile(path, inputs / "research" / path.name)
    # Copy only modules implementing this task's public tools, including their
    # local helpers. No repository mount or private runtime/asset access.
    public = inputs / "public-source"
    if public.exists():
        shutil.rmtree(public)
    public.mkdir()
    selected_sources = {Path(inspect.getsourcefile(item.implementation)).relative_to(project) for item in definitions}
    for relative in selected_sources:
        destination = public / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(project / relative, destination)
    # Forwarding entry points alone do not expose API semantics. These explicit
    # static implementations contain no task instance, evaluator or scene state.
    reference_sources = (
        'robolab/core/capabilities/lift2.py',
        'robolab/core/motion/frames.py',
        'robolab/core/motion/lift2_model.py',
        'robolab/core/navigation/constants.py',
        'robolab/core/navigation/agent_tool/footprint.py',
        'robolab/core/navigation/agent_tool/occupancy_grid.py',
        'robolab/core/navigation/agent_tool/room_graph.py',
        'robolab/core/utils/camera_arrays.py',
    )
    for relative in reference_sources:
        destination = public / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(project / relative, destination)
    (public / 'README.md').write_text(
        '# Public implementation reference\n\n'
        'robolab/agent_tools/tools contains the selected task API modules and their local helpers. The explicitly copied '
        'robolab/core/capabilities/lift2.py implements their underlying behavior; '
        'motion/frames.py documents coordinate conversions, motion/lift2_model.py '
        'contains the robot self model, and navigation/constants.py contains static offsets. '
        'Read the relevant functions when API details matter; these files are reference, '
        'not additional callable robot APIs. Private runtime, task predicates and scene '
        'assets are not provided. Use get_room_context/get_room_navigation_route for the '
        'available named destinations, world poses and route maps; do not open the '
        'implementation\'s private room configuration or URDF. Use solve_ik and the '
        'public pose APIs for robot kinematics rather than importing these reference copies.\n')
    current_inputs = static_files()
    manifest = {"reference_revision": reference_revision, "tool_schema_sha256": tool_schema_sha256,
                "selected_tool_ids": list(selected), "task_instruction_sha256": sha256(instruction.encode()).hexdigest(),
                "static_files_sha256": {name: sha256(content).hexdigest() for name, content in current_inputs.items()}}

    _write_json(inputs / "workspace-manifest.json", manifest)
    return manifest
