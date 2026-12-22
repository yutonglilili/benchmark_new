"""ASPIRE trial execution and resource ownership; no research or model calls."""
from __future__ import annotations
import atexit
import concurrent.futures
import errno
import hashlib
import json
import math
import os
from pathlib import Path
import queue
import re
import selectors
import signal
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, NamedTuple
from robolab.benchmark.evaluation_selection import policy_rank
from robolab.benchmark.cuda_mps import gpu_environment, MAP_KEY, terminate_mps_client, MpsClientTerminationError, ensure_mps_available, register_mps_client, stop_quarantined_mps
from robolab.benchmark.readonly_evidence import reference_bindings, snapshot_path_resolver, validate_program_context
from robolab.benchmark.unified import source_manifest_sha256

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "policies/ASPIRE/aspire/sim/scripts/lift2/run_frozen_program.py"

TRIAL_PATTERN = re.compile(
    r"^trial_(?P<trial>\d+)_sandboxrc_(?P<sandbox>-?\d+)_"
    r"reward_(?P<reward>-?\d+(?:\.\d+)?)_taskcompleted_(?P<completed>[01])$"
)
PERSISTENT_RESULT_PREFIX = "__ROBOLAB_PERSISTENT_RESULT__="
PERSISTENT_EVENT_PREFIX = "__ROBOLAB_PERSISTENT_EVENT__="
class ResidentResources(NamedTuple):
    runtime: tempfile.TemporaryDirectory[str] | None
    mps_record: dict | None


_RESIDENT_PROCESSES: dict[subprocess.Popen[str], ResidentResources] = {}
_RESIDENT_LOCK = threading.Lock()


def _release_resident_resources(process, runtime) -> None:
    for pipe in (process.stdin, process.stdout, process.stderr):
        if pipe is not None:
            pipe.close()
    if runtime is not None:
        runtime.cleanup()


def _defer_resident_cleanup(process, runtime) -> dict:
    # A killed process may still be inside native/kernel teardown. Keep its
    # namespace files until reaping finishes, without blocking the task slot.
    # If this launcher exits first, leave those files for later inspection.
    finalizer = getattr(runtime, '_finalizer', None)
    if finalizer is not None:
        finalizer.detach()

    # A small handle on the existing owner, not another cleanup service. The
    # receipt lives outside the temporary jail that the original reaper frees.
    state = dict(owner_pid=os.getpid(), resident_pid=process.pid, started_at=time.time(),
                 pending=True, resources_released=False)
    folder = getattr(runtime, 'name', None)
    receipt = Path(folder).parent / 'resident-cleanup' / f'{process.pid}.json' if isinstance(folder,str) else None
    def record():
        if receipt is not None:
            try:
                write_json(receipt,state)
            except OSError as exc:
                # Retain the handle and complete wait/release even if a
                # diagnostic filesystem write fails.
                state['receipt_error'] = f'{type(exc).__name__}: {exc}'
    process._resident_cleanup = state
    record()

    def reap():
        try:
            try:
                process.communicate()
            except BaseException as exc:
                state['error'] = f'{type(exc).__name__}: {exc}'
            # A broken pipe is not process exit. Keep the original blocking
            # wait owner even when diagnostic output cannot be drained.
            process.wait()
            _release_resident_resources(process, runtime)
            state['resources_released'] = True
        except BaseException as exc:
            state['error'] = f'{type(exc).__name__}: {exc}'
        finally:
            state.update(pending=False, completed_at=time.time(), returncode=process.returncode)
            record()

    process._resident_cleanup_thread = threading.Thread(target=reap, name=f'resident-cleanup-{process.pid}', daemon=True)
    process._resident_cleanup_thread.start()
    return state


# Shared by the resident supervisor and Ours' writer finalization deadline.
_POLICY_RESULT_GRACE_SECONDS = 600
_RESIDENT_STARTUP_TIMEOUT_SECONDS = 600
# Reuse immutable copies across revisions while a campaign is running. Keys
# include the exact source contents; mutable Actor files are never
# themselves hardlinked into published snapshots.
_FROZEN_FILES: dict[tuple, Path] = {}


def _copy_snapshot_tree(source, destination, resolve, copy_file, *, ignore=(), ancestors=()):
    source = resolve(source)
    if source in ancestors:
        raise OSError(errno.ELOOP, 'Directory symlink cycle in snapshot', str(source))
    destination.mkdir()
    for child in source.iterdir():
        if child.name in ignore:
            continue
        resolved = resolve(child) if child.is_symlink() else child
        target = destination / child.name
        if resolved.is_dir():
            _copy_snapshot_tree(resolved, target, resolve, copy_file,
                                ignore=ignore, ancestors=(*ancestors, source))
        else:
            copy_file(resolved, target)
    shutil.copystat(source, destination)


