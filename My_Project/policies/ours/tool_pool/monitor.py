"""Trusted trial monitor. Neither private observations nor checker results enter the policy."""

from collections import Counter
from pathlib import Path
import time
from .storage import publish

EVENT_ORDER_VERSION = "ours-monitor-order-v1"


def validate_event_order(record, events=None):
    """Check Host boundaries once; operation/scope references reuse call seqs."""
    if record.get("event_order_version") != EVENT_ORDER_VERSION:
        raise RuntimeError("incompatible monitor event order; use its original runtime")
    calls = record["calls"]
    actual = {c["invocation_id"]:c for c in calls}
    def require(ok, message):
        if not ok:
            raise RuntimeError("monitor event order integrity error: " + message)
    def positive(value):
        return type(value) is int and value > 0
    boundaries = {}
    def boundary(value, owner):
        require(positive(value), "missing or invalid " + str(owner))
        require(value not in boundaries or boundaries[value] == owner, "conflicting Host sequence")
        boundaries[value] = owner
    require(len(actual) == len(calls), "duplicate invocation identity")
    for c in calls:
        ref = c["invocation_id"]
        boundary(c.get("started_seq"), (ref, "start"))
        end = c.get("finished_seq")
        require(c["status"] in ("returned", "raised", "interrupted"), "invalid invocation terminal")
        if c["status"] != "interrupted" or end is not None:
            boundary(end, (ref, "finish"))
            require(c["started_seq"] < end, "invocation finishes before it starts")
    for c in calls:
        end = c.get("finished_seq")
        parent = actual.get(c.get("parent_invocation"))
        if parent:
            require(parent["started_seq"] < c["started_seq"], "child starts before parent")
            if end is not None and parent.get("finished_seq") is not None:
                require(end < parent["finished_seq"], "child finishes after parent")
        for event in c.get("consumers", []):
            require(c["invocation_id"] in event["uses"], "consumer does not contain its subject")
    scopes = {}
    for event in (events if events is not None else (e for c in calls for e in c.get("consumers", []))):
        ref = event["checkpoint"]
        require(ref not in scopes or scopes[ref] == event, "conflicting scope identity")
        scopes[ref] = event
        boundary(event.get("opened_seq"), (ref, "open"))
        end = event.get("closed_seq")
        require(type(event["completed"]) is bool, "invalid scope terminal")
        if end is not None or event["completed"]:
            boundary(end, (ref, "close"))
            require(event["opened_seq"] < end, "scope closes before it opens")
        require(all(i in actual for i in event["uses"]), "unknown scope subject")
        require(len({actual[i].get("scope") for i in event["uses"]}) <= 1,
                "consumer mixes subjects from different scopes")
        for invocation in event["uses"]:
            subject = actual[invocation]
            require(event["opened_seq"] < subject["started_seq"]
                    and (end is None or subject["started_seq"] < end
                         and (subject.get("finished_seq") is None or subject["finished_seq"] < end)),
                    "subject is outside its scope")
        for op in event["operations"]:
            call = actual.get(op.get("invocation_id"))
            require(call is not None and "scope" not in call and call["status"] == "returned",
                    "operation has no returned public invocation")
            require(op.get("name") == call["call_site"] and op.get("capture_id") == call.get("capture_id")
                    and isinstance(op.get("capture_id"), str) and bool(op["capture_id"]), "operation capture/name mismatch")
            require(op.get("started_seq") == call["started_seq"] and type(op.get("started_seq")) is int
                    and op.get("finished_seq") == call["finished_seq"] and type(op.get("finished_seq")) is int,
                    "operation boundaries differ from public invocation")
            require(event["opened_seq"] < op["started_seq"] and (end is None or op["finished_seq"] < end),
                    "operation is outside its scope")


