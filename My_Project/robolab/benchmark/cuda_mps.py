"""Experiment-owned GPU services with bounded commands and one control lock.

Normal worker execution keeps the native evaluator's clock. Only service
commands, coordination and cleanup have infrastructure deadlines. Shared MPS
attachment and historical ownership heuristics are deliberately absent.
"""
from __future__ import annotations

import atexit
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

from .process_job import _process_identity, ProcessInspectionError

MAP_KEY = 'ROBOLAB_MPS_GPU_MAP'
MPS_OWNER_ROOT = Path('/data-training/lyt/outputs/.runtime/mps-owners')
_CLIENT_RETIREMENT_SECONDS = 60
_CLIENT_QUERY_SECONDS = 30


def _json(path, value):
    """Atomic status updates can have multiple worker writers."""
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f'{path.name}.{os.getpid()}.{time.time_ns()}.tmp')
    with temporary.open('w') as stream:
        json.dump(value, stream)
        stream.flush(); os.fsync(stream.fileno())
    os.replace(temporary, path)


class MpsResourceUnavailable(RuntimeError):
    """A GPU is quarantined; no new physical trial was started."""


class MpsClientTerminationError(RuntimeError):
    """The private service could not acknowledge safe client retirement."""


@contextmanager
def cleanup_on_exit(close):
    """ExitStack adapter: run the existing closer, preserving a primary failure."""
    try:
        yield
    except BaseException as primary:
        try:close()
        except BaseException as cleanup:
            primary.add_note(f'cleanup failed: {type(cleanup).__name__}: {cleanup}')
        raise
    else:
        close()


def _event(record, phase, **details):
    log = Path(record['log']); log.mkdir(parents=True, exist_ok=True)
    row = dict(at=time.time(), phase=phase, **details)
    _json(log / 'activity.json', row)
    with (log / 'events.jsonl').open('a') as stream:
        stream.write(json.dumps(row) + '\n')


def quarantine_mps(record, reason):
    if record is None:
        return
    log = Path(record['log']); log.mkdir(parents=True, exist_ok=True)
    marker = log / 'client-retirement-failure.json'
    try:
        with marker.open('x') as stream:
            json.dump(dict(at=time.time(), status='failed', error=str(reason)), stream)
    except FileExistsError:
        pass
    _event(record, 'quarantined', error=str(reason))
    print(f"MPS unavailable: {reason}; details: {log}", flush=True)


def _run(argv, record, *, timeout, input=None):
    """Unlike subprocess.run's timeout cleanup, never wait indefinitely after kill.

    Files retain complete command output even if a driver leaves a killed
    helper stuck in the kernel. Such a command is an infrastructure error.
    """
    log = Path(record['log']) / 'commands' / str(time.time_ns())
    log.mkdir(parents=True)
    env = dict(os.environ)
    if record.get('uuid'):
        env.update(CUDA_VISIBLE_DEVICES=record['uuid'], CUDA_MPS_PIPE_DIRECTORY=record['pipe'],
                   CUDA_MPS_LOG_DIRECTORY=record['log'])
    started = time.time()
    with (log/'stdout').open('wb') as out, (log/'stderr').open('wb') as err:
        process = subprocess.Popen(argv, env=env, stdin=subprocess.PIPE if input is not None else subprocess.DEVNULL,
                                   stdout=out, stderr=err, start_new_session=True)
        _json(log/'status.json', dict(argv=argv, command=input, started_at=started,
                                    deadline_at=started+timeout, owner=_process_identity(process.pid), status='running'))
        try:
            if input is not None:
                try:
                    process.stdin.write(input.encode()); process.stdin.close()
                except BrokenPipeError:
                    pass
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            stopped = True
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                stopped = False
            _json(log/'status.json', dict(argv=argv, command=input, status='timeout',
                started_at=started, finished_at=time.time(), process_stopped=stopped, pid=process.pid))
            raise subprocess.TimeoutExpired(argv, timeout, output=f'command evidence: {log}') from None
    stdout, stderr = (log/'stdout').read_text(errors='replace'), (log/'stderr').read_text(errors='replace')
    _json(log/'status.json', dict(argv=argv, command=input, status='returned', returncode=process.returncode,
                                started_at=started, finished_at=time.time()))
    return subprocess.CompletedProcess(argv, process.returncode, stdout=stdout, stderr=stderr)


