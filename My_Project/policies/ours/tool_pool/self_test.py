"""Optional local checks over exactly the published stage files; no simulator.

Run: python inputs/self_test.py A2 outputs/submission
Import load_case, load_module and bind_recorded_reads for numerical checks.
Passing these structural checks does not prove algorithm or effect quality.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from ours_delivery import critic_config, normalize_critic, pool_proposal, python_entries, text_list
from ours_critic_api import make_api, effect_event, public_case, assessment, valid_verdict
from ours_public_api import InputUnavailable, FROZEN_READS
from public_codec import restore_public

INPUTS = Path(__file__).resolve().parent
sys.path.insert(0, str(INPUTS / "dependencies"))


def read_json(path):
    return json.loads(Path(path).read_text())


def load_case(path, parameters=None):
    record = read_json(INPUTS / path)
    case = dict(record, inputs=restore_public(read_json(INPUTS / record["inputs_ref"]["file"])),
                context=restore_public(read_json(INPUTS / record["context_ref"]["file"])))
    refs = restore_public(read_json(INPUTS / record["references_ref"]["file"])) if "references_ref" in record else {}
    return SimpleNamespace(**public_case(case)), make_api(refs, parameters or {})


def load_a2_case(case_ref, critic_json="outputs/submission/critic.json"):
    """Bind a draft critic to one indexed preview, without creating an epoch."""
    from ours_storage import load_json
    from published_references import PublishedEvidence, resolve_published

    packet = read_json(INPUTS / "stage_context.json")
    if (INPUTS / "prepared_bundle.json").exists():
        packet = dict(packet, **{k:v for k,v in read_json(INPUTS / "prepared_bundle.json").items() if k in ("preview", "input_schemas")})
    entries = [row for row in packet.get("preview", []) if row["case_ref"] == case_ref]
    if len(entries) != 1:
        raise ValueError("preview case_ref must identify exactly one indexed case: " + case_ref)
    entry = entries[0]
    record = read_json(INPUTS / entry["file"])
    case, _ = load_case(entry["file"])
    critic_path = Path(critic_json)
    if not critic_path.is_absolute():
        critic_path = INPUTS.parent / critic_path
    config = normalize_critic(load_json(critic_path),
        read_json(INPUTS / packet["reference_profiles_file"]), packet["primary_Q"],
        packet.get("scene_entity_binding"))
    facts = read_json(INPUTS / record["snapshot_file"]) if record.get("snapshot_file") else None
    if facts is not None and (facts["execution_id"] != record["execution_id"]
                              or facts["call_id"] != record["capture_id"]):
        raise ValueError("preview snapshot execution/capture identity mismatch")
    evidence = PublishedEvidence(facts, INPUTS)
    references = {spec["id"]: resolve_published(spec, case.context, evidence, record["capture_id"], packet)
                  for spec in config["references"]}
    assets = {}
    for ref in references.values():
        for name, path in ref.pop("asset_files", {}).items():
            if name in assets and Path(assets[name]).read_bytes() != Path(path).read_bytes():
                raise ValueError("incompatible historical models in one case")
            assets[name] = path
    for path in assets.values():
        folder = str(Path(path).parent)
        if folder not in sys.path:
            sys.path.insert(0, folder)
    decoded = restore_public(references)
    diagnostics = dict(case_ref=case_ref, case_file=entry["file"], config=config,
        references=references, assets=assets,
        unavailable={key: ref.get("reason", "unavailable") for key, ref in references.items() if not ref["available"]},
        snapshot_file=record.get("snapshot_file"))
    return case, make_api(decoded, config["parameters"]), diagnostics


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
    if role == "A1":
        target = obj("target.json")
        if not target.get("defer"):
            if not isinstance(target.get("objective"), str):
                raise ValueError("objective must be text")
            text_list(target.get("context_operations"), "context_operations")
            python_entries((directory / "prepare_inputs.py").read_text(), ("prepare_inputs",))
    elif role == "A12":
        check("A1", directory)
        if not obj("target.json").get("defer"):
            check("A2", directory)
    elif role == "A2":
        critic_config(obj("critic.json"))
        python_entries((directory / "critic.py").read_text(), ("evaluate", "check_effect"))
    elif role == "A3":
        for name in text_list(obj("submit.json").get("candidates"), "candidates"):
            python_entries((directory / name / "tool.py").read_text(), ("run",))
            if not isinstance(read_json(directory / name / "card.json"), dict):
                raise ValueError("card.json must contain an object")
    elif role == "A4":
        folders = [p for p in directory.iterdir() if p.is_dir()]
        if not folders:
            raise ValueError("no program folders")
        for folder in folders:
            python_entries((folder / "policy.py").read_text(), ("run_task",))
    elif role == "A5":
        return pool_proposal(obj("pool_update.json"))[1]
    return []

class RemoteCallError(ValueError):
    def __init__(self, response):
        self.response = response
        label, separator, _ = response.get("error", "").partition(":")
        self.remote_type = label if separator else ("ResourceLimit" if response["status"] == "resource_limit" else "RuntimeError")
        super().__init__(response.get("error", response["status"]))


class SelfTestStopped(BaseException):
    pass


def run_a2_tests(directory, *, bind_preview=(), fixtures=None, out=None, timeout_seconds=None):
    """Optional function tests. Explicit outputs/events only; never a simulator."""
    from datetime import datetime
    from uuid import uuid4
    import signal
    import traceback
    from test_report import TestReport, capture_output
    from public_codec import encode

    workspace = INPUTS.parent.resolve()
    directory = Path(directory).resolve()
    out = Path(out) if out else workspace / "outputs/self_test" / (
        datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid4().hex[:8])
    out = out.resolve()
    fixtures = Path(fixtures).resolve() if fixtures else None
    if not out.resolve().is_relative_to(workspace / "outputs/self_test"):
        raise ValueError("self-test results must be under outputs/self_test/<run_id>")
    if timeout_seconds is not None and timeout_seconds <= 0:
        raise ValueError("timeout-seconds must be positive")
    report = TestReport(out, dict(format=True, bind_preview=list(bind_preview), fixtures=str(fixtures) if fixtures else None))
    old_handlers = {}
    def stop(signum, frame):
        raise SelfTestStopped("timeout" if signum == signal.SIGALRM else "interrupted")
    for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGALRM):
        old_handlers[signum] = signal.signal(signum, stop)
    if timeout_seconds is not None:
        signal.setitimer(signal.ITIMER_REAL, timeout_seconds)
    details = Path(out) / "function_output.log"
    report.log_file = str(details)
    state = "complete"
    try:
        with details.open("w") as log, capture_output(log):
            warnings = check("A2", directory)
            report.add(dict(kind="format", status="completed", warnings=warnings))
            selected = [{"case_ref": name} for name in bind_preview]
            if fixtures:
                with Path(fixtures).open() as stream:
                    for number, line in enumerate(stream, 1):
                        if not line.strip():
                            continue
                        fixture = json.loads(line)
                        if not isinstance(fixture, dict) or not isinstance(fixture.get("case_ref"), str):
                            raise ValueError("fixture line " + str(number) + " requires case_ref")
                        selected.append(dict(fixture, fixture_line=number))
            report.planned = 1 + (3 * len(selected) if selected else 2)
            report.save()

            imported = isolated_call("import", (directory / "critic.py").read_text(), {"inputs": {}}, out)
            if imported["status"] != "ok":
                raise RemoteCallError(imported)
            if not selected:
                report.add(dict(kind="evaluate", status="not_run", message="no indexed cases or explicit output samples"))
                report.add(dict(kind="effect", status="not_run", message="no explicit event samples"))
            for fixture in selected:
                name = fixture["case_ref"]
                print("case", name, "binding", flush=True)
                report.active = dict(case_ref=name, kind="binding", log_start=log.tell())
                report.save()
                try:
                    case, api, diag = load_a2_case(name, Path(directory) / "critic.json")
                    report.add(dict(kind="binding", case_ref=name, status="completed",
                                    diagnostics=diag, unavailable=diag["unavailable"]))
                except (Exception, SystemExit) as exc:
                    report.add(dict(kind="binding", case_ref=name, status="error",
                        error_type=getattr(exc, "remote_type", type(exc).__name__), message=str(exc), traceback=traceback.format_exc()))
                    for kind in ("evaluate", "effect"):
                        report.add(dict(kind=kind, case_ref=name, status="not_run", message="case binding failed"))
                    continue
                for kind, field in (("evaluate", "output"), ("effect", "event")):
                    print("case", name, kind, "fixture", fixture.get("fixture_line"), flush=True)
                    report.active = dict(case_ref=name, kind=kind, fixture_line=fixture.get("fixture_line"),
                                         log_start=log.tell())
                    report.save()
                    if field not in fixture:
                        report.add(dict(kind=kind, case_ref=name, status="not_run",
                                        message="no explicit " + field + " sample"))
                        continue
                    result = None
                    try:
                        if kind == "evaluate":
                            response = isolated_call("critic", (directory / "critic.py").read_text(),
                                dict(inputs=public_case(vars(case)), output=fixture[field], references=diag["references"],
                                     parameters=diag["config"]["parameters"]), out, assets=diag["assets"])
                            result = response.get("assessment")
                            if response["status"] != "ok":
                                raise RemoteCallError(response)
                            json.dumps(result, allow_nan=False)
                            if assessment({"status": "ok", "assessment": result}) is None:
                                raise ValueError("invalid finite score returned by evaluate")
                            record = dict(kind=kind, case_ref=name, status="completed", assessment=result,
                                          score=result["score"])
                            if type(result.get("ready")) is bool:
                                record["ready"] = result["ready"]
                        else:
                            event = restore_public(fixture[field])
                            spec = next((s for s in diag["config"]["effect_checkers"]
                                         if s["checker_id"] == event["checker_id"]), None)
                            if spec is None:
                                raise ValueError("event checker_id is not declared in critic.json")
                            missing = {key: diag["unavailable"][key] for key in spec["reference_ids"]
                                       if key in diag["unavailable"]}
                            if missing:
                                result = dict(status="unknown", measurements={}, reason="missing same-checkpoint reference")
                            else:
                                effect_refs = {key: ref for key, ref in diag["references"].items()
                                               if key in spec["reference_ids"]}
                                response = isolated_call("effect", (directory / "critic.py").read_text(),
                                    dict(inputs=fixture[field], references=effect_refs, parameters=diag["config"]["parameters"]),
                                    out, assets=diag["assets"])
                                result = response.get("assessment")
                                if response["status"] != "ok":
                                    raise RemoteCallError(response)
                            json.dumps(result, allow_nan=False)
                            if not valid_verdict(result):
                                raise ValueError("invalid effect verdict")
                            record = dict(kind=kind, case_ref=name, status="completed", assessment=result,
                                          verdict=result["status"], unavailable=missing,
                                          interpretation="explicit function sample; no physical effect validation")
                        record["call_detail"] = response.get("detail_path") if "response" in locals() else None
                        report.add(record)
                    except (Exception, SystemExit) as exc:
                        try:
                            raw = encode(result)
                        except TypeError:
                            raw = {"unsupported_type": type(result).__name__}
                        report.add(dict(kind=kind, case_ref=name, status="error", error_type=getattr(exc, "remote_type", type(exc).__name__),
                                        message=str(exc), traceback=traceback.format_exc(), raw_result=raw,
                                        call_response=getattr(exc,"response",None)))
    except SelfTestStopped as exc:
        state = str(exc)
        report.add(dict(kind=(report.active or {}).get("kind", "run"),
                        case_ref=(report.active or {}).get("case_ref"), status=state, message=state))
    except (Exception, SystemExit) as exc:
        state = "incomplete"
        report.add(dict(kind="setup", status="error", error_type=getattr(exc, "remote_type", type(exc).__name__),
                        message=str(exc), traceback=traceback.format_exc()))
    finally:
        if timeout_seconds is not None:
            signal.setitimer(signal.ITIMER_REAL, 0)
        for signum, handler in old_handlers.items():
            signal.signal(signum, handler)
        summary = report.finish(state)
    summary["function_output_log"] = str(details)
    summary["log_scope"] = "stdout/stderr captured by this local test only"
    print(json.dumps(summary, ensure_ascii=False))
    return 1 if state != "complete" or summary["counts"].get("error") else 0


def isolated_call(mode, source, request, out, *, helpers=None, assets=None, seconds=300):
    """Formal call_core in a fresh process, scratch, RNG and read allowlist."""
    import os
    import signal
    import subprocess
    from uuid import uuid4
    from public_codec import encode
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
    (root / "input/submitted.py").write_text(source)
    files = {name: (INPUTS / name).read_bytes() for name in
             ("ours_public_api.py", "ours_critic_api.py", "critic_math.py", "public_codec.py", "tool_runtime.py")}
    files.update(helpers or {})
    files.update({name:Path(path).read_bytes() for name,path in (assets or {}).items()})
    for name,data in files.items():
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("invalid self-test dependency path")
        file = root / "input" / relative
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data.encode() if isinstance(data,str) else data)
    env = dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    with (root / "stdout.log").open("wb") as stdout, (root / "stderr.log").open("wb") as stderr:
        child = subprocess.Popen([sys.executable, "-B", str(INPUTS / "self_test_worker.py"), str(root)],
                                 stdout=stdout, stderr=stderr, start_new_session=True, env=env)
        try:
            child.wait(timeout=seconds)
        except subprocess.TimeoutExpired:
            return dict(status="resource_limit", error="self-test call timed out", detail=str(root))
        finally:
            # A child cannot retain subprocesses after a completed/error/timeout call.
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
            child.wait(timeout=5)
    result = root / "scratch/result.json"
    if not result.exists():
        return dict(status="resource_limit" if (root/"scratch/ready.json").exists() else "infrastructure_error",
                    error="self-test worker exited without result", detail=str(root))
    value = read_json(result)
    value["detail_path"] = str(root)
    return value


def run_batch(role, directory, *, cases=("all",), fixtures=None, out=None, timeout_seconds=None):
    from datetime import datetime
    from uuid import uuid4
    from test_report import TestReport
    from public_codec import encode
    import signal
    import traceback
    directory = Path(directory).resolve()
    if role == "A12":
        check("A1", directory)
        if read_json(directory / "target.json").get("defer"):
            print(json.dumps(dict(format_ok=True, deferred=True)))
            return 0
        bundle = read_json(INPUTS / "prepared_bundle.json")
        import hashlib
        target = read_json(directory / "target.json")
        if {k:v for k,v in target.items() if k not in ("target_id","primary_Q","Q")} != {k:v for k,v in bundle["target"].items() if k not in ("target_id","primary_Q","Q")}:
            raise ValueError("target differs from prepared bundle")
        if hashlib.sha256((directory / "prepare_inputs.py").read_text().encode()).hexdigest() != bundle["prepare_sha256"]:
            raise ValueError("preparer differs from prepared bundle")
        selected = [r["case_ref"] for r in bundle["preview"]] if list(cases) == ["all"] else list(cases)
        # The binding and fixture runner uses the same normalize/reference core.
        return run_a2_tests(directory, bind_preview=selected, fixtures=fixtures, out=out, timeout_seconds=timeout_seconds)
    if role != "A3":
        raise ValueError("batch tests are available for A12/A3")
    check("A3", directory)
    out = Path(out).resolve() if out else INPUTS.parent / "outputs/self_test" / (datetime.now().strftime("%Y%m%d_%H%M%S")+"_"+uuid4().hex[:8])
    if not out.is_relative_to(INPUTS.parent / "outputs/self_test"):
        raise ValueError("self-test results must be under outputs/self_test")
    report = TestReport(out, dict(role=role, cases=list(cases)))
    packet = read_json(INPUTS / "stage_context.json")
    config = read_json(INPUTS / packet["critic_file"])
    critic = (INPUTS / packet["critic_code_ref"]["file"]).read_text()
    entries = packet["cases"]
    if list(cases) != ["all"]:
        entries = [r for r in entries if r["case_ref"] in cases]
        if set(cases) != {r["case_ref"] for r in entries}:
            raise ValueError("unknown fixed case selection")
    helpers = {str(p.relative_to(INPUTS / "dependencies")):p.read_bytes()
               for p in (INPUTS / "dependencies").rglob("*.py")}
    catalog = read_json(INPUTS / packet["formal_tools_file"])
    from dependency_core import tool_dependencies, offline_bindings
    native = {v:entry["name"] for v,entry in catalog.items() if entry.get("locked")}
    previous = packet.get("previous_tools", {})
    aliases = {entry["selection_name"]:v for v,entry in catalog.items() if "selection_name" in entry}
    aliases.update({alias:entry["version"] for alias,entry in previous.items()})
    implementations = {v:entry["implementation"] for v,entry in catalog.items() if not entry.get("locked")}
    implementations.update({entry["version"]:entry for entry in previous.values()})
    available = dict(catalog, **{v:{} for v in implementations})
    summaries = []
    old_handlers = {}
    def stop(signum, frame):
        raise SelfTestStopped("timeout" if signum == signal.SIGALRM else "interrupted")
    for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGALRM):
        old_handlers[signum] = signal.signal(signum, stop)
    if timeout_seconds:
        signal.setitimer(signal.ITIMER_REAL, timeout_seconds)
    state = "complete"
    try:
        for name in read_json(directory / "submit.json")["candidates"]:
            source, dependencies = tool_dependencies((directory / name / "tool.py").read_text(), available, aliases)
            selected_helpers = {}
            def visit(v):
                if v in native:
                    return
                filename = "tool_" + v + ".py"
                if filename in selected_helpers:
                    return
                selected_helpers[filename] = helpers[filename]
                for dep in implementations[v]["public_dependencies"]:
                    visit(dep)
            for v in dependencies:
                visit(v)
            scores, ready, errors = [], 0, 0
            for entry in entries:
                report.active = dict(candidate=name, case_ref=entry["case_ref"], kind="candidate")
                report.save()
                try:
                    case, api = load_case(entry["file"], config["parameters"])
                    record = read_json(INPUTS / entry["file"])
                    context = case.context
                    request = dict(inputs=case.inputs, **offline_bindings(dependencies, context, native,
                        lambda v:implementations[v]["public_dependencies"], FROZEN_READS))
                    raw = isolated_call("tool", source, request, out, helpers=selected_helpers)
                    if raw["status"] != "ok":
                        raise RemoteCallError(raw)
                    refs = read_json(INPUTS / record["references_ref"]["file"])
                    result = isolated_call("critic", critic, dict(inputs=vars(case), output=raw["output"],
                        references=refs, parameters=config["parameters"]), out,
                        assets={str(p.relative_to(INPUTS / "dependencies")):p for p in (INPUTS / "dependencies").rglob("*") if p.is_file()})
                    value = assessment(result)
                    if value is None:
                        if result["status"] != "ok":
                            raise RemoteCallError(result)
                        raise ValueError("invalid finite score")
                    scores.append(value["score"])
                    ready += value.get("ready") is True
                    report.add(dict(kind="evaluate", case_ref=entry["case_ref"], candidate=name, status="completed",
                                    score=value["score"], ready=value.get("ready",False), assessment=value, output=raw["output"]))
                except (Exception, SystemExit) as exc:
                    errors += 1
                    report.add(dict(kind="evaluate", case_ref=entry["case_ref"], candidate=name, status="error",
                                    error_type=getattr(exc, "remote_type", type(exc).__name__), message=str(exc), traceback=traceback.format_exc(),
                                    call_response=getattr(exc,"response",None)))
            summaries.append(dict(candidate=name, score=sum(scores)/len(entries) if entries else None,
                                  valid_cases=len(scores), case_count=len(entries), ready=ready, errors=errors))
    except SelfTestStopped as exc:
        state = str(exc)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        for signum,handler in old_handlers.items():
            signal.signal(signum, handler)
        summary = report.finish(state)
    (out / "candidates.json").write_text(json.dumps(encode(summaries), allow_nan=False))
    print(json.dumps(dict(summary, candidates=summaries)))
    return int(state != "complete" or summary["counts"].get("error",0) > 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=["A1", "A2", "A12", "A3", "A4", "A5"])
    parser.add_argument("directory", type=Path)
    parser.add_argument("--cases", nargs="+", default=None)
    parser.add_argument("--bind-preview", nargs="+", default=[])
    parser.add_argument("--fixtures", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--timeout-seconds", type=float)
    args = parser.parse_args()
    if args.role in ("A12", "A3") and (args.cases is not None or args.role == "A12"):
        raise SystemExit(run_batch(args.role, args.directory, cases=args.cases or args.bind_preview or ["all"], fixtures=args.fixtures,
                                   out=args.out, timeout_seconds=args.timeout_seconds))
    if args.bind_preview or args.fixtures or args.out or args.timeout_seconds is not None:
        if args.role != "A2":
            parser.error("preview/fixture tests are available for A2 only")
        raise SystemExit(run_a2_tests(args.directory, bind_preview=args.bind_preview,
            fixtures=args.fixtures, out=args.out, timeout_seconds=args.timeout_seconds))
    print(json.dumps(dict(format_ok=True, warnings=check(args.role, args.directory))))
