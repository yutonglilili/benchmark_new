"""Owned, reconnectable public execution jobs with persistent process evidence.

The detached supervisor, rather than the campaign client, owns the worker tree.
Clients can reconnect after their own process exits. A missing live supervisor
is a lost job, never permission to redispatch the original request.
"""
import argparse
import ctypes
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time

from .budget_handle import BudgetHandle
from .model_policy import _json


def _fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


class ProcessInspectionError(RuntimeError):
    """The original process scope cannot currently be checked."""


def _process_identity(pid, *, include_zombie=False):
    try:
        text = Path(f'/proc/{pid}/stat').read_text()
        fields = text[text.rindex(')')+2:].split()
        boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        if not boot or not fields[19].isdigit():
            raise ValueError('invalid process identity')
        if fields[0] == 'Z' and not include_zombie:
            return None
        return {'pid': pid, 'started': fields[19], 'boot_id': boot}
    except (FileNotFoundError, ProcessLookupError) as exc:
        # A missing boot-id/stat while the PID still exists is not exit proof.
        try:
            Path('/proc').stat()
            Path(f'/proc/{pid}').stat()
        except (FileNotFoundError, ProcessLookupError):
            if not Path('/proc').is_dir():
                raise ProcessInspectionError('proc filesystem unavailable') from exc
            return None
        except OSError as error:
            raise ProcessInspectionError(f'cannot inspect PID {pid}: {error}') from error
        raise ProcessInspectionError(f'incomplete identity for PID {pid}') from exc
    except (OSError, ValueError, IndexError) as exc:
        raise ProcessInspectionError(f'cannot inspect PID {pid}: {exc}') from exc


def _descendants(pid):
    found, pending = set(), [pid]
    while pending:
        parent = pending.pop()
        children = []
        try:
            tasks = list(Path(f'/proc/{parent}/task').iterdir())
        except OSError as exc:
            if _process_identity(parent) is None:
                continue
            error = ProcessInspectionError(f'cannot enumerate children of PID {parent}: {exc}')
            error.processes = found
            raise error from exc
        for task in tasks:
            try:
                children.extend((task/'children').read_text().split())
            except OSError as exc:
                if _process_identity(int(task.name)) is None:
                    continue
                error = ProcessInspectionError(f'cannot enumerate task {task}: {exc}')
                error.processes = found
                raise error from exc
        for child in children:
            if not child.isdigit():
                error = ProcessInspectionError(f'invalid descendant PID for {parent}')
                error.processes = found
                raise error
            child = int(child)
            if child not in found:
                found.add(child)
                pending.append(child)
    return found


