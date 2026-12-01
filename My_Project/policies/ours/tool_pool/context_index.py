"""Host-only, seekable context evidence. Original monitors are never rewritten."""
from collections import Counter
from pathlib import Path
import hashlib

from .storage import encode, identity, publish, publish_bytes, read_json

VERSION = "context-offset-v1"


def write_contexts(directory, contexts):
    directory = Path(directory)
    rows, chunks, offset = [], [], 0
    seen = {}
    for context in contexts:
        data = encode(context) + b"\n"
        digest = hashlib.sha256(data).hexdigest()
        capture = context["capture_id"]
        if capture in seen:
            if seen[capture] != digest:
                raise RuntimeError("conflicting context capture: " + capture)
            continue
        seen[capture] = digest
        row = dict(capture_id=capture, operation=context.get("operation"), offset=offset,
                   length=len(data), sha256=digest)
        for key in ("target_entity", "input_camera", "input_frame", "capture_stamp"):
            if key in context:
                row[key] = context[key]
        rows.append(row)
        chunks.append(data)
        offset += len(data)
    publish_bytes(directory / "contexts.jsonl", b"".join(chunks))
    return publish(directory / "index.json", dict(version=VERSION, entries=rows))


class ContextIndex:
    def __init__(self, path):
        self.path = Path(path)
        record = read_json(path)
        if record["version"] != VERSION:
            raise RuntimeError("unsupported context index")
        self.entries = record["entries"]
        self.digest = identity(record)

    def __len__(self):
        return len(self.entries)

    def __getitem__(self, index):
        return self.entries[index]

    def __iter__(self):
        return iter(self.entries)

    def load(self, row, *, source=True):
        with Path(row["data_file"]).open("rb") as stream:
            stream.seek(row["offset"])
            data = stream.read(row["length"])
        if hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise RuntimeError("context checksum mismatch: " + row["entry_id"])
        import json
        from .monitor import observation_data
        context = observation_data(json.loads(data))
        if context["capture_id"] != row["capture_id"] or context.get("operation") != row["operation"]:
            raise RuntimeError("context metadata mismatch")
        result = dict(context=context, **{k:row[k] for k in ("capture_id","execution_id","seed","outcome","program")})
        if source:
            result["source"] = load_source(dict(file=row["trace_ref"], sha256=row["trace_sha256"]))
        return result


def load_source(ref):
    import json
    data = Path(ref["file"]).read_bytes()
    if hashlib.sha256(data).hexdigest() != ref["sha256"]:
        raise RuntimeError("source trace checksum mismatch")
    return json.loads(data)


def merge_contexts(waves, directory):
    """One sidecar per historical execution; one shared merge per outer round."""
    directory = Path(directory)
    target = directory / "index.json"
    if target.exists():
        return ContextIndex(target)
    rows, seen, traces = [], {}, {}
    for wave in waves[-3:]:
        for r in wave["rows"]:
            eid = r["execution_id"]
            if r["trace_ref"] not in traces:
                trace = Path(r["trace_ref"]).read_bytes()
                traces[r["trace_ref"]] = (trace,hashlib.sha256(trace).hexdigest())
            trace,trace_sha256 = traces[r["trace_ref"]]
            execution = (trace_sha256,r["seed"],r["task_outcome"])
            if eid in seen:
                if seen[eid] != execution:
                    raise RuntimeError("conflicting execution context evidence: "+eid)
                continue
            seen[eid] = execution
            import json
            source = json.loads(trace)
            if not source.get("monitor_ref"):
                continue
            monitor = Path(source["monitor_ref"])
            # Newly recorded executions already have a seekable context file.
            index_path = monitor.parent / "context-index/index.json"
            if index_path.exists():
                expected = source.get("files", {}).get(str(index_path))
                if expected is None or hashlib.sha256(index_path.read_bytes()).hexdigest() != expected:
                    raise RuntimeError("unsealed context index")
                index = read_json(index_path)
            else:
                sidecar = directory.parent / "execution-contexts" / identity([eid, r["trace_ref"]])
                index_path = sidecar / "index.json"
                if index_path.exists():
                    index = read_json(index_path)
                else:
                    from .monitor import observation_data
                    index = write_contexts(sidecar, observation_data(read_json(monitor)["contexts"]))
            for entry in index["entries"]:
                rows.append(dict(entry, entry_id=identity([eid, entry["capture_id"]]), execution_id=eid,
                                 seed=r["seed"], outcome=r["task_outcome"], program=r["program_id"],
                                 data_file=str(index_path.parent / "contexts.jsonl"), trace_ref=r["trace_ref"], trace_sha256=trace_sha256))
    unique = {}
    for row in rows:
        previous = unique.setdefault(row["entry_id"], row)
        if previous != row:
            raise RuntimeError("conflicting context entry identity")
    publish(target, dict(version=VERSION, entries=sorted(unique.values(), key=lambda r: r["entry_id"])))
    return ContextIndex(target)


def ordered_entries(entries, *, sampling_seed, stage):
    """Balanced accepted outcomes; deterministic program round robin.

    The caller sends True only after accepting a valid case. Unavailable/error
    candidates do not consume the per-seed quota. Ties prefer failure.
    """
    from collections import defaultdict, deque
    seeds = defaultdict(list)
    for row in entries:
        seeds[row["seed"]].append(row)
    for seed, rows in sorted(seeds.items()):
        groups = {label: defaultdict(list) for label in ("failure", "success")}
        for row in rows:
            groups[row["outcome"]][row["program"]].append(row)
        rotation, accepted = {}, Counter()
        for label, programs in groups.items():
            rotation[label] = deque()
            for program in sorted(programs, key=lambda p: identity([sampling_seed, stage, seed, label, p])):
                values = sorted(programs[program], key=lambda r: identity([sampling_seed, stage, seed, r["entry_id"]]))
                rotation[label].append(deque(values))
        while sum(accepted.values()) < 4 and any(rotation.values()):
            label = min((l for l in rotation if rotation[l]), key=lambda l: (accepted[l], l != "failure"))
            program = rotation[label].popleft()
            row = program.popleft()
            if program:
                rotation[label].append(program)
            ok = yield row
            if ok:
                accepted[label] += 1
