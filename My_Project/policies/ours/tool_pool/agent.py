from pathlib import Path
from .storage import identity, publish, read_json


class ModelCalls:
    """Ours stage adapter over the shared durable model execution service."""

    def __init__(self, root, model, *, cancelled=None):
        from robolab.benchmark.process_job import ProcessJobs

        self.root, self.model, self.cancelled = Path(root), model, cancelled
        self.jobs = ProcessJobs(self.root / "jobs")

    def run(self, job_id, *, workspace, prompt, scope, budget, purpose):
        import sys
        from robolab.benchmark.aspire_execution import ROOT
        from .storage import publish

        directory = self.root / "calls" / identity(job_id)
        directory.mkdir(parents=True, exist_ok=True)
        state = budget.snapshot()
        request = dict(
            job_id=job_id,
            model=self.model,
            workspace=str(workspace),
            prompt=prompt,
            scope=scope,
            budget_path=str(budget.path),
            budget_id=state["budget_id"],
            seconds=state["limit_seconds"],
            session_id=identity(job_id)[:32],
            instructions="Follow only the current stage packet. Inputs are read-only; write the named files in outputs/.",
        )
        publish(directory / "request.json", request)
        spec = dict(
            argv=[sys.executable, "-B", "-m", "robolab.benchmark.model_job", str(directory / "request.json")],
            cwd=str(ROOT),
            budget_path=str(budget.path),
            budget_id=state["budget_id"],
            seconds=state["limit_seconds"],
            purpose=purpose,
            inherit_environment=True,
        )
        self.jobs.submit(job_id, spec)
        while True:
            state = self.jobs.wait(job_id, cancelled=self.cancelled, observe_seconds=30)
            if state["state"] == "running":
                continue
            if state["state"] != "terminal":
                return {
                    "process_stop_cause": "worker_error",
                    "process_tree_stopped": False,
                    "error": state["error"],
                    "job_id": job_id,
                }
            result = state["result"]
            response = directory / "response.json"
            if response.is_file():
                result = result | {"model_response": read_json(response)}
            return result | {"job_id": job_id}


PROMPTS = {
    "A1": "target_define",
    "A2": "critic_prepare",
    "A3": "inner_propose",
    "A4": "program_compose",
    "A5": "pool_maintain",
}


class DeliveryError(ValueError):
    """A stopped writer submitted an incomplete or invalid unit."""


def regular_file(directory, relative):
    path = Path(relative)
    if path.is_absolute() or ".." in path.parts:
        raise DeliveryError("invalid submission path")
    file = directory / path
    if (
        directory.is_symlink()
        or not file.is_file()
        or file.is_symlink()
        or file.resolve() != directory.resolve() / path
        or file.stat().st_nlink != 1
    ):
        raise DeliveryError("missing or indirect submission file: " + str(path))
    return file


def submission_json(directory, relative, *, require_object=True):
    from .storage import load_json
    path = regular_file(directory, relative)
    try:
        value = load_json(path)
    except (ValueError, RecursionError) as exc:
        raise DeliveryError(f"invalid submission JSON {relative}: {exc}") from exc
    if require_object and not isinstance(value, dict):
        raise DeliveryError(f"{relative} must contain an object")
    return value


def identifier(text):
    import re

    if not isinstance(text, str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}", text):
        raise DeliveryError("invalid local identifier")
    return text