def freeze(source: Path, destination: Path, *, snapshot: Path | None = None) -> Path:
    """A published version is immutable; do not overwrite an evaluated program."""
    workspace = next((p for p in source.parents if (p / 'inputs').is_dir() and (p / 'outputs').is_dir()), None)
    resolve = snapshot_path_resolver(workspace) if workspace is not None else None
    content = (resolve(source) if resolve else source).read_bytes()
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and destination.read_bytes() != content:
        raise ValueError(f'Published code changed: {destination}')
    origin = source.with_name(source.name + '.context.json')
    if resolve:
        origin = resolve(origin)
    context = json.loads(origin.read_text()) if origin.exists() else None
    if context is not None and workspace is not None:
        context = validate_program_context(workspace, context)
    if context is None and workspace is not None:
        # Mutable Actor files are copied once per revision/population. Published
        # evidence is immutable (publication replaces files, never edits them),
        # so its read-only data can be retained without recopying image arrays.
        snapshot = snapshot or destination.parent / 'workspace'
        if not snapshot.exists():
            temporary = snapshot.with_name(snapshot.name + '.tmp')
            if temporary.exists():
                for path in (temporary, *temporary.rglob('*')):
                    if path.is_dir() and not path.is_symlink():
                        path.chmod(path.stat().st_mode | 0o700)
                shutil.rmtree(temporary)
            temporary.mkdir(parents=True)
            copied_files = {}
            for name in ('inputs', 'outputs', 'evidence'):
                if not (workspace / name).exists():
                    continue
                def copy_file(src, dst):
                    if name == 'evidence' and not Path(src).stat().st_mode & 0o222:
                        return os.link(src, dst)
                    info = Path(src).stat()
                    # Timestamp granularity can hide same-size edits made in
                    # one clock tick. Version identity must come from bytes.
                    with Path(src).open('rb') as stream:
                        content_sha256 = hashlib.file_digest(stream, 'sha256').hexdigest()
                    key = (str(src), info.st_mode, content_sha256)
                    frozen = _FROZEN_FILES.get(key)
                    if frozen is not None and frozen.is_file():
                        os.link(frozen, dst)
                    else:
                        shutil.copy2(src, dst)
                    copied_files[key] = Path(dst).relative_to(temporary)
                _copy_snapshot_tree(workspace / name, temporary / name, resolve, copy_file,
                                    ignore=('__pycache__', '.bash', '.replay.sock'))
            for path in temporary.rglob('*'):
                path.chmod(path.stat().st_mode & 0o555)
            temporary.chmod(0o555)
            temporary.replace(snapshot)
            _FROZEN_FILES.update({key: snapshot / relative for key, relative in copied_files.items()})
        directory = source.parent.resolve()
        if directory.is_relative_to(workspace.resolve()):
            directory = snapshot.resolve() / directory.relative_to(workspace.resolve())
        context = {'working_directory': str(snapshot.resolve()), 'import_directory': str(directory)}
    if context is not None:
        target = destination.with_name(destination.name + '.context.json')
        if target.exists() and json.loads(target.read_text()) != context:
            raise ValueError(f'Published execution context changed: {target}')
        if not target.exists():
            write_json(target, context)
            target.chmod(0o444)
    if not destination.exists():
        temporary = destination.with_name(destination.name + '.tmp')
        temporary.write_bytes(content)
        temporary.chmod(0o444)
        temporary.replace(destination)
    return destination


def prepare_program_files(source: Path, destination: Path) -> None:
    """Share frozen inputs/evidence; copy writable files for each replay.

    The two directory links refer to the saved version, never the live Actor
    workspace. This avoids rebuilding its accumulated evidence tree per seed.
    Output files retain independent inodes and normal writable paths.
    """
    destination.mkdir(parents=True, exist_ok=True)
    for child in source.iterdir():
        target = destination / child.name
        if child.name in ('inputs', 'evidence') and child.is_dir():
            target.symlink_to(child.resolve(), target_is_directory=True)
        elif child.is_dir():
            shutil.copytree(child, target)
            for path in (target, *target.rglob('*')):
                if path.is_dir():
                    path.chmod(path.stat().st_mode | 0o700)
                else:
                    path.chmod(path.stat().st_mode | 0o600)
        else:
            shutil.copy2(child, target)
            target.chmod(target.stat().st_mode | 0o600)



class ResidentInfrastructureError(RuntimeError):
    """The resident cannot provide a valid simulation result."""


class ResidentInfrastructureTimeout(ResidentInfrastructureError):
    """Startup or result delivery exceeded its original deadline."""


