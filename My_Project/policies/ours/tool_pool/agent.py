from functools import cache, cached_property
from pathlib import Path
import json
import hashlib
from .storage import encode, identity, locked, publish, publish_bytes, read_json

STAGE_WORKSPACE_INSTRUCTIONS = "Follow the current stage packet. Inputs are read-only; save the named files in outputs/submission/."


def stage_runtime_revision(model=None):
    return _stage_revision((model or {}).get("provider"))


@cache
def _stage_revision(provider):
    names=("agent.py","config.py","defaults.json","manifest.py","pool.py","records.py","controller.py","search.py","services.py","builder.py","context_index.py","preparation.py","self_test.py",
           "self_test_worker.py","test_report.py","dependency_core.py","scoring_core.py","delivery.py",
           "call_core.py","sandbox.py","critic_math.py","ours_critic_api.py","ours_public_api.py",
           "runtime_public.py","published_references.py","reference_core.py","views.py","summaries.py",
           "validation.py","trusted_checks.py","packet_reader.py","case_data.py","checksums.py","storage.py","authoring.py",
           "facts.py","effects.py","reference_bindings.py","task_assets.py","monitor.py","rebuffer.py","record_content.py","evaluation_repair.py",
           "scripted_stage.py","scripted_workflow.py","reuse.py","program_diagnostics.py","stage_evidence.py")
    sources={name:hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest() for name in names}
    prompts = Path(__file__).with_name("prompts")
    sources.update({str(p.relative_to(prompts)):hashlib.sha256(p.read_bytes()).hexdigest() for p in prompts.rglob("*.md")})
    root=Path(__file__).resolve().parents[3]
    shared=['robolab/benchmark/'+name+'.py' for name in
            ('model_runtime','model_job','process_job','stage_tools','workspace_tools','landlock_exec','model_policy','budget_handle','readonly_evidence')]
    shared += ['policies/ours/inner/snapshot.py','policies/ours/inner/measurements.py','policies/ours/runtime.py',
               'robolab/agent_tools/contracts.py','configs/agent_tools/contracts/lift2_tool_contract.json']
    from robolab.benchmark.model_runtime import CODEX_ONLY,HARNESS_ONLY,NATIVE_LS_SOURCES
    shared += list(NATIVE_LS_SOURCES)
    selected=CODEX_ONLY if provider=='codex_cli' else HARNESS_ONLY if provider=='deepseek_harness' else ()
    sources.update({name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in [*shared,*selected]})
    return identity(sources)


def stage_runtime_compatible(issued, model=None):
    """Explicit exact-revision migration for compatible stage upgrades.

    Existing stages retain their issued packets, prompts, tools and validation
    identity. An unrelated source edit invalidates the destination fingerprint.
    """
    current = stage_runtime_revision(model)
    if issued == current:
        return True
    manifest = Path(__file__).with_name('runtime_compatibility.json')
    if not manifest.is_file():
        return False
    entries = read_json(manifest).get('migrations', [])
    return any(entry.get('from') == issued and entry.get('to') == current
               and entry.get('scope') in ('additive_public_policy_diagnostics', 'public_diagnostics_and_cancel_resume', 'a4_delivery_resume', 'scripted_source_parts_resume', 'billing_resume')
               for entry in entries)


def cancelled_turn_recoverable(terminal, payload):
    """A stopped, acknowledged cancelled turn may continue, never be accepted.

    This does not label an unobserved remote terminal as completed. It proves
    the original writer is stopped and binds the next turn to its known thread.
    Unacknowledged requests and ordinary unresolved failures remain blocked.
    """
    proof = terminal.get('cancellation_proof')
    if not proof or not terminal.get('writer_stopped') or terminal.get('delivery_eligible'):
        return False
    path = Path(proof['file'])
    if hashlib.sha256(path.read_bytes()).hexdigest() != proof['sha256']:
        return False
    stop = read_json(path)
    if (stop.get('job_id') != terminal.get('job') or stop.get('process_stop_cause') != 'cancelled'
            or stop.get('process_tree_stopped') is not True):
        return False
    calls = payload.get('native_responses', [])
    if not calls or not payload.get('session_id'):
        return False
    call = Path(calls[-1])
    rpc = call.with_suffix('.rpc.json')
    if not rpc.is_file():
        return False
    request = read_json(rpc)
    return (request.get('call') == str(call.resolve()) and request.get('method') == 'turn/start'
            and request.get('write_state') == 'ack_confirmed' and bool(request.get('turn_id'))
            and request.get('thread_id') == payload['session_id'])


