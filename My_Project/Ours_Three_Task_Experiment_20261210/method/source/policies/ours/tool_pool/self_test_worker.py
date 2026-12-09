"""Fresh, resource-bounded single-call child of self_test.py (no simulator)."""
import json
import os
from pathlib import Path
import resource
import sys
import time


def call(root):
    started = time.monotonic()
    import numpy as np
    from call_core import run_call
    from self_test_isolation import _install_policy
    request = json.loads((root / "input/request.json").read_text())
    # Retain trusted loaded codec/dispatch only. Submitted code can read its own
    # immutable input files and mutable scratch, never other cases/references.
    inputs = Path(__file__).resolve().parent
    _install_policy(root / "input", private_rw_roots=(root / "scratch",), read_only_roots=(root / "input",))
    os.chdir(root / "scratch")
    os.environ.clear()
    os.environ.update(HOME=str(root / "scratch"), TMPDIR=str(root / "scratch"), PYTHONDONTWRITEBYTECODE="1")
    import tempfile
    tempfile.tempdir = str(root / "scratch")
    sys.path[:] = [str(root / "input"), *[p for p in sys.path if p and not Path(p).resolve().is_relative_to(inputs)]]
    resource.setrlimit(resource.RLIMIT_AS, (4096 * 1024**2,) * 2)
    resource.setrlimit(resource.RLIMIT_FSIZE, (32 * 1024**2,) * 2)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    setup_seconds = time.monotonic()-started
    result = run_call(request, root / "input", root / "scratch")
    result.setdefault("timing",{})["trusted_import_isolation_seconds"] = setup_seconds
    serializing = time.monotonic()
    try:
        data = json.dumps(result, allow_nan=False)
    except (TypeError, ValueError) as exc:
        data = json.dumps(dict(status="error", error="invalid serialized result: " + str(exc)))
    (root / "scratch/result.json").write_text(data)
    (root / "scratch/output_timing.json").write_text(json.dumps(dict(output_encode_write_seconds=time.monotonic()-serializing)))


def main():
    # A nested user namespace may be disabled by the enclosing Bash sandbox.
    # Use its namespace plus a call-local subreaper and tighter Landlock roots.
    import ctypes
    import signal
    import time
    root = Path(sys.argv[1]).resolve()
    cpus = sorted(os.sched_getaffinity(0));os.sched_setaffinity(0,{cpus[os.getpid()%len(cpus)]})
    if ctypes.CDLL(None).prctl(36,1,0,0,0):
        raise RuntimeError("cannot establish self-test child ownership")
    stopped = [False]
    def stop(signum, frame):
        stopped[0] = True
    for sig in (signal.SIGINT,signal.SIGTERM):
        signal.signal(sig,stop)
    pid = os.fork()
    if not pid:
        for sig in (signal.SIGINT,signal.SIGTERM):
            signal.signal(sig,signal.SIG_DFL)
        try:
            call(root)
        finally:
            sys.stdout.flush();sys.stderr.flush()
            ctypes.CDLL(None).fflush(None)
        os._exit(0)
    def children():
        result=set();pending=[os.getpid()]
        while pending:
            parent=pending.pop()
            for file in Path(f"/proc/{parent}/task").glob("*/children"):
                try: values=[int(p) for p in file.read_text().split()]
                except FileNotFoundError:continue
                for child in values:
                    if child not in result:result.add(child);pending.append(child)
        return result
    while True:
        done,status=os.waitpid(pid,os.WNOHANG)
        if done or stopped[0]:break
        time.sleep(.03)
    cleanup_started=time.monotonic()
    until=cleanup_started+3
    while True:
        for child in children():
            try:os.kill(child,signal.SIGKILL)
            except ProcessLookupError:pass
        try:
            while os.waitpid(-1,os.WNOHANG)[0]:pass
        except ChildProcessError:break
        if time.monotonic()>=until:
            raise RuntimeError("self-test descendant cleanup unconfirmed")
        time.sleep(.03)
    (root/"child_cleanup_timing.json").write_text(json.dumps(dict(owned_child_cleanup_seconds=time.monotonic()-cleanup_started)))
    if stopped[0]:return 1
    return os.waitstatus_to_exitcode(status)


if __name__ == "__main__":
    raise SystemExit(main())
