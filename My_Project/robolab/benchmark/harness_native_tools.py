"""Harness native tools behind one owned, isolated workspace executor.

The model runtime never enters this namespace and the executor receives no API
credentials. Official Harness packages own tool semantics and child jobs.
"""
from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import threading
import time
import uuid

BACKEND = 'harness-native-v1'
INSTRUCTIONS = """You are a coding agent working in the supplied task workspace.
Follow the current task, API contracts, skills and required deliverables.
Inputs and published evidence are read-only. Write deliverables only in outputs/
or, for the skill-promotion Coordinator, working/. Use /tmp/scratch for temporary
files. ASPIRE shares its task scratch; Ours shares only explicitly bound scratch.
Only this workspace and explicitly published references are available. Do not
access other experiments, private simulator state, task predicates or held-out
data. Runtime libraries are execution dependencies, not additional task evidence.
Use native read/read_image, write/edit, glob/grep and bash tools. Bash runs a fresh
shell each time; cd/export do not persist. Robot API globals exist only in the
controller's policy execution, not in Bash. Use a replay interface only when the
current stage permits it. Published API artifacts remain read-only.
Background commands belong to this workspace; use job_output/job_list/job_kill.
When the stage permits a long replay, run that command in the background and use
job_output to await it; do not repeatedly restart it after a foreground timeout.
Finish background work before reading newly published external evidence. At stage
completion all remaining jobs are cancelled. Report only saved and observed work.
"""


def _bindings(workspace):
    from .readonly_evidence import reference_bindings, task_tmp_root
    refs = reference_bindings(workspace)
    roots = (workspace, task_tmp_root(workspace), *refs.values())
    return (tuple((str(p), p.stat().st_dev, p.stat().st_ino) for p in roots),
            tuple((n, (workspace / n).read_bytes() if (workspace / n).exists() else None)
                  for n in ('.readonly-evidence.json', '.task-tmp.json')),
            (workspace / 'working').exists())


