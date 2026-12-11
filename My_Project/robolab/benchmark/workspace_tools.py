"""Model-independent workspace tool contracts and execution."""

from __future__ import annotations

import base64
import atexit
import fnmatch
import json
import mimetypes
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import threading
import tempfile
import uuid
import queue
from pathlib import Path
from typing import Any

# Text tools paginate complete lines/matches. A single oversized item is reported
# without its payload; Bash can extract the needed fields from the original file.
# Writes have no artificial file-size limit.
MAX_TEXT_CHARS = 65_536
MAX_LIST_RESULTS = 500
MAX_GREP_RESULTS = 300
EDIT_ERROR_PREVIEW_CHARS = 4096
# Claude Code's documented Bash inline window and overflow preview. This limits
# the message, not the command or its recoverable output file.
BASH_INLINE_CHARS = 30_000
BASH_PREVIEW_CHARS = 2_000
# Claude Code's public Bash contract distinguishes foreground waiting from a
# background job's lifetime. Neither limit applies to model inference.
BASH_DEFAULT_TIMEOUT_SECONDS = 120
BASH_MAX_TIMEOUT_SECONDS = 600
BASH_BACKGROUND_TIMEOUT_SECONDS = 1800
BASH_BACKGROUND_MAX_TIMEOUT_SECONDS = 7200

SYSTEM_INSTRUCTIONS = """You are a coding agent working in the supplied task workspace.
The current request defines your research task, required inputs and deliverables.
Read the referenced instructions, public APIs, skills and evidence as needed.
Inputs and evidence are read-only. The current task specifies the writable deliverable
directory: outputs/ for task Actors, working/ for the skill-promotion Coordinator.
Each Bash call starts in the task workspace; shell cd/export do not persist.
Temporary storage is isolated from other tasks and the host's temporary files.
Sharing between stages is controller-defined: Ours roles have separate scratch,
while ASPIRE Fix/Evo sessions share task scratch. Do not assume a previous stage's
temporary file exists; use only the scratch and evidence bound to this request.
Evaluation writes are not returned as development scratch.
Robot policy code receives the published API globals when the controller executes
it. Those globals are not automatically injected into Bash scratch scripts; use
local Python for file/interface/numerical checks, and a robot replay interface only
when the current stage explicitly permits one. API-created artifacts are read-only;
put your own files in the authorized deliverable directory or /tmp.
Use the supplied scratch_directory under /tmp for temporary files. Bash exports
the same path as TMPDIR; file tools take its absolute path, not "$TMPDIR" literally.
Search and read only this task workspace, its explicitly published references, and its
private /tmp. Do not search from /, the host home directory, or the full repository.
Use glob_files to list directories and locate files, grep_files to search text, and
read_file to read selected files. For a directory listing use path="inputs", pattern="*";
use ** only when recursive search in that selected directory is needed.
Tools accept relative or absolute paths within those permitted locations.
read_file reads text and images. Use Python/NumPy through Bash for arrays.
Exact edits must use the current file text, not remembered text or a conversation
summary. If edit_file reports zero or ambiguous matches, no change was made:
use its current_file preview, or read the relevant section if the preview is
truncated, before trying a corrected edit. Do not repeatedly
guess old_text or attribute a mismatch to whitespace without checking the file.
Use move_file to correct a deliverable's filename without regenerating its contents.
If a file was mistakenly created where a directory belongs, first move that file
to another permitted deliverable path, then move it into the intended directory.
Wait for the first move to finish before making the dependent second move.
The program owns robot trials and resources. The current stage specifies whether
you submit code for scheduled execution or may use an additional replay interface.
Do not access live simulator private state, task predicates or held-out evaluation
evidence for development. Only when the current stage explicitly authorizes recorded
development snapshots may you analyze those snapshots read-only. That authorization
does not permit private data or snapshot readers in deployed robot code or inputs.
Report observed results accurately and distinguish hypotheses from verified findings.
"""