class ModelCalls:
    """Ours stage adapter over the shared durable model execution service."""

    def __init__(self, root, model, *, cancelled=None):
        from robolab.benchmark.process_job import ProcessJobs

        self.root, self.model, self.cancelled = Path(root), model, cancelled
        self.jobs = ProcessJobs(self.root / "jobs")

    def conversation_turn(self, conversation, job_id):
        import re
        if not isinstance(conversation, str) or not re.fullmatch(
            r"outer_[0-9]{2,}/(?:analysis|problems/p0[1-3]/(?:target_critic|inner_0[1-3])|programs(?:_repair_0[12])?|maintenance)",
            conversation,
        ):
            raise RuntimeError("invalid logical stage conversation")
        root = self.root / "conversations/stages" / conversation
        with locked(root / "turns.lock"):
            turns = sorted(root.glob("turn_*.json"))
            for path in turns:
                record = read_json(path)
                if record["job_id"] == job_id:
                    return record
            turn = len(turns) + 1
            native_id = identity(str(root))[:32]
            if turns:
                previous = read_json(turns[-1])
                response = self.root / "calls" / identity(previous["job_id"]) / "response.json"
                payload = read_json(response)["payload"] if response.exists() else {}
                native_id = payload.get("session_id")
                confirmed = root / "native_thread.json"
                if confirmed.is_file():
                    registered = read_json(confirmed)["session_id"]
                    if native_id and native_id != registered:
                        raise RuntimeError(f"native response changed conversation in {root}")
                    native_id = registered
                from robolab.benchmark.codex_runtime import reconciled_turn_state
                unstarted = (self.model.get("provider") == "codex_cli" and not native_id
                             and not confirmed.exists() and reconciled_turn_state(payload) == "not_submitted")
                if (not native_id and not unstarted) or (previous["turn"] > 1
                        and previous["session_id"] is not None and native_id != previous["session_id"]):
                    raise RuntimeError(f"native conversation identity lost in {root}")
            return publish(root / f"turn_{turn:05}.json", dict(
                conversation_root=str(root), job_id=job_id, turn=turn, session_id=native_id,
            ))

    def run(self, job_id, *, workspace, prompt, system_prompt, budget, purpose, conversation, host_tools=None, parent_job=None, repair_index=0):
        import sys
        from robolab.benchmark.aspire_execution import ROOT
        from .storage import publish

        if self.cancelled is not None and self.cancelled.is_set():
            raise InterruptedError("stage cancelled")
        directory = self.root / "calls" / identity(job_id)
        directory.mkdir(parents=True, exist_ok=True)
        state = budget.snapshot()
        request = dict(
            job_id=job_id,
            purpose=purpose, parent_job=parent_job, repair_index=repair_index,
            model=self.model,
            workspace=str(workspace),
            prompt=prompt,
            system_prompt=system_prompt,
            budget_path=str(budget.path),
            budget_id=state["budget_id"],
            seconds=state["limit_seconds"],
            instructions=STAGE_WORKSPACE_INSTRUCTIONS,
        )
        request["host_tools"] = host_tools
        if host_tools and host_tools.get('stage_workflow') == 'scripted_v1':
            request['instructions'] = 'Use stage_read for batches of missing facts and stage_deliver for business content. Host writes files and runs checks. After ready_for_acceptance return a short completion.'
        request.update(self.conversation_turn(conversation, job_id))
        if self.cancelled is not None and self.cancelled.is_set():
            raise InterruptedError("stage cancelled while waiting for its conversation")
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
            if not response.is_file():
                candidate=directory/f"turn_{request['turn']:03d}"/"response.json"
                if (not candidate.exists() and result['process_tree_stopped']
                        and self.model.get('provider')=='codex_cli' and candidate.with_suffix('.cleanup.json').exists()):
                    from robolab.benchmark.codex_runtime import recover_call_payload
                    publish(candidate,recover_call_payload(candidate))
                if candidate.is_file():
                    payload=read_json(candidate)
                    result=result | {"model_response":dict(payload=payload),"model_response_ref":str(candidate)}
            if response.is_file():
                result = result | {"model_response": read_json(response),"model_response_ref":str(response)}
            return result | {"job_id": job_id}


PROMPTS = {
    "A1": "problem_discovery", "A2": "evaluation_prepare",
    "A3": "inner_propose",
    "A4": "program_compose",
    "A5": "pool_maintain",
}


def checker_runtime_files():
    """Host-owned checker runtime, injected only into isolated check workspaces."""
    names = {"ours_public_api.py":"ours_public_api.py", "ours_critic_api.py":"ours_critic_api.py",
        "ours_delivery.py":"delivery.py", "self_test.py":"self_test.py", "tool_runtime.py":"runtime_public.py",
        "reference_core.py":"reference_core.py", "critic_math.py":"critic_math.py",
        "self_test_worker.py":"self_test_worker.py",
        "published_references.py":"published_references.py", "scoring_core.py":"scoring_core.py",
        "dependency_core.py":"dependency_core.py", "call_core.py":"call_core.py", "test_report.py":"test_report.py",
        "ours_storage.py":"storage.py", "validation.py":"validation.py", "packet_reader.py":"packet_reader.py",
        "case_data.py":"case_data.py", "authoring.py":"authoring.py", "record_content.py":"record_content.py"}
    files = {target:Path(__file__).with_name(source) for target,source in names.items()}
    files["public_codec.py"] = Path(__file__).resolve().parents[1] / "runtime.py"
    files["self_test_isolation.py"] = Path(__file__).resolve().parents[3] / "robolab/benchmark/landlock_exec.py"
    return files


def published_runtime_files(role):
    allowed = {"record_content.py", "packet_reader.py", "case_data.py", "public_codec.py", "ours_storage.py", "dependency_core.py", "ours_public_api.py"}
    if role == "A2":
        allowed |= {"ours_critic_api.py", "ours_delivery.py", "reference_core.py", "critic_math.py",
                    "published_references.py", "validation.py", "authoring.py"}
    if role in ("A3", "A4"):
        allowed |= {"tool_runtime.py", "validation.py"}
    return {name:file for name,file in checker_runtime_files().items() if name in allowed}


class DeliveryError(ValueError):
    """A stopped writer submitted an incomplete or invalid unit."""


class A2RepairableError(DeliveryError):
    def __init__(self, message, *, reason_code="a2_evaluation_incomplete", error_domain="critic", location=None):
        super().__init__(message)
        self.reason_code, self.error_domain = reason_code, error_domain
        self.location = location or {}


class CriticInvalidEvaluation(DeliveryError):
    def __init__(self, detail):
        self.detail = detail
        super().__init__('critic implementation failed: ' + detail['response'].get('error', 'invalid assessment'))


class A2PreparationFailed(DeliveryError):
    def __init__(self, final_reason, record):
        self.final_reason, self.record = final_reason, str(record)
        super().__init__(final_reason + ': ' + str(record))