def _control(record, command, seconds):
    _event(record, 'control', command=command, deadline_at=time.time()+seconds)
    result = _run(['nvidia-cuda-mps-control'], record, input=command+'\n', timeout=seconds)
    if result.returncode:
        raise MpsClientTerminationError(f'MPS {command!r} failed: {result.stderr.strip()}')
    return result.stdout.strip()


@contextmanager
def _service_lock(record, phase):
    """A single cross-process transaction lock, with capacity-aware queue time.

    Waiters publish process identities. Four legitimate simultaneous retirements
    get four transaction budgets, rather than a fixed 90-second lock timeout.
    """
    log = Path(record['log']); log.mkdir(parents=True, exist_ok=True)
    waiters = log/'waiters'; waiters.mkdir(exist_ok=True)
    ticket = waiters / f'{os.getpid()}-{time.time_ns()}.json'
    _json(ticket, dict(owner=_process_identity(os.getpid()), phase=phase, at=time.time()))
    entered = time.monotonic(); deadline = entered
    with (log/'control.lock').open('a') as lock:
        try:
            while True:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    deadline = max(deadline, entered+coordination_seconds(record))
                    if time.monotonic() >= deadline:
                        raise MpsClientTerminationError(f'MPS {phase} queue stalled; see {waiters}')
                    time.sleep(.1)
            _event(record, phase, queue_seconds=time.monotonic()-entered)
            yield
        finally:
            ticket.unlink(missing_ok=True)


def coordination_seconds(record):
    count = 0
    for item in (Path(record['log'])/'waiters').glob('*.json'):
        try:
            owner = json.loads(item.read_text())['owner']
            count += bool(owner and _process_identity(owner['pid']) == owner)
        except ProcessInspectionError:
            count += 1  # Unknown waiter identity still owns its queue allowance.
        except (OSError, ValueError, KeyError):
            continue
    return (count+1)*(_CLIENT_RETIREMENT_SECONDS+2*_CLIENT_QUERY_SECONDS+20)+5


# A /proc read can itself stall in a damaged driver. Keep the scan in a bounded
# helper, rather than allowing it to freeze the launcher or recovery coordinator.
_SCAN = r'''
import os,json
from pathlib import Path
r=json.loads(__import__('sys').argv[1]); result=[]
__import__('sys').path.insert(0,r.pop('module_root'))
from robolab.benchmark.process_job import _process_identity
def cgroups(text):
 groups=dict(line.rsplit(':',1) for line in text.splitlines())
 if not groups or any(not path.startswith('/') for path in groups.values()):
  raise ValueError('invalid process cgroup membership')
 return groups
scope=cgroups(r['process_cgroup']) if not r.get('controllers') else None
for p in Path('/proc').iterdir():
 if not p.name.isdigit(): continue
 try:
  if p.stat().st_uid!=os.getuid(): continue
  if r.get('controllers'):
   # Linux comm can be truncated; only MPS candidates need an exe read.
   names=('nvidia-cuda-mps-control','nvidia-cuda-mps-server')
   if (p/'comm').read_text().strip() not in {*names,*(name[:15] for name in names)}: continue
   if (p/'exe').readlink().name!='nvidia-cuda-mps-control': continue
  else:
   current=cgroups((p/'cgroup').read_text())
   if current.keys()!=scope.keys(): raise ValueError('process cgroup hierarchy changed')
   if any(current[key]!=path and not current[key].startswith(path.rstrip('/')+'/')
          for key,path in scope.items()): continue
  env=dict(x.split(b'=',1) for x in (p/'environ').read_bytes().split(b'\0') if b'=' in x)
  if r.get('controllers'):
   visible=os.fsdecode(env.get(b'CUDA_VISIBLE_DEVICES',b''))
   if visible and not {r['uuid'],str(r['gpu'])}.intersection(visible.split(',')): continue
  elif (os.fsdecode(env.get(b'CUDA_MPS_PIPE_DIRECTORY',b''))!=r['pipe'] or
        os.fsdecode(env.get(b'CUDA_MPS_LOG_DIRECTORY',b''))!=r['log']): continue
  result.append(int(p.name))
 except (OSError,ValueError):
  if _process_identity(int(p.name)) is not None: raise
print(json.dumps(result))
'''