class ResidentReplayExecutor:
    """One reusable Isaac process owned by one candidate worker thread."""

    def __init__(self, *, cwd: Path, task_tmp: Path, gpu_id: str | None = None, cancel_event=None, module="policies.aspire_family.persistent_evaluate") -> None:
        self.cancelled = cancel_event
        self.cwd = cwd
        self.gpu_id = gpu_id
        self.module = module
        self.task_tmp = task_tmp.resolve()
        self.task_tmp.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.process: subprocess.Popen[str] | None = None
        self._retirement_failed = False

    def _start(self) -> subprocess.Popen[str]:
        ensure_mps_available(self.gpu_id)
        if self._retirement_failed:
            raise ResidentInfrastructureError("Resident MPS retirement failed; refusing to reuse its GPU client")
        if self.process is not None and self.process.poll() is None:
            return self.process
        if self.process is not None:
            self.close(force=True)
        with _RESIDENT_LOCK:
            if self.cancelled is not None and self.cancelled.is_set():
                raise InterruptedError("Campaign cancelled")
            from robolab.benchmark.workspace_tools import _sandbox_directory
            runtime = _sandbox_directory()
            environment = dict(os.environ, ROBOLAB_POLICY_RUNTIME_DIR=runtime.name)
            from robolab.eval.runtime_setup import NUMERIC_ENVIRONMENT
            environment.update(NUMERIC_ENVIRONMENT)
            if self.gpu_id is not None:
                environment = gpu_environment(environment, self.gpu_id)
            try:
                self.process = subprocess.Popen(
                    [sys.executable, "-m", self.module, '--task-tmp', str(self.task_tmp)],
                    cwd=self.cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, text=True, bufsize=1,
                    start_new_session=True, env=environment,
                )
            except BaseException:
                runtime.cleanup()
                raise
            mapping = json.loads(environment.get(MAP_KEY, '{}'))
            record = next((v for v in mapping.values()
                           if v['uuid'] == environment.get('CUDA_VISIBLE_DEVICES')), None)
            _RESIDENT_PROCESSES[self.process] = ResidentResources(runtime, record)
        try:
            register_mps_client(self.process.pid, record)
        except BaseException:
            self.close(force=True)
            raise
        return self.process

    def close(self, *, force: bool = False) -> None:
        process = self.process
        self.process = None
        if process is None:
            return
        with _RESIDENT_LOCK:
            resources = _RESIDENT_PROCESSES.pop(process, None)
        if resources is None:
            return  # campaign cleanup already owns this process
        runtime, mps_record = resources
        retained = False
        try:
            if process.poll() is not None:
                # ``poll`` only observes that the child exited; it does not
                # reap it.  Calling ``close`` after a normal resident exit
                # used to return here and leave a zombie child under the
                # benchmark parent.  Drain any final diagnostics and wait so
                # every completed resident is removed from the process table.
                process.communicate()
                return
            if force:
                # Cancel through the native owner before retiring its CUDA
                # contexts. terminate_client against a still-running Kit
                # bypasses policy/evidence cleanup and can block MPS itself.
                try:
                    process.send_signal(signal.SIGINT)
                except ProcessLookupError:
                    pass
            if force or process.stdin is not None:
                try:
                    # Closing stdin requests native teardown. Drain its diagnostic
                    # output while waiting: an unread PIPE can block normal exit.
                    # Let a healthy Kit finish releasing CUDA before using
                    # MPS terminate_client, which can stall during teardown.
                    process.communicate(timeout=10 if force else 60)
                    return
                except subprocess.TimeoutExpired:
                    pass
            try:
                terminate_mps_client(process.pid, mps_record)
            except MpsClientTerminationError as primary:
                self._retirement_failed = True
                try:
                    stop_quarantined_mps(mps_record)
                except BaseException as cleanup:
                    primary.add_note('original cohort cleanup: '+repr(cleanup))
                else:
                    # Preserve the infrastructure error, but let the original
                    # supervisor reap the now-stopped CUDA client and subtree.
                    if process.poll() is None:
                        try: os.killpg(process.pid,signal.SIGKILL)
                        except ProcessLookupError: pass
                    process.communicate(timeout=10)
                    raise
                retained = True
                self._retirement_failed = True
                self.process = process
                with _RESIDENT_LOCK:
                    _RESIDENT_PROCESSES[process] = resources
                # Keep the jail and ownership evidence alive for recovery.
                finalizer = getattr(runtime, '_finalizer', None)
                if finalizer is not None:
                    finalizer.detach()
                raise
            try:
                os.killpg(process.pid, signal.SIGKILL if force else signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                process.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                try:
                    process.communicate(timeout=1)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            if not retained:
                if process.poll() is None:
                    self._resident_cleanup_state = _defer_resident_cleanup(process, runtime)
                else:
                    _release_resident_resources(process, runtime)

    def run(
        self,
        command: list[str],
        *,
        log,
        timeout_seconds: int,
        startup_timeout_seconds: int = _RESIDENT_STARTUP_TIMEOUT_SECONDS,
    ) -> subprocess.CompletedProcess[str]:
        self.failure_phase = None
        request_id = hashlib.sha256(
            (json.dumps(command) + str(time.time_ns())).encode()
        ).hexdigest()
        request = {
            "request_id": request_id,
            "command": command,
        }
        recycled = False
        while True:
            process = self._start()
            startup_deadline = time.monotonic() + max(
                1, int(startup_timeout_seconds)
            )
            policy_deadline: float | None = None
            policy_remaining = float(max(1, int(timeout_seconds)))
            policy_active_since: float | None = None
            activity_events = False
            cancellation_requested = False
            external_cancel_deadline = None
            assert process.stdin is not None and process.stdout is not None
            try:
                process.stdin.write(json.dumps(request, sort_keys=True) + "\n")
                process.stdin.flush()
            except BrokenPipeError:
                self.close(force=True)
                if recycled:
                    return subprocess.CompletedProcess(command, 1)
                recycled = True
                continue
            selector = selectors.DefaultSelector()
            selector.register(process.stdout, selectors.EVENT_READ)
            stdout_buffer = bytearray()
            response: dict[str, Any] | None = None
            trial_started = False
            preparation_phase = 'request_sent'
            try:
                while response is None:
                    if (external_cancel_deadline is None and self.cancelled is not None
                            and self.cancelled.is_set()):
                        # Let the native trial owner stop policy writers and seal
                        # frozen evidence before retiring its CUDA context. The
                        # existing result grace bounds this, without resetting it.
                        external_cancel_deadline = time.monotonic() + _POLICY_RESULT_GRACE_SECONDS
                        log.write(PERSISTENT_EVENT_PREFIX + json.dumps(dict(
                            request_id=request_id, event='supervisor_external_cancel_requested',
                            time=time.time(), pid=process.pid), sort_keys=True) + '\n')
                        log.flush()
                        try:
                            process.send_signal(signal.SIGINT)
                        except ProcessLookupError:
                            pass
                    deadline = (
                        startup_deadline
                        if policy_deadline is None
                        else policy_deadline
                    )
                    if external_cancel_deadline is not None:
                        deadline = min(deadline, external_cancel_deadline)
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        active_timeout = policy_active_since is not None or (
                            trial_started and not activity_events
                        )
                        if active_timeout and activity_events and not cancellation_requested:
                            # Cancel the policy, not its simulator/artifact writer.
                            # The child's synchronous RPC/physics checks enforce
                            # the same execution budget. Finalization is separate.
                            log.write(PERSISTENT_EVENT_PREFIX + json.dumps({
                                'request_id': request_id,
                                'event': 'supervisor_policy_cancel_requested',
                                'time': time.time(), 'pid': process.pid,
                                'policy_limit_seconds': timeout_seconds,
                            }, sort_keys=True) + '\n')
                            log.flush()
                            try:
                                process.send_signal(signal.SIGUSR2)
                            except ProcessLookupError:
                                pass
                            cancellation_requested = True
                            policy_deadline = time.monotonic() + _POLICY_RESULT_GRACE_SECONDS
                            continue
                        log.write(PERSISTENT_EVENT_PREFIX + json.dumps({
                            'request_id': request_id,
                            'event': 'supervisor_finalization_deadline' if cancellation_requested else 'supervisor_policy_deadline' if active_timeout else 'supervisor_infrastructure_deadline',
                            'time': time.time(), 'pid': process.pid,
                            'policy_limit_seconds': timeout_seconds,
                            'last_phase': preparation_phase,
                        }, sort_keys=True) + '\n')
                        log.flush()
                        if process.poll() is None:
                            # Preserve the actual blocking stack before cleanup;
                            # either startup or result delivery has already
                            # exceeded its deadline. Do not reset that deadline.
                            try:
                                process.send_signal(signal.SIGUSR1)
                            except ProcessLookupError:
                                pass
                            # An active policy has no diagnostic grace: stop its
                            # resident immediately at the execution deadline.
                            diagnostic_deadline = time.monotonic() + (0 if active_timeout else .5)
                            while time.monotonic() < diagnostic_deadline:
                                if not selector.select(timeout=max(0, diagnostic_deadline-time.monotonic())):
                                    break
                                chunk = os.read(process.stdout.fileno(), 64 * 1024)
                                if not chunk:
                                    break
                                stdout_buffer.extend(chunk)
                            if stdout_buffer:
                                log.write(stdout_buffer.decode('utf-8', errors='replace'))
                                log.flush()
                        self.failure_phase = ('startup' if policy_deadline is None else
                            'finalization' if cancellation_requested or activity_events and policy_active_since is None
                            else 'execution')
                        self.close(force=True)
                        if policy_deadline is None:
                            raise ResidentInfrastructureTimeout(
                                "resident Isaac startup/scene preparation exceeded "
                                f"{startup_timeout_seconds}s before trial_started; last phase: {preparation_phase}"
                            )
                        raise ResidentInfrastructureTimeout(
                            "resident Isaac did not finalize the cancelled policy within the result deadline; resident stopped"
                            if cancellation_requested else
                            f"resident Isaac exceeded the {timeout_seconds}s active policy deadline; resident stopped"
                            if active_timeout else
                            "resident Isaac did not return a terminal result within the post-execution result grace period"
                        )
                    events = selector.select(timeout=min(0.5, remaining))
                    if not events:
                        if process.poll() is not None:
                            if not trial_started:
                                self.close(force=True)
                                self.failure_phase = 'startup'
                                raise ResidentInfrastructureError(
                                    "resident Isaac exited before trial_started "
                                    f"with status {process.returncode}"
                                )
                            return subprocess.CompletedProcess(command, process.returncode or 1)
                        continue
                    # TextIOWrapper.readline() can prefetch the result line
                    # together with ordinary Kit output.  The result then sits
                    # in Python's private buffer while select() waits forever
                    # for new fd readiness.  Consume the pipe fd directly and
                    # split complete lines ourselves.
                    chunk = os.read(process.stdout.fileno(), 64 * 1024)
                    if not chunk:
                        if not trial_started:
                            self.close(force=True)
                            self.failure_phase = 'startup'
                            raise ResidentInfrastructureError(
                                f"resident Isaac closed stdout before trial_started; exit={process.returncode}, phase={preparation_phase}"
                            )
                        return subprocess.CompletedProcess(
                            command, process.poll() or 1
                        )
                    stdout_buffer.extend(chunk)
                    while b"\n" in stdout_buffer:
                        # Output processing must not bypass the execution
                        # deadline. A busy log stream (or slow log sink) can
                        # otherwise delay the next outer-loop check and even
                        # admit a late terminal result as an on-time result.
                        deadline = startup_deadline if policy_deadline is None else policy_deadline
                        if external_cancel_deadline is not None:
                            deadline = min(deadline, external_cancel_deadline)
                        if time.monotonic() >= deadline:
                            break
                        raw_line, _, remainder = stdout_buffer.partition(b"\n")
                        stdout_buffer[:] = remainder
                        line = raw_line.decode("utf-8", errors="replace") + "\n"
                        if line.startswith(PERSISTENT_RESULT_PREFIX):
                            candidate = json.loads(
                                line[len(PERSISTENT_RESULT_PREFIX):]
                            )
                            if candidate.get("request_id") == request_id:
                                if (cancellation_requested and external_cancel_deadline is None
                                        and not candidate.get('policy_timed_out')):
                                    raise ResidentInfrastructureError(
                                        'Cancelled policy returned no native timeout acknowledgement')
                                response = candidate
                                break
                        elif line.startswith(PERSISTENT_EVENT_PREFIX):
                            event = json.loads(
                                line[len(PERSISTENT_EVENT_PREFIX):]
                            )
                            if event.get('request_id') == request_id:
                                preparation_phase = event.get('event')
                            if (
                                event.get("request_id") == request_id
                                and event.get("event") == "trial_started"
                            ):
                                trial_started = True
                                activity_events = event.get('policy_activity_events') is True
                                if activity_events:
                                    # Reset/camera preparation is infrastructure, as in
                                    # the child's cumulative env.step policy watchdog.
                                    startup_deadline = time.monotonic() + max(1, int(startup_timeout_seconds))
                                else:
                                    policy_deadline = time.monotonic() + policy_remaining
                            if event.get('request_id') == request_id and activity_events:
                                if event.get('event') == 'policy_execution_started':
                                    if cancellation_requested:
                                        raise ResidentInfrastructureError('Policy restarted after cancellation')
                                    if policy_active_since is not None:
                                        raise ResidentInfrastructureError('Duplicate policy execution start')
                                    policy_active_since = time.monotonic()
                                    # Result serialization is outside the execution
                                    # budget only after an explicit finished event.
                                    # Adding its grace here lets a blocked native
                                    # call keep executing beyond the policy limit.
                                    policy_deadline = policy_active_since + policy_remaining
                                elif event.get('event') == 'policy_execution_finished':
                                    if policy_active_since is None:
                                        raise ResidentInfrastructureError('Policy execution finished without start')
                                    policy_remaining = max(0., policy_remaining - (time.monotonic() - policy_active_since))
                                    policy_active_since = None
                                    if not cancellation_requested:
                                        policy_deadline = time.monotonic() + _POLICY_RESULT_GRACE_SECONDS
                            log.write(line)
                            log.flush()
                        else:
                            log.write(line)
                            log.flush()
                            # PhysX can keep running Python and even publish a
                            # terminal trial after its CUDA scene is corrupted.
                            # Such a result is infrastructure failure, never a
                            # valid policy score. Retire this resident at once.
                            if '[omni.physx.plugin]' in line and any(marker in line for marker in (
                                'PxgCudaDeviceMemoryAllocator failed to allocate memory',
                                'PhysX Internal CUDA error. Simulation cannot continue!',
                                'Scene state is corrupted. Simulation cannot continue!',
                            )):
                                self.close(force=True)
                                raise ResidentInfrastructureError(
                                    'Fatal PhysX CUDA scene failure: ' + line.strip()[:600]
                                )
            finally:
                selector.close()
            if external_cancel_deadline is not None:
                self.close(force=False)
                raise InterruptedError("Campaign cancelled")
            if response.get("status") == "recycle":
                self.close(force=False)
                if recycled:
                    return subprocess.CompletedProcess(command, 1)
                recycled = True
                continue
            if response.get("fatal"):
                self.close(force=False)
            if response.get("status") != "succeeded" and not trial_started:
                raise ResidentInfrastructureError(
                    "resident Isaac failed before trial_started: "
                    + str(response.get("error") or response.get("status"))
                )
            return subprocess.CompletedProcess(
                command, int(response.get("returncode") or 0)
                if response.get("status") == "succeeded" else 1,
            )


def _close_resident_executors(*, at_exit: bool = False) -> None:
    with _RESIDENT_LOCK:
        processes = dict(_RESIDENT_PROCESSES)
        _RESIDENT_PROCESSES.clear()
    def retire(item):
        process, resources = item
        if process.poll() is None:
            try:
                terminate_mps_client(process.pid, resources.mps_record)
            except MpsClientTerminationError as error:
                try:
                    stop_quarantined_mps(resources.mps_record)
                except BaseException as cleanup:
                    error.add_note('original cohort cleanup: '+repr(cleanup))
                else:
                    return True
                with _RESIDENT_LOCK:
                    _RESIDENT_PROCESSES[process] = resources
                finalizer = getattr(resources.runtime, '_finalizer', None)
                if finalizer is not None:
                    finalizer.detach()
                print(str(error), flush=True)
                return False
        return True

    if processes:
        if at_exit:
            # threading shuts down its executors before ordinary atexit hooks.
            # This last-resort path cannot create any new worker threads.
            safe = {process: retire((process, resources))
                    for process, resources in processes.items()}
        else:
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(processes))) as retirement:
                safe = dict(zip(processes, retirement.map(retire, processes.items())))
        processes = {p: r for p, r in processes.items() if safe[p]}
    for process in processes:
        if process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
    # All workers receive cancellation before any wait. They share the existing
    # grace period; a slow worker must not postpone notifying the rest of a wave.
    deadline = time.monotonic() + 10
    for process in processes:
        try:
            process.wait(timeout=max(0., deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    for process in processes:
        runtime = processes[process].runtime
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            if at_exit:
                # Native/kernel teardown may outlive the interpreter. Preserve
                # its files and ownership without starting a daemon reaper.
                with _RESIDENT_LOCK:
                    _RESIDENT_PROCESSES[process] = processes[process]
                finalizer = getattr(runtime, '_finalizer', None)
                if finalizer is not None:
                    finalizer.detach()
            else:
                _defer_resident_cleanup(process, runtime)
        else:
            _release_resident_resources(process, runtime)


atexit.register(_close_resident_executors, at_exit=True)



def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    # Cumulative evidence archives contain large arrays and random states.
    # Whitespace repeats at every generation without adding information.
    compact = path.name.endswith('archive.json')
    temporary.write_text(json.dumps(value, ensure_ascii=False,
                                   indent=None if compact else 2,
                                   separators=(',', ':') if compact else None) + "\n")
    temporary.replace(path)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def development_succeeded(row: dict, seeds: list[int]) -> bool:
    """Require real, complete results for the entire configured cohort."""
    trials = row.get('trials', [])
    return (row.get('complete') is True and not row.get('missing_seeds')
        and row.get('requested_instance_ids') == seeds
        and len(trials) == len(seeds)
        and {trial.get('instance_id') for trial in trials} == set(seeds)
        and all(trial.get('status') == 'complete' and trial.get('task_completed') is True
                and trial.get('execution_success') is True for trial in trials))


def _has_stage_progress(task):
    return not {'combo_skill_tasks', 'frozen_tasks'}.isdisjoint(Path(task['task_file']).parts)


def summarize(trials: list[dict], seeds: list[int], *, combo_task: bool = False) -> dict:
    completed = [t for t in trials if t.get("status") == "complete"]
    if combo_task and any('progress' not in trial for trial in completed):
        raise ValueError('Completed combination-task trial is missing subtask progress')
    done = {t["instance_id"] for t in completed}
    successes = sum(bool(t["task_completed"]) for t in completed)
    progress_scores = [t['progress']['score'] if 'progress' in t
                       else float(bool(t['task_completed'])) for t in completed]
    return {"trials": trials, "requested_instance_ids": seeds, "trial_count": len(completed),
            "missing_seeds": [s for s in seeds if s not in done],
            "complete": len(done) == len(seeds), "success_count": successes,
            "success_rate": successes / len(completed) if completed else None,
            "mean_progress_score": math.fsum(progress_scores) / len(progress_scores)
                if progress_scores else None,
            "reward_sum": sum(t.get("reward", 0.) for t in completed),
            "execution_success_count": sum(bool(t.get("execution_success")) for t in completed)}


class TrialExecutor:
    """A task's GPU allocation; each worker owns one resident and /tmp scope."""
    resident_module = 'policies.aspire_family.persistent_evaluate'
    result_architecture = 'aspire'
    evaluation_phases = frozenset({'aspire_heldout', 'aspire_evosearch_heldout',
                                  'aspire_validation', 'aspire_zero_shot_transfer'})
    def __init__(self, config: dict, task: dict, worker_gpus: list[int], *, task_tmp: Path, workspace: Path,
                 evaluation_reference_workspaces: tuple[Path, ...] = ()):
        self.config, self.task = config, task
        self.source_manifest_sha256 = source_manifest_sha256(config)
        self.task_tmp = task_tmp
        self.workspace = workspace
        self.evaluation_reference_workspaces = evaluation_reference_workspaces
        self.evaluation_tmp_lock = threading.Lock()
        self.cancelled = threading.Event()
        self.residents = []
        self.local = threading.local()
        assignments = queue.Queue()
        for gpu in worker_gpus:
            assignments.put(gpu)
        def bind_worker():
            self.local.gpu = assignments.get_nowait()
        self.pool = concurrent.futures.ThreadPoolExecutor(max_workers=len(worker_gpus), initializer=bind_worker)

    def close(self):
        errors = []
        try:
            self.pool.shutdown(wait=True, cancel_futures=True)
        except Exception as error:
            errors.append(error)
        for resident in self.residents:
            try:
                resident.close()
            except Exception as error:
                errors.append(error)
        if errors:
            # One unsafe MPS client must not prevent the remaining clients
            # from receiving their own graceful shutdown/retirement attempt.
            # Preserve the original exception type for resource quarantine.
            for error in errors[1:]:
                errors[0].add_note(f'Additional resident cleanup failure: {type(error).__name__}: {error}')
            raise errors[0]

    def _worker_resident(self, task_tmp: Path | None = None):
        task_tmp = task_tmp or self.task_tmp
        if hasattr(self.local, "resident") and self.local.resident_tmp != task_tmp:
            self.local.resident.close()
            self.residents.remove(self.local.resident)
            del self.local.resident
        if not hasattr(self.local, "resident"):
            self.local.resident = ResidentReplayExecutor(cwd=ROOT, task_tmp=task_tmp,
                gpu_id=str(self.local.gpu), cancel_event=self.cancelled, module=self.resident_module)
            self.local.resident_tmp = task_tmp
            self.residents.append(self.local.resident)
        return self.local.resident

    def _evaluation_tmp(self, output: Path) -> Path:
        """Carry development dependencies forward without returning evaluation writes."""
        destination = output / 'tmp'
        with self.evaluation_tmp_lock:
            if destination.exists():
                return destination
            temporary = output / 'tmp.preparing'
            if temporary.exists():
                for path in (temporary, *temporary.rglob('*')):
                    if path.is_dir() and not path.is_symlink():
                        path.chmod(path.stat().st_mode | 0o700)
                shutil.rmtree(temporary)
            immutable_copies = {}
            # Fix and Evo share this task's /tmp. Old replay directories can
            # still reference snapshots published to the earlier Fix Actor.
            # Carry those existing public dependencies into evaluation without
            # publishing them to a different Actor or accepting arbitrary links.
            from robolab.benchmark.readonly_evidence import task_tmp_root
            references = {}
            for workspace in (*self.evaluation_reference_workspaces, self.workspace):
                if task_tmp_root(workspace).resolve() != self.task_tmp.resolve():
                    raise ValueError('Evaluation references must belong to the same task /tmp')
                references.update(reference_bindings(workspace))
            resolve = snapshot_path_resolver(self.workspace, additional_references=references)
            published = tuple(references.values())
            def copy_file(source, target):
                info = Path(source).stat()
                identity = (info.st_dev, info.st_ino)
                # Repeated frozen evidence may have many development hardlinks.
                # Copy its bytes once, then share only WITHIN the evaluation tree.
                if not info.st_mode & 0o222 and identity in immutable_copies:
                    return os.link(immutable_copies[identity], target)
                result = shutil.copy2(source, target)
                if not info.st_mode & 0o222:
                    immutable_copies[identity] = target
                return result
            def copy_tree(source, target, ancestors=()):
                source = resolve(source)
                if source in ancestors:
                    raise OSError(errno.ELOOP, 'Directory symlink cycle in snapshot', str(source))
                target.mkdir()
                program = source.parent == self.task_tmp and source.name.startswith('aspire-program-')
                for child in source.iterdir():
                    destination_child = target / child.name
                    resolved = resolve(child) if child.is_symlink() else child
                    if (program and child.name in ('inputs', 'evidence') and child.is_symlink()
                            and any(resolved.is_relative_to(root) for root in published)
                            and not resolved.stat().st_mode & 0o222):
                        # These two paths point at frozen, read-only dependencies.
                        # Other /tmp links are still copied by value, so writable
                        # development dependencies cannot receive evaluation writes.
                        destination_child.symlink_to(child.readlink(), target_is_directory=True)
                    elif resolved.is_dir():
                        copy_tree(resolved, destination_child, (*ancestors, source))
                    else:
                        copy_file(resolved, destination_child)
                shutil.copystat(source, target)
            if self.task_tmp.exists():
                copy_tree(self.task_tmp, temporary)
            else:
                temporary.mkdir(parents=True)
            temporary.replace(destination)
        return destination

    def _command(self, code, seed, base, phase, media):
        record_video = self.config['runtime']['record_video'] and (
            media or phase in {'aspire_heldout', 'aspire_evosearch_heldout', 'aspire_zero_shot_transfer'})
        return [sys.executable, str(RUNNER),
            '--task-file', str(ROOT / self.task['task_file']),
            '--replay-code', str(code.resolve()), '--instance-ids', str(seed),
            '--output-dir', str(base.resolve()), '--service-config', str(ROOT / self.config['services']['config']),
            '--seed-file', str(ROOT / self.task['seed_file']), '--protocol', phase,
            '--evaluation-mode', self.config['runtime']['evaluation_mode'],
            '--seed-timeout-seconds', str(self.config['runtime']['execution_seconds'][self.task['tier']]), '--headless',
            '--capture-keyframes' if media else '--no-capture-keyframes',
            '--record-video' if record_video else '--no-record-video']

    def _run(self, code: Path, seed: int, output: Path, phase: str, media: bool, diagnostic: str | None = None) -> dict:
        if self.cancelled.is_set():
            raise InterruptedError("Campaign cancelled")
        # A quarantined service cannot execute a seed. Do not allocate an
        # attempt or write a trial failure for work that never started.
        ensure_mps_available(self.local.gpu)
        identity = {"code_sha256": digest(code), "seed": seed, "phase": phase,
                    "task_file_sha256": digest(ROOT / self.task["task_file"]),
                    "seed_file_sha256": digest(ROOT / self.task["seed_file"]),
                    "service_config_sha256": digest(ROOT / self.config["services"]["config"]),
                    "execution_seconds": self.config["runtime"]["execution_seconds"][self.task["tier"]],
                    "evaluation_mode": self.config["runtime"]["evaluation_mode"]}
        if diagnostic:
            identity['diagnostic'] = diagnostic
        context_path = code.with_name(code.name + '.context.json')
        if context_path.exists():
            identity['execution_context'] = json.loads(context_path.read_text())
        output.mkdir(parents=True, exist_ok=True)
        if self.config.get('series'):
            from robolab.benchmark import skill_evidence as ev
            root = next(r for r in output.parents if r.name=='aspire').parent
            private = root/'private_evidence'
            pid = ev.program(private,code)
            identity.update(ev.meta(self.config,self.task['task_id']),program_id=pid,
                submission=output.parent.name,location=str(output.relative_to(root)))
        manifest = output / "manifest.json"
        result = output / "trial-result.json"
        if manifest.exists() and json.loads(manifest.read_text()) != identity:
            raise ValueError(f"Trial code/config/seed identity changed: {output}")
        if self.config.get('series') and manifest.exists() and not result.exists():
            completed=[p for p in (output/'attempts').glob('*/execution-result.json')
                       if json.loads(p.read_text()).get('status')=='complete']
            if len(completed)>1:
                raise ValueError('Multiple completed attempts')
            if completed:
                write_json(result,json.loads(completed[0].read_text()))
            else:
                # A host may have committed the private trial before the native result pointer.
                rows=[p for p in (private/'trials'/ev.key(identity)).glob('*/trial.json') if ev.read(p)['selected_attempt']]
                if len(rows)>1:
                    raise ValueError('Ambiguous selected attempt')
                if rows:
                    prior=ev.read(rows[0])
                    ev.verify_trial(private,prior)
                    recovered=dict(prior['result'],evidence_ref=str(rows[0].relative_to(private)),evidence_sha256=ev.digest(rows[0]))
                    write_json(root/prior['result_ref'],recovered)
                    write_json(result,recovered)
                elif any((output/'attempts').glob('*/oracle/run/benchmark_results.json')):
                    raise ValueError(f'Native outcome without a matching receipt, refusing replay: {output}')
        if result.exists() and not manifest.exists():
            raise ValueError(f"Trial result has no code/config/seed identity: {output}")
        if result.exists():
            prior = json.loads(result.read_text())
            if prior["status"] == "complete":
                if self.config.get('series'):
                    evidence=private/prior['evidence_ref']
                    if ev.digest(evidence)!=prior['evidence_sha256']:
                        raise ValueError('Trial receipt changed')
                    receipt=ev.read(evidence)
                    if receipt["trial_id"] != ev.key(identity) or not receipt["selected_attempt"]:
                        raise ValueError('Cached trial belongs to another submission')
                    if receipt["result"] != {k:v for k,v in prior.items() if k not in ("evidence_ref","evidence_sha256")}:
                        raise ValueError('Cached trial result differs from its receipt')
                    ev.verify_trial(private,receipt)
                if _has_stage_progress(self.task) and 'progress' not in prior:
                    raise ValueError(f'Completed combination-task trial has no progress: {result}')
                return prior
        write_json(manifest, identity)
        # An interrupted native process has no completed seed. Keep its files
        # under its attempt, then resume only this missing seed.
        attempts = output / "attempts"
        attempts.mkdir(exist_ok=True)
        attempt = attempts / f"{len(list(attempts.iterdir())) + 1:03d}"
        attempt.mkdir()
        if self.config.get('series'):
            marker=ev.begin_trial(private,dict(identity,trial_id=ev.key(identity),attempt_id=attempt.name,
                program_ids=[pid],result_ref=str(attempt.relative_to(root)/'execution-result.json')))
            ev.put(attempt/'private-job.json',dict(path=str(marker.parent)))
        base = attempt / "run"
        command = self._command(code, seed, base, phase, media)
        if diagnostic:
            command.extend(['--evo-diagnostic', diagnostic])
        row = {"instance_id": seed, "artifact_dir": str(attempt), "status": "running",
               "worker_gpu_id": self.local.gpu, 'started_at': time.time(),
               'source_manifest_sha256': self.source_manifest_sha256}
        started = time.monotonic()
        resident = None
        try:
            task_tmp = self._evaluation_tmp(output.parent.parent) if phase in self.evaluation_phases else self.task_tmp
            resident = self._worker_resident(task_tmp)
            row['workspace_preparation_seconds'] = time.monotonic() - started
            with (attempt / "runner.log").open("w") as log:
                rc = resident.run(command, log=log, timeout_seconds=identity["execution_seconds"]).returncode
            native = base.parent / 'oracle' / base.name / 'benchmark_results.json'
            data = json.loads(native.read_text())
            trials = [trial for task in data["architectures"][self.result_architecture]["protocols"][phase]["tasks"].values() for trial in task["trials"]]
            if len(trials) != 1 or trials[0]["instance_id"] != seed:
                raise RuntimeError(f"Native seed mapping differs: {native}")
            trial = trials[0]
            if trial.get("missing_result"):
                raise RuntimeError(f"Native evaluator has no terminal result for seed {seed}: {native}")
            if trial.get("executed_code_sha256") != identity["code_sha256"]:
                raise RuntimeError(f"Executed policy differs from submitted policy: {native}")
            if _has_stage_progress(self.task) and 'progress' not in trial:
                raise RuntimeError(f'Combination-task trial has no subtask progress: {native}')
            row.update(trial, instance_id=seed, status="complete", native_result=str(native), returncode=rc)
        except Exception as error:
            row.update(status="infrastructure_error", error=f"{type(error).__name__}: {error}")
            if getattr(resident, 'failure_phase', None):
                row['failure_phase'] = resident.failure_phase
        if row['status'] != 'complete' or not row.get('execution_success', False):
            from robolab.agent_tools.agent_evidence import seal_interrupted_agent_evidence
            for evidence in attempt.rglob('agent_evidence'):
                if evidence.is_dir():
                    seal_interrupted_agent_evidence(evidence)
        row['execution_wall_seconds'] = time.monotonic() - started
        row['finished_at'] = time.time()
        if self.config.get('series'):
            trial_path=marker.parent/'trial.json'
            ev.trial_record(marker.parent,row,row['status']=='complete')
            row.update(evidence_ref=str(trial_path.relative_to(private)),evidence_sha256=ev.digest(trial_path))
        write_json(attempt / 'execution-result.json', row)
        write_json(result, row)
        return row

    def evaluate(self, codes: dict[str, Path], seeds: list[int], output: Path,
                 phase: str, *, media: bool = False, diagnostic: str | None = None) -> dict:
        if diagnostic is not None and (diagnostic not in ('probe', 'replay') or
                phase != 'aspire_evosearch_development' or len(seeds) != 1 or set(codes) != {'replay'}):
            raise ValueError('Diagnostics require one Evo development run')
        if not codes:
            raise FileNotFoundError("No candidate_*/code.py to evaluate")
        # Deterministic candidate discovery order; concurrency does not add tie weights.
        names = sorted(codes)
        # Keep completed generations intact on resume. For new Evo evaluations
        # dispatch one candidate at a time, parallelizing only across its seeds.
        search = phase == 'aspire_evosearch_development' and diagnostic is None
        previous = output / 'iter_summary.json'
        if search and previous.exists():
            saved = json.loads(previous.read_text())
            names = sorted(r['candidate'] for r in saved['candidates'])
            if names != sorted(codes)[:len(names)] or not names:
                raise ValueError('Saved Evo candidates do not match generation')
        def run_seed(name, seed):
            args = (codes[name], seed, output / name / f"seed_{seed:02d}", phase, media, diagnostic)
            result = self._run(*args)
            # The resident has already been retired. Retry its startup once
            # only if policy execution never began. Keep both attempt logs.
            if (result.get('status') == 'infrastructure_error'
                    and result.get('failure_phase') == 'startup'
                    and result.get('error', '').startswith(('ResidentInfrastructureTimeout:',
                                                           'ResidentInfrastructureError:'))
                    and not self.cancelled.is_set()):
                return self._run(*args)
            return result
        def submit(name):
            return [self.pool.submit(run_seed, name, seed) for seed in seeds]
        queued = {} if search else {name: submit(name) for name in names}
        rows = []
        for name in names:
            futures = submit(name) if search else queued[name]
            row = summarize([future.result() for future in futures], seeds,
                            combo_task=_has_stage_progress(self.task))
            row.update(candidate=name, code_path=str(codes[name]), code_sha256=digest(codes[name]))
            write_json(output / name / "eval_results.json", row)
            rows.append(row)
            if search and not previous.exists() and development_succeeded(row, seeds):
                break
        ranked = sorted(rows, key=policy_rank, reverse=True)
        summary = {"candidates": ranked, "candidate_count": len(rows), "requested_instance_ids": seeds,
                   "best_candidate": ranked[0]["candidate"],
                   "ranking_rule": "task_success_rate_desc_then_mean_progress_score_desc_stable"}
        if search:
            summary['skipped_candidates'] = sorted(set(codes) - {r['candidate'] for r in rows})
        write_json(output / "iter_summary.json", summary)
        return summary