def _stop_tree(*, mps_record=None, worker_pid=None, worker_owner=None, progress=None, inspection_errors=None):
    """The supervisor is a subreaper; daemonized grandchildren remain owned."""
    if mps_record:
        from .cuda_mps import coordination_seconds
        phases = ((signal.SIGTERM, coordination_seconds(mps_record)),)
    else:
        phases = ((signal.SIGTERM, 3), (signal.SIGKILL, 30))
    for sig, grace in phases:
        signalled = set()
        entered = time.monotonic()
        until = entered+grace
        while True:
            if mps_record:
                from .cuda_mps import mps_service_stopped
                try:
                    cuda_stopped = mps_service_stopped(mps_record)
                except Exception as exc:
                    cuda_stopped = False
                    if inspection_errors is not None and str(exc) not in inspection_errors:
                        inspection_errors.append(str(exc))
                if cuda_stopped:
                    # The original MPS subreaper has proven all CUDA servers
                    # stopped. This original owner can now stop every remaining
                    # descendant normally, including detached policy writers.
                    return _stop_tree(worker_pid=worker_pid,worker_owner=worker_owner,
                                      progress=progress,inspection_errors=inspection_errors)
                until = max(until, entered+coordination_seconds(mps_record))
            expired = time.monotonic() >= until
            if expired and not mps_record:
                break
            while True:
                try:
                    child, _ = os.waitpid(-1, os.WNOHANG)
                    if not child:
                        break
                except ChildProcessError:
                    break
            unknown, live = False, {}
            try:
                descendants = _descendants(os.getpid())
            except ProcessInspectionError as exc:
                unknown = True
                descendants = getattr(exc,'processes',set())
                if worker_owner is not None:
                    try:
                        if _process_identity(worker_pid) == worker_owner:
                            descendants = set(descendants) | {worker_pid}
                    except ProcessInspectionError:
                        pass
                if inspection_errors is not None and str(exc) not in inspection_errors:
                    inspection_errors.append(str(exc))
            for pid in descendants:
                try:
                    owner = _process_identity(pid)
                    if owner is not None:live[pid] = owner
                except ProcessInspectionError as exc:
                    unknown = True
                    if inspection_errors is not None and str(exc) not in inspection_errors:
                        inspection_errors.append(str(exc))
            if not live and not unknown:
                # /proc enumeration can race exit/reparenting. The original
                # subreaper must also establish that it owns no children;
                # an empty sampled list alone is not whole-scope proof.
                try:
                    os.waitpid(-1,os.WNOHANG)
                except ChildProcessError:
                    return True
                except OSError as exc:
                    if inspection_errors is not None and str(exc) not in inspection_errors:
                        inspection_errors.append(str(exc))
                time.sleep(.02)
                continue
            if progress is not None:
                progress(sorted(live), time.time()+until-time.monotonic())
            if mps_record and (expired or worker_pid not in live and time.monotonic()-entered >= 5):
                # Keep this original subreaper until the private CUDA cohort
                # is stopped. Returning here would orphan its stop proof before
                # the coordinator could retire the remaining native children.
                from .cuda_mps import quarantine_mps, stop_quarantined_mps
                try:
                    quarantine_mps(mps_record, 'Original owner stop deadline expired' if expired
                                   else 'Original worker exited with owned descendants')
                    stop_quarantined_mps(mps_record)
                except Exception as exc:
                    if inspection_errors is not None and str(exc) not in inspection_errors:
                        inspection_errors.append(str(exc))
                    return False
                continue
            targets = set(live) & {worker_pid} if mps_record else set(live)
            for pid in targets - signalled:
                try:
                    if _process_identity(pid) != live[pid]:
                        continue
                    os.kill(pid, sig)
                    signalled.add(pid)
                except ProcessLookupError:
                    pass
                except ProcessInspectionError as exc:
                    if inspection_errors is not None and str(exc) not in inspection_errors:
                        inspection_errors.append(str(exc))
                except OSError as exc:
                    if inspection_errors is not None and str(exc) not in inspection_errors:
                        inspection_errors.append(str(exc))
            time.sleep(.02)
    return False


