"""Owned, per-physical-GPU MPS controllers for benchmark subprocesses.

No global MPS pipe, compute-mode changes, or termination of foreign services.
Register close before worker cleanup handlers (atexit executes in reverse order).
"""
from __future__ import annotations

import atexit
import fcntl
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time

MAP_KEY = "ROBOLAB_MPS_GPU_MAP"
MPS_OWNER_ROOT = Path('/data-training/lyt/outputs/.runtime/mps-owners')
_CLIENT_RETIREMENT_LOCKS: dict[str, threading.Lock] = {}


def _legacy_mps_owner(gpu, uuid):
    """Respect controllers launched before the shared ownership lock existed."""
    for process in Path('/proc').iterdir():
        if not process.name.isdigit():
            continue
        try:
            if process.stat().st_uid != os.getuid():
                continue
            # Do not read every GPU worker's cmdline: Linux can block that
            # read behind a client's mmap lock during NVIDIA driver teardown.
            if (process/'exe').readlink().name != 'nvidia-cuda-mps-control':
                continue
            argv = (process/'cmdline').read_bytes().split(b'\0')
            if not argv or Path(os.fsdecode(argv[0])).name != 'nvidia-cuda-mps-control' or b'-d' not in argv:
                continue
            env = dict(item.split(b'=', 1) for item in (process/'environ').read_bytes().split(b'\0') if b'=' in item)
            visible = os.fsdecode(env.get(b'CUDA_VISIBLE_DEVICES', b''))
            if visible in {str(gpu), uuid}:
                return {'pid': int(process.name), 'pipe': os.fsdecode(env.get(b'CUDA_MPS_PIPE_DIRECTORY', b''))}
        except (OSError, ValueError):
            continue
    return None


def gpu_environment(env: dict[str, str], gpu: int | str) -> dict[str, str]:
    """Select a physical GPU without undoing MPS's UUID mapping."""
    result = dict(env)
    mapping = json.loads(result.get(MAP_KEY, "{}"))
    if mapping:
        record = mapping.get(str(gpu))
        if record is None:
            record = next((v for v in mapping.values() if v["uuid"] == str(gpu)), None)
        if record is None:
            raise ValueError(f"GPU {gpu} has no owned MPS service")
        result.update(CUDA_VISIBLE_DEVICES=record["uuid"],
                      CUDA_MPS_PIPE_DIRECTORY=record["pipe"],
                      CUDA_MPS_LOG_DIRECTORY=record["log"])
    else:
        result["CUDA_VISIBLE_DEVICES"] = str(gpu)
        result.pop("CUDA_MPS_PIPE_DIRECTORY", None)
        result.pop("CUDA_MPS_LOG_DIRECTORY", None)
    return result