def observation_data(value):
    """Project the shared simulator envelope to Ours sensor/API data, including archived records."""
    if isinstance(value, dict):
        return {k: observation_data(v) for k, v in value.items() if k != "full_prompt"}
    if isinstance(value, list):
        return [observation_data(v) for v in value]
    if isinstance(value, tuple):
        return tuple(observation_data(v) for v in value)
    return value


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
        "parent_invocation",
        "started_seq",
        "finished_seq",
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
        self.scope_before_required = any(r["checkpoint"] == "consumer_completed" and
            r["reference"].get("sample_phase", "after") == "before"
            for s in self.registry["sites"] for r in s.get("capture_requirements", []))
        self.scopes, self.calls, self.counts = {}, {}, Counter()
        self.contexts, self.open_scopes, self.active = [], [], []
        self.worker = None
        self.tool_preflight = dict(required_tool_count=len(self.registry["required_tool_sites"]),
                                   worker_needed=bool(self.registry["required_tool_sites"]),
                                   status="not_started" if self.registry["required_tool_sites"] else "not_needed",
                                   prepare_seconds=0., preload_seconds=0., actual_calls=0)
        self.processes = []
        self._process_cleanup = None
        self._finalization_deadline = None
        self._sequence = 0

    def _next_seq(self):
        self._sequence += 1
        return self._sequence

    def _restore_active_frame(self, prefix, frame_id):
        n = len(prefix)
        if tuple(self.active[:n]) != prefix or self.active[n:n+1] != [frame_id]:
            raise RuntimeError("monitor active frame identity mismatch")
        del self.active[n:]

    def save_context(self, name, value, args=(), kwargs=None):
        capture = "capture_" + str(len(self.contexts) + 1)
        context = dict(capture_id=capture, operation=name, observation=public_value(value),
                       args=public_value(args), kwargs=public_value(kwargs or {}))
        for field in ("target_entity", "input_camera", "input_frame"):
            if isinstance(value, dict) and field in value:
                context[field] = public_value(value[field])
            elif kwargs and field in kwargs:
                context[field] = public_value(kwargs[field])
        if name == "get_env_observation":
            context["input_camera"] = (kwargs or {}).get("camera", args[0] if args else "head_camera")
        if name in ("get_object_pose", "get_sam3_mask", "sample_grasp_pose"):
            label = (kwargs or {}).get("object_name", args[0] if args else None)
            if isinstance(label, str):
                context["target_entity"] = label
            context["input_camera"] = "head_camera"
        self.contexts.append(context)
        stamp = self.collect(capture, "public_api", name, "after")
        # Collector metadata belongs to the sealed Host anchor, not tool inputs.
        if stamp:
            context["capture_stamp"] = stamp["stamp"]
            frame = stamp["camera_frames"].get(context.get("input_camera"))
            if frame is not None:
                context["input_frame"] = frame
        return capture

    def begin(self, version, key, inputs, **fields):
        ref = "call_" + str(len(self.calls) + 1)
        self.counts[version] += 1
        row = dict(invocation_id=ref, version=version, call_site=key, call_no=len(self.calls)+1,
                   tool_call_no=self.counts[version], inputs=public_value(inputs), status="interrupted",
                   consumers=[], parent_invocation=self.active[-1] if self.active else None, **fields,
                   started_seq=self._next_seq(), finished_seq=None)
        self.calls[ref] = row
        return row

    def bind(self, functions, observation, inputs, env):
        from robolab.benchmark.policy_execution import PolicyProcess
        observation = observation_data(observation)
        self.save_context("initial_observation", observation)
        names = {v: k for k, v in self.registry["api"].items()}
        def wrap(name, fn):
            def call(*args, **kwargs):
                row = self.begin(names[name], name, dict(args=args, kwargs=kwargs))
                try:
                    value = observation_data(fn(*args, **kwargs))
                except Exception as exc:
                    row.update(status="raised", error=str(exc), finished_seq=self._next_seq())
                    raise
                row.update(status="returned", finished_seq=self._next_seq())
                row["output"] = public_value(value)
                capture = self.save_context(name, value, args, kwargs)
                row["capture_id"] = capture
                for scope in self.open_scopes:
                    self.scopes[scope]["event"]["operations"].append(dict(name=name, capture_id=capture,
                        invocation_id=row["invocation_id"],started_seq=row["started_seq"],finished_seq=row["finished_seq"]))
                return value
            return call
        public = {name: wrap(name, fn) for name, fn in functions.items() if name in names}
        def nested(op, key, payload):
            if op not in ("enter","return","raise"):
                raise RuntimeError("unknown monitor nested operation: " + str(op))
            if op == "enter":
                parent = self.calls.get(self.active[-1]) if self.active else None
                if parent is None or parent["status"] != "interrupted" or parent.get("finished_seq") is not None:
                    raise RuntimeError("monitor nested enter requires an active unfinished parent")
                prefix = tuple(self.active)
                row = self.begin(key, "dependency."+key, payload, scope=parent["scope"],
                                 context=parent["context"], subject_role="output")
                ref = row["invocation_id"]
                self.scopes[parent["scope"]]["event"]["uses"].append(ref)
                self.active.append(ref)
                try:
                    self.collect(ref, key, row["call_site"], "before")
                except BaseException:
                    self._restore_active_frame(prefix, ref)
                    raise
                return ref
            row = self.calls.get(key)
            parent = self.calls.get(row.get("parent_invocation")) if row else None
            if (row is None or len(self.active) < 2 or self.active[-1] != key
                    or row["call_site"] != "dependency."+row["version"]
                    or row.get("parent_invocation") != self.active[-2]
                    or parent is None or parent["status"] != "interrupted" or parent.get("finished_seq") is not None
                    or row["status"] != "interrupted" or row.get("finished_seq") is not None):
                raise RuntimeError("monitor nested terminal frame identity mismatch")
            self.active.pop()
            row["status"] = "returned" if op == "return" else "raised"
            row["finished_seq"] = self._next_seq()
            row["output" if op == "return" else "error"] = public_value(payload)
            self.collect(key, row["version"], row["call_site"], "after")
        required = self.registry["required_tool_sites"]
        if required and self.worker is None:
            self.tool_preflight["status"] = "preparing"
            began = time.monotonic()
            self.worker = PolicyProcess(env.execution_directory, env.import_directory,
                                        task_tmp=env.execution_task_tmp, owner_role="tool")
            self.worker.prepare(env._check_policy_execution)
            self.tool_preflight["prepare_seconds"] = time.monotonic()-began
            def no_action(*args, **kwargs):
                raise RuntimeError("public API calls are forbidden during tool preflight")
            began = time.monotonic()
            delivery = []
            code = ("import runtime\nfrom types import SimpleNamespace\n"
                + "public=SimpleNamespace(**{k:globals()[k] for k in " + repr(sorted(public)) + "},obs=obs)\n"
                + "try:\n    registry,required=_arguments()\n"
                + "    for version in required:\n        runtime.dispatch(dict(version=version),public,None,registry,nested=_nested,prepare_only=True)\n"
                + "except Exception as exc:\n    _complete(False,type(exc).__name__,str(exc))\n"
                + "else:\n    _complete(True,'',None)\n")
            result = self.worker.execute(code, observation, {},
                dict({name:no_action for name in public}, _nested=nested, _arguments=lambda:(self.registry,required),
                     _complete=lambda *r:delivery.append(r)), env._check_policy_execution, {})
            self.tool_preflight["preload_seconds"] = time.monotonic()-began
            if not result["ok"] or len(delivery)!=1 or not delivery[0][0]:
                self.tool_preflight["error"] = delivery[0][2] if delivery else result
                raise RuntimeError("tool worker preflight failed: " + str(self.tool_preflight["error"]))
            self.tool_preflight["status"] = "ready"
        def dispatch(site, value):
            if self.worker is None or not self.worker.ready:
                raise RuntimeError("tool worker was not prepared before policy execution")
            self.tool_preflight["actual_calls"] += 1
            args = dict(site=site, value=value, registry=self.registry)
            delivery = []
            code = ("import runtime\nfrom types import SimpleNamespace\n"
                + "public=SimpleNamespace(**{k:globals()[k] for k in " + repr(sorted(public)) + "},obs=obs)\n"
                + "try:\n    value=runtime.dispatch(public=public,nested=_nested,**_arguments())\n"
                + "except Exception as exc:\n    _complete(False,type(exc).__name__,str(exc))\n"
                + "else:\n    _complete(True,'',value)\n")
            result = self.worker.execute(code, observation, {},
                dict(public, _nested=nested, _arguments=lambda: args, _complete=lambda *r: delivery.append(r)),
                env._check_policy_execution, {})
            if not result["ok"] or len(delivery) != 1:
                raise RuntimeError("tool interpreter did not complete")
            ok, kind, value = delivery[0]
            if not ok:
                import builtins
                cls = getattr(builtins, kind, RuntimeError)
                raise (cls if isinstance(cls, type) and issubclass(cls, Exception) else RuntimeError)(value)
            return value
        self.dispatch = dispatch
        return dict(public, _ours_invoke=self.invoke), observation, observation_data(inputs)

    def invoke(self, op, scope, key, payload):
        if op == "registry":
            from .builder import runtime_registry
            return runtime_registry(self.registry)
        if op == "observation":
            from policies.ours.runtime import restore_public
            from .ours_public_api import public_context
            return public_context(restore_public(self.contexts[-1]))
        if op == "scope":
            from .ours_public_api import public_context
            from .validation import canonical_value
            from policies.ours.runtime import restore_public
            capture = payload.get("capture_id")
            if "capture_id" in payload:
                anchor = next((c for c in self.contexts if c["capture_id"] == capture), None)
                if not isinstance(capture, str) or anchor is None:
                    raise ValueError("scope capture binding is not registered in this Monitor")
                anchor = restore_public(anchor)
                for field in ("capture_stamp", "input_frame", "_reference_entity"):
                    if field in payload and (field not in anchor or
                            canonical_value(payload[field]) != canonical_value(anchor[field])):
                        raise ValueError("scope capture binding conflict: " + field)
            payload = public_context(payload)
            identifier = str(len(self.scopes)+1)
            event = dict(uses=[], operations=[], completed=False, checkpoint="effect_"+identifier,
                         opened_seq=self._next_seq(), closed_seq=None)
            self.scopes[identifier] = dict(context=payload, event=event)
            if self.scope_before_required:
                self.collect(event["checkpoint"], "scope", identifier, "before")
            self.open_scopes.append(identifier)
            return identifier
        state = self.scopes[scope]
        if op == "close":
            self.open_scopes.remove(scope)
            event = state["event"]
            event["completed"] = payload["completed"]
            event["closed_seq"] = self._next_seq()
            for ref in event["uses"]:
                row = self.calls[ref]
                row["consumers"].append(event)
            self.collect(event["checkpoint"], "scope", scope, "after")
            return
        if op != "tool":
            raise ValueError("unknown tool runtime operation: " + str(op))
        from .runtime_public import require_declared
        require_declared(self.registry, key)
        site = self.sites[key]
        row = self.begin(site["version"], key, payload["inputs"], scope=scope,
                         context=public_value(state["context"]), subject_role=payload["subject_role"])
        ref = row["invocation_id"]
        state["event"]["uses"].append(ref)
        self.collect(ref, site["version"], key, "before")
        prefix = tuple(self.active)
        self.active.append(ref)
        try:
            value = self.dispatch(site, payload["inputs"])
        except Exception as exc:
            row.update(status="raised", error=str(exc), finished_seq=self._next_seq())
            raise
        finally:
            self._restore_active_frame(prefix, ref)
        row.update(status="returned", finished_seq=self._next_seq())
        row["output"] = public_value(value)
        self.collect(ref, site["version"], key, "after")
        return value

    def register_process(self, process, role):
        if not any(p is process for _,p in self.processes):
            self.processes.append((role,process))

    def begin_finalization(self):
        # Start before publishing the existing policy-finished event. This is
        # bounded by the supervisor's original result grace, not another budget.
        from robolab.benchmark.aspire_execution import _POLICY_RESULT_GRACE_SECONDS
        if self._finalization_deadline is None:
            self._finalization_deadline = time.monotonic() + _POLICY_RESULT_GRACE_SECONDS

    def close_processes(self):
        if self._process_cleanup is not None:
            return self._process_cleanup
        receipts, errors = [], []
        for role,process in self.processes:
            try:
                process.close()
            except BaseException as exc:
                errors.append(dict(role=role, error=f"{type(exc).__name__}: {exc}"))
        # Request every stop before waiting for any individual writer. All
        # waits consume the same remaining native finalization interval.
        for role,process in self.processes:
            remaining = max(0., self._finalization_deadline-time.monotonic()) if self._finalization_deadline is not None else 0
            try:
                receipt = process.wait_stopped(timeout=remaining)
            except BaseException as exc:
                receipt = dict(process_tree_stopped=False,error=f"{type(exc).__name__}: {exc}")
            receipts.append(dict(receipt,role=role))
        self._process_cleanup = dict(process_tree_stopped=all(r["process_tree_stopped"] for r in receipts) and not errors,
                                     processes=receipts, errors=errors)
        return self._process_cleanup

    def seal(self, trial_finish=None):
        from .context_index import write_contexts
        from .storage import identity
        def append_consumer(consumers, event):
            for previous in consumers:
                if previous["checkpoint"] == event["checkpoint"]:
                    if previous != event:
                        raise RuntimeError("conflicting scope event identity")
                    return
            consumers.append(event)
        calls=[]
        for original in self.calls.values():
            row=dict(original,consumers=[])
            for event in original.get("consumers", []):
                append_consumer(row["consumers"],event)
            calls.append(row)
        actual={row["invocation_id"]:row for row in calls}
        for scope_id,state in self.scopes.items():
            event=state["event"]
            for invocation in event["uses"]:
                row=actual.get(invocation)
                if row is None or row.get("scope") != scope_id:
                    raise RuntimeError("scope subject identity mismatch")
                append_consumer(row["consumers"],event)
        record = dict(event_order_version=EVENT_ORDER_VERSION, calls=calls)
        validate_event_order(record, (s["event"] for s in self.scopes.values()))
        index = write_contexts(self.root / "context-index", observation_data(self.contexts))
        publish(self.root / "monitor.json", dict(record, tool_preflight=self.tool_preflight,
            contexts_index=dict(file="context-index/index.json", sha256=identity(index)),
            **({"trial_finish":trial_finish} if trial_finish is not None else {})))

    def finish(self):
        receipt = self.close_processes()
        if not receipt["process_tree_stopped"]:
            raise RuntimeError("trial policy process stop unconfirmed")
        self.seal()
        return receipt