class ProcessJobs:
    def __init__(self, root):
        from .storage import output_path
        self.root = output_path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._waiters = {}
        self._waiters_lock = threading.Lock()

    def directory(self, job_id):
        return self.root / _fingerprint(job_id)

    def submit(self, job_id, request):
        """Exactly one dispatch reservation per immutable job input."""
        directory = self.directory(job_id)
        directory.mkdir(parents=True, exist_ok=True)
        spec = {'job_id': job_id, 'request': request}
        with (directory / 'dispatch.lock').open('a') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            path = directory / 'request.json'
            if path.exists() and json.loads(path.read_text()) != spec:
                raise ValueError('public job input identity changed on resume')
            if not path.exists():
                _json(path, spec)
            if not (directory / 'dispatched.json').exists():
                _json(directory / 'dispatched.json', {'reserved_at': time.time()})
                # No credentials are serialized. The supervisor inherits the
                # environment; offline workers explicitly replace theirs.
                with (directory / 'supervisor.log').open('ab') as log:
                    process = subprocess.Popen([sys.executable, '-B', '-m', __name__, '--supervise', str(directory)],
                        stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
                owner, launch_recorded = None, False
                def reap_supervisor(owner, launch_recorded):
                    try:
                        returncode = process.wait()
                        _json(directory / 'supervisor_reaped.json', dict(job_id=job_id,
                              owner=owner, pid=process.pid, returncode=returncode, reaped_at=time.time(),
                              launch_recorded=launch_recorded))
                    finally:
                        with self._waiters_lock:
                            self._waiters.pop(job_id, None)
                try:
                    # A short-lived child may already be a zombie. It has not
                    # been waited yet, so its original identity is still readable.
                    # This diagnostic option is never used as live/tree proof.
                    owner = _process_identity(process.pid, include_zombie=True)
                    if owner is None:
                        raise ProcessInspectionError("supervisor identity unavailable before reap")
                    _json(directory / 'launch.json', {'owner': owner})
                    launch_recorded = True
                finally:
                    # Reap the launched child even if identity/launch diagnostics
                    # fail. Arguments are fixed before the waiter can execute.
                    waiter = threading.Thread(target=reap_supervisor, args=(owner, launch_recorded), daemon=True,
                                              name=f'process-job-reap-{process.pid}')
                    with self._waiters_lock:
                        self._waiters[job_id] = waiter
                    waiter.start()
        return self.query(job_id)

    def query(self, job_id):
        directory = self.directory(job_id)
        result = directory / 'result.json'
        if result.exists():
            return {'state': 'terminal', 'result': json.loads(result.read_text())}
        owner_file = directory / 'owner.json'
        if not owner_file.exists():
            owner_file = directory / 'launch.json'
        if owner_file.exists():
            owner = json.loads(owner_file.read_text())['owner']
            try:
                alive = owner is not None and _process_identity(owner['pid']) == owner
            except ProcessInspectionError as exc:
                return {'state':'unknown','owner':owner,'error':str(exc)}
            if alive:
                status_file = directory / 'status.json'
                status = json.loads(status_file.read_text()) if status_file.exists() else {}
                if status.get('phase') == 'cleanup' and time.time() > status['deadline_at']+5:
                    return {'state': 'stalled', 'owner': owner, 'status': status,
                            'error': f'process cleanup exceeded its deadline; see {status_file}'}
                return {'state': 'running', 'owner': owner, 'status': status}
            # Recheck terminal publication after observing process disappearance.
            if result.exists():
                return {'state': 'terminal', 'result': json.loads(result.read_text())}
            return {'state': 'lost', 'error': 'supervisor handle is no longer live; do not redispatch'}
        return {'state': 'missing', 'error': 'no authoritative live process handle'}

    def cancel(self, job_id):
        directory = self.directory(job_id)
        _json(directory / 'cancel.json', {'cancelled': True})
        return self.query(job_id)

    def wait(self, job_id, *, cancelled=None, observe_seconds=30):
        until = time.monotonic()+observe_seconds
        while True:
            if cancelled is not None and cancelled.is_set():
                self.cancel(job_id)
            state = self.query(job_id)
            if state['state'] != 'running' or time.monotonic() >= until:
                return state
            time.sleep(.05)


def supervise(directory):
    directory = Path(directory)
    # Become the owner of orphan grandchildren before launching any worker.
    if ctypes.CDLL(None, use_errno=True).prctl(36, 1, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), 'Cannot establish public job subreaper')
    _json(directory / 'owner.json', {'owner': _process_identity(os.getpid())})
    requested = json.loads((directory / 'request.json').read_text())
    request, job_id = requested['request'], requested['job_id']
    interrupted = [False]
    def cancel(signum, frame):
        interrupted[0] = True
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, cancel)
    # Robot jobs already have the public resident executor's active-policy
    # clock, startup watchdog and finalization rules. Wrapping them in another
    # 300-second wall timer would silently change the evaluation protocol.
    subtask = request.get('budget_owner') == 'stage_subtask'
    nested_execution = subtask or request.get('budget_owner') == 'native_executor'
    budget = None if nested_execution else BudgetHandle(
        request['budget_path'], budget_id=request['budget_id'], seconds=request['seconds'])
    deadline = time.time()+request["resource_seconds"] if subtask else None
    if budget is not None:
        reservation = budget.reserve(job_id, input_hash=_fingerprint(request), purpose=request.get('purpose', 'business'))
        if reservation['job'] is None:
            _json(directory / 'result.json', {'process_stop_cause': 'timeout', 'process_tree_stopped': True,
                'job_id':job_id,'request_identity':_fingerprint(requested),
                'stop_scope':'subreaper_owned_descendants_v2',
                'model_invoked': False, 'error': 'budget exhausted'})
            return
        admitted = budget.start(job_id)
        deadline = admitted['deadline_at']
    env = dict(os.environ) if request.get('inherit_environment', False) else {
        key: os.environ[key] for key in ('PATH', 'LANG', 'LD_LIBRARY_PATH') if key in os.environ}
    env.update(request.get('environment', {}))
    env.update(PYTHONDONTWRITEBYTECODE='1')
    if budget is not None:
        env.update(BENCHMARK_JOB_DEADLINE=str(deadline), BENCHMARK_BUDGET_ID=request['budget_id'])
    process, cause, returncode, error, worker_owner = None, 'worker_error', None, None, None
    try:
        with (directory / 'worker.log').open('ab') as log:
            process = subprocess.Popen(request['argv'], cwd=request['cwd'], env=env,
                stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
            worker_owner = _process_identity(process.pid)
            _json(directory / 'worker.json', {'owner': worker_owner})
            _json(directory / 'status.json', dict(phase='running', started_at=time.time(), worker_pid=process.pid))
            while True:
                parent = request.get('parent_owner')
                orphan = subtask and parent is not None and _process_identity(parent['pid']) != parent
                if interrupted[0] or orphan or (directory / 'cancel.json').exists():
                    cause = 'cancelled'
                    break
                if (budget is not None and budget.snapshot()['remaining_seconds'] <= 0) or (subtask and time.time() >= deadline):
                    cause = 'timeout'
                    break
                returncode = process.poll()
                if returncode is not None:
                    cause = 'returned' if returncode == 0 else 'worker_error'
                    break
                time.sleep(.02)
    except BaseException as exc:
        error = type(exc).__name__+': '+str(exc)
    finally:
        cleanup_at = time.time()
        mps_record = request.get('mps_record')
        cleanup_seconds = 33
        if mps_record:
            from .cuda_mps import coordination_seconds
            cleanup_seconds = coordination_seconds(mps_record)
        last_report = [0.]
        observed_owners = {}
        def report(live, deadline_at=None):
            for pid in live:
                try:owner = _process_identity(pid)
                except ProcessInspectionError:continue  # _stop_tree retains the unknown check.
                if owner is not None:
                    observed_owners[(owner['pid'], owner['started'])] = owner
            if time.time()-last_report[0] >= 5:
                _json(directory / 'status.json', dict(phase='cleanup', started_at=cleanup_at,
                    updated_at=time.time(), deadline_at=deadline_at or cleanup_at+cleanup_seconds,
                    live_pids=live, process_owners=list(observed_owners.values())))
                last_report[0] = time.time()
        report([])
        inspection_errors = []
        tree_stopped = _stop_tree(mps_record=mps_record,
                                  worker_pid=process.pid if process is not None else None, worker_owner=worker_owner, progress=report,
                                  inspection_errors=inspection_errors)
        if process is not None and tree_stopped:
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                tree_stopped = False
        stopped_at = time.time()
        if tree_stopped and budget is not None:
            budget.finish(job_id, stopped_at=stopped_at, process_tree_stopped=True)
        elif not tree_stopped:
            cause = 'worker_error'
            cleanup_error = 'process tree could not be fully stopped'
            error = error+'; cleanup: '+cleanup_error if error else cleanup_error
            if mps_record:
                from .cuda_mps import quarantine_mps
                quarantine_mps(mps_record, error + f'; job: {directory}')
        try:supervisor_owner = _process_identity(os.getpid())
        except ProcessInspectionError as exc:
            supervisor_owner=None
            inspection_errors.append(str(exc))
            # The terminal proof covers owned descendants, not this still
            # publishing supervisor. Its own transient lifetime is separate.
        _json(directory / 'result.json', {'job_id':job_id,'request_identity':_fingerprint(requested),
            'process_stop_cause': cause, 'returncode': returncode,
            'process_tree_stopped': tree_stopped, 'stopped_at': stopped_at, 'error': error,
            'budget_id': request.get('budget_id'), 'budget_owner': request.get('budget_owner') if nested_execution else 'supervisor',
            'parent_budget_path': request.get('parent_budget_path'),
            'process_owners': [*observed_owners.values(), supervisor_owner],
            'stop_scope':'subreaper_owned_descendants_v2', 'inspection_errors':inspection_errors,
            'remaining_seconds': budget.snapshot()['remaining_seconds'] if budget is not None else None})
        _json(directory / 'status.json', dict(phase='terminal', stopped_at=stopped_at,
                                            process_tree_stopped=tree_stopped, error=error))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--supervise', type=Path, required=True)
    supervise(parser.parse_args().supervise)
