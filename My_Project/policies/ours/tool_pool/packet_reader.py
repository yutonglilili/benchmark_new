"""Batch reader over Host-published facts; no RPC, scoring or path discovery.

python inputs/packet_reader.py --sections objective contract feedback
python inputs/packet_reader.py --tools alias_a alias_b
python inputs/packet_reader.py --source incumbent --functions Class.method helper
python inputs/packet_reader.py --cases case_01 case_02 --view summary
Large results use --offset with complete JSON-pointer records. --full exports
original values; exported_complete and complete distinguish export from display.
"""
import argparse
import ast
import hashlib
import json
from pathlib import Path

INPUTS = Path(__file__).resolve().parent
INLINE_CHARS = 20000


def packet():
    return json.loads((INPUTS / "task_packet.json").read_text())


def authorized_path(name):
    relative = Path(name)
    if relative.parts[:1] == ("inputs",):
        relative = Path(*relative.parts[1:])
    result = INPUTS / relative
    if relative.is_absolute() or ".." in relative.parts or result.is_symlink() or not result.resolve().is_relative_to(INPUTS.resolve()):
        raise ValueError("unregistered workspace input path")
    return result


def read_case(case_id, *, problem_id=None, critic_json=None):
    from case_data import load_case, load_prepared_case
    role = packet()["role"]
    if problem_id is not None:
        if role != "A12":
            raise ValueError("only A12 can select a prepared problem")
        return load_prepared_case(problem_id, case_id, critic_json)
    if role != "A3":
        raise ValueError("only A3 has a frozen case index; A12 needs problem_id")
    rows = json.loads((INPUTS / "stage_context.json").read_text()).get("cases", [])
    entries = [r for r in rows if case_id in (r["case_id"], r["case_ref"])]
    if len(entries) != 1:
        raise ValueError("case ID is not registered in this stage")
    return load_case(entries[0]["file"])


def data_value(value):
    """Readable original data; unlike hard contracts, observations may contain NaN."""
    import numpy as np
    from public_codec import encode
    if isinstance(value, np.ndarray):
        items = value.astype(str).tolist() if value.dtype.kind in "Mm" else value.tolist()
        return dict(__ours_array__=True, dtype=str(value.dtype), shape=list(value.shape), items=data_value(items))
    if isinstance(value, complex):
        return {"__ours_complex__":[data_value(value.real),data_value(value.imag)]}
    if isinstance(value, dict):
        return {k:data_value(v) for k,v in value.items()}
    if isinstance(value, tuple):
        return {"__ours_tuple__":[data_value(v) for v in value]}
    if isinstance(value, list):
        return [data_value(v) for v in value]
    return encode(value)


def compact(value, *, full=False):
    """Only data previews, never schema/contract descriptions."""
    if full:
        return data_value(value)
    import numpy as np
    if isinstance(value, np.ndarray):
        result = dict(type="ndarray", dtype=str(value.dtype), shape=list(value.shape),
                      sample=data_value(value.flat[:6])["items"])
        if value.dtype.kind in "biufc":
            finite = value[np.isfinite(value)]
            result["finite_count"] = int(finite.size)
            if value.dtype.kind == "c":
                result.update(magnitude_minimum=float(np.abs(finite).min()) if finite.size else None,
                              magnitude_maximum=float(np.abs(finite).max()) if finite.size else None)
            else:
                result.update(minimum=finite.min().item() if finite.size else None,
                              maximum=finite.max().item() if finite.size else None)
        return result
    if isinstance(value, dict):
        return {k:compact(v) for k,v in value.items()}
    if isinstance(value, (tuple, list)):
        if len(value) <= 8:
            return [compact(v) for v in value]
        return dict(type=type(value).__name__, length=len(value), sample=[compact(v) for v in value[:4]], preview=True)
    return data_value(value)


def display_diagnostics(value):
    result = dict(value)
    if "assets" in result:
        result["assets"] = {name:str(Path(path).resolve().relative_to(INPUTS.parent.resolve()))
                            for name,path in result["assets"].items()}
    return result


def read_sections(names, fields=None, problem_id=None):
    issued = packet()
    facts = dict(issued["facts"])
    if "prepared" in names:
        if issued["role"] != "A12" or problem_id not in ("p01", "p02", "p03"):
            raise ValueError("prepared section requires A12 and a declared problem_id")
        name = "prepared/" + problem_id + "/bundle.json"
        value = json.loads(authorized_path(name).read_text())
        facts["prepared"] = dict(value=value, source="inputs/"+name, version=value["version"], scope=issued["stage"])
    result = {}
    for name in names:
        if name not in facts:
            raise ValueError("unregistered section: " + name)
        row = facts[name]
        if fields:
            value = row["value"]
            if not isinstance(value, dict) or set(fields) - value.keys():
                raise ValueError("missing required field in " + name)
            row = dict(row, value={k:value[k] for k in fields})
        result[name] = row
    return result


def read_tools(aliases):
    registry = packet()["tool_definitions"]
    result = {}
    for alias in aliases:
        if alias not in registry:
            raise ValueError("tool alias not registered: " + alias)
        result[alias] = registry[alias]
    return result


