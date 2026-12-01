"""Durable Ours worker services. One serial request per slot, explicit retirement."""
from contextvars import ContextVar
from pathlib import Path
import time

from .storage import identity, locked, publish, read_json

SLOT = ContextVar("ours_native_slot", default=None)


class ResidentSlots:
    def __init__(self, root, jobs, python, cancelled):
        self.root, self.jobs, self.python, self.cancelled = Path(root), jobs, python, cancelled

    def dispatch(self, request_path, spec):
        from robolab.benchmark.aspire_execution import ROOT
        request = read_json(request_path)
        slot = SLOT.get()
        if slot is None:
            slot = 0
        dispatch_file = request_path.parent / "resident_dispatch.json"
        prior = read_json(dispatch_file) if dispatch_file.exists() else None
        base = Path(prior["service"]).parent.parent if prior else self.root / request["phase"] / f"slot_{slot:02d}"
        with locked(base / "trial.lock"):
            generations = sorted(base.glob("generation_*"))
            current = Path(prior["service"]).parent if prior else generations[-1] if generations else None
            if current:
                job = read_json(current / "service.json")["job_id"]
                state = self.jobs.wait(job, cancelled=self.cancelled, observe_seconds=.1)
                if state["state"] != "running":
                    self.require_stopped(state, current / "retirement_clearance.json")
                    if prior:
                        ack = current / "completed" / (prior["identity"] + ".json")
                        if not ack.exists() or not read_json(ack).get("reusable"):
                            return dict(state, resident_job=job)
                    else:
                        current = None
            if current is None:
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
                            from .monitor import load_trial_finish
                            finish = load_trial_finish(request_path)
                            delivered = read_json(response)
                            if (delivered.get("resident_request_id") != token or delivered.get("trial_finish") != finish
                                    or value.get("trial_finish") != finish or not finish["reusable"]
                                    or delivered.get("trial",{}).get("status") != "complete"
                                    or delivered.get("task_tmp") != request["policy_tmp"]):
                                raise RuntimeError("resident response/ack trial receipt mismatch")
                            return dict(state="terminal",resident_job=job, result=dict(process_stop_cause="returned",
                                process_tree_stopped=finish["process_tree_stopped"], service_process_tree_stopped=False,
                                isolation_scope="trial policy tree stopped; resident idle", resident_job=job))
                    except (RuntimeError,ValueError,KeyError,FileNotFoundError) as exc:
                        receipt_error = f"invalid trial finalization: {type(exc).__name__}: {exc}"
                    self.jobs.cancel(job)
                state = self.jobs.wait(job, cancelled=self.cancelled, observe_seconds=.2)
                if state["state"] != "running":
                    # No second attempt until the supervisor confirms retirement.
                    if state["state"] == "terminal":
                        result = dict(state["result"],service_process_tree_stopped=state["result"]["process_tree_stopped"])
                        if receipt_error is not None:
                            result["error"] = receipt_error
                        state = dict(state,result=result)
                    return dict(state, resident_job=job)

    @staticmethod
    def require_stopped(state, clearance=None):
        if state["state"] == "terminal":
            result = state["result"]
            if result["process_tree_stopped"]:
                return
            from robolab.benchmark.process_job import _process_identity
            owners = [owner for owner in result.get("process_owners", []) if owner is not None]
            if owners and all(_process_identity(o["pid"]) != o for o in owners):
                if clearance is not None and not clearance.exists():
                    publish(clearance, dict(process_owners=owners, stopped_at=time.time(),
                                            reason="original service process identities exited after retirement"))
                return
        raise RuntimeError("resident worker stop unconfirmed; refusing redispatch")

    def close(self):
        errors = []
        for path in sorted(self.root.glob("*/slot_*/generation_*/service.json")):
            try:
                job = read_json(path)["job_id"]
                state = self.jobs.wait(job, observe_seconds=.1)
                if state["state"] == "running":
                    publish(path.parent / "stop.json", dict(stop=True))
                    until = time.monotonic() + 10
                    while state["state"] == "running" and time.monotonic() < until:
                        state = self.jobs.wait(job, observe_seconds=.2)
                    if state["state"] == "running":
                        self.jobs.cancel(job)
                        while state["state"] == "running":
                            state = self.jobs.wait(job, observe_seconds=1)
                self.require_stopped(state, path.parent / "retirement_clearance.json")
            except RuntimeError as exc:
                errors.append(exc)
        if errors:
            for error in errors[1:]:
                errors[0].add_note(str(error))
            raise errors[0]
