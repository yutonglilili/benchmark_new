"""Trusted trial monitor. Neither private observations nor checker results enter the policy."""

from collections import Counter
from pathlib import Path
from .storage import publish
from .runtime_public import same_value, consumer_input


def public_value(value):
    if isinstance(value, dict):
        return {str(k): public_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [public_value(v) for v in value]
    from policies.ours.runtime import encode

    return encode(value)


def call_index(calls):
    fields = (
        "invocation_id",
        "version",
        "call_site",
        "scope",
        "call_no",
        "tool_call_no",
        "status",
        "final_rows",
        "parent_invocation",
    )
    return [{k: c[k] for k in fields if k in c} for c in calls]


def checkpoints(event, name):
    if name == "consumer_completed":
        return [event["checkpoint"]] if event["operations"] and event["completed"] else []
    return [op["capture_id"] for op in event["operations"] if name == "after_" + op["name"]]


class Monitor:
    def __init__(self, root, bundle, collect):
        self.root, self.registry, self.collect = Path(root), bundle["registry"], collect
        self.sites = {s["call_site"]: s for s in self.registry["sites"]}
        self.scopes, self.calls, self.counts = {}, {}, Counter()
        self.contexts, self.consumers = [], []
        self.consumer_count = 0
        self.worker = None
        self.active = []

    def save_context(self, name, value, args=(), kwargs=None):
        capture = "capture_" + str(len(self.contexts) + 1)
        context = dict(
            capture_id=capture,
            operation=name,
            observation=public_value(value),
            args=public_value(args),
            kwargs=public_value(kwargs or {}),
        )
        for k in ("target_entity", "input_camera", "input_frame"):
            if isinstance(value, dict) and k in value:
                context[k] = public_value(value[k])
            elif kwargs and k in kwargs:
                context[k] = public_value(kwargs[k])
        if name in ("get_object_pose", "get_sam3_mask"):
            label = (kwargs or {}).get("object_name", args[0] if args else None)
            if isinstance(label, str):
                context["target_entity"] = label
            context["input_camera"] = "head_camera"
        self.contexts.append(context)
        stamp = self.collect(capture, "public_api", name, "after")
        if stamp:
            context["capture_stamp"] = stamp["stamp"]
            frame = stamp["camera_frames"].get(context.get("input_camera"))
            if frame is not None:
                context["input_frame"] = frame
        return capture

    def begin(self, version, key, inputs, **fields):
        ref = "call_" + str(len(self.calls) + 1)
        self.counts[version] += 1
        row = dict(
            invocation_id=ref,
            version=version,
            call_site=key,
            call_no=len(self.calls) + 1,
            tool_call_no=self.counts[version],
            inputs=public_value(inputs),
            status="interrupted",
            consumers=[],
            parent_invocation=self.active[-1] if self.active else None,
            **fields,
        )
        self.calls[ref] = row
        return row

    def bind(self, functions, observation, env):
        from robolab.benchmark.policy_execution import PolicyProcess

        self.save_context("initial_observation", observation)
        names = {v: k for k, v in self.registry["api"].items()}

        def wrap(name, fn):
            def call(*args, **kwargs):
                row = self.begin(names[name], name, dict(args=args, kwargs=kwargs))
                try:
                    value = fn(*args, **kwargs)
                except Exception as exc:
                    row.update(status="raised", error=str(exc))
                    raise
                row.update(status="returned", output=public_value(value))
                capture = self.save_context(name, value, args, kwargs)
                if self.consumers:
                    self.consumers[-1]["operations"].append(dict(name=name, capture_id=capture))
                return value

            return call

        public = {name: wrap(name, fn) for name, fn in functions.items() if name in names}
        if self.sites:
            self.worker = PolicyProcess(env.execution_directory, env.import_directory, task_tmp=env.execution_task_tmp)
            self.worker.prepare(env._check_policy_execution)

        def nested(op, key, payload):
            parent = self.calls[self.active[-1]]
            if op == "enter":
                if key not in self.registry["tools"][parent["version"]]["dependencies"]:
                    raise ValueError("undeclared nested tool")
                row = self.begin(key, "dependency." + key, payload, scope=parent["scope"], context=parent["context"])
                ref = row["invocation_id"]
                self.active.append(ref)
                self.collect(ref, key, row["call_site"], "before")
                return ref
            if op not in ("return", "raise") or self.active.pop() != key:
                raise ValueError("invalid nested return")
            parent["status"] = "returned" if op == "return" else "raised"
            parent["output" if op == "return" else "error"] = public_value(payload)
            self.collect(key, parent["version"], parent["call_site"], "after")

        def dispatch(op, site, ctx, value):
            args = dict(
                operation=op,
                site={k: site[k] for k in ("version", "consumer_module", "consumer_name")},
                context=ctx,
                value=value,
                registry={"tools": self.registry["tools"], "api": self.registry["api"]},
            )
            delivery = []
            code = (
                "import runtime\nfrom types import SimpleNamespace\n"
                + "public=SimpleNamespace(**{k:globals()[k] for k in "
                + repr(sorted(public))
                + "},obs=obs)\n"
                + "try:\n    value=runtime.dispatch(public=public,nested=_nested,**_arguments())\n"
                + "except Exception as exc:\n    _complete(False,type(exc).__name__,str(exc))\n"
                + "else:\n    _complete(True,'',value)\n"
            )
            out = self.worker.execute(
                code,
                observation,
                {},
                dict(public, _nested=nested, _arguments=lambda: args, _complete=lambda *r: delivery.append(r)),
                env._check_policy_execution,
                {},
            )
            if not out["ok"] or len(delivery) != 1:
                raise RuntimeError("bound public function did not complete")
            ok, kind, value = delivery[0]
            if not ok:
                import builtins

                cls = getattr(builtins, kind, RuntimeError)
                raise (cls if isinstance(cls, type) and issubclass(cls, Exception) else RuntimeError)(value)
            return value

        self.dispatch = dispatch
        return dict(public, _ours_invoke=self.invoke)

    def invoke(self, op, scope, key, payload):
        if op == "observation":
            from policies.ours.runtime import restore_public

            return restore_public(self.contexts[-1])
        if op == "scope":
            if "capture_id" in payload:
                from policies.ours.runtime import restore_public

                source = next((c for c in self.contexts if c["capture_id"] == payload["capture_id"]), None)
                if source is None or any(
                    payload.get(k) != source[k] for k in ("input_frame", "target_entity", "input_camera") if k in source
                ):
                    raise ValueError("scope differs from the recorded public capture")
                for field in ("operation", "args", "kwargs", "observation", "capture_stamp"):
                    if field in source and field in payload:
                        if not same_value(restore_public(source[field]), payload[field]):
                            raise ValueError("altered field in recorded public capture: " + field)
            if key not in {s["scope_key"] for s in self.sites.values()}:
                raise ValueError("unbound scope")
            identifier = str(len(self.scopes) + 1)
            self.scopes[identifier] = (key, payload)
            return identifier
        scope_key, ctx = self.scopes[scope]
        if op == "close":
            self.scopes[scope] = None
            return
        if op == "tool":
            site = self.sites[key]
            if (site["scope_key"], site["version"]) != (scope_key, payload["version"]):
                raise ValueError("unbound invocation")
            row = self.begin(site["version"], key, payload["inputs"], scope=scope, context=public_value(ctx))
            ref = row["invocation_id"]
            self.collect(ref, site["version"], key, "before")
            self.active.append(ref)
            try:
                value = self.dispatch(op, site, ctx, payload["inputs"])
            except Exception as exc:
                row.update(status="raised", error=str(exc))
                raise
            finally:
                self.active.pop()
            row.update(status="returned", output=public_value(value))
            self.collect(ref, site["version"], key, "after")
            return value, ref
        if op != "consumer":
            raise ValueError("unrecognized event")
        refs = payload["uses"]
        rows = [self.calls[i] for i in refs]
        if (
            not rows
            or len(set(refs)) != len(refs)
            or any(
                r.get("scope") != scope or r["status"] != "returned" or self.sites[r["call_site"]]["consumer"] != key
                for r in rows
            )
            or not same_value(ctx, payload["context"])
            or consumer_input([r["output"] for r in rows]) != public_value(payload["output"])
        ):
            raise ValueError("unbound consumer input")
        site = self.sites[rows[0]["call_site"]]
        self.consumer_count += 1
        event = dict(
            consumer=key,
            uses=refs,
            operations=[],
            completed=False,
            checkpoint="consumer_" + str(self.consumer_count),
        )
        for row in rows:
            row["consumers"].append(event)
        self.consumers.append(event)
        try:
            value = self.dispatch(op, site, ctx, payload["output"])
        finally:
            self.consumers.pop()
        self.collect(event["checkpoint"], site["version"], key, "after")
        event["completed"] = True
        return value

    def finish(self):
        if self.worker:
            self.worker.close()
        publish(self.root / "monitor.json", {"calls": list(self.calls.values()), "contexts": self.contexts})
