"""The public program interface. A simulator trial owns its invocation identities."""

from contextlib import contextmanager
import importlib


def same_value(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same_value(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(same_value(x, y) for x, y in zip(a, b))
    import numpy as np

    if np.array_equal(a, b):
        return True
    left, right = np.asarray(a), np.asarray(b)
    if left.dtype.kind in "fc" and right.dtype.kind in "fc":
        return np.array_equal(left, right, equal_nan=True)
    return False


def consumer_input(values):
    return values[0] if len(values) == 1 else list(values)


def dispatch(operation, site, public, context, value, registry, nested=None):
    """Run in a separate public interpreter on native trials, or in the smoke jail."""
    if operation == "tool":
        expected = importlib.import_module("prepare_" + site["version"]).prepare_inputs(context)
        if not same_value(expected, value):
            raise ValueError("inputs differ from the frozen prepare_inputs result")

        def load(version):
            deps = registry["tools"][version]["dependencies"]
            for dep in deps:
                if dep not in registry["api"]:
                    load(dep)
            module = importlib.import_module("tool_" + version)
            for dep in deps:
                if dep in registry["api"]:
                    name = registry["api"][dep]
                    setattr(module, name, getattr(public, name))
            if nested is not None and version != site["version"] and not hasattr(module, "_sealed_entry"):
                fn = module._sealed_entry = module.run

                def run(inputs):
                    ref = nested("enter", version, inputs)
                    try:
                        result = fn(inputs)
                    except Exception as exc:
                        nested("raise", ref, str(exc))
                        raise
                    nested("return", ref, result)
                    return result

                module.run = run
            return module

        root = load(site["version"])
        return getattr(root, "_sealed_entry", root.run)(value)
    module, name = site["consumer_module"], site["consumer_name"]
    return getattr(importlib.import_module(module), name)(public, value, context)


class Runtime:
    def __init__(self, registry, invoke):
        self._sites = registry["sites"]
        self._invoke = invoke

    def latest_observation(self):
        return self._invoke("observation", None, None, {})

    def prepare_inputs(self, tool_version_id, public_context):
        if not isinstance(tool_version_id, str):
            raise ValueError("invalid tool binding")
        for site in self._sites:
            if tool_version_id in (site.get("binding_id"), site["version"]):
                return importlib.import_module("prepare_" + site["version"]).prepare_inputs(public_context)
        raise ValueError("unbound tool")

    @contextmanager
    def effect_scope(self, scope_key, public_context):
        scope = self._invoke("scope", None, scope_key, public_context)
        try:
            yield scope
        finally:
            self._invoke("close", scope, scope_key, {})

    def call_tool(self, tool_version_id, inputs, call_site, scope):
        site = next((s for s in self._sites if s["call_site"] == call_site), None)
        if not isinstance(tool_version_id, str) or site is None or tool_version_id not in (site.get("binding_id"), site["version"]):
            raise ValueError("tool and call site do not share a binding")
        return self._invoke("tool", scope, call_site, dict(version=site["version"], inputs=inputs))

    def consume(self, consumer_binding, output, public_context, uses, scope):
        return self._invoke("consumer", scope, consumer_binding, dict(uses=uses, output=output, context=public_context))


def smoke(registry, public, fixture):
    sites = {s["call_site"]: s for s in registry["sites"]}
    scopes, calls, coverage = {}, {}, []

    def invoke(op, scope, key, payload):
        if op == "observation":
            return fixture.get("public_context", public.obs)
        if op == "scope":
            scope = len(scopes) + 1
            scopes[scope] = (key, payload)
            return scope
        scope_key, ctx = scopes[scope]
        if op == "close":
            scopes[scope] = None
        elif op == "tool":
            site = sites[key]
            if (site["scope_key"], site["version"]) != (scope_key, payload["version"]):
                raise ValueError("invalid tool binding")
            value = dispatch("tool", site, public, ctx, payload["inputs"], registry)
            ref = str(len(calls) + 1)
            calls[ref] = (scope, site, value)
            return value, ref
        elif op == "consumer":
            rows = [calls[i] for i in payload["uses"]]
            if (
                not rows
                or len(set(payload["uses"])) != len(rows)
                or any(s != scope or site["consumer"] != key for s, site, _ in rows)
            ):
                raise ValueError("invalid consumer binding")
            if not same_value(ctx, payload["context"]) or not same_value(
                consumer_input([v for _, _, v in rows]), payload["output"]
            ):
                raise ValueError("consumer context or output mismatch")
            site = rows[0][1]
            fn = getattr(importlib.import_module(site["consumer_module"]), site["consumer_name"])
            result = smoke_consumer(fn, public, payload["output"], ctx)
            coverage.extend([site["call_site"], key] for _, site, _ in rows)
            return result
        else:
            raise ValueError("unknown operation")

    import policy

    policy.run_task(public, Runtime(registry, invoke))
    return coverage


def smoke_consumer(fn, public, value, context):
    """Count a fixture only when the executed consumer path actually reads its output argument."""
    import dis
    import sys

    code = fn.__code__
    if code.co_argcount < 3:
        raise ValueError("consumer requires (public, output, public_context)")
    argument = code.co_varnames[1]
    instructions = list(dis.get_instructions(fn))
    reads = {
        i.offset
        for i, following in zip(instructions, instructions[1:])
        if i.opname in {"LOAD_FAST", "LOAD_DEREF", "LOAD_CLOSURE"}
        and i.argval == argument
        and following.opname != "POP_TOP"
    }
    observed = False

    def trace(frame, event, arg):
        nonlocal observed
        if frame.f_code is not code:
            return None
        frame.f_trace_opcodes = True
        if event == "opcode" and frame.f_lasti in reads:
            observed = True
        return trace

    previous = sys.gettrace()
    sys.settrace(trace)
    try:
        result = fn(public, value, context)
    finally:
        sys.settrace(previous)
    if not observed:
        raise ValueError("fixture discarded the tool output")
    return result