def _processes(record, *, controllers=False):
    if not controllers and not record.get('process_cgroup'):
        raise MpsClientTerminationError('MPS record lacks original process cgroup; use its original runtime')
    query = dict(record, controllers=controllers,module_root=str(Path(__file__).resolve().parents[2]))
    result = _run([sys.executable, '-B', '-c', _SCAN, json.dumps(query)], record, timeout=5)
    if result.returncode:
        raise MpsClientTerminationError('MPS process inspection failed: '+result.stderr[-1000:])
    return json.loads(result.stdout)


def _stop_service(record, *, broken):
    """Close an owned cohort; a failed cohort is stopped before daemon restart."""
    if not broken:
        try:
            _control(record, 'quit', 10)
        except (MpsClientTerminationError, subprocess.TimeoutExpired):
            pass
    selected = {pid: _process_identity(pid) for pid in _processes(record)}
    ancestors = {os.getpid()}; parent = os.getppid()
    while parent > 1:
        ancestors.add(parent)
        try:
            parent = int(Path('/proc', str(parent), 'stat').read_text().rsplit(')', 1)[1].split()[1])
        except (OSError, ValueError) as exc:
            if _process_identity(parent) is None:break
            raise ProcessInspectionError(f'cannot establish MPS ancestor scope: {parent}') from exc
    selected = {pid: owner for pid, owner in selected.items() if owner and pid not in ancestors}
    for sig, grace in ((signal.SIGTERM, 3), (signal.SIGKILL, 10)):
        for pid, owner in selected.items():
            if _process_identity(pid) == owner:
                try:
                    os.kill(pid, sig)
                except ProcessLookupError:
                    pass
        until = time.monotonic()+grace
        while time.monotonic() < until:
            if not any(_process_identity(pid) == owner for pid, owner in selected.items()):
                return sorted(selected)
            time.sleep(.1)
    alive = [pid for pid, owner in selected.items() if _process_identity(pid) == owner]
    if alive:
        raise MpsClientTerminationError(f'MPS processes cannot stop: {alive}; GPU remains unavailable')
    return sorted(selected)


def _start_service(record):
    _event(record, 'starting', deadline_at=time.time()+40)
    result = _run(['nvidia-cuda-mps-control', '-d'], record, timeout=20)
    if result.returncode:
        raise MpsClientTerminationError('MPS daemon startup failed: '+result.stderr.strip())
    deadline = time.monotonic()+20
    while time.monotonic() < deadline:
        try:
            _control(record, 'get_server_list', min(2, deadline-time.monotonic()))
            _event(record, 'ready')
            return
        except (MpsClientTerminationError, subprocess.TimeoutExpired):
            time.sleep(.1)
    raise MpsClientTerminationError('MPS daemon did not become ready within its startup deadline')


def gpu_environment(env, gpu):
    result = dict(env)
    mapping = json.loads(result.get(MAP_KEY, '{}'))
    if mapping:
        record = mapping.get(str(gpu)) or next((v for v in mapping.values() if v['uuid'] == str(gpu)), None)
        if record is None:
            raise ValueError(f'GPU {gpu} has no owned MPS service')
        result.update(CUDA_VISIBLE_DEVICES=record['uuid'], CUDA_MPS_PIPE_DIRECTORY=record['pipe'],
                      CUDA_MPS_LOG_DIRECTORY=record['log'])
    else:
        result['CUDA_VISIBLE_DEVICES'] = str(gpu)
        result.pop('CUDA_MPS_PIPE_DIRECTORY', None); result.pop('CUDA_MPS_LOG_DIRECTORY', None)
    return result


