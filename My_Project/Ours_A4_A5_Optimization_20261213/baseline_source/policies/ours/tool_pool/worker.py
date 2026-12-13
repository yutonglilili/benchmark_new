"""One fresh public tool or private critic call inside the shared OS jail."""

import faulthandler
import json
import os
from pathlib import Path
import resource
import sys
import time

from policies.ours.runtime import encode, restore_public
from policies.ours.tool_pool.runtime_public import same_value
from robolab.benchmark.landlock_exec import enter_task_tmp, _install_policy


def main():
    started = time.monotonic()
    # Native solvers can size thread pools from CPU affinity even when BLAS
    # and OpenMP are single-threaded. Keep each offline call on one allowed CPU.
    available = sorted(os.sched_getaffinity(0))
    cpu = available[os.getpid() % len(available)]
    os.sched_setaffinity(0, {cpu})
    faulthandler.enable()
    import numpy as np

    job = Path(sys.argv[1]).resolve()
    request = json.loads((job / "input/request.json").read_text())
    response_path = job / "scratch/result.json"
    try:
        neutral = Path("/tmp/input")
        enter_task_tmp(
            job / "scratch",
            {neutral: job / "input"},
            readonly=(neutral,),
            actor_root=job / "jail",
            expose_proc=False,
        )
        response_path = Path("/tmp/result.json")
        _install_policy(neutral, private_rw_roots=(Path("/tmp"),), read_only_roots=(neutral,))
        os.chdir("/tmp")
        os.environ.clear()
        os.environ.update(HOME="/tmp", TMPDIR="/tmp", PYTHONDONTWRITEBYTECODE="1")
        roots = (Path(__file__).resolve().parents[3], Path(__file__).resolve().parent)
        sys.path[:] = [p for p in sys.path if p and not any(Path(p).resolve().is_relative_to(r) for r in roots)]
        sys.path.insert(0, str(neutral))
        sys.argv[:] = ["offline_worker"]
        job = Path("/tmp")
        import tempfile

        tempfile.tempdir = "/tmp"
        resource.setrlimit(resource.RLIMIT_AS, (request["memory_mb"] * 1024**2,) * 2)
        resource.setrlimit(resource.RLIMIT_FSIZE, (request["max_bytes"],) * 2)
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    except BaseException as exc:
        response = {"status": "infrastructure_error", "error": type(exc).__name__ + ": " + str(exc)}
    else:
        from call_core import run_call
        setup_seconds = time.monotonic()-started
        response = run_call(request, neutral, Path("/tmp"))
        response.setdefault("timing",{})["trusted_import_isolation_seconds"] = setup_seconds
    serializing = time.monotonic()
    try:
        data = json.dumps(response, allow_nan=False)
    except (TypeError, ValueError, OverflowError, MemoryError) as exc:
        # A critic returning NaN or a non-JSON value is an implementation
        # error, not a mysterious worker loss eligible for a quality score.
        data = json.dumps({"status": "error", "error": "invalid serialized result: " + str(exc)})
    data = data.encode()
    if len(data) > request["max_bytes"]:
        data = json.dumps({"status": "resource_limit", "error": "serialized output exceeds the offline file limit"}).encode()
    pending = response_path.with_suffix(".pending")
    pending.write_bytes(data)
    pending.replace(response_path)
    response_path.with_name("output_timing.json").write_text(json.dumps(dict(output_encode_write_seconds=time.monotonic()-serializing)))


if __name__ == "__main__":
    main()