class MpsPool:
    """One controller per GPU, exclusively owned by this launcher."""

    def __init__(self, gpu_ids, root: Path, *, enabled: bool = True):
        self.root = Path(root).resolve()
        self.records: dict[str, dict[str, str]] = {}
        self._owned = []
        if not enabled:
            self.root.mkdir(parents=True, exist_ok=True)
            (self.root / 'services.json').write_text('{}\n')
            return
        try:
            for gpu in dict.fromkeys(gpu_ids):
                self._start(gpu)
        except BaseException:
            self.close()
            raise
        atexit.register(self.close)

    def _control(self, record, command):
        return subprocess.run(
            ["nvidia-cuda-mps-control"], input=command + "\n", text=True,
            capture_output=True, timeout=20,
            env={**os.environ, "CUDA_VISIBLE_DEVICES": record["uuid"],
                 "CUDA_MPS_PIPE_DIRECTORY": record["pipe"],
                 "CUDA_MPS_LOG_DIRECTORY": record["log"]},
        )

    def _start(self, gpu):
        uuid = subprocess.check_output(
            ["nvidia-smi", "-i", str(gpu), "--query-gpu=uuid", "--format=csv,noheader"],
            text=True, timeout=20,
        ).strip()
        if not uuid.startswith("GPU-") or "\n" in uuid:
            raise RuntimeError(f"Cannot resolve physical GPU {gpu}: {uuid!r}")
        # A short private path also avoids Unix socket path-length limits.
        lock_dir = Path(tempfile.gettempdir()) / f"robolab-mps-{os.getuid()}"
        lock_dir.mkdir(mode=0o700, exist_ok=True)
        if lock_dir.is_symlink() or lock_dir.stat().st_uid != os.getuid():
            raise RuntimeError(f"Unsafe MPS directory: {lock_dir}")
        # TMPDIR differs between experiments: a lock there cannot prevent two
        # launchers from assigning four residents each to the same GPU.
        owners = MPS_OWNER_ROOT / str(os.getuid())
        owners.mkdir(parents=True, mode=0o700, exist_ok=True)
        if owners.is_symlink() or owners.stat().st_uid != os.getuid():
            raise RuntimeError(f"Unsafe MPS ownership directory: {owners}")
        lock = (owners / f"{uuid}.lock").open("a")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock.close()
            raise RuntimeError(f"GPU {gpu} already has a RoboLab MPS owner") from None
        legacy = _legacy_mps_owner(gpu, uuid)
        if legacy is not None:
            lock.close()
            raise RuntimeError(f"GPU {gpu} already has an MPS controller: {legacy}")
        pipe = Path(tempfile.mkdtemp(prefix="p-", dir=lock_dir))
        log = self.root / f"gpu-{gpu}" / pipe.name
        record = {"uuid": uuid, "pipe": str(pipe), "log": str(log)}
        self._owned.append((record, lock))
        log.mkdir(parents=True, exist_ok=True)
        env = {**os.environ, "CUDA_VISIBLE_DEVICES": uuid,
               "CUDA_MPS_PIPE_DIRECTORY": str(pipe), "CUDA_MPS_LOG_DIRECTORY": str(log)}
        started = subprocess.run(["nvidia-cuda-mps-control", "-d"], env=env,
                                 capture_output=True, text=True, timeout=20)
        if started.returncode:
            raise RuntimeError(f"MPS GPU {gpu} failed: {started.stderr}")
        deadline = time.monotonic() + 10
        while True:
            ready = self._control(record, "get_server_list")
            if ready.returncode == 0:
                break
            if time.monotonic() >= deadline:
                raise RuntimeError(f"MPS GPU {gpu} not ready: {ready.stderr}")
            time.sleep(0.1)
        self.records[str(gpu)] = record
        (self.root / "services.json").write_text(json.dumps(self.records, indent=2) + "\n")

    def environment(self, env: dict[str, str]) -> dict[str, str]:
        result = {**env, MAP_KEY: json.dumps(self.records)}
        # Single-task controllers and direct replay children use this binding.
        if len(self.records) == 1:
            return gpu_environment(result, next(iter(self.records)))
        if not self.records:
            result.pop("CUDA_MPS_PIPE_DIRECTORY", None)
            result.pop("CUDA_MPS_LOG_DIRECTORY", None)
        result.pop("CUDA_MPS_PIPE_DIRECTORY", None)
        result.pop("CUDA_MPS_LOG_DIRECTORY", None)
        return result

    def close(self):
        # Only quit our private controllers. Failed cleanup retains ownership
        # and emits durable evidence instead of silently starting a second one.
        for record, lock in list(reversed(self._owned)):
            try:
                result = self._control(record, "quit")
                stopped = result.returncode == 0 or not (Path(record["pipe"]) / "control").exists()
                payload = {"returncode": result.returncode, "stderr": result.stderr,
                           "stopped": stopped}
            except Exception as exc:
                stopped = False
                payload = {"stopped": False, "error": str(exc)}
            log = Path(record["log"])
            log.mkdir(parents=True, exist_ok=True)
            (log / "cleanup.json").write_text(json.dumps(payload, indent=2) + "\n")
            if not stopped:
                print(f"MPS cleanup failed; see {log / 'cleanup.json'}", flush=True)
                continue
            lock.close()
            self._owned.remove((record, lock))


class MpsResourceUnavailable(RuntimeError):
    """A private GPU service needs recovery before another trial can start."""


