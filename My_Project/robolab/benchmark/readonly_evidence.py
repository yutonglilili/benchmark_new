"""Task filesystem bindings and read-only, controller-published evidence."""
import json
import hashlib
import os
import errno
from pathlib import Path


def bind_task_tmp(workspace: Path, directory: Path) -> None:
    """Bind every role of a task to the same persistent temporary filesystem."""
    directory = directory.resolve()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    manifest = workspace / '.task-tmp.json'
    temporary = manifest.with_suffix('.new')
    temporary.write_text(json.dumps({'directory': str(directory)}))
    temporary.chmod(0o444)
    temporary.replace(manifest)


def task_tmp_root(workspace: Path) -> Path:
    manifest = workspace / '.task-tmp.json'
    if manifest.is_file():
        return Path(json.loads(manifest.read_text())['directory'])
    identity = hashlib.sha256(os.fsencode(workspace.resolve())).hexdigest()[:24]
    from robolab.benchmark.storage import runtime_root
    directory = runtime_root() / 'runtime-storage/task-tmp' / identity
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    return directory


def task_host_path(workspace: Path, path: Path) -> Path:
    """Controller-side address of a path produced inside this task's /tmp."""
    path = Path(os.path.abspath(workspace / path))
    if path.is_relative_to('/tmp') and not path.is_relative_to(workspace.resolve()):
        return task_tmp_root(workspace) / path.relative_to('/tmp')
    return path


def snapshot_path_resolver(workspace: Path, *, additional_references=None):
    """Resolve controller snapshot reads using the Actor's visible filesystem.

    A symlink containing /tmp names the task's private mount, not host /tmp.
    Resolve every link in that namespace before permitting a controller read.
    """
    workspace = workspace.resolve()
    bindings = {**(additional_references or {}),
                Path('/tmp'): task_tmp_root(workspace).resolve(),
                workspace: workspace, **reference_bindings(workspace)}
    host_aliases = {}
    for alias, host in bindings.items():
        host_aliases.setdefault(host, alias)
    ancestors = {parent for root in bindings for parent in root.parents}

    def longest(path, roots):
        root = next((parent for parent in (path, *path.parents) if parent in roots), None)
        if root is None:
            raise PermissionError(f'Snapshot path is outside the task workspace and public references: {path}')
        return root

    def resolve(source: Path) -> Path:
        source = Path(os.path.abspath(source))
        host_root = longest(source, host_aliases)
        visible_root = host_aliases[host_root]
        remaining = list(source.relative_to(host_root).parts)
        visible = visible_root
        links = 0
        while remaining:
            part = remaining.pop(0)
            visible = visible.parent if part == '..' else visible / part
            alias = next((parent for parent in (visible, *visible.parents) if parent in bindings), None)
            if alias is None:
                # Ancestors are traversable but are not readable snapshot roots.
                if visible in ancestors:
                    continue
                raise PermissionError(f'Snapshot path is outside the task workspace and public references: {visible}')
            host = bindings[alias] / visible.relative_to(alias)
            if host.is_symlink():
                links += 1
                if links > 40:
                    raise OSError(errno.ELOOP, 'Too many symbolic links in snapshot path', str(source))
                target = host.readlink()
                if target.is_absolute():
                    visible = next((parent for parent in (target, *target.parents) if parent in bindings), Path('/'))
                    remaining = list(target.relative_to(visible).parts) + remaining
                else:
                    visible = visible.parent
                    remaining = list(target.parts) + remaining
        alias = longest(visible, bindings)
        return bindings[alias] / visible.relative_to(alias)

    return resolve