WORKSPACE_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "name": "bash",
        "description": "Run a fresh Bash in the task workspace. cd/export do not persist; TMPDIR is this task's scratch directory. Foreground timeout defaults to 120 seconds, capped at 600; unfinished commands move to the background, except commands starting with sleep, which stop at the timeout. Background commands default to 1800 seconds, capped at 7200; an automatically moved command gets 1800 seconds from the move. Omitted or null timeout uses the applicable default. Running results include PID and stdout/stderr/result file paths: inspect those files for progress and completion. To stop a running job, supply stop_pid with its returned PID instead of command. Shell processes are isolated, so shell kill cannot address a prior tool call. Large completed output returns a preview and full output paths.",
        "parameters": {
            "type": "object",
            "properties": {
                "command": {"type": "string"},
                "stop_pid": {"type": "integer", "minimum": 1},
                "run_in_background": {"type": "boolean", "default": False},
                "timeout_seconds": {"type": ["integer", "null"], "minimum": 1},
            },
            "oneOf": [{"required": ["command"]}, {"required": ["stop_pid"]}],
            "additionalProperties": False,
        },
        "strict": False,
    },
    {
        "type": "function",
        "name": "read_file",
        "description": "Read a UTF-8 text file or view a PNG, JPEG, or WEBP image inside the task workspace. Text pages return next_line for continuation; a single oversized line returns an error. Use Python through Bash to extract fields from large records, and NumPy for NPY/NPZ arrays.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "start_line": {"type": ["integer", "null"]},
                "end_line": {"type": ["integer", "null"]},
            },
            "required": ["path"],
            "additionalProperties": False,
        },
        "strict": False,
    },
    {
        "type": "function",
        "name": "write_file",
        "description": (
            "Write a UTF-8 file in the stage's authorized deliverable directory or /tmp scratch."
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
        "strict": False,
    },
    {
        "type": "function",
        "name": "copy_file",
        "description": "Copy a readable file to a writable file, optionally applying your exact text edits in order before saving. overwrite defaults to false; set true to replace an existing writable file atomically. Directories and copying a file onto itself are rejected. All edits must succeed before any destination is created or replaced. old_text matches the result of preceding edits; replace_all defaults to false. An omitted or empty edits list makes an unchanged copy. Never changes the source. During closeout both paths retain the current read/write restrictions. Success confirms only the supplied file operations, not completion of the task.",
        "parameters": {
            "type": "object",
            "properties": {
                "source": {"type": "string"}, "destination": {"type": "string"},
                "overwrite": {"type": "boolean"},
                "edits": {"type": "array", "items": {
                    "type": "object", "properties": {
                        "old_text": {"type": "string"}, "new_text": {"type": "string"},
                        "replace_all": {"type": "boolean"}},
                    "required": ["old_text", "new_text"], "additionalProperties": False}},
            },
            "required": ["source", "destination"],
            "additionalProperties": False,
        },
        "strict": False,
    },
    {
        "type": "function",
        "name": "move_file",
        "description": "Move one existing file between writable paths without changing its contents. Creates destination parent directories; refuses directories and existing destinations. Both paths must be permitted deliverables during closeout. To repair a file named where a directory belongs, first move it to another permitted deliverable file, then move it to the intended filename after the first move succeeds.",
        "parameters": {
            "type": "object",
            "properties": {"source": {"type": "string"}, "destination": {"type": "string"}},
            "required": ["source", "destination"],
            "additionalProperties": False,
        },
        "strict": False,
    },
    {
        "type": "function",
        "name": "edit_file",
        "description": "Replace exact current text in an existing UTF-8 file in the stage's authorized deliverable directory or /tmp scratch. A missing or ambiguous match leaves the file unchanged and returns a bounded current_file preview. Use that exact text, or read the relevant section if truncated, to correct the edit; do not guess old_text from memory or a summary.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "old_text": {"type": "string"},
                "new_text": {"type": "string"},
                "replace_all": {"type": "boolean", "default": False},
            },
            "required": ["path", "old_text", "new_text"],
            "additionalProperties": False,
        },
        "strict": False,
    },
    {
        "type": "function",
        "name": "glob_files",
        "description": "List files and directories within the task workspace, published references or private /tmp. Select path (default: task workspace) and pattern: '*' lists direct children; '**/*.py' searches recursively. Pages return next_offset. Host-wide search is not allowed.",
        "parameters": {
            "type": "object",
            "properties": {"pattern": {"type": "string"}, "path": {"type": "string"},
                "offset": {"type": "integer", "minimum": 0}, "limit": {"type": "integer", "minimum": 1}},
            "required": ["pattern"],
            "additionalProperties": False,
        },
        "strict": False,
    },
    {
        "type": "function",
        "name": "grep_files",
        "description": "Search UTF-8 workspace files with a regular expression. Pages return next_offset for continuation; a single oversized match returns an error. Use Python through Bash to extract fields from large records.",
        "parameters": {
            "type": "object",
            "properties": {
                "pattern": {"type": "string"},
                "path": {"type": "string"},
                "file_glob": {"type": ["string", "null"]},
                "offset": {"type": "integer", "minimum": 0}, "limit": {"type": "integer", "minimum": 1},
            },
            "required": ["pattern"],
            "additionalProperties": False,
        },
        "strict": False,
    },
]


WRITE_FILES_TOOL = dict(type='function', name='write_files', strict=False,
    description='A2: save a coherent initial batch of files. All paths are checked before writing. Returns per-file saved/bytes/syntax diagnostics, not functional validation. Partial I/O failure is reported; no cross-file transaction. Prefer edit_file for focused changes to large files.',
    parameters=dict(type='object', properties=dict(files=dict(type='array', minItems=1,
        items=dict(type='object', properties=dict(path=dict(type='string'), content=dict(type='string')),
                   required=['path','content'], additionalProperties=False))), required=['files'], additionalProperties=False))


def _checked_text_target(workspace, value, references=None):
    import stat
    if not isinstance(value,str) or not value: raise TypeError('path must be a nonempty string')
    lexical=Path(os.path.abspath(workspace/value))
    if any(p.is_symlink() for p in (lexical,*lexical.parents)):
        raise PermissionError('write target cannot use symbolic links')
    path=_safe_path(workspace,value,writable=True,references=references)
    if path.exists():
        info=path.stat()
        if not stat.S_ISREG(info.st_mode):raise ValueError('target must be a regular file')
        if info.st_nlink!=1:raise PermissionError('write target cannot be a hard link')
        if not info.st_mode & 0o222 or not os.access(path,os.W_OK):raise PermissionError('write target is read-only')
    for parent in path.parents:
        if parent.exists():
            if not parent.is_dir():raise ValueError('target ancestor must be a directory')
            break
    return path