def read_functions(source_id, functions):
    sources = packet()["sources"]
    if source_id not in sources:
        raise ValueError("source ID not registered")
    entry = sources[source_id]
    path = authorized_path(entry["file"])
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != entry["sha256"]:
        raise ValueError("registered source changed")
    source = data.decode();lines = source.splitlines(keepends=True)
    symbols = {}
    def visit(nodes, prefix=""):
        for node in nodes:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = prefix + node.name
                symbols.setdefault(name, []).append(node)
                visit(node.body, name + ".")
    visit(ast.parse(source).body)
    result = {}
    for name in functions:
        if len(symbols.get(name, [])) != 1:
            raise ValueError("qualified symbol must identify one definition: " + name)
        node = symbols[name][0]
        first = min([node.lineno, *[n.lineno for n in node.decorator_list]])
        result[name] = dict(file="inputs/" + str(path.relative_to(INPUTS)), first_line=first,
            last_line=node.end_lineno, source="".join(lines[first-1:node.end_lineno]), sha256=entry["sha256"])
    return result


def dumps(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def fragments(value, pointer=""):
    """Lossless structural blocks; schema lists/enums retain every element."""
    record = dict(pointer=pointer, value=value)
    if len(dumps(record)) <= 12000:
        yield record
    elif isinstance(value, dict):
        yield dict(pointer=pointer, container="object", length=len(value))
        for key, child in value.items():
            escaped = str(key).replace("~", "~0").replace("/", "~1")
            yield from fragments(child, pointer + "/" + escaped)
    elif isinstance(value, list):
        yield dict(pointer=pointer, container="array", length=len(value))
        batch, start, size = [], 0, 0
        for index, child in enumerate(value):
            length = len(dumps(child)) + 1
            if batch and size + length > 8000:
                yield dict(pointer=pointer, array_offset=start, items=batch)
                batch, size = [], 0
            if length > 8000:
                yield from fragments(child, pointer + "/" + str(index))
            else:
                if not batch:
                    start = index
                batch.append(child);size += length
        if batch:
            yield dict(pointer=pointer, array_offset=start, items=batch)
    elif isinstance(value, str):
        # A single huge string (e.g. encoded array) has explicit offsets; each
        # part is valid JSON and cannot be mistaken for an entire field.
        for offset in range(0, len(value), 2000):
            yield dict(pointer=pointer, string_offset=offset, string_length=len(value), value_part=value[offset:offset+2000])
    else:
        raise ValueError("single unsupported oversized record")


def response(value, *, offset=0, expected_version=None):
    raw = dumps(value)
    version = hashlib.sha256(raw.encode()).hexdigest()
    if expected_version is not None and expected_version != version:
        raise ValueError("requested page belongs to a different export version")
    blocks = list(fragments(value))
    if type(offset) is not int or offset < 0 or offset >= len(blocks):
        raise ValueError("page offset out of bounds")
    selected = [];cursor = offset
    while cursor < len(blocks) and len(dumps(selected + [blocks[cursor]])) < 15000:
        selected.append(blocks[cursor]);cursor += 1
    if not selected:
        raise ValueError("record metadata exceeds display limit")
    result = dict(complete=cursor == len(blocks), source_version=packet()["source_version"],
        export_version=version, offset=offset, next_offset=cursor if cursor < len(blocks) else None,
        total_blocks=len(blocks), returned_blocks=len(selected), remaining_blocks=len(blocks)-cursor,
        records=selected)
    if len(raw) > 15000:
        directory = INPUTS.parent / "outputs/reads";directory.mkdir(parents=True, exist_ok=True)
        destination = directory / ("packet_" + version + ".json")
        if destination.exists() and json.loads(destination.read_text()) != value:
            raise ValueError("export content identity changed")
        if not destination.exists():
            from ours_storage import publish_bytes
            publish_bytes(destination, json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2).encode())
        result.update(export_file=str(destination.relative_to(INPUTS.parent)), exported_complete=True,
            displayed_complete=result["complete"], remaining_records=[b["pointer"] for b in blocks[cursor:cursor+12]],
            remaining_records_complete=len(blocks)-cursor<=12,
            continuation="Repeat the same query with --offset " + str(cursor) + " --version " + version if cursor < len(blocks) else None)
    requested = dict(sections=list(value.get("sections", {})), tools=list(value.get("tools", {})),
        cases=[c["id"] for c in value.get("cases", [])])
    result["requested"] = {k:names if len(names)<=12 else dict(count=len(names), names=names[:12], names_complete=False) for k,names in requested.items()}
    result["requested"]["source"] = value.get("source", {}).get("id")
    if len(dumps(result)) > INLINE_CHARS:
        raise ValueError("reader envelope exceeded transport reserve")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sections", nargs="+", default=[])
    parser.add_argument("--fields", nargs="+")
    parser.add_argument("--tools", nargs="+", default=[])
    parser.add_argument("--source")
    parser.add_argument("--functions", nargs="+", default=[])
    parser.add_argument("--cases", nargs="+", default=[])
    parser.add_argument("--view", choices=["summary", "full"], default="summary")
    parser.add_argument("--problem-id", choices=["p01", "p02", "p03"])
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--version")
    args = parser.parse_args()
    result = dict(sections=read_sections(args.sections, args.fields, args.problem_id), cases=[], tools=read_tools(args.tools))
    if args.source:
        if not args.functions:
            parser.error("--source requires qualified --functions")
        result["source"] = dict(id=args.source, functions=read_functions(args.source, args.functions))
    elif args.functions:
        parser.error("--functions requires registered --source")
    for name in args.cases:
        loaded = read_case(name, problem_id=args.problem_id)
        result["cases"].append(dict(id=name, case=compact(vars(loaded.case), full=args.full or args.view == "full"),
                                    diagnostics=compact(display_diagnostics(loaded.diagnostics), full=args.full or args.view == "full")))
    print(dumps(response(result, offset=args.offset, expected_version=args.version)))


if __name__ == "__main__":
    main()