class Stages:
    def __init__(self, root, model, seconds, cancelled):
        self.root, self.seconds = root, seconds
        self.backend = ModelCalls(root / "model", model, cancelled=cancelled)

    def run(self, stage, role, packet, material=None):
        from robolab.benchmark.budget_handle import BudgetHandle
        from robolab.benchmark.readonly_evidence import bind_task_tmp

        path = self.root / "stages" / stage
        workspace = path / "workspace"
        for folder in ("inputs", "evidence", "outputs/submission", "outputs/reads"):
            (workspace / folder).mkdir(parents=True, exist_ok=True)
        bind_task_tmp(workspace, path / "scratch")
        prompts = Path(__file__).with_name("prompts")
        from .builder import FORBIDDEN_CALLS, NUMERIC, POLICY_IMPORTS
        from .search import GOAL_KINDS

        imports = {"A1": {"ours_public_api"}, "A2": {"ours_critic_api"}, "A3": set(), "A4": POLICY_IMPORTS}
        interface = {}
        if role in imports:
            interface = dict(allowed_imports=sorted(NUMERIC | imports[role]), forbidden_calls=sorted(FORBIDDEN_CALLS))
        if role in ("A1", "A2"):
            interface["goal_kind"] = list(GOAL_KINDS)
        if role in ("A1", "A3"):
            from .sandbox import FROZEN_READS

            interface["offline_replayable_native_reads"] = sorted(FROZEN_READS)
        if role in ("A3", "A5"):
            from .pool import CARD_LIST_LIMITS, CARD_TEXT_LIMITS, PATCH

            interface["tool_card"] = dict(
                allowed_fields=sorted(PATCH), max_text_characters=CARD_TEXT_LIMITS,
                max_list_items=CARD_LIST_LIMITS, max_characters_per_list_item=120,
                parameter_required_fields=["name", "source", "kind", "unit", "frame"],
                assessment_limits={"max_analyses": 3, "max_statement_characters": 240,
                                   "max_summary_characters": 240, "max_evidence_refs": 4},
                assessment_example={"summary": "One observed scope.", "evidence_refs": [],
                                    "analyses": [{"type": "observed", "statement": "Measured at the stated checkpoint.", "evidence_refs": []}]},
            )
        packet = dict(packet, stage_interface=interface)
        prompt = (
            (prompts / "common.md").read_text()
            + "\n"
            + (prompts / (PROMPTS[role] + ".md")).read_text()
            + "\nUse inputs/stage_context.json for the stage interface. Save deliveries in outputs/submission/."
        )
        publish(workspace / "inputs/stage_context.json", packet)
        from .views import link_object

        tracked = ["inputs/stage_context.json"]
        for name, data in (material or {}).items():
            if Path(name).is_absolute() or ".." in Path(name).parts:
                raise ValueError("invalid stage input name")
            link_object(self.root.parent.parent / "library" / "objects", workspace / "inputs" / name, data)
            if name.startswith(("traces/", "results/", "preview/", "cases/", "diagnostics/")):
                tracked.append("inputs/" + name)
        from .read_evidence import receipt_value
        from .storage import publish_bytes

        objects = {name.removeprefix("inputs/"): i for i, name in enumerate(sorted(tracked))}
        challenge = identity([str(self.root), stage, packet, objects])
        publish(workspace / "inputs/read_plan.json", dict(challenge=challenge, objects=objects))
        reader = Path(__file__).with_name("read_evidence.py")
        publish_bytes(workspace / "inputs/read_evidence.py", reader.read_bytes())
        grants = {
            str(p.relative_to(workspace)): p.stat().st_size for p in (workspace / "inputs").rglob("*") if p.is_file()
        }
        publish(path / "capability.json", dict(role=role, stage=stage, files=grants, tracked_reads=tracked))
        job = identity([str(self.root), stage, packet, prompt, grants])
        budget = BudgetHandle(path / "budget.json", budget_id=job, seconds=self.seconds)
        receipt = path / "terminal.json"
        if not receipt.exists():
            scope = {
                "read_paths": [],
                "read_trees": ["inputs"],
                "write_paths": [],
                "write_trees": ["outputs/submission", "outputs/reads"],
            }
            stop = self.backend.run(
                job,
                workspace=workspace,
                prompt=prompt,
                scope=scope,
                budget=budget,
                purpose="business",
            )
            cause = stop["process_stop_cause"]
            model_reason = stop.get("model_response", {}).get("payload", {}).get("terminal_reason")
            if cause == "cancelled" or model_reason == "cancelled":
                raise InterruptedError("stage cancelled")
            exhausted = model_reason in ("stage_time_exhausted", "budget_exceeded", "incomplete_response")
            if not stop["process_tree_stopped"] or (cause == "worker_error" and not exhausted):
                raise RuntimeError(f"model worker interrupted in {stage}: {model_reason or cause}")
            whole = []
            for name, i in objects.items():
                proof = workspace / "outputs/reads" / str(i)
                if not proof.is_file() or proof.is_symlink() or proof.stat().st_size != 64:
                    continue
                data = (workspace / "inputs" / name).read_bytes()
                if proof.read_bytes() == receipt_value(challenge, name, data).encode():
                    whole.append("inputs/" + name)
            publish(receipt, {
                "job": job,
                "stop": cause,
                "model_terminal_reason": model_reason,
                "reads": {"read": sorted(whole), "unconfirmed": sorted(set(tracked) - set(whole))},
            })
        if read_json(receipt)["job"] != job:
            raise RuntimeError("sealed stage input changed")
        import hashlib
        submission = workspace / "outputs/submission"
        archive = path / "sealed_submission"
        archive.mkdir(exist_ok=True)
        hashes = {}
        for f in sorted(submission.rglob("*")):
            if f.is_dir() and not f.is_symlink():
                continue
            relative = f.relative_to(submission)
            data = regular_file(submission, relative).read_bytes()
            hashes[str(relative)] = hashlib.sha256(data).hexdigest()
            publish_bytes(archive / relative, data)
        publish(path / "delivery.json", dict(job=job, files=hashes))
        return archive
