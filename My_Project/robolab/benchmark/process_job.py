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


def _process_identity(pid):
    try:
        text = Path(f'/proc/{pid}/stat').read_text()
        fields = text[text.rindex(')')+2:].split()
        if fields[0] == 'Z':
            return None
        return {'pid': pid, 'started': fields[19], 'boot_id': Path('/proc/sys/kernel/random/boot_id').read_text().strip()}
    except (OSError, ValueError, IndexError):
        return None


def _descendants(pid):
    found, pending = set(), [pid]
    while pending:
        parent = pending.pop()
        children = []
        for path in Path(f'/proc/{parent}/task').glob('*/children'):
            try:
                children.extend(path.read_text().split())
            except OSError:
                continue
        for child in children:
            child = int(child)
            if child not in found:
                found.add(child)
                pending.append(child)
    return found


def _stop_tree(*, mps_record=None, worker_pid=None, progress=None):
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
                until = max(until, entered+coordination_seconds(mps_record))
            if time.monotonic() >= until:
                break
            while True:
                try:
                    child, _ = os.waitpid(-1, os.WNOHANG)
                    if not child:
                        break
                except ChildProcessError:
                    break
            live = {p for p in _descendants(os.getpid()) if _process_identity(p) is not None}
            if not live:
                return True
            if progress is not None:
                progress(sorted(live), time.time()+until-time.monotonic())
            if mps_record and worker_pid not in live and time.monotonic()-entered >= 5:
                # Let the GPU coordinator retire leftover CUDA descendants.
                # A generic SIGKILL here would bypass MPS retirement.
                return False
            targets = live & {worker_pid} if mps_record else live
            for pid in targets - signalled:
                try:
                    os.kill(pid, sig)
                    signalled.add(pid)
                except ProcessLookupError:
                    pass
            time.sleep(.02)
    return False


class ProcessJobs:
    def __init__(self, root):
        from .storage import output_path
        self.root = output_path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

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
                owner = _process_identity(process.pid)
                _json(directory / 'launch.json', {'owner': owner})
                threading.Thread(target=process.wait, daemon=True).start()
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
            if owner is not None and _process_identity(owner['pid']) == owner:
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
    process, cause, returncode, error = None, 'worker_error', None, None
    try:
        with (directory / 'worker.log').open('ab') as log:
            process = subprocess.Popen(request['argv'], cwd=request['cwd'], env=env,
                stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
            _json(directory / 'worker.json', {'owner': _process_identity(process.pid)})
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
                owner = _process_identity(pid)
                if owner is not None:
                    observed_owners[(owner['pid'], owner['started'])] = owner
            if time.time()-last_report[0] >= 5:
                _json(directory / 'status.json', dict(phase='cleanup', started_at=cleanup_at,
                    updated_at=time.time(), deadline_at=deadline_at or cleanup_at+cleanup_seconds,
                    live_pids=live, process_owners=list(observed_owners.values())))
                last_report[0] = time.time()
        report([])
        tree_stopped = _stop_tree(mps_record=mps_record,
                                  worker_pid=process.pid if process is not None else None, progress=report)
        if process is not None and tree_stopped:
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                tree_stopped = False
        stopped_at = time.time()
        if tree_stopped and budget is not None:
            budget.finish(job_id, stopped_at=stopped_at, process_tree_stopped=True)
        elif not tree_stopped:
            cause, error = 'worker_error', 'process tree could not be fully stopped'
            if mps_record:
                from .cuda_mps import quarantine_mps
                quarantine_mps(mps_record, error + f'; job: {directory}')
        _json(directory / 'result.json', {'process_stop_cause': cause, 'returncode': returncode,
            'process_tree_stopped': tree_stopped, 'stopped_at': stopped_at, 'error': error,
            'budget_id': request.get('budget_id'), 'budget_owner': request.get('budget_owner') if nested_execution else 'supervisor',
            'parent_budget_path': request.get('parent_budget_path'),
            'process_owners': [*observed_owners.values(), _process_identity(os.getpid())],
            'remaining_seconds': budget.snapshot()['remaining_seconds'] if budget is not None else None})
        _json(directory / 'status.json', dict(phase='terminal', stopped_at=stopped_at,
                                            process_tree_stopped=tree_stopped, error=error))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--supervise', type=Path, required=True)
    supervise(parser.parse_args().supervise)
