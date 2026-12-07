"""Host-only, seekable context evidence. Original monitors are never rewritten."""
from collections import Counter
from pathlib import Path
import hashlib

from .storage import encode, identity, publish, publish_bytes, read_json

VERSION = "context-offset-v2-original-trace"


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

    def public_entry(self, row):
        fields = ("entry_id", "capture_id", "execution_id", "seed", "outcome", "program",
                  "operation", "target_entity", "input_camera", "input_frame", "capture_stamp", "sha256")
        return {k: row[k] for k in fields if k in row}

    def catalog(self, *, entries=False):
        counts = Counter(row["operation"] for row in self.entries)
        result = dict(source_identity=self.digest, entry_count=len(self),
            operations=[dict(operation=k, contexts=v) for k,v in sorted(counts.items())],
            structure_kind="example_not_JSON_Schema", examples=[self.public_entry(r) for r in self.entries[:3]],
            displayed_examples=min(3,len(self)), full_catalog_query={"sections":["context_catalog"]},
            material_projection=dict(
                scope="material_fields selects decoded context keys, not catalog entry metadata",
                return_value_field="observation",
                discovery="A summary material read returns available_fields for each exact context. Omit material_fields to discover them.",
                entry_metadata="entry_id, execution_id, seed, outcome and program are returned separately; do not put them in material_fields.",
                selection="Choose exactly one of operations or entry_ids, using the exact registered identifiers."))
        if entries:
            result["entries"] = [self.public_entry(r) for r in self.entries]
        return result

    def select(self, selection):
        if not isinstance(selection,dict) or len(selection)!=1 or not set(selection)<= {"operations","entry_ids"}:
            raise ValueError("materials requires exactly operations or entry_ids")
        key, values = next(iter(selection.items()))
        if not isinstance(values,list) or not values or any(not isinstance(v,str) or not v for v in values):
            raise ValueError("materials selection must be a nonempty list of registered identifiers")
        field = "operation" if key=="operations" else "entry_id"
        unknown = set(values)-{r[field] for r in self.entries}
        if unknown:
            raise ValueError("unknown materials identifiers; query context_catalog: " + ", ".join(sorted(unknown)))
        return [r for r in self.entries if r[field] in values]

    def load(self, row, *, source=True, sources=None):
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
        if row['entry_id']!=identity([row['execution_id'],row['capture_id']]) or any(
                row.get(k)!=context.get(k) for k in ('target_entity','input_camera','input_frame','capture_stamp') if k in row):
            raise RuntimeError('context entry/filter identity mismatch')
        result = dict(context=context, **{k:row[k] for k in ("capture_id","execution_id","seed","outcome","program")})
        if source:
            key=(row['trace_ref'],row['trace_sha256'])
            value=sources.get(key) if sources is not None else None
            if value is None:
                value=load_source(dict(file=row["trace_ref"], sha256=row["trace_sha256"]))
                if sources is not None:sources[key]=value
            result["source"] = value
        return result


def load_source(ref):
    import json
    data = Path(ref["file"]).read_bytes()
    if hashlib.sha256(data).hexdigest() != ref["sha256"]:
        raise RuntimeError("source trace checksum mismatch")
    from .execution import TrustedTrace
    return TrustedTrace(json.loads(data))


def merge_contexts(waves, directory):
    """One immutable source identity set, revalidated even for existing indexes."""
    import json
    from .execution import load_trace
    from .monitor import load_monitor
    directory=Path(directory);target=directory/'index.json'
    originals,seen,traces={},{},{}
    for wave in waves[-3:]:
        for row in wave['rows']:
            eid=row['execution_id']
            if 'execution_record' not in row:raise RuntimeError('context source lacks original accepted trace proof')
            original=row['execution_record']
            signature=[original,row['seed'],row['task_outcome']]
            if eid in seen:
                if seen[eid]!=signature:raise RuntimeError('conflicting execution context evidence: '+eid)
                continue
            seen[eid]=signature;originals[eid]=signature
            traces[eid]=load_trace(row,verify_files=False)
    expected={eid:identity(value) for eid,value in originals.items()}
    rows=[]
    for wave in waves[-3:]:
        for r in wave['rows']:
            eid=r['execution_id']
            if eid not in traces:continue
            source=traces.pop(eid);original=originals[eid][0]
            if not source.get('monitor_ref'):continue  # Legitimate original absence only.
            monitor=Path(source['monitor_ref']);index_path=monitor.parent/'context-index/index.json'
            if str(index_path) in source['files']:
                index=json.loads(source.read(index_path))
            else:
                sidecar=directory.parent/'execution-contexts'/identity([eid,original['trace_checksum']])
                index_path=sidecar/'index.json'
                record=load_monitor(monitor,data=source.read(monitor),read=source.read)
                index=write_contexts(sidecar,record['contexts'])
            for entry in index['entries']:
                rows.append(dict(entry,entry_id=identity([eid,entry['capture_id']]),execution_id=eid,
                    seed=r['seed'],outcome=r['task_outcome'],program=r['program_id'],
                    data_file=str(index_path.parent/'contexts.jsonl'),trace_ref=original['trace_ref'],trace_sha256=original['trace_checksum']))
    unique={}
    for row in rows:
        if unique.setdefault(row['entry_id'],row)!=row:raise RuntimeError('conflicting context entry identity')
    merged=dict(version=VERSION,entries=sorted(unique.values(),key=lambda r:r['entry_id']),source_identities=expected)
    if target.exists():
        if read_json(target)!=merged:raise RuntimeError('merged context source identities or entries changed')
    else:publish(target,merged)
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