class NativeTools:
    def __init__(self, workspace: Path, modules: Path, model: str):
        self.workspace = workspace.resolve()
        self.modules = modules.resolve()
        self.model = model
        self.lock = threading.Lock()
        self.process = None
        self.signature = None
        self.tools = None
        self.closed = False
        self.cleanup_history = []
        self._start()

    def _start(self):
        from .workspace_tools import _sandbox_directory, _tool_environment
        sandbox = _sandbox_directory()
        stderr = (Path(sandbox.name).parent / (Path(sandbox.name).name + '.stderr.log')).open('a')
        self.replies = queue.Queue()
        signature = _bindings(self.workspace)
        try:
            self.process = subprocess.Popen(
                [sys.executable, '-m', __name__, '--serve', str(self.workspace), sandbox.name,
                 str(self.modules), self.model], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=stderr, text=True, bufsize=1, start_new_session=True,
                env=_tool_environment(self.workspace))
        except BaseException:
            stderr.close()
            sandbox.cleanup()
            raise
        process, replies = self.process, self.replies

        def collect():
            try:
                for line in process.stdout:
                    replies.put(json.loads(line))
                replies.put(RuntimeError('Native tool executor closed; see ' + stderr.name))
            except BaseException as error:
                replies.put(error)
            finally:
                process.wait()
                process.stdout.close()
                stderr.close()
                sandbox.cleanup()
        threading.Thread(target=collect, daemon=True).start()
        try:
            ready = self._receive(timeout=30)
            if ready.get('ready') is not True or ready.get('backend') != BACKEND:
                raise RuntimeError('Invalid native tool handshake')
            names = {t['name'] for t in ready['tools']}
            if not {'read', 'write', 'edit', 'read_image', 'bash', 'glob', 'grep', 'job_kill'} <= names:
                raise RuntimeError('Incomplete official Harness tool composition')
            if signature != _bindings(self.workspace):
                raise RuntimeError('Workspace bindings changed during executor startup')
            self.signature, self.tools = signature, ready['tools']
            self.sections = ready['sections']
        except BaseException:
            self._stop(cancel=True)
            raise

    def _receive(self, *, cancel_event=None, timeout=None):
        deadline = time.monotonic() + timeout if timeout is not None else None
        while True:
            if cancel_event is not None and cancel_event.is_set():
                self._stop(cancel=True)
                raise InterruptedError('Native tool call cancelled')
            if deadline is not None and time.monotonic() >= deadline:
                raise TimeoutError('Native tool executor did not become ready')
            try:
                value = self.replies.get(timeout=.1)
            except queue.Empty:
                continue
            if isinstance(value, BaseException):
                raise value
            return value

    def _request(self, value, cancel_event=None):
        ident = uuid.uuid4().hex
        self.process.stdin.write(json.dumps({'id': ident, **value}) + '\n')
        self.process.stdin.flush()
        reply = self._receive(cancel_event=cancel_event)
        if reply.get('id') != ident:
            raise RuntimeError('Mismatched native tool reply')
        return reply

    def execute(self, name, arguments, *, cancel_event=None):
        with self.lock:
            if self.closed:
                raise RuntimeError('Native tool executor is closed')
            if name not in {'job_output', 'job_list', 'job_kill'} and self.signature != _bindings(self.workspace):
                if self._request({'type': 'jobs'}, cancel_event).get('active'):
                    return json.dumps({'ok': False, 'error': 'Published evidence changed. Finish or stop background jobs before opening the refreshed workspace.', 'content': []})
                self._stop()
                self._start()
            return json.dumps(self._request({'name': name, 'arguments': arguments}, cancel_event)['result'])

    def stop_jobs(self, *, cancel_event=None):
        with self.lock:
            if not self.closed:
                self._request({'type': 'cancel_jobs'}, cancel_event)

    @staticmethod
    def check_closeout(access, name, arguments):
        alias = {'read': 'read_file', 'write': 'write_file', 'edit': 'edit_file'}.get(name)
        access.check(alias or name, {'path': arguments.get('file_path')} if alias else arguments)

    def _stop(self, *, cancel=False):
        process = self.process
        self.process = None
        if process is None:
            return
        if cancel and process.poll() is None:
            try:
                process.terminate()
            except ProcessLookupError:
                pass
        try:
            process.stdin.close()
        except (OSError, ValueError):
            pass
        for seconds, signal_method in [(5, process.terminate), (2, process.kill), (1, None)]:
            try:
                process.wait(timeout=seconds)
                self.cleanup_history.append({'pid': process.pid, 'exited': True, 'returncode': process.returncode})
                return
            except subprocess.TimeoutExpired:
                if signal_method is not None:
                    try:
                        signal_method()
                    except ProcessLookupError:
                        pass
        # The reader retains ownership and reaps kernel namespace teardown.
        self.cleanup_history.append({'pid': process.pid, 'exited': False, 'returncode': process.poll(),
                                     'state': 'pending_kernel_cleanup'})

    def close(self, *, cancel=False):
        with self.lock:
            if not self.closed:
                self.closed = True
                self._stop(cancel=cancel)


def _serve(workspace: Path, jail: Path, modules: Path, model: str):
    from .landlock_exec import enter_task_tmp
    from .readonly_evidence import reference_bindings, task_tmp_root
    from .workspace_tools import _tool_environment
    script = Path(__file__).with_suffix('.mjs')
    package = modules.parent / 'package.json'
    refs = reference_bindings(workspace)
    runtime = {script: script, modules: modules, package: package}
    outputs = workspace / 'outputs'
    outputs.mkdir(exist_ok=True)
    working = workspace / 'working'
    writable = working if working.is_dir() else outputs
    bindings = {workspace: workspace, **refs, **runtime, writable: writable}
    environment = _tool_environment(workspace)
    node = shutil.which('node')
    if node is None:
        raise RuntimeError('Node is required by Harness native tools')
    enter_task_tmp(task_tmp_root(workspace), bindings,
                   readonly=(workspace, *refs, *runtime), actor_root=jail, readonly_root=True)
    Path('/tmp/scratch').mkdir(exist_ok=True)
    # The chroot contains only explicit readonly mounts and writable task roots.
    # Do not overlay Landlock ABI1: it prohibits native atomic cross-dir rename.
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(38, 1, 0, 0, 0):  # PR_SET_NO_NEW_PRIVS
        raise OSError(ctypes.get_errno(), 'Cannot set no_new_privs')
    os.chdir(workspace)
    os.environ.clear()
    os.environ.update(environment)
    os.environ.pop('PYTHONPATH', None)
    os.execv(node, [node, str(script), str(workspace), str(modules), model])


if __name__ == '__main__':
    if len(sys.argv) != 6 or sys.argv[1] != '--serve':
        raise SystemExit('Expected --serve WORKSPACE JAIL MODULES MODEL')
    _serve(*(Path(v) for v in sys.argv[2:5]), sys.argv[5])