def quarantined_mps_gpus(gpu_ids) -> list[str]:
    mapping = json.loads(os.environ.get(MAP_KEY, '{}'))
    return [str(gpu) for gpu in dict.fromkeys(gpu_ids)
            if (record := mapping.get(str(gpu))) is not None
            and (Path(record['log']) / 'client-retirement-failure.json').exists()]


def ensure_mps_available(gpu) -> None:
    blocked = quarantined_mps_gpus([gpu])
    if blocked:
        raise MpsResourceUnavailable(f'MPS GPU {blocked[0]} requires resource recovery; no trial was started')


class MpsClientTerminationError(RuntimeError):
    """GPU work could not be retired safely; the CPU client must not be killed."""


def terminate_mps_client(pid: int, record: dict | None) -> dict:
    """Retire one owned client's CUDA contexts before sending exit signals.

    NVIDIA's Legacy MPS v2 terminate_client returns only after the target's
    contexts are terminated. Killing a busy client first can corrupt the server
    shared with other workers. A failed control request must never fall through
    to SIGKILL. A private record is supplied by the launcher's MPS pool.
    """
    if record is None:
        return {'pid': pid, 'status': 'mps_disabled'}
    evidence = {'at': time.time(), 'pid': pid, 'pipe': record['pipe']}
    env = {**os.environ, 'CUDA_VISIBLE_DEVICES': record['uuid'],
           'CUDA_MPS_PIPE_DIRECTORY': record['pipe'], 'CUDA_MPS_LOG_DIRECTORY': record['log']}

    def control(command, timeout):
        result = subprocess.run(['nvidia-cuda-mps-control'], input=command + '\n',
                                text=True, capture_output=True, env=env, timeout=timeout)
        if result.returncode:
            raise MpsClientTerminationError(f'MPS control {command!r} failed: {result.stderr.strip()}')
        return result.stdout.strip()

    # One control transaction per private service; a blocked termination must
    # not interleave with another client's list/terminate transaction.
    lock = _CLIENT_RETIREMENT_LOCKS.setdefault(record['pipe'], threading.Lock())
    lock.acquire()
    try:
        process = Path('/proc') / str(pid)
        if not process.exists():
            evidence['status'] = 'already_exited'
        else:
            if process.stat().st_uid != os.getuid():
                raise MpsClientTerminationError('Refusing to retire a foreign UID client')
            pipe = Path(record['pipe'])
            if pipe.is_symlink() or pipe.stat().st_uid != os.getuid():
                raise MpsClientTerminationError('MPS pipe is not an owned private directory')
            listing = control('ps', 5).splitlines()
            if not listing or listing[0].split()[:3] != ['PID', 'ID', 'SERVER']:
                raise MpsClientTerminationError('Invalid MPS client listing; refusing an unverified kill')
            servers = set()
            for line in listing[1:]:
                fields = line.split()
                if len(fields) >= 3 and fields[0] == str(pid) and fields[2].isdigit():
                    servers.add(int(fields[2]))
            evidence['servers'] = sorted(servers)
            for server in sorted(servers):
                output = control(f'terminate_client {server} {pid}', 20)
                if output != '0':
                    raise MpsClientTerminationError(f'MPS client {pid} termination returned {output!r}')
            evidence['status'] = 'retired' if servers else 'not_connected'
    except Exception as error:
        evidence.update(status='failed', error=f'{type(error).__name__}: {error}')
        # Quarantine this private service, not merely this one Python thread.
        # Pending seeds must remain pending rather than become fake executions.
        marker = Path(record['log']) / 'client-retirement-failure.json'
        try:
            with marker.open('x') as stream:
                stream.write(json.dumps(evidence, indent=2) + '\n')
        except FileExistsError:
            pass
        raise MpsClientTerminationError(f'Cannot safely signal MPS client {pid}: {error}') from error
    finally:
        try:
            log = Path(record['log']) / 'client-retirement.jsonl'
            with log.open('a') as stream:
                stream.write(json.dumps(evidence) + '\n')
        finally:
            lock.release()
    return evidence
