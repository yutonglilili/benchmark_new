"""Host-only, seekable context evidence. Original monitors are never rewritten."""
from collections import Counter, defaultdict
from pathlib import Path
import hashlib

from .storage import encode, identity, publish, publish_bytes, read_json

VERSION = "context-offset-v2-original-trace"
MERGED_VERSION = "context-offset-v3-public-order"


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
        if record["version"] not in (VERSION, MERGED_VERSION):
            raise RuntimeError("unsupported context index")
        self.entries = record["entries"]
        self.digest = identity(record)
        self.executions = record.get("executions", {})
        self._verified_sources = {}
        self.by_operation = defaultdict(list)
        for entry in self.entries:
            self.by_operation[entry["execution_id"], entry["operation"]].append(entry)

    def __len__(self):
        return len(self.entries)

    def __getitem__(self, index):
        return self.entries[index]

    def __iter__(self):
        return iter(self.entries)

    def public_entry(self, row):
        fields = ("entry_id", "capture_id", "execution_id", "seed", "outcome", "program",
                  "operation", "target_entity", "input_camera", "sha256")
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
        if row["execution_id"] in self.executions:
            self.verify_execution(row["execution_id"])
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

    def verify_execution(self, execution_id):
        """Recheck the sealed small source files once per preparation, never per anchor."""
        if execution_id not in self._verified_sources:
            proof = self.executions[execution_id]
            source = load_source(dict(file=proof["trace_ref"], sha256=proof["trace_sha256"]))
            source.read(proof["monitor_ref"])
            if proof["context_index_ref"] is not None:
                source.read(proof["context_index_ref"])
            self._verified_sources[execution_id] = source
        return self._verified_sources[execution_id]

    def resolve_bindings(self, anchor, declarations):
        """Nearest earlier public captures, with explicit validity and no older fallback."""
        from .validation import context_binding_contract
        context_binding_contract(declarations)
        execution = anchor["execution_id"]
        proof = self.executions.get(execution)
        if proof:
            self.verify_execution(execution)
        ordered = proof is not None and anchor.get("order_seq") is not None
        calls = proof["public_calls"] if proof else []
        resolved = {}
        for role, binding in declarations.items():
            result = dict(status="missing", entry=None, public_call_gap=None,
                          invalidating_operations=[], order_kind=None, order_seq=None)
            matches = [row for row in self.by_operation[execution, binding["operation"]]
                       if "target_entity" not in binding or row.get("target_entity")==binding["target_entity"]]
            if not ordered:
                result["status"] = "order_unavailable"
            else:
                previous = [r for r in matches if r.get("order_seq") is not None
                            and r["entry_id"] != anchor["entry_id"] and r["order_seq"] < anchor["order_seq"]]
                if previous:
                    bound = max(previous, key=lambda r:r["order_seq"])
                    seq, end = bound["order_seq"], anchor["order_seq"]
                    gap = sum(seq < c["started_seq"] <= end for c in calls)
                    invalid = sorted({c["call_site"] for c in calls if c["call_site"] in binding["invalidated_by"]
                        and c["started_seq"] <= end and (c.get("finished_seq") is None or c["finished_seq"] > seq)})
                    result.update(entry=bound, public_call_gap=gap, invalidating_operations=invalid,
                        order_kind=bound["order_kind"], order_seq=seq,
                        status="invalidated" if invalid else "too_old" if gap > binding["max_public_calls"] else "available")
                elif anchor["order_seq"] != 0 and any(r.get("order_seq") is None for r in matches):
                    result["status"] = "order_unavailable"
            resolved[role] = result
        return resolved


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
    from .monitor import validate_event_order
    directory=Path(directory);target=directory/'ordered-v3/index.json'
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
    rows=[];executions={}
    for wave in waves[-3:]:
        for r in wave['rows']:
            eid=r['execution_id']
            if eid not in traces:continue
            source=traces.pop(eid);original=originals[eid][0]
            if not source.get('monitor_ref'):continue  # Legitimate original absence only.
            monitor=Path(source['monitor_ref'])
            record=json.loads(source.read(monitor))
            index_path=monitor.parent/'context-index/index.json'
            if 'contexts_index' in record or str(index_path) in source['files']:
                ref=record.get('contexts_index')
                if ref is not None and ref['file']!='context-index/index.json':raise RuntimeError('invalid monitor context index path')
                index=json.loads(source.read(index_path))
                if ref is not None and identity(index)!=ref['sha256']:raise RuntimeError('monitor context index changed')
                if str(index_path.parent/'contexts.jsonl') not in source['files']:
                    raise RuntimeError('context stream is not sealed by source trace')
                index_ref=str(index_path)
            else:
                sidecar=directory.parent/'execution-contexts'/identity([eid,original['trace_checksum']])
                index_path=sidecar/'index.json'
                index=write_contexts(sidecar,record['contexts'])
                index_ref=None
            public_calls=[];order={}
            if 'event_order_version' in record:
                validate_event_order(record)
                public_calls=[{k:c[k] for k in ('invocation_id','version','call_site','status','capture_id','started_seq','finished_seq') if k in c}
                              for c in record['calls'] if 'scope' not in c]
                for call in public_calls:
                    capture=call.get('capture_id')
                    if capture is not None and call['status']=='returned':
                        if capture in order:raise RuntimeError('duplicate public capture invocation')
                        order[capture]=dict(order_kind='public_return',order_seq=call['finished_seq'],operation=call['call_site'])
                initial=[e for e in index['entries'] if e['operation']=='initial_observation']
                # Monitor.bind records exactly this opening capture before starting calls.
                if (len(initial)==1 and index['entries'][0]==initial[0] and initial[0]['capture_id']=='capture_1'
                        and all(c.get('capture_id')!='capture_1' for c in record['calls'])):
                    order['capture_1']=dict(order_kind='reset',order_seq=0,operation='initial_observation')
            executions[eid]=dict(trace_ref=original['trace_ref'],trace_sha256=original['trace_checksum'],
                monitor_ref=str(monitor),context_index_ref=index_ref,public_calls=public_calls,
                event_order_version=record.get('event_order_version'))
            for entry in index['entries']:
                position=order.get(entry['capture_id'],{})
                if position and position['operation']!=entry['operation']:
                    raise RuntimeError('public capture operation differs from invocation')
                rows.append(dict(entry,entry_id=identity([eid,entry['capture_id']]),execution_id=eid,
                    seed=r['seed'],outcome=r['task_outcome'],program=r['program_id'],
                    order_kind=position.get('order_kind'),order_seq=position.get('order_seq'),
                    data_file=str(index_path.parent/'contexts.jsonl'),trace_ref=original['trace_ref'],trace_sha256=original['trace_checksum']))
    unique={}
    for row in rows:
        if unique.setdefault(row['entry_id'],row)!=row:raise RuntimeError('conflicting context entry identity')
    merged=dict(version=MERGED_VERSION,entries=sorted(unique.values(),key=lambda r:r['entry_id']),source_identities=expected,executions=executions)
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


def subset_contexts(index, execution_ids, directory):
    """Project sealed metadata only; retain earlier captures of selected executions."""
    selected = set(execution_ids)
    record = dict(version=MERGED_VERSION,
        entries=[r for r in index if r["execution_id"] in selected],
        executions={k:v for k,v in index.executions.items() if k in selected},
        parent_identity=index.digest, selected_executions=sorted(selected))
    path = Path(directory) / identity(record) / "index.json"
    publish(path, record)
    return ContextIndex(path)
