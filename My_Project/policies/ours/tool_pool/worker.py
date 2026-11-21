"""One fresh public tool or private critic call inside the shared OS jail."""

import importlib.util
import json
import os
from pathlib import Path
import random
import resource
import sys
import traceback

from policies.ours.runtime import encode, restore_public
from policies.ours.tool_pool.runtime_public import same_value
from jsonschema import Draft202012Validator
from robolab.benchmark.landlock_exec import enter_task_tmp, _install_policy


def contract_check(value, schema):
    import numpy as np

    def plain(v):
        if isinstance(v, (tuple, list, np.ndarray)):
            return [plain(item) for item in v]
        if isinstance(v, dict):
            return {k: plain(item) for k, item in v.items()}
        return v.item() if isinstance(v, np.generic) else v

    def local_refs(v):
        if isinstance(v, dict):
            for k, item in v.items():
                if k in ("$ref", "$dynamicRef") and not item.startswith("#"):
                    raise ValueError("external schema reference")
                local_refs(item)
        elif isinstance(v, list):
            for item in v:
                local_refs(item)

    local_refs(schema)
    Draft202012Validator.check_schema(schema)
    normalized = plain(value)
    json.dumps(normalized, allow_nan=False)
    Draft202012Validator(schema).validate(normalized)


def main():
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
        importing = True
        try:
            Path("/tmp/ready.json").write_text('{"ready":true}')
            # Initialization and imports are reset too, before loading the tool.
            random.seed(0)
            np.random.seed(0)
            spec = importlib.util.spec_from_file_location("submitted", neutral / "submitted.py")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            importing = False
            inputs = restore_public(request["inputs"])
            from types import SimpleNamespace

            mode = request["mode"]
            if mode == "calibration":
                contract_check(restore_public(request["output"]), request["schema"])
            if mode == "fixture":
                contract_check(inputs, request["schema"])
                response = {"status": "ok"}
            elif mode == "prepare":
                value = module.prepare_inputs(inputs)
                contract_check(value, request["schema"])
                response = {"status": "ok", "output": encode(value)}
            elif mode == "tool":
                if "native_bindings" in request:
                    from functools import partial
                    from importlib import import_module
                    from ours_public_api import InputUnavailable

                    saved = restore_public(request.get("recorded_read"))

                    def replay(name, *args, **kwargs):
                        if (saved is None or saved["operation"] != name
                                or not same_value(list(args), saved["args"])
                                or not same_value(kwargs, saved["kwargs"])):
                            raise InputUnavailable("no matching public read at this capture: " + name)
                        from copy import deepcopy
                        return deepcopy(saved["observation"])

                    for module_name, names in request["native_bindings"].items():
                        bound = module if module_name == "submitted" else import_module(module_name)
                        for name in names:
                            setattr(bound, name, partial(replay, name))
                contract_check(inputs, request["contract"]["input_schema"])
                value = module.run(inputs)
                contract_check(value, request["contract"]["output_schema"])
                response = {"status": "ok", "output": encode(value)}
            elif mode in ("critic", "calibration", "effect"):
                from ours_critic_api import ReferenceUnavailable

                refs = restore_public(request["references"])

                def resolve(key):
                    if key not in refs:
                        raise ReferenceUnavailable(key)
                    return SimpleNamespace(**refs[key])

                def evaluate_ik(key, pose, arm, include_lift):
                    ref = resolve(key)
                    if not ref.available or ref.semantic != "historical_ik_state":
                        return dict(status="UNAVAILABLE", reason="missing historical robot binding")
                    from historical_ik import evaluate_ik as solve

                    return solve(ref.value, pose, arm, include_lift)

                api = SimpleNamespace(resolve=resolve, evaluate_ik=evaluate_ik, parameters=request["parameters"])
                if mode in ("critic", "calibration"):
                    value = module.evaluate(restore_public(request["output"]), SimpleNamespace(**inputs), api)
                else:
                    inputs["subjects"] = [SimpleNamespace(**v) for v in inputs["subjects"]]
                    inputs["checkpoint"] = SimpleNamespace(**inputs["checkpoint"])
                    value = module.check_effect(SimpleNamespace(**inputs), api)
                response = {"status": "ok", "assessment": value}
            elif mode == "smoke":
                response = {"status": "ok", "assessment": module.run(inputs)}
            else:
                raise ValueError("invalid offline mode")
        except BaseException as exc:
            response = {
                "status": (
                    "import_error"
                    if importing
                    else "input_unavailable"
                    if type(exc).__name__ == "InputUnavailable" and type(exc).__module__ == "ours_public_api"
                    else "reference_error"
                    if type(exc).__name__ == "ReferenceUnavailable"
                    else "error"
                ),
                "error": type(exc).__name__ + ": " + str(exc),
                "traceback": traceback.format_exc(limit=5),
            }
    try:
        data = json.dumps(response, allow_nan=False)
    except (TypeError, ValueError, OverflowError) as exc:
        # A critic returning NaN or a non-JSON value is an implementation
        # error, not a mysterious worker loss eligible for a quality score.
        data = json.dumps({"status": "error", "error": "invalid serialized result: " + str(exc)})
    pending = response_path.with_suffix(".pending")
    pending.write_text(data)
    pending.replace(response_path)


if __name__ == "__main__":
    main()