def validate_program_context(workspace: Path, context: dict) -> dict:
    """Execution metadata cannot grant reads beyond the submitting Actor's files.

    Resolve in the task's visible filesystem, including its private /tmp and
    explicitly published roots, before forwarding paths to a simulator worker.
    A writable code.py.context.json is a path request, not a new permission.
    """
    workspace = workspace.resolve()
    bindings = {Path('/tmp'): task_tmp_root(workspace).resolve(),
                workspace: workspace, **reference_bindings(workspace)}
    resolve = snapshot_path_resolver(workspace)
    validated = {}
    for key in ('working_directory', 'import_directory'):
        visible = Path(os.path.abspath(workspace / context[key]))
        root = next((p for p in (visible, *visible.parents) if p in bindings), None)
        if root is None:
            raise PermissionError(f'Execution context is outside the task workspace and public references: {visible}')
        host = resolve(bindings[root] / visible.relative_to(root))
        if not host.is_dir():
            raise NotADirectoryError(host)
        # Preserve the longest visible alias, especially a published directory
        # beneath host /tmp that is distinct from this task's private /tmp.
        aliases = sorted(bindings.items(), key=lambda item: len(item[1].parts), reverse=True)
        alias, source = next((a, s) for a, s in aliases if host.is_relative_to(s))
        validated[key] = str(alias / host.relative_to(source))
    return validated


def register_reference(destination: Path, source: Path) -> None:
    workspace = next((p for p in destination.parents if (p / 'inputs').is_dir() and (p / 'outputs').is_dir()), None)
    if workspace is None:
        return
    manifest = workspace / '.readonly-evidence.json'
    refs = json.loads(manifest.read_text()) if manifest.exists() else {}
    refs[destination.relative_to(workspace).as_posix()] = str(source.resolve())
    temporary = manifest.with_suffix('.tmp')
    temporary.write_text(json.dumps(refs, sort_keys=True))
    temporary.chmod(0o444)
    os.replace(temporary, manifest)


def permits_read(workspace: Path, relative: Path, resolved: Path) -> bool:
    manifest = workspace / '.readonly-evidence.json'
    if not manifest.is_file():
        return False
    refs = json.loads(manifest.read_text())
    for alias, source in refs.items():
        root = Path(source).resolve()
        alias_path = Path(alias)
        if resolved == root or root in resolved.parents:
            return True
    return False


def reference_bindings(workspace: Path) -> dict[Path, Path]:
    """Visible path -> host source, including files inside the task's /tmp."""
    manifest = workspace / '.readonly-evidence.json'
    if not manifest.is_file():
        return {}
    roots = {}
    for alias, source in json.loads(manifest.read_text()).items():
        relative = Path(alias)
        private_tmp = relative.is_absolute() and relative != Path(source) and task_host_path(workspace, relative) == Path(source)
        if '..' in relative.parts or (relative.is_absolute() and relative != Path(source) and not private_tmp):
            raise ValueError('invalid readonly evidence alias')
        if relative.is_absolute() and not Path(source).exists():
            continue
        root = Path(source).resolve(strict=True)
        if not private_tmp and (workspace / relative).resolve(strict=True) != root:
            raise ValueError('readonly evidence alias changed')
        roots[relative if private_tmp else root] = root
    return roots


def reference_roots(workspace: Path) -> tuple[Path, ...]:
    return tuple(sorted(reference_bindings(workspace)))


def prune_references(workspace: Path) -> None:
    """Drop retired controller aliases after a publication removes an attempt."""
    manifest = workspace / '.readonly-evidence.json'
    if not manifest.is_file():
        return
    original = json.loads(manifest.read_text())
    refs = {alias: source for alias, source in original.items()
            if Path(source).exists() and (Path(alias).is_absolute() or (workspace / alias).exists())}
    if refs != original:
        temporary = manifest.with_suffix('.tmp')
        temporary.write_text(json.dumps(refs, sort_keys=True))
        temporary.chmod(0o444)
        os.replace(temporary, manifest)


def register_public_files(workspace: Path, files, *, task_tmp_paths: bool = False) -> None:
    """Grant reads of the exact files returned by public APIs, without path rewriting."""
    manifest = workspace / '.readonly-evidence.json'
    refs = json.loads(manifest.read_text()) if manifest.exists() else {}
    refs = {key: value for key, value in refs.items() if Path(value).exists()}
    for path in files:
        visible = Path(os.path.abspath(path))
        source = task_host_path(workspace, visible) if task_tmp_paths else visible
        refs[str(visible)] = str(source.resolve())
    temporary = manifest.with_suffix('.tmp')
    temporary.write_text(json.dumps(refs, sort_keys=True))
    temporary.chmod(0o444)
    os.replace(temporary, manifest)