def _save_text_file(path, content, *, cancelled=None):
    """Same-directory unique staging, preserved modes, atomic complete-file replacement."""
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix='.'+path.name+'.',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as stream:stream.write(content)
        if path.exists():shutil.copymode(path,name)
        else:
            mask=os.umask(0);os.umask(mask);os.chmod(name,0o666 & ~mask)
        if cancelled is not None and cancelled():raise InterruptedError('batch cancelled before save')
        os.replace(name,path)
    finally:Path(name).unlink(missing_ok=True)
    return dict(saved=True,bytes=len(content.encode('utf-8')),**_python_syntax(path,content))


def _write_files(workspace, arguments, references=None, cancel_event=None):
    if set(arguments)!={'files'} or not isinstance(arguments['files'],list) or not arguments['files']:
        raise ValueError('write_files requires only a nonempty files list')
    files=arguments['files'];paths=[]
    for row in files:
        if not isinstance(row,dict) or set(row)!={'path','content'} or not isinstance(row['content'],str):
            raise ValueError('each file requires only path and string content')
        path=_checked_text_target(workspace,row['path'],references)
        if any(path==prior or path in prior.parents or prior in path.parents for prior in paths):
            raise ValueError('duplicate/alias targets or file-directory ancestor conflict')
        paths.append(path)
    results=[dict(path=row['path'],saved=False,bytes=0) for row in files]
    stopped=[False];old=None
    if threading.current_thread() is threading.main_thread():
        old=signal.signal(signal.SIGTERM,lambda *_:stopped.__setitem__(0,True))
    cancelled=lambda:stopped[0] or cancel_event is not None and cancel_event.is_set()
    try:
        for index,(path,row) in enumerate(zip(paths,files)):
            if cancelled():
                for remaining in results[index:]:remaining['error']='cancelled before save'
                break
            try:
                _checked_text_target(workspace,row['path'],references)
                results[index].update(_save_text_file(path,row['content'],cancelled=cancelled))
            except (OSError,ValueError,TypeError) as exc:
                results[index]['error']=type(exc).__name__+': '+str(exc)
    finally:
        if old is not None:signal.signal(signal.SIGTERM,old)
    return _text_output(dict(ok=all(r['saved'] for r in results),files=results,cancelled=cancelled()))


_BACKGROUND_PROCESSES = {}
_FILE_TOOL_REAPERS = set()


def _join_file_tool_reapers():
    for thread in tuple(_FILE_TOOL_REAPERS):
        thread.join()


atexit.register(_join_file_tool_reapers)


def _cleanup_completed_shell(process, sandbox, completion):
    def cleanup():
        try:
            process.wait()
        finally:
            sandbox.cleanup()
            completion.unlink(missing_ok=True)
            _FILE_TOOL_REAPERS.discard(threading.current_thread())
    if process.poll() is not None:
        cleanup()
    else:
        reaper = threading.Thread(target=cleanup, daemon=True)
        _FILE_TOOL_REAPERS.add(reaper)
        reaper.start()


def _shell_completion(path):
    try:
        return json.loads(path.read_text())['returncode']
    except (FileNotFoundError, ValueError, KeyError):
        return None


def _finish_bash_process_group(process):
    # A caller can SIGKILL the returned launcher PID, bypassing its normal
    # descendant cleanup. Each Bash owns a separate process group.
    if process.returncode is not None and process.returncode < 0:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def finish_workspace_jobs(workspace: Path, *, cancel: bool = False, cancel_event=None):
    """Join this turn's Bash jobs before publishing its files or ending a failed turn."""
    for process, (owner, thread) in tuple(_BACKGROUND_PROCESSES.items()):
        if owner != workspace.resolve():
            continue
        while thread.is_alive():
            if cancel or (cancel_event is not None and cancel_event.is_set()):
                try:
                    process.terminate()
                except ProcessLookupError:
                    pass
            thread.join(.1)


def _stop_background_processes():
    for process in tuple(_BACKGROUND_PROCESSES):
        if process.poll() is None:
            try:
                process.terminate()
            except ProcessLookupError:
                pass


atexit.register(_stop_background_processes)


def scratch_directory(workspace: Path) -> Path:
    """The same visible path in each task's separate temporary filesystem."""
    return Path('/tmp/scratch')


def _bash_output(directory: Path) -> dict:
    paths = {name: directory / (name + '.txt') for name in ('stdout', 'stderr')}
    samples = {}
    for name, path in paths.items():
        with path.open(encoding='utf-8', errors='replace') as stream:
            samples[name] = stream.read(BASH_INLINE_CHARS + 1)
    if sum(map(len, samples.values())) <= BASH_INLINE_CHARS:
        return samples
    # Keep both streams verbatim on disk even for failing commands. A preview
    # must never be mistaken for a complete JSON reply or a complete log.
    return {**{name: text[:BASH_PREVIEW_CHARS] for name, text in samples.items()},
            'truncated': True,
            **{name + '_file': str(path) for name, path in paths.items()}}


