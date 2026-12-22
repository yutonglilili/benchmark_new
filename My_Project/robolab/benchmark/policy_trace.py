"""Child-side telemetry and acquired code, used only inside PolicyProcess."""

import sys
import types
import itertools


class Trace:
    def __init__(self, workspace, imports):
        self.roots = tuple(str(x) + "/" for x in (imports, workspace) if x)
        self.pending = {}
        self.previous = {}
        self.counter = itertools.count(1)
        self.stack = []

    def trace(self, frame, event, arg):
        filename = frame.f_code.co_filename
        if not (filename.startswith("<program-") or filename.startswith(self.roots)):
            return None
        if event == "line":
            row = self.pending.setdefault(filename, dict(lines=set(), edges=set()))
            line = frame.f_lineno
            row["lines"].add(line)
            old = self.previous.get(id(frame))
            if old is not None and old + 1 != line:
                row["edges"].add((old, line))
            self.previous[id(frame)] = line
        elif event == "return":
            self.previous.pop(id(frame), None)
        return self.trace

    def drain(self):
        out = {p: {k: sorted(v) for k, v in row.items()} for p, row in self.pending.items()}
        self.pending.clear()
        return out

    def message(self):
        frame = sys._getframe(1)
        while frame and not frame.f_code.co_filename.startswith(("<program-", *self.roots)):
            frame = frame.f_back
        return dict(
            number=next(self.counter),
            parent=self.stack[-1] if self.stack else None,
            location=[frame.f_code.co_filename, frame.f_lineno] if frame else None,
            hits=self.drain(),
        )


def bridge(data, namespace, trace, send):
    # New process and module table per episode. No host import of tool code.
    import importlib.abc
    import importlib.util

    modules = data["modules"]
    registry = data["registry"]

    class Loader(importlib.abc.MetaPathFinder, importlib.abc.Loader):
        def find_spec(self, fullname, path, target=None):
            if fullname in modules:
                return importlib.util.spec_from_loader(fullname, self)

        def exec_module(self, module):
            exec(
                compile(modules[module.__name__], "<skill-" + module.__name__ + ">", "exec"), module.__dict__
            )

    sys.meta_path.insert(0, Loader())
    import runtime_public

    public = types.SimpleNamespace(**{name: namespace[name] for name in registry["api"].values()})
    context = {}
    count = itertools.count(1)

    def capture(name, value, args=(), kwargs=None):
        kwargs = kwargs or {}
        context.clear()
        context.update(
            capture_id="capture_" + str(next(count)),
            operation=name,
            observation=value,
            args=args,
            kwargs=kwargs,
        )
        for field in ("target_entity", "input_camera"):
            if isinstance(value, dict) and field in value:
                context[field] = value[field]
            elif field in kwargs:
                context[field] = kwargs[field]
        if name == "get_env_observation":
            context["input_camera"] = kwargs.get("camera", args[0] if args else "head_camera")
        if name in ("get_object_pose", "get_sam3_mask", "sample_grasp_pose"):
            context["input_camera"] = "head_camera"
            label = kwargs.get("object_name", args[0] if args else None)
            if isinstance(label, str):
                context["target_entity"] = label

    def observe(name, fn):
        def wrapped(*args, **kwargs):
            value = fn(*args, **kwargs)
            capture(name, value, args, kwargs)
            return value

        return wrapped

    for name in registry["api"].values():
        setattr(public, name, observe(name, namespace[name]))

    def prepare():
        public.obs = {k: v for k, v in namespace["obs"].items() if k != "full_prompt"}
        capture("initial_observation", public.obs)
        for name in registry["api"].values():
            namespace[name] = getattr(public, name)

    def notify(event, ref, value):
        if event == "enter":
            msg = trace.message()
            trace.stack.append(msg["number"])
            send(dict(msg, kind="skill", event="invoked", name=ref))
            return msg["number"]
        send(
            dict(
                kind="skill",
                event="returned" if event == "return" else "raised",
                number=ref,
                parent=trace.stack[-2] if len(trace.stack) > 1 else None,
            )
        )
        trace.stack.pop()

    def invoke(action, scope, version, payload):
        if action == "tool":
            return runtime_public.dispatch(dict(version=version), public, payload["inputs"], registry, notify)
        if action == "observation":
            return dict(context)

    runtime = runtime_public.Runtime(registry, invoke)

    def call_skill(ref, inputs=None):
        if ref not in registry["required_tool_sites"]:
            raise KeyError(ref)
        token = notify("enter", ref, inputs)
        try:
            with runtime.effect() as scope:
                result = scope.call(ref, inputs)
        except BaseException:
            notify("raise", token, None)
            raise
        notify("return", token, result)
        return result

    prepare()
    call_skill.prepare = prepare
    return call_skill
