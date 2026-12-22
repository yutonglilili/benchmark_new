"""Isolated Lift2 program interpreter; the simulator owns the public API server.

The launcher imports only the standard library before entering the task's
filesystem, network, PID and IPC namespaces. No simulator objects or pickle
payloads cross the boundary. One interpreter survives the diagnostic session;
reset closes it, including its descendants, before starting another episode.
"""
from __future__ import annotations

import argparse
import atexit
import base64
import builtins
import contextlib
from contextvars import ContextVar
import io
import importlib
import json
import os
from pathlib import Path
import select
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import traceback


# Installed only for the duration of an instrumented native trial.
trial_monitor = ContextVar('trial_monitor', default=None)


def _encode(value):
    import numpy as np
    if isinstance(value, np.ndarray):
        if value.dtype.hasobject or value.dtype.fields:
            raise TypeError('Robot API arrays must have a plain numeric dtype')
        return {'type': 'array', 'dtype': value.dtype.str, 'shape': value.shape,
                'data': base64.b64encode(value.tobytes(order='C')).decode('ascii')}
    if isinstance(value, np.generic):
        return {'type': 'numpy_scalar', 'array': _encode(np.asarray(value))}
    if type(value) in (str, int, float, bool) or value is None:
        return value
    if isinstance(value, bytes):
        return {'type': 'bytes', 'data': base64.b64encode(value).decode('ascii')}
    if isinstance(value, (tuple, list)):
        return {'type': 'tuple' if isinstance(value, tuple) else 'list',
                'items': [_encode(item) for item in value]}
    if isinstance(value, dict):
        return {'type': 'dict', 'items': [[_encode(k), _encode(v)] for k, v in value.items()]}
    # get_object_pose explicitly publishes the complete Open3D OBB, not just
    # its center. Transfer its numeric state; never deserialize Python classes.
    import open3d as o3d
    if isinstance(value, o3d.geometry.OrientedBoundingBox):
        return {'type': 'oriented_box', 'center': _encode(value.center),
                'rotation': _encode(value.R), 'extent': _encode(value.extent),
                'color': _encode(value.color)}
    raise TypeError(f'Unsupported robot API value: {type(value).__name__}')


def _decode(value):
    import numpy as np
    if type(value) in (str, int, float, bool) or value is None:
        return value
    kind = value['type']
    if kind == 'array':
        dtype = np.dtype(value['dtype'])
        if dtype.hasobject or dtype.fields:
            raise TypeError('Robot API arrays must have a plain numeric dtype')
        # Copy gives the policy the same writable arrays as the local API.
        return np.frombuffer(base64.b64decode(value['data'], validate=True), dtype=dtype).reshape(value['shape']).copy()
    if kind == 'bytes':
        return base64.b64decode(value['data'], validate=True)
    if kind == 'numpy_scalar':
        return _decode(value['array'])[()]
    if kind in ('tuple', 'list'):
        items = [_decode(item) for item in value['items']]
        return tuple(items) if kind == 'tuple' else items
    if kind == 'dict':
        return {_decode(k): _decode(v) for k, v in value['items']}
    if kind == 'oriented_box':
        import open3d as o3d
        box = o3d.geometry.OrientedBoundingBox(_decode(value['center']),
            _decode(value['rotation']), _decode(value['extent']))
        box.color = _decode(value['color'])
        return box
    raise ValueError(f'Unknown robot API value type: {kind}')