def _safe_path(workspace: Path, value: str, *, writable: bool = False, references=None) -> Path:
    workspace = workspace.resolve()
    if not value:
        raise ValueError("path must be non-empty")
    candidate = Path(os.path.abspath(workspace / Path(value).expanduser()))
    resolved = candidate.resolve(strict=False)
    from robolab.benchmark.readonly_evidence import reference_roots
    # A lexical spelling cannot turn a supplied input or shared skill into scratch.
    references = reference_roots(workspace) if references is None else references
    protected = [workspace / "inputs", workspace / "evidence", *references]
    if writable and any(resolved == p or p in resolved.parents for p in protected):
        raise PermissionError("inputs, evidence and shared skills are read-only")
    scratch = Path("/tmp")
    if resolved == scratch or scratch in resolved.parents:
        return candidate
    relative = candidate.relative_to(workspace) if candidate.is_relative_to(workspace) else candidate
    if writable:
        if any(resolved == workspace / p or workspace / p in resolved.parents for p in ("outputs", "working")):
            return resolved
        raise PermissionError("write deliverables in the authorized stage directory and temporary files in /tmp")
    if resolved == workspace or workspace in resolved.parents or any(resolved == p or p in resolved.parents for p in references):
        return candidate
    raise ValueError("path is outside the task workspace and its public references")


def _glob_matches(relative: str, pattern: str) -> bool:
    # Unlike fnmatch on the whole path, '*' must not cross directories.
    def match(parts, patterns):
        if not patterns:
            return not parts
        if patterns[0] == "**":
            return match(parts, patterns[1:]) or bool(parts and match(parts[1:], patterns))
        return bool(parts and fnmatch.fnmatchcase(parts[0], patterns[0]) and match(parts[1:], patterns[1:]))
    return match(Path(relative).parts, Path(pattern).parts)


def _workspace_paths(workspace: Path, root: Path, references=None, *, max_depth=None):
    """Walk registered readonly references, rejecting escapes and link cycles."""
    from robolab.benchmark.readonly_evidence import reference_roots
    references = reference_roots(workspace) if references is None else references
    def walk(path, ancestors, depth):
        try:
            _safe_path(workspace, str(path), references=references)
            resolved = path.resolve()
        except (ValueError, OSError):
            return
        yield path
        if path.is_dir() and resolved not in ancestors and (max_depth is None or depth < max_depth):
            for child in sorted(path.iterdir()):
                yield from walk(child, ancestors | {resolved}, depth + 1)
    yield from walk(root, set(), 0)


def _read_text(path: Path) -> str:
    if not path.is_file():
        raise FileNotFoundError(path.name)
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("file is not UTF-8 text; load binary arrays with Python/NumPy through Bash") from exc