def load_monitor(path, *, data=None, read=None, record=None):
    """Read legacy inline contexts or the new single-copy seekable stream."""
    import hashlib
    import json
    from .storage import read_json
    path = Path(path)
    record = record if record is not None else json.loads(data) if data is not None else read_json(path)
    if "contexts_index" in record:
        ref = record["contexts_index"]
        if ref["file"] != "context-index/index.json":
            raise RuntimeError("invalid monitor context index path")
        data = read(path.parent/ref["file"]) if read else (path.parent / ref["file"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != ref["sha256"]:
            raise RuntimeError("monitor context index changed")
        index = json.loads(data)
        contexts = []
        import io
        context_file=path.parent/"context-index/contexts.jsonl"
        with (io.BytesIO(read(context_file)) if read else context_file.open("rb")) as stream:
            for entry in index["entries"]:
                stream.seek(entry["offset"]);content=stream.read(entry["length"])
                if hashlib.sha256(content).hexdigest() != entry["sha256"]:
                    raise RuntimeError("monitor context changed")
                contexts.append(json.loads(content))
        record = dict(record, contexts=contexts)
        record.pop("contexts_index")
    return observation_data(record)


def load_trial_finish(request_path, *, request=None, monitor=None):
    """One bound receipt contract for resident dispatch and native acceptance."""
    from .storage import read_json, identity
    path = Path(request_path)
    request = read_json(path) if request is None else request
    receipt = (read_json(path.parent / "monitor.json") if monitor is None else monitor).get("trial_finish")
    expected = dict(revision="ours-trial-ownership-v1", request_id=identity([str(path),request]),
        execution_id=request["execution_id"], seed=request["seed"], phase=request["phase"],
        program_hash=request["bundle"]["program_hash"], policy_tmp=request["policy_tmp"])
    if not isinstance(receipt,dict) or any(receipt.get(k) != v for k,v in expected.items()):
        raise RuntimeError("missing or mismatched trial ownership receipt")
    for field in ("process_tree_stopped","evidence_complete","execution_complete","reusable"):
        if type(receipt.get(field)) is not bool:
            raise RuntimeError("invalid trial ownership receipt: " + field)
    processes = receipt.get("processes")
    if not isinstance(processes,list) or any(not isinstance(p,dict) or type(p.get("process_tree_stopped")) is not bool for p in processes):
        raise RuntimeError("invalid per-process stop receipts")
    if receipt["process_tree_stopped"] and (any(not p["process_tree_stopped"] for p in processes) or receipt.get("errors")):
        raise RuntimeError("trial stop receipt contradicts process cleanup")
    if receipt["reusable"] != (receipt["process_tree_stopped"] and receipt["evidence_complete"] and receipt["execution_complete"]):
        raise RuntimeError("inconsistent trial ownership receipt")
    return receipt
