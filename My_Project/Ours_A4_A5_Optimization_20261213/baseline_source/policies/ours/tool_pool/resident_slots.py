"""Durable Ours worker services. One serial request per slot, explicit retirement."""
from contextvars import ContextVar
from pathlib import Path
import time

from .storage import identity, locked, publish, read_json

SLOT = ContextVar("ours_native_slot", default=None)


def bound_dispatch(request_path):
    request_path=Path(request_path)
    request=read_json(request_path)
    dispatch=read_json(request_path.parent/"resident_dispatch.json")
    service=read_json(dispatch["service"])
    if dispatch["identity"]!=identity([str(request_path),request]) or dispatch["job_id"]!=service["job_id"]:
        raise RuntimeError("resident dispatch request/job identity mismatch")
    if any(service[k]!=request[k] for k in ("config","task","gpu","phase","experiment_root")):
        raise RuntimeError("resident dispatch service scope mismatch")
    return dispatch


def confirm_original_stop(state, clearance=None, *, binding=None):
    """Only the bound subreaper's whole-job proof permits service retirement.

    Sampled owners, PID disappearance and old clearances never upgrade a false
    terminal. Trial completion is separately established by load_trial_finish.
    """
    binding = binding or {}
    result = state.get("result",{})
    if (state.get("state") != "terminal" or result.get("process_tree_stopped") is not True
            or result.get("stop_scope") != "subreaper_owned_descendants_v2"):
        raise RuntimeError("original service/job stop unconfirmed; sampled owners are not whole-tree proof")
    if binding.get("job_id") is not None and result.get("job_id") != binding["job_id"]:
        raise RuntimeError("stop receipt job identity mismatch")
    proof = dict(binding=binding,scope=result["stop_scope"],terminal_identity=identity(result))
    if clearance is not None:
        if clearance.exists():
            previous=read_json(clearance)
            if any(previous.get(k)!=v for k,v in proof.items()):
                raise RuntimeError("stop clearance does not match original receipt")
        else:
            publish(clearance,dict(proof,confirmed_at=time.time(),reason="bound subreaper confirmed owned descendants stopped"))
    return proof