def validate_a2_seal(attempt, capability):
    """Missing Agent files are repairable; altered registered files are integrity errors."""
    from .delivery import A2_PREPARED_FILES, a2_submission, normalize_direction_notes
    from .storage import load_json
    from .trusted_checks import require_receipts
    delivery = read_json(attempt / "delivery.json")
    archive = attempt / "sealed_submission"
    for name, digest in delivery["files"].items():
        if hashlib.sha256(regular_file(archive, name).read_bytes()).hexdigest() != digest:
            raise RuntimeError("sealed A2 source changed")
    missing = set(A2_PREPARED_FILES) - delivery["files"].keys()
    if missing:
        raise A2RepairableError("missing required files: " + ", ".join(sorted(missing)),
            location=dict(file="outputs/submission/" + sorted(missing)[0]))
    try:
        a2_submission(submission_json(archive, "submit.json"))
    except ValueError as exc:
        raise A2RepairableError(str(exc), location=dict(file="outputs/submission/submit.json")) from exc
    if "direction_notes.json" in delivery["files"]:
        notes_path = regular_file(archive, "direction_notes.json")
        try:
            normalize_direction_notes(load_json(notes_path))
        except ValueError as exc:
            location = {"file":"outputs/submission/direction_notes.json", "json_pointer":"",
                **getattr(exc, "location", {})}
            if getattr(exc, "lineno", None) is not None:
                location["line"] = exc.lineno
            raise A2RepairableError(str(exc), reason_code="direction_notes_invalid",
                error_domain="delivery", location=location) from exc
    require_receipts(capability, archive)


def a2_repair_prompt(error, index, *, runtime=False):
    location = json.dumps(error.location, ensure_ascii=False) if error.location else ""
    return (f"A2 delivery was not accepted. Continue this same conversation and workspace.\n"
        f"Repair {index} of 2. Keep the issued A1 goal, direction and authorized evidence.\n"
        f"Issue: {error.reason_code}: {str(error)[:1200]} {location}\n" +
        ("Fix only critic.py and add the exact regression to self_test_cases.json (at most five examples); preserve the frozen design. Reuse preparation.\n" if runtime else
         "Repair the existing files. Re-prepare only if target/preparer changed.\n") +
        "Check at most five examples using native self_test({}); submit prepared after implementation errors are corrected.\n"
        "An unresolved evaluation cannot skip A3 or count as completed preparation.")


def repair_job(root_job, parent_job, index, prompt):
    return identity([root_job, parent_job, "repair", index, prompt])


def billing_resume(attempt, terminal, root_job):
    """Allow one explicit continuation of a sealed payment failure without changing its receipt."""
    marker = attempt / 'billing_resume.json'
    if not marker.is_file():
        return None
    proof = read_json(marker)
    ref = Path(terminal['response_ref'])
    digest = hashlib.sha256(ref.read_bytes()).hexdigest()
    if (marker.is_symlink() or proof != dict(job=terminal['job'], response_sha256=digest)
            or digest != terminal.get('response_sha256') or not terminal.get('writer_stopped')
            or not terminal.get('interrupted') or terminal.get('delivery_eligible') is not False
            or terminal.get('model_terminal_reason') != 'cli_error'
            or terminal.get('purpose') != 'infrastructure_recovery'
            or terminal.get('reconnects') != 1 or terminal.get('recovery')
            or 'unexpected status 402 Payment Required: Insufficient Balance' not in
            read_json(ref)['payload']['result']):
        raise RuntimeError('invalid billing resume proof')
    prompt = 'The previous connection ended. Continue this stage from the saved files and this conversation. Finish the current submission.'
    return dict(prompt=prompt, next_job=identity([root_job, terminal['job'], 'infrastructure_recovery', prompt]))


