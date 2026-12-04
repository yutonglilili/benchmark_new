"""Optional local checks over exactly the published stage files; no simulator.

Run: python inputs/self_test.py A12 outputs/submission --problem-id p01 --cases all
Import load_case, load_module and bind_recorded_reads for numerical checks.
Passing these structural checks does not prove algorithm or effect quality.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from ours_delivery import critic_config, normalize_critic, pool_proposal, python_entries, text_list, candidate_names, problem_manifest, tool_requirements, MAX_PROGRAMS
from ours_critic_api import make_api, effect_event, public_case, assessment, valid_verdict
from ours_public_api import InputUnavailable, FROZEN_READS
from public_codec import restore_public
from dependency_core import DependencyError

INPUTS = Path(__file__).resolve().parent
sys.path.insert(0, str(INPUTS / "dependencies"))


def read_json(path):
    return json.loads(Path(path).read_text())


def read_reference(ref):
    import hashlib
    data = (INPUTS/ref["file"]).read_bytes()
    if ref.get("sha256") and hashlib.sha256(data).hexdigest() != ref["sha256"]:
        raise DependencyError("published reference integrity failure: "+ref["file"])
    return json.loads(data)


def load_case(path, parameters=None):
    record = read_json(INPUTS / path)
    case = dict(record, inputs=restore_public(read_reference(record["inputs_ref"])),
                context=restore_public(read_reference(record["context_ref"])))
    refs = restore_public(read_reference(record["references_ref"])) if "references_ref" in record else {}
    return SimpleNamespace(**public_case(case)), make_api(refs, parameters or {})


def load_prepared_case(problem_id, case_ref, critic_json=None):
    """Bind an A12 critic to its own frozen problem preview without an epoch."""
    if problem_id not in ("p01", "p02", "p03"):
        raise ValueError("problem_id must select p01..p03")
    from ours_storage import load_json
    from published_references import PublishedEvidence, resolve_published

    try:
        packet = read_json(INPUTS / "stage_context.json")
        if not isinstance(packet,dict):raise TypeError("stage context must be an object")
        prepared=read_json(INPUTS / "prepared" / problem_id / "bundle.json")
        if not isinstance(prepared,dict):raise TypeError("prepared bundle must be an object")
        packet = dict(packet, **{k:v for k,v in prepared.items() if k in ("preview", "input_schemas")})
        entries = [row for row in packet.get("preview", []) if row["case_ref"] == case_ref]
        profiles = read_json(INPUTS / packet["reference_profiles_file"])
        if not isinstance(profiles,dict):raise TypeError("reference profiles must be an object")
        if any(not isinstance(p,dict) or not {"semantic","frame","unit"}<=p.keys() for p in profiles.values()):
            raise TypeError("invalid fixed reference profile")
        primary_q, scene_binding = prepared["target"]["primary_Q"], packet.get("scene_entity_binding")
    except (OSError,ValueError,KeyError,TypeError) as exc:
        raise DependencyError("fixed stage/prepared/reference materials could not be loaded") from exc
    if len(entries) != 1:
        raise ValueError("preview case_ref must identify exactly one indexed case: " + case_ref)
    entry = entries[0]
    try:
        record = read_json(INPUTS / entry["file"])
        if not isinstance(record,dict):raise TypeError("preview case must be an object")
        case, _ = load_case(entry["file"])
        facts = read_json(INPUTS / record["snapshot_file"]) if record.get("snapshot_file") else None
        if record.get("snapshot_file") and not isinstance(facts,dict):raise TypeError("snapshot must be an object")
        capture_id = record["capture_id"]
        execution_id = record["execution_id"]
        if facts is not None and (facts["execution_id"] != execution_id or facts["call_id"] != capture_id):
            raise DependencyError("preview snapshot execution/capture identity mismatch")
    except (OSError,ValueError,KeyError,TypeError) as exc:
        raise DependencyError("fixed preview materials could not be loaded") from exc
    critic_path = Path(critic_json or ("outputs/submission/problems/" + problem_id + "/critic.json"))
    if not critic_path.is_absolute():
        critic_path = INPUTS.parent / critic_path
    # These declarations are Agent drafts, not trusted packet data.
    config = normalize_critic(load_json(critic_path), profiles, primary_q, scene_binding)
    try:
        evidence = PublishedEvidence(facts, INPUTS)
        references = {spec["id"]: resolve_published(spec, case.context, evidence, capture_id, packet)
                      for spec in config["references"]}
    except (OSError,ValueError,KeyError) as exc:
        raise DependencyError("fixed snapshot/reference integrity failure") from exc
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
    if role == "A12":
        target = obj("target.json")
        if not isinstance(target.get("objective"), str) or not target["objective"].strip() or target.get("defer"):
            raise ValueError("A12 requires an evaluable objective")
        operations = text_list(target.get("context_operations"), "context_operations")
        if not operations or any(not op.strip() for op in operations):
            raise ValueError("context_operations must list nonempty recorded operation names")
        python_entries((directory / "prepare_inputs.py").read_text(), ("prepare_inputs",))
        critic_config(obj("critic.json"))
        python_entries((directory / "critic.py").read_text(), ("evaluate", "check_effect"))
    elif role == "A3":
        for name in candidate_names(obj("submit.json").get("candidates")):
            python_entries((directory / name / "tool.py").read_text(), ("run",))
            if not isinstance(read_json(directory / name / "card.json"), dict):
                raise ValueError("card.json must contain an object")
    elif role == "A4":
        folders = [p for p in directory.iterdir() if p.is_dir()]
        if not 1 <= len(folders) <= MAX_PROGRAMS:
            raise ValueError("A4 requires one to five program folders")
        packet = read_json(INPUTS / "stage_context.json")
        aliases = dict(packet.get("inherited_aliases", {}))
        for kind in ("formal_tools", "candidates"):
            if kind + "_file" in packet:
                for version, tool in read_json(INPUTS / packet[kind + "_file"]).items():
                    if not tool.get("locked"):
                        aliases[tool["selection_name"]] = version
        for folder in folders:
            python_entries((folder / "policy.py").read_text(), ("run_task",))
            tool_requirements(read_json(folder / "tool_requirements.json"), aliases)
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
    raise error


def declared_path(name):
    """Resolve only a published declaration; never discover arbitrary input files."""
    relative = Path(name)
    path = INPUTS / relative
    if (relative.is_absolute() or ".." in relative.parts or path.is_symlink()
            or not path.resolve().is_relative_to(INPUTS.resolve()) or not path.is_file()):
        raise DependencyError("invalid or missing declared input: " + str(name))
    return path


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


def run_critic_self_test(directory, *, problem_id, cases=("all",), fixtures=None, out=None, timeout_seconds=None):
    """Optional function tests. Explicit outputs/events only; never a simulator."""
    from datetime import datetime
    from uuid import uuid4
    import signal
    import traceback
    from test_report import TestReport, capture_output
    from public_codec import encode

    workspace = INPUTS.parent.resolve()
    submission = Path(directory).resolve()
    directory = submission / "problems" / problem_id
    out = Path(out) if out else workspace / "outputs/self_test" / (
        datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid4().hex[:8])
    out = out.resolve()
    fixtures = Path(fixtures).resolve() if fixtures else None
    if not out.resolve().is_relative_to(workspace / "outputs/self_test"):
        raise ValueError("self-test results must be under outputs/self_test/<run_id>")
    report = TestReport(out, dict(format=True, problem_id=problem_id, cases=list(cases), fixtures=str(fixtures) if fixtures else None))
    saved_signals = None
    def stop(signum, frame):
        raise SelfTestStopped("timeout" if signum == signal.SIGALRM else "interrupted")
    details = Path(out) / "function_output.log"
    report.log_file = str(details)
    state = "complete"
    try:
        saved_signals = install_stop_handlers(timeout_seconds,stop)
        report.active = dict(kind="setup")
        if problem_id not in ("p01", "p02", "p03"):
            raise ValueError("problem_id must select p01..p03")
        target = read_json(directory / "target.json")
        if target.get("defer"):
            raise ValueError("A12 requires a nonempty evaluable problem")
        try:
            bundle = read_json(INPUTS / ("prepared/"+problem_id+"/bundle.json"))
            frozen_problem = bundle["problem"]
            frozen = dict(bundle["target"])
            prepare_sha256 = bundle["prepare_sha256"]
            preview_refs = [r["case_ref"] for r in bundle["preview"]]
            frozen["context_operations"] = text_list(frozen.get("context_operations"),"context_operations")
        except (OSError,ValueError,KeyError,TypeError) as exc:
            raise DependencyError("fixed prepared bundle could not be loaded") from exc
        problems = problem_manifest(read_json(submission / "problems.json"))
        if next((p for p in problems if p["id"] == problem_id), None) != frozen_problem:
            raise ValueError("problem metadata differs from prepared bundle")
        target["context_operations"] = text_list(target.get("context_operations"),"context_operations")
        if {k:v for k,v in target.items() if k not in ("target_id","primary_Q","Q")} != {k:v for k,v in frozen.items() if k not in ("target_id","primary_Q","Q")}:
            raise ValueError("target differs from prepared bundle")
        import hashlib
        if hashlib.sha256((directory/"prepare_inputs.py").read_text().encode()).hexdigest() != prepare_sha256:
            raise ValueError("preparer differs from prepared bundle")
        bind_preview = preview_refs if list(cases or ["all"]) == ["all"] else list(cases)
        with details.open("w") as log, capture_output(log):
            report.active = dict(kind="format")
            warnings = check("A12", directory)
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
            checks = [dict(kind="binding",case_ref=f["case_ref"]) for f in selected]
            checks += [dict(kind=kind,case_ref=f["case_ref"]) for f in selected for kind in ("evaluate","effect")]
            if not selected:
                checks = [dict(kind="evaluate"),dict(kind="effect")]
            report.plan([dict(kind="import"),*checks])
            report.planned += 1  # format was already checked
            report.active = dict(kind="import")
            report.save()
            imported = isolated_call("import", (directory / "critic.py").read_text(), {"inputs": {}}, out)
            check_call(imported, role="A12", step="import")
            report.add(dict(kind="import",status="completed",call_detail=imported.get("detail_path")))
            if not selected:
                report.add(dict(kind="evaluate", status="not_run", message="no indexed cases or explicit output samples"))
                report.add(dict(kind="effect", status="not_run", message="no explicit event samples"))
            for fixture in selected:
                name = fixture["case_ref"]
                print("case", name, "binding", flush=True)
                report.active = dict(case_ref=name, kind="binding", fixture_line=fixture.get("fixture_line"),log_start=log.tell())
                report.save()
                try:
                    case, api, diag = load_prepared_case(problem_id, name, Path(directory) / "critic.json")
                    report.add(dict(kind="binding", case_ref=name, status="completed",
                                    diagnostics=diag, unavailable=diag["unavailable"]))
                except (DependencyError, OSError):
                    raise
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
                    result = response = None
                    try:
                        if kind == "evaluate":
                            response = isolated_call("critic", (directory / "critic.py").read_text(),
                                dict(inputs=public_case(vars(case)), output=fixture[field], references=diag["references"],
                                     parameters=diag["config"]["parameters"]), out, assets=diag["assets"])
                            result = response.get("assessment")
                            check_call(response, role="A12", step=kind)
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
                                check_call(response, role="A12", step=kind)
                            json.dumps(result, allow_nan=False)
                            if not valid_verdict(result):
                                raise ValueError("invalid effect verdict")
                            record = dict(kind=kind, case_ref=name, status="completed", assessment=result,
                                          verdict=result["status"], unavailable=missing,
                                          interpretation="explicit function sample; no physical effect validation")
                        record["call_detail"] = response.get("detail_path") if response else None
                        report.add(record)
                    except DependencyError:
                        raise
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
        report.add(dict(report.active or dict(kind="setup"), status="error",
                        error_type=getattr(exc, "remote_type", type(exc).__name__),
                        message=str(exc), traceback=traceback.format_exc(), call_response=getattr(exc,"response",None),
                        role=getattr(exc,"role","A12"), step=getattr(exc,"step",None)))
    finally:
        restore_stop_handlers(saved_signals)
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
    value["detail_path"] = str(root)
    value["parent_timing"] = timing
    return value


def run_batch(role, directory, *, cases=("all",), fixtures=None, out=None, timeout_seconds=None):
    from datetime import datetime
    from uuid import uuid4
    from test_report import TestReport
    from public_codec import encode
    from dependency_core import tool_dependencies, offline_bindings, dependency_closure, DependencyError
    from scoring_core import aggregate
    import hashlib
    import re
    import signal
    import traceback
    directory = Path(directory).resolve()
    out = Path(out).resolve() if out else INPUTS.parent / "outputs/self_test" / (datetime.now().strftime("%Y%m%d_%H%M%S")+"_"+uuid4().hex[:8])
    if not out.is_relative_to(INPUTS.parent / "outputs/self_test"):
        raise ValueError("self-test results must be under outputs/self_test")
    report = TestReport(out,dict(role=role,cases=list(cases)))
    summaries, candidate_rows, entries, names = [], {}, [], []
    saved_signals = None
    state = "incomplete"
    def stop(signum,frame):
        raise SelfTestStopped("timeout" if signum == signal.SIGALRM else "interrupted")
    def active(kind,**values):
        report.active = dict(kind=kind,**values)
        report.save()
    try:
        active("setup")
        if role != "A3":
            raise ValueError("batch role must be A3")
        saved_signals = install_stop_handlers(timeout_seconds,stop)
        packet = read_json(INPUTS/"stage_context.json")
        config = read_json(INPUTS/packet["critic_file"])
        critic = (INPUTS/packet["critic_code_ref"]["file"]).read_text()
        if hashlib.sha256(critic.encode()).hexdigest() != packet["critic_code_ref"]["sha256"]:
            raise DependencyError("fixed critic integrity failure")
        names = text_list(read_json(directory/"submit.json").get("candidates"),"candidates")
        names = candidate_names(names)
        all_entries = packet["cases"]
        entries = all_entries if list(cases)==["all"] else [r for r in all_entries if r["case_ref"] in cases]
        if list(cases)!=["all"] and set(cases)!={r["case_ref"] for r in entries}:
            raise ValueError("unknown fixed case selection")
        report.plan([dict(kind="import")] + [check for name in names for check in
            [dict(kind="candidate_load",candidate=name)] + [dict(kind="evaluate",candidate=name,case_ref=e["case_ref"]) for e in entries]])
        # One immutable graph/file index for the whole batch. Dependencies are
        # loader nodes, never extra selectable aliases or available roots.
        graph = read_json(INPUTS/packet["dependency_graph_file"])
        paths = {}
        catalog = read_json(INPUTS/packet["formal_tools_file"])
        previous = packet.get("previous_tools",{})
        native = {v:e["name"] for v,e in catalog.items() if e.get("locked")}
        aliases = {e["selection_name"]:v for v,e in catalog.items() if "selection_name" in e}
        aliases.update({alias:e["version"] for alias,e in previous.items()})
        available = dict(catalog,**{e["version"]:{} for e in previous.values()})
        def node(version):
            if version not in graph:
                raise DependencyError("missing frozen dependency node: "+version)
            return graph[version]
        closure = dependency_closure(set(catalog)|{e["version"] for e in previous.values()},native,node)
        for version,n in closure.items():
            paths.setdefault(n["code_file"], declared_path(n["code_file"]))
        for file in packet.get("reference_asset_files",{}).values():
            paths.setdefault(file, declared_path(file))
        assets = {name:paths[file] for name,file in packet.get("reference_asset_files",{}).items()}
        active("import")
        imported = isolated_call("import",critic,{"inputs":{}},out,assets=assets)
        if imported["status"] != "ok":
            error = DependencyError("fixed critic import failed: "+imported.get("error",str(imported)))
            error.response = imported
            raise error
        report.add(dict(kind="import",status="completed",call_detail=imported.get("detail_path")))
        for name in names:
            rows = candidate_rows[name] = []
            active("candidate_load",candidate=name)
            try:
                source = (directory/name/"tool.py").read_text()
                python_entries(source,("run",))
                if not isinstance(read_json(directory/name/"card.json"),dict):
                    raise ValueError("card.json must be an object")
                source,deps = tool_dependencies(source,available,aliases)
            except (ValueError,SyntaxError,FileNotFoundError) as exc:
                report.add(dict(kind="candidate_load",candidate=name,status="error",error_type=type(exc).__name__,
                                message=str(exc),traceback=traceback.format_exc()))
                for e in entries:
                    report.add(dict(kind="evaluate",candidate=name,case_ref=e["case_ref"],status="not_run",message="candidate could not load"))
                continue
            selected = dependency_closure(deps,native,node)
            helpers = {}
            for v,n in selected.items():
                data = paths[n["code_file"]].read_bytes()
                if hashlib.sha256(data).hexdigest()!=n["code_sha256"]:
                    raise DependencyError("frozen dependency checksum mismatch: "+v)
                helpers["tool_"+v+".py"] = data
            report.add(dict(kind="candidate_load",candidate=name,status="completed"))
            for entry in entries:
                response = result = None
                active("evaluate",step="binding",candidate=name,case_ref=entry["case_ref"])
                # Fixed input/binding failures abort the batch. They are not
                # evidence that a submitted candidate has a quality score.
                case,_ = load_case(entry["file"],config["parameters"])
                record = read_json(INPUTS/entry["file"])
                if any(record.get(k)!=entry[k] for k in ("case_id","seed") if k in entry):
                    raise DependencyError("fixed case index identity mismatch: "+entry["case_ref"])
                if (not record.get("execution_id") or not record.get("capture_id")
                        or record.get("source_context_ref",[record["execution_id"],record["capture_id"]]) != [record["execution_id"],record["capture_id"]]):
                    raise DependencyError("fixed case execution/capture binding mismatch")
                refs = read_reference(record["references_ref"])
                request = dict(inputs=case.inputs,**offline_bindings(deps,case.context,native,
                               lambda v:node(v)["public_dependencies"],FROZEN_READS))
                row = dict(seed=case.seed,case_id=case.case_id,case_ref=entry["case_ref"])
                try:
                    active("evaluate",step="tool",candidate=name,case_ref=entry["case_ref"])
                    response = isolated_call("tool",source,request,out,helpers=helpers)
                    check_call(response, role="tool", step="execute")
                    active("evaluate",step="critic",candidate=name,case_ref=entry["case_ref"])
                    result = isolated_call("critic",critic,dict(inputs=vars(case),output=response["output"],
                        references=refs,parameters=config["parameters"]),out,assets=assets)
                    value = assessment(result)
                    if value is None:
                        check_call(result, role="critic", step="evaluate")
                        error = ValueError("invalid finite score")
                        error.role, error.step = "critic", "evaluate"
                        raise error
                    row.update(score=value["score"],ready=value["ready"])
                    report.add(dict(kind="evaluate",candidate=name,status="completed",
                                    assessment=value,**row,output=response["output"],call_detail=result.get("detail_path")))
                except DependencyError:
                    raise
                except (Exception,SystemExit) as exc:
                    row["error"] = str(exc)
                    report.add(dict(kind="evaluate",candidate=name,case_ref=entry["case_ref"],status="error",
                        error_type=getattr(exc,"remote_type",type(exc).__name__),message=str(exc),traceback=traceback.format_exc(),
                        call_response=getattr(exc,"response",None), role=getattr(exc,"role",(report.active or {}).get("step")),
                        step=getattr(exc,"step",(report.active or {}).get("step"))))
                rows.append(row)
        state = "complete"
    except SelfTestStopped as exc:
        state = str(exc)
        report.add(dict(report.active or {},status=state,message=state))
    except (Exception,SystemExit) as exc:
        state = "incomplete"
        report.add(dict(report.active or dict(kind="setup"),status="error",error_type=type(exc).__name__,
                        message=str(exc),traceback=traceback.format_exc(),call_response=getattr(exc,"response",None)))
    finally:
        restore_stop_handlers(saved_signals)
        for name in names:
            rows = candidate_rows.get(name,[])
            valid = any("score" in r for r in rows)
            complete = state=="complete" and len(rows)==len(entries) and bool(entries)
            score_q = aggregate(rows) if complete and valid else None
            summaries.append(dict(candidate=name,score_q=score_q,score=score_q/1000000 if score_q is not None else None,
                valid=valid,complete=complete,formal_comparable=complete and len(entries)==len(packet["cases"]),
                case_refs=[e["case_ref"] for e in entries],valid_cases=sum("score" in r for r in rows),
                case_count=len(entries),executed_cases=len(rows),ready=sum(r.get("ready") is True for r in rows),
                errors=sum("error" in r for r in rows)))
        (out/"candidates.json").write_text(json.dumps(encode(summaries),allow_nan=False))
        summary = report.finish(state)
    print(json.dumps(dict(summary,candidates=summaries)))
    return int(state!="complete" or summary["counts"].get("error",0)>0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=["A12", "A3", "A4", "A5"])
    parser.add_argument("directory", type=Path)
    parser.add_argument("--cases", nargs="+", default=None)
    parser.add_argument("--fixtures", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--timeout-seconds", type=float)
    parser.add_argument("--problem-id", choices=["p01", "p02", "p03"])
    args = parser.parse_args()
    if args.role == "A12":
        if args.problem_id is None:
            parser.error("A12 requires --problem-id from problems.json")
        raise SystemExit(run_critic_self_test(args.directory, problem_id=args.problem_id,
            cases=args.cases or ["all"], fixtures=args.fixtures, out=args.out, timeout_seconds=args.timeout_seconds))
    if args.role == "A3" and args.cases is not None:
        raise SystemExit(run_batch(args.role, args.directory, cases=args.cases, fixtures=args.fixtures,
                                   out=args.out, timeout_seconds=args.timeout_seconds))
    if args.problem_id or args.fixtures or args.out or args.timeout_seconds is not None:
        parser.error("these options require an A12 or A3 batch self-test")
    print(json.dumps(dict(format_ok=True, warnings=check(args.role, args.directory))))
