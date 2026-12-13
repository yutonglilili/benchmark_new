import hashlib
import re
import signal
import time
from pathlib import Path
from .storage import experiment_root, identity, publish, publish_bytes, read_json


# These calls return public observations. Offline use requires a matching
# recorded call at this case's capture and never starts a robot or service.
from .ours_public_api import FROZEN_READS


class IsolatedCalls:
    """Public-job adapter. Tool workers receive inputs, never a reference file.

    Every call has a fresh interpreter and scratch.
    """

    def __init__(self, root, *, python, execution_seconds=300, cancelled=None, stage_subtask=False, parent_budget_path=None):
        from robolab.benchmark.process_job import ProcessJobs

        self.root = experiment_root(root)
        self.python, self.seconds, self.cancelled = str(python), execution_seconds, cancelled
        self.jobs = ProcessJobs(self.root / "jobs")
        self.stage_subtask, self.parent_budget_path = stage_subtask, parent_budget_path

    def call(self, source, request, *, call_id, public_files=None):
        started = time.monotonic()
        original_call_id = call_id
        if self.stage_subtask:
            sequence = 0
            while True:
                candidate = original_call_id + "_subtask_" + str(sequence)
                previous = self.jobs.query(candidate)
                if previous["state"] == "terminal" and previous["result"]["process_stop_cause"] == "cancelled" and previous["result"]["process_tree_stopped"]:
                    sequence += 1
                    continue
                call_id = candidate
                break
        request = request | {"memory_mb": 4096, "max_bytes": 32 * 1024 * 1024}
        directory = self.root / "calls" / identity(call_id)
        for name in ("input", "scratch", "jail"):
            (directory / name).mkdir(parents=True, exist_ok=True)
        code = source.encode() if isinstance(source, str) else source
        publish_bytes(directory / "input/submitted.py", code)
        publish(directory / "input/request.json", request)
        for name, data in (public_files or {}).items():
            if Path(name).is_absolute() or ".." in Path(name).parts or name in ("submitted.py", "request.json"):
                raise ValueError("public helper file escapes offline input")
            publish_bytes(directory / "input" / name, data.encode() if isinstance(data, str) else data)
        from robolab.benchmark.aspire_execution import ROOT

        spec = dict(
            argv=[self.python, "-B", "-m", "policies.ours.tool_pool.worker", str(directory)],
            cwd=str(ROOT),
            budget_path=str(directory / "budget.json"),
            budget_id=call_id,
            seconds=self.seconds,
            purpose="business",
            inherit_environment=False,
            environment={
                "HOME": str(directory / "scratch"),
                "TMPDIR": str(directory / "scratch"),
                "OPENBLAS_NUM_THREADS": "1",
                "OMP_NUM_THREADS": "1",
                **({"ROBOLAB_NATIVE_LS": __import__("os").environ["ROBOLAB_NATIVE_LS"]} if "ROBOLAB_NATIVE_LS" in __import__("os").environ else {}),
            },
        )
        if self.stage_subtask:
            from robolab.benchmark.process_job import _process_identity
            import os
            for name in ("budget_path", "budget_id", "seconds", "purpose"):
                spec.pop(name)
            spec.update(budget_owner="stage_subtask", resource_seconds=self.seconds,
                        parent_owner=_process_identity(os.getpid()), parent_budget_path=self.parent_budget_path)
        issued = self.jobs.directory(call_id) / "request.json"
        if self.stage_subtask and issued.exists():
            previous_spec = read_json(issued)["request"]
            if {k:v for k,v in spec.items() if k != "parent_owner"} != {k:v for k,v in previous_spec.items() if k != "parent_owner"}:
                raise RuntimeError("issued stage subtask changed")
            spec = previous_spec
        materialized = time.monotonic()
        self.jobs.submit(call_id, spec)
        while True:
            state = self.jobs.wait(call_id, cancelled=self.cancelled, observe_seconds=30)
            if state["state"] == "running":
                continue  # An observation timeout never authorizes a restart.
            if state["state"] != "terminal":
                return {"status": "infrastructure_error", "error": state["error"]}
            terminal = state["result"]
            timing_file=directory / "parent_timing.json"
            if not timing_file.exists():
                publish(timing_file, dict(
                    scope="parent; wait includes worker execution and owned child cleanup",
                    materialize_encode_seconds=materialized-started,
                    dispatch_wait_cleanup_seconds=time.monotonic()-materialized,
                    wall_seconds=time.monotonic()-started))
            if (self.stage_subtask and terminal["process_stop_cause"] == "cancelled" and terminal["process_tree_stopped"]
                    and not (self.cancelled is not None and self.cancelled.is_set())):
                return self.call(source, request, call_id=original_call_id, public_files=public_files)
            if terminal["process_stop_cause"] == "cancelled":
                raise InterruptedError("offline job cancelled; stop the entire task")
            if not terminal["process_tree_stopped"]:
                return {"status": "infrastructure_error", "error": "old worker tree not isolated"}
            result = directory / "scratch/result.json"
            if terminal["process_stop_cause"] == "timeout":
                return {
                    "status": "resource_limit"
                    if (directory / "scratch/ready.json").is_file()
                    else "infrastructure_error",
                    "error": "offline execution budget exhausted",
                }
            if not result.is_file():
                rc = terminal.get("returncode")
                faults = (signal.SIGABRT, signal.SIGBUS, signal.SIGFPE, signal.SIGILL, signal.SIGSEGV)
                ready = directory / "scratch/ready.json"
                if (terminal["process_stop_cause"] == "worker_error" and ready.is_file()
                        and any(rc in (-sig, 128 + sig) for sig in faults)):
                    log = self.jobs.directory(call_id) / "worker.log"
                    with log.open("rb") as stream:
                        stream.seek(max(0, log.stat().st_size - 65536))
                        tail = stream.read().decode(errors="replace")
                    _, marker, trace = tail.rpartition("Fatal Python error: ")
                    stack = trace.split("Extension modules:", 1)[0]
                    frames = re.findall(r'(?m)^  File "/tmp/input/submitted\.py", line \d+ in (.+)$', stack)
                    if marker and frames:
                        return {"status": "import_error" if frames == ["<module>"] else "error",
                                "error": f"native fault in submitted code (worker exit {rc}): {stack.splitlines()[0]}",
                                "traceback": stack[:4000]}
                if ready.is_file():
                    return {"status": "resource_limit" if rc in (-signal.SIGXFSZ,128+signal.SIGXFSZ) else "error",
                            "error": f"offline worker exited after starting submitted code without a result (exit {rc}); see {self.jobs.directory(call_id)/'worker.log'}"}
                return {
                    "status": "infrastructure_error",
                    "error": "worker returned without complete response",
                }
            return read_json(result)

    @staticmethod
    def semantic_identity():
        folder = Path(__file__).parent
        names = ("sandbox.py", "worker.py", "call_core.py", "runtime_public.py", "dependency_core.py",
                 "ours_public_api.py", "ours_critic_api.py", "critic_math.py", "scoring_core.py", "validation.py")
        sources = {name:hashlib.sha256((folder/name).read_bytes()).hexdigest() for name in names}
        sources["codec"] = hashlib.sha256((folder.parent/"runtime.py").read_bytes()).hexdigest()
        benchmark = folder.parents[2]/"robolab/benchmark"
        for name in ("landlock_exec.py","process_job.py"):
            sources[name] = hashlib.sha256((benchmark/name).read_bytes()).hexdigest()
        import os
        if os.environ.get("ROBOLAB_NATIVE_LS"):
            sources["native_ls"] = hashlib.sha256(Path(os.environ["ROBOLAB_NATIVE_LS"]).read_bytes()).hexdigest()
        from importlib.metadata import version
        return identity(dict(sources=sources, libraries={name:version(name) for name in ("numpy", "jsonschema", "referencing", "jsonschema-specifications")}))

    def execute(self, mode, code, request, helpers=None):
        api = Path(__file__).with_name("ours_critic_api.py")
        # Candidate processes get public inputs and interface definitions only.
        fields = {
            "tool": {"inputs"},
            "prepare": {"inputs"},
            "critic": {"inputs", "output", "references", "parameters"},
            "effect": {"inputs", "references", "parameters"},
            "classify": {"inputs", "references", "parameters"},
            "import": {"inputs", "entries"},
        }
        optional = {"tool": {"native_bindings", "recorded_read"}}.get(mode, set())
        if set(request) - optional != fields[mode]:
            raise ValueError("invalid isolated job fields")
        files = dict(helpers or {})
        files["ours_public_api.py"] = api.with_name("ours_public_api.py").read_bytes()
        files["call_core.py"] = api.with_name("call_core.py").read_bytes()
        files["tool_runtime.py"] = api.with_name("runtime_public.py").read_bytes()
        files["public_codec.py"] = api.parent.parent.joinpath("runtime.py").read_bytes()
        files["validation.py"] = api.with_name("validation.py").read_bytes()
        if mode in ("critic", "effect", "classify"):
            files["ours_critic_api.py"] = api.read_bytes()
            files["critic_math.py"] = api.with_name("critic_math.py").read_bytes()
            refs = {key: dict(ref) for key, ref in request["references"].items()}
            for ref in refs.values():
                assets = ref.pop("asset_files", {})
                for name, path in assets.items():
                    data = path if isinstance(path,bytes) else Path(path).read_bytes()
                    if name in files and files[name] != data:
                        raise ValueError("incompatible historical models within one checkpoint")
                    files[name] = data
            request = dict(request, references=refs)
        job_id = "offline_" + identity(
            [
                self.semantic_identity(), dict(python=self.python, execution_seconds=self.seconds, memory_mb=4096, max_bytes=32*1024*1024),
                mode,
                code,
                request,
                {
                    k: __import__("hashlib").sha256(v.encode() if isinstance(v, str) else v).hexdigest()
                    for k, v in files.items()
                },
            ]
        )
        response = self.call(code, dict(request, mode=mode), call_id=job_id, public_files=files)
        # Raw worker details retain timings. Formal case/error objects must not
        # acquire a nondeterministic diagnostic in their scientific identity.
        response.pop("timing",None)
        if response["status"] == "infrastructure_error":
            raise RuntimeError(response["error"])
        return response