def a2_job_chain(directory):
    """Resolve only Host-authorized continuations, including a not-yet-dispatched leaf."""
    directory = Path(directory)
    layout = read_json(directory/'capability.json').get('a2_evaluation_repair_version')
    if layout not in (None, 1, 2):
        raise RuntimeError('unknown A2 repair protocol')
    legacy = layout is None
    root_job = read_json(directory / "budget.json")["budget_id"]
    job, parent, purpose, index, reconnects = root_job, None, "business", 0, 0
    visited, attempts, accepted = set(), set(), []
    runtime_repair = None
    while True:
        if job in visited:
            raise RuntimeError("cyclic A2 job chain")
        visited.add(job)
        attempt = directory if parent is None else directory / "attempts" / job
        attempts.add(attempt)
        terminal_path = attempt / "terminal.json"
        if not terminal_path.exists():
            leaf = dict(job=job, attempt=attempt, terminal=None)
            break
        terminal = read_json(terminal_path)
        if any(terminal.get(k) != v for k,v in dict(job=job,parent_job=parent,purpose=purpose,repair_index=index,reconnects=reconnects).items()):
            raise RuntimeError("A2 continuation metadata conflict")
        if any(type(terminal.get(k)) is not bool for k in ("writer_stopped","interrupted","delivery_eligible")):
            raise RuntimeError("incomplete A2 terminal proof")
        if terminal.get("response_ref"):
            if hashlib.sha256(Path(terminal["response_ref"]).read_bytes()).hexdigest() != terminal.get("response_sha256"):
                raise RuntimeError("A2 original response identity conflict")
        delivery_path = attempt / "delivery.json"
        if delivery_path.exists():
            delivery = read_json(delivery_path)
            if delivery["job"] != job:
                raise RuntimeError("A2 seal job conflict")
            for name, digest in delivery["files"].items():
                if hashlib.sha256(regular_file(attempt / "sealed_submission",name).read_bytes()).hexdigest() != digest:
                    raise RuntimeError("A2 sealed bytes changed")
        rejection = read_json(attempt / "rejection.json") if (attempt / "rejection.json").exists() else None
        acceptance = read_json(attempt / 'acceptance.json') if not legacy and (attempt / 'acceptance.json').exists() else None
        if acceptance is not None:
            if acceptance['job'] != job or rejection is not None or not delivery_path.is_file() or not terminal['writer_stopped'] or not terminal['delivery_eligible'] or terminal['interrupted']:
                raise RuntimeError('invalid accepted A2 ancestor')
            accepted.append(dict(job=job, attempt=attempt, acceptance=acceptance))
        evaluation_repair = read_json(attempt / 'evaluation_repair.json') if (attempt / 'evaluation_repair.json').exists() else None
        if evaluation_repair is not None:
            if layout != 1:
                raise RuntimeError('accepted A2 cannot be reopened by candidate evaluation')
            if acceptance is None or evaluation_repair['job'] != job or evaluation_repair['old_epoch'] != acceptance.get('epoch_id'):
                raise RuntimeError('evaluation repair requires its accepted predecessor')
            from .evaluation_repair import verify_failure
            verify_failure(evaluation_repair)
            runtime_repair = evaluation_repair
        billing = billing_resume(attempt, terminal, root_job)
        continuation = (evaluation_repair.get('repair') if evaluation_repair else
                        rejection.get('repair') if rejection else terminal.get('recovery') or billing)
        if not continuation:
            leaf = dict(job=job, attempt=attempt, terminal=terminal)
            break
        if not terminal.get("writer_stopped"):
            raise RuntimeError("A2 continuation writer is not stopped")
        if rejection or evaluation_repair:
            authorization = evaluation_repair or rejection
            if (not terminal["delivery_eligible"] or terminal["interrupted"] or authorization.get("job") != job or authorization.get("repair_index") != index
                    or continuation["index"] != index + 1 or continuation["index"] > 2
                    or continuation["next_job"] != repair_job(root_job,job,index+1,continuation["prompt"])):
                raise RuntimeError("invalid A2 repair authorization")
            index += 1
            purpose = "repair"
        else:
            if not terminal.get("interrupted") or (reconnects and not terminal.get("output_limit") and not billing):
                raise RuntimeError("invalid A2 infrastructure recovery")
            if continuation["next_job"] != identity([root_job,job,"infrastructure_recovery",continuation["prompt"]]):
                raise RuntimeError("A2 infrastructure recovery identity conflict")
            reconnects += 1
            purpose = "infrastructure_recovery"
        parent, job = job, continuation["next_job"]
    if any(p not in attempts for p in (directory / "attempts").glob("*")):
        raise RuntimeError("orphan or forked A2 attempt")
    if legacy and (directory/'acceptance.json').exists():
        acceptance=read_json(directory/'acceptance.json')
        if acceptance['job']!=leaf['job']:
            raise RuntimeError('legacy A2 acceptance is not its final leaf')
        accepted.append(dict(job=leaf['job'],attempt=leaf['attempt'],acceptance=acceptance))
    leaf.update(repair_index=index, reconnects=reconnects, accepted=accepted, runtime_repair=runtime_repair)
    return leaf


def final_stage_delivery(stage_directory, *, accepted_only=False):
    """Derive closure from the original Host jobs and seals, never draft contents."""
    directory = Path(stage_directory)
    accepted_path = directory / "acceptance.json"
    accepted = read_json(accepted_path) if accepted_path.exists() else None
    finals = []
    capability = read_json(directory / "capability.json") if (directory / "capability.json").exists() else {}
    chain = a2_job_chain(directory) if capability.get("role") == "A2" else None
    if chain:
        latest = chain['accepted'][-1] if chain['accepted'] else None
        accepted = latest['acceptance'] if latest and (accepted_only or latest['job']==chain['job']) else None
        attempt_paths = [latest['attempt'] if accepted_only and latest else chain['attempt']]
    else:
        attempt_paths = [directory, *sorted(directory.glob("attempts/*"))]
    if accepted_only and accepted is None:
        raise RuntimeError('stage has no accepted delivery')
    for attempt in attempt_paths:
        terminal_path, delivery_path = attempt / "terminal.json", attempt / "delivery.json"
        if not terminal_path.exists():
            if delivery_path.exists() or (attempt / "rejection.json").exists():
                raise RuntimeError("stage delivery has no original terminal")
            continue
        terminal = read_json(terminal_path)
        if (not isinstance(terminal.get("job"), str) or not terminal["job"]
                or any(type(terminal.get(key)) is not bool for key in
                       ("writer_stopped", "interrupted", "delivery_eligible"))):
            raise RuntimeError("incomplete original stage terminal")
        delivery = read_json(delivery_path) if delivery_path.exists() else None
        submission = attempt / "sealed_submission"
        if delivery is not None:
            if (delivery["job"] != terminal["job"] or not isinstance(delivery["files"], dict)
                    or submission.is_symlink() or not submission.is_dir()):
                raise RuntimeError("original stage delivery/seal identity conflict")
            for name, digest in delivery["files"].items():
                if hashlib.sha256(regular_file(submission, name).read_bytes()).hexdigest() != digest:
                    raise RuntimeError("sealed submission bytes changed")
        if not (terminal["writer_stopped"] and terminal["interrupted"] is False and terminal["delivery_eligible"]):
            continue
        rejection_path = attempt / "rejection.json"
        rejection = read_json(rejection_path) if rejection_path.exists() else None
        if rejection is not None and (delivery is None or not isinstance(rejection["error"], str)
                or rejection.get("job", terminal["job"]) != terminal["job"]):
            raise RuntimeError("original stage rejection identity conflict")
        finals.append(dict(job=terminal["job"], attempt=attempt, terminal=terminal, delivery=delivery,
            submission=submission if delivery is not None else None,
            status="rejected" if rejection is not None else "finalizing"))
    if len(finals) > 1:
        raise RuntimeError("stage has conflicting eligible final jobs")
    if accepted is not None:
        if (len(finals) != 1 or finals[0]["job"] != accepted["job"]
                or finals[0]["submission"] is None or finals[0]["status"] == "rejected"):
            raise RuntimeError("accepted stage has no unique eligible original delivery")
        finals[0]["status"] = "accepted"
    return finals[0] if finals else None