def _text_output(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _python_syntax(path: Path, content: str | bytes) -> dict:
    """File-operation feedback, not execution or a strategy acceptance gate."""
    if path.suffix != '.py':
        return {}
    try:
        compile(content, str(path), 'exec')
    except SyntaxError as error:
        return {'python_syntax': {'valid': False, 'error': error.msg,
            'line': error.lineno, 'column': error.offset,
            'source_line': (error.text or '')[:300]},
            'next_action': 'The file was saved, but Python cannot compile it. Correct the reported syntax using the current file before reporting completion; do not repeat the successful copy/write. This does not evaluate the program.'}
    return {'python_syntax': {'valid': True}}


def _tool_environment(workspace: Path, *, temporary_directory: Path | None = None) -> dict[str, str]:
    from robolab.eval.runtime_setup import NUMERIC_ENVIRONMENT
    environment = {key: os.environ[key] for key in ('PATH', 'LANG', 'LC_ALL', 'TZ', 'ROBOLAB_NATIVE_LS') if key in os.environ}
    environment.update(NUMERIC_ENVIRONMENT)
    environment.update(PATH=str(Path(sys.executable).parent) + os.pathsep + environment.get('PATH', os.defpath),
                       HOME=str(Path.home()), TMPDIR=str(temporary_directory if temporary_directory is not None else scratch_directory(workspace)),
                       PYTHONPATH=str(Path(__file__).resolve().parents[2]), PYTHONDONTWRITEBYTECODE="1")
    return environment


def _sandbox_directory(*, parent: Path | None = None):
    if parent is None:
        from robolab.benchmark.storage import runtime_root
        parent = Path(os.environ.get('ROBOLAB_ACTOR_ROOTS_DIR', runtime_root() / 'actor-roots'))
    parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    return tempfile.TemporaryDirectory(dir=parent)


def _replace_text(text: str, old: str, new: str, replace_all: bool = False) -> tuple[str | None, int]:
    """Exact matching shared by editing and copy-with-edits; no fuzzy repair."""
    if not isinstance(old, str) or not old:
        raise ValueError("old_text must be a non-empty string")
    if not isinstance(new, str) or not isinstance(replace_all, bool):
        raise TypeError("new_text must be a string and replace_all must be a boolean")
    count = text.count(old)
    if count == 0 or (count > 1 and not replace_all):
        return None, count
    return text.replace(old, new, -1 if replace_all else 1), count


def _dispatch_tool(
    workspace: Path, name: str, arguments: dict[str, Any], *, cancel_event=None, references=None
) -> str | list[dict[str, str]]:
    if name == "bash":
        workspace = workspace.resolve(strict=True)
        if 'stop_pid' in arguments:
            pid = arguments['stop_pid']
            if type(pid) is not int or pid < 1 or set(arguments) != {'stop_pid'}:
                raise ValueError('stop_pid must be a positive integer supplied without command or timeout arguments')
            for process, (owner, thread) in tuple(_BACKGROUND_PROCESSES.items()):
                if owner == workspace and process.pid == pid:
                    if process.poll() is None:
                        try:
                            process.terminate()
                        except ProcessLookupError:
                            pass
                    thread.join()
                    return _text_output({'ok': True, 'stopped_pid': pid,
                                         'returncode': process.returncode})
            raise ValueError('stop_pid does not identify an active Bash job owned by this workspace; inspect its result_file if already finished')
        command = arguments.get("command")
        timeout_seconds = arguments.get("timeout_seconds")
        if not isinstance(command, str) or not command.strip():
            raise ValueError("command must be a non-empty string")
        if timeout_seconds is not None and (type(timeout_seconds) is not int or timeout_seconds < 1):
            raise ValueError("timeout_seconds must be null or a positive integer")
        shell_env = _tool_environment(workspace)
        launcher = Path(__file__).with_name("landlock_exec.py")
        background = arguments.get("run_in_background", False)
        if type(background) is not bool:
            raise TypeError("run_in_background must be a boolean")
        sandbox = _sandbox_directory()
        completion = Path(sandbox.name + '.completion.json')
        command_line = [sys.executable, str(launcher), "--root", str(workspace),
                        '--sandbox-root', sandbox.name, '--completion-path', str(completion),
                        "--", "bash", "--noprofile", "--norc", "-c", command]
        output = workspace / 'outputs/.bash' / uuid.uuid4().hex
        output.mkdir(parents=True)
        with (output / 'stdout.txt').open('wb') as out, (output / 'stderr.txt').open('wb') as err:
            process = subprocess.Popen(command_line, cwd=workspace, env=shell_env,
                stdout=out, stderr=err, start_new_session=True)

        def background_result(lifetime: int, *, moved: bool = False):
            deadline = time.monotonic() + lifetime
            def finish():
                error = None
                completed_code = None
                try:
                    while process.poll() is None:
                        completed_code = _shell_completion(completion)
                        if completed_code is not None:
                            break
                        if cancel_event is not None and cancel_event.is_set():
                            error = "bash cancelled by caller"
                        elif time.monotonic() >= deadline:
                            error = f"background bash timeout after {lifetime}s"
                        if error:
                            try:
                                process.terminate()
                            except ProcessLookupError:
                                pass
                            process.wait()
                            break
                        time.sleep(.1)
                    _finish_bash_process_group(process)
                    returncode = completed_code if completed_code is not None else process.returncode
                    temporary = output / 'result.tmp'
                    temporary.write_text(_text_output({'ok': returncode == 0 and error is None,
                        'returncode': returncode, **_bash_output(output),
                        **({'error': error} if error else {})}))
                    temporary.replace(output / 'result.json')
                finally:
                    _cleanup_completed_shell(process, sandbox, completion)
                    _BACKGROUND_PROCESSES.pop(process, None)
            thread = threading.Thread(target=finish, daemon=True)
            _BACKGROUND_PROCESSES[process] = (workspace, thread)
            thread.start()
            return _text_output({'ok': True, 'running': True, 'pid': process.pid,
                'moved_to_background': moved, 'background_timeout_seconds': lifetime,
                **({'message': f'Command did not complete within its {foreground_timeout}s timeout and was moved to the background.'} if moved else {}),
                'stdout_file': str(output / 'stdout.txt'), 'stderr_file': str(output / 'stderr.txt'),
                'result_file': str(output / 'result.json')})

        if background:
            return background_result(min(timeout_seconds if timeout_seconds is not None else
                BASH_BACKGROUND_TIMEOUT_SECONDS, BASH_BACKGROUND_MAX_TIMEOUT_SECONDS))
        foreground_timeout = min(timeout_seconds if timeout_seconds is not None else
            BASH_DEFAULT_TIMEOUT_SECONDS, BASH_MAX_TIMEOUT_SECONDS)
        failure = None
        deadline = time.monotonic() + foreground_timeout
        completed_code = None
        while True:
            completed_code = _shell_completion(completion)
            if completed_code is not None:
                break
            if cancel_event is not None and cancel_event.is_set():
                failure = "bash cancelled by caller"
            elif time.monotonic() >= deadline:
                if command.lstrip().split(None, 1)[0] != 'sleep':
                    return background_result(BASH_BACKGROUND_TIMEOUT_SECONDS, moved=True)
                failure = f"bash timeout after {foreground_timeout}s"
            if failure:
                try:
                    process.terminate()
                except ProcessLookupError:
                    pass
                process.wait()
                break
            try:
                process.wait(timeout=.2)
                break
            except subprocess.TimeoutExpired:
                continue
        _finish_bash_process_group(process)
        _cleanup_completed_shell(process, sandbox, completion)
        returncode = completed_code if completed_code is not None else process.returncode
        return _text_output({
            "ok": returncode == 0 and failure is None,
            "returncode": returncode,
            **_bash_output(output),
            **({"error": failure} if failure else {}),
        })
    if name == "read_file":
        path = _safe_path(workspace, str(arguments["path"]), references=references)
        if mimetypes.guess_type(path.name)[0] in {"image/png", "image/jpeg", "image/webp"}:
            mime = mimetypes.guess_type(path.name)[0]
            data = base64.b64encode(path.read_bytes()).decode("ascii")
            return [
                {"type": "input_text", "text": _text_output({"ok": True, "path": str(arguments["path"])})},
                {"type": "input_image", "image_url": f"data:{mime};base64,{data}", "detail": "high"},
            ]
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
        if end is not None and end < first:
            raise ValueError("end_line must not precede start_line")
        selected = []
        chars = 0
        for line in lines[first - 1:last]:
            if chars + len(line) > MAX_TEXT_CHARS:
                if not selected:
                    raise ValueError(
                        f"line {first} exceeds read_file's {MAX_TEXT_CHARS}-character page; "
                        "use Python through Bash to extract the needed fields or substring"
                    )
                break
            selected.append(line)
            chars += len(line)
        actual_end = first + len(selected) - 1
        return _text_output({
            "ok": True, "path": str(arguments["path"]), "start_line": first,
            "end_line": actual_end, "total_lines": len(lines),
            "next_line": actual_end + 1 if actual_end < last else None,
            "content": "".join(selected),
        })

    if name == "copy_file":
        source = _safe_path(workspace, arguments["source"], references=references)
        destination = _safe_path(workspace, arguments["destination"], writable=True, references=references)
        if not source.is_file():
            raise ValueError("copy_file source must be an existing regular file")
        overwrite = arguments.get('overwrite', False)
        if type(overwrite) is not bool:
            raise TypeError('copy_file overwrite must be boolean')
        existed = destination.exists()
        if existed and not overwrite:
            raise FileExistsError(f"copy_file destination already exists: {arguments['destination']}; "
                                  "set overwrite=true if your tool schema exposes it, "
                                  "or use edit_file/write_file on the destination")
        if destination.is_dir() or source == destination:
            raise ValueError('copy_file requires distinct source and destination files')
        edits = arguments.get("edits", [])
        if not isinstance(edits, list):
            raise TypeError("edits must be an array")
        # Match the text exposed by read_file/edit_file, including their newline
        # handling. Plain copies remain byte-for-byte, including binary files.
        original = updated = _read_text(source) if edits else None
        replacements = []
        for index, edit in enumerate(edits):
            if not isinstance(edit, dict):
                raise TypeError(f"edits[{index}] must be an object with old_text, new_text and optionally replace_all")
            missing = {'old_text', 'new_text'} - set(edit)
            unexpected = set(edit) - {'old_text', 'new_text', 'replace_all'}
            if missing or unexpected:
                return _text_output({"ok": False, "source": arguments["source"],
                    "destination": arguments["destination"], "failed_edit_index": index,
                    "error": "Invalid edit fields", "missing_fields": sorted(missing),
                    "unexpected_fields": sorted(unexpected), "changed": False,
                    "destination_created": False, "applied_edits": 0,
                    "next_action": "No edits were saved. Each edit must have old_text and new_text; replace_all is optional. Remove the listed unexpected fields, supply any listed missing fields, and resubmit the full edit list against the unchanged source."})
            replacement, count = _replace_text(updated, edit['old_text'], edit['new_text'],
                                               edit.get('replace_all', False))
            if replacement is None:
                return _text_output({"ok": False, "source": arguments["source"],
                    "destination": arguments["destination"], "failed_edit_index": index,
                    "error": "old_text was not found" if count == 0 else "old_text is not unique",
                    "matches": count, "changed": False, "destination_created": False,
                    "applied_edits": 0,
                    "source_file": {"content": original[:EDIT_ERROR_PREVIEW_CHARS],
                                    "truncated": len(original) > EDIT_ERROR_PREVIEW_CHARS,
                                    "total_chars": len(original)},
                    "next_action": "No edits were saved. Correct the indicated edit and resubmit the full list against the unchanged source. Edits are matched in order against preceding edits. Read the relevant source section if this preview is insufficient; do not repeat a failed guess."})
            updated = replacement
            replacements.append(count if edit.get('replace_all', False) else 1)
        data = updated.encode('utf-8') if edits else source.read_bytes()
        destination.parent.mkdir(parents=True, exist_ok=True)
        # The staging name never aliases an existing file. Replacement requires
        # explicit authorization; the default still refuses concurrent creation.
        fd, temporary = tempfile.mkstemp(prefix='.copy-', dir=destination.parent)
        try:
            with os.fdopen(fd, 'wb') as stream:
                stream.write(data)
            if overwrite:
                os.replace(temporary, destination)
            else:
                os.link(temporary, destination)
        finally:
            Path(temporary).unlink(missing_ok=True)
        return _text_output({"ok": True, "source": arguments["source"],
                             "destination": arguments["destination"], "bytes": len(data),
                             "destination_created": not existed, "applied_edits": len(edits),
                             **({'destination_overwritten': existed} if overwrite else {}),
                             "replacements": replacements, "content_changed": updated != original,
                             **_python_syntax(destination, data)})

    if name == "move_file":
        source = _safe_path(workspace, arguments["source"], writable=True, references=references)
        destination = _safe_path(workspace, arguments["destination"], writable=True, references=references)
        if not source.is_file():
            raise ValueError("move_file source must be an existing file")
        if destination.exists():
            raise FileExistsError(f"move_file destination already exists: {arguments['destination']}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(destination))
        return _text_output({
            "ok": True, "source": arguments["source"], "destination": arguments["destination"],
            "bytes": destination.stat().st_size, "content_changed": False,
        })

    if name == "write_files":
        return _write_files(workspace,arguments,references,cancel_event)

    if name == "write_file":
        path = _checked_text_target(workspace, arguments["path"], references)
        content = arguments["content"]
        if not isinstance(content, str):
            raise TypeError("content must be a string")
        result = _save_text_file(path, content)
        return _text_output({"ok": True, "path": arguments["path"], "chars": len(content), **result})

    if name == "edit_file":
        path = _checked_text_target(workspace, arguments["path"], references)
        text = _read_text(path)
        replace_all = arguments.get("replace_all", False)
        updated, count = _replace_text(text, arguments['old_text'], arguments['new_text'], replace_all)
        if updated is None:
            return _text_output({"ok": False, "path": str(arguments["path"]),
                "error": "old_text was not found" if count == 0 else "old_text is not unique",
                "matches": count, "changed": False,
                "current_file": {"content": text[:EDIT_ERROR_PREVIEW_CHARS],
                                 "truncated": len(text) > EDIT_ERROR_PREVIEW_CHARS,
                                 "total_chars": len(text)},
                "next_action": "Use the exact current_file text to correct the edit. This preview starts at the beginning of the file; if truncated and the target is absent, read the relevant section with read_file. Do not repeat a failed guess. For ambiguous matches provide unique surrounding text, or use replace_all only if every occurrence should change."})
        result = _save_text_file(path, updated)
        return _text_output({"ok": True, "path": arguments["path"], "replacements": count if replace_all else 1, **result})

    if name in {"glob_files", "grep_files"}:
        root = _safe_path(workspace, str(arguments.get("path", ".")), references=references)
        offset = arguments.get("offset", 0)
        limit = arguments.get("limit", MAX_LIST_RESULTS if name == "glob_files" else MAX_GREP_RESULTS)
        if type(offset) is not int or offset < 0 or type(limit) is not int or limit < 1:
            raise ValueError("offset must be nonnegative and limit positive")
        pattern = str(arguments["pattern"])
        if name == "glob_files" and Path(pattern).is_absolute():
            # Resolve the non-pattern prefix as the search root.
            parts = Path(pattern).parts
            split = next((i for i, part in enumerate(parts) if any(c in part for c in "*?[")), len(parts)-1)
            root = _safe_path(workspace, str(Path(*parts[:split])), references=references)
            pattern = str(Path(*parts[split:]))
        expression = re.compile(pattern) if name == "grep_files" else None
        parts = Path(pattern).parts
        max_depth = len(parts) if name == "glob_files" and "**" not in parts else None
        def matching():
            for path in _workspace_paths(workspace, root, references, max_depth=max_depth):
                if name == "glob_files" and path == root and path.is_dir():
                    continue
                display = path.relative_to(workspace).as_posix() if path.is_relative_to(workspace) else str(path)
                relative = path.relative_to(root).as_posix() if path != root else path.name
                if name == "glob_files":
                    if _glob_matches(relative, pattern):
                        yield display + ("/" if path.is_dir() else "")
                elif path.is_file():
                    file_glob = arguments.get("file_glob")
                    if file_glob and not fnmatch.fnmatch(relative, file_glob):
                        continue
                    try:
                        with path.open('rb') as probe:
                            if b'\0' in probe.read(8192):
                                continue
                        with path.open(encoding='utf-8') as stream:
                            for number, line in enumerate(stream, 1):
                                if expression.search(line):
                                    yield {"path": display, "line": number, "text": line.rstrip('\r\n')}
                    except (OSError, UnicodeError):
                        continue
        from itertools import islice
        page = []
        chars = 0
        more = False
        for match in islice(matching(), offset, None):
            size = len(_text_output(match))
            if len(page) == limit or (page and chars + size > MAX_TEXT_CHARS):
                more = True
                break
            if size > MAX_TEXT_CHARS:
                location = f"{match['path']}:{match['line']}" if isinstance(match, dict) else match
                raise ValueError(
                    f"match at {location} exceeds {name}'s {MAX_TEXT_CHARS}-character page; "
                    "use Python through Bash to extract the needed fields or substring"
                )
            page.append(match)
            chars += size
        return _text_output({"ok": True, "matches": page,
            "total_matches": None if more else offset + len(page),
            "truncated": more, "next_offset": offset + len(page) if more else None})

    raise ValueError(f"unknown workspace tool: {name}")


class CloseoutAccess:
    """An invocation-local restriction layered on the existing file sandbox.

    Published read-only directory links are pinned before the Agent runs. No new
    links, command tools or filesystem searches become available during closeout.
    """
    def __init__(self, workspace: Path, policy: dict):
        self.workspace = workspace.resolve()
        self.policy = policy
        self.active = False
        self.reads = {self.workspace / p: (self.workspace / p).resolve()
                      for p in policy['read_paths']}
        self.read_trees = {self.workspace / p: (self.workspace / p).resolve()
                           for p in policy['read_trees']}
        self.writes = {self.workspace / p for p in policy['write_paths']}
        self.write_trees = {self.workspace / p for p in policy['write_trees']}

    def check(self, name: str, arguments: dict):
        if not self.active or self.policy.get('delivery_mode') == 'progressive':
            return
        if not isinstance(arguments, dict):
            raise TypeError('File tool arguments must be an object')
        if name == 'write_files':
            if set(arguments)!={'files'} or not isinstance(arguments['files'],list) or not arguments['files']:raise ValueError('invalid batch')
            for row in arguments['files']:self.check('write_file',row)
            return
        if name not in {'read_file', 'write_file', 'edit_file', 'move_file', 'copy_file'}:
            raise PermissionError('Closeout allows only read_file, write_file, edit_file, move_file and copy_file; no commands or searches.')
        keys = ('source', 'destination') if name in {'move_file', 'copy_file'} else ('path',)
        for key in keys:
            value = arguments.get(key)
            if not isinstance(value, str) or not value:
                raise TypeError('File tool paths must be nonempty strings')
            self._check_path(name, key, value)

    def _check_path(self, name: str, key: str, value: str):
        path = Path(os.path.abspath(self.workspace / value))
        resolved = path.resolve()
        writable = path in self.writes or any(root in path.parents for root in self.write_trees)
        # A malformed deliverable may be a file at a declared directory root.
        # Reading/moving that file repairs its location without opening siblings
        # or granting permission to replace a directory root with a new file.
        if path in self.write_trees and path.is_file() and (
            name == 'read_file' or name == 'move_file' and key == 'source'
        ):
            writable = True
        if writable and resolved == path:
            return
        if name == 'read_file' or name == 'copy_file' and key == 'source':
            if path in self.reads and resolved == self.reads[path] == path:
                return
            for root, target in self.read_trees.items():
                if root in path.parents and resolved == target / path.relative_to(root):
                    return
        raise PermissionError('Path is outside the current closeout guidance and deliverables: ' + str(path))


def execute_workspace_tool(
    workspace: Path, name: str, raw_arguments: str, *, cancel_event=None
) -> str | list[dict[str, str]]:
    try:
        arguments = json.loads(raw_arguments)
        if not isinstance(arguments, dict):
            raise TypeError("tool arguments must be a JSON object")
        workspace = workspace.resolve()
        if name == 'bash':
            return _dispatch_tool(workspace, name, arguments, cancel_event=cancel_event)
        environment = _tool_environment(workspace)
        sandbox = _sandbox_directory()
        stderr = tempfile.TemporaryFile(mode='w+t', dir=sandbox.name)
        try:
            process = subprocess.Popen([sys.executable, str(Path(__file__).with_name('landlock_exec.py')),
                '--root', str(workspace), '--sandbox-root', sandbox.name, '--file-tool', name,
                '--completion-record'],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr,
                text=True, env=environment)
        except BaseException:
            stderr.close()
            sandbox.cleanup()
            raise
        received = queue.Queue()
        def collect():
            try:
                process.stdin.write(raw_arguments)
                process.stdin.close()
                line = process.stdout.readline()
                if not line:
                    stderr.seek(0)
                    raise RuntimeError(stderr.read() or 'File tool exited without completion')
                record = json.loads(line)
                if record.get('completed') is not True:
                    raise RuntimeError('Invalid file-tool completion record')
                received.put((record['result'], None))
            except BaseException as exc:
                received.put((None, exc))
            finally:
                # Retain the sandbox until the isolated process is gone. It has
                # no work left after completion, only kernel namespace cleanup.
                process.wait()
                process.stdout.close()
                stderr.close()
                sandbox.cleanup()
                _FILE_TOOL_REAPERS.discard(threading.current_thread())
        reaper = threading.Thread(target=collect, daemon=True)
        _FILE_TOOL_REAPERS.add(reaper)
        reaper.start()
        while True:
            if cancel_event is not None and cancel_event.is_set():
                process.terminate()
                if name == 'write_files':
                    try:
                        result,error=received.get(timeout=2)
                        if error:raise error
                        return result
                    except queue.Empty:
                        process.kill();process.wait()
                raise TimeoutError('File tool cancelled by caller')
            try:
                result, error = received.get(timeout=.1)
                if error:
                    raise error
                return result
            except queue.Empty:
                continue
    except Exception as exc:
        return _text_output({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