class Channel:
    """Framed JSON with incremental reads so the policy watchdog stays active."""
    def __init__(self, connection):
        self.connection = connection
        self.pending = bytearray()
        self.write_lock = threading.Lock()

    def send(self, message):
        payload = json.dumps(message, ensure_ascii=False).encode('utf-8')
        with self.write_lock:
            self.connection.sendall(struct.pack('!Q', len(payload)) + payload)

    def receive(self, check=lambda: None, output=None):
        while True:
            check()
            if len(self.pending) >= 8:
                length = struct.unpack('!Q', self.pending[:8])[0]
                if len(self.pending) >= 8 + length:
                    payload = bytes(self.pending[8:8 + length])
                    del self.pending[:8 + length]
                    return json.loads(payload)
            readers = [self.connection] + ([output] if output is not None else [])
            ready, _, _ = select.select(readers, [], [], 0.1)
            if output is not None and output in ready:
                chunk = os.read(output.fileno(), 65536)
                if chunk:
                    sys.stderr.write(chunk.decode('utf-8', errors='replace'))
                    sys.stderr.flush()
                else:
                    output = None
            if self.connection in ready:
                chunk = self.connection.recv(65536)
                if not chunk:
                    raise EOFError('Isolated policy interpreter exited')
                self.pending.extend(chunk)


class _Tee(io.TextIOBase):
    def __init__(self, console, buffer):
        self.console, self.buffer = console, buffer

    def write(self, text):
        self.console.write(text)
        self.console.flush()
        return self.buffer.write(text)


class PublicPolicyExecutionMixin:
    """One public-API execution boundary, with globals retained within a trial.

    Subclasses supply their existing timeout check/API wrapper. A multi-turn
    method keeps this interpreter across turns; reset always discards it.
    """

    manages_policy_execution_activity = True
    def close_policy_process(self):
        process = getattr(self, '_policy_process', None)
        if process is not None:
            process.close()
        self._policy_process = None

    def _init_exec_globals(self):
        self.close_policy_process()
        self._exec_globals = {'INPUTS': {}}
        self.last_execution_output = {}

    def reset(self, *, seed=None, options=None):
        self.close_policy_process()
        result = super().reset(seed=seed, options=options)
        for api in self._apis.values():
            if hasattr(api, 'get_trace_logger'):
                api.get_trace_logger().reset()
        return result

    def _exec_user_code(self, code):
        self.last_execution_output = {}
        self._check_policy_execution()
        if self._policy_process is None:
            self._policy_process = PolicyProcess(
                getattr(self, 'execution_directory', None),
                getattr(self, 'import_directory', None),
                task_tmp=getattr(self, 'execution_task_tmp', None),
                public_directory=Path(os.environ['ROBOLAB_PUBLIC_OUTPUT_DIR'])
                    if 'ROBOLAB_PUBLIC_OUTPUT_DIR' in os.environ else None)
        functions = {name: self._policy_api_function(fn)
                     for api in self._apis.values() for name, fn in api.functions().items()}
        if os.environ.get('ROBOLAB_TRIAL_RECEIPT'):
            from robolab.benchmark.frozen_skills import active
            if active and active.doc:
                functions.update(list_skills=active.list_skills,read_skill=active.read_skill)
        # Namespace/interpreter startup and observation capture are framework
        # preparation, before any submitted policy code can execute.
        try:
            self._policy_process.prepare(self._check_policy_execution)
            observation = self._get_observation()
            inputs = self._exec_globals['INPUTS']
            monitor = trial_monitor.get()
            if monitor is not None:
                functions, observation, inputs = monitor.bind(functions, observation, inputs, self)
        except BaseException:
            self.close_policy_process()
            raise
        activity = getattr(self, 'policy_execution_activity', None)
        self.low_level_env.set_execution_check(self._check_policy_execution)
        if activity is not None:
            activity(True)
        try:
            result = self._policy_process.execute(code, observation,
                inputs, functions, self._check_policy_execution,
                self.last_execution_output,
                task_completed=getattr(self.low_level_env, 'policy_task_completed', None))
            self._check_policy_execution()
            return result
        finally:
            monitor = trial_monitor.get()
            if monitor is not None:
                monitor.begin_finalization()
            if activity is not None:
                activity(False)
            self.low_level_env.set_execution_check(None)
            if self._policy_process is not None and self._policy_process.process is None:
                self._policy_process = None

    def close(self):
        self.close_policy_process()
        return super().close()