def require_active_stage(stage_directory):
    directory = Path(stage_directory)
    capability = read_json(directory/'capability.json') if (directory/'capability.json').exists() else {}
    if capability.get('role') == 'A2':
        chain = a2_job_chain(directory)
        if (chain['attempt']/'preparation_failed.json').exists():
            raise DeliveryError('This A2 stage has exhausted its original budget.')
    if final_stage_delivery(stage_directory) is not None:
        error = DeliveryError("This A2 stage has ended; prepare and self_test are no longer allowed.")
        error.reason_code, error.error_domain = "stage_finalized", "lifecycle"
        raise error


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
    ):
        raise DeliveryError("missing or indirect submission file: " + str(path))
    return file


def submission_json(directory, relative):
    from .storage import load_json
    path = regular_file(directory, relative)
    try:
        value = load_json(path)
    except (ValueError, RecursionError) as exc:
        raise DeliveryError(f"invalid submission JSON {relative}: {exc}") from exc
    if not isinstance(value, dict):
        raise DeliveryError(f"{relative} must contain an object")
    return value


def identifier(text):
    import re

    if not isinstance(text, str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}", text):
        raise DeliveryError("invalid local identifier")
    return text


class Stages:
    def __init__(self, root, model, seconds, cancelled, *, assets=None, workflow='files'):
        self.root, self.seconds = root, seconds
        if workflow not in ('files', 'scripted_v1'):
            raise ValueError('unknown stage workflow')
        if workflow == 'scripted_v1' and model.get('provider') != 'codex_cli':
            raise ValueError('scripted stages require the tested codex_cli dynamic-tool runtime')
        self.workflow = workflow
        self.assets = assets
        self.backend = ModelCalls(root / "model", model, cancelled=cancelled)

    @cached_property
    def asset_files(self):
        from .task_assets import prepare_assets

        if self.assets is None:
            return {}
        spec, python = self.assets
        return prepare_assets(spec, self.root.parent.parent / "library/objects", python)

    def run(self, stage, role, packet, material=None, *, accept=None, host_tools=None):
        if role not in PROMPTS:
            raise ValueError("unknown Ours role: " + str(role))
        import re
        suffix = {"A1":"analysis", "A2":"problems/p0[1-3]/target_critic", "A3":"problems/p0[1-3]/inner_0[1-3]", "A4":"programs(?:_repair_0[12])?", "A5":"maintenance"}[role]
        if not re.fullmatch("outer_[0-9]{2,}/" + suffix, stage):
            raise ValueError("stage path does not match Ours role " + role)
        if host_tools is not None:
            if host_tools.get("role") != role or host_tools.get("stage") != stage:
                raise ValueError("stage capability role/path mismatch")
            host_tools = dict(host_tools, validator_revision=stage_runtime_revision())
            if self.workflow == 'scripted_v1' and role in ('A1', 'A2', 'A3', 'A4', 'A5'):
                host_tools['stage_workflow'] = 'scripted_v1'
        from robolab.benchmark.budget_handle import BudgetHandle
        from robolab.benchmark.codex_runtime import reconciled_turn_state
        from robolab.benchmark.readonly_evidence import bind_task_tmp

        path = self.root / "stages" / stage
        workspace = path / "workspace"
        for folder in ("inputs", "evidence", "outputs/submission", "outputs/reads"):
            (workspace / folder).mkdir(parents=True, exist_ok=True)
        bind_task_tmp(workspace, path / "scratch")
        prompts = Path(__file__).with_name("prompts")

        budget_path = path / "budget.json"
        issued = path / "capability.json"
        if issued.is_file():
            # A resumed turn keeps the exact input package already seen by its Agent.
            capability = read_json(issued)
            if not stage_runtime_compatible(capability.get("execution_semantics"), self.backend.model):
                raise RuntimeError("incompatible issued stage runtime; resume with its original runtime")
            previous_tools = capability.get('host_tools')
            if (previous_tools and host_tools
                    and stage_runtime_compatible(previous_tools.get('validator_revision'))
                    and {k:v for k,v in previous_tools.items() if k != 'validator_revision'}
                    == {k:v for k,v in host_tools.items() if k != 'validator_revision'}):
                host_tools = previous_tools
            packet = read_json(workspace / "inputs/stage_context.json")
            prompt = (path / "prompt.txt").read_text()
            system_prompt = (path / "system_prompt.txt").read_text()
            if hashlib.sha256(system_prompt.encode()).hexdigest() != capability["system_prompt_sha256"]:
                raise RuntimeError("issued system instructions changed")
            grants = capability["files"]
            conversation = capability.get("conversation")
            if conversation != stage and not any((path / name).is_file() for name in ("acceptance.json", "rejection.json")):
                raise RuntimeError("issued stage uses the previous conversation layout; resume it with its original runtime")
        else:
            interface = {"task_assets": "assets/index.json"} if self.asset_files else {}
            packet = dict(packet, package_stage={"A1": "S02", "A2": "S03-S05", "A3": "S06", "A4": "S09", "A5": "S13"}[role], stage_interface=interface)
            from .views import link_object

            store = self.root.parent.parent / "library/objects"
            prompt_file = path / "prompt.txt"
            budget_path = path / "budget.json"
            material = dict(material or {})
            overview_documents = {}
            for key in ("formal_tools", "execution_stats", "target", "contract", "critic", "reference_profiles", "candidates", "matrix", "input_schemas"):
                if key in packet:
                    file = f"details/{key}.json"
                    overview_documents[key] = packet.pop(key)
                    material[file] = (json.dumps(overview_documents[key], ensure_ascii=False, indent=2, allow_nan=False).encode()
                                      if key == "input_schemas" else encode(overview_documents[key]))
                    packet[key + "_file"] = file
            runtime = {name:source.read_bytes() for name,source in published_runtime_files(role).items()}
            from .views import a2_guide_files
            guides = a2_guide_files() if role=="A2" else {}
            packet_material = dict(material)
            for collection in (self.asset_files, runtime, guides):
                for name, data in collection.items():
                    if name in packet_material:
                        old = packet_material[name]
                        old = old.read_bytes() if isinstance(old, Path) else old
                        raw = data.read_bytes() if isinstance(data, Path) else data
                        if old != raw:
                            raise DeliveryError("conflicting stage input: " + name)
                    packet_material[name] = data
            link_object(store, workspace / "inputs/stage_context.json", encode(packet))
            for name, data in packet_material.items():
                link_object(store, workspace / "inputs" / name, data)
            from .views import task_packet, render_brief
            decision = task_packet(stage, role, packet, overview_documents, packet_material)
            link_object(store, workspace / "inputs/task_packet.json", json.dumps(decision, ensure_ascii=False, indent=2, allow_nan=False).encode())
            if host_tools and host_tools.get('stage_workflow') == 'scripted_v1':
                from .scripted_workflow import initial_brief
                brief = initial_brief(workspace, host_tools, as_prompt=True)
                system_prompt = ((prompts / 'scripted/common.md').read_text() + '\n'
                    + (prompts / ('scripted/' + role + '.md')).read_text())
            else:
                brief = render_brief(decision, context_window=self.backend.model.get("context_window"))
                system_prompt = ((prompts / "common.md").read_text() + "\n"
                    + (prompts / (PROMPTS[role] + ".md")).read_text())
            link_object(store, workspace / 'inputs/brief.md', brief.encode())
            prompt = brief
            link_object(store, prompt_file, prompt.encode())
            link_object(store, path / "system_prompt.txt", system_prompt.encode())
            link_object(store, workspace / "inputs/stage/system_prompt.md", system_prompt.encode())
            grants = {
                str(p.relative_to(workspace)): p.stat().st_size
                for p in (workspace / "inputs").rglob("*") if p.is_file()
            }
            conversation = stage
            capability = publish(path / "capability.json", dict(role=role, stage=stage, files=grants,
                                                   a2_evaluation_repair_version=2 if role == 'A2' else None,
                                                   conversation=conversation, host_tools=host_tools, packet_sha256=hashlib.sha256((workspace/"inputs/task_packet.json").read_bytes()).hexdigest(),
                                                   stage_context_sha256=hashlib.sha256((workspace/"inputs/stage_context.json").read_bytes()).hexdigest(), system_prompt_sha256=hashlib.sha256(system_prompt.encode()).hexdigest(), execution_semantics=stage_runtime_revision(self.backend.model)))
        if not stage_runtime_compatible(capability.get("execution_semantics"), self.backend.model):
            raise RuntimeError("incompatible issued stage runtime; resume with its original runtime")
        job = identity([str(self.root), stage, packet, prompt, system_prompt, grants])
        if capability.get("host_tools") != host_tools:
            raise RuntimeError("issued stage capability changed")
        budget = BudgetHandle(budget_path, budget_id=job, seconds=self.seconds)
        purpose = "business"
        stage_prompt = prompt
        current_job = job
        reconnects = 0
        attempt = path
        repair_index, parent_job = 0, None
        while True:
            if role == "A2":
                a2_job_chain(path)
                authorized = attempt / 'evaluation_repair.json'
                if authorized.is_file():
                    continuation = read_json(authorized)
                    if continuation['repair'] is None:
                        raise A2PreparationFailed(continuation['final_reason'], authorized)
                    repair = continuation['repair']
                    parent_job, current_job = current_job, repair['next_job']
                    repair_index, prompt, purpose = repair['index'], repair['prompt'], 'repair'
                    attempt = path / 'attempts' / current_job
                    continue
            receipt = attempt / "terminal.json"
            rejected = attempt / "rejection.json"
            codex=self.backend.model.get('provider')=='codex_cli'
            resuming=receipt.exists()
            archive = None
            if rejected.is_file() and not codex and role != "A2":
                raise DeliveryError(read_json(rejected)["error"])
            if not receipt.exists():
                if conversation != stage:
                    raise RuntimeError("issued stage uses the previous conversation layout; resume it with its original runtime")
                options = {"host_tools": host_tools} if host_tools else {}
                stop = self.backend.run(current_job, workspace=workspace, prompt=prompt, system_prompt=system_prompt,
                                        budget=budget, purpose=purpose, conversation=conversation,
                                        parent_job=parent_job, repair_index=repair_index, **options)
                cause = stop["process_stop_cause"]
                payload = stop.get("model_response", {}).get("payload", {})
                reason = payload.get("terminal_reason")
                cancelled = cause == 'cancelled' or reason == 'cancelled'
                if cancelled and self.backend.cancelled is not None and self.backend.cancelled.is_set():
                    raise InterruptedError("stage cancelled")
                if not stop["process_tree_stopped"]:
                    raise RuntimeError(f"model writer still active in {stage}")
                detail = str(payload.get("result", "")).lower()
                output_limit = (reason in ("cli_error", "api_error", "incomplete_response", "max_output_tokens")
                                and (reason == "max_output_tokens" or "max_output_tokens" in detail)
                                and bool(payload.get("session_id")))
                exhausted = reason in ("stage_time_exhausted", "budget_exceeded", "incomplete_response") and not output_limit
                # A terminal native turn may be continued only on its known thread.
                completed=(reason=='completed' or payload.get('native_terminal_reason')=='completed'
                           or payload.get('completion_basis')=='required_files_at_deadline')
                interrupted = (cause == "worker_error" or cancelled or output_limit) and not exhausted and not completed
                if cancelled:
                    completed = False
                    interrupted = True
                if codex and payload.get('native_turn_state')=='unresolved' and not cancelled:interrupted=False
                connection_error = output_limit or reason in ("cli_error", "api_error") or (
                    reason == "adapter_error" and detail.startswith("<urlopen error ")
                    and "connection refused" in detail)
                unstarted = codex and reconciled_turn_state(payload) == "not_submitted"
                if interrupted and not cancelled and (not connection_error or (not payload.get("session_id") and not unstarted)):
                    raise RuntimeError(f"model worker interrupted in {stage}: {reason or cause}")
                terminal = dict(job=current_job, parent_job=parent_job, purpose=purpose, repair_index=repair_index, reconnects=reconnects, stop=cause,
                        model_terminal_reason=reason, interrupted=interrupted,
                        delivery_eligible=completed,
                        response_ref=stop.get('model_response_ref'),writer_stopped=True,
                        response_sha256=hashlib.sha256(Path(stop['model_response_ref']).read_bytes()).hexdigest() if stop.get('model_response_ref') else None)
                # A supervisor deadline can leave a cancelled native response.
                # The exhausted A2 attempt closes without delivery or another turn.
                if (role == "A2" and cause == "timeout" and cancelled
                        and budget.snapshot()["remaining_seconds"] <= 0):
                    terminal.update(interrupted=False, model_terminal_reason="stage_time_exhausted")
                    publish(receipt, terminal)
                    failed = attempt / "preparation_failed.json"
                    publish(failed, dict(job=current_job, final_reason="stage_time_exhausted"))
                    raise A2PreparationFailed("stage_time_exhausted", failed)
                if cancelled:
                    proof = self.backend.jobs.directory(current_job) / 'result.json'
                    terminal['cancellation_proof'] = dict(file=str(proof), sha256=hashlib.sha256(proof.read_bytes()).hexdigest())
                    if not codex or not cancelled_turn_recoverable(terminal, payload):
                        raise RuntimeError('cancelled stage has no stopped writer and acknowledged native thread proof')
                if output_limit and not cancelled and interrupted:
                    terminal["output_limit"] = True
                if role == "A2" and interrupted and (not reconnects or terminal.get("output_limit")):
                    recovery_prompt = (stage_prompt if codex and not payload.get("session_id") and unstarted else
                        "The previous connection ended. Continue this stage from the saved files and this conversation. Finish the current submission.")
                    terminal["recovery"] = dict(prompt=recovery_prompt,
                        next_job=identity([job,current_job,"infrastructure_recovery",recovery_prompt]))
            else:
                terminal = read_json(receipt)
            if terminal["job"] != current_job:
                raise RuntimeError("sealed stage input changed")
            if not terminal.get("writer_stopped"):
                raise RuntimeError("original stage writer has not stopped")
            if role == "A2" and host_tools and terminal.get("delivery_eligible") and terminal.get("interrupted") is False:
                # The same lock covers preparation publication and final closure.
                # Acceptance/receipts run after releasing it.
                with locked(Path(host_tools["root"]) / "prepare.lock"):
                    if not resuming:
                        publish(receipt, terminal)
                    archive = self.seal_submission(workspace, attempt, current_job)
            elif not resuming:
                publish(receipt, terminal)
            if (role == "A2" and resuming and terminal["stop"] == "timeout"
                    and terminal.get("model_terminal_reason") == "stage_time_exhausted"
                    and not terminal["delivery_eligible"] and budget.snapshot()["remaining_seconds"] <= 0):
                failed = attempt / "preparation_failed.json"
                publish(failed, dict(job=current_job, final_reason="stage_time_exhausted"))
                raise A2PreparationFailed("stage_time_exhausted", failed)
            if codex and resuming:self.continue_stage(terminal,workspace,resume=True)
            if terminal.get("interrupted"):
                self.seal_submission(workspace, attempt, current_job)
                if codex and not resuming:self.continue_stage(terminal,workspace)
                billing = billing_resume(attempt, terminal, job) if codex and resuming else None
                if reconnects and not terminal.get("output_limit") and not billing:
                    raise RuntimeError(f"model connection failed in {stage}: {terminal['model_terminal_reason']}")
                reconnects += 1
                purpose = "infrastructure_recovery"
                original = read_json(terminal["response_ref"]) if codex else {}
                payload = original.get("payload", original)
                # A CLI bootstrap failure has no conversation to remember the role prompt.
                prompt = (stage_prompt if codex and not payload.get("session_id")
                          and reconciled_turn_state(payload) == "not_submitted" else
                          "The previous connection ended. Continue this stage from the saved files and this conversation. Finish the current submission.")
            else:
                if archive is None:
                    archive = self.seal_submission(workspace, attempt, current_job)
                if role == 'A2' and not terminal.get('delivery_eligible') and terminal.get('model_terminal_reason') in (
                        'stage_time_exhausted','budget_exceeded','incomplete_response') and budget.snapshot()['remaining_seconds'] <= 0:
                    if codex and not resuming:
                        self.continue_stage(terminal,workspace)
                    failed = attempt/'preparation_failed.json'
                    publish(failed,dict(job=current_job,final_reason='stage_time_exhausted'))
                    raise A2PreparationFailed('stage_time_exhausted',failed)
                if codex and not terminal.get('delivery_eligible'):
                    if not resuming:self.continue_stage(terminal,workspace)
                    raise RuntimeError('stage paused: original response does not establish delivery eligibility')
                if host_tools and role in ("A1","A2") and accept is not None and not terminal.get("delivery_eligible"):
                    raise RuntimeError("original A1/A2 delivery is not eligible for acceptance")
                error = read_json(rejected)["error"] if rejected.exists() else None
                failure = None
                try:
                    if not error:
                        if host_tools and role == "A2" and accept is not None:
                            from .trusted_checks import require_receipts
                            if role == "A2":
                                from .evaluation_repair import validate_submission
                                validate_a2_seal(attempt, host_tools)
                                validate_submission(path, archive)
                        value = accept(archive) if accept and not error else archive
                except A2RepairableError as exc:
                    if role != "A2":
                        raise
                    failure, error = exc, str(exc)
                except (ValueError, KeyError, TypeError, SyntaxError) as exc:
                    # A2 scientific defects are classified at its pure-validation boundary.
                    if role == "A2":
                        raise
                    publish(rejected, dict(job=current_job, error=str(exc)))
                    error = str(exc)
                if not error:
                    acceptance = dict(job=current_job, reconnects=reconnects)
                    if role == 'A2' and isinstance(value, dict) and 'state' in value:
                        acceptance.update(epoch_id=value['state']['epoch_id'], state_file=value['state_file'],state_identity=identity(value['state']))
                    publish(attempt / 'acceptance.json' if role == 'A2' else path / 'acceptance.json', acceptance)
                if codex and not resuming:
                    self.continue_stage(terminal, workspace)
                if not error:
                    return value
                if role != "A2":
                    raise DeliveryError(error)
                if not rejected.exists():
                    if self.backend.cancelled is not None and self.backend.cancelled.is_set():
                        raise InterruptedError("stage cancelled")
                    available = budget.snapshot()["remaining_seconds"] > 0
                    repair = None
                    final_reason = "a2_repair_exhausted" if repair_index >= 2 else "stage_time_exhausted"
                    if repair_index < 2 and available:
                        repair_prompt = a2_repair_prompt(failure, repair_index + 1,runtime=a2_job_chain(path)['runtime_repair'] is not None)
                        repair = dict(index=repair_index+1, prompt=repair_prompt,
                            next_job=repair_job(job,current_job,repair_index+1,repair_prompt))
                        final_reason = None
                    with locked(Path(host_tools["root"]) / "prepare.lock"):
                        if (attempt / "acceptance.json").exists():
                            raise RuntimeError("accepted A2 cannot authorize repair")
                        publish(rejected, dict(job=current_job, error=error,
                            reason_code=failure.reason_code, error_domain=failure.error_domain,
                            location=failure.location, repair_index=repair_index, repair=repair, final_reason=final_reason))
                rejection = read_json(rejected)
                repair = rejection.get("repair")
                if not repair:
                    raise A2PreparationFailed(rejection['final_reason'], rejected)
                a2_job_chain(path)
                parent_job, current_job = current_job, repair["next_job"]
                repair_index, prompt, purpose = repair["index"], repair["prompt"], "repair"
                attempt = path / "attempts" / current_job
                continue
            next_job = identity([job, current_job, purpose, prompt])
            attempt = path / "attempts" / next_job
            state = budget.snapshot()
            if (not (attempt / "terminal.json").exists()
                    and next_job not in state["jobs"] and state["remaining_seconds"] <= 0):
                raise RuntimeError(f"no time left to reconnect in {stage}")
            if role == "A2" and (terminal.get("recovery") or billing) != dict(next_job=next_job,prompt=prompt):
                raise RuntimeError("A2 recovery authorization changed")
            parent_job, current_job = current_job, next_job

    @staticmethod
    def continue_stage(terminal,workspace,*,resume=False):
        # The one return/recovery gate. Acceptance is an independent fact.
        from robolab.benchmark.codex_runtime import settle_call_cleanup,reconciled_turn_state
        if not terminal.get('writer_stopped') or not terminal.get('response_ref'):
            raise RuntimeError('stage paused: original writer/response proof is missing')
        if hashlib.sha256(Path(terminal['response_ref']).read_bytes()).hexdigest()!=terminal.get('response_sha256'):
            raise RuntimeError('stage paused: original response identity mismatch')
        response=read_json(terminal['response_ref'])
        payload=response.get('payload',response)
        state=reconciled_turn_state(payload)
        cleanup_ref=payload.get('cleanup_ref')
        call=Path(str(cleanup_ref).removesuffix('.cleanup.json')+'.json') if cleanup_ref else None
        cleanup=settle_call_cleanup(call,workspace,writer_stopped=True,resume=resume) if call else False
        if (state=='unresolved' and not cancelled_turn_recoverable(terminal,payload) or not cleanup or payload.get('control_finalized') is not True
                or type(payload.get('lease_lost')) is not bool
                or payload['lease_lost'] and payload.get('native_terminal_reason')=='completed'):
            raise RuntimeError('stage paused: original turn or cleanup is unconfirmed; no new model dispatch')

    @staticmethod
    def seal_submission(workspace, attempt, job):
        import hashlib
        archive = attempt / "sealed_submission"
        manifest = attempt / "delivery.json"
        if manifest.exists():
            if read_json(manifest)["job"] != job:
                raise RuntimeError("sealed submission job changed")
            return archive
        submission = workspace / "outputs/submission"
        archive.mkdir(parents=True, exist_ok=True)
        hashes, excluded = {}, {}
        if submission.is_symlink():
            raise DeliveryError("submission must be a local directory")
        for f in sorted(submission.rglob("*")):
            if f.is_dir() and not f.is_symlink():
                continue
            relative = f.relative_to(submission)
            try:
                file = regular_file(submission, relative)
            except DeliveryError as exc:
                excluded[str(relative)] = str(exc)
                continue
            data = file.read_bytes()
            hashes[str(relative)] = hashlib.sha256(data).hexdigest()
            publish_bytes(archive / relative, data)
        publish(manifest, dict(job=job, files=hashes, excluded=excluded))
        return archive