class MpsPool:
    def __init__(self, gpu_ids, root, *, enabled=True):
        self.root = Path(root).resolve(); self.root.mkdir(parents=True, exist_ok=True)
        self.records, self._owned = {}, []
        try:
            if enabled:
                for gpu in dict.fromkeys(gpu_ids):
                    self._start(gpu)
            _json(self.root/'services.json', self.records)
        except BaseException as primary:
            try:self.close()
            except BaseException as cleanup:primary.add_note('startup cleanup failed: '+repr(cleanup))
            raise
        atexit.register(self._atexit_close)

    def _start(self, gpu):
        probe = _run(['nvidia-smi', '-i', str(gpu), '--query-gpu=uuid', '--format=csv,noheader'],
                     dict(log=str(self.root/'probe')), timeout=20)
        uuid = probe.stdout.strip()
        if probe.returncode or not uuid.startswith('GPU-') or '\n' in uuid:
            raise MpsResourceUnavailable(f'GPU {gpu} identity probe failed: {probe.stderr}')
        owners = MPS_OWNER_ROOT/str(os.getuid()); owners.mkdir(parents=True, mode=0o700, exist_ok=True)
        lock = (owners/(uuid+'.lock')).open('a')
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock.close()
            raise MpsResourceUnavailable(f'GPU {gpu} already belongs to a live experiment') from None
        owner_file = owners/(uuid+'.json')
        try:
            if owner_file.exists():
                previous = json.loads(owner_file.read_text())
                if previous['owner_root'] != str(self.root):
                    raise MpsResourceUnavailable(f'GPU {gpu} has an unfinished service owned by {previous["owner_root"]}')
                with _service_lock(previous, 'resume_cleanup'):
                    _stop_service(previous, broken=True)
            lock_dir = Path(tempfile.gettempdir()) / f'robolab-mps-{os.getuid()}'
            lock_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
            pipe = Path(tempfile.mkdtemp(prefix='p-', dir=lock_dir))
            log = self.root/f'gpu-{gpu}'/pipe.name; log.mkdir(parents=True)
            process_cgroup=Path('/proc/self/cgroup').read_text()
            if not process_cgroup.strip():raise MpsResourceUnavailable('cannot establish original MPS process cgroup')
            record = dict(gpu=str(gpu), uuid=uuid, pipe=str(pipe), log=str(log), owner_root=str(self.root),
                          process_cgroup=process_cgroup)
            foreign = _processes(record, controllers=True)
            if foreign:
                raise MpsResourceUnavailable(f'GPU {gpu} already has an external MPS controller: {foreign}')
            _json(owner_file, record)
            self._owned.append((record, lock, owner_file))
            with _service_lock(record, 'startup'):
                _start_service(record)
            self.records[str(gpu)] = record
        except BaseException:
            if not any(item[1] is lock for item in self._owned):
                lock.close()
            raise

    def environment(self, env):
        result = dict(env, **{MAP_KEY: json.dumps(self.records)})
        result.pop('CUDA_MPS_PIPE_DIRECTORY', None); result.pop('CUDA_MPS_LOG_DIRECTORY', None)
        return gpu_environment(result, next(iter(self.records))) if len(self.records) == 1 else result

    def close(self):
        atexit.unregister(self._atexit_close)
        errors=[]
        for record, lock, owner_file in list(reversed(self._owned)):
            try:
                with _service_lock(record, 'closing'):
                    _stop_service(record, broken=bool((Path(record['log'])/'client-retirement-failure.json').exists()))
                    _json(Path(record['log'])/'cleanup.json', dict(stopped=True))
                    owner_file.unlink(missing_ok=True)
                    lock.close(); self._owned.remove((record, lock, owner_file))
            except Exception as exc:
                errors.append(f'{record.get("uuid",record.get("gpu"))}: {exc}; receipt: {Path(record["log"])/"cleanup.json"}')
                try:quarantine_mps(record, exc)
                except Exception as report:errors.append('quarantine write failed: '+repr(report))
                try:_json(Path(record['log'])/'cleanup.json', dict(stopped=False, error=str(exc)))
                except Exception as report:errors.append('cleanup receipt write failed: '+repr(report))
                # Keep the owner record. A later experiment cannot treat this
                # unconfirmed GPU as free merely because this process exits.
        if errors:
            raise MpsClientTerminationError('MPS cleanup unconfirmed: '+'; '.join(errors))

    def _atexit_close(self):
        try:self.close()
        except Exception as exc:print(f'MPS exit cleanup failed: {exc}',file=sys.stderr,flush=True)