class PolicyProcess:
    def __init__(self, workspace: Path | None, import_directory: Path | None, *, task_tmp: Path | None,
                 public_directory: Path | None = None, owner_role="policy"):
        from robolab.benchmark.readonly_evidence import reference_bindings
        from robolab.benchmark.workspace_tools import _sandbox_directory, _tool_environment
        runtime_directory = os.environ.get('ROBOLAB_POLICY_RUNTIME_DIR')
        self.sandbox = _sandbox_directory(parent=Path(runtime_directory) if runtime_directory else None)
        self.empty_workspace = None
        self.owned_tmp = None
        self.process = None
        self.channel = None
        self.ready = False
        self._started = False
        self._forced = False
        self._namespace_kill_requested = False
        self._stopped = threading.Event()
        self._confirmed = False
        self._closing = False
        self._reaper = None
        self._returncode = None
        self._launcher_pid = None
        self._close_error = None
        monitor = trial_monitor.get()
        if monitor is not None:
            monitor.register_process(self, owner_role)
        try:
            if task_tmp is None:
                self.owned_tmp = tempfile.TemporaryDirectory(prefix='policy-tmp-', dir=Path(self.sandbox.name).parent)
                task_tmp = Path(self.owned_tmp.name)
            if workspace is None:
                self.empty_workspace = tempfile.TemporaryDirectory(prefix='aspire-policy-', dir=task_tmp)
                workspace = Path(self.empty_workspace.name)
                for name in ('inputs', 'outputs', 'evidence'):
                    (workspace / name).mkdir()
            workspace = workspace.absolute()
            references = reference_bindings(workspace)
            if public_directory is not None:
                public_directory = public_directory.resolve()
                if public_directory.is_relative_to(task_tmp.resolve()) or public_directory.is_relative_to(workspace.resolve()):
                    raise ValueError('Simulator artifact storage must be outside writable policy files')
                public_directory.mkdir(parents=True, exist_ok=True)
                references[public_directory] = public_directory
            # Frozen replay workspaces use precisely these two controller-owned
            # links. Their contents stay immutable and are never copied per call.
            for name in ('inputs', 'evidence'):
                path = workspace / name
                if path.is_symlink():
                    references[path.resolve()] = path.resolve()
            bindings = {workspace: workspace, **references}
            writable = [Path('/tmp'), Path('/dev/shm')]
            for name in ('outputs', 'working'):
                path = workspace / name
                if path.is_dir():
                    bindings[path] = path
                    writable.append(path)
            readonly = [workspace, *references]
            # The diagnostic interpreter has the robot RPC, not the Actor's
            # scheduling RPC. Otherwise it could recursively replay itself.
            replay_socket = workspace / 'inputs/.replay.sock'
            if replay_socket.exists():
                mask = Path(self.sandbox.name) / 'replay-disabled'
                mask.touch()
                bindings[replay_socket] = mask
                readonly.append(replay_socket)
            environment = _tool_environment(workspace, temporary_directory=Path('/tmp/scratch'))
            parent, child = socket.socketpair()
            self.channel = Channel(parent)
            try:
                self.process = subprocess.Popen(
                    [sys.executable, '-B', '-m', 'robolab.benchmark.policy_execution',
                     '--channel', str(child.fileno()), '--parent-pid', str(os.getpid())], pass_fds=(child.fileno(),),
                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    env=environment, cwd='/', close_fds=True)
            finally:
                child.close()
            self._started = True
            self._launcher_pid = self.process.pid
            self.channel.send({'native_ls': os.environ.get("ROBOLAB_NATIVE_LS"), 'workspace': str(workspace), 'imports': str(import_directory) if import_directory else None,
                               'task_tmp': str(task_tmp), 'sandbox': self.sandbox.name,
                               'bindings': {str(k): str(v) for k, v in bindings.items()},
                               'readonly': list(map(str, readonly)), 'writable': list(map(str, writable))})
            atexit.register(self.close)
        except BaseException:
            self.close()
            raise

    def prepare(self, check):
        """Finish interpreter isolation before the policy execution clock starts."""
        if self.ready:
            return
        try:
            initialized = self.channel.receive(check, self.process.stdout)
            if initialized.get('kind') != 'ready':
                raise RuntimeError('Invalid policy interpreter initialization response')
            self.ready = True
        except BaseException:
            self.close()
            raise

    def execute(self, code, observation, inputs, functions, check, output, *, task_completed=None):
        stdout, stderr = io.StringIO(), io.StringIO()
        try:
            self.prepare(check)
            from robolab.benchmark import skill_evidence as evidence
            directory=evidence.current_trial()
            trace={}
            if directory:
                block=evidence.start_block(directory,code)
                trace['block']=block
                if os.environ.get('ROBOLAB_TRIAL_RECEIPT'):
                    from robolab.benchmark.frozen_skills import active
                    trace['bridge']=active.bridge
            self.channel.send({'kind': 'execute', **trace, 'code': code, 'obs': _encode(observation),
                               'inputs': _encode(inputs), 'functions': list(functions)})
            while True:
                message = self.channel.receive(check, self.process.stdout)
                if directory and message['kind'] in ('call','finished','skill'):
                    evidence.hits(directory,block,message,'complete' if message['kind']=='finished' else 'partial')
                    if message['kind']=='skill':
                        evidence.call_event(directory,block,message,message['event'])
                        continue
                    if message['kind']=='call':
                        evidence.call_event(directory,block,message,'invoked',
                            arguments=evidence.key([message['args'],message['kwargs']]))
                if message['kind'] == 'call':
                    try:
                        name = message['name']
                        if name not in functions:
                            raise PermissionError(f'Robot API is not published: {name}')
                        with contextlib.redirect_stdout(_Tee(sys.stdout, stdout)), contextlib.redirect_stderr(_Tee(sys.stderr, stderr)):
                            result = functions[name](*_decode(message['args']), **_decode(message['kwargs']))
                    except Exception as exc:
                        base = next(cls.__name__ for cls in type(exc).__mro__
                                    if cls.__module__ == 'builtins' and issubclass(cls, Exception))
                        response = {'ok': False, 'error_type': type(exc).__name__,
                                    'error_base': base, 'error_args': _encode(exc.args)}
                    else:
                        # A broken transport contract is an execution-layer
                        # failure, not a robot API error the policy can swallow.
                        response = {'ok': True, 'value': _encode(result)}
                    if directory:
                        evidence.call_event(directory,block,message,'returned' if response['ok'] else 'raised',
                            response_sha256=evidence.key(response),error=response.get('error_type'))
                    if task_completed is not None and task_completed():
                        if directory:
                            evidence.hits(directory,block,{},'terminal')
                        # A terminal scene cannot advance. Stop the isolated
                        # program before it can spend the remaining budget on
                        # read-only queries or catch motion-disabled errors.
                        check()
                        self.close()
                        return {'ok': True, 'stdout': stdout.getvalue(), 'stderr': stderr.getvalue()}
                    self.channel.send(response)
                elif message['kind'] == 'stream':
                    target, console = (stdout, sys.stdout) if message['stream'] == 'stdout' else (stderr, sys.stderr)
                    target.write(message['text'])
                    console.write(message['text'])
                    console.flush()
                elif message['kind'] == 'finished':
                    check()
                    return {'ok': message['ok'], 'stdout': stdout.getvalue(), 'stderr': stderr.getvalue()}
                else:
                    raise ValueError('Unexpected policy interpreter message')
        except EOFError:
            ready = self.ready
            self.close()
            if not ready:
                raise RuntimeError('Policy interpreter failed before namespace initialization')
            message = 'Policy interpreter exited without completing the submitted Python code\n'
            stderr.write(message)
            sys.stderr.write(message)
            return {'ok': False, 'stdout': stdout.getvalue(), 'stderr': stderr.getvalue()}
        except BaseException:
            self.close()
            raise
        finally:
            output.update(stdout=stdout.getvalue(), stderr=stderr.getvalue())

    def stop_receipt(self):
        return dict(process_tree_stopped=self._confirmed, launcher_pid=self._launcher_pid,
                    returncode=self._returncode, namespace_ready=self.ready, forced_launcher_kill=self._forced,
                    namespace_kill_requested=self._namespace_kill_requested,
                    reaper_pending=bool(self._reaper and self._reaper.is_alive()), error=self._close_error,
                    resources_retained=not self._confirmed)

    def wait_stopped(self, timeout=0):
        self._stopped.wait(timeout)
        return self.stop_receipt()

    def close(self):
        """Idempotent bounded close, retaining the handle even after reaper handoff.

        A normal launcher exit follows waitpid(namespace PID 1). Once ready,
        close terminates that namespace through the still-waiting launcher;
        untrusted Python finalizers must not consume the namespace exit wait.
        Killing the launcher only requests PDEATHSIG, not a subtree stop proof.
        A ready namespace may still be in kernel exit after the bounded wait;
        retain its launcher in the existing reaper so the trial owner can
        confirm exit within the original result-finalization deadline.
        Bootstrap failures retain the original 5+1 second close limits.
        Keep RPC open through the stop wait: EOF must not start interpreter
        finalization before the namespace termination request is delivered.
        """
        if self._closing:
            return self.stop_receipt()
        self._closing = True
        atexit.unregister(self.close)
        process = self.process
        channel = self.channel
        resources = (self.sandbox, self.empty_workspace, self.owned_tmp)
        for resource in resources:
            if resource is not None:
                resource._finalizer.detach()

        def settle():
            try:
                if process is not None:
                    self._returncode = process.wait()
                    if process.stdout is not None:
                        process.stdout.close()
                if channel is not None:
                    channel.connection.close()
                    self.channel = None
                self._confirmed = not self._started or (not self._forced and self._returncode is not None and self._returncode >= 0)
                if self._confirmed:
                    for resource in resources:
                        if resource is not None:
                            resource.cleanup()
                    self.process = None
                    self.empty_workspace = self.owned_tmp = None
                else:
                    # Do not let TemporaryDirectory GC delete files still in
                    # use by namespace teardown. The service owns retirement.
                    for resource in resources:
                        if resource is not None:
                            resource._finalizer.detach()
            except Exception as exc:
                self._close_error = f"{type(exc).__name__}: {exc}"
                self._confirmed = False
            finally:
                self._stopped.set()

        if process is not None and process.poll() is None:
            if self.ready:
                from .landlock_exec import NAMESPACE_KILL_SIGNAL
                self._namespace_kill_requested = True
                try:process.send_signal(NAMESPACE_KILL_SIGNAL)
                except ProcessLookupError:pass
            else:
                process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                if not self.ready:
                    self._forced = True
                    process.kill()
                    try:
                        process.wait(timeout=1)
                    except subprocess.TimeoutExpired:
                        pass
                    else:
                        settle()
                        return self.stop_receipt()
                self._reaper = threading.Thread(target=settle, daemon=True, name='policy-process-reaper')
                self._reaper.start()
                return self.stop_receipt()
        settle()
        return self.stop_receipt()


