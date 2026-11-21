from pathlib import Path
from .storage import experiment_root, identity, publish, publish_bytes, read_json


# These calls return public observations. Offline use requires a matching
# recorded call at this case's capture and never starts a robot or service.
FROZEN_READS = frozenset({
    "get_env_observation", "get_object_pose", "get_sam3_mask", "get_current_joint_positions",
    "get_current_eef_pose", "get_robot_relative_eef_pose", "get_robot_position",
    "get_room_context", "check_object_in_hand",
})


class IsolatedCalls:
    """Public-job adapter. Tool workers receive inputs, never a reference file.

    Every call has a fresh interpreter and scratch; this is also the primitive
    used by builder smoke and by the trusted candidate batch coordinator.
    """

    def __init__(self, root, *, python, execution_seconds=300, cancelled=None):
        from robolab.benchmark.process_job import ProcessJobs

        self.root = experiment_root(root)
        self.python, self.seconds, self.cancelled = str(python), execution_seconds, cancelled
        self.jobs = ProcessJobs(self.root / "jobs")

    def call(self, source, request, *, call_id, public_files=None):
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
            },
        )
        self.jobs.submit(call_id, spec)
        while True:
            state = self.jobs.wait(call_id, cancelled=self.cancelled, observe_seconds=30)
            if state["state"] == "running":
                continue  # An observation timeout never authorizes a restart.
            if state["state"] != "terminal":
                return {"status": "infrastructure_error", "error": state["error"]}
            terminal = state["result"]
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
                return {
                    "status": "infrastructure_error",
                    "error": "worker returned without complete response",
                }
            return read_json(result)

    def execute(self, mode, code, request, helpers=None, *, replicate=0):
        api = Path(__file__).with_name("ours_critic_api.py")
        # Candidate processes get public inputs and interface definitions only.
        fields = {
            "fixture": {"inputs", "schema"},
            "tool": {"inputs", "contract"},
            "prepare": {"inputs", "schema"},
            "critic": {"inputs", "output", "references", "parameters"},
            "calibration": {"inputs", "output", "references", "parameters", "schema"},
            "effect": {"inputs", "references", "parameters"},
            "smoke": {"inputs"},
        }
        optional = {"native_bindings", "recorded_read"} if mode == "tool" else set()
        if set(request) - optional != fields[mode]:
            raise ValueError("invalid isolated job fields")
        files = dict(helpers or {})
        files["ours_public_api.py"] = api.with_name("ours_public_api.py").read_bytes()
        if mode in ("critic", "calibration", "effect"):
            files["ours_critic_api.py"] = api.read_bytes()
            refs = {key: dict(ref) for key, ref in request["references"].items()}
            for ref in refs.values():
                assets = ref.pop("asset_files", {})
                for name, path in assets.items():
                    data = Path(path).read_bytes()
                    if name in files and files[name] != data:
                        raise ValueError("incompatible historical models within one checkpoint")
                    files[name] = data
            request = dict(request, references=refs)
        job_id = "offline_" + identity(
            [
                mode,
                replicate,
                code,
                request,
                {
                    k: __import__("hashlib").sha256(v.encode() if isinstance(v, str) else v).hexdigest()
                    for k, v in files.items()
                },
            ]
        )
        response = self.call(code, dict(request, mode=mode), call_id=job_id, public_files=files)
        if response["status"] == "infrastructure_error":
            raise RuntimeError(response["error"])
        return response
