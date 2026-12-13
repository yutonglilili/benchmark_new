"""Single-call execution semantics shared by formal workers and batch self-tests."""
import json
import os
import importlib.util
import sys
import random
import traceback
import time
from pathlib import Path
import numpy as np
from public_codec import encode, restore_public
from tool_runtime import same_value


def run_call(request, neutral, scratch):
    neutral = Path(neutral)
    scratch = Path(scratch)
    importing = True
    started = time.monotonic()
    timing = {}
    try:
        (scratch / "ready.json").write_text(json.dumps({"ready": True, "cpu": min(os.sched_getaffinity(0))}))
        # Initialization and imports are reset too, before loading the tool.
        random.seed(0)
        np.random.seed(0)
        spec = importlib.util.spec_from_file_location("submitted", neutral / "submitted.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        timing["submitted_import_seconds"] = time.monotonic() - started
        executing = time.monotonic()
        importing = False
        inputs = restore_public(request["inputs"])
        from types import SimpleNamespace

        mode = request["mode"]
        if mode == "import":
            from validation import callable_signature
            for name, arguments in request.get("entries", {}).items():
                callable_signature(getattr(module, name), arguments)
            response = {"status": "ok"}
        elif mode == "prepare":
            value = module.prepare_inputs(inputs)
            response = {"status": "ok", "output": encode(value)}
        elif mode == "tool":
            from validation import callable_signature
            callable_signature(module.run, ("inputs",))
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
                    callbacks = {name: partial(replay, name) for name in names}
                    bound.public = SimpleNamespace(**callbacks)
                    for name, callback in callbacks.items():
                        setattr(bound, name, callback)
            value = module.run(inputs)
            response = {"status": "ok", "output": encode(value)}
        elif mode in ("critic", "effect", "classify"):
            from ours_critic_api import make_api, effect_event

            refs = restore_public(request["references"])

            api = make_api(refs, request["parameters"])
            if mode == "classify":
                from validation import classification, callable_signature
                callable_signature(module.classify_case, ("case", "api"))
                value = classification(module.classify_case(SimpleNamespace(**inputs), api))
            elif mode == "critic":
                from ours_critic_api import assessment
                value = module.evaluate(restore_public(request["output"]), SimpleNamespace(**inputs), api)
                if assessment(dict(status="ok", assessment=value)) is None:
                    raise ValueError("evaluate requires score-only finite score/measurements")
            else:
                value = module.check_effect(effect_event(inputs), api)
            response = {"status": "ok", "assessment": value}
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
            "traceback": traceback.format_exc(),
        }
    finally:
        timing["submitted_import_seconds" if importing else "function_seconds"] = time.monotonic() - (started if importing else executing)
    response["timing"] = dict(scope="child; durations exclude parent startup/wait", **timing)
    return response