def _serve(channel, config):
    from robolab.benchmark.policy_trace import Trace,bridge
    trace=None
    from robolab.benchmark.landlock_exec import enter_task_tmp, _install_policy
    workspace = Path(config['workspace'])
    bindings = {Path(k): Path(v) for k, v in config['bindings'].items()}
    readonly = tuple(map(Path, config['readonly']))
    enter_task_tmp(Path(config['task_tmp']), bindings, readonly=readonly, actor_root=Path(config['sandbox']),
                   native_ls=Path(config['native_ls']) if config.get('native_ls') else None)
    Path('/tmp/scratch').mkdir(exist_ok=True)
    _install_policy(workspace, private_rw_roots=tuple(map(Path, config['writable'])), read_only_roots=readonly)
    os.environ.pop('PYTHONPATH', None)
    os.chdir(workspace)
    # The bootstrap checkout must not remain on Python's import search path.
    sys.path[:] = [p for p in sys.path if p and not Path(p).resolve().is_relative_to(Path(__file__).resolve().parents[2])]
    # Load the wire types and their dependencies before adding policy imports.
    # In particular Open3D -> IPython -> pdb imports the standard-library code
    # module; a frozen policy named code.py must not be executed as that module.
    for module in ('numpy', 'open3d'):
        importlib.import_module(module)
    import random
    import numpy as np
    # Reset once per interpreter/episode, never between CaP-X code turns.
    random.seed(0)
    np.random.seed(0)
    sys.path.insert(0, str(workspace))
    if config['imports']:
        sys.path.insert(0, config['imports'])
    execution_path = sys.path[:]
    namespace = {'__name__': '__main__', 'INPUTS': {}, 'RESULT': None}
    initialized = False
    channel.send({'kind': 'ready'})
    api_lock = threading.Lock()
    exceptions = {}

    class Stream(io.TextIOBase):
        def __init__(self, name):
            self.name = name
        def write(self, text):
            if text:
                channel.send({'kind': 'stream', 'stream': self.name, 'text': text})
            return len(text)
        def flush(self):
            pass

    def proxy(name):
        def call(*args, **kwargs):
            with api_lock:
                channel.send({'kind': 'call', **(trace.message() if trace else {}), 'name': name, 'args': _encode(args), 'kwargs': _encode(kwargs)})
                response = channel.receive()
            if response['ok']:
                return _decode(response['value'])
            error_name = response['error_type']
            if error_name not in exceptions:
                base = getattr(builtins, response['error_base'])
                exceptions[error_name] = base if error_name == base.__name__ else type(error_name, (base,), {})
            raise exceptions[error_name](*_decode(response['error_args']))
        call.__name__ = name
        return call

    while True:
        request = channel.receive()
        if request['kind'] != 'execute':
            raise ValueError('Expected policy execution request')
        namespace['obs'] = _decode(request['obs'])
        if not initialized:
            namespace['INPUTS'] = _decode(request['inputs'])
            initialized = True
        for name in request['functions']:
            namespace[name] = proxy(name)
        ok = True
        sys.path[:] = execution_path
        sys.dont_write_bytecode = True
        with contextlib.chdir(workspace), contextlib.redirect_stdout(Stream('stdout')), contextlib.redirect_stderr(Stream('stderr')):
            try:
                if 'block' in request:
                    if trace is None:
                        trace=Trace(workspace,config['imports'])
                        if request.get('bridge'):
                            namespace['call_skill']=bridge(request['bridge'],namespace,trace,channel.send)
                    elif request.get('bridge'):
                        namespace['call_skill'].prepare()
                    sys.settrace(trace.trace)
                    try:
                        exec(compile(request['code'],request['block'],'exec'),namespace,namespace)
                    finally:
                        sys.settrace(None)
                else:
                    exec(request['code'], namespace, namespace)
            except BaseException:
                ok = False
                traceback.print_exc()
            finally:
                sys.path[:] = execution_path
        # RESULT (including user classes) remains in the interpreter. ASPIRE's
        # trial contract consumes only execution status and captured text.
        channel.send({'kind': 'finished', 'ok': ok, 'hits': trace.drain() if trace else {}})


def main():
    import ctypes
    import signal
    parser = argparse.ArgumentParser()
    parser.add_argument('--channel', type=int, required=True)
    parser.add_argument('--parent-pid', type=int, required=True)
    args = parser.parse_args()
    # EOF only stops an idle interpreter. An executing policy may never read
    # the socket again; tie the launcher to the simulator's actual lifetime.
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(1, signal.SIGKILL, 0, 0, 0) != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))
    if os.getppid() != args.parent_pid:
        return
    channel = Channel(socket.socket(fileno=args.channel))
    _serve(channel, channel.receive())


if __name__ == '__main__':
    main()