class ResidentSlots:
    def __init__(self, root, jobs, python, cancelled):
        self.root, self.jobs, self.python, self.cancelled = Path(root), jobs, python, cancelled

    @staticmethod
    def completed_trial(request_path,request,job,token,value):
        """A finalized original trial and retirement of its service are separate."""
        if value.get("identity")!=token:raise RuntimeError("resident request acknowledgement mismatch")
        if not value.get("reusable"):return None
        from .monitor import load_trial_finish
        finish=load_trial_finish(request_path)
        delivered=read_json(request_path.parent/"native-response.json")
        if (delivered.get("resident_request_id")!=token or delivered.get("trial_finish")!=finish
                or value.get("trial_finish")!=finish or not finish["reusable"]
                or delivered.get("trial",{}).get("status")!="complete"
                or delivered.get("task_tmp")!=request["policy_tmp"]):
            raise RuntimeError("resident response/ack trial receipt mismatch")
        return dict(state="terminal",resident_job=job,result=dict(process_stop_cause="returned",
            process_tree_stopped=finish["process_tree_stopped"],service_process_tree_stopped=False,
            isolation_scope="trial policy tree stopped; service retirement is separate",resident_job=job))

    def dispatch(self, request_path, spec):
        from robolab.benchmark.aspire_execution import ROOT
        request = read_json(request_path)
        slot = SLOT.get()
        if slot is None:
            slot = 0
        dispatch_file = request_path.parent / "resident_dispatch.json"
        prior = bound_dispatch(request_path) if dispatch_file.exists() else None
        base = Path(prior["service"]).parent.parent if prior else self.root / request["phase"] / f"slot_{slot:02d}"
        with locked(base / "trial.lock"):
            generations = sorted(base.glob("generation_*"))
            current = Path(prior["service"]).parent if prior else generations[-1] if generations else None
            if current:
                job = read_json(current / "service.json")["job_id"]
                if prior and not (self.cancelled is not None and self.cancelled.is_set()):
                    ack=current/"completed"/(prior["identity"]+".json")
                    if ack.exists():
                        try:completed=self.completed_trial(request_path,request,job,prior["identity"],read_json(ack))
                        except (RuntimeError,ValueError,KeyError,FileNotFoundError):completed=None
                        if completed is not None:return completed
            from robolab.benchmark.cuda_mps import ensure_mps_available
            cancelled=self.cancelled is not None and self.cancelled.is_set()
            if not cancelled:ensure_mps_available(request['gpu'])
            if current:
                state = self.jobs.wait(job, cancelled=self.cancelled, observe_seconds=.1)
                if state["state"] != "running":
                    self.require_stopped(state, current / "retirement_clearance.json",binding=dict(job_id=job,service=str(current/"service.json")))
                    if prior:
                        ack = current / "completed" / (prior["identity"] + ".json")
                        if not ack.exists() or not read_json(ack).get("reusable"):
                            return dict(state, resident_job=job)
                    else:
                        current = None
            if current is None:
                if cancelled:raise InterruptedError("native request cancelled before dispatch")
                current = base / f"generation_{len(generations):05d}"
                cfg = dict(config=request["config"], task=request["task"], gpu=request["gpu"],
                           phase=request["phase"], experiment_root=request["experiment_root"])
                job = "resident_" + identity([str(current), cfg])
                publish(current / "service.json", dict(cfg, job_id=job))
                service_spec = dict(spec, argv=[self.python, "-B", "-m", "policies.ours.tool_pool.robot_job",
                                               "--serve", str(current / "service.json")], cwd=str(ROOT))
                self.jobs.submit(job, service_spec)
            config = read_json(current / "service.json")
            if any(config[k] != request[k] for k in ("config", "task", "gpu", "phase", "experiment_root")):
                raise RuntimeError("resident slot identity changed")
            # The slot lock covers queue publication, completion and retirement.
            token = identity([str(request_path), request])
            publish(dispatch_file, dict(service=str(current / "service.json"), job_id=job, identity=token))
            publish(current / "requests" / (token + ".json"), dict(request=str(request_path), identity=token))
            receipt_error = None
            while True:
                response = request_path.parent / "native-response.json"
                ack = current / "completed" / (token + ".json")
                cancelled = self.cancelled is not None and self.cancelled.is_set()
                if cancelled:
                    self.jobs.cancel(job)
                if ack.exists() and not cancelled:
                    try:
                        value = read_json(ack)
                        if value.get("identity") != token:
                            raise RuntimeError("resident request acknowledgement mismatch")
                        if value.get("reusable") and response.exists() and receipt_error is None:
                            return self.completed_trial(request_path,request,job,token,value)
                    except (RuntimeError,ValueError,KeyError,FileNotFoundError) as exc:
                        receipt_error = f"invalid trial finalization: {type(exc).__name__}: {exc}"
                    self.jobs.cancel(job)
                state = self.jobs.wait(job, cancelled=self.cancelled, observe_seconds=.2)
                if state["state"] != "running":
                    # No second attempt until the supervisor confirms retirement.
                    if state["state"] == "terminal":
                        state = dict(state,diagnostics=dict(
                            service_process_tree_stopped=state["result"]["process_tree_stopped"],
                            receipt_error=receipt_error))
                    return dict(state, resident_job=job)

    @staticmethod
    def require_stopped(state, clearance=None, *, binding=None):
        return confirm_original_stop(state,clearance,binding=binding)

    def close(self):
        errors = []
        for path in sorted(self.root.glob("*/slot_*/generation_*/service.json")):
            try:
                job = read_json(path)["job_id"]
                state = self.jobs.wait(job, observe_seconds=.1)
                if state["state"] == "running":
                    if not (path.parent / "stop.json").exists():
                        publish(path.parent / "stop.json", dict(stop=True, requested_at=time.time(), job_id=job))
                    until = time.monotonic() + 10
                    while state["state"] == "running" and time.monotonic() < until:
                        state = self.jobs.wait(job, observe_seconds=.2)
                    if state["state"] == "running":
                        self.jobs.cancel(job)
                        while state["state"] == "running":
                            state = self.jobs.wait(job, observe_seconds=1)
                self.require_stopped(state,path.parent/"retirement_clearance.json",binding=dict(job_id=job,service=str(path)))
                closed = path.parent/"service_stopped.json"
                if not closed.exists():
                    publish(closed,dict(job_id=job,confirmed_at=time.time(),
                        scope="original subreaper owned tree",terminal_identity=identity(state["result"])))
            except RuntimeError as exc:
                errors.append(exc)
        if errors:
            for error in errors[1:]:
                errors[0].add_note(str(error))
            raise errors[0]