def quarantined_mps_gpus(gpu_ids):
    mapping = json.loads(os.environ.get(MAP_KEY, '{}'))
    return [str(g) for g in dict.fromkeys(gpu_ids) if (r := mapping.get(str(g))) is not None
            and (Path(r['log'])/'client-retirement-failure.json').exists()]


def ensure_mps_available(gpu):
    if quarantined_mps_gpus([gpu]):
        raise MpsResourceUnavailable(f'MPS GPU {gpu} is quarantined; no trial started')


def recover_quarantined_mps(gpu):
    record = json.loads(os.environ.get(MAP_KEY, '{}')).get(str(gpu))
    if record is None:
        return dict(gpu=str(gpu), status='not_mapped')
    marker = Path(record['log'])/'client-retirement-failure.json'
    with _service_lock(record, 'recovery'):
        if not marker.exists():
            return dict(gpu=str(gpu), status='not_quarantined')
        try:
            selected = _stop_service(record, broken=True)
            _start_service(record)
            archived = marker.with_name(f'client-retirement-failure.recovered-{time.time_ns()}.json')
            marker.rename(archived)
            result = dict(gpu=str(gpu), status='recovered', selected_pids=selected, archived_marker=str(archived))
            _json(Path(record['log'])/'automatic-recovery.json', result)
            return result
        except Exception as exc:
            quarantine_mps(record, exc)
            raise MpsResourceUnavailable(f'MPS GPU {gpu} recovery failed: {exc}') from exc


def terminate_mps_client(pid, record):
    if record is None:
        return dict(pid=pid, status='mps_disabled')
    evidence = dict(at=time.time(), pid=pid, pipe=record['pipe'])
    marker = Path(record['log'])/'client-retirement-failure.json'
    def servers():
        listing = _control(record, 'ps', _CLIENT_QUERY_SECONDS).splitlines()
        if not listing or listing[0].split()[:3] != ['PID', 'ID', 'SERVER']:
            raise MpsClientTerminationError('Invalid MPS client listing')
        return {int(f[2]) for row in listing[1:] if len(f := row.split()) >= 3 and f[0] == str(pid) and f[2].isdigit()}
    try:
        if marker.exists() and _process_identity(pid) is not None:
            raise MpsClientTerminationError('MPS service is quarantined; client cleanup belongs to its coordinator')
        with _service_lock(record, 'retiring_client'):
            owner = _process_identity(pid)
            if owner is None:
                evidence['status'] = 'already_exited'
            else:
                if marker.exists():
                    raise MpsClientTerminationError('MPS service was quarantined while waiting; client cleanup belongs to its coordinator')
                if Path('/proc', str(pid)).stat().st_uid != os.getuid():
                    raise MpsClientTerminationError('Client belongs to another UID')
                current = servers(); evidence['servers'] = sorted(current)
                for server in sorted(current):
                    try:
                        output = _control(record, f'terminate_client {server} {pid}', _CLIENT_RETIREMENT_SECONDS)
                    except subprocess.TimeoutExpired:
                        if servers():
                            raise
                        evidence.setdefault('acknowledgement_timeouts', []).append(server)
                        continue
                    if output != '0':
                        raise MpsClientTerminationError(f'MPS client termination returned {output!r}')
                evidence['status'] = ('retired_after_timeout' if evidence.get('acknowledgement_timeouts')
                                      else 'retired' if current else 'not_connected')
    except Exception as exc:
        evidence.update(status='failed', error=str(exc))
        if not marker.exists():
            quarantine_mps(record, exc)
        raise MpsClientTerminationError(f'Cannot retire MPS client {pid}: {exc}') from exc
    finally:
        with (Path(record['log'])/'client-retirement.jsonl').open('a') as stream:
            stream.write(json.dumps(evidence)+'\n')
    return evidence
