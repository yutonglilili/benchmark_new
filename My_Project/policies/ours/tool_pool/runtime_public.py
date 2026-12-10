"""Small program interface for tool calls and their physical effect intervals."""
from contextlib import contextmanager
import importlib
if __package__:
    from .ours_public_api import public_context
else:
    from ours_public_api import public_context


def require_declared(registry, version):
    if version not in registry["required_tool_sites"]:
        raise ValueError("program dependency declaration error: undeclared generated tool version: " + str(version))


def same_value(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same_value(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(same_value(x, y) for x, y in zip(a, b))
    import numpy as np
    return np.array_equal(a, b, equal_nan=True) if np.asarray(a).dtype.kind in "fc" else np.array_equal(a, b)


def dispatch(site, public, value, registry, nested=None, *, prepare_only=False):
    def load(version):
        entry = registry["tools"][version]
        for dep in entry["dependencies"]:
            if dep not in registry["api"]:
                load(dep)
        module = importlib.import_module(entry["module"])
        module.public = public
        for name in registry["api"].values():
            setattr(module, name, getattr(public, name))
        if nested is not None and version != site["version"] and not hasattr(module, "_sealed_entry"):
            fn = module.run
            module._sealed_entry = fn
            def run(inputs):
                ref = nested("enter", version, inputs)
                try:
                    from validation import validate_input, validate_output
                    validate_input(inputs, entry["contract"]["input_schema"])
                    output = fn(inputs)
                    validate_output(output, entry["contract"]["output_schema"])
                except BaseException as exc:
                    nested("raise", ref, str(exc))
                    raise
                nested("return", ref, output)
                return output
            module.run = run
        return module
    root = load(site["version"])
    if not prepare_only:
        from validation import validate_input, validate_output
        validate_input(value, registry["tools"][site["version"]]["contract"]["input_schema"])
        output = getattr(root, "_sealed_entry", root.run)(value)
        validate_output(output, registry["tools"][site["version"]]["contract"]["output_schema"])
        return output


class Scope:
    def __init__(self, runtime, context):
        self.runtime = runtime
        self.identifier = runtime.invoke("scope", None, None, context)
        self.context = public_context(context)

    def call(self, name, inputs=None, *, role="output"):
        version = self.runtime.registry["aliases"].get(name, name)
        require_declared(self.runtime.registry, version)
        delivery = self.runtime.registry["tools"][version]["contract"].get("input_delivery", "context_preparer")
        if delivery not in ("explicit", "context_preparer"):
            raise ValueError("invalid input_delivery contract")
        if inputs is None:
            if delivery == "explicit":
                raise ValueError("explicit-input tool requires scope.call(alias, inputs=...)")
            inputs = importlib.import_module("prepare_" + version).prepare_inputs(self.context)
        return self.runtime.invoke("tool", self.identifier, version,
                                   dict(version=version, inputs=inputs, subject_role=role))


class Runtime:
    def __init__(self, registry, invoke):
        self.registry, self.invoke = registry, invoke

    def latest_observation(self):
        return self.invoke("observation", None, None, {})

    @contextmanager
    def effect(self, context=None):
        scope = Scope(self, context if context is not None else self.latest_observation())
        try:
            yield scope
        except BaseException:
            self.invoke("close", scope.identifier, None, {"completed": False})
            raise
        else:
            self.invoke("close", scope.identifier, None, {"completed": True})
