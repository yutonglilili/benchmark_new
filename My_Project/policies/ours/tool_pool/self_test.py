"""CLI diagnostics using the required stage checker; no simulator.

Run: python inputs/self_test.py A2 outputs/submission --cases all
Use packet_reader.read_case and its named case/api/diagnostics fields.
Final acceptance requires the Host self_test receipt for current bytes. CLI
reports alone are untrusted diagnostics, not algorithm or physical validation.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from ours_delivery import critic_config, normalize_critic, pool_proposal, python_entries, text_list, candidate_names, candidate_layout, problem_manifest, problem_entry, tool_requirements, MAX_PROGRAMS
from ours_critic_api import make_api, effect_event, public_case, assessment, valid_verdict
from ours_public_api import InputUnavailable, FROZEN_READS, public_context
from public_codec import restore_public
from dependency_core import DependencyError
from validation import (io_contract, output_contract, validate_input, validate_output, classification, validate_plan,
                        validate_program_submission, canonical_value, fixture_preflight, validate_metrics, CRITIC_SIGNATURES)
from ours_critic_api import applicability_case

INPUTS = Path(__file__).resolve().parent
sys.path.insert(0, str(INPUTS / "dependencies"))


def read_json(path):
    from ours_storage import load_json
    return load_json(path)


from case_data import CaseRead, load_case, load_prepared_case, declared_path


def load_module(path):
    path = Path(path).resolve()
    spec = importlib.util.spec_from_file_location("self_test_" + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def bind_recorded_reads(module, context):
    """Replay only the exact saved public read; actions cannot run here."""
    from copy import deepcopy
    from functools import partial
    from tool_runtime import same_value

    def replay(name, *args, **kwargs):
        if (name not in FROZEN_READS or name != context["operation"]
                or not same_value(list(args), context["args"])
                or not same_value(kwargs, context["kwargs"])):
            raise InputUnavailable("no matching public read at this capture: " + name)
        return deepcopy(context["observation"])

    packet = read_json(INPUTS / "stage_context.json")
    catalog = read_json(INPUTS / packet["formal_tools_file"])
    names = [entry["name"] for entry in catalog.values() if entry.get("locked")]
    public = SimpleNamespace(**{name: partial(replay, name) for name in names})
    for target in [module, *(m for n, m in list(sys.modules.items()) if n.startswith("tool_"))]:
        target.public = public
        for name in names:
            setattr(target, name, getattr(public, name))


def check(role, directory):
    directory = Path(directory)
    def obj(name):
        value = read_json(directory / name)
        if not isinstance(value, dict):
            raise ValueError(name + " must contain an object")
        return value
    if role == "A2":
        target = obj("target.json")
        io_contract(target)
        if not isinstance(target.get("objective"), str) or not target["objective"].strip() or target.get("defer"):
            raise ValueError("A2 requires an evaluable objective")
        operations = text_list(target.get("context_operations"), "context_operations")
        if not operations or any(not op.strip() for op in operations):
            raise ValueError("context_operations must list nonempty recorded operation names")
        python_entries((directory / "prepare_inputs.py").read_text(), ("prepare_inputs",))
        critic_config(obj("critic.json"))
        python_entries((directory / "critic.py").read_text(), ("classify_case", "evaluate", "check_effect"))
    elif role == "A3":
        for name in candidate_names(obj("submit.json").get("candidates")):
            python_entries((directory / name / "tool.py").read_text(), ("run",))
            if not isinstance(read_json(directory / name / "card.json"), dict):
                raise ValueError("card.json must contain an object")
    elif role == "A4":
        from ours_delivery import program_folders
        folders = program_folders(directory)
        packet = read_json(INPUTS / "stage_context.json")
        aliases = dict(packet.get("inherited_aliases", {}))
        for kind in ("formal_tools", "candidates"):
            if kind + "_file" in packet:
                for version, tool in read_json(INPUTS / packet[kind + "_file"]).items():
                    if not tool.get("locked"):
                        aliases[tool["selection_name"]] = version
        for _, folder in folders:
            files = {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}
            validate_program_submission(files, aliases, inherited=packet.get("inherited_aliases"))
            response = isolated_call("import", files["policy.py"].decode(),
                dict(inputs={}, entries={"run_task": ["public", "tools"]}),
                INPUTS.parent / "outputs/program_checks" / folder.name,
                helpers={k:v for k,v in files.items() if k.startswith("helpers/")} |
                    {"helpers/__init__.py": b"", "runtime.py": (INPUTS / "tool_runtime.py").read_bytes()})
            check_call(response, role="A4", step="import")
    elif role == "A5":
        return pool_proposal(obj("pool_update.json"))[1]
    else:
        raise ValueError("unknown self-test role: " + str(role))
    return []

class RemoteCallError(ValueError):
    def __init__(self, response):
        self.response = response
        label, separator, _ = response.get("error", "").partition(":")
        self.remote_type = label if separator else ("ResourceLimit" if response["status"] == "resource_limit" else "RuntimeError")
        super().__init__(response.get("error", response["status"]))


class SelfTestStopped(BaseException):
    pass


def check_call(response, *, role, step, frozen=False):
    """Classify trusted runner status, independently of submitted READY fields."""
    if response.get("status") == "ok":
        return
    if response.get("status") in ("interrupted", "cancelled"):
        raise SelfTestStopped("interrupted")
    error = (DependencyError(response.get("error", "isolated infrastructure failed"))
             if response.get("status") == "infrastructure_error" or frozen else RemoteCallError(response))
    error.response = response
    error.role, error.step = role, step
    if step == "prepare" and not isinstance(error, DependencyError):
        error.reason_code, error.error_domain = "preparer_execution_error", "preparer"
    raise error



def install_stop_handlers(timeout, stop):
    import math
    import signal
    import time
    if timeout is not None and (not math.isfinite(timeout) or timeout <= 0):
        raise ValueError("timeout-seconds must be positive and finite")
    handlers = {sig:signal.getsignal(sig) for sig in (signal.SIGTERM,signal.SIGINT,signal.SIGALRM)}
    previous = signal.getitimer(signal.ITIMER_REAL)
    started = time.monotonic()
    for sig in handlers:
        signal.signal(sig,stop)
    if timeout is not None:
        signal.setitimer(signal.ITIMER_REAL,timeout)
    return handlers, previous, started


def restore_stop_handlers(saved):
    if saved is None:
        return
    import signal
    import time
    handlers, previous, started = saved
    signal.setitimer(signal.ITIMER_REAL,0)
    for sig,handler in handlers.items():
        signal.signal(sig,handler)
    delay,interval = previous
    if delay:
        signal.setitimer(signal.ITIMER_REAL,max(1e-6,delay-(time.monotonic()-started)),interval)


def begin_report(role, out, **selected):
    """Initialization errors use the same structured failure surface; never overwrite."""
    from uuid import uuid4
    from test_report import TestReport
    out = Path(out).resolve() if out else INPUTS.parent / "outputs/self_test" / ("attempt_" + uuid4().hex)
    try:
        if not out.is_relative_to(INPUTS.parent / "outputs/self_test"):
            raise ValueError("self-test results must be under outputs/self_test")
        return TestReport(out, dict(role=role, **selected))
    except (OSError, ValueError) as exc:
        print(json.dumps(dict(state="incomplete", passed=False, failures=[dict(error_domain="delivery",
            reason_code="check_initialization_error", error_type=type(exc).__name__, message=str(exc),
            file=str(out), details_file=None)])))
        return None


def run_critic_self_test(directory, *, problem_id=None, cases=("all",), fixtures=None, out=None, timeout_seconds=None):
    """The A2 acceptance checker: full input plan, bindings and independent fixtures."""
    from datetime import datetime
    from uuid import uuid4
    from test_report import TestReport
    from validation import check_fixture, FixtureError, validate_gate_probes
    import hashlib
    import signal
    import traceback
    submission = Path(directory).resolve()
    directory = submission
    report = begin_report("A2", out, problem_id=problem_id)
    if report is None:
        return 1
    out = report.directory
    state, saved_signals, case_plan = "incomplete", None, []
    fixture_results, not_tested, calibration = {}, [], []
    fixture_assertions_done, pair_ordering_done = set(), set()
    calibration_rows, pairs = {}, {}
    fixtures_path = None
    executed_effect_checkers = set()
    def stop(signum, frame):
        raise SelfTestStopped("timeout" if signum == signal.SIGALRM else "interrupted")
    def call(mode, code, request, assets):
        response = isolated_call(mode, code, request, out, assets=assets)
        if response.get("status") == "resource_limit":
            raise SelfTestStopped("timeout")
        check_call(response, role="A2", step=mode)
        return response
    def fixture_active(fixture, step="fixture"):
        report.active = dict(kind="fixture", fixture_id=fixture["id"], fixture_line=fixture["id"],
            line=fixture["_line"], file=str(fixtures_path.relative_to(INPUTS.parent)),
            problem_id=problem_id, step=step)
    def remember_assessment(fixture, result):
        if fixture["id"] in calibration_rows:
            calibration_rows[fixture["id"]].update(score=result.get("score"), ready=result.get("ready"))
    try:
        saved_signals = install_stop_handlers(timeout_seconds, stop)
        try:
            issued_problem = read_json(INPUTS / "problem.json")
            if problem_id not in (None, issued_problem["id"]):
                raise ValueError("problem does not match issued A1 goal")
            problem_id = issued_problem["id"]
            report.selected["problem_id"] = problem_id
        except (OSError,ValueError,KeyError,TypeError) as exc:
            raise DependencyError("fixed issued problem.json could not be loaded") from exc
        if list(cases) != ["all"]:
            raise ValueError("A2 validation requires the complete prepared case plan")
        candidate_path = (Path(fixtures) if fixtures is not None else directory/"critic_fixtures.jsonl").resolve()
        if not candidate_path.is_relative_to(submission):
            raise ValueError("critic fixtures must be part of the submission")
        fixtures_path = candidate_path
        try:
            bundle = read_json(INPUTS / "prepared" / problem_id / "bundle.json")
        except (OSError, ValueError) as exc:
            raise DependencyError("fixed prepared bundle could not be loaded") from exc
        try:
            packet=read_json(INPUTS / "stage_context.json")
            profiles = read_json(INPUTS / packet["reference_profiles_file"])
            if not isinstance(profiles,dict) or any(not isinstance(p,dict) or not {"semantic","frame","unit"}<=p.keys() for p in profiles.values()):
                raise TypeError("invalid fixed reference profiles")
            direction = bundle["target"]["primary_Q"]
            catalog=read_json(declared_path(packet["formal_tools_file"],inputs_root=INPUTS))
            if not isinstance(catalog,dict) or any(not isinstance(entry,dict) for entry in catalog.values()):
                raise TypeError("invalid fixed public tool catalog")
            public_operations=set()
            for entry in catalog.values():
                if entry.get("locked") is True:
                    name=entry.get("name")
                    if not isinstance(name,str) or not name.isidentifier():
                        raise ValueError("invalid fixed public operation name")
                    public_operations.add(name)
        except (OSError,ValueError,TypeError,KeyError) as exc:
            raise DependencyError("fixed stage/prepared/reference materials could not be loaded") from exc
        from validation import critic_static_diagnostics, StaticValidationErrors
        report.plan([dict(kind="import")] + [dict(kind="case_plan",case_ref=e["case_ref"]) for e in bundle["preview"]])
        errors=critic_static_diagnostics(directory,profiles,direction,{e["case_ref"] for e in bundle["preview"]},
                                     fixtures_path=fixtures_path,public_operations=public_operations)
        if errors:raise StaticValidationErrors(errors)
        target = read_json(directory / "target.json")
        if issued_problem != bundle["problem"]:
            raise ValueError("problem metadata differs from prepared bundle")
        if {k:v for k,v in target.items() if k not in ("target_id","primary_Q","Q")} != {k:v for k,v in bundle["target"].items() if k not in ("target_id","primary_Q","Q")}:
            raise ValueError("target differs from prepared bundle")
        if hashlib.sha256((directory / "prepare_inputs.py").read_bytes()).hexdigest() != bundle["prepare_sha256"]:
            raise ValueError("preparer differs from prepared bundle")
        check("A2", directory)
        code = (directory / "critic.py").read_text()
        report.active = dict(kind="fixture_preflight", file=str(fixtures_path.relative_to(INPUTS.parent)), problem_id=problem_id)
        samples = []
        for line_number, line in enumerate(fixtures_path.read_text().splitlines(), 1):
            if line.strip():
                try:
                    item = json.loads(line)
                except ValueError as exc:
                    raise FixtureError(str(exc), {"_line":line_number}) from exc
                if not isinstance(item, dict):
                    raise FixtureError("fixture must be an object", {"_line":line_number})
                samples.append(dict(item, _line=line_number))
        config = normalize_critic(read_json(directory / "critic.json"), profiles, direction,public_operations=public_operations)
        report.plan([dict(kind="import")] + [dict(kind="case_plan",case_ref=e["case_ref"]) for e in bundle["preview"]]
            + [dict(kind="fixture",fixture_id=f["id"],fixture_line=f["id"],line=f["_line"],
                file=str(fixtures_path.relative_to(INPUTS.parent))) for f in samples])
        pairs = fixture_preflight(samples, target, config, {e["case_ref"] for e in bundle["preview"]})
        report.active = dict(kind="import",step="import",problem_id=problem_id)
        imported = call("import", code, dict(inputs={}, entries={name:list(args) for name,args in CRITIC_SIGNATURES.items() if name!="prepare_inputs"}), {})
        report.add(dict(kind="import", status="completed", call_detail=imported.get("detail_path")))
        loaded_cases = {}
        for entry in bundle["preview"]:
            name = entry["case_ref"]
            report.active = dict(kind="case_plan", case_ref=name, step="binding")
            report.save()
            loaded = load_prepared_case(problem_id, name, directory / "critic.json")
            case, _, diag = loaded
            validate_input(case.inputs, target["input_schema"])
            config = diag["config"]
            if any(type(r.get("required")) is not bool for r in config["references"]):
                raise ValueError("A2 must declare required true/false for every reference")
            required = {r["id"]:diag["references"][r["id"]] for r in config["references"] if r["required"]}
            request = dict(inputs=applicability_case(vars(case)), references=required, parameters=config["parameters"])
            value = call("classify", code, request, diag["assets"])["assessment"]
            again = call("classify", code, request, diag["assets"])["assessment"]
            if value != again:
                raise ValueError("nondeterministic input applicability")
            if value["evaluation_status"] == "expected_rejection" and target["output_schema"]["rejection"] is None:
                raise ValueError("expected_rejection requires an explicit public rejection output schema")
            row = dict(value, case_id=case.case_id, seed=case.seed, references=diag["references"])
            case_plan.append(row); loaded_cases[name] = loaded
            report.add(dict(kind="case_plan", case_ref=name, status="completed", classification=value,
                unavailable=diag["unavailable"]))
        validate_plan(case_plan, config["references"])
        for fixture in samples:
            fixture_active(fixture)
            tags = set(fixture.get("calibration_roles", []))
            if tags:
                row = dict(pair_id=fixture.get("pair_id"), fixture_id=fixture["id"],
                    roles=fixture["calibration_roles"], score=None, ready=None,
                    expected_ready=fixture["expected"].get("ready"), result="incomplete")
                calibration.append(row)
                calibration_rows[fixture["id"]] = row
            report.save()
            if fixture["expected"].get("contract_error") is True:
                validate_gate_probes(fixture, {}, config["metrics"])
                fixture_results[fixture["id"]] = dict(hard_contract_rejected=True)
                report.add(dict(kind="fixture", status="completed", hard_contract_rejected=True))
                continue
            if "event" in fixture:
                # Events have their own public context/subjects; no dummy case.
                references = restore_public(fixture.get("references", {}))
                if "case_ref" in fixture:
                    references = loaded_cases[fixture["case_ref"]].diagnostics["references"]
                diag = dict(references=references, config=config, assets={})
            elif "case_ref" in fixture:
                case, _, diag = loaded_cases[fixture["case_ref"]]
            else:
                case = SimpleNamespace(**restore_public(fixture["case"]))
                if set(vars(case)) != {"inputs", "context"}:
                    raise ValueError("synthetic fixture case contains only inputs/context")
                refs = restore_public(fixture.get("references", {}))
                if set(refs) != {r["id"] for r in config["references"]}:
                    raise ValueError("synthetic fixture reference names differ from critic declaration")
                for spec in config["references"]:
                    ref = refs[spec["id"]]
                    if type(ref.get("available")) is not bool or any(ref.get(k) != spec[k] for k in ("semantic", "frame", "unit")):
                        raise ValueError("synthetic fixture reference binding/unit mismatch")
                diag = dict(references=refs, config=config, assets={})
            if "output" in fixture:
                validate_output(fixture["output"], target["output_schema"])
                request = dict(inputs=public_case(vars(case)), output=fixture["output"],
                    references=diag["references"], parameters=config["parameters"])
                response = call("critic", code, request, diag["assets"])
                result = assessment(response)
                if result is None:
                    raise ValueError("invalid finite quality assessment")
                remember_assessment(fixture, result)
                validate_metrics(result, config["metrics"], output=fixture["output"])
                if result != call("critic", code, request, diag["assets"])["assessment"]:
                    raise ValueError("nondeterministic evaluate")
                optional = {r["id"] for r in config["references"] if not r["required"]}
                if optional:
                    disabled = {k:(dict(ref, available=False, value=None, reason="optional diagnostic fixture")
                        if k in optional else ref) for k,ref in diag["references"].items()}
                    control = assessment(call("critic", code, dict(request, references=disabled), diag["assets"]))
                    if control is None or (control["score"], control["ready"]) != (result["score"], result["ready"]):
                        raise ValueError("optional diagnostic reference changed quality score/READY")
            elif "event" in fixture:
                event = restore_public(fixture["event"])
                spec = next(g for g in config["effect_checkers"] if g["checker_id"] == event["checker_id"])
                if event["goal_kind"] != spec["goal_kind"] or event["checkpoint"]["event"] != spec["checkpoint"]:
                    raise ValueError("event fixture checker kind/checkpoint binding mismatch")
                refs = {k:v for k,v in diag["references"].items() if k in spec["reference_ids"]}
                roles = sorted(s["subject_role"] for s in event["subjects"])
                wanted = sorted(spec.get("subject_roles") or [spec["subject_role"]])
                missing_refs = sorted(k for k,r in refs.items() if not r["available"])
                checker_executed = False
                if roles != wanted:
                    result = dict(status="unknown", measurements={},
                        reason=f"required invocation roles {wanted}, observed {roles}; checker not executed")
                elif not event["checkpoint"]["reached"]:
                    result = dict(status="unknown", measurements={}, reason="checkpoint not reached; checker not executed")
                elif missing_refs:
                    result = dict(status="unknown", measurements={},
                        reason="missing same-checkpoint references: " + ", ".join(missing_refs) + "; checker not executed")
                else:
                    checker_executed = True
                    executed_effect_checkers.add(spec["checker_id"])
                    result = call("effect", code, dict(inputs=fixture["event"], references=refs, parameters=config["parameters"]), diag["assets"])["assessment"]
                if not valid_verdict(result):
                    raise ValueError("invalid effect verdict")
                subjects = event["subjects"]
                # Match real effect interpretation: unavailable preconditions
                # produce Host unknown, without calling/validating a checker.
                # An executed checker's own unknown still obeys its metrics.
                if checker_executed:
                    validate_metrics(result, config["metrics"], scope=spec["goal_kind"],
                        output=subjects[0].get("output") if len(subjects) == 1 else None)
            else:
                if fixture.get("prepare_from_context") is True:
                    prepared = isolated_call("prepare", (directory / "prepare_inputs.py").read_text(),
                        dict(inputs=public_context(case.context)), out)
                    if prepared.get("status") == "input_unavailable":
                        error = ValueError("preparer_filtered_declared_case: " + str(prepared.get("error", "")))
                        error.reason_code = "preparer_filtered_declared_case"
                        error.error_domain = "preparer"
                        raise error
                    if prepared.get("status") == "resource_limit":
                        raise SelfTestStopped("timeout")
                    check_call(prepared, role="A2", step="prepare")
                    actual_inputs = restore_public(prepared["output"])
                    try:
                        validate_input(actual_inputs, target["input_schema"])
                    except ValueError as exc:
                        exc.reason_code, exc.error_domain = "preparer_input_invalid", "preparer"
                        raise
                    if canonical_value(actual_inputs) != canonical_value(case.inputs):
                        error = FixtureError("preparer output differs from independent expected inputs", fixture, pointer="/case/inputs")
                        error.reason_code, error.error_domain = "preparer_input_mismatch", "input_binding"
                        raise error
                    case = SimpleNamespace(**dict(vars(case), inputs=actual_inputs,
                                                  context=public_context(case.context)))
                request = dict(inputs=applicability_case(vars(case)),
                    references={r["id"]:diag["references"][r["id"]] for r in config["references"] if r["required"]}, parameters=config["parameters"])
                result = call("classify", code, request, diag["assets"])["assessment"]
            fixture_results[fixture["id"]] = result
            report.add(dict(kind="fixture", status="completed", assessment=result,
                **{k:result[k] for k in ("score", "ready") if k in result},
                **({"verdict":result["status"]} if "status" in result else {})))
            is_functional = bool(tags & {"functional_failure", "functional_success"})
            if is_functional:
                if result.get("ready") is not fixture["expected"]["ready"]:
                    error = FixtureError("functional_ready_mismatch", fixture, pointer="/expected/ready",
                        expected=fixture["expected"].get("ready"), actual=result.get("ready"))
                    error.reason_code, error.error_domain = "functional_ready_mismatch", "critic"
                    raise error
            checked = dict(fixture, expected={k:v for k,v in fixture["expected"].items() if k not in ("score_min","score_max")}) if is_functional else fixture
            check_fixture(checked, result)
            validate_gate_probes(fixture, result, config["metrics"])
            if checked["expected"] == fixture["expected"]:
                fixture_assertions_done.add(fixture["id"])
        for pair_id, rows in pairs.items():
            fixture_active(rows[0], "pair_ordering")
            better = [fixture_results[f["id"]]["score"] for f in rows if f["role"] == "better"]
            worse = [fixture_results[f["id"]]["score"] for f in rows if f["role"] == "worse"]
            if min(better) <= max(worse):
                functional = any("functional_success" in f.get("calibration_roles", []) for f in rows)
                error = FixtureError("same-case independent better/worse ordering violated: " + pair_id, rows[0], pointer="/pair_id",
                    expected="min(better_scores) > max(worse_scores)",
                    actual=dict(pair_id=pair_id, members=[dict(fixture_id=f["id"], line=f["_line"],
                        role=f["role"], score=fixture_results[f["id"]]["score"]) for f in rows]))
                error.reason_code = "functional_ordering_mismatch" if functional else "fixture_ordering_mismatch"
                error.error_domain = "critic"
                for f in rows:
                    if f["id"] in calibration_rows:
                        calibration_rows[f["id"]].update(result="failed", reason_code=error.reason_code)
                raise error
            pair_ordering_done.add(pair_id)
        for fixture in samples:
            if set(fixture.get("calibration_roles", [])) & {"functional_failure", "functional_success"}:
                fixture_active(fixture, "fixture_assertions")
                check_fixture(fixture, fixture_results[fixture["id"]])
                fixture_assertions_done.add(fixture["id"])
        report.active = dict(kind="coverage", problem_id=problem_id, step="coverage")
        for spec in config["effect_checkers"]:
            if not any("event" in f and restore_public(f["event"])["checker_id"] == spec["checker_id"] for f in samples):
                not_tested.append(dict(checker_id=spec["checker_id"], goal_kind=spec["goal_kind"], reason="no independent event fixture"))
            elif spec["checker_id"] not in executed_effect_checkers:
                not_tested.append(dict(checker_id=spec["checker_id"], goal_kind=spec["goal_kind"],
                    reason_code="fixture_precondition_unavailable", reason="event preconditions unavailable; checker not executed"))
            if spec["goal_kind"] == "output_quality" and spec["checker_id"] not in executed_effect_checkers:
                raise ValueError("output_quality checker lacks an executed independent fixture: " + spec["checker_id"])
        covered = {f["expected"].get("evaluation_status") for f in samples if "output" not in f and "event" not in f}
        for branch in sorted({r["evaluation_status"] for r in case_plan} - covered):
            not_tested.append(dict(applicability=branch, reason="no independent classification fixture"))
        state = "complete"
    except SelfTestStopped as exc:
        state = str(exc)
        report.add(dict(report.active or {}, status=state, message=state))
    except (Exception, SystemExit) as exc:
        domain = getattr(exc, "error_domain", "infrastructure" if isinstance(exc,DependencyError) else "critic")
        code = getattr(exc, "reason_code", "fixed_material_error" if isinstance(exc,DependencyError) else
                       "fixture_expectation_invalid" if isinstance(exc,FixtureError) else "critic_validation_error")
        failed_id = getattr(exc, "location", {}).get("fixture_id") or (report.active or {}).get("fixture_id")
        if failed_id in calibration_rows and domain != "infrastructure":
            calibration_rows[failed_id].update(result="failed", reason_code=code)
        if getattr(exc,"errors",None):
            for error in exc.errors:
                error=dict(error)
                error["file"]=str((directory/error["file"]).resolve().relative_to(INPUTS.parent.resolve()))
                if error.get("fixture_id") is not None:
                    error.setdefault("fixture_line", error["fixture_id"])
                report.add(dict(dict(status="error",error_domain="critic",reason_code="fixture_expectation_invalid" if error.get("kind")=="fixture_preflight" else "critic_validation_error"), **error))
        else:
            report.add(dict(report.active or dict(kind="setup"), status="error", error_type=getattr(exc,"remote_type",type(exc).__name__),
                error_domain=domain, reason_code=code, message=str(exc), traceback=traceback.format_exc(),
                **getattr(exc,"location",{}),
                call_response=getattr(exc,"response",None)))
    finally:
        restore_stop_handlers(saved_signals)
        summary = report.finish(state)
    passed = state == "complete" and not summary["counts"].get("error")
    for row in calibration:
        if (row["result"] == "incomplete" and row["fixture_id"] in fixture_assertions_done
                and all(pair_id in pair_ordering_done for pair_id, members in pairs.items()
                        if any(f["id"] == row["fixture_id"] for f in members))):
            row["result"] = "passed"
    actual_ids = {r["fixture_id"] for r in calibration}
    calibration.extend(dict(pair_id=f.get("pair_id"), fixture_id=f["id"], roles=f["calibration_roles"],
        score=None, ready=None, expected_ready=f["expected"].get("ready"), result="not_run")
        for f in locals().get("samples", []) if f.get("calibration_roles") and f["id"] not in actual_ids)
    summary.update(passed=passed, case_plan=case_plan, not_tested=not_tested, functional_calibration=calibration,
        fixture_sha256=hashlib.sha256(fixtures_path.read_bytes()).hexdigest() if fixtures_path is not None and fixtures_path.is_file() else None)
    (out / "summary.json").write_text(json.dumps(summary, allow_nan=False))
    print(json.dumps({k:v for k,v in summary.items() if k != "case_plan"}))
    return int(not passed)


def isolated_call(mode, source, request, out, *, helpers=None, assets=None, seconds=300):
    """Formal call_core in a fresh process, scratch, RNG and read allowlist."""
    import os
    import signal
    import subprocess
    import time
    from uuid import uuid4
    from public_codec import encode
    started = time.monotonic()
    timing = {}
    root = Path(out) / "calls" / uuid4().hex
    for name in ("input", "scratch"):
        (root / name).mkdir(parents=True)
    payload = dict(request)
    if "references" in payload:
        payload["references"] = {k:{f:v for f,v in ref.items() if f != "asset_files"} for k,ref in payload["references"].items()}
    for field in ("inputs", "output", "references", "recorded_read"):
        if field in payload:
            payload[field] = encode(restore_public(payload[field]))
    (root / "input/request.json").write_text(json.dumps(dict(payload, mode=mode), allow_nan=False))
    timing["input_encode_write_seconds"] = time.monotonic()-started
    materializing = time.monotonic()
    (root / "input/submitted.py").write_text(source)
    files = {name: (INPUTS / name).read_bytes() for name in
             ("ours_public_api.py", "ours_critic_api.py", "critic_math.py", "public_codec.py", "tool_runtime.py", "validation.py")}
    files.update(helpers or {})
    files.update({name:Path(path).read_bytes() for name,path in (assets or {}).items()})
    for name,data in files.items():
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("invalid self-test dependency path")
        file = root / "input" / relative
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data.encode() if isinstance(data,str) else data)
    timing["materialize_seconds"] = time.monotonic()-materializing
    env = dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    with (root / "stdout.log").open("wb") as stdout, (root / "stderr.log").open("wb") as stderr:
        spawning = time.monotonic()
        child = subprocess.Popen([sys.executable, "-B", str(INPUTS / "self_test_worker.py"), str(root)],
                                 stdout=stdout, stderr=stderr, start_new_session=True, env=env)
        timing["popen_seconds"] = time.monotonic()-spawning
        waiting = time.monotonic()
        try:
            child.wait(timeout=seconds)
        except subprocess.TimeoutExpired:
            return dict(status="resource_limit", error="self-test call timed out", detail_path=str(root),
                        timing=dict(timing,wall_seconds=time.monotonic()-started))
        finally:
            timing["wait_seconds"] = time.monotonic()-waiting
            cleaning = time.monotonic()
            # A child cannot retain subprocesses after a completed/error/timeout call.
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
            child.wait(timeout=5)
            timing["parent_cleanup_seconds"] = time.monotonic()-cleaning
            timing["wall_seconds"] = time.monotonic()-started
            (root/"parent_timing.json").write_text(json.dumps(timing))
    result = root / "scratch/result.json"
    if not result.exists():
        return dict(status="resource_limit" if (root/"scratch/ready.json").exists() else "infrastructure_error",
                    error="self-test worker exited without result", detail_path=str(root),timing=timing)
    value = read_json(result)
    if child.returncode != 0:
        return dict(status="error", error="self-test worker nonzero exit: " + str(child.returncode),
                    detail_path=str(root), returncode=child.returncode, timing=timing)
    value["detail_path"] = str(root)
    value["parent_timing"] = timing
    return value


def run_batch(role, directory, *, cases=None, fixtures=None, out=None, timeout_seconds=None):
    """Exactly the Host-frozen smoke set; never import or execute a critic."""
    from datetime import datetime
    from uuid import uuid4
    from test_report import TestReport
    from dependency_core import tool_dependencies, offline_bindings, dependency_closure
    import hashlib
    import signal
    import traceback
    directory = Path(directory).resolve()
    report = begin_report(role, out, mode="hard_smoke")
    if report is None:
        return 1
    out = report.directory
    summaries, saved_signals = [], None
    state = "incomplete"
    def stop(signum, frame):
        raise SelfTestStopped("timeout" if signum == signal.SIGALRM else "interrupted")
    try:
        if role != "A3" or cases is not None or fixtures is not None:
            raise ValueError("A3 uses only frozen smoke_case_ids; --cases/--fixtures are not authorized")
        saved_signals = install_stop_handlers(timeout_seconds, stop)
        packet = read_json(INPUTS / "stage_context.json")
        io = read_json(INPUTS / packet["contract_file"])
        contract = io["output_schema"]
        output_contract(contract)
        smoke = packet["smoke_case_ids"]
        entries = [r for r in packet["cases"] if r["case_id"] in smoke]
        if not smoke or len(smoke) > 5 or len(set(smoke)) != len(smoke) or {e["case_id"] for e in entries} != set(smoke):
            raise DependencyError("invalid frozen smoke case set")
        names = candidate_names(read_json(directory / "submit.json").get("candidates"))
        candidate_layout(directory, names)
        graph = read_json(INPUTS / packet["dependency_graph_file"])
        catalog = read_json(INPUTS / packet["formal_tools_file"])
        previous = packet.get("previous_tools", {})
        native = {v:e["name"] for v,e in catalog.items() if e.get("locked")}
        aliases = {e["selection_name"]:v for v,e in catalog.items() if "selection_name" in e}
        aliases.update({a:e["version"] for a,e in previous.items()})
        available = dict(catalog, **{e["version"]:{} for e in previous.values()})
        def node(version):
            if version not in graph:
                raise DependencyError("missing frozen dependency node: " + version)
            return graph[version]
        cache_file = INPUTS / "trusted_check_cache.json"
        cache = read_json(cache_file) if cache_file.is_file() else {}
        report.plan([dict(kind="smoke", candidate=n, case_ref=e["case_ref"]) for n in names for e in entries])
        for name in names:
            rows = []
            report.active = dict(kind="candidate_load", candidate=name, step="load", file=name + "/tool.py")
            candidate = dict(candidate=name, passed=False, case_count=len(entries), rows=rows,
                             cached=name in cache, executed_cases=0)
            summaries.append(candidate)
            try:
                source = (directory / name / "tool.py").read_text()
                python_entries(source, ("run",))
                if not isinstance(read_json(directory / name / "card.json"), dict):
                    raise ValueError("card.json must be an object")
                source, deps = tool_dependencies(source, available, aliases)
                selected = dependency_closure(deps, native, node)
                helpers = {}
                for v,n in selected.items():
                    data = declared_path(n["code_file"]).read_bytes()
                    if hashlib.sha256(data).hexdigest() != n["code_sha256"]:
                        raise DependencyError("frozen dependency checksum mismatch: " + v)
                    helpers["tool_" + v + ".py"] = data
                for entry in entries:
                    report.active = dict(kind="smoke", candidate=name, case_ref=entry["case_ref"], step="tool", file=name + "/tool.py")
                    report.save()
                    if name in cache:
                        old = next(r for r in cache[name]["rows"] if r["case_ref"] == entry["case_ref"])
                        row = dict(old, cached=True)
                    else:
                        loaded = load_case(entry["file"])
                        case = loaded.case
                        validate_input(case.inputs, io["input_schema"])
                        if case.case_id != entry["case_id"] or case.seed != entry["seed"]:
                            raise DependencyError("fixed case index identity mismatch")
                        request = dict(inputs=case.inputs, **offline_bindings(deps, case.context, native,
                            lambda v:node(v)["public_dependencies"], FROZEN_READS))
                        response = isolated_call("tool", source, request, out, helpers=helpers)
                        check_call(response, role="A3", step="tool")
                        branch = validate_output(response["output"], contract)
                        plan = next(r for r in packet["case_plan"] if r["case_id"] == entry["case_id"])
                        if plan["evaluation_status"] == "expected_rejection" and branch != "rejection":
                            raise ValueError("frozen public-input case requires the explicit rejection branch")
                        row = dict(case_ref=entry["case_ref"], case_id=entry["case_id"], status="completed",
                            hard_contract_ok=True, branch=branch, call_detail=response.get("detail_path"))
                    rows.append(row)
                    candidate["executed_cases"] = 0 if name in cache else len(rows)
                    report.add(dict(row, kind="smoke", candidate=name))
            except DependencyError:
                raise
            except (Exception, SystemExit) as exc:
                report.add(dict(report.active or {}, kind="smoke", candidate=name, status="error",
                    error_domain="candidate", reason_code="hard_contract_error", error_type=type(exc).__name__,
                    message=str(exc), traceback=traceback.format_exc(), call_response=getattr(exc, "response", None)))
            passed = len(rows) == len(entries) and all(r["hard_contract_ok"] for r in rows)
            candidate["passed"] = passed
        state = "complete"
    except SelfTestStopped as exc:
        state = str(exc)
        report.add(dict(report.active or {}, status=state, message=state))
    except (Exception, SystemExit) as exc:
        report.add(dict(report.active or dict(kind="setup"), status="error", error_type=type(exc).__name__,
            error_domain="infrastructure" if isinstance(exc,DependencyError) else "delivery",
            reason_code="fixed_material_error" if isinstance(exc,DependencyError) else "setup_contract_error",
            message=str(exc), traceback=traceback.format_exc()))
    finally:
        restore_stop_handlers(saved_signals)
        (out / "candidates.json").write_text(json.dumps(summaries, allow_nan=False))
        summary = report.finish(state)
    passed = state == "complete" and len(summaries) == 3 and all(c["passed"] for c in summaries) and not summary["counts"].get("error")
    summary.update(passed=passed, candidates=summaries)
    (out / "summary.json").write_text(json.dumps(summary, allow_nan=False))
    print(json.dumps(summary))
    return int(not passed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=["A2", "A3", "A4", "A5"])
    parser.add_argument("directory", type=Path)
    parser.add_argument("--cases", nargs="+", default=None)
    parser.add_argument("--fixtures", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--timeout-seconds", type=float)
    args = parser.parse_args()
    if args.role == "A2":
        raise SystemExit(run_critic_self_test(args.directory,
            cases=args.cases or ["all"], fixtures=args.fixtures, out=args.out, timeout_seconds=args.timeout_seconds))
    if args.role == "A3":
        raise SystemExit(run_batch(args.role, args.directory, cases=args.cases, fixtures=args.fixtures,
                                   out=args.out, timeout_seconds=args.timeout_seconds))
    if args.fixtures or args.cases or args.timeout_seconds is not None:
        parser.error("these options require an A2 or A3 batch self-test")
    import traceback
    report = begin_report(args.role, args.out)
    if report is None:
        raise SystemExit(1)
    try:
        warnings = check(args.role, args.directory)
        passed = True
    except (Exception, SystemExit) as exc:
        passed, warnings = False, []
        report.add(dict(kind="structure", status="error", error_domain="delivery", reason_code="contract_error",
            message=str(exc), traceback=traceback.format_exc()))
    summary = report.finish("complete")
    summary.update(passed=passed, warnings=warnings)
    (report.directory / "summary.json").write_text(json.dumps(summary, allow_nan=False))
    print(json.dumps(summary))
    raise SystemExit(int(not passed))
